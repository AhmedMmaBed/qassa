"""Calls to the marketing service (contract: its partner API, version 1).

The till must never wait for it: one call at a time over the whole server, short time limits, and no transaction open meanwhile."""
import json
import logging
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager

from django.conf import settings
from django.core.cache import cache

from apps.core.errors import DomainError
from apps.core.http import USER_AGENT
from apps.core.secrets import decrypt, encrypt
from apps.social.models import SocialAccount
from apps.tenancy.models import Tenant
from apps.tenancy.services.training import in_training

log = logging.getLogger("qassa.social")
SLOT, SLOT_SECONDS = "social:slot", 55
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
    return bool(settings.QASSA["SOCIAL_API_URL"] and settings.QASSA["SOCIAL_PARTNER_KEY"])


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
    req = urllib.request.Request(settings.QASSA["SOCIAL_API_URL"], method="POST", data=json.dumps(body).encode(),
                                 headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": USER_AGENT, "Authorization": f"Bearer {key}"})
    try:
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected -- fixed address from the server's settings
        with urllib.request.urlopen(req, timeout=timeout) as res:  # nosec B310 -- fixed address from the server's settings
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except (ValueError, OSError):
            return e.code, {}
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.warning("marketing service: no answer to %s: %s", body.get("op"), type(e).__name__)
        return 0, {}


def _call(key: str, op: str, timeout: int, **fields) -> dict:
    status, res = _http(key, {"op": op, **fields}, timeout)
    if status == 200 and isinstance(res, dict) and res.get("ok") and isinstance(res.get("data"), dict):
        return res["data"]
    err = res.get("error") if isinstance(res, dict) else None
    code = str(err.get("code") or "") if isinstance(err, dict) else ""
    if op == "posts.create" and (code == "unconfirmed" or status in (0, 200) or (status >= 500 and code not in ("not_configured", "not_ready", "maintenance"))):
        raise Unconfirmed()
    if code in REFUSALS:
        raise DomainError(code=REFUSALS[code], message=str(err.get("message") or "")[:300], details={"note": str(err.get("message") or "")[:300]})
    log.warning("marketing service refused %s: %s %s", op, status, code[:40])
    raise SocialUnavailable()


def account() -> SocialAccount | None:
    return SocialAccount.objects.first()


def company(op: str, timeout: int = 12, **fields) -> dict:
    """A call with this company's own key. Call inside slot()."""
    acc = account()
    if op in ("accounts.connect", "posts.create") and acc and in_training(acc.tenant_id):     # practice never reaches the public
        raise DomainError(code="training_no_social")
    key = decrypt(acc.key_enc) if acc else ""
    if not configured() or not key:
        raise DomainError(code="social_not_started")
    return _call(key, op, timeout, **fields)


def start(tenant: Tenant, user) -> SocialAccount:
    """Opens the company at the service, or renews its key when it was opened before."""
    if not configured():
        raise SocialUnavailable(code="social_not_configured")
    q = settings.QASSA
    with slot():
        data = _call(q["SOCIAL_PARTNER_KEY"], "company.create", 30, ref=f"t{tenant.id}", name=tenant.name[:100], timezone=settings.TIME_ZONE,
                     max_accounts=q["SOCIAL_MAX_ACCOUNTS"], max_posts=q["SOCIAL_MAX_POSTS"], max_ai=q["SOCIAL_MAX_AI"])
    key = str(data.get("company_key") or "")
    if not key:
        raise SocialUnavailable()
    return SocialAccount.objects.update_or_create(tenant_id=tenant.id, defaults={"key_enc": encrypt(key)}, create_defaults={"key_enc": encrypt(key), "started_by": user})[0]
