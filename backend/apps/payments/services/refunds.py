"""Refunds through KlickPay. A refund is posted (Payment out / deposit release) only when KlickPay reports success,
either in the API answer or later by a signed refund webhook (pending wallet balance)."""
import logging
from contextlib import contextmanager
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.money import money
from apps.payments.models import GatewayAccount, OnlinePayment, OnlineRefund
from apps.payments.services import klickpay

log = logging.getLogger(__name__)


@contextmanager
def one_at_a_time(inv):
    """One refund at a time per invoice, online or from the drawer: two clicks could otherwise both pass the check."""
    lock = f"online-refund:{inv.tenant_id}:{inv.id}"
    if not cache.add(lock, 1, timeout=120):
        raise DomainError(code="refund_in_progress")
    try:
        yield
    finally:
        cache.delete(lock)


def refundable(op) -> "money":
    done = op.refunds.exclude(status=OnlineRefund.Status.FAILED).aggregate(s=Sum("amount"))["s"] or 0
    return money(op.amount - done)


def request(op, amount, *, reason, user=None, idempotency_key="") -> OnlineRefund:
    """Reserve and send a refund. Concurrency-safe: the payment row is locked while we re-check the
    refundable balance and write the reservation row, so parallel partial refunds (and double-clicks)
    can never together exceed the original payment. The external gateway call happens AFTER the lock
    is released, so a DB row lock is never held across network I/O."""
    amount = money(amount)
    with transaction.atomic():
        op = OnlinePayment.objects.select_for_update().get(id=op.id)
        if op.status != OnlinePayment.Status.PAID:
            raise DomainError(code="refund_not_paid")
        if idempotency_key:   # a retried request returns the first refund instead of reserving again
            existing = OnlineRefund.objects.filter(online_payment=op, idempotency_key=idempotency_key).first()
            if existing is not None:
                return existing
        avail = refundable(op)   # recomputed UNDER the lock; counts requested/pending/success reservations
        if amount <= 0 or amount > avail:
            raise DomainError(code="refund_too_much", details={"refundable": str(avail)})
        # The reservation row (status=requested) is itself counted by refundable(), so the next
        # concurrent caller — which waits on the lock — sees this amount already taken.
        r = OnlineRefund.objects.create(online_payment=op, amount=amount, reason=reason[:200], created_by=user,
                                        idempotency_key=idempotency_key or "")
        # a refund that failed moved nothing: the whole amount is still a full refund
        full = amount == op.amount and not op.refunds.exclude(id=r.id).exclude(status=OnlineRefund.Status.FAILED).exists()
    acc = GatewayAccount.objects.get()
    try:
        code, d = klickpay.refund(acc, op.gateway_id, amount, full=full)
    except klickpay.NoAnswer:
        # KlickPay may have done it: it stays reserved and is never sent again by itself. Its webhook, or a person, settles it.
        code, d = "", {}
    except klickpay.GatewayUnavailable as e:   # nothing was sent: free to try again
        _answer(r, OnlineRefund.Status.FAILED, detail=f"not sent: {e}")
        raise
    if code == "REFUND_SUCCESS":
        _answer(r, OnlineRefund.Status.REQUESTED, reference=str(d.get("refund_reference") or ""))
        try:
            apply_success(r)
        except Exception as e:   # the money has gone: an error here must not make the outbox send it again
            log.exception("refund %s went through but was not recorded", r.id)
            _answer(r, OnlineRefund.Status.REQUESTED, reference=str(d.get("refund_reference") or ""), detail=f"refunded, not recorded: {e}")
    elif code == "INSUFFICIENT_BALANCE":
        _answer(r, OnlineRefund.Status.PENDING_BALANCE, reference=str(d.get("refund_reference") or ""),
                detail=f"wallet short by {d.get('shortfall_amount', '?')} KWD")
    elif code:
        gw = d.get("gateway") or {}
        _answer(r, OnlineRefund.Status.FAILED, reference=str(d.get("refund_reference") or ""),
                detail=str(gw.get("message") or d.get("message") or code))
    r.refresh_from_db()
    audit("payments.refund_requested", tenant_id=op.tenant_id, actor=user, obj=r, data={"amount": str(amount), "status": r.status})
    return r


def _answer(r, status, *, reference="", detail="") -> bool:
    """Record what came of a refund still waiting for its first answer. False when its webhook, or a person, was quicker."""
    return bool(OnlineRefund.objects.filter(id=r.id, status=OnlineRefund.Status.REQUESTED).update(
        status=status, detail=detail[:300], refund_reference=reference[:80],
        settled_at=timezone.now() if status == OnlineRefund.Status.FAILED else None))


IN_FLIGHT = timedelta(minutes=2)   # longer than a request to KlickPay can take: until then the answer may still come


