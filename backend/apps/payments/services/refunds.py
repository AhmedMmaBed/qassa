"""Online refunds. A refund is posted (Payment out / deposit release) only when the payment company reports it done: in its answer,
later by a signed notice (KlickPay, wallet too low), or when we ask again (UPayments, sent every few hours)."""
from contextlib import contextmanager

from django.core.cache import cache
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.models import OutboxEvent
from apps.core.money import money
from apps.core.services.infra import enqueue, outbox_handler
from apps.payments.models import OnlinePayment, OnlineRefund
from apps.payments.services import gateways, links, upayments
from apps.tenancy.context import tenant_context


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


def had_its_refund(op) -> bool:
    """This payment's company takes one refund for each payment, and it has one."""
    return not gateways.of(links.account_of(op)).partial_refunds and op.refunds.exclude(status=OnlineRefund.Status.FAILED).exists()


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
        acc = links.account_of(op)
        gateway = gateways.of(acc)
        if had_its_refund(op):
            raise DomainError(code="refund_once_only")
        avail = refundable(op)   # recomputed UNDER the lock; counts requested/pending/success reservations
        if amount <= 0 or amount > avail:
            raise DomainError(code="refund_too_much", details={"refundable": str(avail)})
        # The reservation row (status=requested) is itself counted by refundable(), so the next
        # concurrent caller — which waits on the lock — sees this amount already taken.
        r = OnlineRefund.objects.create(online_payment=op, amount=amount, reason=reason[:200], created_by=user,
                                        idempotency_key=idempotency_key or "")
        full = amount == op.amount and not op.refunds.exclude(id=r.id).exists()
    answer = gateway.refund(acc, op, amount, full)
    r.refund_reference = answer["reference"][:80]
    if answer["state"] == "success":
        r.save(update_fields=["refund_reference"])
        apply_success(r)
    elif answer["state"] == "pending":
        r.status, r.detail = OnlineRefund.Status.PENDING_BALANCE, answer["detail"][:300]
        r.save(update_fields=["status", "detail", "refund_reference"])
        if acc.provider == "upayments":
            look(r, hours=4)
    else:
        r.status, r.detail, r.settled_at = OnlineRefund.Status.FAILED, answer["detail"][:300], timezone.now()
        r.save(update_fields=["status", "detail", "refund_reference", "settled_at"])
    audit("payments.refund_requested", tenant_id=op.tenant_id, actor=user, obj=r, data={"amount": str(amount), "status": r.status})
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


LOOK_DAYS = 21


def look(r, hours=0):
    enqueue("refund.look", {"refund_id": r.id}, tenant_id=r.tenant_id, delay_seconds=hours * 3600)


@outbox_handler("refund.look")
def handle_look(ev):
    """Ask UPayments whether the refund went out. Not yet: ask again in a few hours; after three weeks a person has to."""
    with tenant_context(ev.tenant_id):
        r = OnlineRefund.objects.select_related("online_payment").filter(id=ev.payload["refund_id"], status=OnlineRefund.Status.PENDING_BALANCE).first()
        if r is None:
            return
        try:
            done = upayments.refund_done(links.account_of(r.online_payment), r.online_payment)
        except DomainError:      # not reachable now: the same as not yet
            done = False
        if done:
            apply_success(r)
        elif (timezone.now() - r.created_at).days < LOOK_DAYS:
            if not OutboxEvent.objects.filter(topic="refund.look", tenant_id=r.tenant_id, payload__refund_id=r.id, available_at__gt=timezone.now()).exists():
                look(r, hours=6)
        else:
            r.detail = f"UPayments has not confirmed it in {LOOK_DAYS} days: check their dashboard"
            r.save(update_fields=["detail"])


def on_webhook(body: dict, event: str):
    ref = str(body.get("refund_reference") or "")
    r = OnlineRefund.objects.filter(refund_reference=ref).first() if ref else None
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
