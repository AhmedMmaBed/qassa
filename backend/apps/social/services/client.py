"""Calls to the marketing service (contract: its partner API, version 1).

The till must never wait for it: one call at a time over the whole server, short time limits, and no transaction open meanwhile."""
import http.client
import json
import logging
import socket
import threading
import time
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.http import USER_AGENT
from apps.core.secrets import decrypt, encrypt
from apps.features.services.resolve import has
from apps.social.models import SocialAccount
from apps.tenancy.models import Tenant
from apps.tenancy.services.training import in_training

log = logging.getLogger("qassa.social")
SLOT, SLOT_SECONDS = "social:slot", 55
CONNECT_SECONDS, ANSWER_BYTES = 5, 2 * 1024 * 1024
# practice never touches the real accounts
NOT_IN_TRAINING = ("accounts.connect", "accounts.confirm", "accounts.disconnect", "media.upload", "posts.create", "posts.delete")
# the service's refusals the person can do something about, and what they are called here
REFUSALS = {"accounts_limit": "social_accounts_limit", "posts_limit": "social_posts_limit", "ai_limit": "social_ai_limit", "media_rules": "social_media_rules",
            "post_rejected": "social_post_rejected", "account_unknown": "social_account_unknown", "post_unknown": "social_post_unknown", "media_unknown": "social_media_unknown",
            "post_published": "social_post_published", "bad_time": "social_bad_time", "bad_image": "social_bad_image", "company_off": "social_off", "too_many": "social_busy",
            "busy": "social_busy", "ai_failed": "social_ai_failed"}


class SocialUnavailable(DomainError):
    status_code = 424
    code = "social_unavailable"


class Unconfirmed(DomainError):
    """No answer to a post: it may be live. 503, so that the screen keeps the same Idempotency-Key and asking again cannot publish twice."""
    status_code = 503
    code = "social_unconfirmed"


def configured() -> bool:
    url = urlsplit(settings.QASSA["SOCIAL_API_URL"])
    safe = url.scheme == "https" or (url.scheme == "http" and settings.ENVIRONMENT in {"development", "test"})     # the key never travels in the open
    return bool(safe and url.hostname and settings.QASSA["SOCIAL_PARTNER_KEY"])


@contextmanager
def slot():
    """The server has few workers and the tills share them, so the slow service may hold one of them at most."""
    mine = uuid.uuid4().hex
    if not cache.add(SLOT, mine, SLOT_SECONDS):
        raise SocialUnavailable(code="social_busy")
    try:
        yield
    finally:
        if cache.get(SLOT) == mine:
            cache.delete(SLOT)


def _http(key: str, body: dict, timeout: int) -> tuple[int, dict]:
    """One request, over within `timeout` seconds in total. A redirect is not followed: the key goes to this address only."""
    url, ends = urlsplit(settings.QASSA["SOCIAL_API_URL"]), time.monotonic() + timeout
    conn = (http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection)(url.hostname or "", url.port, timeout=CONNECT_SECONDS)
    watch = None
    try:
        conn.connect()
        sock = conn.sock
        sock.settimeout(timeout)
        # the socket's own limit starts again with every byte; this one does not
        watch = threading.Timer(max(ends - time.monotonic(), 0.1), _cut, [sock])
        watch.daemon = True
        watch.start()
        conn.request("POST", f"{url.path or '/'}{'?' + url.query if url.query else ''}", body=json.dumps(body).encode(),
                     headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": USER_AGENT, "Authorization": f"Bearer {key}", "Connection": "close"})
        res = conn.getresponse()
        raw = res.read(ANSWER_BYTES + 1)
        if time.monotonic() >= ends:
            raise TimeoutError
        if len(raw) > ANSWER_BYTES:
            raise ValueError("answer too large")
    except (OSError, http.client.HTTPException, ValueError) as e:
        log.warning("marketing service: no answer to %s: %s", body.get("op"), type(e).__name__)
        return 0, {}
    finally:
        if watch:
            watch.cancel()
        conn.close()
    try:
        return res.status, json.loads(raw or b"{}")
    except ValueError:
        return res.status, {}


def _cut(sock):
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)     # under TLS too: the waiting read ends at once
    except OSError:
        pass


