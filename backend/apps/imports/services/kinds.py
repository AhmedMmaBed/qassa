"""What can be imported: the columns of each kind and how a checked sheet is written.

Every kind works in two steps on the same code: `run(job, rows, ctx)` validates every row and writes; a check runs it
inside a transaction that is rolled back. So what the preview says is what the import does."""
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import cached_property

from django.db import IntegrityError, transaction

from apps.core.errors import DomainError
from apps.inventory.models import (Barcode, Brand, PriceChange, Product, ProductCategory, ProductUnit, StockLevel, Supplier, SupplierItem, Unit)
from apps.inventory.services import barcodes, products

CHUNK = 1000


@dataclass
class Col:
    key: str
    ar: str
    en: str
    aliases: tuple = ()
    required: bool = False
    sample: str = ""


@dataclass
class Ctx:
    """Collects what happened, row by row."""
    user: object
    options: dict
    tick: object                # called with the number of rows handled
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def may(self, perm) -> bool:
        """Has the person who brought the file this permission? A file is no way around it."""
        return self._member is not None and self._member.has_perm(perm)

    def may_join(self, group) -> bool:
        from apps.customers.services import groups
        return self._member is not None and groups.missing(self._member, group) is None

    @cached_property
    def _member(self):
        from apps.tenancy.context import get_tenant_id
        from apps.tenancy.models import Membership
        return Membership.objects.select_related("role").filter(user=self.user, tenant_id=get_tenant_id(), is_active=True).first()

    def error(self, row, code, value=""):
        self.errors.append({"row": row["_row"], "code": code, "value": str(value)[:80]})


class Bad(Exception):
    def __init__(self, code, value=""):
        self.code, self.value = code, value


