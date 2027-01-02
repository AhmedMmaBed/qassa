"""Creating and changing catalogue products. Every way in (screen, quick purchase, import) goes through the same rules:
the plan's product limit, one meaning per barcode, price history, and no unit change once stock has moved."""
import itertools
import re
import uuid
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Max

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.inventory.models import Barcode, BundleItem, PriceChange, Product, ProductUnit, StockMove, Supplier, SupplierItem
from apps.inventory.services import barcodes
from apps.platform.models import Subscription

PRICE_FIELDS = ("sale_price", "wholesale_price", "min_price")
MAX_VARIANTS = 200


def check_limit(tenant_id, adding: int = 1):
    """The plan's product limit. Locks the subscription so two people adding at once cannot pass it together."""
    from apps.platform.services.limits import _configured
    sub = Subscription.objects.select_for_update(of=("self",)).select_related("plan").filter(tenant_id=tenant_id).first()
    limit = _configured(tenant_id, sub.plan_id, "products") if sub else None
    if limit is not None and Product.objects.filter(is_active=True).count() + adding > limit:
        raise DomainError(code="plan_limit_products", message=f"Plan allows {limit} products", details={"limit": limit, "plan": sub.plan.code})


def by_supplier(tenant_id) -> bool:
    """Shops number their products by supplier; salons keep the plain P0001."""
    from apps.features.services import resolve
    return "product_catalogue" in resolve.anywhere(tenant_id)


def next_serial(supplier) -> int:
    """The serial after the highest one used under this supplier's number. Call inside a transaction: it holds the supplier."""
    Supplier.objects.select_for_update().get(id=supplier.id)
    width = 4
    while True:
        top = Product.objects.filter(sku__regex=rf"^{supplier.code}[0-9]{{{width}}}$").aggregate(m=Max("sku"))["m"]
        n = int(top[len(supplier.code):]) + 1 if top else (1 if width == 4 else 10 ** (width - 1))
        if n < 10 ** width:
            return n
        width += 1


def sku_of(supplier, serial: int) -> str:
    return f"{supplier.code}{serial:04d}"


def set_supplier_code(supplier, code: str):
    """2 to 6 digits, one supplier each. It stays once products carry it: a code printed on a shelf must keep its meaning."""
    code = str(code or "").strip()
    if code == supplier.code or (not code and supplier.pk is None):
        return
    if not re.fullmatch(r"[1-9][0-9]{1,5}", code):
        raise DomainError(code="supplier_code_invalid")
    if Supplier.objects.filter(code=code).exclude(pk=supplier.pk).exists():
        raise DomainError(code="supplier_code_exists")
    if supplier.pk and supplier.code and Product.objects.filter(default_supplier=supplier, sku__regex=rf"^{supplier.code}[0-9]{{4,}}").exists():
        raise DomainError(code="supplier_code_used")
    supplier.code = code


def next_sku(supplier=None) -> str:
    """The code of a new product: the supplier's number, then a serial of that supplier's own (3003 + 0001). Without a supplier, P0001."""
    if supplier is not None and supplier.code and by_supplier(supplier.tenant_id):
        n = next_serial(supplier)
        while Product.objects.filter(sku=sku_of(supplier, n)).exists():
            n += 1
        return sku_of(supplier, n)
    n = Product.objects.count() + 1
    while Product.objects.filter(sku=f"P{n:04d}").exists():
        n += 1
    return f"P{n:04d}"


def log_prices(product, before: dict, user, source="edit"):
    rows = [PriceChange(tenant_id=product.tenant_id, product=product, field=f, old=before.get(f), new=getattr(product, f), source=source, changed_by=user)
            for f in PRICE_FIELDS if before.get(f) != getattr(product, f)]
    PriceChange.objects.bulk_create(rows)


def _check(p: Product):
    if p.min_price is not None and p.sale_price is not None and p.sale_price < p.min_price:
        raise DomainError(code="price_below_minimum", details={"min": str(p.min_price)})
    if p.min_stock is not None and p.max_stock is not None and p.max_stock < p.min_stock:
        raise DomainError(code="stock_range_invalid")
    if p.track_expiry and not p.track_batch:
        p.track_batch = True
    if (p.track_serial or p.track_batch) and not p.stocked:
        raise DomainError(code="tracking_needs_stock")
    if p.track_serial and p.type == "weighted":
        raise DomainError(code="tracking_needs_stock")
    if p.parent_id and p.type == "variable":
        raise DomainError(code="variant_nested")


