"""Payment links for invoices, and turning a payment company's confirmation into a real receipt on the invoice.

Nothing is recorded as paid from a redirect or a webhook alone: both only trigger a status check, and the
receipt is written only when the company reports the link paid for exactly the amount we asked (D-017)."""
import hashlib
import hmac
import logging
import secrets
import time

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.services.infra import enqueue, outbox_handler
from apps.payments.models import GatewayAccount, GatewayEvent, OnlinePayment
from apps.payments.services import gateways
from apps.tenancy.context import tenant_context

log = logging.getLogger("qassa.klickpay")
LINK_MINUTES = 25 * 60   # the same link is given out again for 24 hours
SIGNATURE_WINDOW = 300   # seconds, as KlickPay recommends
FAILED = {gateways.DECLINED: OnlinePayment.Status.DECLINED, gateways.FAILED: OnlinePayment.Status.FAILED, gateways.VOIDED: OnlinePayment.Status.VOIDED}


def hook_url(acc) -> str:
    return f"{settings.QASSA['PUBLIC_ADMIN_URL'].rstrip('/')}/api/v1/payments/{acc.provider}/webhook/{acc.webhook_token}" if acc.webhook_token else ""


def chosen_account() -> GatewayAccount | None:
    return GatewayAccount.objects.filter(chosen=True).first()


def account_of(op) -> GatewayAccount:
    """The account the payment was made with, whatever the company chose since."""
    return op.account if op.account_id else GatewayAccount.objects.get(provider=gateways.KLICKPAY)


def choose(acc):
    """New links are made with this account from now on. The booking-deposit policy is the company's, so it moves along."""
    with transaction.atomic():
        before = next((a for a in GatewayAccount.objects.select_for_update().order_by("id") if a.chosen), None)
        if before is None or before.id != acc.id:
            GatewayAccount.objects.filter(chosen=True).update(chosen=False)
            keep = {k: getattr(before or acc, k) for k in ("deposit_mode", "deposit_value", "deposit_refund_hours", "deposit_hold_minutes")}
            GatewayAccount.objects.filter(id=acc.id).update(chosen=True, **keep)
    acc.refresh_from_db()


def active_account() -> GatewayAccount:
    from apps.features.services import resolve
    from apps.tenancy.context import get_tenant_id
    from apps.tenancy.services.training import in_training
    if in_training(get_tenant_id()):
        raise DomainError(code="training_no_online_payment")
    resolve.require(get_tenant_id(), "online_payments")
    acc = chosen_account()
    if acc is None or acc.status != GatewayAccount.Status.ACTIVE:
        raise DomainError(code="gateway_not_active")
    if gateways.sandbox_on_live(acc):
        raise DomainError(code="gateway_sandbox_on_live")
    return acc


