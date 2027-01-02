"""Supplier invoices with a stock and an accounting approval: what reaches the books, when, and by whom."""
import threading
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import connection

from apps.accounting.models import FiscalPeriod, JournalEntry, JournalLine
from apps.core.dates import accounting_date
from apps.features.models import Feature, TenantFeature
from apps.inventory.models import BuyingSettings, GoodsReceipt, InvoiceReceipt, LandedCost, PurchaseInvoice, StockLevel, SupplierBill, SupplierPayment, SupplierReturn
from apps.finance.services import tax
from apps.inventory.services import invoices, payables, purchasing
from apps.tenancy.context import tenant_context
from apps.tenancy.models import LegalEntity
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_accounting import STD
from tests.test_retail_procurement import approved, books_ok, supplier
from tests.test_retail_products import API, balance, product, sell
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_stock import client_for, grn, second_branch

URL = API + "purchasing/invoices"


@pytest.fixture
def shop(base_shop):  # noqa: F811
    t, owner, branch = base_shop
    for f in ("purchase_orders", "landed_cost", "units", "warehouses", "serials", "batches"):
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    BuyingSettings.objects.create(invoice_approval=True)
    return t, owner, branch


@pytest.fixture(params=["average", "fifo"])
def costed(shop, request):
    LegalEntity.objects.update(stock_method=request.param)
    return shop


@pytest.fixture
def people(shop):
    """One who buys, one who counts, and the owner who approves."""
    t, owner, _ = shop
    return [client_for(u, t) for u in (add_member(t, "buyer@x.test", "inventory_officer"), add_member(t, "counter@x.test", "cashier"), owner)]


def paper(branch, sup, lines, ref="INV-1", on=None, **kw):
    """lines: (product, qty, price). The total is what they add up to, unless it is given."""
    rows = [{"product_id": p.id, "qty": str(q), "unit_cost": str(c)} for p, q, c in lines]
    total = sum((D(str(q)) * D(str(c)) for _, q, c in lines), D(0)) - D(kw.get("discount", 0)) + D(kw.get("delivery", 0)) + D(kw.get("tax", 0))
    return {"branch_id": branch.id, "supplier_id": sup.id, "supplier_ref": ref, "invoice_date": str(on or accounting_date()), "total": str(total), "lines": rows, **kw}


def sent(c, body):
    r = c.post(URL, body)
    assert r.status_code == 201, r.content
    r = c.post(f"{URL}/{r.json()['id']}/send", {})
    assert r.status_code == 200, r.content
    return r.json()


def count(c, inv, *qty, **kw):
    lines = [{"line_id": ln["id"], "qty": str(q)} for ln, q in zip(inv["lines"], qty) if q]
    r = c.post(f"{URL}/{inv['id']}/count", {"lines": lines, **kw})
    assert r.status_code == 201, r.content
    return r.json()


def approve(c, pk, ok=True, **kw):
    now = c.get(f"{URL}/{pk}").json()
    r = c.post(f"{URL}/{pk}/approve", {"version": now["version"], "amount": (now["waiting"] or {}).get("amount", "0"), **kw})
    if ok:
        assert r.status_code == 201, r.content
        return r.json()
    return r


def stock_value(p):
    return sum(StockLevel.objects.filter(product=p).values_list("value", flat=True))


def test_nothing_reaches_the_books_before_its_approval(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup = product(owner), supplier(credit_days=30)
    inv = sent(buyer, paper(branch, sup, [(a, 10, "5")], on=accounting_date()))
    assert inv["status"] == "counting" and not JournalEntry.objects.filter(source_type__startswith="inventory").exists() and not StockLevel.objects.filter(qty__gt=0).exists()
    seen = counter.get(f"{URL}/{inv['id']}").json()                     # whoever counts does not see what the paper says
    assert seen["amount_hidden"] and "total" not in seen and not {"qty", "unit_cost", "open"} & set(seen["lines"][0])
    assert count(counter, inv, 10)["status"] == "accounting"
    assert balance("GRNI") == D("-50") and balance("AP_SUPPLIERS") == 0 and stock_value(a) == D("50")
    assert counter.post(f"{URL}/{inv['id']}/approve", {"version": 2, "amount": "50"}).status_code == 403
    done = approve(boss, inv["id"])
    assert done["status"] == "approved" and done["balance"] == "50.000" and not done["alone"]
    assert balance("GRNI") == 0 and balance("AP_SUPPLIERS") == D("-50")
    bill = SupplierBill.objects.get()
    assert bill.due_date == accounting_date() + timedelta(days=30) and bill.invoice_id == inv["id"]
    books_ok(t)


def test_eight_of_ten_then_the_other_two(costed, people):
    t, owner, branch = costed
    buyer, counter, boss = people
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 10, "5")], discount="1", total="52", delivery="3"))
    count(counter, inv, 8)
    got = approve(boss, inv["id"])
    assert got["status"] == "partial" and got["lines"][0]["open"] == "2" and got["lines"][0]["claim"] == "9.800"
    assert [b["kind"] for b in got["bills"]] == ["goods", "delivery"] and balance("AP_SUPPLIERS") == D("-42.2") and balance("GRNI") == 0
    assert stock_value(a) == D("42.2")                                   # 8 of the discounted price, and the delivery
    books_ok(t)
    count(counter, inv, 2)
    got = approve(boss, inv["id"])
    assert got["status"] == "approved" and balance("AP_SUPPLIERS") == D("-52") and stock_value(a) == D("52") and LandedCost.objects.count() == 1
    books_ok(t)