@transaction.atomic
def save(product: Product | None, data: dict, *, user) -> Product:
    """data: model fields plus optional barcodes, units, components, supplier_items (each replaces the current set)."""
    data = dict(data)
    codes, units, comps, sups = (data.pop(k, None) for k in ("barcodes", "units", "components", "supplier_items"))
    new = product is None
    p = product or Product()
    before = {f: getattr(p, f) for f in PRICE_FIELDS} if not new else {}
    was_active = not new and p.is_active
    moved = not new and StockMove.objects.filter(product=p).exists()
    if not new and "base_unit" in data and data["base_unit"] != p.base_unit and p.base_unit_id and moved:
        raise DomainError(code="unit_locked", message="Stock was already counted in this unit")
    if not new and data.get("type", p.type) != p.type:
        stocked = data["type"] not in Product.NOT_STOCKED
        if (moved and not stocked) or p.variants.exists():
            raise DomainError(code="product_type_locked")
    for k, v in data.items():
        setattr(p, k, v)
    if not p.sku:
        p.sku = next_sku(p.default_supplier)
    _check(p)
    if p.is_active and not was_active:
        from apps.tenancy.context import get_tenant_id
        check_limit(p.tenant_id or get_tenant_id())
    try:
        with transaction.atomic():
            p.save()
    except IntegrityError as e:
        raise DomainError(code="plu_exists" if "uniq_product_plu" in str(e) else "sku_exists")
    log_prices(p, before, user)
    if units is not None:
        set_units(p, units, user)
    if codes is not None:
        set_barcodes(p, codes)
    if comps is not None:
        set_components(p, comps)
    if p.type == "bundle" and not p.components.exists():
        raise DomainError(code="bundle_empty")
    if sups is not None:
        SupplierItem.objects.filter(product=p).delete()
        SupplierItem.objects.bulk_create([SupplierItem(tenant_id=p.tenant_id, product=p, **x) for x in sups])
    audit("inventory.product_created" if new else "inventory.product_changed", tenant_id=p.tenant_id, actor=user, obj=p, data={"sku": p.sku})
    return p


def reprices(cur: ProductUnit | None, row: dict) -> bool:
    """Would this row change what a packing sells for? Its price, how many pieces it holds, or putting back one that had a price."""
    if cur is None:
        return row.get("price") is not None
    return ("price" in row and row["price"] != cur.price) or ("factor" in row and row["factor"] != cur.factor) or (not cur.is_active and cur.price is not None)


def set_units(p: Product, rows: list[dict], user):
    """rows: unit, factor, price, for_sale, for_purchase. A unit that was used keeps its row: it is switched off."""
    if p.base_unit_id is None and rows:
        raise DomainError(code="base_unit_required")
    have = {u.unit_id: u for u in p.units.select_related("unit")}
    seen = set()
    for r in rows:
        unit = r["unit"]
        if unit.id == p.base_unit_id or unit.id in seen:
            raise DomainError(code="unit_duplicate")
        seen.add(unit.id)
        cur = have.get(unit.id) or ProductUnit(product=p, unit=unit)
        old = cur.price if cur.pk else None
        for k in ("factor", "price", "for_sale", "for_purchase"):
            if k in r:
                setattr(cur, k, r[k])
        if not cur.factor or cur.factor <= 0:
            raise DomainError(code="unit_factor_invalid")
        cur.is_active = True
        cur.save()
        if old != cur.price:
            PriceChange.objects.create(product=p, field=f"unit:{unit.code}", old=old, new=cur.price, changed_by=user)
    for unit_id, cur in have.items():
        if unit_id not in seen and cur.is_active:
            cur.is_active = False
            cur.save(update_fields=["is_active"])


MAX_QTY = Decimal("999999999.999")      # what a quantity column holds


