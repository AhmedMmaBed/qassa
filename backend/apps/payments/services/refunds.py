"""Online refunds. A refund is posted (Payment out / deposit release) only when the payment company reports it done: in its answer,
later by a signed notice (KlickPay, wallet too low), or when we ask again (UPayments, sent every few hours)."""
import logging
from contextlib import contextmanager
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.models import OutboxEvent
from apps.core.money import money
from apps.core.services.infra import enqueue, outbox_handler
from apps.payments.models import OnlinePayment, OnlineRefund
from apps.payments.services import gateways, links
from apps.payments.services.transport import GatewayUnavailable, NoAnswer
from apps.tenancy.context import tenant_context

log = logging.getLogger(__name__)
WAITING = (OnlineRefund.Status.REQUESTED, OnlineRefund.Status.PENDING_BALANCE)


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
        # a refund that failed moved nothing: the whole amount is still a full refund
        full = amount == op.amount and not op.refunds.exclude(id=r.id).exclude(status=OnlineRefund.Status.FAILED).exists()
    try:
        answer = gateway.refund(acc, op, amount, full)
    except NoAnswer:
        # the company may have done it: it stays reserved and is never sent again by itself. Its notice, our asking, or a person settles it.
        answer = {"state": ""}
    except GatewayUnavailable as e:   # nothing was sent: free to try again
        _answer(r, OnlineRefund.Status.FAILED, detail=f"{NOT_SENT}: {e}")
        raise
    if answer["state"] == "success":
        _answer(r, OnlineRefund.Status.REQUESTED, reference=answer["reference"])
        try:
            apply_success(r)
        except Exception as e:   # the money has gone: an error here must not make the outbox send it again
            log.exception("refund %s went through but was not recorded", r.id)
            _answer(r, OnlineRefund.Status.REQUESTED, reference=answer["reference"], detail=f"refunded, not recorded: {e}")
    elif answer["state"]:
        _answer(r, OnlineRefund.Status.PENDING_BALANCE if answer["state"] == "pending" else OnlineRefund.Status.FAILED,
                reference=answer["reference"], detail=answer["detail"])
    r.refresh_from_db()
    if gateway.refund_done and r.status in WAITING:
        look(r, hours=4)
    audit("payments.refund_requested", tenant_id=op.tenant_id, actor=user, obj=r, data={"amount": str(amount), "status": r.status})
    return r


def _answer(r, status, *, reference="", detail="", of=(OnlineRefund.Status.REQUESTED,)) -> bool:
    """Record what came of a refund still waiting for its first answer. False when its webhook, or a person, was quicker."""
    return bool(OnlineRefund.objects.filter(id=r.id, status__in=of).update(
        status=status, detail=detail[:300], refund_reference=reference[:80],
        settled_at=timezone.now() if status == OnlineRefund.Status.FAILED else None))


IN_FLIGHT = timedelta(minutes=2)   # longer than a request to the company can take: until then the answer may still come
SENT_LATER = timedelta(days=1)     # a company that sends refunds every few hours: until then "not refunded" only means not yet


def for_a_person(r) -> bool:
    """Nobody settles this one by itself: no answer came, or a company that has to be asked has still not sent it after a day."""
    if r.status == OnlineRefund.Status.PENDING_BALANCE:
        return timezone.now() - r.created_at >= SENT_LATER and bool(gateways.of(links.account_of(r.online_payment)).refund_done)
    return r.status == OnlineRefund.Status.REQUESTED


def decide(r, action, *, user, reference="", note="") -> OnlineRefund:
    """Someone looked the refund up at the payment company. `done`: it went through. `not_done`: it did not, so the money is free again.
    `again`: send a failed deposit refund once more (an invoice's is asked for from the invoice)."""
    S = OnlineRefund.Status
    if action == "again":
        if r.status != S.FAILED or r.online_payment.purpose != OnlinePayment.Purpose.DEPOSIT:
            raise DomainError(code="refund_not_waiting")
        return request(r.online_payment, r.amount, reason=r.reason, user=user)
    acc = links.account_of(r.online_payment)
    asked = gateways.of(acc).refund_done
    if action == "not_done" and asked and r.status in WAITING:      # where the company can be asked, its word decides
        if timezone.now() - r.created_at < SENT_LATER:
            raise DomainError(code="refund_in_progress")
        if asked(acc, r.online_payment):
            return apply_success(r)
    with transaction.atomic():
        OnlinePayment.objects.select_for_update().get(id=r.online_payment_id)   # always the payment first, then its refund
        r = OnlineRefund.objects.select_for_update().get(id=r.id)
        if not for_a_person(r):
            raise DomainError(code="refund_not_waiting")
        if timezone.now() - r.created_at < IN_FLIGHT:
            raise DomainError(code="refund_in_progress")
        if action == "done":
            if OnlineRefund.objects.filter(refund_reference=reference).exclude(id=r.id).exists():
                raise DomainError(code="refund_reference_used")
            _answer(r, S.REQUESTED, reference=reference, detail=note, of=WAITING)
            apply_success(r)
        else:
            _answer(r, S.FAILED, detail=note, of=WAITING)
            if asked:      # the company may still send it: keep asking, so that it never goes out unseen
                look(r, hours=6)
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
        OnlinePayment.objects.select_for_update().get(id=r.online_payment_id)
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


