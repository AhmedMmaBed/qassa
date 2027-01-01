"""Cloudflare Turnstile: was the form filled in by a person? The browser brings a token that works once; Cloudflare tells us whether it is good.
https://developers.cloudflare.com/turnstile/get-started/server-side-validation/"""
import json
import logging
import urllib.parse
import urllib.request

from django.conf import settings
from django.utils.http import is_same_domain

log = logging.getLogger(__name__)
URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_TOKEN = 2048


def ready() -> bool:
    return bool(settings.QASSA["TURNSTILE_SITE_KEY"] and settings.QASSA["TURNSTILE_SECRET_KEY"])


def _ask(token: str) -> dict:
    body = urllib.parse.urlencode({"secret": settings.QASSA["TURNSTILE_SECRET_KEY"], "response": token}).encode()
    with urllib.request.urlopen(urllib.request.Request(URL, data=body, method="POST"), timeout=5) as r:  # nosec B310 -- the fixed https address above
        return json.loads(r.read(20_000))


def passed(token: str, action: str) -> bool:
    """Any doubt is a no, also when Cloudflare does not answer. The token must be for this form (`action`) on our own address."""
    if not ready() or not token or len(token) > MAX_TOKEN:
        return False
    try:
        r = _ask(token)
    except (OSError, ValueError) as e:
        log.warning("turnstile did not answer: %s", type(e).__name__)
        return False
    host = str(r.get("hostname") or "") if isinstance(r, dict) else ""
    return bool(host and r.get("success") is True and r.get("action") == action and any(is_same_domain(host, h) for h in settings.PLATFORM_HOSTS))