def test_missing_pieces_are_a_claim_until_dropped(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 10, "5")]))
    count(counter, inv, 8)
    approve(boss, inv["id"])
    line = {"line_id": inv["lines"][0]["id"]}
    assert code(boss.post(f"{URL}/{inv['id']}/drop-claim", line)) == "reason_required"
    assert buyer.post(f"{URL}/{inv['id']}/drop-claim", {**line, "reason": "credit note 7"}).status_code == 403
    n = JournalEntry.objects.count()
    r = boss.post(f"{URL}/{inv['id']}/drop-claim", {**line, "reason": "credit note 7"}).json()
    assert r["status"] == "approved" and r["lines"][0]["dropped"] == "2" and JournalEntry.objects.count() == n
    books_ok(t)


def test_price_difference_belongs_to_its_own_line(costed, people):
    """+5 on one product and -5 on another must not vanish in the total."""
    t, owner, branch = costed
    buyer, counter, boss = people
    a, b, sup = product(owner), product(owner, name="Tea"), supplier()
    o = approved(client_for(owner, t), branch, sup, [{"product_id": a.id, "qty": "10", "unit_cost": "2"}, {"product_id": b.id, "qty": "10", "unit_cost": "2"}])
    body = paper(branch, sup, [(a, 10, "2.5"), (b, 10, "1.5")], order_id=o["id"])
    for ln, mine in zip(body["lines"], o["lines"]):
        ln["order_line_id"] = mine["id"]
    inv = sent(buyer, body)
    seen = count(counter, inv, 10, 10)
    assert stock_value(a) == stock_value(b) == D("20")                   # at the order's price until the accountant speaks
    assert seen["waiting"]["difference"] == "10.000"
    sell(t, owner, branch, [{"product_id": a.id, "qty": "4"}])
    assert code(approve(boss, inv["id"], ok=False)) == "reason_required"
    approve(boss, inv["id"], reason="new price list")
    assert stock_value(a) == D("15") and stock_value(b) == D("15") and balance("AP_SUPPLIERS") == D("-40") and balance("GRNI") == 0
    books_ok(t)


def test_only_who_may_post_entries_accepts_a_difference(shop, people):
    from apps.tenancy.models import Role
    t, owner, branch = shop
    buyer, counter, _ = people
    a, sup = product(owner), supplier()
    o = approved(client_for(owner, t), branch, sup, [{"product_id": a.id, "qty": "1", "unit_cost": "2"}])
    body = paper(branch, sup, [(a, 1, "3")], order_id=o["id"])
    body["lines"][0]["order_line_id"] = o["lines"][0]["id"]
    inv = sent(buyer, body)
    count(counter, inv, 1)
    m = add_member(t, "clerk@x.test", "accountant")
    Role.objects.filter(tenant=t, key="accountant").update(permissions=["inventory.bill.approve"])
    assert code(approve(client_for(m, t), inv["id"], ok=False, reason="ok")) == "invoice_difference_right"
    books_ok(t)


@pytest.mark.parametrize("choice", ["free", "later"])
def test_more_came_than_was_invoiced(costed, people, choice):
    t, owner, branch = costed
    buyer, counter, boss = people
    a, sup = product(owner), supplier()
    inv = sent(buyer, paper(branch, sup, [(a, 8, "5")]))
    got = count(counter, inv, 10)
    extra = next(r for r in got["waiting"]["receipts"] if r["extra"])
    assert got["waiting"]["amount"] == "40.000" and extra["received_value"] == "10.000"
    assert code(approve(boss, inv["id"], ok=False)) == "invoice_extra_undecided"
    if choice == "free":
        sell(t, owner, branch, [{"product_id": a.id, "qty": "9"}])
    done = approve(boss, inv["id"], reason="bonus", extras=[{"receipt_id": extra["id"], "action": choice}])
    assert done["status"] == "approved" and balance("AP_SUPPLIERS") == D("-40")
    books_ok(t)
    if choice == "free":
        assert balance("GRNI") == 0 and stock_value(a) + balance("COGS_PRODUCTS") == D("40")
        return
    # its invoice comes later, for goods that are already in stock
    assert balance("GRNI") == D("-10")
    second = sent(buyer, paper(branch, sup, [(a, 2, "5")], ref="INV-2"))
    r = buyer.post(f"{URL}/{second['id']}/take-receipt", {"receipt_id": extra["id"]})
    assert r.status_code == 200 and r.json()["status"] == "accounting", r.content
    approve(boss, second["id"])
    assert balance("GRNI") == 0 and balance("AP_SUPPLIERS") == D("-50") and StockLevel.objects.get(product=a).qty == 10 and GoodsReceipt.objects.count() == 2
    books_ok(t)


