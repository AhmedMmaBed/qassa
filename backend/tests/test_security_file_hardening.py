"""Phase 8 regression tests: KYC/file hardening (F5 + upload content validation + secure headers).

These lock in the fixes from the comprehensive security hardening pass:
- Uploads are validated by content (magic bytes), not only by filename extension.
- Sensitive documents are served as downloads, never cached, never indexed.
- Identity-document officer links expire in hours, not days.
- Image processing refuses decompression-bomb dimensions.
"""
import io
import struct

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.errors import DomainError
from apps.core.files import sniff, validate_upload
from apps.identity.models import User
from apps.payments.models import KycDocumentType
from tests.conftest import client_for
from tests.test_klickpay import ops, pdf, subscribe  # noqa: F401
from tests.test_phase3_operations import salon  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


# ---------- magic-byte / content validation ----------

def test_sniff_recognises_real_formats():
    assert sniff(b"%PDF-1.7\n...") == "pdf"
    assert sniff(b"\x89PNG\r\n\x1a\n....") == "png"
    assert sniff(b"\xff\xd8\xff\xe0JFIF") == "jpg"
    assert sniff(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp"
    assert sniff(b"<html><script>alert(1)</script>") is None


def test_validate_upload_rejects_disguised_html():
    # A script payload renamed to .png: extension says image, bytes say HTML -> rejected.
    f = SimpleUploadedFile("photo.png", b"<html><body><script>steal()</script></body>", content_type="image/png")
    with pytest.raises(DomainError) as e:
        validate_upload(f, {".pdf", ".jpg", ".png", ".webp"})
    assert e.value.code == "kyc_file_type"
    # pointer rewound for the caller to still read the file
    assert f.read(5) == b"<html"


def test_validate_upload_accepts_real_pdf():
    f = SimpleUploadedFile("doc.pdf", b"%PDF-1.4 real", content_type="application/pdf")
    assert validate_upload(f, {".pdf", ".jpg", ".png", ".webp"}) == "pdf"


def test_kyc_upload_rejects_disguised_file_end_to_end(salon):
    subscribe(salon)
    owner = client_for(salon["owner"], salon["t"])
    a = owner.get("/api/v1/payments/account").json()
    doc_type = a["checklist"][0]["type"]["id"]
    bad = SimpleUploadedFile("license.pdf", b"<html>not a pdf</html>", content_type="application/pdf")
    r = owner.post("/api/v1/payments/kyc", {"doc_type": doc_type, "file": bad}, format="multipart")
    assert r.json()["error"]["code"] == "kyc_file_type"


# ---------- secure response headers on sensitive documents ----------

def test_kyc_file_served_as_private_download(salon):
    subscribe(salon)
    owner = client_for(salon["owner"], salon["t"])
    a = owner.get("/api/v1/payments/account").json()
    doc_type = a["checklist"][0]["type"]["id"]
    owner.post("/api/v1/payments/kyc", {"doc_type": doc_type, "file": pdf()}, format="multipart")
    p = ops()
    detail = p.get(f"/api/v1/platform/payments/accounts/{salon['t'].id}").json()
    doc_id = detail["checklist"][0]["doc"]["id"]
    resp = p.get(f"/api/v1/platform/payments/kyc/{doc_id}/file")
    assert resp.status_code == 200
    assert "no-store" in resp["Cache-Control"]
    assert resp["Content-Disposition"].startswith("attachment")
    assert "noindex" in resp["X-Robots-Tag"]
    assert resp["X-Content-Type-Options"] == "nosniff"


# ---------- F5: officer link lifetime ----------

def test_officer_link_expires_in_hours_not_days():
    from datetime import timedelta

    from apps.payments.services import kyc
    # The grant TTL now lives on the service (backed by a revocable DB record, not a 7-day signed URL).
    assert kyc.OFFICER_TTL <= timedelta(hours=48)


# ---------- decompression-bomb guard on service images ----------

def test_image_store_rejects_non_image():
    # A non-image renamed to .jpg is rejected before the Service row is ever touched.
    from apps.catalog.services import images
    f = SimpleUploadedFile("x.jpg", b"not really an image", content_type="image/jpeg")
    with pytest.raises(DomainError) as e:
        images.store(object(), f)
    assert e.value.code == "image_invalid"


def test_image_pixel_cap_is_configured():
    from apps.catalog.services import images
    assert images.MAX_PIXELS <= 50_000_000


# ---------- how a picture is put together ----------

def picture(fmt="JPEG", size=(240, 180), **kw) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.effect_noise(size, 60).convert("RGB").save(out, fmt, **kw)
    return out.getvalue()


def redrawn(times, sep=b"", **kw) -> bytes:
    """A picture whose last pass is there again and again."""
    raw = picture(**kw)
    last = raw.rindex(b"\xff\xda")
    return raw[:-2] + (sep + raw[last:-2]) * times + raw[-2:]


def small(raw):
    from apps.catalog.services import images
    return images.to_jpeg(SimpleUploadedFile("x.jpg", raw, content_type="image/jpeg"))


@pytest.mark.parametrize("raw", [
    lambda: redrawn(40, progressive=True),
    lambda: redrawn(40),
    lambda: redrawn(40, sep=b"\xff\xff\xff", progressive=True),      # padded: allowed between two parts
    lambda: redrawn(40, sep=b"\xff\xd0", progressive=True),
    lambda: redrawn(40, sep=b"\xff\xfe" + struct.pack(">H", 6) + b"\xff\xd9\xff\xd9", progressive=True),      # an "end" inside a comment is not the end
    lambda: redrawn(5000, size=(16, 16), progressive=True),
])
def test_a_picture_of_too_many_passes_is_refused(raw):
    with pytest.raises(DomainError) as e:
        small(raw())
    assert e.value.code == "image_invalid"


def test_other_kinds_of_file_are_refused():
    with pytest.raises(DomainError) as e:
        small(picture("TIFF", compression="jpeg"))
    assert e.value.code == "image_invalid"


@pytest.mark.parametrize("raw", [
    lambda: picture(),
    lambda: picture(progressive=True),
    lambda: picture(progressive=True, optimize=True, quality=95),
    lambda: picture() + picture() * 40,                                  # a phone keeps other pictures or a film after the end
    lambda: picture(exif=b"Exif\x00\x00" + picture(size=(8, 8)) * 40),     # and a preview in the header
    lambda: picture("PNG"), lambda: picture("WEBP"), lambda: picture("GIF"), lambda: picture("BMP"), lambda: picture("AVIF"),
])
def test_ordinary_pictures_still_pass(raw):
    from PIL import Image
    assert Image.open(io.BytesIO(small(raw()))).size == (240, 180)


def test_a_refused_picture_leaves_the_old_one(salon, settings, tmp_path):
    """The owner can set a service's picture; a refused one changes nothing."""
    settings.MEDIA_ROOT = tmp_path
    from apps.catalog.models import Service
    from apps.tenancy.context import tenant_context

    def row():
        with tenant_context(salon["t"].id):
            return Service.objects.order_by("id").first()
    s = row()
    c = client_for(salon["owner"], salon["t"])

    def send(raw):
        return c.post(f"/api/v1/catalog/services/{s.id}/image", {"file": SimpleUploadedFile("x.jpg", raw, content_type="image/jpeg")}, format="multipart")
    assert send(picture()).status_code in (200, 201)
    before = row()
    assert before.image
    r = send(redrawn(40, progressive=True))
    assert (r.status_code, r.json()["error"]["code"]) == (422, "image_invalid")
    after = row()
    assert (after.image.name, after.image_version) == (before.image.name, before.image_version)
