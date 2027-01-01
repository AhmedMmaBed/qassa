"""Phase 8 regression tests: KYC/file hardening (F5 + upload content validation + secure headers).

These lock in the fixes from the comprehensive security hardening pass:
- Uploads are validated by content (magic bytes), not only by filename extension.
- Sensitive documents are served as downloads, never cached, never indexed.
- Identity-document officer links expire in hours, not days.
- Image processing refuses decompression-bomb dimensions.
"""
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