def create_invoice_link(inv, user) -> OnlinePayment:
    from apps.pos.services.sales import invoice_state
    acc = active_account()
    balance = invoice_state(inv)["balance"]
    if balance <= 0:
        raise DomainError(code="invoice_settled")
    if inv.customer is None:
        raise DomainError(code="invoice_no_customer")
    open_link = OnlinePayment.objects.filter(invoice=inv, status=OnlinePayment.Status.CREATED, amount=balance, account=acc).order_by("-id").first()
    if open_link and (timezone.now() - open_link.created_at).total_seconds() < 24 * 3600:
        return open_link   # the same unpaid link again, not a second charge
    ref = f"Q{inv.tenant_id}-{secrets.token_hex(6).upper()}"
    base = settings.QASSA["PUBLIC_ADMIN_URL"].rstrip("/")
    c = inv.customer
    email = c.email or f"no-reply@{settings.TENANT_BASE_DOMAIN}"   # KlickPay requires one; confirm this with them (D-017)
    whole = {ln.id: ln.qty == ln.qty.to_integral_value() for ln in inv.lines.all()}   # the gateway takes whole quantities only
    items = [{"item_code": str(ln.id), "item_name": ln.name_ar[:100] or inv.number, "item_quantity": int(ln.qty) if whole[ln.id] else 1,
              "item_unit_price": float(ln.unit_price if whole[ln.id] else ln.line_total), "item_total_price": float(ln.line_total), "item_currency": "KWD"}
             for ln in inv.lines.all()] if balance == inv.total else [
        {"item_code": inv.number, "item_name": inv.number, "item_quantity": 1, "item_unit_price": float(balance),
         "item_total_price": float(balance), "item_currency": "KWD"}]
    d = gateways.of(acc).create_link(acc, reference=ref, amount=balance, client_name=c.full_name[:100], client_email=email,
                             client_phone=c.phone[-8:] if c.phone.startswith("965") else c.phone,
                             success=f"{base}/pay/{ref}", error=f"{base}/pay/{ref}", items=items, hook=hook_url(acc), minutes=LINK_MINUTES)
    op = OnlinePayment.objects.create(reference=ref, invoice=inv, amount=balance, account=acc, gateway_id=str(d["payment_id"]),
                                      payment_url=d["payment_url"], created_by=user)
    look_later(op)
    audit("payments.link_created", tenant_id=inv.tenant_id, actor=user, obj=op, data={"invoice": inv.number, "amount": str(balance)})
    return op


def request_check(op):
    enqueue("klickpay.confirm", {"online_payment_id": op.id}, tenant_id=op.tenant_id)


def look_later(op):
    """A notice can get lost and not every company sends it again: ask by ourselves while the link can be paid, and once after it."""
    for minutes in (20, 180, 26 * 60):
        enqueue("klickpay.confirm", {"online_payment_id": op.id}, tenant_id=op.tenant_id, delay_seconds=minutes * 60)


def confirm(op) -> OnlinePayment:
    """Ask the payment company, then apply. Safe to call any number of times. A failed or released payment is asked about again:
    money that arrived must never be ignored."""
    if op.status not in OnlinePayment.PAYABLE:
        return op
    acc = account_of(op)
    found = gateways.of(acc).status(acc, op)
    op.method = found["method"][:30]
    if found["order"] and found["order"] != op.gateway_order:
        op.gateway_order = found["order"][:80]
        op.save(update_fields=["gateway_order"])
    if found["state"] == gateways.PAID and gateways.sandbox_on_live(acc):     # a link from before the account was closed here
        OnlinePayment.objects.filter(id=op.id, status__in=OnlinePayment.PAYABLE).update(
            status=OnlinePayment.Status.NEEDS_REVIEW, detail="test payment on the live site: no money came in", method=op.method, settled_at=timezone.now())
        op.refresh_from_db()
    elif found["state"] == gateways.PAID:
        amount = gateways.amount_of(found["amount"])
        if op.purpose == OnlinePayment.Purpose.DEPOSIT:
            from apps.payments.services import deposits
            return deposits.apply_paid(op, amount, op.method)
        return _apply_paid(op, amount, op.method)
    if found["state"] in FAILED:
        # only while it is open: a payment recorded meanwhile stays paid
        OnlinePayment.objects.filter(id=op.id, status=OnlinePayment.Status.CREATED).update(
            status=FAILED[found["state"]], detail=found["detail"][:300], method=op.method, settled_at=timezone.now())
        op.refresh_from_db()
    return op