def to_look_at():
    """Refunds the company may still tell us about: the waiting ones, and those that failed after they had been sent."""
    return OnlineRefund.objects.filter(Q(status__in=WAITING) | Q(status=OnlineRefund.Status.FAILED) & ~Q(detail__startswith=NOT_SENT))


@outbox_handler("refund.look")
def handle_look(ev):
    """Ask the company whether the refund went out. Not yet: ask again in a few hours; after three weeks a person has to.
    One recorded as not done is asked about for three weeks more."""
    with tenant_context(ev.tenant_id):
        r = to_look_at().select_related("online_payment").filter(id=ev.payload["refund_id"]).first()
        if r is None:
            return
        try:
            acc = links.account_of(r.online_payment)
            done = gateways.of(acc).refund_done(acc, r.online_payment)
        except DomainError:      # not reachable now: the same as not yet
            done = False
        if done:
            with _locked(r) as (r, op):
                # the company answers for the payment, not for one refund: when another one is under way or done, it is that one
                if r.status in WAITING or not op.refunds.exclude(id=r.id).exclude(status=OnlineRefund.Status.FAILED).exists():
                    _went_through(r, op)
        elif (timezone.now() - (r.settled_at or r.created_at)).days < LOOK_DAYS:
            if not OutboxEvent.objects.filter(topic="refund.look", tenant_id=r.tenant_id, payload__refund_id=r.id, available_at__gt=timezone.now()).exists():
                look(r, hours=6)
        else:
            OnlineRefund.objects.filter(id=r.id, status__in=WAITING).update(detail=f"not confirmed in {LOOK_DAYS} days: check the company's dashboard")


PAID_TWICE = "paid_twice"   # OnlineRefund.detail: the money went back although it had been given back another way
NOT_SENT = "not sent"       # how the detail of a refund that never left us begins


def _named_by(body: dict, event: str) -> OnlineRefund | None:
    """The refund a webhook speaks of: by its reference, else the only one of that payment whose answer never reached us, else
    (it did go through) the only one that someone had recorded as not done."""
    S = OnlineRefund.Status
    ref = str(body.get("refund_reference") or "")[:80]
    if not ref:
        return None
    ours = OnlineRefund.objects.filter(Q(online_payment__account=None) | Q(online_payment__account__provider=gateways.KLICKPAY))
    if r := ours.filter(refund_reference=ref).first():
        return r
    ids = {str(body.get(k)) for k in ("invoice_id", "payment_id", "invoice_token") if body.get(k)}
    unnamed = ours.filter(online_payment__gateway_id__in=ids, refund_reference="")
    found = list(unnamed.filter(status=S.REQUESTED)[:2])
    if not found and event == "refund.success":
        found = list(unnamed.filter(status=S.FAILED).exclude(detail__startswith=NOT_SENT)[:2])
    if len(found) != 1:
        log.warning("refund webhook %s matches no waiting refund", ref)
        return None
    return found[0]


def _given_back_already(r, op) -> bool:
    """A refund that had failed goes through after all: was its money given back another way in the meantime?"""
    if r.settled_at is None:   # it never failed, so its amount was reserved all along
        return False
    if op.purpose == OnlinePayment.Purpose.DEPOSIT:   # a deposit goes back once
        return op.refunds.exclude(id=r.id).exclude(status=OnlineRefund.Status.FAILED).exists()
    from apps.pos.services.sales import owed_to_customer
    reserved = r.amount if r.status in (OnlineRefund.Status.REQUESTED, OnlineRefund.Status.PENDING_BALANCE) else 0
    return r.amount > owed_to_customer(op.invoice) + reserved


@contextmanager
def _locked(r):
    """The payment first, as in request(), and the invoice, as for cash: nobody gives the same money back while we look."""
    from apps.pos.models import Invoice
    with transaction.atomic():
        op = OnlinePayment.objects.select_for_update().get(id=r.online_payment_id)
        if op.invoice_id:
            Invoice.objects.select_for_update().get(id=op.invoice_id)
        yield OnlineRefund.objects.select_for_update().get(id=r.id), op


def _went_through(r, op):
    """The money has gone whatever we think of it, so the books say so; someone has to get the second one back. Inside _locked()."""
    if r.status == OnlineRefund.Status.SUCCESS:
        return
    twice = _given_back_already(r, op)
    r.detail = PAID_TWICE if twice else ""
    r.save(update_fields=["detail"])
    apply_success(r)
    if twice:
        log.warning("refund %s went through after its money had been given back", r.id)
        audit("payments.refunded_twice", tenant_id=r.tenant_id, obj=r, data={"amount": str(r.amount), "reference": r.refund_reference})


def on_webhook(body: dict, event: str):
    S = OnlineRefund.Status
    r = _named_by(body, event)
    if r is None:
        return
    with _locked(r) as (r, op):
        if r.status == S.SUCCESS:
            return
        if not r.refund_reference:
            r.refund_reference = str(body["refund_reference"])[:80]
            r.save(update_fields=["refund_reference"])
        if event == "refund.success":
            _went_through(r, op)
        elif event == "refund.failed":
            r.status, r.detail, r.settled_at = S.FAILED, str(body.get("gateway_message") or "")[:300], timezone.now()
            r.save(update_fields=["status", "detail", "settled_at"])
        elif event == "refund.pending_balance":
            r.status = S.PENDING_BALANCE
            r.save(update_fields=["status"])