def whole(p: Product, qty: Decimal):
    """Pieces that are not weighed or measured come in whole numbers."""
    if (p.track_serial or (p.base_unit_id and not p.base_unit.decimals)) and qty != qty.to_integral_value():
        raise DomainError(code="qty_invalid", details={"product": p.name_ar})


def bought_in(p: Product, unit_id, qty: Decimal) -> tuple[str, Decimal, Decimal]:
    """`qty` of the packing the goods are bought in → its name, how many base units one holds, and the base quantity.
    unit_id: a ProductUnit of this product; empty = the base unit."""
    name, factor = "", Decimal("1")
    if unit_id:
        u = next((u for u in p.units.all() if u.id == unit_id and u.is_active and u.for_purchase), None)
        if u is None:
            raise DomainError(code="unit_unknown")
        name, factor = u.unit.name_ar, u.factor
    base = qty * factor
    if base > MAX_QTY or base != base.quantize(Decimal("0.001")):
        raise DomainError(code="qty_invalid", details={"product": p.name_ar})
    whole(p, base)
    return name, factor, base


def add_barcode(p: Product, code=None, kind=None, unit: ProductUnit | None = None, primary=False) -> Barcode:
    if unit is not None and unit.product_id != p.id:
        raise DomainError(code="unit_unknown")
    if code:
        code, kind = barcodes.clean(code, kind)
    else:
        code, kind = barcodes.internal(p.tenant_id), "internal"
    taken = Barcode.objects.select_related("product").filter(code__in=barcodes._variants(code)).first()
    if taken is not None:
        raise DomainError(code="barcode_exists", details={"barcode": code, "product": taken.product.name_ar})
    if primary:
        Barcode.objects.filter(product=p, is_primary=True).update(is_primary=False)
    try:
        with transaction.atomic():
            return Barcode.objects.create(product=p, product_unit=unit, code=code, kind=kind, is_primary=primary or not p.barcodes.exists())
    except IntegrityError:
        raise DomainError(code="barcode_exists", details={"barcode": code})


def set_barcodes(p: Product, rows: list[dict]):
    """rows: {code, kind?, unit_id? (unit of measurement)}. Codes that stay are left alone."""
    keep = {str(r.get("code") or "").strip() for r in rows}
    Barcode.objects.filter(product=p).exclude(code__in=keep).delete()
    have = {b.code: b for b in Barcode.objects.filter(product=p)}
    by_unit = {u.unit_id: u for u in p.units.filter(is_active=True)}
    for r in rows:
        unit = None
        if r.get("unit_id") and r["unit_id"] != p.base_unit_id:
            unit = by_unit.get(r["unit_id"])
            if unit is None:
                raise DomainError(code="unit_unknown")
        cur = have.get(str(r.get("code") or "").strip())
        if cur is None:
            add_barcode(p, r.get("code"), r.get("kind") or None, unit)
        elif cur.product_unit_id != (unit.id if unit else None):
            cur.product_unit = unit
            cur.save(update_fields=["product_unit"])


def set_components(p: Product, rows: list[dict]):
    if rows and p.type != "bundle":
        raise DomainError(code="bundle_only")
    BundleItem.objects.filter(bundle=p).delete()
    for r in rows:
        c = r["component"]
        if c.id == p.id or not c.stocked or c.track_serial or c.kind != Product.Kind.RETAIL:
            raise DomainError(code="bundle_component_invalid", details={"product": c.name_ar})
        if r["qty"] <= 0:
            raise DomainError(code="qty_invalid")
        BundleItem.objects.create(bundle=p, component=c, qty=r["qty"])