def test_a_product_that_is_not_on_the_paper_needs_a_price(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a, b = product(owner), product(owner, name="Tea")
    inv = sent(buyer, paper(branch, supplier(), [(a, 1, "5")]))
    body = {"lines": [{"line_id": inv["lines"][0]["id"], "qty": "1"}], "extras": [{"product_id": b.id, "qty": "2", "unit_cost": "0"}]}
    assert code(counter.post(f"{URL}/{inv['id']}/count", body)) == "invoice_extra_price"
    assert not StockLevel.objects.filter(qty__gt=0).exists() and PurchaseInvoice.objects.get().status == "counting"
    body["extras"][0]["unit_cost"] = "3"
    assert counter.post(f"{URL}/{inv['id']}/count", body).status_code == 201
    assert stock_value(b) == D("6")
    books_ok(t)


def send_goods_back(grn_id, owner, qty):
    g = GoodsReceipt.objects.get(id=grn_id)
    ln = g.lines.get()
    payables.send_back(receipt=g, lines=[{"line_id": ln.id, "qty": D(qty)}], reason="broken", user=owner)


def test_goods_returned_between_the_approvals(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup = product(owner), supplier()
    inv = sent(buyer, paper(branch, sup, [(a, 10, "5")]))
    seen = count(counter, inv, 10)
    send_goods_back(seen["receipts"][0]["id"], owner, 3)
    r = boss.post(f"{URL}/{inv['id']}/approve", {"version": seen["version"], "amount": "50"})
    assert code(r) == "invoice_changed" and r.json()["error"]["details"]["amount"] == "35.000"
    assert approve(boss, inv["id"])["status"] == "approved" and balance("AP_SUPPLIERS") == D("-35") and balance("GRNI") == 0
    books_ok(t)
    other = sent(buyer, paper(branch, sup, [(a, 2, "5")], ref="INV-2"))
    send_goods_back(count(counter, other, 2)["receipts"][0]["id"], owner, 2)
    assert approve(boss, other["id"])["status"] == "closed" and SupplierBill.objects.count() == 1 and balance("GRNI") == 0
    third = sent(buyer, paper(branch, sup, [(a, 2, "5")], ref="INV-3", delivery="4"))
    send_goods_back(count(counter, third, 2)["receipts"][0]["id"], owner, 2)
    assert code(approve(boss, third["id"], ok=False)) == "invoice_delivery_alone"
    books_ok(t)


def test_posting_date(shop, people):
    """Never before the goods, never in a closed month, and the supplier's own date is kept."""
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup, today = product(owner), supplier(), accounting_date()
    old = today.replace(day=1) - timedelta(days=5)
    inv = sent(buyer, paper(branch, sup, [(a, 1, "5")], on=old))
    count(counter, inv, 1)
    assert boss.get(f"{URL}/{inv['id']}").json()["waiting"]["posted_on"] == str(today)
    assert code(approve(boss, inv["id"], ok=False, posted_on=str(old))) == "invoice_posting_date"
    approve(boss, inv["id"])
    bill = SupplierBill.objects.get()
    assert bill.bill_date == old and JournalEntry.objects.get(source_type="inventory.bill", source_id=str(bill.id)).entry_date == today
    late = sent(buyer, paper(branch, sup, [(a, 1, "5")], ref="INV-2", on=today + timedelta(days=1)))
    count(counter, late, 1)
    assert boss.get(f"{URL}/{late['id']}").json()["waiting"]["posting_problem"] == "invoice_in_future"
    assert code(approve(boss, late["id"], ok=False)) == "invoice_in_future"
    books_ok(t)


def test_a_closed_month_moves_the_entry_to_the_next_open_one(shop, people, monkeypatch):
    t, owner, branch = shop
    buyer, counter, boss = people
    a, today = product(owner), accounting_date()
    last = today.replace(day=1) - timedelta(days=1)
    monkeypatch.setattr(purchasing, "accounting_date", lambda: last)     # the goods came last month
    if last.year != today.year:
        from apps.accounting.services.ledger import create_fiscal_year
        create_fiscal_year(branch.legal_entity, last.year)
    inv = sent(buyer, paper(branch, supplier(), [(a, 1, "5")], on=last))
    count(counter, inv, 1)
    monkeypatch.undo()
    assert boss.get(f"{URL}/{inv['id']}").json()["waiting"]["posted_on"] == str(last)
    FiscalPeriod.objects.filter(legal_entity=branch.legal_entity, start_date__lte=last, end_date__gte=last).update(status="closed")
    assert boss.get(f"{URL}/{inv['id']}").json()["waiting"]["posted_on"] == str(today.replace(day=1))
    approve(boss, inv["id"])
    assert JournalEntry.objects.get(source_type="inventory.bill").entry_date == today.replace(day=1) and balance("GRNI") == 0


def test_the_old_doors_are_closed(shop, people):
    t, owner, branch = shop
    boss = people[2]
    a, sup = product(owner), supplier()
    r = boss.post(API + "inventory/purchases", {"branch_id": branch.id, "supplier_id": sup.id, "supplier_ref": "X", "lines": [{"product_id": a.id, "qty": "1", "unit_cost": "2"}]})
    assert code(r) == "bill_needs_approval" and not GoodsReceipt.objects.exists()
    g = grn(owner, branch, a, 1)
    assert code(boss.post(API + f"inventory/receipts/{g.id}/bill", {"supplier_ref": "X", "amount": "2"})) == "bill_needs_approval"
    o = approved(boss, branch, sup, [{"product_id": a.id, "qty": "1", "unit_cost": "2"}])
    r = boss.post(API + f"purchasing/orders/{o['id']}/receive", {"lines": [{"line_id": o["lines"][0]["id"], "qty": "1"}], "supplier_ref": "X"})
    assert code(r) == "bill_needs_approval"
    r = boss.post(API + "purchasing/landed-costs", {"receipt_ids": [g.id], "supplier_id": sup.id, "kind": "freight", "amount": "1", "method": "value", "supplier_ref": "F"})
    assert code(r) == "bill_needs_approval"
    assert not SupplierBill.objects.exists()
    books_ok(t)


def test_switched_off_nothing_changes(shop, people):
    t, owner, branch = shop
    buyer, _, boss = people
    a, sup = product(owner), supplier()
    inv = sent(buyer, paper(branch, sup, [(a, 1, "5")]))
    count(buyer, inv, 1)
    BuyingSettings.objects.update(invoice_approval=False)
    assert code(buyer.post(URL, paper(branch, sup, [(a, 1, "5")], ref="INV-2"))) == "invoice_approval_off"
    body = {"branch_id": branch.id, "supplier_id": sup.id, "supplier_ref": "X", "lines": [{"product_id": a.id, "qty": "1", "unit_cost": "2"}]}
    assert boss.post(API + "inventory/purchases", body).status_code == 201
    g = GoodsReceipt.objects.get(paper__isnull=False)                     # its receipt still waits for its own approval
    assert code(boss.post(API + f"inventory/receipts/{g.id}/bill", {"supplier_ref": "Y", "amount": "5"})) == "bill_needs_approval"
    boss.patch(API + "stock/settings", {"invoice_approval": True}, format="json")
    assert boss.get(API + "stock/settings").json()["invoice_approval"] is False         # shown, and nobody can turn it on yet
    approve(boss, inv["id"])
    books_ok(t)


def test_the_same_invoice_twice(shop, people):
    t, owner, branch = shop
    buyer = people[0]
    a, sup, today = product(owner), supplier(), accounting_date()
    first = buyer.post(URL, paper(branch, sup, [(a, 1, "5")], ref="INV 0012")).json()
    for ref in ("inv-12", "INV/٠٠١٢", "Inv 12"):
        r = buyer.post(URL, paper(branch, sup, [(a, 1, "5")], ref=ref))
        assert code(r) == "invoice_duplicate" and r.json()["error"]["details"]["number"] == first["number"], ref
    assert buyer.post(URL, paper(branch, sup, [(a, 1, "5")], ref="INV 120")).status_code == 201
    assert buyer.post(URL, paper(branch, supplier("Other"), [(a, 1, "5")], ref="INV 0012")).status_code == 201
    other_year = today.replace(year=today.year - 1, day=1)
    assert code(buyer.post(URL, paper(branch, sup, [(a, 1, "5")], ref="INV 12", on=other_year))) == "invoice_number_other_year"
    assert buyer.post(URL, paper(branch, sup, [(a, 1, "5")], ref="INV 12", on=other_year, ref_note="they start again each year")).status_code == 201
    assert buyer.post(f"{URL}/{first['id']}/cancel", {"reason": "wrong"}).status_code == 200
    BuyingSettings.objects.update(invoice_approval=False)
    purchasing.record_bill(receipt=grn(owner, branch, a, 1), supplier_ref="B-7", amount=D("2"), user=owner)       # by another door
    BuyingSettings.objects.update(invoice_approval=True)
    sup = GoodsReceipt.objects.get().supplier
    assert code(buyer.post(URL, paper(branch, sup, [(a, 1, "5")], ref="b 07"))) == "invoice_duplicate"


def test_the_paper_must_add_up_and_a_strange_price_is_asked_about(shop, people):
    t, owner, branch = shop
    buyer = people[0]
    a, sup = product(owner), supplier()
    grn(owner, branch, a, 1, "5")
    pk = buyer.post(URL, paper(branch, sup, [(a, 1, "50")], total="51")).json()["id"]
    r = buyer.post(f"{URL}/{pk}/send", {})
    assert code(r) == "invoice_total_mismatch" and r.json()["error"]["details"]["difference"] == "1.000"
    assert buyer.put(f"{URL}/{pk}", paper(branch, sup, [(a, 1, "50")]), format="json").status_code == 200
    assert code(buyer.post(f"{URL}/{pk}/send", {})) == "invoice_price_far"
    assert buyer.post(f"{URL}/{pk}/send", {"confirm_prices": True}).json()["status"] == "counting"


def test_sent_back_keeps_what_was_counted(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a, b, sup = product(owner), product(owner, name="Tea"), supplier()
    inv = sent(buyer, paper(branch, sup, [(a, 5, "5")]))
    count(counter, inv, 5)
    assert buyer.post(f"{URL}/{inv['id']}/send-back", {"reason": "x"}).status_code == 403
    assert boss.post(f"{URL}/{inv['id']}/send-back", {"reason": "the price is 4"}).json()["status"] == "draft"
    assert code(buyer.post(f"{URL}/{inv['id']}/cancel", {"reason": "x"})) == "invoice_has_goods"
    line = inv["lines"][0]["id"]
    for lines in ([(b, 5, "4")], [(a, 4, "4")]):
        body = paper(branch, sup, lines)
        body["lines"][0]["id"] = line
        assert code(buyer.put(f"{URL}/{inv['id']}", body, format="json")) == "invoice_counted"
    assert code(buyer.put(f"{URL}/{inv['id']}", paper(branch, sup, [(a, 5, "4")]), format="json")) == "invoice_counted"     # the line left out
    body = paper(branch, sup, [(a, 5, "4")])
    body["lines"][0]["id"] = line
    assert buyer.put(f"{URL}/{inv['id']}", body, format="json").status_code == 200
    assert buyer.post(f"{URL}/{inv['id']}/send", {}).json()["status"] == "accounting"
    approve(boss, inv["id"], reason="corrected price")
    with tenant_context(t.id):
        assert balance("AP_SUPPLIERS") == D("-20") and stock_value(a) == D("20") and balance("GRNI") == 0
        books_ok(t)


def test_a_second_person_approves(shop, people):
    t, owner, branch = shop
    _, counter, boss = people
    a, sup = product(owner), supplier()
    inv = sent(boss, paper(branch, sup, [(a, 1, "5")]))
    count(counter, inv, 1)
    assert approve(boss, inv["id"])["alone"]                              # nobody else could: allowed, and marked
    accountant = client_for(add_member(t, "books@x.test", "accountant"), t)
    inv = sent(boss, paper(branch, sup, [(a, 1, "5")], ref="INV-2"))
    count(counter, inv, 1)
    assert code(approve(boss, inv["id"], ok=False)) == "needs_second_person"
    assert not approve(accountant, inv["id"])["alone"]
    inv = sent(counter, paper(branch, sup, [(a, 1, "5")], ref="INV-3"))
    count(boss, inv, 1)                                                    # whoever counted does not approve either
    assert code(approve(boss, inv["id"], ok=False)) == "needs_second_person"


def test_tax_is_claimed_with_the_part_that_is_billed(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    tax.register(branch.legal_entity, number="TRN-1", starts_on=accounting_date(), default=STD, user=owner)
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 3, "3.333")], delivery="1", tax="0.550"))
    count(counter, inv, 1)
    approve(boss, inv["id"])
    first = -balance("AP_SUPPLIERS")
    count(counter, inv, 2)
    approve(boss, inv["id"])
    assert first < D("11.549") and -balance("AP_SUPPLIERS") == D("11.549") and balance("TAX_INPUT") == D("0.550") and balance("GRNI") == 0
    books_ok(t)


