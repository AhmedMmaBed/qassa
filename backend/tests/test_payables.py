"""Supplier accounts-payable aging report (/api/v1/inventory/payables)."""
from datetime import timedelta

import pytest

from apps.core.dates import business_date
from tests.conftest import client_for
from tests.test_phase3_operations import salon  # noqa: F401

pytestmark = pytest.mark.django_db


def _owner(s):
    return client_for(s["owner"], s["t"])


def _purchase(s, name, amount, due_offset_days, key):
    """Receive goods, then record the supplier bill with a due date relative to today (set at creation —
    supplier bills are immutable POS documents and cannot be updated afterwards)."""
    due = (business_date() + timedelta(days=due_offset_days)).isoformat()
    sup = _owner(s).post("/api/v1/inventory/suppliers", {"name": name}, format="json").json()
    prod = _owner(s).post("/api/v1/inventory/products",
                          {"sku": f"SKU-{name}", "name_ar": f"صنف {name}", "kind": "retail"}, format="json")
    assert prod.status_code == 201, prod.content
    grn = _owner(s).post("/api/v1/inventory/receipts", {
        "branch_id": s["b"]["HAW"].id, "supplier_id": sup["id"],
        "lines": [{"product_id": prod.json()["id"], "qty": "1", "unit_cost": amount}],
    }, format="json", HTTP_IDEMPOTENCY_KEY=key + "g")
    assert grn.status_code == 201, grn.content
    grn = grn.json()
    b = _owner(s).post(f"/api/v1/inventory/receipts/{grn['id']}/bill",
                       {"supplier_ref": f"REF-{name}", "amount": amount, "due_date": due},
                       format="json", HTTP_IDEMPOTENCY_KEY=key + "b")
    assert b.status_code == 201, b.content
    return grn


def test_payables_aging_buckets_and_totals(salon):
    s = salon
    _purchase(s, "A", "10.000", 30, "pa")      # due in 30 days -> not_due
    _purchase(s, "B", "20.000", -10, "pb")     # 10 days overdue -> d0_30
    g = _purchase(s, "C", "5.000", -75, "pc")  # 75 days overdue -> d61_90

    # partially pay supplier C's bill: balance should drop to 2.000, still in its overdue bucket
    from apps.inventory.models import SupplierBill
    from apps.tenancy.context import tenant_context
    with tenant_context(s["t"].id):
        cbill = SupplierBill.objects.get(receipt_id=g["id"])
    _owner(s).post(f"/api/v1/inventory/bills/{cbill.id}/payments",
                   {"amount": "3.000", "reference": "TRX"}, format="json", HTTP_IDEMPOTENCY_KEY="payc")

    r = _owner(s).get("/api/v1/inventory/payables")
    assert r.status_code == 200, r.content
    data = r.json()

    assert data["grand_total"] == "32.000"                  # 10 + 20 + (5-3)
    assert data["totals"]["not_due"] == "10.000"
    assert data["totals"]["d0_30"] == "20.000"
    assert data["totals"]["d61_90"] == "2.000"
    assert data["totals"]["d31_60"] == "0.000" and data["totals"]["d90_plus"] == "0.000"

    # suppliers sorted by amount owed, descending
    sup = {row["supplier"]: row for row in data["suppliers"]}
    assert sup["A"]["total"] == "10.000" and sup["A"]["buckets"]["not_due"] == "10.000"
    assert sup["B"]["total"] == "20.000" and sup["B"]["buckets"]["d0_30"] == "20.000"
    assert sup["C"]["total"] == "2.000" and sup["C"]["buckets"]["d61_90"] == "2.000"
    assert [row["supplier"] for row in data["suppliers"]] == ["B", "A", "C"]
    # fully paid bills drop out
    crow = sup["C"]["bills"][0]
    assert crow["balance"] == "2.000" and crow["overdue_days"] >= 70


def test_payables_excludes_fully_paid(salon):
    s = salon
    g = _purchase(s, "Z", "7.000", -5, "pz")
    from apps.inventory.models import SupplierBill
    from apps.tenancy.context import tenant_context
    with tenant_context(s["t"].id):
        bill = SupplierBill.objects.get(receipt_id=g["id"])
    _owner(s).post(f"/api/v1/inventory/bills/{bill.id}/payments",
                   {"amount": "7.000", "reference": "FULL"}, format="json", HTTP_IDEMPOTENCY_KEY="payz")
    data = _owner(s).get("/api/v1/inventory/payables").json()
    assert data["grand_total"] == "0.000"
    assert all(row["supplier"] != "Z" for row in data["suppliers"])
