"""The payment companies a shop can be paid through. The rest of the code asks a company through the three calls of `Gateway`
and never knows which one it is. A new company is one more module like klickpay.py or upayments.py and one line in PROVIDERS.

PROVIDERS follows the Central Bank of Kuwait's register of electronic payment service providers, read on 1 January 2027:
https://www.cbk.gov.kw/ar/supervision/regulated-entities/e-payment-of-funds-companies/epayment-services-providers
One that is not connected yet has no gateway: it is shown as coming, and cannot be chosen."""
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.conf import settings

from apps.core.errors import DomainError
from apps.core.money import money
from apps.payments.services import klickpay, upayments

OPEN, PAID, DECLINED, FAILED, VOIDED = "open", "paid", "declined", "failed", "voided"


@dataclass(frozen=True)
class Gateway:
    """create_link(acc, *, reference, amount, client_name, client_email, client_phone, success, error, items, hook, minutes) -> {"payment_id", "payment_url"}
    status(acc, op) -> {"state", "amount", "method", "detail", "order"}: the state is one of the five above
    refund(acc, op, amount, full) -> {"state": success | pending | failed, "reference", "detail"}. It raises NoAnswer once the
    instruction may have arrived; any other GatewayUnavailable means that nothing was sent"""
    create_link: callable
    status: callable
    refund: callable
    configured: callable                # can it be reached in this environment (staging / production)
    keys: tuple = ()                    # (column of GatewayAccount, label): what the shop copies from the company's dashboard
    partial_refunds: bool = True        # False: one refund for each payment
    refund_done: callable = None        # (acc, op) -> bool, for a company that sends refunds later and has to be asked


@dataclass(frozen=True)
class Provider:
    code: str
    name_ar: str
    name_en: str
    website: str = ""
    gateway: Gateway | None = field(default=None, repr=False)


def _klickpay_status(acc, op):
    d = klickpay.payment_status(acc, op.gateway_id)
    status, result = str(d.get("status", "")).lower(), str(d.get("result", ""))
    state = {"declined": DECLINED, "failed": FAILED, "voided": VOIDED}.get(status, OPEN)
    if status == "paid" and result.upper() in {"CAPTURED", "SUCCESS", ""}:
        state = PAID
    return {"state": state, "amount": d.get("amount"), "method": str(d.get("payment_method", "")), "detail": result, "order": ""}


def _klickpay_refund(acc, op, amount, full):
    code, d = klickpay.refund(acc, op.gateway_id, amount, full=full)
    reference = str(d.get("refund_reference") or "")
    if code == "REFUND_SUCCESS":
        return {"state": "success", "reference": reference, "detail": ""}
    if code == "INSUFFICIENT_BALANCE":
        return {"state": "pending", "reference": reference, "detail": f"wallet short by {d.get('shortfall_amount', '?')} KWD"}
    return {"state": "failed", "reference": reference, "detail": str((d.get("gateway") or {}).get("message") or d.get("message") or code)}


def _klickpay_link(acc, *, hook, minutes, **kw):       # its webhook is set once in its own dashboard, and its links have no end we can set
    return klickpay.create_link(acc, **kw)


KLICKPAY = "klickpay"
PROVIDERS = {p.code: p for p in [
    Provider(KLICKPAY, "كي ليك باي", "KlickPay", "https://www.klick-pay.com",
             Gateway(_klickpay_link, _klickpay_status, _klickpay_refund, klickpay.configured)),
    Provider("upayments", "يوبيمنتس", "UPayments", "https://www.upayments.com",
             Gateway(upayments.create_link, upayments.status, upayments.refund, upayments.configured, partial_refunds=False, refund_done=upayments.refund_done,
                     keys=(("client_id", "Merchant ID"), ("client_secret", "API Key"), ("webhook_secret", "Secret Key (HMAC)")))),
    Provider("tap", "تاب بيمنتس", "Tap Payments", "https://www.tap.company"),
    Provider("hesabe", "حسابي", "Hesabe", "https://www.hesabe.com"),
    Provider("payzah", "بيزة", "Payzah", "https://www.payzah.com"),
    Provider("tahseeel", "تحصيل دوت كوم", "Tahseeel", "https://www.tahseeel.com"),
    Provider("sadad", "سداد", "Sadad", "https://sadadpay.net"),
    Provider("casheer", "كاشير", "Casheer"),
    Provider("ecom", "اي كوم بيمنتس", "E-Com Payments"),
]}


def provider(code: str) -> Provider:
    p = PROVIDERS.get(code)
    if p is None or p.gateway is None:
        raise DomainError(code="gateway_unknown")
    return p


def of(acc) -> Gateway:
    return provider(acc.provider).gateway


def sandbox_on_live(acc) -> bool:
    """A test account on the real site: its pretend payments would settle real invoices."""
    return settings.ENVIRONMENT == "production" and acc.environment != "production"


def amount_of(value) -> Decimal:
    """What the company says was paid. Something unreadable is zero, which never matches what was asked: a person looks at it."""
    try:
        d = Decimal(str(value))
        return money(d) if d.is_finite() else money(0)
    except InvalidOperation:
        return money(0)
