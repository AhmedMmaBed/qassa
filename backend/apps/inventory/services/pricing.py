"""The one place that decides what a product costs a customer, and says which rule decided.

Order (first that applies wins):
1. a price list that matches branch, customer, customer group and date. Among several: higher priority; then one made for
   this customer; then one made for the customer's group; then one made for the branch; then an item for the product before its category before everything;
   then the larger quantity step; then the newest item.
2. the product's wholesale price, for a customer whose group buys wholesale.
3. the price typed on the unit (carton).
4. the product's price x the unit's factor.
A computed price never goes below the product's minimum. Issued invoices keep the price they were sold at."""
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import F, Q

from apps.core.money import money
from apps.features.services.resolve import resolve
from apps.inventory.models import PriceListItem, PriceList, Product, ProductCategory, ProductUnit, StockLevel


@dataclass
class Price:
    amount: Decimal | None
    rule: dict = field(default_factory=dict)


class Pricer:
    """Loads the lists that can apply once, then prices any number of lines (one cart, or a whole catalogue)."""

    def __init__(self, branch, customer=None, on=None, group=None):
        from apps.core.dates import business_date
        self.branch, self.on, self.customer = branch, on or business_date(), customer
        self.features = resolve(branch.tenant_id, branch.id).usable
        self.group = group or (customer.group if customer is not None and customer.group_id else None)
        if self.group is not None and (not self.group.is_active or "customer_groups" not in self.features):
            self.group = None
        self.lists, self.items, self.costs = {}, {}, None      # costs: {product id: average cost}, when the caller loaded them for a whole catalogue
        if "price_lists" in self.features:
            self._load()

    def _load(self):
        d = self.on
        qs = (PriceList.objects.filter(is_active=True).filter(Q(branch__isnull=True) | Q(branch=self.branch))
              .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=d)).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=d))
              .filter(Q(customer__isnull=True) | Q(customer=self.customer) if self.customer else Q(customer__isnull=True))
              .filter(Q(customer_group__isnull=True) | Q(customer_group=self.group) if self.group else Q(customer_group__isnull=True)))
        self.lists = {x.id: x for x in qs}
        if not self.lists:
            return
        self.parents = dict(ProductCategory.objects.values_list("id", "parent_id"))
        for it in PriceListItem.objects.filter(price_list_id__in=self.lists):
            self.items.setdefault(("p", it.product_id) if it.product_id else ("c", it.category_id) if it.category_id else ("all", None), []).append(it)

    def _chain(self, category_id):
        """The category and those above it, nearest first."""
        out = []
        while category_id and category_id not in out:
            out.append(category_id)
            category_id = self.parents.get(category_id)
        return out

    def _candidates(self, p: Product, unit: ProductUnit | None, qty: Decimal, base_qty: Decimal):
        keys = [("p", p.id)] + ([("p", p.parent_id)] if p.parent_id else [])
        cats = [("c", c) for c in self._chain(p.category_id)]
        for depth, key in enumerate([*keys, *cats, ("all", None)]):
            for it in self.items.get(key, ()):
                if it.product_unit_id and it.product_unit_id != (unit.id if unit else None):
                    continue
                if it.min_qty > (qty if it.product_unit_id else base_qty):
                    continue
                pl = self.lists[it.price_list_id]
                yield (-pl.priority, pl.customer_id is None, pl.customer_group_id is None, pl.branch_id is None, depth, it.product_unit_id is None, -it.min_qty, -it.id), pl, it

    def _normal(self, p, unit, factor) -> Price:
        if self.group is not None and self.group.wholesale and p.wholesale_price is not None and "wholesale_pricing" in self.features:
            return Price(money(p.wholesale_price * factor), {"rule": "wholesale", "group": self.group.name_ar})
        if unit is not None and unit.price is not None:
            return Price(unit.price, {"rule": "unit_price"})
        if p.sale_price is None:
            return Price(None, {"rule": "none"})
        return Price(money(p.sale_price * factor), {"rule": "product_price"})

    def _cost(self, p) -> Decimal | None:
        if self.costs is not None:
            return self.costs.get(p.id, p.purchase_price)
        avg = StockLevel.objects.filter(branch=self.branch, product=p, avg_cost__gt=0).order_by(F("warehouse_id").asc(nulls_first=True)).values_list("avg_cost", flat=True).first()
        return avg if avg is not None else p.purchase_price

    def price(self, p: Product, qty=Decimal("1"), unit: ProductUnit | None = None) -> Price:
        factor = unit.factor if unit else Decimal("1")
        normal = self._normal(p, unit, factor)
        for _, pl, it in sorted(self._candidates(p, unit, qty, qty * factor), key=lambda x: x[0]) if self.lists else ():
            v = it.value
            if it.method == "fixed":
                amount = v if it.product_unit_id else money(v * factor)
            elif it.method == "percent":
                if normal.amount is None:
                    continue
                amount = money(normal.amount * (100 - v) / 100)
            else:
                cost = self._cost(p)
                if not cost:
                    continue        # no known cost: the next rule decides
                amount = money(cost * factor * (100 + v) / 100) if it.method == "markup" else money(cost * factor * 100 / (100 - v))
            rule = {"rule": "price_list", "list": pl.name, "list_id": pl.id, "item_id": it.id, "method": it.method, "value": str(v),
                    "min_qty": str(it.min_qty), "normal": str(normal.amount) if normal.amount is not None else None}
            floor = money(p.min_price * factor) if p.min_price is not None else None
            if floor is not None and it.method != "fixed" and amount < floor:
                amount, rule["raised_to_minimum"] = floor, True
            return Price(amount, rule)
        return normal

    def steps(self, p: Product) -> list[tuple[Decimal, Decimal]]:
        """(from this quantity, each costs): where buying more changes the price of one, in the product's own unit."""
        out, before = [], self.price(p).amount
        for q in sorted({it.min_qty for _, _, it in self._candidates(p, None, Decimal("Infinity"), Decimal("Infinity"))} if self.lists else ()):
            amount = self.price(p, q).amount if q > 1 else before
            if amount is not None and amount != before:
                out.append((q, amount))
                before = amount
        return out


def base_unit_floor(p: Product, factor) -> Decimal | None:
    return money(p.min_price * factor) if p.min_price is not None else None


def public(rule: dict) -> dict:
    """The rule for people who may not see costs: a price made from the cost, together with its percentage, gives the cost away."""
    return {k: v for k, v in rule.items() if k != "value"} if rule.get("method") in ("markup", "margin") else rule
