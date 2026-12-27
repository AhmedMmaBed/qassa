"""Gift cards. Selling one is money owed in goods (GIFT_CARDS), spending it settles the bill; every change is an entry.
Whoever has the code has the money: it can be read for a day, to print or send it, then only its hash is kept."""
import hashlib
import secrets
from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.secrets import decrypt, encrypt
from apps.core.throttling import Misses
from apps.features.services import resolve
from apps.pos.models import GiftCard, GiftCardEntry

ZERO = Decimal("0.000")
SHORTEST = 10        # of a printed card's own number
READABLE = timedelta(hours=24)
LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"     # nothing that reads like something else


def normal(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def digest(tenant_id: int, code: str) -> str:
    return hashlib.sha256(f"gift-card:{tenant_id}:{normal(code)}".encode()).hexdigest()     # not tied to SECRET_KEY: changing it must not kill the cards


def new_code() -> str:
    raw = "".join(secrets.choice(LETTERS) for _ in range(16))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def balance(card) -> Decimal:
    return money(card.entries.aggregate(s=Sum("amount"))["s"] or ZERO)


def find(tenant_id: int, code: str, user, lock=False) -> GiftCard:
    """Codes that do not exist are counted per person, wherever they are typed: the check, a sale, a debt or an exchange."""
    wrong = Misses("gift", f"{tenant_id}:{user.id}", 15, 900)
    wrong.check()
    qs = GiftCard.objects.select_for_update(of=("self",)) if lock else GiftCard.objects.all()
    card = qs.filter(code_hash=digest(tenant_id, code)).first() if len(normal(code)) >= SHORTEST else None
    if card is None:
        wrong.add()
        raise DomainError(code="gift_card_unknown")
    return card


def _usable(card, legal_entity_id):
    if card.legal_entity_id != legal_entity_id:
        raise DomainError(code="gift_card_other_company")
    if card.status != GiftCard.Status.ACTIVE:
        raise DomainError(code="gift_card_not_active", details={"status": card.status})
    if card.expires_on and card.expires_on < business_date():
        raise DomainError(code="gift_card_expired", details={"on": card.expires_on.isoformat()})


def _create(*, code, line, **fields) -> GiftCard:
    tenant_id = fields["legal_entity"].tenant_id
    if code and len(normal(code)) < SHORTEST:
        raise DomainError(code="gift_card_code_short", details={"min": SHORTEST})
    digital, code = not code, normal(code) if code else new_code()
    try:
        with transaction.atomic():
            return GiftCard.objects.create(code_hash=digest(tenant_id, code), last4=normal(code)[-4:], digital=digital, sold_on_line=line,
                                           code_enc=encrypt(code) if digital else "", **fields)
    except IntegrityError:
        raise DomainError(code="gift_card_code_taken")


def issue(line, spec: dict, *, customer, user) -> GiftCard:
    """The card for a line just sold."""
    inv = line.invoice
    card = _create(code=spec.get("code", ""), line=line, legal_entity=inv.legal_entity, amount=line.line_total,
                         expires_on=spec.get("expires_on"), customer=customer, recipient=spec.get("recipient", "").strip(),
                         message=spec.get("message", "").strip(), created_by=user)
    GiftCardEntry.objects.create(card=card, kind="sold", amount=line.line_total, created_by=user)
    audit("gift_card.sold", tenant_id=card.tenant_id, actor=user, obj=card, data={"invoice": inv.number, "amount": str(card.amount), "last4": card.last4})
    return card


def read_code(card, user) -> str:
    """For printing or sending it, within a day of issue. Every reading is in the audit log."""
    code = decrypt(card.code_enc) if card.code_enc and card.status == GiftCard.Status.ACTIVE and timezone.now() - card.created_at < READABLE else ""
    if not code:
        raise DomainError(code="gift_card_code_gone")
    audit("gift_card.code_read", tenant_id=card.tenant_id, actor=user, obj=card, data={"last4": card.last4})
    return code


def forget_codes() -> int:
    """Daily, per company."""
    return GiftCard.objects.filter(created_at__lt=timezone.now() - READABLE).exclude(code_enc="").update(code_enc="")


def take(code: str, amount, legal_entity_id: int, tenant_id: int, branch_id: int, user) -> GiftCard:
    """Check that the card covers the amount. The card stays locked until the sale commits, so it cannot be spent twice."""
    resolve.require(tenant_id, "gift_cards", branch_id=branch_id)
    card = find(tenant_id, code, user, lock=True)
    _usable(card, legal_entity_id)
    if (have := balance(card)) < amount:
        raise DomainError(code="gift_card_not_enough", details={"balance": str(have)})
    return card


def spent(card, payment, user) -> None:
    GiftCardEntry.objects.create(card=card, kind="spent", amount=-payment.amount, payment=payment, created_by=user)


def paid_with(inv) -> list[tuple[GiftCard, Decimal]]:
    """The cards that paid this invoice, each with what has not been given back to it yet. Locked, in id order."""
    ids = GiftCardEntry.objects.filter(payment__invoice=inv).values_list("card_id", flat=True)
    out = []
    for card in GiftCard.objects.select_for_update(of=("self",)).filter(id__in=set(ids)).order_by("id"):
        left = -(card.entries.filter(payment__invoice=inv).aggregate(s=Sum("amount"))["s"] or ZERO)
        if left > 0:
            out.append((card, money(left)))
    return out


def refund(card, payment, user) -> GiftCard:
    """Goods paid with the card came back. Its balance grows even if it has expired or been blocked: the money is still the holder's,
    and a manager decides about the card. Returns the card that got it (its replacement, if it was replaced)."""
    while card.status == GiftCard.Status.VOID and hasattr(card, "replaced_by"):
        card = card.replaced_by
    GiftCardEntry.objects.create(card=card, kind="refund", amount=payment.amount, payment=payment, created_by=user)
    return card


def give_back(line, user) -> None:
    """The card itself is returned: only while nobody has used it."""
    card = GiftCard.objects.select_for_update().get(sold_on_line=line)
    if card.status == GiftCard.Status.VOID or balance(card) != card.amount or card.entries.count() != 1:
        raise DomainError(code="gift_card_used")
    GiftCardEntry.objects.create(card=card, kind="returned", amount=-card.amount, created_by=user)
    card.status = GiftCard.Status.VOID
    card.save(update_fields=["status"])


def set_status(card, status: str, reason: str, user) -> GiftCard:
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().get(id=card.id)
        if card.status == GiftCard.Status.VOID or status not in {"active", "blocked"}:
            raise DomainError(code="gift_card_not_active", details={"status": card.status})
        card.status = status
        card.save(update_fields=["status"])
        audit(f"gift_card.{'blocked' if status == 'blocked' else 'reopened'}", tenant_id=card.tenant_id, actor=user, obj=card, reason=reason, data={"last4": card.last4})
    return card


def extend(card, *, expires_on: date | None, reason: str, user) -> GiftCard:
    """A later last day (or none), so that money left or given back on an expired card can be spent. Never an earlier one."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().get(id=card.id)
        if card.status == GiftCard.Status.VOID:
            raise DomainError(code="gift_card_not_active", details={"status": card.status})
        if card.expires_on is None or (expires_on and (expires_on <= card.expires_on or expires_on < business_date())):
            raise DomainError(code="gift_card_extend_later")
        old, card.expires_on = card.expires_on, expires_on
        card.save(update_fields=["expires_on"])
        audit("gift_card.extended", tenant_id=card.tenant_id, actor=user, obj=card, reason=reason,
              data={"last4": card.last4, "from": old.isoformat(), "to": expires_on.isoformat() if expires_on else None})
    return card


def replace(card, *, code: str, reason: str, user) -> GiftCard:
    """A lost or damaged card: what is left moves to a new code and the old one is dead."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().get(id=card.id)
        left = balance(card)
        if card.status == GiftCard.Status.VOID or left <= 0:
            raise DomainError(code="gift_card_not_active", details={"status": card.status})
        new = _create(code=code, line=None, replaces=card, legal_entity=card.legal_entity, amount=left, expires_on=card.expires_on,
                             customer=card.customer, recipient=card.recipient, message=card.message, created_by=user)
        GiftCardEntry.objects.create(card=card, kind="moved", amount=-left, created_by=user)
        GiftCardEntry.objects.create(card=new, kind="moved", amount=left, created_by=user)
        card.status = GiftCard.Status.VOID
        card.save(update_fields=["status"])
        audit("gift_card.replaced", tenant_id=card.tenant_id, actor=user, obj=new, reason=reason, data={"old": card.last4, "new": new.last4, "amount": str(left)})
    return new


def expired_on(card, today: date | None = None) -> bool:
    return bool(card.expires_on and card.expires_on < (today or business_date()))
