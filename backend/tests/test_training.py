"""Training mode: a new salon practises, then its owner goes live once and the practice work is gone — only there."""
import pytest
from django.apps import apps
from django.db import DatabaseError, connection, transaction

from apps.accounting.models import FiscalPeriod, JournalEntry
from apps.audit.models import AuditLog
from apps.booking.models import Appointment
from apps.catalog.models import Service
from apps.customers.models import Customer
from apps.inventory.models import GoodsReceipt, Product, StockLevel, Supplier
from apps.notifications import whatsapp
from apps.pos.models import Invoice, OfflineSale, Payment
from apps.pos.services import offline
from apps.staff.models import StaffMember
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Tenant
from apps.tenancy.services.training import ERASED, KEPT
from tests.conftest import client_for, make_company
from tests.test_klickpay import subscribe
from tests.test_offline import device, receipt, sync
from tests.test_phase3_operations import book, checkout, open_drawer, salon, soon  # noqa: F401
from tests.test_phase4 import make_product, receive

pytestmark = pytest.mark.django_db
PW = "Owner-Pass-2026!"
URL = "/api/v1/training/go-live"


@pytest.fixture
def company_a(db):
    return make_company("My Kids", "owner@mykids.test", training=True)


def practise(s, tag=""):
    """A purchase with its bill and payment, a sale to a customer, a booking."""
    c = client_for(s["owner"], s["t"])
    p = make_product(s, sku=f"SH{tag}")
    grn = receive(s, p["id"], "10", "1.800", f"g{tag}")
    bill = c.post(f"/api/v1/inventory/receipts/{grn['id']}/bill", {"supplier_ref": "S", "amount": "18.000"}, format="json",
                  HTTP_IDEMPOTENCY_KEY=f"b{tag}").json()["bill"]
    assert c.post(f"/api/v1/inventory/bills/{bill['id']}/payments", {"amount": "18.000", "reference": "T"}, format="json",
                  HTTP_IDEMPOTENCY_KEY=f"p{tag}").status_code in (200, 201)
    cust = c.post("/api/v1/customers", {"full_name": "عميل وهمي", "phone": "55551111"}, format="json").json()
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"product_id": p["id"], "qty": 2}, {"service_id": s["cut"].id, "staff_id": s["staff"][0].id}],
                 [{"method": "cash", "amount": "11.000"}], key=f"k{tag}", customer_id=cust["id"])
    assert r.status_code == 201, r.content
    if not tag:
        assert book(s, soon(90)).status_code == 201
    return r.json()


def go(s, user=None, password=PW):
    return client_for(user or s["owner"], s["t"]).post(URL, {"password": password}, format="json")


def test_every_company_table_is_classified():
    tables = {m._meta.db_table for m in apps.get_models() if any(f.column == "tenant_id" for f in m._meta.concrete_fields)}
    assert len(ERASED) == len(set(ERASED)) and len(KEPT) == len(set(KEPT)) and not set(ERASED) & set(KEPT)
    assert tables == set(ERASED) | set(KEPT), "say in services/training.py whether going live erases or keeps this table"


def test_going_live_erases_the_practice_and_keeps_the_setup(salon):
    s, t = salon, salon["t"]
    first = practise(s)
    with tenant_context(t.id):
        FiscalPeriod.objects.update(status="closed")
    me = client_for(s["owner"], t).get("/api/v1/auth/me").json()["memberships"][0]
    assert me["training"] is True
    r = go(s)
    assert r.status_code == 200 and r.json()["training"] is False, r.content
    with connection.cursor() as c:
        for table in ERASED:
            c.execute(f'SELECT count(*) FROM "{table}" WHERE tenant_id = %s', [t.id])
            assert c.fetchone()[0] == 0, table
    with tenant_context(t.id):
        assert Service.objects.count() == 2 and StaffMember.objects.count() == 2 and Product.objects.count() == 1
        assert Supplier.objects.count() == 1 and not GoodsReceipt.objects.exists() and not StockLevel.objects.exists()
        assert not Appointment.objects.exists() and not Customer.objects.exists()
        assert not FiscalPeriod.objects.filter(status="closed").exists()
        log = AuditLog.objects.get(tenant=t, action="tenant.went_live")
        assert log.data["erased"]["pos_invoice"] == 1
    # the first real sale starts the numbering again and the books are whole
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["cut"].id}], [{"method": "cash", "amount": "5.000"}], key="real")
    assert r.status_code == 201 and r.json()["number"] == first["number"]


def test_only_the_owner_with_the_password_and_only_once(salon):
    s = salon
    assert go(s, user=s["manager"], password="Staff-Pass-2026!").status_code in (403, 422)
    r = go(s, password="wrong")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_credentials"
    assert Tenant.objects.get(id=s["t"].id).training is True
    assert go(s).status_code == 200
    practise(s)
    r = go(s)
    assert r.status_code == 422 and r.json()["error"]["code"] == "already_live"
    with tenant_context(s["t"].id):
        assert Invoice.objects.count() == 1 and Customer.objects.count() == 1


