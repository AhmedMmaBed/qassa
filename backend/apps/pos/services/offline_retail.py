"""What the shop till needs to sell without internet, and the rules for it. Added to the offline bundle of D-013.

Policies (docs/retail/OFFLINE_ARCHITECTURE.md):
* prices: everyone's price and each customer group's, with quantity steps. A list made for one customer is not carried: the
  receipt keeps the price paid and goes to review.
* offers: only those that need nothing from the server (percent, amount or price on whole lines, no limits, groups or codes).
* stock: the snapshot is a warning, not a wall: the goods are in the customer's hands. A shortage is settled at sync.
* never offline: serial numbers, gift cards, store credit, credit sales, returns, exchanges, price changes above the limit."""
from collections import defaultdict
from decimal import ROUND_CEILING, Decimal

from django.db.models import F, Q

from apps.core.dates import accounting_date
from apps.core.money import money, qty_text
from apps.features.services.resolve import resolve
from apps.inventory.services import pricing

MILLI = Decimal("0.001")
OFFLINE_OFFERS = {"percent", "amount", "price"}
SPECIAL = {"price_list", "wholesale"}


def wanted(branch) -> bool:
    r = resolve(branch.tenant_id, branch.id)
    return "retail_pos" in r.usable and r.pos_mode != "salon"


def _steps(pricer, p, unit) -> list[list]:
    """[[from this quantity, price, 1 when it is a special price]], smallest first: the price at every quantity where it can change."""
    factor = unit.factor if unit else Decimal("1")
    step = Decimal(1).scaleb(-(unit.unit.decimals if unit else p.base_unit.decimals if p.base_unit_id else 0))     # the least that can be sold
    at = {step}
    for key in [("p", p.id), ("p", p.parent_id), *(("c", c) for c in pricer._chain(p.category_id)), ("all", None)] if pricer.lists else ():
        for it in pricer.items.get(key, ()):
            if it.product_unit_id in (None, unit.id if unit else None) and it.min_qty > 0:
                at.add(it.min_qty if it.product_unit_id else (it.min_qty / factor).quantize(step, ROUND_CEILING))
    out = []
    for q in sorted(at):
        got = pricer.price(p, q, unit)
        if got.amount is None:
            continue
        price = [str(got.amount), *([1] if got.rule.get("rule") in SPECIAL else [])]
        if not out or out[-1][1:] != price:
            out.append([qty_text(q), *price])
    return out


def simple(o) -> bool:
    """An offer the till can work out alone, exactly as the server would."""
    return (o.kind in OFFLINE_OFFERS and not o.limited and not o.needs_code and not o.customer_groups and not o.combine and o.max_discount is None
            and not o.min_qty and not o.min_total)


def _offers(branch, today) -> tuple[list, list]:
    from apps.loyalty.models import Promotion
    ready, later = [], []
    for o in (Promotion.objects.filter(is_active=True).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today)).prefetch_related("items").order_by("id")):
        if o.branches and branch.id not in o.branches:
            continue
        if not simple(o):
            later.append({"name_ar": o.name_ar, "name_en": o.name_en})
            continue
        rows = {r: [{"p": x.product_id, "c": x.category_id, "b": x.brand_id} for x in o.items.all() if x.role == r] for r in ("in", "out")}
        ready.append({"id": o.id, "name_ar": o.name_ar, "name_en": o.name_en, "kind": o.kind, "value": str(o.value), "priority": o.priority,
                      "from": o.valid_from and o.valid_from.isoformat(), "to": o.valid_to and o.valid_to.isoformat(), "days": o.weekdays,
                      "t_from": o.time_from and o.time_from.strftime("%H:%M"), "t_to": o.time_to and o.time_to.strftime("%H:%M"),
                      "special": o.on_special_price, "under": o.below_minimum, **rows})
    return ready, later


