"""Cash rounding (D-024). The smallest coin in use is 5 fils, so the cash part of a sale is taken to the nearest 5 fils.
The invoice does not change: Payment.amount is the cash that moved, Payment.rounding the part of it that is rounding, and
amount - rounding is what the payment settles. Off until the company turns it on (SalonSettings.cash_rounding)."""
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import F, Sum

from apps.core.errors import DomainError
from apps.core.money import money

ZERO, STEP = Decimal("0.000"), Decimal("0.005")
SETTLED = F("amount") - F("rounding")


def nearest(amount: Decimal) -> Decimal:
    return money((amount / STEP).quantize(Decimal(1), ROUND_HALF_UP) * STEP)


def enabled() -> bool:
    from apps.tenancy.models import SalonSettings
    s = SalonSettings.objects.first()
    return bool(s and s.cash_rounding)


def check(payments, *, closes: bool, offline=None) -> None:
    """The till says how much of the cash is rounding; here it is worked out again. Only the cash that finishes the invoice is
    rounded. Without internet the cash has already changed hands, so there the setting only sends the receipt to a manager."""
    rows = [p for p in payments if money(p.rounding)]
    if not rows:
        return      # a till that does not round yet takes the exact amount, as before
    due = sum((p.settled for p in payments if p.method == "cash"), ZERO)
    if len(rows) > 1 or rows[0].method != "cash" or money(rows[0].amount) <= 0 or due < STEP or money(rows[0].rounding) != nearest(due) - due:
        raise DomainError(code="cash_rounding_wrong")
    if offline is not None:
        if not enabled():
            offline.flags.append("cash_rounding_off")
    elif not closes:
        raise DomainError(code="cash_rounding_wrong")
    elif not enabled():
        raise DomainError(code="cash_rounding_off")


def cash_back(inv, due: Decimal) -> Decimal:
    """The cash to hand over when `due` of this invoice goes back in cash. Counted over all its cash refunds together, so
    several returns never add up to more or less than one return would; an invoice paid only in cash gives back exactly the
    cash it took. It can be zero: the last 2 fils of a sale that was rounded down were never paid."""
    if not enabled() and not inv.payments.exclude(rounding=0).exists():
        return due

    def total(what, **by):
        return inv.payments.filter(**by).aggregate(s=Sum(what))["s"] or ZERO
    given, settled = total("amount", method="cash", direction="out"), total(SETTLED, method="cash", direction="out") + due
    cash = nearest(settled) - given
    if not inv.payments.exclude(method="cash").exists():
        left = total("amount", method="cash", direction="in") - given
        cash = left if not inv.tip and settled == total(SETTLED, direction="in") else min(cash, left)
    cash = money(max(cash, ZERO))
    return cash if abs(cash - due) < STEP else due