def test_paying_the_paper(shop, people, monkeypatch):
    """One payment over several bills, and the cash law looks at the whole paper."""
    from apps.features.models import CashRule
    from apps.features.services import cash
    from apps.pos.services.sales import open_session
    t, owner, branch = shop
    buyer, counter, boss = people
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 10, "5")], delivery="10"))
    count(counter, inv, 10)
    assert code(boss.post(f"{URL}/{inv['id']}/pay", {"amount": "1", "reference": "T"})) == "overpayment"       # nothing is owed yet
    approve(boss, inv["id"])
    monkeypatch.setattr(cash, "rules", lambda *a, **k: [CashRule(mode="whole", amount=D("55"), starts_on=accounting_date())])
    open_session(branch, D("100"), owner, source="owner")
    r = boss.post(f"{URL}/{inv['id']}/pay", {"amount": "10", "method": "cash"})       # each bill is under 55, the paper is 60
    assert code(r) == "cash_over_limit"
    monkeypatch.setattr(cash, "rules", lambda *a, **k: [CashRule(mode="part", amount=D("52"), starts_on=accounting_date())])
    assert boss.post(f"{URL}/{inv['id']}/pay", {"amount": "45", "method": "cash"}).json()["balance"] == "15.000"
    assert code(boss.post(f"{URL}/{inv['id']}/pay", {"amount": "10", "method": "cash"})) == "cash_part_over_limit"
    assert SupplierPayment.objects.count() == 1                            # all or nothing
    assert code(boss.post(f"{URL}/{inv['id']}/pay", {"amount": "15.001", "reference": "T1"})) == "overpayment"
    assert boss.post(f"{URL}/{inv['id']}/pay", {"amount": "15", "reference": "T1"}).json()["balance"] == "0.000"
    assert balance("AP_SUPPLIERS") == 0 and SupplierPayment.objects.count() == 3
    books_ok(t)