@transaction.atomic
def generate_variants(parent: Product, axes: dict[str, list[str]], *, user, sale_price: Decimal | None = None, with_barcodes=False) -> list[Product]:
    """One product per combination (S/red, S/blue, …). Combinations that exist are kept, so sizes can be added later."""
    if parent.type != "variable":
        raise DomainError(code="product_not_variable")
    axes = {k.strip(): list(dict.fromkeys(v.strip() for v in vals if v.strip())) for k, vals in axes.items() if k.strip()}
    if not axes or any(not v for v in axes.values()):
        raise DomainError(code="variant_axes_empty")
    combos = [dict(zip(axes, c)) for c in itertools.product(*axes.values())]
    if len(combos) > MAX_VARIANTS:
        raise DomainError(code="variant_too_many", details={"max": MAX_VARIANTS})
    Product.objects.select_for_update().get(id=parent.id)
    have = {tuple(sorted(v.attributes.items())) for v in parent.variants.all()}
    fresh = [c for c in combos if tuple(sorted(c.items())) not in have]
    if fresh:
        check_limit(parent.tenant_id, len(fresh))
    skus = set(Product.objects.filter(sku__startswith=f"{parent.sku}-").values_list("sku", flat=True))
    n, out = 0, []
    copied = ("kind", "unit", "category", "brand", "base_unit", "default_supplier", "purchase_price", "wholesale_price", "min_price",
              "max_discount_percent", "origin_country", "tax_category", "track_serial", "track_batch", "track_expiry", "actual_cost", "warranty_months", "restricted", "tags")
    for c in fresh:
        n += 1
        while f"{parent.sku}-{n:02d}" in skus:
            n += 1
        label = " / ".join(c.values())
        v = Product(parent=parent, sku=f"{parent.sku}-{n:02d}", name_ar=f"{parent.name_ar} {label}"[:120],
                    name_en=f"{parent.name_en} {label}"[:120] if parent.name_en else "", attributes=c,
                    sale_price=sale_price if sale_price is not None else parent.sale_price, **{k: getattr(parent, k) for k in copied})
        _check(v)
        v.save()
        log_prices(v, {}, user)
        if with_barcodes:
            add_barcode(v)
        out.append(v)
    merged = dict(parent.attributes)
    for k, vals in axes.items():
        merged[k] = list(dict.fromkeys([*(merged.get(k) if isinstance(merged.get(k), list) else []), *vals]))
    parent.attributes = merged
    parent.save(update_fields=["attributes", "updated_at"])
    audit("inventory.variants_created", tenant_id=parent.tenant_id, actor=user, obj=parent, data={"count": len(out)})
    return out


@transaction.atomic
def bulk_prices(products, *, field: str, mode: str, value: Decimal, rounding: Decimal, user) -> list[dict]:
    """Change many prices at once. mode: set | percent (+/-) | amount (+/-). Returns what changed, old and new."""
    if field not in PRICE_FIELDS or mode not in ("set", "percent", "amount"):
        raise DomainError(code="bulk_price_invalid")
    out, log = [], []
    for p in products.select_for_update(of=("self",)):
        old = getattr(p, field)
        if old is None and mode != "set":
            continue
        new = value if mode == "set" else old * (100 + value) / 100 if mode == "percent" else old + value
        if rounding > 0:
            new = (new / rounding).quantize(Decimal("1"), "ROUND_HALF_UP") * rounding
        new = new.quantize(Decimal("0.001"), "ROUND_HALF_UP")
        if new < 0:
            raise DomainError(code="price_negative", details={"product": p.name_ar})
        if new == old:
            continue
        setattr(p, field, new)
        _check(p)
        out.append({"id": p.id, "name_ar": p.name_ar, "old": str(old) if old is not None else None, "new": str(new)})
        log.append(PriceChange(tenant_id=p.tenant_id, product=p, field=field, old=old, new=new, source="bulk", changed_by=user))
        p.save(update_fields=[field, "updated_at"])
    PriceChange.objects.bulk_create(log)
    if out:
        audit("inventory.bulk_prices", tenant_id=log[0].tenant_id, actor=user, data={"count": len(out), "field": field, "mode": mode, "value": str(value)})
    return out


def store_image(p: Product, f):
    """Same treatment as service photos: any image in, one resized JPEG out."""
    from apps.catalog.services import images
    key = uuid.uuid4()
    images.save_jpeg(p, f, f"{p.tenant_id}-{key.hex}.jpg")
    p.image_key = key
    p.save(update_fields=["image", "image_key", "updated_at"])


def remove_image(p: Product):
    if p.image:
        p.image.delete(save=False)
    p.image, p.image_key = "", None
    p.save(update_fields=["image", "image_key", "updated_at"])