def _apply_paid(op, amount, method="") -> OnlinePayment:
    from apps.loyalty.services import points as pts
    from apps.pos.models import Invoice, Payment
    from apps.pos.services import bad_debts, ledger
    from apps.pos.services.sales import fully_paid, invoice_state
    with transaction.atomic():
        op = OnlinePayment.objects.select_for_update().get(id=op.id)
        if op.status not in OnlinePayment.PAYABLE:
            return op
        inv = Invoice.objects.select_for_update().get(id=op.invoice_id)
        state = invoice_state(inv)
        balance = state["balance"]
        op.settled_at, op.method = timezone.now(), method
        if amount != op.amount or amount > balance + state["written_off"]:      # a link sent before the debt was written off can still be paid
            # never invent a receipt: someone must look (refund or record by hand)
            op.status = OnlinePayment.Status.NEEDS_REVIEW
            op.detail = f"paid {amount}; asked {op.amount}; invoice balance {balance}"
            op.save(update_fields=["status", "detail", "method", "settled_at"])
            audit("payments.needs_review", tenant_id=op.tenant_id, obj=op, data={"detail": op.detail})
            return op
        pay = Payment.objects.create(branch_id=inv.branch_id, invoice=inv, direction="in", method=Payment.Method.ONLINE,
                                     amount=amount, reference=op.gateway_id[:60], business_date=timezone.localdate(),
                                     received_by=op.created_by)
        ledger.post_payment(pay, inv, op.created_by)
        bad_debts.recovered(inv, [pay], balance, user=op.created_by)
        op.status, op.payment, op.detail = OnlinePayment.Status.PAID, pay, ""
        op.save(update_fields=["status", "payment", "detail", "method", "settled_at"])
        if inv.customer_id and fully_paid(inv):
            pts.earn(inv.customer, inv)
        audit("payments.paid", tenant_id=op.tenant_id, obj=op, data={"invoice": inv.number, "amount": str(amount), "method": op.method})
    return op


@outbox_handler("klickpay.confirm")
def handle_confirm(ev):
    with tenant_context(ev.tenant_id):
        op = OnlinePayment.objects.filter(id=ev.payload["online_payment_id"]).first()
        if op is not None:
            confirm(op)   # a gateway error raises: the outbox retries with backoff


# ---------- webhook ----------
def verify(raw: bytes, signature: str, timestamp: str, secret: str, now=None) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.strip().lower()):
        return False
    try:
        return abs((now or time.time()) - int(timestamp)) <= SIGNATURE_WINDOW
    except (TypeError, ValueError):
        return False


def accept_webhook(acc, body: dict, header_event: str):
    """Record the delivery once and schedule the status check for the payment it names."""
    event = str(body.get("event_type") or header_event)[:40]
    ids = {str(body.get(k)) for k in ("invoice_id", "payment_id", "invoice_token") if body.get(k)}
    ref = str(body.get("refund_reference") or body.get("payment_id") or body.get("invoice_id") or "")[:80]
    with tenant_context(acc.tenant_id):
        result = "ok"
        try:
            with transaction.atomic():
                GatewayEvent.objects.create(event_type=event, ref=ref, body=body)
        except IntegrityError:
            result = "duplicate"   # not stored twice, but a still-open link is checked again (cheap and idempotent)
        if acc.merchant_token and body.get("merchant_token") and body["merchant_token"] != acc.merchant_token:
            log.warning("klickpay webhook for tenant %s carries another merchant token", acc.tenant_id)
            return "foreign"
        if event.startswith("refund."):
            from apps.payments.services import refunds
            refunds.on_webhook(body, event)
        if event.startswith("payment."):
            for op in OnlinePayment.objects.filter(Q(account=acc) | Q(account=None), gateway_id__in=ids, status__in=OnlinePayment.PAYABLE):
                request_check(op)
        return result


def accept_upayments(acc, body: dict):
    """Only tells us to ask: what it says about the money is not used."""
    with tenant_context(acc.tenant_id):
        op = OnlinePayment.objects.filter(account=acc, reference=str(body.get("requested_order_id") or "")).first()
        if op is None:
            return "foreign"
        try:
            with transaction.atomic():
                GatewayEvent.objects.create(event_type=f"payment.{body.get('result', '')}:{body.get('isTerminalStatus', '')}"[:40],
                                            ref=f"{acc.provider}:{body.get('track_id', '')}"[:80], body=body)
        except IntegrityError:
            pass       # told twice; asking again costs nothing
        if op.status in OnlinePayment.PAYABLE:
            request_check(op)
        from apps.payments.services import refunds
        for r in refunds.to_look_at().filter(online_payment=op):
            refunds.look(r)
        return "ok"
