"""WhatsApp sending behind one interface (D-002). Each company sends from its own number (an Evolution API
instance); the platform holds only the gateway URL and its global key.

QASSA_WHATSAPP_ADAPTER:
  disabled  — nothing can be sent; callers get a clear error (default until a gateway is configured)
  console   — development/staging only: the message is written to the log, never delivered
  evolution — Evolution API v2 gateway (QASSA_WHATSAPP_URL + QASSA_WHATSAPP_TOKEN)
"""
import http.client
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.utils import timezone

from apps.core.errors import DomainError
from apps.core.http import USER_AGENT
from apps.notifications.models import WhatsAppChannel, WhatsAppMessage
from apps.tenancy.context import get_tenant_id

log = logging.getLogger("qassa.whatsapp")


class ChannelUnavailable(DomainError):
    status_code = 503
    code = "whatsapp_unavailable"


class TrainingMode(ChannelUnavailable):
    """The salon is practising: its customers are not real, so nothing is sent to them."""
    status_code = 422
    code = "training_no_messages"


class GatewayError(DomainError):
    # Not 502: Cloudflare replaces an origin 502/504 with its own page, so the error code never reached the screen.
    status_code = 424
    code = "whatsapp_gateway_error"


class GatewayUnclear(GatewayError):
    """No proper answer to a request that had left: it may have been done, so it is not simply repeated."""


class GatewayDown(GatewayError):
    """No connection to the gateway at all: another number would not help."""


class DeliveryUnclear(ChannelUnavailable):
    """The same, for a message: it may have arrived."""


class GatewayForbidden(GatewayError):
    """The configured key is valid for one instance only (an instance token), not the gateway's global key."""
    code = "whatsapp_gateway_key"


class InstanceExists(GatewayError):
    """The instance was created by an earlier attempt that did not finish."""


def adapter() -> str:
    return settings.QASSA.get("WHATSAPP_ADAPTER", "disabled")