def number(row, key, *, places=3, top=Decimal("999999999")) -> Decimal | None:
    raw = row.get(key, "")
    if raw == "":
        return None
    try:
        v = Decimal(raw.replace(",", "").replace("٫", ".").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
    except InvalidOperation:
        raise Bad("number_invalid", raw)
    if not v.is_finite() or v < 0 or v > top:
        raise Bad("number_invalid", raw)
    return v.quantize(Decimal(1).scaleb(-places), "ROUND_HALF_UP")


def yes(row, key):
    return row.get(key, "").strip().lower() in {"1", "yes", "true", "y", "نعم", "اه", "أيوه", "صح"}


class Names:
    """Find-or-create by name, once per name."""
    def __init__(self, model, create=True):
        self.model, self.create, self.new = model, create, 0
        self.map = {}
        for x in model.objects.all():
            for n in (x.name_ar, x.name_en):
                if n:
                    self.map.setdefault(n.strip().lower(), x)

    def get(self, name):
        name = name.strip()
        if not name:
            return None
        hit = self.map.get(name.lower())
        if hit is None:
            if not self.create:
                raise Bad("not_found", name)
            hit = self.map[name.lower()] = self.model.objects.create(name_ar=name[:80])
            self.new += 1
        return hit


class Categories(Names):
    """"Food > Drinks > Juice": each level inside the one before."""
    def __init__(self):
        self.new, self.map = 0, {}
        rows = {c.id: c for c in ProductCategory.objects.all()}
        for c in rows.values():
            self.map[(c.parent_id, c.name_ar.strip().lower())] = c
            if c.name_en:
                self.map.setdefault((c.parent_id, c.name_en.strip().lower()), c)

    def get(self, path):
        parent = None
        parts = [x.strip() for x in path.replace("/", ">").split(">") if x.strip()]
        if len(parts) > 4:
            raise Bad("category_too_deep", path)
        for name in parts:
            key = (parent.id if parent else None, name.lower())
            hit = self.map.get(key)
            if hit is None:
                hit = self.map[key] = ProductCategory.objects.create(parent=parent, name_ar=name[:80])
                self.new += 1
            parent = hit
        return parent


def units_map():
    out = {}
    for u in Unit.objects.all():
        for n in (u.code, u.name_ar, u.name_en):
            if n:
                out.setdefault(n.strip().lower(), u)
    return out


def _unit(units, name):
    if not name.strip():
        return None
    hit = units.get(name.strip().lower())
    if hit is None:
        raise Bad("unit_unknown", name)
    return hit


# ---------- products ----------
PRODUCTS = [
    Col("sku", "كود الصنف", "SKU", ("الكود", "code", "item code", "رقم الصنف")), Col("name_ar", "الاسم", "Name", ("اسم الصنف", "الاسم بالعربي", "product", "item", "name ar"), True, "حليب كامل الدسم"),
    Col("name_en", "الاسم بالإنجليزي", "English name", ("name en",), sample="Full cream milk"), Col("barcode", "الباركود", "Barcode", ("باركود", "ean", "upc", "gtin"), sample="6281007000017"),
    Col("category", "القسم", "Category", ("التصنيف", "الفئة"), sample="أغذية > ألبان"), Col("brand", "الماركة", "Brand", ("العلامة التجارية",)),
    Col("unit", "الوحدة", "Unit", ("وحدة القياس", "uom"), sample="pc"), Col("sale_price", "سعر البيع", "Sale price", ("السعر", "price", "retail price"), sample="0.450"),
    Col("wholesale_price", "سعر الجملة", "Wholesale price", ("wholesale",)), Col("min_price", "أقل سعر", "Minimum price", ("min price",)),
    Col("purchase_price", "سعر الشراء", "Purchase price", ("التكلفة", "cost", "سعر التكلفة"), sample="0.320"), Col("reorder_level", "حد الطلب", "Reorder level", ("reorder", "الحد الأدنى")),
    Col("carton_unit", "وحدة أكبر", "Packing unit", ("الكرتون", "pack unit", "carton"), sample="carton"), Col("carton_factor", "العدد في الوحدة الأكبر", "Units per packing", ("عدد الكرتون", "pack size", "carton qty"), sample="24"),
    Col("carton_price", "سعر الوحدة الأكبر", "Packing price", ("سعر الكرتون", "carton price")), Col("carton_barcode", "باركود الوحدة الأكبر", "Packing barcode", ("باركود الكرتون", "carton barcode")),
    Col("supplier", "المورد", "Supplier", ("vendor",)), Col("supplier_code", "كود المورد", "Supplier code", ("vendor code",)),
    Col("model", "كود الموديل", "Model SKU", ("parent sku", "الموديل")), Col("size", "المقاس", "Size", ("مقاس",)), Col("color", "اللون", "Colour", ("color", "لون")),
    Col("origin_country", "بلد المنشأ", "Origin", ("country",)), Col("plu", "رقم الميزان", "PLU", ("scale code",)), Col("description", "الوصف", "Description", ("تفاصيل",)),
]


def _guard(ctx, row, feature_of):
    from apps.features.services.resolve import anywhere
    if "usable" not in ctx.extra:
        from apps.tenancy.context import get_tenant_id
        ctx.extra["usable"] = anywhere(get_tenant_id())
    for key, feature in feature_of.items():
        if row.get(key) and feature not in ctx.extra["usable"]:
            raise Bad("feature_off", key)


def run_products(rows, ctx):
    cats, brands, units = Categories(), Names(Brand), units_map()
    sups = {s.name.strip().lower(): s for s in Supplier.objects.all()}
    by_sku = {p.sku.lower(): p for p in Product.objects.all()}
    codes = dict(Barcode.objects.values_list("code", "product_id"))
    plus = dict(Product.objects.exclude(plu="").values_list("plu", "id"))
    default_unit = units.get("pc")
    update = bool(ctx.options.get("update_existing"))
    seen, n_new, tenant_id = set(), 0, None
    from apps.tenancy.context import get_tenant_id
    tenant_id = get_tenant_id()
    n = Product.objects.count()
    pending = []      # rows whose product is new, written in chunks

    shop, serials = products.by_supplier(tenant_id), {}

    def next_sku(supplier):
        nonlocal n
        if supplier is not None and shop:
            while True:
                at = serials[supplier.id] = serials[supplier.id] + 1 if supplier.id in serials else products.next_serial(supplier)
                sku = products.sku_of(supplier, at)
                if sku not in by_sku and sku not in seen:
                    return sku
        while True:
            n += 1
            if f"p{n:04d}" not in by_sku and f"p{n:04d}" not in seen:
                return f"P{n:04d}"

    def side_rows(p, d, new):
        """Barcodes, packing unit and supplier code of one product: (objects to create)."""
        out = {"barcode": [], "unit": None, "sup": None}
        if d["pack"]:
            unit, factor, price = d["pack"]
            pu = None if new else ProductUnit.objects.filter(product=p, unit=unit).first()
            if pu is None:
                out["unit"] = ProductUnit(tenant_id=tenant_id, product=p, unit=unit, factor=factor, price=price)
            else:
                pu.factor, pu.is_active = factor, True
                if price is not None:        # an empty cell leaves the price as it was
                    pu.price = price
                pu.save()
                out["pu"] = pu
        for code, packed in d["codes"]:
            out["barcode"].append((code, packed))
        if d["supplier"]:
            out["sup"] = SupplierItem(tenant_id=tenant_id, product=p, supplier=d["supplier"], code=d["supplier_code"], cost=p.purchase_price)
        return out

    def write_sides(pairs):
        made = [s["unit"] for _, s in pairs if s["unit"]]
        ProductUnit.objects.bulk_create(made)
        bcs = []
        for p, s in pairs:
            pu = s["unit"] or s.get("pu")
            for i, (code, packed) in enumerate(s["barcode"]):
                bcs.append(Barcode(tenant_id=tenant_id, product=p, product_unit=pu if packed else None, code=code[0], kind=code[1],
                                   is_primary=i == 0 and not packed and s.get("first", True)))
        Barcode.objects.bulk_create(bcs)
        SupplierItem.objects.bulk_create([s["sup"] for _, s in pairs if s["sup"]], update_conflicts=True, unique_fields=["supplier", "product"], update_fields=["code", "cost"])

    def flush():
        if not pending:
            return
        Product.objects.bulk_create([p for p, _ in pending])
        PriceChange.objects.bulk_create([PriceChange(tenant_id=tenant_id, product=p, field=f, old=None, new=getattr(p, f), source="import", changed_by=ctx.user)
                                         for p, _ in pending for f in products.PRICE_FIELDS if getattr(p, f) is not None])
        write_sides([(p, side_rows(p, d, True)) for p, d in pending])
        pending.clear()

    for i, row in enumerate(rows):
        ctx.tick(i)
        try:
            _guard(ctx, row, {"wholesale_price": "wholesale_pricing", "carton_unit": "units", "barcode": "barcode", "carton_barcode": "barcode",
                              "model": "variants", "plu": "weighed_products"})
            sku, name = row.get("sku", "")[:40], row.get("name_ar", "") or row.get("name_en", "")
            if sku and sku.lower() in seen:
                raise Bad("duplicate_in_file", sku)
            p = by_sku.get(sku.lower()) if sku else None
            codes_in = []
            for key, packed in (("barcode", False), ("carton_barcode", True)):
                for raw in filter(None, (x.strip() for x in row.get(key, "").replace("،", ",").split(","))):
                    try:
                        c = barcodes.clean(raw)
                    except DomainError:
                        raise Bad("barcode_invalid", raw)
                    owner = codes.get(c[0])
                    if owner == "file":
                        raise Bad("duplicate_in_file", raw)
                    if owner is not None:
                        if not sku and p is None and not packed:      # no code in the sheet: the barcode says which product it is
                            p = next(iter(Product.objects.filter(id=owner)), None)
                        if p is None or owner != p.id:
                            raise Bad("barcode_exists", raw)
                        continue
                    codes_in.append((c, packed))
            if p is not None and not update:
                ctx.skipped += 1
                continue
            if p is None and not name:
                raise Bad("name_missing")
            base = _unit(units, row.get("unit", ""))
            pack = None
            if row.get("carton_unit"):
                pu, factor = _unit(units, row["carton_unit"]), number(row, "carton_factor")
                if not factor:
                    raise Bad("unit_factor_invalid", row.get("carton_factor", ""))
                if pu == (base or (p.base_unit if p else default_unit)):
                    raise Bad("unit_duplicate", row["carton_unit"])
                pack = (pu, factor, number(row, "carton_price"))
            elif any(x[1] for x in codes_in):
                raise Bad("carton_barcode_needs_unit")
            supplier = None
            if row.get("supplier"):
                supplier = sups.get(row["supplier"].strip().lower())
                if supplier is None:
                    supplier = sups[row["supplier"].strip().lower()] = Supplier.objects.create(name=row["supplier"].strip()[:150])
            plu = row.get("plu", "")
            if plu and (not plu.isdigit() or len(plu) > 8 or plus.get(plu) not in (None, p.id if p else 0)):
                raise Bad("plu_exists", plu)
            country = row.get("origin_country", "").strip().upper()
            vals = {"name_ar": name[:120], "name_en": row.get("name_en", "")[:120], "description_ar": row.get("description", ""),
                    "category": cats.get(row["category"]) if row.get("category") else None, "brand": brands.get(row["brand"]) if row.get("brand") else None,
                    "sale_price": number(row, "sale_price"), "wholesale_price": number(row, "wholesale_price"), "min_price": number(row, "min_price"),
                    "purchase_price": number(row, "purchase_price", places=6), "reorder_level": number(row, "reorder_level"),
                    "origin_country": country if len(country) == 2 and country.isalpha() else "", "plu": plu, "default_supplier": supplier}
            vals = {k: v for k, v in vals.items() if v not in (None, "")}
            sale, low = vals.get("sale_price", p.sale_price if p else None), vals.get("min_price", p.min_price if p else None)
            if sale is not None and low is not None and sale < low:
                raise Bad("price_below_minimum", sale)
            data = {"codes": codes_in, "pack": pack, "supplier": supplier if row.get("supplier_code") else None, "supplier_code": row.get("supplier_code", "")[:60]}
            attrs = {k: row[k][:60] for k in ("size", "color") if row.get(k)}
            if p is None:
                parent = None
                if row.get("model"):
                    parent = by_sku.get(row["model"].lower())
                    if parent is None:
                        flush()
                        parent = Product(tenant_id=tenant_id, sku=row["model"][:40], name_ar=name[:120], type="variable", base_unit=base or default_unit,
                                         category=vals.get("category"), brand=vals.get("brand"))
                        parent.save()
                        by_sku[parent.sku.lower()] = parent
                        n_new += 1
                    elif parent.type != "variable":
                        raise Bad("product_not_variable", row["model"])
                sku = sku or next_sku(supplier)
                p = Product(tenant_id=tenant_id, sku=sku, base_unit=base or default_unit, parent=parent, attributes=attrs if parent else {},
                            type="weighted" if plu else "standard", **vals)
                if p.track_expiry:
                    p.track_batch = True
                pending.append((p, data))
                n_new += 1
                ctx.created += 1
            else:
                if base and base != p.base_unit and p.base_unit_id and p.moves.exists():
                    raise Bad("unit_locked", row["unit"])
                before = {f: getattr(p, f) for f in products.PRICE_FIELDS}
                if not ctx.may("catalog.price.change"):
                    if any(k in products.PRICE_FIELDS and v != before[k] for k, v in vals.items()):
                        raise Bad("price_not_allowed", p.sku)
                    if pack and products.reprices(ProductUnit.objects.filter(product=p, unit=pack[0]).first(),
                                                  {"factor": pack[1], **({"price": pack[2]} if pack[2] is not None else {})}):
                        raise Bad("price_not_allowed", p.sku)
                for k, v in vals.items():
                    setattr(p, k, v)
                if base:
                    p.base_unit = base
                p.save()
                products.log_prices(p, before, ctx.user, source="import")
                s = side_rows(p, data, False)
                s["first"] = not p.barcodes.exists()
                write_sides([(p, s)])
                ctx.updated += 1
            seen.add(p.sku.lower())
            by_sku[p.sku.lower()] = p
            for (c, _), _packed in codes_in:
                codes[c] = "file"
            if plu:
                plus[plu] = p.id or "file"
            if len(pending) >= CHUNK:
                flush()
        except Bad as e:
            ctx.error(row, e.code, e.value)
    if n_new:
        products.check_limit(tenant_id, n_new)
    flush()
    ctx.extra["new_categories"], ctx.extra["new_brands"] = cats.new, brands.new


# ---------- small lists ----------
def _find_product(ctx, row):
    """By SKU, else by barcode."""
    if "find" not in ctx.extra:
        ctx.extra["find"] = ({p.sku.lower(): p for p in Product.objects.select_related("base_unit").exclude(type="variable")},
                             {b.code: b for b in Barcode.objects.select_related("product__base_unit", "product_unit__unit").exclude(product__type="variable")})
    skus, codes = ctx.extra["find"]
    if row.get("sku"):
        p = skus.get(row["sku"].lower())
        if p is None:
            raise Bad("product_unknown", row["sku"])
        return p, None
    b = codes.get(row.get("barcode", ""))
    if b is None:
        raise Bad("product_unknown", row.get("barcode", ""))
    return b.product, b.product_unit


def _each(rows, ctx, fn):
    for i, row in enumerate(rows):
        ctx.tick(i)
        try:
            with transaction.atomic():
                fn(row)
        except Bad as e:
            ctx.error(row, e.code, e.value)
        except DomainError as e:
            ctx.error(row, e.code, "")
        except IntegrityError:
            ctx.error(row, "duplicate_in_file", "")


def run_barcodes(rows, ctx):
    units = units_map()

    def one(row):
        if not row.get("barcode"):
            raise Bad("barcode_invalid")
        p, _ = _find_product(ctx, {"sku": row.get("sku", "") or "-"})
        unit = None
        if row.get("unit"):
            u = _unit(units, row["unit"])
            if u.id != p.base_unit_id:
                unit = ProductUnit.objects.filter(product=p, unit=u, is_active=True).first()
                if unit is None:
                    raise Bad("unit_unknown", row["unit"])
        if Barcode.objects.filter(product=p, code=row["barcode"]).exists():
            ctx.skipped += 1
            return
        products.add_barcode(p, row["barcode"], None, unit)
        ctx.created += 1
    _each(rows, ctx, one)


def run_categories(rows, ctx):
    cats = Categories()

    def one(row):
        if not row.get("path"):
            raise Bad("name_missing")
        was = cats.new
        c = cats.get(row["path"])
        if row.get("name_en") and not c.name_en:
            c.name_en = row["name_en"][:80]
            c.save(update_fields=["name_en"])
        if cats.new > was:
            ctx.created += 1
        else:
            ctx.skipped += 1
    _each(rows, ctx, one)


def run_brands(rows, ctx):
    names = Names(Brand)

    def one(row):
        if not row.get("name"):
            raise Bad("name_missing")
        was = names.new
        b = names.get(row["name"])
        b.name_en, b.manufacturer = b.name_en or row.get("name_en", "")[:80], b.manufacturer or row.get("manufacturer", "")[:120]
        b.save()
        ctx.created, ctx.skipped = ctx.created + (names.new > was), ctx.skipped + (names.new == was)
    _each(rows, ctx, one)


def run_units(rows, ctx):
    def one(row):
        code = row.get("code", "").lower()[:12]
        if not code or not row.get("name"):
            raise Bad("name_missing")
        dec = number(row, "decimals", places=0) or Decimal("0")
        if dec > 3:
            raise Bad("number_invalid", dec)
        _, made = Unit.objects.get_or_create(code=code, defaults={"name_ar": row["name"][:40], "name_en": row.get("name_en", "")[:40], "decimals": int(dec)})
        ctx.created, ctx.skipped = ctx.created + made, ctx.skipped + (not made)
    _each(rows, ctx, one)


def run_prices(rows, ctx):
    def one(row):
        p, unit = _find_product(ctx, row)
        vals = {k: number(row, k) for k in products.PRICE_FIELDS}
        if all(v is None for v in vals.values()):
            raise Bad("price_missing")
        if unit is not None:       # the barcode is the carton's: this is the carton's price
            if vals["sale_price"] is None:
                raise Bad("price_missing")
            old, unit.price = unit.price, vals["sale_price"]
            unit.save(update_fields=["price"])
            PriceChange.objects.create(product=p, field=f"unit:{unit.unit.code}", old=old, new=unit.price, source="import", changed_by=ctx.user)
        else:
            before = {f: getattr(p, f) for f in products.PRICE_FIELDS}
            for k, v in vals.items():
                if v is not None:
                    setattr(p, k, v)
            if p.min_price is not None and p.sale_price is not None and p.sale_price < p.min_price:
                bad = p.sale_price
                for k, v in before.items():
                    setattr(p, k, v)
                raise Bad("price_below_minimum", bad)
            p.save(update_fields=[*products.PRICE_FIELDS, "updated_at"])
            products.log_prices(p, before, ctx.user, source="import")
        ctx.updated += 1
    _each(rows, ctx, one)


def _day(row, key):
    """A date written as 2027-03-31 or 31/03/2027."""
    from datetime import datetime
    text = str(row.get(key, "") or "").strip()[:10]
    if not text:
        return None
    for form in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            pass
    raise Bad("date_invalid", text)


def run_opening_stock(rows, ctx):
    """What is on the shelf on the first day, at cost: stock moves and one entry (Dr inventory / Cr opening balances) through the
    usual posting service. Only for products that never had a movement in the branch, so it cannot count anything twice.
    First in, first out: a product bought at several costs has a row for each, and the rows are its layers in their order, the oldest first."""
    from apps.accounting.services.posting import Line, post_entry
    from apps.core.dates import accounting_date
    from apps.inventory.models import StockMove
    from apps.inventory.services import layers, stock
    from apps.inventory.services.purchasing import INV_ROLE
    from apps.tenancy.models import Branch
    branch = Branch.objects.select_related("legal_entity").get(id=ctx.options["branch_id"])
    several = layers.used(branch.legal_entity)
    source = ("inventory.opening", ctx.options["job_id"])
    values = {}
    moved, seen = set(StockMove.objects.filter(branch=branch).values_list("product_id", flat=True)), set()

    def one(row):
        p, unit = _find_product(ctx, row)
        qty, cost = number(row, "qty"), number(row, "unit_cost", places=6)
        if not qty:
            raise Bad("number_invalid", row.get("qty", ""))
        if cost is None:
            raise Bad("cost_missing")
        if not p.stocked:
            raise Bad("product_not_stocked", p.sku)
        piece, lot = row.get("serial", ""), row.get("batch", "")
        if (p.track_serial and not piece) or (p.track_batch and not lot):
            raise Bad("tracked_product", p.sku)
        if p.id in moved or (p.id in seen and not (several or p.track_serial or p.track_batch)):      # one row per batch or per piece
            raise Bad("stock_already_moved", p.sku)
        if unit is not None:
            qty, cost = qty * unit.factor, cost / unit.factor
        expires = _day(row, "expires_on")
        try:
            m = stock.receive(branch_id=branch.id, product_id=p.id, qty=qty, unit_cost=cost.quantize(Decimal("0.000001"), "ROUND_HALF_UP"), source=source,
                              user=ctx.user, reason="opening stock", serials=[{"serial": piece, "serial2": row.get("serial2", "")}] if p.track_serial else None,
                              batches=[{"number": lot, "expires_on": expires, "qty": qty}] if p.track_batch else None)
        except DomainError as e:
            raise Bad(e.code, piece or lot or p.sku)
        seen.add(p.id)
        values[INV_ROLE[p.kind]] = values.get(INV_ROLE[p.kind], Decimal("0")) + m.value
        ctx.created += 1
    _each(rows, ctx, one)
    total = sum(values.values(), Decimal("0"))
    ctx.extra["value"] = str(total)
    if total > 0:
        post_entry(legal_entity_id=branch.legal_entity_id, entry_date=accounting_date(), user=ctx.user, kind="auto", branch_id=branch.id,
                   source_type=source[0], source_id=str(source[1]), event_type="stock.opening", memo="Opening stock",
                   lines=[*[Line(r, debit=v, branch_id=branch.id) for r, v in values.items() if v > 0], Line("OPENING_BALANCE", credit=total, branch_id=branch.id)])


def run_customers(rows, ctx):
    from apps.customers.models import Beneficiary, Customer, CustomerGroup
    from apps.customers.services.phone import normalize_phone
    groups = Names(CustomerGroup, create=False)
    have = set(Customer.objects.values_list("phone", flat=True))

    def one(row):
        if not row.get("name"):
            raise Bad("name_missing")
        try:
            phone = normalize_phone(row.get("phone", ""))
        except DomainError:
            raise Bad("phone_invalid", row.get("phone", ""))
        if phone in have:
            ctx.skipped += 1
            return
        email = row.get("email", "")
        if row.get("group"):
            _guard(ctx, row, {"group": "customer_groups"})
        group = groups.get(row.get("group", ""))
        if group is not None and not ctx.may_join(group):
            raise Bad("group_not_allowed", row["group"])
        c = Customer.objects.create(full_name=row["name"][:120], phone=phone, email=email[:254] if "@" in email else "", notes=row.get("notes", ""),
                                    group=group)
        Beneficiary.objects.create(customer=c, full_name=c.full_name, relation="self")
        have.add(phone)
        ctx.created += 1
    _each(rows, ctx, one)


def run_suppliers(rows, ctx):
    have = {n.strip().lower() for n in Supplier.objects.values_list("name", flat=True)}

    def one(row):
        name = row.get("name", "")[:150]
        if not name:
            raise Bad("name_missing")
        if name.lower() in have:
            ctx.skipped += 1
            return
        s = Supplier(name=name, phone=row.get("phone", "")[:20])
        try:
            products.set_supplier_code(s, row.get("code", ""))
        except DomainError as e:
            raise Bad(e.code, row["code"])
        s.save()
        have.add(name.lower())
        ctx.created += 1
    _each(rows, ctx, one)


SKU, BAR = Col("sku", "كود الصنف", "SKU", ("الكود", "code", "item code")), Col("barcode", "الباركود", "Barcode", ("باركود", "ean", "gtin"))
NAME, NAME_EN = Col("name", "الاسم", "Name", ("name ar",), True), Col("name_en", "الاسم بالإنجليزي", "English name", ("name en",))
PHONE = Col("phone", "الهاتف", "Phone", ("الموبايل", "mobile", "tel"))


@dataclass
class Kind:
    code: str
    columns: list
    run: object
    permission: str
    feature: str = "import_center"
    needs_branch: bool = False
    all_or_nothing: bool = False      # one bad row stops everything (stock and money)


KINDS = {k.code: k for k in [
    Kind("products", PRODUCTS, run_products, "inventory.adjust"),
    Kind("barcodes", [Col("sku", "كود الصنف", "SKU", ("الكود", "code"), True, "P0001"), Col("barcode", "الباركود", "Barcode", ("باركود", "ean"), True, "6281007000017"),
                      Col("unit", "الوحدة", "Unit", ("uom",))], run_barcodes, "inventory.adjust", "barcode"),
    Kind("categories", [Col("path", "القسم", "Category", ("name", "الاسم", "التصنيف"), True, "أغذية > ألبان"), NAME_EN], run_categories, "inventory.adjust"),
    Kind("brands", [NAME, NAME_EN, Col("manufacturer", "الشركة المصنعة", "Manufacturer")], run_brands, "inventory.adjust"),
    Kind("units", [Col("code", "الرمز", "Code", (), True, "box"), Col("name", "الاسم", "Name", (), True, "علبة"), NAME_EN,
                   Col("decimals", "خانات الكسور", "Decimals", (), False, "0")], run_units, "inventory.adjust"),
    Kind("prices", [SKU, BAR, Col("sale_price", "سعر البيع", "Sale price", ("السعر", "price"), sample="0.450"), Col("wholesale_price", "سعر الجملة", "Wholesale price", ("wholesale",)),
                    Col("min_price", "أقل سعر", "Minimum price", ("min price",))], run_prices, "catalog.price.change"),
    Kind("opening_stock", [SKU, BAR, Col("qty", "الكمية", "Quantity", ("العدد", "stock"), True, "24"),
                           Col("unit_cost", "تكلفة الوحدة", "Unit cost", ("التكلفة", "cost", "سعر الشراء"), True, "0.320"),
                           Col("batch", "رقم التشغيلة", "Batch number", ("batch", "lot", "التشغيلة")), Col("expires_on", "تاريخ الصلاحية", "Expiry date", ("expiry", "الصلاحية")),
                           Col("serial", "الرقم التسلسلي", "Serial number", ("serial", "imei", "السيريال")), Col("serial2", "IMEI 2", "IMEI 2")], run_opening_stock, "accounting.journal.post",
         needs_branch=True, all_or_nothing=True),
    Kind("customers", [NAME, Col("phone", "الهاتف", "Phone", ("الموبايل", "mobile", "tel"), True, "55551234"), Col("email", "الإيميل", "Email", ("البريد",)),
                       Col("group", "المجموعة", "Group"), Col("notes", "ملاحظات", "Notes")], run_customers, "customers.manage"),
    Kind("suppliers", [NAME, PHONE, Col("code", "رقم المورد", "Supplier number", ("الرقم", "supplier no", "code"), sample="3003")], run_suppliers, "inventory.purchase"),
]}
