"""F5 regression: KYC officer document access is short-lived, revocable, preview-safe and audited.

The old scheme was a stateless 7-day signed URL — not revocable, usable any number of times, and consumable
by a WhatsApp/scanner link preview. It is now a server-side grant (apps.payments.models.KycAccessLink):

* GET renders only a confirmation page and consumes nothing (safe for link previews).
* POST streams the file, records the view, and is audited.
* a grant can be revoked, is superseded when documents are re-sent, and stops working after 48h.
* a company's grant can only ever reference that company's own document (DB composite FK + app scoping).
"""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.payments.models import KycAccessLink, KycDocument
from apps.payments.services import kyc
from apps.tenancy.context import tenant_context
from tests.test_klickpay import kp, ops, pdf, subscribe  # noqa: F401
from tests.test_phase3_operations import salon  # noqa: F401


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


def _submit_and_send(s):
    """Upload the required KYC docs, set the officer phone, send; return (platform_client, first_token)."""
    from apps.platform.models import PlatformSettings
    from tests.conftest import client_for
    subscribe(s)
    owner = client_for(s["owner"], s["t"])
    a = owner.get("/api/v1/payments/account").json()
    for i in a["checklist"]:
        if i["type"]["required"]:
            owner.post("/api/v1/payments/kyc", {"doc_type": i["type"]["id"], "file": pdf()}, format="multipart")
    owner.post("/api/v1/payments/kyc/submit")
    p = ops()
    p.patch("/api/v1/platform/settings", {"klickpay_officer_whatsapp": "55500099"}, format="json")
    r = p.post(f"/api/v1/platform/payments/accounts/{s['t'].id}/send-officer").json()
    token = r["text"].split("/api/v1/public/kyc/")[1].split()[0]
    return p, token


@pytest.mark.django_db
def test_get_is_preview_safe_post_consumes_and_audits(salon, kp):
    s = salon
    _p, token = _submit_and_send(s)

    # a link preview (GET) must not consume the grant
    APIClient().get(f"/api/v1/public/kyc/{token}")
    APIClient().get(f"/api/v1/public/kyc/{token}")
    with tenant_context(s["t"].id):
        link = KycAccessLink.objects.get(token=token)
        assert link.views == 0 and link.confirmed_at is None

    # the officer confirming (POST) streams the file, records the view and audits it
    assert APIClient().post(f"/api/v1/public/kyc/{token}").status_code == 200
    with tenant_context(s["t"].id):
        link.refresh_from_db()
        assert link.views == 1 and link.confirmed_at is not None
    assert AuditLog.objects.filter(action="payments.kyc_opened_by_officer").exists()


@pytest.mark.django_db
def test_grant_can_be_revoked_and_stops_working(salon, kp):
    s = salon
    _p, token = _submit_and_send(s)
    with tenant_context(s["t"].id):
        KycAccessLink.objects.filter(token=token).update(revoked_at=timezone.now())
    assert APIClient().get(f"/api/v1/public/kyc/{token}").status_code == 404
    assert APIClient().post(f"/api/v1/public/kyc/{token}").status_code == 404


@pytest.mark.django_db
def test_grant_expires(salon, kp):
    s = salon
    _p, token = _submit_and_send(s)
    with tenant_context(s["t"].id):
        KycAccessLink.objects.filter(token=token).update(
            expires_at=timezone.now() - timezone.timedelta(seconds=1))
    assert APIClient().post(f"/api/v1/public/kyc/{token}").status_code == 404


@pytest.mark.django_db
def test_superseded_document_is_not_served(salon, kp):
    """If the salon re-uploads a document after a grant was minted, the stale grant must not serve the
    old (no-longer-current) file."""
    s = salon
    p, token = _submit_and_send(s)
    with tenant_context(s["t"].id):
        link = KycAccessLink.objects.select_related("doc").get(token=token)
        # mark the referenced document as no longer current (as a re-upload would)
        KycDocument.objects.filter(id=link.doc_id).update(is_current=False)
    assert APIClient().post(f"/api/v1/public/kyc/{token}").status_code == 404