# ---------- Evolution API v2 ----------
def _call(method: str, path: str, body: dict | None = None) -> dict:
    """One gateway request. Kept small so tests can replace it with a fake gateway."""
    cfg = settings.QASSA
    req = urllib.request.Request(f"{cfg['WHATSAPP_URL'].rstrip('/')}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                          "apikey": cfg["WHATSAPP_TOKEN"]})
    try:
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected -- URL from trusted WHATSAPP_URL setting, not user input (server-to-server)
        with urllib.request.urlopen(req, timeout=10) as res:  # nosec B310 -- URL from trusted WHATSAPP_URL setting, not user input
            raw = res.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode(errors="replace")
        log.error("Evolution %s %s → %s %s", method, path, e.code, detail)
        if e.code == 403 and "already in use" in detail:
            raise InstanceExists(message="instance exists", details={"status": e.code})
        if e.code == 403 and "error code: 10" in detail:   # refused by Cloudflare before reaching the gateway
            raise GatewayError(message="blocked in front of the WhatsApp gateway", details={"status": e.code})
        if e.code in (401, 403):
            raise GatewayForbidden(message="The WhatsApp gateway key is not allowed to do this (global key needed)",
                                   details={"status": e.code})
        raise (GatewayUnclear if e.code in (504, 520, 524) else GatewayError)(message=f"gateway {e.code}", details={"status": e.code})
    except urllib.error.URLError as e:      # no connection: the request never left
        log.error("Evolution unreachable: %s", e)
        raise GatewayDown(message="WhatsApp gateway unreachable")
    except (OSError, http.client.HTTPException, ValueError) as e:   # connected, then too slow, cut off, or an answer that cannot be read
        log.error("Evolution gave no proper answer: %s", type(e).__name__)
        raise GatewayUnclear(message="WhatsApp gateway unreachable")


def _require_gateway():
    if adapter() != "evolution":
        raise ChannelUnavailable(message="No WhatsApp gateway is configured on the platform")


def channel_for(tenant) -> WhatsAppChannel:
    ch = WhatsAppChannel.objects.filter(tenant_id=tenant.id).first()
    if ch is None:
        ch = WhatsAppChannel.objects.create(instance_name=f"qassa-{tenant.slug}"[:80])
    return ch


def connect(tenant) -> dict:
    """Create the company's instance if needed and return a QR (base64 PNG) to scan from the salon's phone."""
    return link(channel_for(tenant))


def link(ch) -> dict:
    """The same for any number: a company's, or one of the platform's."""
    _require_gateway()
    if ch.state == WhatsAppChannel.State.NEW:
        try:
            _call("POST", "/instance/create", {"instanceName": ch.instance_name, "qrcode": True, "integration": "WHATSAPP-BAILEYS"})
        except InstanceExists:
            pass  # carry on and connect it
    data = _call("GET", f"/instance/connect/{ch.instance_name}")
    qr = data.get("base64") or (data.get("qrcode") or {}).get("base64")
    refresh(ch)
    if ch.state != WhatsAppChannel.State.OPEN:
        ch.state = WhatsAppChannel.State.CONNECTING
        ch.save(update_fields=["state"])
    return {"state": ch.state, "qr": qr, "pairing_code": data.get("pairingCode")}


def refresh(ch: WhatsAppChannel) -> WhatsAppChannel:
    """Ask the gateway for the live state (open / connecting / close)."""
    if adapter() != "evolution" or ch.state == WhatsAppChannel.State.NEW:
        return ch
    state = ((_call("GET", f"/instance/connectionState/{ch.instance_name}").get("instance") or {}).get("state") or "close")
    if state not in WhatsAppChannel.State.values:
        state = WhatsAppChannel.State.CLOSE
    if state == WhatsAppChannel.State.OPEN and ch.state != WhatsAppChannel.State.OPEN:
        ch.connected_at = timezone.now()
        try:
            for inst in _call("GET", f"/instance/fetchInstances?instanceName={ch.instance_name}") or []:
                jid = (inst.get("ownerJid") or (inst.get("instance") or {}).get("owner") or "")
                if jid:
                    ch.phone = jid.split("@")[0]
        except DomainError:
            pass
    ch.state, ch.checked_at = state, timezone.now()
    ch.save(update_fields=["state", "phone", "checked_at", "connected_at"])
    return ch


def disconnect(tenant) -> WhatsAppChannel:
    _require_gateway()
    ch = channel_for(tenant)
    if ch.state != WhatsAppChannel.State.NEW:
        try:
            _call("DELETE", f"/instance/logout/{ch.instance_name}")
        except GatewayError:
            pass  # already logged out on the gateway
    ch.state, ch.phone = WhatsAppChannel.State.CLOSE, ""
    ch.save(update_fields=["state", "phone"])
    return ch


def send_text(phone: str, text: str, *, kind: str, preview: str | None = None) -> str:
    """Send from the current company's number. Logs every attempt; raises ChannelUnavailable when it cannot
    deliver — never pretends a message went out."""
    tenant_id = get_tenant_id()
    name = adapter()

    def log_row(status, error=""):
        if tenant_id:
            WhatsAppMessage.objects.create(to=phone, kind=kind, status=status, error=error[:200],
                                           preview="" if preview is None else preview[:160])

    from apps.tenancy.services.training import in_training
    if not kind.startswith("staff_") and in_training(tenant_id):   # invitations to the salon's own staff still go out
        log_row(WhatsAppMessage.Status.FAILED, "training mode: not sent")
        raise TrainingMode(message="Training mode: no messages are sent")
    if name == "console":
        if settings.ENVIRONMENT == "production":
            raise ChannelUnavailable(message="console adapter is not allowed in production")
        log.warning("WHATSAPP (console, not delivered) to %s [%s]", phone, kind)
        log_row(WhatsAppMessage.Status.SENT, "console: not delivered")
        return name
    if name != "evolution":
        log_row(WhatsAppMessage.Status.FAILED, "no gateway configured")
        raise ChannelUnavailable(message="No WhatsApp channel is configured")
    ch = WhatsAppChannel.objects.filter(tenant_id=tenant_id).first()
    if ch is None or ch.state != WhatsAppChannel.State.OPEN:
        log_row(WhatsAppMessage.Status.FAILED, "company number not connected")
        raise ChannelUnavailable(message="This salon's WhatsApp number is not connected")
    try:
        _call("POST", f"/message/sendText/{ch.instance_name}", {"number": phone, "text": text})
    except GatewayError as e:
        log_row(WhatsAppMessage.Status.FAILED, str(e))
        # the number may have been logged out on the phone: re-check so the admin page shows the truth
        try:
            refresh(ch)
        except DomainError:
            pass
        raise ChannelUnavailable(message="Sending failed; the salon's WhatsApp may be disconnected")
    log_row(WhatsAppMessage.Status.SENT)
    return name


def platform_available() -> bool:
    name = adapter()
    if name == "console":
        return settings.ENVIRONMENT != "production"
    from apps.notifications import numbers
    return name == "evolution" and bool(numbers.for_codes())


def send_platform_text(phone: str, text: str, *, kind: str) -> str:
    """Send from the platform's own numbers, each in turn (staff login codes). Never logs the text."""
    from apps.notifications import numbers
    if adapter() != "evolution":
        send_from(None, phone, text, kind=kind)
        return adapter()
    for n in numbers.in_turn()[:3]:
        try:
            send_from(n, phone, text, kind=kind)
            return adapter()
        except DeliveryUnclear:        # it may have arrived: not sent again from another number
            raise
        except ChannelUnavailable as e:
            if isinstance(e.__cause__, GatewayDown):
                raise
            try:                       # disconnected on the phone? then the next message passes it over
                refresh(n)
            except DomainError:
                pass
    raise ChannelUnavailable(message="No platform WhatsApp number could send this")


def send_from(number, phone: str, text: str, *, kind: str) -> str:
    """Send from this one of the platform's numbers. Returns the message's WhatsApp id ("" when it is not known)."""
    from apps.notifications import numbers
    name = adapter()
    if name == "console" and settings.ENVIRONMENT != "production":
        log.warning("WHATSAPP platform (console, not delivered) to %s [%s]", phone, kind)
        return ""
    if name != "evolution" or number is None:
        raise ChannelUnavailable(message="The platform WhatsApp number is not configured")
    try:
        sent = _call("POST", f"/message/sendText/{number.instance_name}", {"number": phone, "text": text})
    except GatewayUnclear:
        numbers.used(number)
        raise DeliveryUnclear(message="The WhatsApp gateway did not answer; the message may have been sent")
    except GatewayError as e:
        raise ChannelUnavailable(message="Sending failed; the platform WhatsApp number may be disconnected") from e
    numbers.used(number)
    log.info("WHATSAPP platform sent to %s [%s]", phone, kind)
    key = sent.get("key") if isinstance(sent, dict) else None       # it was accepted: an odd answer only means the id is not known
    return str((key.get("id") if isinstance(key, dict) else "") or "")[:100]
