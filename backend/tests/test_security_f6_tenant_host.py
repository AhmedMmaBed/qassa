"""F6 regression: tenant resolution on the public service-image endpoint and device auth.

The earlier guard only checked the service's tenant when `request.domain_tenant_id` was truthy,
so it fell OPEN on the platform host. Two concrete checks here:

* Public service image — a COMPANY host serves only its own salon's image (cross-tenant isolation),
  and the PLATFORM picker host hides a SUSPENDED salon's image (matching the storefront 404 policy)
  while still serving an active salon's image.
* Device PIN auth — a tablet registered for salon A is authenticated by its HMAC secret and its PIN
  session is pinned to salon A's tenant/branch, never to the request host. Demonstrated non-exploitable
  by design: the same device cannot be used on salon B's host, and the session it issues cannot act as
  another tenant even when an X-Tenant header claims one.
"""
import io

import pytest
from rest_framework.test import APIClient

from apps.catalog.models import Service, ServiceCategory
from apps.platform.models import TenantDomain
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Tenant
from tests.conftest import add_member, client_for, make_company

pytestmark = pytest.mark.django_db


def _tiny_jpeg():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 120, 60)).save(buf, "JPEG")
    buf.seek(0)
    return buf


def _service_with_image(tenant, name):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.catalog.services import images
    with tenant_context(tenant.id):
        cat = ServiceCategory.objects.create(name_ar=name, business_type="kids")
        svc = Service.objects.create(category=cat, name_ar=name, duration_minutes=30)
        images.store(svc, SimpleUploadedFile("x.jpg", _tiny_jpeg().getvalue(), content_type="image/jpeg"))
        return svc


@pytest.fixture
def two_salons(db, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.PLATFORM_HOSTS = ["qassa.test", "testserver"]
    ta, _, _ = make_company("Kids A", "a@f6.test", "kids")
    tb, _, _ = make_company("Men B", "b@f6.test", "men")
    TenantDomain.objects.filter(tenant=ta).update(host="a.qassa.test", is_active=True)
    TenantDomain.objects.filter(tenant=tb).update(host="b.qassa.test", is_active=True)
    svc_a = _service_with_image(ta, "قص")
    svc_b = _service_with_image(tb, "حلاقة")
    return dict(ta=ta, tb=tb, svc_a=svc_a, svc_b=svc_b)


def _img(host, pk):
    return APIClient(HTTP_HOST=host).get(f"/api/v1/public/services/{pk}/image")


# --------------------------------------------------------------------------- public image
def test_company_host_serves_only_its_own_salon_image(two_salons):
    s = two_salons
    assert _img("a.qassa.test", s["svc_a"].id).status_code == 200          # own image: OK
    assert _img("a.qassa.test", s["svc_b"].id).status_code == 404          # salon B's image on A's host: hidden
    assert _img("b.qassa.test", s["svc_a"].id).status_code == 404          # and the reverse


def test_platform_host_serves_active_salon_but_hides_suspended(two_salons):
    s = two_salons
    # Platform picker host (no domain tenant): an active salon's marketing image is public.
    assert _img("qassa.test", s["svc_a"].id).status_code == 200
    # Suspending the salon must hide its image too — previously it leaked on the platform host.
    Tenant.objects.filter(id=s["ta"].id).update(status=Tenant.Status.SUSPENDED)
    from django.core.cache import cache
    cache.clear()
    assert _img("qassa.test", s["svc_a"].id).status_code == 404
    # A different, still-active salon keeps working (the fix is scoped, not a blanket block).
    assert _img("qassa.test", s["svc_b"].id).status_code == 200


def test_unknown_service_id_is_404_everywhere(two_salons):
    assert _img("qassa.test", 999999).status_code == 404
    assert _img("a.qassa.test", 999999).status_code == 404


# --------------------------------------------------------------------------- device PIN auth
def test_device_pin_session_is_pinned_to_its_own_tenant(two_salons):
    """A salon-A tablet authenticates by secret and its session is scoped to salon A, whatever the host
    or any X-Tenant header claims — so device auth gives no cross-tenant access (non-exploitable by design)."""
    sa = two_salons["ta"]
    sb = two_salons["tb"]
    from apps.tenancy.models import Branch
    with tenant_context(sa.id):
        branch_a = Branch.objects.filter(is_active=True).first()
    mgr = add_member(sa, "mgr@f6.test", "branch_manager", branch_a)
    cash = add_member(sa, "cash@f6.test", "cashier", branch_a)
    # register the tablet for salon A and let the cashier pick a PIN
    reg = client_for(mgr, sa).post("/api/v1/pos/devices", {"branch_id": branch_a.id, "name": "tab"}, format="json").json()
    token = f'{reg["id"]}.{reg["secret"]}'
    client_for(cash, sa).post("/api/v1/auth/pin", {"pin": "1234", "current": "Staff-Pass-2026!"}, format="json")

    # the SAME device presented on salon B's host is rejected (domain mismatch, fail-closed)
    on_b = APIClient(HTTP_HOST="b.qassa.test")
    on_b.credentials(HTTP_X_DEVICE=token)
    assert on_b.get("/api/v1/pos/devices/staff").status_code == 401

    # on salon A's host the device works and the PIN session is pinned to salon A
    dev = APIClient(HTTP_HOST="a.qassa.test")
    dev.credentials(HTTP_X_DEVICE=token)
    staff = dev.get("/api/v1/pos/devices/staff").json()
    assert staff["tenant_id"] == sa.id
    mid = staff["staff"][0]["id"]
    me = dev.post("/api/v1/auth/pin/login", {"membership_id": mid, "pin": "1234"}, format="json")
    assert me.status_code == 200, me.content
    assert me.json()["domain_tenant_id"] == sa.id

    # the logged-in PIN session cannot be redirected at salon B by forging an X-Tenant header
    r = dev.get("/api/v1/pos/sessions", HTTP_X_TENANT=str(sb.id))
    assert r.status_code in (400, 403), r.content
