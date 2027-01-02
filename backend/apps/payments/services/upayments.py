"""UPayments API v1 (developers.upayments.com, read on 1 January 2027). Hosted page, so KNET, cards and Apple Pay are whatever the
shop's own UPayments dashboard has switched on. Not yet tried against their sandbox with a real account.

The three values of an account: client_id = Merchant ID, client_secret = API Key, webhook_secret = Secret Key (HMAC).
The secret key signs what we send as well as what they send us."""
import base64
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs, quote, urlsplit

from django.conf import settings

from apps.core.errors import DomainError
from apps.core.secrets import decrypt
from apps.payments.services import transport
from apps.payments.services.transport import GatewayUnavailable, NoAnswer

WINDOW = 60                 # seconds: older signed messages are refused, as their documentation says


def configured(environment) -> bool:
    return bool(settings.QASSA["UPAYMENTS_URLS"].get(environment))


def _sign(secret: str, *parts) -> str:
    return base64.b64encode(hmac.new(secret.encode(), b"".join(p if isinstance(p, bytes) else p.encode() for p in parts), hashlib.sha256).digest()).decode()


def call(acc, method, path, body=None) -> dict:
    key, secret = decrypt(acc.client_secret_enc), decrypt(acc.webhook_secret_enc)
    if not configured(acc.environment) or not key or not secret:
        raise GatewayUnavailable(code="gateway_not_configured", message="UPayments keys or address are missing")
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    at = str(int(time.time()))
    status, answer = transport.send(method, f"{settings.QASSA['UPAYMENTS_URLS'][acc.environment].rstrip('/')}/{path}",
                                    {"Authorization": f"Bearer {key}", "X-Timestamp": at, "X-Signature": _sign(secret, at, method, path, data or b"")}, data)
    if status in (401, 403):
        raise GatewayUnavailable(code="gateway_auth_failed", message=f"UPayments refused the keys ({status})")
    if status >= 500 or (status < 400 and "status" not in answer):
        raise GatewayUnavailable(message=f"UPayments error {status}")
    if status >= 400 or not answer.get("status"):
        raise DomainError(code="gateway_link_failed" if path == "charge" else "gateway_status_failed", message=str(answer.get("message") or status)[:200])
    return answer.get("data") or {}


def create_link(acc, *, reference, amount, client_name, client_email, client_phone, success, error, items, hook, minutes) -> dict:
    d = call(acc, "POST", "charge", {
        "order": {"id": reference, "description": reference, "currency": "KWD", "amount": float(amount)}, "reference": {"id": reference},
        "language": "ar", "customer": {"name": client_name, "email": client_email, "mobile": f"+965{client_phone}" if len(client_phone) == 8 else f"+{client_phone}"},
        "returnUrl": success, "cancelUrl": error, "notificationUrl": hook, "paymentLinkExpiryInMinutes": minutes})
    url = str(d.get("link") or "")
    session = (parse_qs(urlsplit(url).query).get("session_id") or [""])[0]      # the only name the payment has before it is paid
    if urlsplit(url).scheme != "https" or not session:
        raise DomainError(code="gateway_link_failed", message="UPayments gave no usable link")
    return {"payment_id": session, "payment_url": url}


def status(acc, op) -> dict:
    """Before the customer pays, and after a refused card, UPayments says NOT CAPTURED although the link still works: nothing is over
    until it says the state is final."""
    d = call(acc, "GET", f"get-payment-status?session_id={quote(op.gateway_id, safe='')}").get("transaction") or {}
    result, final = str(d.get("result") or "").upper(), d.get("isTerminalStatus") in (True, 1, "1", "true")
    state = "open" if not final else {"CAPTURED": "paid", "PARTIAL_CAPTURE": "paid", "REFUND": "paid", "CANCELED": "voided", "FAILED": "declined"}.get(result, "failed")
    asked = result == "CAPTURED" and d.get("currency_type") == "KWD" and op.reference in (d.get("merchant_requested_order_id"), d.get("reference"))
    return {"state": state, "amount": d.get("total_price") if asked else 0,        # paid, but not plainly for what we asked: zero sends it to a person
            "method": str(d.get("payment_type") or ""), "detail": result, "order": str(d.get("order_id") or "")}


def refund(acc, op, amount, full) -> dict:
    """Always pending: UPayments takes it now and sends it every few hours. refund_done() tells when."""
    from apps.payments.services.links import hook_url
    try:
        if not op.gateway_order:
            raise DomainError(code="gateway_link_failed", message="UPayments order number is missing")
        d = call(acc, "POST", "create-refund", {"orderId": op.gateway_order, "totalPrice": float(amount), "reference": op.reference, "notifyUrl": hook_url(acc)})
    except DomainError as e:
        if e.code == GatewayUnavailable.code:        # it may have arrived: the amount stays reserved
            raise NoAnswer(message=str(e)[:200]) from e
        return {"state": "failed", "reference": "", "detail": str(e) or e.code}
    return {"state": "pending", "reference": str(d.get("refundOrderId") or ""), "detail": "sent to UPayments"}


def refund_done(acc, op) -> bool:
    return call(acc, "GET", f"check-refund/{quote(op.gateway_order, safe='')}").get("is_refunded") is True


def verify(raw: bytes, signature: str, timestamp: str, secret: str, url: str) -> bool:
    if not secret or not signature or not (timestamp.isascii() and timestamp.isdigit()):
        return False
    good = hmac.compare_digest(_sign(secret, timestamp, "POST", url, raw).encode(), signature.strip().encode())
    return good and abs(time.time() - int(timestamp)) <= WINDOW


def parse(raw: bytes) -> dict:
    """"key=value" pairs joined with "&", values as they are."""
    return dict(x.split("=", 1) for x in raw.decode("utf-8", "replace").split("&") if "=" in x)
