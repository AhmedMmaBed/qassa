"""Cashiers and branch managers buy for their own branch; they do not change selling prices."""
import importlib

import pytest

from apps.tenancy.models import Role
from tests.conftest import add_member, client_for
from tests.test_phase3_operations import open_drawer, salon  # noqa: F401
from tests.test_phase4 import make_product

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("role", ["cashier", "branch_manager"])
def test_buys_for_own_branch_only_and_cannot_reprice(salon, role):  # noqa: F811
    s = salon
    p = make_product(s)
    open_drawer(s)
    c = client_for(add_member(s["t"], f"{role}@till.test", role, branch=s["b"]["HAW"]), s["t"])

    def buy(branch, key):
        return c.post("/api/v1/inventory/purchases", {
            "branch_id": branch.id, "supplier_name": "مورد", "pay": "cash",
            "lines": [{"product_id": p["id"], "qty": "2", "unit_cost": "1.500"}]}, format="json", HTTP_IDEMPOTENCY_KEY=key)

    r = buy(s["b"]["HAW"], "own")
    assert r.status_code == 201, r.content
    assert r.json()["bill"]["balance"] == "0.000"   # paid from the drawer
    other = next(b for k, b in s["b"].items() if k != "HAW")
    assert buy(other, "other").status_code in (403, 404)
    assert c.patch(f"/api/v1/inventory/products/{p['id']}", {"sale_price": "0.100"}, format="json").status_code == 403
    assert client_for(s["owner"], s["t"]).patch(f"/api/v1/inventory/products/{p['id']}", {"sale_price": "4.000"}, format="json").status_code == 200


def test_migration_grants_existing_roles_and_respects_removal(company_a):
    t = company_a[0]
    Role.unscoped.filter(tenant=t, key="cashier").update(permissions=["pos.sell"])
    importlib.import_module("apps.tenancy.migrations.0016_till_purchases").grant(
        type("A", (), {"get_model": staticmethod(lambda *a: type("R", (), {"objects": Role.unscoped}))}), None)
    assert Role.unscoped.get(tenant=t, key="cashier").permissions == ["inventory.purchase", "pos.sell"]
    assert "inventory.purchase" not in Role.unscoped.get(tenant=t, key="service_provider").permissions