def test_a_live_company_can_never_go_back_or_lose_documents(salon, company_b):
    s, t = salon, salon["t"]
    go(s)
    practise(s)
    with pytest.raises(DatabaseError), transaction.atomic():
        Tenant.objects.filter(id=t.id).update(training=True)
    with pytest.raises(DatabaseError), transaction.atomic():
        Tenant.objects.filter(id=company_b[0].id).update(training=True)   # an existing salon, live from the start
    # even with the setting the reset uses, a live company's documents cannot be deleted
    for table in ("pos_payment", "accounting_journalline", "inventory_stockmove"):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as c:
            c.execute("SELECT set_config('qassa.training_reset', %s, true)", [str(t.id)])
            c.execute(f'DELETE FROM "{table}" WHERE tenant_id = %s', [t.id])


def test_training_documents_are_still_immutable_outside_going_live(salon):
    practise(salon)
    for sql in ("DELETE FROM pos_payment WHERE tenant_id = %s", "UPDATE pos_payment SET amount = 1 WHERE tenant_id = %s"):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as c:
            c.execute(sql, [salon["t"].id])


def test_another_salon_in_training_is_not_touched(salon):
    other, _, _ = make_company("Other", "owner@other.test", training=True)
    with tenant_context(other.id):
        Customer.objects.create(full_name="x", phone="96555550000")
    assert go(salon).status_code == 200
    with tenant_context(other.id):
        assert Customer.objects.count() == 1
    assert Tenant.objects.get(id=other.id).training is True


def test_nothing_reaches_customers_while_training(salon, monkeypatch):
    s = salon
    monkeypatch.setattr(whatsapp, "adapter", lambda: "evolution")
    monkeypatch.setattr(whatsapp, "_call", lambda *a, **k: pytest.fail("a message left"))
    with tenant_context(s["t"].id):
        with pytest.raises(whatsapp.TrainingMode):
            whatsapp.send_text("96555551111", "x", kind="receipt")
    subscribe(s)
    inv = practise(s)
    r = client_for(s["manager"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {"send": False}, format="json")
    assert r.status_code == 422 and r.json()["error"]["code"] == "training_no_online_payment"


def test_a_practice_sale_sent_late_is_shown_not_posted(salon):
    s = salon
    open_drawer(s)
    dev = device(s)
    lines = [{"service_id": s["cut"].id, "unit_price": "5.000", "staff_id": s["staff"][0].id}]
    old = receipt(dev, 7, lines, "5.000", minutes_ago=10)
    assert go(s).status_code == 200
    got = sync(s, dev, old)[0]
    assert got["status"] == "review" and got["flags"] == ["training_sale"] and got["invoice_id"] is None
    with tenant_context(s["t"].id):
        assert Invoice.objects.count() == 0 and Payment.objects.count() == 0 and JournalEntry.objects.count() == 0
    # selling after going live on the same tablet works, and the erased receipts are not reported as lost
    open_drawer(s)
    new = receipt(dev, 8, lines, "5.000", minutes_ago=0)
    assert sync(s, dev, new)[0]["status"] == "synced"
    from apps.pos.models import PosDevice
    with tenant_context(s["t"].id):
        assert offline.gaps(PosDevice.objects.select_related("tenant").get(id=dev["id"])) == []
        assert OfflineSale.objects.count() == 2


def test_new_salons_from_the_console_start_in_training(db):
    from tests.conftest import ensure_plans
    from tests.test_platform_console import _staff
    ensure_plans()
    r = client_for(_staff()).post("/api/v1/platform/tenants", {
        "tenant_name": "جديد", "owner_email": "new@salon.test", "owner_name": "O", "legal_name_ar": "جديد", "business_type": "men"},
        format="json", HTTP_IDEMPOTENCY_KEY="new-salon")
    assert r.status_code == 201, r.content
    assert Tenant.objects.get(id=r.json()["id"]).training is True


def test_going_live_erases_an_expense_paid_from_the_drawer(salon):
    from apps.accounting.models import Expense
    from apps.accounting.services.finance import record_expense
    from apps.accounting.services.posting import resolve_role
    from django.utils import timezone
    s = salon
    practise(s)
    with tenant_context(s["t"].id):
        e = record_expense(entity=s["entity"], branch=s["b"]["HAW"], expense_date=timezone.localdate(), account=resolve_role(s["entity"].id, "RENT"),
                           amount="5", paid_from="cash", description="x", reference="", user=s["owner"])
        assert e.cash_session is not None
    assert go(s).status_code == 200
    with tenant_context(s["t"].id):
        assert not Expense.objects.exists()
