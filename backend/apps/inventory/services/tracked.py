"""Batches and serial numbers on a sale: what the invoice line remembers, and how it comes back."""
from calendar import monthrange
from datetime import date
from decimal import Decimal

from apps.core.errors import DomainError
from apps.inventory.models import Batch, Serial
from apps.inventory.services.stock import clean_serial, find_serial

ZERO = Decimal("0")


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    return date(d.year + y, m + 1, min(d.day, monthrange(d.year + y, m + 1)[1]))


def warranty_end(product, sold_on) -> date | None:
    return add_months(sold_on, product.warranty_months) if product.warranty_months else None


def of_product(serials, product) -> list[Serial]:
    """The scanned numbers that belong to this product (a bundle can hold several)."""
    out = []
    for text in serials:
        s = find_serial(text)
        if s is None:
            raise DomainError(code="serial_unknown", details={"serial": str(text)[:60]})
        if s.product_id == product.id:
            out.append(s)
    return out


def snapshot(move, product, today) -> dict:
    until = warranty_end(product, today)
    return {"batches": [{"id": b.id, "number": b.number, "expires_on": b.expires_on.isoformat() if b.expires_on else None, "qty": str(q)}
                        for b, q in move.took_batches],
            "serials": [{"id": s.id, "serial": s.serial, "serial2": s.serial2, "warranty_until": until.isoformat() if until else None} for s in move.took_serials]}


def sold(pieces, line, today):
    for s, product in pieces:
        Serial.objects.filter(id=s.id).update(sold_line=line, sold_on=today, warranty_until=warranty_end(product, today))


def batches_back(rows, skip: Decimal, qty: Decimal) -> list[dict]:
    """The batches the goods came from, after what was already returned. What had no batch comes back without one."""
    out = []
    for r in rows or ():
        q = Decimal(r["qty"])
        used = min(q, skip)
        skip, q = skip - used, q - used
        take = min(q, qty)
        if take > 0:
            out.append({"batch": Batch.objects.get(id=r["id"]), "qty": take})
            qty -= take
    return out


def serials_back(rows, line, qty: Decimal, given) -> list[Serial]:
    """Which pieces came back: those named, or all of them when everything still out comes back. A piece given under warranty in
    place of a sold one counts as sold on that line, so what matters is where each piece belongs now, not the list of the day."""
    if not rows:
        return []
    out = list(Serial.objects.select_for_update().filter(sold_line=line, product__in=Serial.objects.filter(id__in=[r["id"] for r in rows]).values("product_id"), status=Serial.Status.SOLD).order_by("id"))
    ours = [s for s in out if s.bought_back]              # bought again from the customer: no longer theirs to return
    out = [s for s in out if not s.bought_back]
    if ours and (len(out) < qty or {clean_serial(x) for x in given or ()} & {n for s in ours for n in (s.serial, s.serial2) if n}):
        raise DomainError(code="serial_bought_back", details={"serial": ours[0].serial})
    if given:
        ids = {s.id for s in (find_serial(x) for x in given) if s}
        chosen = [s for s in out if s.id in ids]
        if not len(chosen) == len(ids) == len(given):
            raise DomainError(code="serial_unknown", details={"serial": ", ".join(map(str, given))[:200]})
        out = chosen
    if len(out) != qty:
        raise DomainError(code="serials_required", details={"product": line.name_ar, "qty": str(qty), "given": len(out)})
    return out
