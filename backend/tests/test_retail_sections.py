"""The summary shown when a shop opens a section: the same figures as the pages behind it, and never more than those pages would show."""
from decimal import Decimal as D

import pytest

from apps.accounting.models import FiscalPeriod
from apps.accounting.services.finance import profit_summary
from apps.core.dates import accounting_date, business_date
from apps.features.models import Feature, TenantFeature
from apps.inventory.models import Supplier
from apps.inventory.services import purchasing, stock
from apps.pos.services import sales as pos
from apps.reporting.sections import ITEMS, SECTIONS
from apps.tenancy.models import Branch, Membership
from tests.conftest import add_member
from tests.test_retail_products import client_for, product, sell, shop  # noqa: F401 -- fixture
from tests.test_retail_reports import Clock, ago, clock, everything_on, refund  # noqa: F401 -- a fixed day

API = "/api/v1/sections/"


def ask(c, section, branch=None):
    r = c.get(f"{API}{section}/summary" + (f"?branch_id={branch.id}" if branch else ""))
    assert r.status_code == 200, r.content
    return r.json()


def nums(body):
    return {f["code"]: f["value"] for f in body["figures"]}


def rows(body, code):
    return next(x for x in body["lists"] if x["code"] == code)["rows"]


def test_sales_of_today_beside_last_week(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=50, branch=branch)
    with ago(7):
        sell(t, owner, branch, [{"product_id": p.id, "qty": D(4)}])
    a = sell(t, owner, branch, [{"product_id": p.id, "qty": D(3)}])
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    refund(a, a.lines.get(), "1.000", owner, restock=1)
    c = client_for(owner, t)
    b = ask(c, "sales", branch)
    assert nums(b) == {"today": "3.000", "invoices": 2, "basket": "2.000", "returns": "1.000"}
    assert next(f for f in b["figures"] if f["code"] == "today")["beside"]["value"] == "4.000"
    assert [r["net"] for r in rows(b, "week")] == ["0.000"] * 6 + ["3.000"] and rows(b, "week")[-1]["day"] == business_date().isoformat()
    d = ask(c, "till", branch)
    assert len(rows(d, "drawers")) == 1 and "expected" not in str(b) + str(d) and nums(d) == {"offline": 0}
    assert rows(b, "unpaid") == []


def test_stock_buying_staff_and_books_agree_with_their_pages(shop):  # noqa: F811
    t, owner, branch = shop
    everything_on(t)
    s = Supplier.objects.create(name="Noor")
    a = product(owner, name="A", price="1.000", branch=branch, reorder_level=D(5))
    r = purchasing.receive_goods(branch=branch, supplier_id=s.id, lines=[purchasing.ReceiptLineIn(product_id=a.id, qty=D(4), unit_cost=D("0.500"))], user=owner)
    purchasing.record_bill(receipt=r, supplier_ref="INV-1", amount="2", bill_date=accounting_date(), user=owner)
    b = product(owner, name="B", price="2.000", qty=1, cost="1.000", branch=branch)
    sell(t, owner, branch, [{"product_id": b.id, "qty": D(1)}])
    c = client_for(owner, t)
    x = ask(c, "stock")
    assert (nums(x)["value"], nums(x)["out"], nums(x)["low"]) == ("2.000", 1, 1)
    assert [(r["name"][0], r["sold"]) for r in rows(x, "best")] == []       # today's sale is not in the last 30 full days yet
    x = ask(c, "buying")
    assert (nums(x)["month"], nums(x)["owed"], nums(x)["late"]) == ("2.000", "2.000", "0.000")
    assert rows(x, "due")[0]["supplier"] == "Noor"
    x = ask(c, "staff")
    assert nums(x)["sold"] == "2.000" and rows(x, "ranking")[0]["name"] == "Owner"
    x = ask(c, "books")
    today = business_date()
    assert D(nums(x)["profit"]) == D(profit_summary(today.replace(day=1), today)["profit"]["net"]) == D("1.000")
    assert nums(x)["cash"] == "2.000" and nums(x)["by_us"] == "2.000"
    held = sum(D(p["amount"]) for p in c.get(f"/api/v1/accounting/treasury?legal_entity_id={branch.legal_entity_id}").json()["places"] if p["kind"] != "bank")
    assert D(nums(x)["cash"]) == held
    month = FiscalPeriod.objects.filter(status="open").order_by("start_date").first()
    page = c.get(f"/api/v1/accounting/periods/{month.id}/checklist").json()
    assert rows(x, "checks") and [r["code"] for r in rows(x, "checks")] == [f["code"] for f in page if f["level"] != "info"]
    x = ask(c, "setup")
    assert {r["code"] for r in rows(x, "todo")} >= {"registration", "printer"} and nums(x)["subscription"]


