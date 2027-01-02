"""The picture that comes with a support ticket: who may add and open it, what is kept of it, and when it goes."""
import io
import os
import time
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.platform.models import SupportTicket
from apps.platform.services import shots
from apps.platform.tasks import forget_old_shots

from .conftest import add_member, client_for
from .test_support_tickets import URL, _open, _owner, staff  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def jpg(size=(800, 600), fmt="JPEG", tail=b"", **kw):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, fmt, **kw)
    return SimpleUploadedFile("page.jpg", out.getvalue() + tail, content_type="image/jpeg")


def many_passes():
    """A plain (not progressive) picture whose only pass is there again and again."""
    raw = jpg((64, 64)).read()
    at = raw.index(b"\xff\xda")
    return SimpleUploadedFile("page.jpg", raw[:at] + raw[at:-2] * 50 + raw[-2:])


def _send(c, pk, f=None):
    return c.post(f"{URL}/{pk}/shot", {"file": f or jpg()}, format="multipart")


@pytest.fixture
def shop(company_a):
    t, _, br = company_a
    one, two = (client_for(add_member(t, f"{n}@k.test", "cashier", branch=br["HAW"]), t) for n in ("one", "two"))
    return t, one, two, client_for(_owner(t), t)


def _opened(t):
    return AuditLog.objects.filter(tenant_id=t.id, action="support.shot_opened").count()


def test_sent_by_the_opener_and_seen_by_those_who_see_the_ticket(shop, staff, company_b):  # noqa: F811
    t, one, two, owner = shop
    k = _open(one)
    assert k["has_shot"] is False
    assert one.get(f"{URL}/{k['id']}/shot").status_code == 404
    assert _send(one, k["id"]).json()["has_shot"] is True
    assert AuditLog.objects.filter(tenant_id=t.id, action="support.shot_sent", object_id=str(k["id"])).exists()
    for c, url in ((one, URL), (owner, URL), (staff, "/api/v1/platform/tickets")):
        was = _opened(t)
        r = c.get(f"{url}/{k['id']}/shot")
        assert r.status_code == 200 and b"".join(r.streaming_content)[:3] == b"\xff\xd8\xff"
        assert "no-store" in r["Cache-Control"] and r["X-Content-Type-Options"] == "nosniff" and r["Content-Disposition"].startswith("attachment")
        assert _opened(t) == was + 1      # every opening, ours too
    other = client_for(_owner(company_b[0]), company_b[0])
    was = _opened(t)
    assert two.get(f"{URL}/{k['id']}/shot").status_code == 404
    assert other.get(f"{URL}/{k['id']}/shot").status_code == 404
    for c in (one, owner, other):
        assert c.get(f"/api/v1/platform/tickets/{k['id']}/shot").status_code == 403
    for url in (URL, "/api/v1/platform/tickets"):
        assert APIClient().get(f"{url}/{k['id']}/shot").status_code in (401, 403)
    assert _opened(t) == was


def test_only_the_opener_adds_it_once_and_while_open(shop, company_b):
    t, one, two, owner = shop
    k = _open(one)["id"]
    other = client_for(_owner(company_b[0]), company_b[0])
    assert _send(APIClient(), k).status_code in (401, 403)
    assert _send(two, k).status_code == 404 and _send(other, k).status_code == 404
    assert _send(owner, k).json()["error"]["code"] == "shot_not_now"      # sees the ticket, but did not open it
    assert not SupportTicket.objects.get(pk=k).shot
    assert _send(one, k).status_code == 201
    first = SupportTicket.objects.get(pk=k).shot.name
    assert _send(one, k).json()["error"]["code"] == "shot_not_now"
    assert SupportTicket.objects.get(pk=k).shot.name == first
    shut = _open(one)["id"]
    SupportTicket.objects.filter(pk=shut).update(status="closed")
    assert _send(one, shut).json()["error"]["code"] == "shot_not_now"


