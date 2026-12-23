"""Money helpers. KWD has 3 decimal places (fils). Floats are never accepted."""
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation

KWD_PLACES = Decimal("0.001")
COST_PLACES = Decimal("0.000001")
QTY_PLACES = Decimal("0.0001")


class MoneyError(ValueError):
    pass


def _to_decimal(value) -> Decimal:
    if isinstance(value, float):
        raise MoneyError("Floats are not allowed for money; pass str or Decimal.")
    if isinstance(value, bool):
        raise MoneyError("Booleans are not money.")
    try:
        return Decimal(value) if not isinstance(value, Decimal) else value
    except (InvalidOperation, TypeError) as exc:
        raise MoneyError(f"Invalid amount: {value!r}") from exc


def money(value) -> Decimal:
    """Round to 3 decimals (fils), half-up."""
    d = _to_decimal(value)
    if not d.is_finite():
        raise MoneyError("Amount must be finite.")
    return d.quantize(KWD_PLACES, rounding=ROUND_HALF_UP)


def qty_number(value) -> int | float:
    """A quantity for display and JSON: 2 for 2.000, 1.25 for 1.250. Never used to calculate."""
    d = _to_decimal(value or 0)
    return int(d) if d == d.to_integral_value() else float(d)


def qty_text(value) -> str:
    """The exact quantity as text, without padding zeros."""
    d = _to_decimal(value or 0).normalize()
    return format(d if d.as_tuple().exponent <= 0 else d.quantize(Decimal("1")), "f")


def cost(value) -> Decimal:
    return _to_decimal(value).quantize(COST_PLACES, rounding=ROUND_HALF_UP)


def allocate(total, weights) -> list[Decimal]:
    """Split `total` proportionally to `weights`. Each part is the difference between two rounded running totals, so the sum is
    exact, no part has the wrong sign, and no part is more than its weight while `total` is not more than all of them."""
    total = money(total)
    weights = [_to_decimal(w) for w in weights]
    if not weights:
        raise MoneyError("No weights to allocate to.")
    wsum = sum(weights)
    if wsum <= 0:
        raise MoneyError("Weights must sum to a positive number.")
    parts, run, done = [], Decimal("0"), Decimal("0")
    for i, w in enumerate(weights, start=1):
        run += w
        upto = total if i == len(weights) else (total * run / wsum).quantize(KWD_PLACES, rounding=ROUND_DOWN)
        parts.append(upto - done)
        done = upto
    return parts
