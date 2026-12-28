"""Alerts on the phone itself, through Firebase Cloud Messaging (Android, and iOS once an APNs key is saved in the Firebase project).

Off until QASSA_FCM_SERVICE_ACCOUNT holds the service account; the alerts inside the app do not need it. What is sent is the company's
name and one general sentence: no amounts, no numbers, no names, because it shows on a locked screen."""
import base64
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from datetime import timedelta

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.core.http import USER_AGENT
from apps.core.services.infra import enqueue, outbox_handler
from apps.identity.models import AppDevice
from apps.tenancy.context import tenant_context

log = logging.getLogger("qassa.push")
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
PER_HOUR = 12                      # to one device; the rest waits inside the app
IDLE = timedelta(days=30)          # a phone not opened for so long is left alone
_token, _lock = {"value": "", "until": 0.0}, threading.Lock()


def account() -> dict | None:
    raw = settings.QASSA["FCM_SERVICE_ACCOUNT"]
    return json.loads(raw) if raw else None


def queue(alerts) -> None:
    if not settings.QASSA["FCM_SERVICE_ACCOUNT"]:
        return
    for a in alerts:
        enqueue("push.alert", {"alert_id": a.id}, tenant_id=a.tenant_id, dedupe_key=f"alert:{a.id}")


def _post(url: str, body: bytes, headers: dict) -> dict:
    req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, **headers}, method="POST")  # noqa: S310 — fixed https addresses
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        return json.loads(r.read() or b"{}")


def _access(acc: dict) -> str:
    with _lock:
        if _token["until"] > time.time() + 60:
            return _token["value"]
        now = int(time.time())
        b64 = lambda v: base64.urlsafe_b64encode(v if isinstance(v, bytes) else json.dumps(v).encode()).rstrip(b"=")  # noqa: E731
        part = b64({"alg": "RS256", "typ": "JWT"}) + b"." + b64({"iss": acc["client_email"], "scope": SCOPE, "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600})
        key = serialization.load_pem_private_key(acc["private_key"].encode(), password=None)
        jwt = part + b"." + b64(key.sign(part, padding.PKCS1v15(), hashes.SHA256()))
        r = _post("https://oauth2.googleapis.com/token", b"grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer&assertion=" + jwt, {"Content-Type": "application/x-www-form-urlencoded"})
        _token.update(value=r["access_token"], until=time.time() + int(r.get("expires_in", 3600)))
        return _token["value"]


def send(acc: dict, device: AppDevice, title: str, body: str, data: dict, urgent: bool) -> bool:
    """False when Firebase says the token is no longer a device: it is forgotten."""
    msg = {"message": {"token": device.push_token, "notification": {"title": title, "body": body}, "data": data, "android": {"priority": "high" if urgent else "normal"}}}
    try:
        _post(f"https://fcm.googleapis.com/v1/projects/{acc['project_id']}/messages:send", json.dumps(msg).encode(),
              {"Content-Type": "application/json", "Authorization": f"Bearer {_access(acc)}"})
        return True
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        AppDevice.objects.filter(id=device.id, push_token=device.push_token).update(push_token="")
        return False


def _room(device_id: int) -> bool:
    key = f"push:{device_id}:{int(time.time() // 3600)}"
    cache.add(key, 0, 3700)
    return cache.incr(key) <= PER_HOUR


@outbox_handler("push.alert")
def _deliver(ev):
    from apps.notifications.alerts import KINDS, readers
    from apps.notifications.models import Alert, AlertPreference
    acc = account()
    if acc is None:
        return
    with tenant_context(ev.tenant_id):
        alert = Alert.objects.filter(pk=ev.payload["alert_id"], settled_at=None).first()    # decided meanwhile: nobody is called for it
        if alert is None:
            return
        members, k = readers(alert), KINDS[alert.kind]
        silent = set(AlertPreference.objects.filter(push=False).values_list("user_id", flat=True))
        users = {m.user_id: m.user for m in members if m.user_id not in silent}
        failed = None
        for d in AppDevice.objects.filter(user__in=users, app=AppDevice.App.KUW1, last_seen_at__gt=timezone.now() - IDLE).exclude(push_token=""):
            sent = f"push:sent:{alert.id}:{d.id}"       # a second try after a failure goes only to those who did not get it
            if cache.get(sent) or not _room(d.id):
                continue
            try:
                en = users[d.user_id].preferred_language == "en"
                send(acc, d, alert.tenant.name, k.en if en else k.ar, {"kind": alert.kind, "alert": str(alert.id), "tenant": str(alert.tenant_id)}, k.severity == "urgent")
                cache.set(sent, 1, 86400)
            except Exception as e:  # noqa: BLE001 — the others still get theirs; the outbox tries again
                failed = e
        if failed:
            raise failed
