"""Works out which offers a cart gets, and by how much. One place, used by the quote and by the sale.

What it works on: the product lines of the cart after the cashier's own discount. Services, packages, gift cards, quotation
lines and lines whose price was typed over are left alone, and so are receipts printed offline (the till shows no offers then).

Order:
1. Offers that share pieces with nobody (combine = no) and offers that combine are tried together, highest priority first;
   between equal priorities, the one worth most to the customer now.
2. A piece that took part in a non-combining offer takes part in no other. Combining offers may meet on the same piece, each
   working on what the ones before it left.
3. Offers on the whole basket come after the offers on pieces, on the pieces still free for them.

Every saving is spread over all the pieces that earned it, by their price. "Buy 2 get 1" on 3 equal pieces takes a third off
each, so returning any of them gives back exactly its share and no free piece stays behind."""
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import ROUND_FLOOR, Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.errors import DomainError
from apps.core.money import allocate, money

ZERO = Decimal("0.000")
BASKET = {"basket_percent", "basket_amount"}


@dataclass(eq=False)
class Item:
    """One cart line as the engine sees it."""
    key: int
    product: object
    qty: Decimal                  # pieces as sold (a carton is one piece)
    factor: Decimal               # stock units in a piece
    net: Decimal                  # after the cashier's discount
    room: Decimal | None          # how far down it may go before its minimum price; None = no minimum
    special: bool                 # its price came from a price list or wholesale
    cats: tuple = ()
    taken: Decimal = ZERO         # pieces used up by non-combining offers
    shared: Decimal = ZERO        # pieces touched by combining offers
    shared_off: Decimal = ZERO
    off: Decimal = ZERO
    offers: list = field(default_factory=list)

    @property
    def unit(self) -> Decimal:
        return self.net / self.qty

    def free(self, combine) -> Decimal:
        return self.qty - self.taken if combine else self.qty - self.taken - self.shared

    def price(self, combine) -> Decimal:
        """What a free piece costs now."""
        free = self.free(combine)
        if free <= 0:
            return Decimal("0")
        return self.unit - self.shared_off / free if combine else self.unit


def matches(rows, product, cats) -> bool:
    ids = {product.id, product.parent_id}
    return any((r.product_id and r.product_id in ids) or (r.category_id and r.category_id in cats)
               or (r.brand_id and r.brand_id == product.brand_id) for r in rows)


def _matches(rows, it: Item) -> bool:
    return matches(rows, it.product, it.cats)