def test_all_bills_or_none(shop, people, monkeypatch):
    t, owner, branch = shop
    buyer, counter, boss = people
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 10, "5")], delivery="10"))
    count(counter, inv, 10)

    def broken(**kw):
        raise purchasing.DomainError(code="landed_nothing_to_carry")
    monkeypatch.setattr(payables, "add_landed_cost", broken)
    assert approve(boss, inv["id"], ok=False).status_code >= 400
    assert not SupplierBill.objects.exists() and balance("GRNI") == D("-50") and PurchaseInvoice.objects.get().status == "accounting"
    books_ok(t)


def test_serials_and_batches_are_split_with_their_pieces(shop, people):
    from apps.inventory.models import Batch, Serial
    t, owner, branch = shop
    buyer, counter, boss = people
    phone, milk, sup = product(owner, name="Phone", track_serial=True), product(owner, track_batch=True), supplier()
    inv = sent(buyer, paper(branch, sup, [(phone, 1, "90"), (milk, 3, "1")]))
    lines = [{"line_id": inv["lines"][0]["id"], "qty": "2", "serials": [{"serial": "S1"}, {"serial": "S2"}]},
             {"line_id": inv["lines"][1]["id"], "qty": "5", "batches": [{"number": "B1", "qty": "2"}, {"number": "B2", "qty": "3"}]}]
    r = counter.post(f"{URL}/{inv['id']}/count", {"lines": lines})
    assert r.status_code == 201, r.content
    assert Serial.objects.count() == 2 and {b.number: b.levels.get().qty for b in Batch.objects.all()} == {"B1": 2, "B2": 3}
    extra = next(g for g in GoodsReceipt.objects.all() if g.paper.extra)
    assert extra.total == D("92") and {ln.qty for ln in extra.lines.all()} == {D("1"), D("2")}
    books_ok(t)