def bundle(branch, today) -> dict:
    from apps.features.services import goods
    from apps.customers.models import CustomerGroup
    from apps.finance.services import tax
    from apps.inventory.models import Barcode, BundleItem, Product, ProductCategory, ProductUnit, ScaleFormat, StockLevel
    from apps.pos.models import PaymentMethod
    on = resolve(branch.tenant_id, branch.id).usable
    everyone = pricing.Pricer(branch, None, today)
    groups = [(g, pricing.Pricer(branch, None, today, group=g)) for g in CustomerGroup.objects.filter(is_active=True)] if "customer_groups" in on else []
    groups = [(g, x) for g, x in groups if x.group is not None and (g.wholesale or set(x.lists) != set(everyone.lists))]
    stock = {x.product_id: x.available for x in StockLevel.objects.filter(branch=branch, warehouse=None)}
    costs = {}
    for pid, cost in (StockLevel.objects.filter(branch=branch, avg_cost__gt=0).order_by(F("warehouse_id").asc(nulls_first=True)).values_list("product_id", "avg_cost")):
        costs.setdefault(pid, cost)
    for x in (everyone, *(x for _, x in groups)):
        x.costs = costs      # one query, not one for each product
    products, barred = [], goods.rules(today)
    held = goods.kinds_of(Product.objects.select_related("parent").filter(is_active=True, kind=Product.Kind.RETAIL)) if barred else {}
    codes, units_of = defaultdict(list), defaultdict(list)       # read once and shared out: Django's prefetch builds a query object for every product
    for pid, code, unit in Barcode.objects.order_by("id").values_list("product_id", "code", "product_unit_id"):
        codes[pid].append([code, unit])
    for u in ProductUnit.objects.filter(is_active=True, for_sale=True).select_related("unit"):
        units_of[u.product_id].append(u)
    holds_serial = set(BundleItem.objects.filter(component__track_serial=True).values_list("bundle_id", flat=True))
    qs = (Product.objects.select_related("base_unit").defer("description_ar", "description_en", "names", "tags", "attributes")
          .filter(is_active=True, kind=Product.Kind.RETAIL).exclude(type=Product.Type.VARIABLE).order_by("name_ar"))
    for p in qs.iterator(chunk_size=5000):
        units = units_of.get(p.id, [])
        prices = {str(u.id if u else ""): s for u in [None, *units] if (s := _steps(everyone, p, u))}
        if not prices and not p.open_price:
            continue
        for_group = {}
        for g, pricer in groups:
            theirs = {str(u.id if u else ""): s for u in [None, *units] if (s := _steps(pricer, p, u))}
            if theirs != prices:
                for_group[str(g.id)] = theirs
        serial = p.track_serial or p.id in holds_serial
        products.append({
            "id": p.id, "sku": p.sku, "name_ar": p.name_ar, "name_en": p.name_en, "type": p.type, "open_price": p.open_price, "category": p.category_id, "brand": p.brand_id,
            "parent": p.parent_id, "fav": p.is_favorite, "plu": p.plu, "tax": p.tax_category, "stocked": p.stocked, "stock": qty_text(stock.get(p.id, Decimal("0"))) if p.stocked else None,
            "unit_name": p.base_unit.name_ar if p.base_unit_id else "", "unit_name_en": p.base_unit.name_en if p.base_unit_id else "", "decimals": p.base_unit.decimals if p.base_unit_id else 0,
            "floor": str(p.min_price) if p.min_price is not None else None, "max_disc": str(p.max_discount_percent) if p.max_discount_percent is not None else None,
            "units": [{"id": u.id, "name_ar": u.unit.name_ar, "name_en": u.unit.name_en or u.unit.name_ar, "factor": qty_text(u.factor), "decimals": u.unit.decimals} for u in units],
            "codes": codes.get(p.id, []), "prices": prices,
            **({"group_prices": for_group} if for_group else {}), **({"serial": True} if serial else {}), **({"restricted": True} if held.get(p.id, set()) & set(barred) else {})})
    offers, later = _offers(branch, today) if "promotions" in on else ([], [])
    taxer = tax.taxer(branch.legal_entity_id, accounting_date())      # by the calendar day, as in a sale made online
    return {"products": products,
            "categories": [{"id": c.id, "parent": c.parent_id, "name_ar": c.name_ar, "name_en": c.name_en} for c in ProductCategory.objects.filter(is_active=True)],
            "scales": [{"prefix": f.prefix, "item": f.item_digits, "value": f.value_digits, "decimals": f.value_decimals, "holds": f.holds}
                       for f in ScaleFormat.objects.filter(is_active=True).order_by("-prefix")] if "weighed_products" in on else [],
            "offers": offers, "offers_online_only": later[:50],
            "methods": [{"id": m.id, "name_ar": m.name_ar, "name_en": m.name_en, "needs_reference": m.needs_reference} for m in PaymentMethod.objects.filter(is_active=True)],
            "tax": {"number": taxer.number, "default": taxer.default, "rates": {c: str(r.percent) for c, r in taxer.rates.items()}} if taxer else None}