class Offers:
    """The offers open to this customer, here and now."""

    def __init__(self, branch, customer=None, at=None, coupon=None, lock=False):
        from apps.features.services.resolve import resolve
        from apps.loyalty.models import Promotion
        self.customer, self.coupon = customer, coupon
        usable = resolve(branch.tenant_id, branch.id).usable
        self.offers, self.rows, self.left = [], {}, {}
        if "promotions" not in usable:
            if coupon is not None and coupon.promotion_id:
                raise DomainError(code="coupon_invalid")
            return
        now = timezone.localtime(at or timezone.now())
        group = customer.group_id if customer is not None and "customer_groups" in usable else None
        found = [p for p in Promotion.objects.filter(is_active=True).filter(Q(valid_from__isnull=True) | Q(valid_from__lte=now.date()))
                 .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=now.date() - timedelta(days=1))).prefetch_related("items")
                 if self._open(p, now) and (not p.branches or branch.id in p.branches) and (not p.customer_groups or group in p.customer_groups)
                 and (p.with_coupon or coupon is None or coupon.promotion_id == p.id)
                 and (not p.needs_code or (coupon is not None and coupon.promotion_id == p.id))
                 and (p.max_uses_per_customer is None or customer is not None)]
        limited = sorted(p.id for p in found if p.limited)
        if lock and limited:    # two tills cannot both take the last use: one row lock per limited offer, always in id order
            list(Promotion.objects.select_for_update().filter(id__in=limited).order_by("id").values_list("id", flat=True))
        for p in found:
            room = self._room(p) if p.limited else None
            if room is not None and room <= 0:
                continue
            self.left[p.id] = room
            self.rows[p.id] = {r: [x for x in p.items.all() if x.role == r] for r in ("in", "get", "out")}
            self.offers.append(p)

    @staticmethod
    def _open(p, now) -> bool:
        day, t = now.date(), now.time()
        if p.time_from is not None:
            if p.time_from <= p.time_to:
                if not p.time_from <= t < p.time_to:
                    return False
            elif t < p.time_to:          # past midnight: still the evening before
                day -= timedelta(days=1)
            elif t < p.time_from:
                return False
        return ((p.valid_from is None or p.valid_from <= day) and (p.valid_to is None or day <= p.valid_to)
                and (not p.weekdays or day.weekday() in p.weekdays))

    def _room(self, p) -> Decimal | None:
        """None: no budget. Otherwise what the budget still has; 0 also when its uses are finished."""
        uses = p.uses.all()
        if p.max_uses is not None and (uses.aggregate(s=Sum("uses"))["s"] or 0) >= p.max_uses:
            return ZERO
        if p.max_uses_per_customer is not None and (uses.filter(customer_id__in=self.customer.all_ids).aggregate(s=Sum("uses"))["s"] or 0) >= p.max_uses_per_customer:
            return ZERO
        return None if p.budget is None else money(p.budget - (uses.aggregate(s=Sum("discount"))["s"] or ZERO))

    # ---------- choosing ----------
    def apply(self, items: list[Item]) -> list[dict]:
        """Marks the items and returns [{promotion, amount}] in the order applied."""
        if not self.offers or not items:
            return []
        if any(r.category_id for rows in self.rows.values() for x in rows.values() for r in x):
            from apps.inventory.models import ProductCategory
            parents = dict(ProductCategory.objects.values_list("id", "parent_id"))
            for it in items:
                chain, c = [], it.product.category_id
                while c and c not in chain:
                    chain.append(c)
                    c = parents.get(c)
                it.cats = tuple(chain)
        self.cart = money(sum((it.net for it in items), ZERO))
        done = []
        for basket in (False, True):
            waiting = [p for p in self.offers if (p.kind in BASKET) == basket]
            while waiting:
                top = max(p.priority for p in waiting)
                tried = [(self._plan(p, items), p) for p in waiting if p.priority == top]
                tried = [(plan, p) for plan, p in tried if plan]
                if not tried:
                    waiting = [p for p in waiting if p.priority != top]
                    continue
                plan, p = max(tried, key=lambda x: (sum(a for _, _, a in x[0]), -x[1].id))
                waiting.remove(p)
                for it, pieces, amount in plan:
                    if p.combine:
                        it.shared, it.shared_off = max(it.shared, pieces), it.shared_off + amount
                    else:
                        it.taken += pieces
                    it.off += amount
                    if amount:
                        it.offers.append({"id": p.id, "name_ar": p.name_ar, "name_en": p.name_en, "amount": str(amount)})
                done.append({"promotion": p, "amount": money(sum((a for _, _, a in plan), ZERO))})
        return done

    # ---------- what one offer gives ----------
    def _plan(self, p, items) -> list[tuple]:
        """[(item, pieces used, discount)], or [] when it gives nothing."""
        rows = self.rows[p.id]
        if self.cart < p.min_total:
            return []
        pool = [it for it in items if it.free(p.combine) > 0 and it.price(p.combine) > 0 and (p.on_special_price or not it.special)
                and not _matches(rows["out"], it)]
        mine = [it for it in pool if not rows["in"] or _matches(rows["in"], it)]
        if sum((it.free(p.combine) * it.factor for it in mine), ZERO) < p.min_qty:
            return []
        used, total = getattr(self, f"_{p.kind}")(p, mine, pool, rows)
        total = money(total)
        if p.max_discount is not None:
            total = min(total, p.max_discount)
        if self.left[p.id] is not None:
            total = min(total, self.left[p.id])
        if total <= 0 or not used:
            return []
        out = []
        for (it, pieces), share in zip(used, allocate(total, [it.price(p.combine) * n for it, n in used])):
            most = money(it.price(p.combine) * pieces)
            if not p.below_minimum and it.room is not None:
                most = min(most, it.room - it.off)
            out.append((it, pieces, max(min(share, most, it.net - it.off), ZERO)))
        return out if sum(a for _, _, a in out) > 0 else []

    def _all(self, p, mine):
        return [(it, it.free(p.combine)) for it in mine]

    def _percent(self, p, mine, pool, rows):
        used = self._all(p, mine)
        return used, sum((it.price(p.combine) * n for it, n in used), ZERO) * p.value / 100

    _basket_percent = _percent

    def _basket_amount(self, p, mine, pool, rows):
        used = self._all(p, mine)
        return used, min(p.value, sum((it.price(p.combine) * n for it, n in used), ZERO))

    def _amount(self, p, mine, pool, rows):
        used = self._all(p, mine)
        return used, sum((min(p.value * it.factor, it.price(p.combine)) * n for it, n in used), ZERO)

    def _price(self, p, mine, pool, rows):
        used = [(it, n) for it, n in self._all(p, mine) if it.price(p.combine) > p.value * it.factor]
        return used, sum(((it.price(p.combine) - p.value * it.factor) * n for it, n in used), ZERO)

    # whole pieces only from here on: nobody buys two of 1.250 kg
    def _pieces(self, p, items, dearest=True):
        out = [(it, it.free(p.combine).to_integral_value(ROUND_FLOOR)) for it in items]
        return sorted([x for x in out if x[1] > 0], key=lambda x: (x[0].price(p.combine), -x[0].key), reverse=dearest)

    @staticmethod
    def _take(pieces, n):
        """The first n pieces, and what is left after them."""
        got, rest = [], []
        for it, have in pieces:
            k = min(have, n)
            n -= k
            if k:
                got.append((it, k))
            if have - k:
                rest.append((it, have - k))
        return got, rest

    @staticmethod
    def _join(*parts):
        out = {}
        for it, n in (x for part in parts for x in part):
            out[it.key] = (it, out.get(it.key, (it, ZERO))[1] + n)
        return list(out.values())

    def _times(self, p, n):
        return min(n, p.max_times) if p.max_times else n

    def _buy_get(self, p, mine, pool, rows):
        if rows["get"]:      # the gift is something else
            gifts = self._pieces(p, [it for it in pool if _matches(rows["get"], it)], dearest=False)
            keys = {it.key for it, _ in gifts}
            buys = self._pieces(p, [it for it in mine if it.key not in keys])
            times = self._times(p, int(sum(n for _, n in buys)) // p.buy_qty)
            got, _ = self._take(gifts, times * p.get_qty)
            times = -(-int(sum(n for _, n in got)) // p.get_qty)      # fewer gifts in the cart than earned: only the pieces behind them are used
            paid, _ = self._take(buys, times * p.buy_qty)
        else:                # the cheapest of the same goods are the gift
            pieces = self._pieces(p, mine)
            times = self._times(p, int(sum(n for _, n in pieces)) // (p.buy_qty + p.get_qty))
            chosen, _ = self._take(pieces, times * (p.buy_qty + p.get_qty))
            got, paid = self._take(chosen[::-1], times * p.get_qty)
        return self._join(paid, got) if got else [], sum((it.price(p.combine) * n for it, n in got), ZERO) * p.value / 100

    def _mix(self, p, mine, pool, rows):
        pieces, used, saved = self._pieces(p, mine), [], ZERO
        for _ in range(self._times(p, int(sum(n for _, n in pieces)) // p.buy_qty)):
            group, pieces = self._take(pieces, p.buy_qty)
            gain = sum((it.price(p.combine) * n for it, n in group), ZERO) - p.value
            if gain <= 0:    # the groups after it are cheaper still
                break
            used, saved = self._join(used, group), saved + gain
        return used, saved

    def _bundle(self, p, mine, pool, rows):
        left, times, picks = self._pieces(p, mine), None, []
        for r in rows["in"]:
            have = [(it, n) for it, n in left if _matches([r], it)]
            k = int(sum(n for _, n in have)) // r.qty
            times = k if times is None else min(times, k)
            picks.append((r, have))
            left = [x for x in left if x not in have]        # one piece fills one place in the set
        times = self._times(p, times or 0)
        if not times:
            return [], ZERO
        used = self._join(*[self._take(have, times * r.qty)[0] for r, have in picks])
        return used, sum((it.price(p.combine) * n for it, n in used), ZERO) - p.value * times


def record(invoice, applied) -> None:
    from apps.loyalty.models import PromotionUse
    for a in applied:
        if a["amount"] > 0:
            PromotionUse.objects.create(promotion=a["promotion"], invoice=invoice, customer=invoice.customer, discount=a["amount"])


def lock_for_return(invoice) -> list:
    """Call before the return touches the stock: the same lock order as a sale (offers, then stock)."""
    from apps.loyalty.models import Promotion
    uses = list(invoice.promotion_uses.filter(credit_note__isnull=True).select_related("promotion").order_by("promotion_id"))
    limited = [u.promotion_id for u in uses if u.promotion.limited]
    if limited:
        list(Promotion.objects.select_for_update().filter(id__in=limited).order_by("id").values_list("id", flat=True))
    return uses


def reverse_for_return(invoice, credit_note, credited, uses) -> None:
    """Give back to the offer's budget the share of its discount that sat on what came back; its use too once all of it came back.
    `credited` includes this credit note."""
    from apps.loyalty.models import PromotionUse
    if not uses or not invoice.total:
        return
    whole = credited >= invoice.total
    for u in uses:
        back = -(PromotionUse.objects.filter(invoice=invoice, promotion_id=u.promotion_id, credit_note__isnull=False).aggregate(s=Sum("discount"))["s"] or ZERO)
        due = u.discount if whole else money(u.discount * credited / invoice.total)
        if due > back or whole:
            PromotionUse.objects.create(promotion_id=u.promotion_id, invoice=invoice, credit_note=credit_note, customer_id=u.customer_id,
                                        uses=-1 if whole else 0, discount=-money(due - back))