def decide(r, action, *, user, reference="", note="") -> OnlineRefund:
    """Someone looked the refund up at KlickPay. `done`: it went through. `not_done`: it did not, so the money is free again.
    `again`: send a failed deposit refund once more (an invoice's is asked for from the invoice)."""
    S = OnlineRefund.Status
    if action == "again":
        if r.status != S.FAILED or r.online_payment.purpose != OnlinePayment.Purpose.DEPOSIT:
            raise DomainError(code="refund_not_waiting")
        return request(r.online_payment, r.amount, reason=r.reason, user=user)
    with transaction.atomic():
        r = OnlineRefund.objects.select_for_update().get(id=r.id)
        if r.status != S.REQUESTED:
            raise DomainError(code="refund_not_waiting")
        if timezone.now() - r.created_at < IN_FLIGHT:
            raise DomainError(code="refund_in_progress")
        if action == "done":
            if OnlineRefund.objects.filter(refund_reference=reference).exclude(id=r.id).exists():
                raise DomainError(code="refund_reference_used")
            _answer(r, S.REQUESTED, reference=reference, detail=note)
            apply_success(r)
        else:
            _answer(r, S.FAILED, detail=note)
        audit("payments.refund_decided", tenant_id=r.tenant_id, actor=user, obj=r, reason=note,
              data={"action": action, "reference": reference, "amount": str(r.amount)})
    r.refresh_from_db()
    return r


def apply_success(r: OnlineRefund):
    """Post the money going back. Invoice: a refund payment (Dr AR / Cr gateway). Deposit: release the liability."""
    from apps.accounting.services.posting import Line, post_entry
    from apps.booking.models import Appointment
    from apps.pos.models import Payment
    from apps.pos.services import ledger
    with transaction.atomic():
        r = OnlineRefund.objects.select_for_update().select_related("online_payment").get(id=r.id)
        if r.status == OnlineRefund.Status.SUCCESS:
            return r
        op = r.online_payment
        today = timezone.localdate()
        if op.purpose == OnlinePayment.Purpose.INVOICE:
            inv = op.invoice
            pay = Payment.objects.create(branch_id=inv.branch_id, invoice=inv, direction="out", method=Payment.Method.ONLINE,
                                         amount=r.amount, reference=(r.refund_reference or op.gateway_id)[:60], business_date=today,
                                         received_by=r.created_by or op.created_by or inv.issued_by)
            ledger.post_payment(pay, inv, r.created_by)
            r.payment = pay
        else:
            appt = Appointment.objects.select_related("branch").get(id=op.appointment_id)
            post_entry(legal_entity_id=appt.branch.legal_entity_id, entry_date=today, kind="auto", branch_id=appt.branch_id,
                       source_type="payments.refund", source_id=str(r.id), event_type="deposit.refunded", memo=f"Deposit refund {op.reference}",
                       lines=[Line("CUSTOMER_DEPOSITS", debit=r.amount, branch_id=appt.branch_id),
                              *ledger.refund_lines(appt.branch.legal_entity_id, "GATEWAY_CLEARING", r.amount, today, appt.branch_id,
                                                   f"deposit {op.reference}")])
            Appointment.objects.filter(id=appt.id, deposit_status__in=["paid", "refunding"]).update(deposit_status="refunded")
        r.status, r.settled_at = OnlineRefund.Status.SUCCESS, timezone.now()
        r.save(update_fields=["status", "settled_at", "payment"])
    audit("payments.refunded", tenant_id=op.tenant_id, obj=r, data={"amount": str(r.amount)})
    return r


def _named_by(body: dict) -> OnlineRefund | None:
    """The refund a webhook speaks of: by its reference, else the only one of that payment whose answer never reached us."""
    ref = str(body.get("refund_reference") or "")[:80]
    if not ref:
        return None
    if r := OnlineRefund.objects.select_for_update().filter(refund_reference=ref).first():
        return r
    ids = {str(body.get(k)) for k in ("invoice_id", "payment_id", "invoice_token") if body.get(k)}
    waiting = list(OnlineRefund.objects.select_for_update().filter(online_payment__gateway_id__in=ids, status=OnlineRefund.Status.REQUESTED,
                                                                   refund_reference="")[:2])
    if len(waiting) != 1:
        log.warning("refund webhook %s matches no waiting refund", ref)
        return None
    _answer(waiting[0], OnlineRefund.Status.REQUESTED, reference=ref)
    waiting[0].refresh_from_db()
    return waiting[0]


def on_webhook(body: dict, event: str):
    with transaction.atomic():
        r = _named_by(body)
        if r is None or r.status == OnlineRefund.Status.SUCCESS:
            return
        if event == "refund.success":
            apply_success(r)
        elif event == "refund.failed":
            r.status, r.detail, r.settled_at = OnlineRefund.Status.FAILED, str(body.get("gateway_message") or "")[:300], timezone.now()
            r.save(update_fields=["status", "detail", "settled_at"])
        elif event == "refund.pending_balance":
            r.status = OnlineRefund.Status.PENDING_BALANCE
            r.save(update_fields=["status"])