def test_signed_out_other_company_other_branch(shop, people, company_b):
    from rest_framework.test import APIClient

    from apps.identity.models import User
    t, owner, branch = shop
    buyer, counter, boss = people
    with tenant_context(t.id):
        far_branch = second_branch(t)
        a, sup = product(owner), supplier()
        inv = sent(buyer, paper(branch, sup, [(a, 1, "5")]))
        url = f"{URL}/{inv['id']}"
        assert boss.get(url).status_code == 200
        far = client_for(add_member(t, "far@x.test", "branch_manager", branch=far_branch), t)
        assert far.get(url).status_code in (403, 404) and far.get(URL).json()["results"] == []
        assert far.post(url + "/count", {"lines": [{"line_id": inv["lines"][0]["id"], "qty": "1"}]}).status_code in (403, 404)
        hair = client_for(add_member(t, "hair@x.test", "service_provider"), t)
        assert hair.get(url).status_code == 403 and hair.post(URL, paper(branch, sup, [(a, 1, "5")])).status_code == 403
    tb, ob = company_b[0], User.objects.get(email="owner@gentle.test")
    with tenant_context(tb.id):
        TenantFeature.objects.update_or_create(tenant=tb, feature=Feature.objects.get(code="purchase_orders"), defaults={"enabled": True})
        other = client_for(ob, tb)
    for r in (other.get(url), other.post(url + "/count", {"lines": []}), other.post(url + "/approve", {"version": 1, "amount": "5"}), other.post(url + "/pay", {"amount": "1"}),
              other.post(url + "/send", {})):
        assert r.status_code in (403, 404)
    assert APIClient().get(url).status_code in (401, 403)
    with tenant_context(t.id):
        assert PurchaseInvoice.objects.get().status == "counting" and not InvoiceReceipt.objects.exists()


def test_repeated_request_counts_once(shop, people):
    t, owner, branch = shop
    buyer, counter, _ = people
    a = product(owner)
    inv, key = sent(buyer, paper(branch, supplier(), [(a, 2, "5")])), uuid.uuid4().hex
    body = {"lines": [{"line_id": inv["lines"][0]["id"], "qty": "2"}]}
    for _ in range(2):
        assert counter.post(f"{URL}/{inv['id']}/count", body, HTTP_IDEMPOTENCY_KEY=key).status_code == 201
    assert GoodsReceipt.objects.count() == 1 and JournalLine.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_two_approvals_at_once(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 2, "5")]))
    now, out = count(counter, inv, 2), []

    def go():
        try:
            with tenant_context(t.id):
                invoices.approve(PurchaseInvoice.objects.get(id=inv["id"]), user=owner, version=now["version"], amount=D("10"), may_accept=True)
                out.append("ok")
        except Exception as e:  # noqa: BLE001
            out.append(getattr(e, "code", repr(e)))
        finally:
            connection.close()
    both = [threading.Thread(target=go) for _ in range(2)]
    [x.start() for x in both]
    [x.join() for x in both]
    with tenant_context(t.id):
        assert sorted(out) == ["ok", "purchase_wrong_status"] and SupplierBill.objects.count() == 1


def test_who_only_counts_cannot_get_round_the_blind_count(shop, people):
    t, owner, branch = shop
    buyer, counter, _ = people
    a, sup = product(owner), supplier()
    pk = buyer.post(URL, paper(branch, sup, [(a, 1, "5")])).json()["id"]
    hidden = {"total", "goods", "balance", "far_prices"}
    assert not hidden & set(counter.get(f"{URL}/{pk}").json()) and "total" not in counter.get(URL).json()["results"][0]
    for action in ("send", "cancel"):
        assert counter.post(f"{URL}/{pk}/{action}", {"reason": "x"}).status_code == 403
    assert counter.put(f"{URL}/{pk}", paper(branch, sup, [(a, 1, "1")]), format="json").status_code == 403
    assert buyer.post(f"{URL}/{pk}/send", {}).status_code == 200
    back = counter.post(f"{URL}/{pk}/send-back", {"reason": "nothing came"})
    assert back.status_code == 200 and back.json()["amount_hidden"] and not hidden & set(back.json())
    assert counter.post(f"{URL}/{pk}/send", {}).status_code == 403
    own = counter.post(URL, paper(branch, sup, [(a, 1, "5")], ref="INV-2")).json()       # what they wrote themselves they know
    assert own["total"] == "5.000" and counter.post(f"{URL}/{own['id']}/send", {}).status_code == 200


def test_a_paper_of_tax_alone_is_refused(shop, people):
    t, owner, branch = shop
    pk = people[0].post(URL, paper(branch, supplier(), [(product(owner), 1, "0")], tax="2")).json()["id"]
    assert code(people[0].post(f"{URL}/{pk}/send", {})) == "invoice_tax_alone"


@pytest.mark.parametrize("when", ["before", "after"])
def test_broken_pieces_are_replaced(costed, people, when):
    """10 at 5: two go back, two good ones come. 50 is owed in the end, whenever they went back."""
    t, owner, branch = costed
    buyer, counter, boss = people
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 10, "5")], delivery="1"))
    first = count(counter, inv, 10)["receipts"][0]["id"]
    if when == "after":
        approve(boss, inv["id"])
    send_goods_back(first, owner, 2)
    back = SupplierReturn.objects.get()
    if when == "after":
        assert balance("AP_SUPPLIERS") == D("-41")
    url = f"{URL}/{inv['id']}/replacement"
    r = buyer.post(url, {"return_id": back.id})
    assert r.status_code == 200 and r.json()["lines"][0]["open"] == "2", r.content
    assert code(buyer.post(url, {"return_id": back.id})) == "invoice_not_replaced"
    if when == "before":
        assert approve(boss, inv["id"])["status"] == "partial" and balance("AP_SUPPLIERS") == D("-41")
    books_ok(t)
    got = count(counter, inv, 2)
    assert got["waiting"]["amount"] == "10.000" and not any(r["extra"] for r in got["waiting"]["receipts"])
    assert approve(boss, inv["id"])["status"] == "approved"
    assert balance("AP_SUPPLIERS") == D("-51") and balance("GRNI") == 0 and StockLevel.objects.get(product=a).qty == 10
    books_ok(t)