def _fits(planned, known, branch):
    """May this line have this offer? The same conditions the till was given with it."""
    from apps.inventory.models import ProductCategory
    from apps.loyalty.services.promotions import matches
    parents = dict(ProductCategory.objects.values_list("id", "parent_id")) if known else {}

    def cats(product):
        chain, c = [], product.category_id
        while c and c not in chain:
            chain.append(c)
            c = parents.get(c)
        return chain

    def fits(p, o) -> bool:
        if o is None or not o.is_active or not simple(o) or p["kind"] != "product" or len(p["ln"].offers) != 1 or (o.branches and branch.id not in o.branches):
            return False
        if p["rule"].get("rule") in SPECIAL and not o.on_special_price:
            return False
        rows, mine = {r: [x for x in o.items.all() if x.role == r] for r in ("in", "out")}, cats(p["product"])
        if matches(rows["out"], p["product"], mine) or (rows["in"] and not matches(rows["in"], p["product"], mine)):
            return False
        given = money(p["ln"].offers[0]["amount"])
        return o.below_minimum or p["floor"] is None or p["gross"] - p["disc"] - given >= money(p["floor"] * p["ln"].qty) - MILLI
    return fits


def take_offers(planned, offline, branch) -> list[dict]:
    """The offers the till gave. The customer paid with them, so they stand; one that was not open then, or gave more than it
    should, is put up for review."""
    from django.utils import timezone

    from apps.loyalty.models import Promotion
    from apps.loyalty.services.promotions import Offers
    given = {}
    for i, p in enumerate(planned):
        for o in p["ln"].offers or ():
            given.setdefault(int(o["id"]), []).append((p, i, money(o["amount"])))
    known = {o.id: o for o in Promotion.objects.filter(id__in=given).prefetch_related("items")}
    out, now = [], timezone.localtime(offline.at)
    fits = _fits(planned, known, branch)
    for pk, uses in given.items():
        o = known.get(pk)
        total = Decimal("0.000")
        for p, i, amount in uses:
            if amount <= 0:
                continue
            net = p["gross"] - p["disc"] - p.get("promo", Decimal("0"))
            amount = min(amount, max(net, Decimal("0")))
            qty = p["ln"].qty
            most = {"percent": lambda: net * o.value / 100, "amount": lambda: min(o.value * p["factor"] * qty, net),
                    "price": lambda: net - o.value * p["factor"] * qty}[o.kind]() if o is not None and o.kind in OFFLINE_OFFERS and p["kind"] == "product" else Decimal("0")
            if not fits(p, o) or not Offers._open(o, now) or amount > most + MILLI:
                offline.flags.append(f"offer_changed:{i}")
            p["promo"] = p.get("promo", Decimal("0")) + amount
            p.setdefault("offers", []).append({"id": pk, "name_ar": o.name_ar if o else "", "name_en": o.name_en if o else "", "amount": str(amount)})
            total += amount
        if o is not None and total > 0:
            out.append({"promotion": o, "amount": money(total)})
    return out