def _call(key: str, op: str, timeout: int, need: str = "", **fields) -> dict:
    """`need`: what a usable answer holds. A post without its id is a post we are not sure of."""
    status, res = _http(key, {"op": op, **fields}, timeout)
    data = res.get("data") if isinstance(res, dict) and status == 200 and res.get("ok") else None
    if isinstance(data, dict) and (not need or data.get(need) is not None) and (op != "posts.create" or (isinstance(data.get("post"), dict) and data["post"].get("id"))):
        return data
    err = res.get("error") if isinstance(res, dict) else None
    code = str(err.get("code") or "") if isinstance(err, dict) else ""
    if op == "posts.create" and (code == "unconfirmed" or status < 400 or (status >= 500 and code not in ("not_configured", "not_ready", "maintenance"))):
        raise Unconfirmed()
    if code in REFUSALS:
        note = str(err.get("message") or "")[:300]
        raise DomainError(code=REFUSALS[code], message=note, details={"note": note})
    log.warning("marketing service refused %s: %s %s", op, status, code[:40])
    raise SocialUnavailable()


def account() -> SocialAccount | None:
    return SocialAccount.objects.first()


def company(op: str, timeout: int = 12, need: str = "", **fields) -> dict:
    """A call with this company's own key. Call inside slot()."""
    acc = account()
    if acc and acc.stopped_at:
        raise DomainError(code="social_stopped")
    if op in NOT_IN_TRAINING and acc and in_training(acc.tenant_id):
        raise DomainError(code="training_no_social")
    key = decrypt(acc.key_enc) if acc else ""
    if not configured() or not key:
        raise DomainError(code="social_not_started")
    return _call(key, op, timeout, need, **fields)


def sync_access() -> dict:
    """Tells the service about companies that lost the feature or their subscription, so that posts already scheduled do not go out,
    and about those that are back. What could not be told now is tried again the next time."""
    done = {"stopped": 0, "resumed": 0}
    if not configured():
        return done
    for acc in SocialAccount.unscoped.select_related("tenant").order_by("id"):
        may = acc.tenant.writable and has(acc.tenant_id, "social_marketing")
        if may == (acc.stopped_at is None):
            continue
        try:
            with slot():
                data = _call(settings.QASSA["SOCIAL_PARTNER_KEY"], "company.set", 45, "ref", ref=f"t{acc.tenant_id}", active=may)
        except DomainError as e:
            log.warning("marketing service: company %s not %s yet: %s", acc.tenant_id, "resumed" if may else "stopped", e.code)
            continue
        acc.stopped_at = None if may else timezone.now()
        acc.save(update_fields=["stopped_at"])
        audit("social.resumed" if may else "social.stopped", tenant_id=acc.tenant_id, obj=acc, data={"cancelled_posts": data.get("cancelled_posts", 0)})
        done["resumed" if may else "stopped"] += 1
    return done


def start(tenant: Tenant, user) -> SocialAccount:
    """Opens the company at the service, or renews its key when it was opened before."""
    if not configured():
        raise SocialUnavailable(code="social_not_configured")
    q = settings.QASSA
    with slot():
        data = _call(q["SOCIAL_PARTNER_KEY"], "company.create", 30, "company_key", ref=f"t{tenant.id}", name=tenant.name[:100], timezone=settings.TIME_ZONE,
                     max_accounts=q["SOCIAL_MAX_ACCOUNTS"], max_posts=q["SOCIAL_MAX_POSTS"], max_ai=q["SOCIAL_MAX_AI"])
        # still inside the slot: of two starts at once, the last key issued is the one kept.
        # Opening again never switches a stopped company on: sync_access does.
        key = encrypt(str(data["company_key"]))
        return SocialAccount.objects.update_or_create(tenant_id=tenant.id, defaults={"key_enc": key, "stopped_at": None if data.get("active", True) else timezone.now()}, create_defaults={"key_enc": key, "started_by": user})[0]