def test_customers_new_and_back_again(shop):  # noqa: F811
    from apps.customers.models import Customer
    t, owner, branch = shop
    everything_on(t)
    p = product(owner, price="1.000", qty=50, branch=branch)
    with ago(60):
        old = Customer.objects.create(full_name="Old", phone="96550000001")
        sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}], customer_id=old.id)
    fresh = Customer.objects.create(full_name="New", phone="96550000002")
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}], customer_id=old.id)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(5)}], customer_id=fresh.id)
    x = ask(client_for(owner, t), "customers")
    assert (nums(x)["new"], nums(x)["again"], nums(x)["offers"], nums(x)["gifts"]) == (1, 1, 0, "0.000")
    assert [r["name"] for r in rows(x, "top")] == ["New", "Old"]


# ---------- who sees what ----------
def test_a_cashier_gets_no_cost_profit_commission_or_supplier_figure(shop):  # noqa: F811
    t, owner, branch = shop
    everything_on(t)
    p = product(owner, price="1.000", qty=5, cost="0.333", branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    c = client_for(add_member(t, "clerk@shop.test", "cashier"), t)
    got = {s: ask(c, s) for s in SECTIONS}
    codes = {s: {x["code"] for x in [*b["figures"], *b["lists"]]} for s, b in got.items()}
    assert not codes["buying"] and not codes["books"] and not codes["setup"]
    assert "value" not in codes["stock"] and "commissions" not in codes["staff"] and not codes["customers"] & {"gifts"} and "unpaid" not in codes["sales"]
    assert "0.333" not in str(got) and "1.332" not in str(got)
    assert all("value" not in {k["key"] for k in x["columns"]} for x in got["stock"]["lists"])


@pytest.mark.parametrize("role", ["cashier", "inventory_officer", "accountant", "auditor", "branch_manager", "service_provider"])
def test_every_item_is_refused_without_its_permission(shop, role):  # noqa: F811
    t, owner, branch = shop
    everything_on(t)
    u = add_member(t, f"{role}@shop.test", role)
    m = Membership.objects.get(user=u)
    c = client_for(u, t)
    for s in SECTIONS:
        body = ask(c, s)
        for x in [*body["figures"], *body["lists"]]:
            item = next(i for i in ITEMS[s] if i.code == x["code"])
            assert any(m.has_perm(p) for p in item.perms)


def test_one_branch_sees_only_its_own(shop):  # noqa: F811
    t, owner, main = shop
    everything_on(t)
    other = Branch.objects.create(legal_entity=main.legal_entity, name_ar="آخر", code="B2", business_type="retail")
    p = product(owner, price="1.000", qty=9, branch=main)
    stock.receive(branch_id=other.id, product_id=p.id, qty=D(2), unit_cost=D("0.500"))
    sell(t, owner, main, [{"product_id": p.id, "qty": D(1)}])
    c = client_for(add_member(t, "fin@shop.test", "finance_manager", branch=other), t)
    assert c.get(f"{API}sales/summary?branch_id={main.id}").status_code == 403
    assert nums(ask(c, "sales"))["today"] == "0.000" and rows(ask(c, "till"), "drawers") == []
    assert nums(ask(c, "stock"))["value"] == "1.000"
    books = nums(ask(c, "books"))
    assert books["cash"] == "0.000" and not {"bank", "by_us"} & set(books) and "checks" not in {x["code"] for x in ask(c, "books")["lists"]}
    assert nums(ask(client_for(owner, t), "stock", other))["value"] == "1.000"


def test_features_off_salons_and_unknown_sections(shop, company_a):  # noqa: F811
    from apps.identity.models import User
    t, owner, branch = shop
    everything_on(t)
    c = client_for(owner, t)
    assert "expiry" in nums(ask(c, "stock"))
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="expiry"), defaults={"enabled": False})
    assert "expiry" not in nums(ask(c, "stock"))
    assert c.get(f"{API}nothing/summary").status_code == 404
    assert client_for(User.objects.get(email="owner@mykids.test"), company_a[0]).get(f"{API}sales/summary").status_code == 404