def test_replaced_with_tax_to_the_fils(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    tax.register(branch.legal_entity, number="TRN-1", starts_on=accounting_date(), default=STD, user=owner)
    a, b = product(owner), product(owner, name="Tea")
    inv = sent(buyer, paper(branch, supplier(), [(a, 3, "3.333"), (b, 7, "1.111")], discount="1", tax="1.678"))
    total = D(boss.get(f"{URL}/{inv['id']}").json()["total"])
    first = count(counter, inv, 3, 7)["receipts"][0]["id"]
    approve(boss, inv["id"])
    for i, (x, y) in enumerate([(1, 2), (1, 1), (1, 4)]):
        g = GoodsReceipt.objects.get(id=first)
        rows = list(g.lines.order_by("id"))
        doc = payables.send_back(receipt=g, lines=[{"line_id": rows[0].id, "qty": D(x)}, {"line_id": rows[1].id, "qty": D(y)}], reason="broken", user=owner)
        assert buyer.post(f"{URL}/{inv['id']}/replacement", {"return_id": doc.id}).status_code == 200
        count(counter, inv, x, y)
        approve(boss, inv["id"])
        assert -balance("AP_SUPPLIERS") == total and balance("TAX_INPUT") == D("1.678") and balance("GRNI") == 0, i
        books_ok(t)


def test_goods_go_back_at_their_own_price(shop, people):
    """After a price difference per line, a debit note is at the line's price, not at the average of the bill."""
    t, owner, branch = shop
    buyer, counter, boss = people
    a, b, sup = product(owner), product(owner, name="Tea"), supplier()
    o = approved(client_for(owner, t), branch, sup, [{"product_id": a.id, "qty": "10", "unit_cost": "2"}, {"product_id": b.id, "qty": "10", "unit_cost": "2"}])
    body = paper(branch, sup, [(a, 10, "2.5"), (b, 10, "1.5")], order_id=o["id"])
    for ln, mine in zip(body["lines"], o["lines"]):
        ln["order_line_id"] = mine["id"]
    inv = sent(buyer, body)
    g = GoodsReceipt.objects.get(id=count(counter, inv, 10, 10)["receipts"][0]["id"])
    approve(boss, inv["id"], reason="new prices")
    la, lb = g.lines.order_by("id")
    assert payables.send_back(receipt=g, lines=[{"line_id": la.id, "qty": D(2)}], reason="x", user=owner).total == D("5")
    assert payables.send_back(receipt=g, lines=[{"line_id": lb.id, "qty": D(10)}], reason="x", user=owner).total == D("15")
    assert payables.send_back(receipt=g, lines=[{"line_id": la.id, "qty": D(8)}], reason="x", user=owner).total == D("20")
    assert balance("AP_SUPPLIERS") == 0
    books_ok(t)


@pytest.mark.django_db(transaction=True)
def test_two_cash_payments_on_two_bills_of_one_paper(shop, people, monkeypatch):
    from apps.features.models import CashRule
    from apps.features.services import cash
    from apps.pos.services.sales import open_session
    t, owner, branch = shop
    buyer, counter, boss = people
    inv = sent(buyer, paper(branch, supplier(), [(product(owner), 10, "5")], delivery="50"))
    count(counter, inv, 10)
    approve(boss, inv["id"])
    monkeypatch.setattr(cash, "rules", lambda *a, **k: [CashRule(mode="part", amount=D("60"), starts_on=accounting_date())])
    open_session(branch, D("200"), owner, source="owner")
    out = []

    def go(pk):
        try:
            with tenant_context(t.id):
                purchasing.pay_bill(bill=SupplierBill.objects.get(id=pk), amount=D("50"), method="cash", user=owner)
                out.append("ok")
        except Exception as e:  # noqa: BLE001
            out.append(getattr(e, "code", repr(e)))
        finally:
            connection.close()
    both = [threading.Thread(target=go, args=(pk,)) for pk in SupplierBill.objects.values_list("id", flat=True)]
    [x.start() for x in both]
    [x.join() for x in both]
    assert sorted(out) == ["cash_part_over_limit", "ok"]


def _came_last_month(monkeypatch, branch):
    from apps.accounting.services.ledger import create_fiscal_year
    last = accounting_date().replace(day=1) - timedelta(days=1)
    if last.year != accounting_date().year:
        create_fiscal_year(branch.legal_entity, last.year)
    monkeypatch.setattr(purchasing, "accounting_date", lambda: last)
    return last


@pytest.mark.parametrize("why", ["price", "delivery", "free"])
def test_what_changes_stock_value_is_dated_today(costed, people, monkeypatch, why):
    """Ten came last month, four are sold this month: last month's cost of sales stays at nothing."""
    from apps.accounting.services.posting import resolve_role
    t, owner, branch = costed
    buyer, counter, boss = people
    last = _came_last_month(monkeypatch, branch)
    a, sup = product(owner), supplier()
    body = paper(branch, sup, [(a, 10, "6" if why == "price" else "5")], on=last, **({"delivery": "10"} if why == "delivery" else {}))
    if why == "price":
        o = approved(client_for(owner, t), branch, sup, [{"product_id": a.id, "qty": "10", "unit_cost": "5"}])
        body["order_id"], body["lines"][0]["order_line_id"] = o["id"], o["lines"][0]["id"]
    inv = sent(buyer, body)
    count(counter, inv, 11 if why == "free" else 10)
    monkeypatch.undo()
    sell(t, owner, branch, [{"product_id": a.id, "qty": "4"}])
    w = boss.get(f"{URL}/{inv['id']}").json()["waiting"]
    assert w["posted_on"] == str(last if why == "free" else accounting_date())      # the extras can still be for a later invoice
    extra = {"extras": [{"receipt_id": r["id"], "action": "free"} for r in w["receipts"] if r["extra"]], "reason": "agreed"}
    assert code(approve(boss, inv["id"], ok=False, posted_on=str(last), **extra)) == "invoice_revalued_today"
    approve(boss, inv["id"], **extra)
    with tenant_context(t.id):
        early = JournalLine.objects.filter(entry__entry_date__lte=last, account=resolve_role(branch.legal_entity_id, "COGS_PRODUCTS"))
        assert not early.exists()
    books_ok(t)


def test_rounding_of_parts_is_not_a_price_difference(shop, people):
    """3 for 10.000: two come, one goes back, the third comes. Whoever may only approve approves it, without a reason."""
    from apps.tenancy.models import Role
    t, owner, branch = shop
    buyer, counter, _ = people
    plain = client_for(add_member(t, "plain@x.test", "accountant"), t)
    Role.objects.filter(tenant=t, key="accountant").update(permissions=["inventory.bill.approve"])
    a = product(owner)
    body = paper(branch, supplier(), [(a, 3, "3.334")], discount="0.002")
    inv = sent(buyer, body)
    first = count(counter, inv, 2)["receipts"][0]["id"]
    count(counter, inv, 1)
    send_goods_back(first, owner, 1)
    w = plain.get(f"{URL}/{inv['id']}").json()["waiting"]
    assert D(w["difference"]) == 0 and any(D(x["difference"]) for r in w["receipts"] for x in r["lines"])
    approve(plain, inv["id"])
    assert balance("GRNI") == 0
    books_ok(t)


def test_tax_of_an_unregistered_company_is_refused_before_the_goods(shop, people):
    t, owner, branch = shop
    pk = people[0].post(URL, paper(branch, supplier(), [(product(owner), 1, "5")], tax="1")).json()["id"]
    assert code(people[0].post(f"{URL}/{pk}/send", {})) == "invoice_tax_unregistered"


def test_the_screen_is_told_what_can_be_linked(shop, people):
    """Receipts without an invoice and returns that may be replaced: of this supplier and branch only, and nothing while the count is blind."""
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup = product(owner), supplier()
    extra = count(counter, sent(buyer, paper(branch, sup, [(a, 1, "5")])), 2)
    bonus = next(r for r in extra["waiting"]["receipts"] if r["extra"])
    approve(boss, extra["id"], extras=[{"receipt_id": bonus["id"], "action": "later"}])
    inv = sent(buyer, paper(branch, sup, [(a, 1, "5")], ref="INV-2"))
    assert [r["id"] for r in buyer.get(f"{URL}/{inv['id']}").json()["may_take"]] == [bonus["id"]]
    assert not {"may_take", "returns", "total"} & set(counter.get(f"{URL}/{inv['id']}").json())
    other = sent(buyer, paper(branch, supplier("Other"), [(a, 1, "5")]))
    assert buyer.get(f"{URL}/{other['id']}").json()["may_take"] == []
    grn_id = count(counter, other, 1)["receipts"][0]["id"]
    send_goods_back(grn_id, owner, 1)
    seen = buyer.get(f"{URL}/{other['id']}").json()["returns"]
    assert len(seen) == 1 and not seen[0]["replaced"]
    assert buyer.post(f"{URL}/{other['id']}/replacement", {"return_id": seen[0]["id"]}).json()["returns"][0]["replaced"]


def test_the_switch_is_shown_and_cannot_be_turned(shop):
    t, owner, _ = shop
    c = client_for(owner, t)
    assert c.get(API + "stock/settings").json()["invoice_approval"] is True
    assert c.patch(API + "stock/settings", {"invoice_approval": False}, format="json").status_code == 200
    with tenant_context(t.id):
        assert BuyingSettings.current().invoice_approval is True


@pytest.mark.parametrize("refunded", ["0", "4"])
def test_a_paid_paper_is_not_owed_again_for_replaced_goods(shop, people, refunded):
    """50 paid, two of ten go back and two new ones come: nothing is owed, except what the supplier gave back meanwhile."""
    t, owner, branch = shop
    buyer, counter, boss = people
    a = product(owner)
    inv = sent(buyer, paper(branch, supplier(), [(a, 10, "5")]))
    first = count(counter, inv, 10)["receipts"][0]["id"]
    approve(boss, inv["id"])
    assert boss.post(f"{URL}/{inv['id']}/pay", {"amount": "50", "reference": "T1"}).status_code == 201
    send_goods_back(first, owner, 2)
    doc = SupplierReturn.objects.get()
    if D(refunded):
        payables.refund(doc=doc, amount=D(refunded), method="transfer", reference="R1", user=owner)
    assert D(buyer.post(f"{URL}/{inv['id']}/replacement", {"return_id": doc.id}).json()["returns"][0]["credit"]) == 10 - D(refunded)
    count(counter, inv, 2)
    done = approve(boss, inv["id"])
    assert D(done["balance"]) == D(refunded) == -balance("AP_SUPPLIERS") and D(done["returns"][0]["credit"]) == 0
    assert code(boss.post(f"{URL}/{inv['id']}/pay", {"amount": "5", "reference": "T2"})) == "overpayment"
    books_ok(t)