def test_what_is_kept_is_a_plain_picture(shop, media):
    _, one, *_ = shop
    exif = Image.Exif()
    exif[0x010E] = "HIDDEN-NOTE"
    k = _open(one)["id"]
    assert _send(one, k, jpg((3000, 1500), exif=exif, comment=b"HIDDEN-COMMENT", tail=b"<script>HIDDEN-TAIL</script>")).status_code == 201
    name = SupportTicket.objects.get(pk=k).shot.name
    assert name.startswith("support/") and "page" not in name
    kept = (media / name).read_bytes()
    assert b"HIDDEN" not in kept and max(Image.open(io.BytesIO(kept)).size) == shots.LONGEST


@pytest.mark.parametrize("bad, code", [
    (lambda: SimpleUploadedFile("a.jpg", b"<html><script>1</script>"), "shot_type"),
    (lambda: SimpleUploadedFile("a.jpg", b"\xff\xd8\xff" + b"0" * 500), "shot_type"),
    (lambda: jpg(fmt="PNG"), "shot_type"),
    (lambda: jpg(progressive=True), "shot_type"),
    (lambda: many_passes(), "shot_type"),
    (lambda: jpg(tail=b"0" * shots.MOST_BYTES), "shot_too_big"),
    (lambda: jpg((6000, 6000), quality=5), "shot_too_big"),
])
def test_anything_else_is_refused(shop, media, bad, code):
    _, one, *_ = shop
    k = _open(one)["id"]
    r = _send(one, k, bad())
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert not SupportTicket.objects.get(pk=k).shot and not list(media.rglob("*.jpg"))


def test_no_file_at_all(shop):
    _, one, *_ = shop
    assert one.post(f"{URL}/{_open(one)['id']}/shot", {}, format="multipart").json()["error"]["code"] == "shot_type"


def test_it_is_deleted_30_days_after_closing(shop, media):
    t, one, *_ = shop
    now = timezone.now()
    ids = {}
    for name, status, days in (("closed_old", "closed", 31), ("closed_new", "closed", 29), ("open_old", "open", 31), ("forgotten", "pending", 91)):
        ids[name] = _open(one)["id"]
        assert _send(one, ids[name]).status_code == 201
        SupportTicket.objects.filter(pk=ids[name]).update(status=status, updated_at=now - timedelta(days=days))
    files = {n: media / SupportTicket.objects.get(pk=pk).shot.name for n, pk in ids.items()}
    assert forget_old_shots() == 2
    for n, p in files.items():
        gone = n in ("closed_old", "forgotten")
        assert p.exists() is not gone and bool(SupportTicket.objects.get(pk=ids[n]).shot) is not gone, n
    assert SupportTicket.objects.get(pk=ids["closed_old"]).updated_at == now - timedelta(days=31)
    assert one.get(f"{URL}/{ids['closed_old']}/shot").status_code == 404
    assert AuditLog.objects.filter(tenant_id=t.id, action="support.shot_deleted").count() == 2
    assert forget_old_shots() == 0


def test_a_file_without_a_ticket_goes_but_nothing_else(shop, media):
    _, one, *_ = shop
    k = _open(one)["id"]
    _send(one, k)
    lost, fresh, doc = media / "support/9/lost.jpg", media / "support/9/fresh.jpg", media / "kyc/9/x.jpg"
    for p in (lost, fresh, doc):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    old = time.time() - 3 * 86400
    mine = media / SupportTicket.objects.get(pk=k).shot.name
    for p in (lost, doc, mine):
        os.utime(p, (old, old))
    forget_old_shots()
    assert not lost.exists() and fresh.exists() and doc.exists() and mine.exists()


def test_sending_pictures_is_limited_for_each_person(shop, monkeypatch):
    from apps.platform.api.console import EachPerson
    _, one, two, _ = shop
    a, b = _open(one)["id"], _open(two)["id"]
    monkeypatch.setitem(EachPerson.THROTTLE_RATES, "ticket_shot", "2/hour")
    assert [_send(one, a).status_code for _ in range(3)] == [201, 422, 429]
    assert _send(two, b).status_code == 201
