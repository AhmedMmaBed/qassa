"""Phase 2 regression: systematic cross-tenant IDOR sweep.

For each major resource we create an object inside tenant B, then have the *owner* of tenant A
(the most-privileged role) request it by id through the API. A tenant must never receive another
tenant's object: every probe must return 403/404, never 200 carrying B's data. This complements
tests/test_tenancy_isolation.py (ORM / DB / membership layers) at the HTTP object-id layer.
"""
import pytest

from apps.identity.models import User
from tests.conftest import client_for

pytestmark = pytest.mark.django_db


def _owner(t):
    return User.objects.get(memberships__tenant=t, memberships__role__key="owner")


def _mk_category(c):
    return c.post("/api/v1/catalog/categories", {"name_ar": "قص", "business_type": "kids"}, format="json").json()


def test_cross_tenant_object_ids_are_not_readable(company_a, company_b):
    ta, _, ba = company_a
    tb, _, bb = company_b
    a = client_for(_owner(ta), ta)   # attacker: full owner of tenant A
    b = client_for(_owner(tb), tb)   # victim: tenant B

    # --- create one object of each kind inside tenant B ---
    cust_b = b.post("/api/v1/customers", {"full_name": "B cust", "phone": "55009900"}, format="json").json()["id"]
    cat_b = _mk_category(b)["id"]
    svc_b = b.post("/api/v1/catalog/services", {"category": cat_b, "name_ar": "قص B", "duration_minutes": 30},
                   format="json").json()["id"]
    prod_b = b.post("/api/v1/inventory/products", {"sku": "BSKU1", "name_ar": "منتج B", "kind": "retail",
                                                   "sale_price": "5.000"}, format="json").json()["id"]
    coup_b = b.post("/api/v1/loyalty/coupons", {"code": "BONLY", "kind": "percent", "value": "10",
                                                "valid_from": "2020-01-01", "valid_to": "2099-01-01"}, format="json").json().get("id")
    branch_b = bb["HAW"].id

    probes = [
        f"/api/v1/customers/{cust_b}",
        f"/api/v1/catalog/services/{svc_b}",
        f"/api/v1/inventory/products/{prod_b}",
        f"/api/v1/org/branches/{branch_b}",
    ]
    if coup_b:
        probes.append(f"/api/v1/loyalty/coupons/{coup_b}")

    # 403/404 = access denied or not found for this tenant; 405 = endpoint has no GET (still no data leaked).
    # The security property is: tenant A never receives a 200 carrying tenant B's object.
    for url in probes:
        r = a.get(url)
        assert r.status_code in (403, 404, 405), f"IDOR: tenant A read {url} -> {r.status_code}"
        if r.status_code == 200:  # defensive: if an endpoint ever starts returning 200, fail loudly
            pytest.fail(f"cross-tenant read succeeded: {url}")

    # writes against B's ids must also fail (no silent cross-tenant mutation): never a 2xx.
    for resp in (a.patch(f"/api/v1/customers/{cust_b}", {"full_name": "hijacked"}, format="json"),
                 a.delete(f"/api/v1/inventory/products/{prod_b}"),
                 a.patch(f"/api/v1/catalog/services/{svc_b}", {"name_ar": "hijacked"}, format="json")):
        assert not (200 <= resp.status_code < 300), f"cross-tenant write succeeded -> {resp.status_code}"

    # and B's own data is untouched
    assert b.get(f"/api/v1/customers/{cust_b}").json()["full_name"] == "B cust"


def test_cross_tenant_export_is_scoped(company_a, company_b):
    ta, _, _ = company_a
    tb, _, _ = company_b
    b = client_for(_owner(tb), tb)
    b.post("/api/v1/customers", {"full_name": "secret B", "phone": "55111199"}, format="json")
    a = client_for(_owner(ta), ta)
    r = a.get("/api/v1/export/customers")
    body = r.content.decode("utf-8", "ignore") if r.status_code == 200 else ""
    assert "secret B" not in body and "55111199" not in body
