"""Cash handed over when the goods come, before the accounting approval, and the switch of the whole approval."""
import threading
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import connection
from django.utils import timezone

from apps.accounting.models import FiscalPeriod, JournalEntry
from apps.accounting.services.closing import checklist
from apps.audit.models import AuditLog
from apps.core.dates import accounting_date
from apps.features.models import CashRule, Feature, TenantFeature
from apps.features.services import cash as law
from apps.identity.models import User
from apps.inventory.models import BuyingSettings, PurchaseInvoice, SupplierBill, SupplierPayment
from apps.inventory.services import invoices
from apps.pos.services.sales import open_session
from apps.tenancy.context import tenant_context
from tests.conftest import add_member
from tests.test_features import code
from tests.test_invoice_files import picture, put
from tests.test_purchase_invoice import URL, approve, count, paper, people, sent, shop  # noqa: F401
from tests.test_retail_procurement import books_ok, supplier
from tests.test_retail_products import API, balance, product
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_stock import client_for, grn, second_branch


@pytest.fixture
def drawer(shop):  # noqa: F811
    _, owner, branch = shop
    return open_session(branch, D("500"), owner, source="owner")


def known(sup, branch):
    """An invoice of this supplier that the accounts approved some time ago."""
    day = accounting_date() - timedelta(days=40)
    PurchaseInvoice.objects.get_or_create(supplier=sup, number=f"OLD-{sup.id}", defaults={
        "branch": branch, "supplier_ref": f"OLD-{sup.id}", "invoice_date": day, "status": "approved", "created_by": User.objects.first(), "approved_by": User.objects.first(), "approved_at": timezone.now()})
    return sup


def came(people, branch, sup, a, qty=2, got=None, price="5", ref="INV-1", pic="white", new=False, **kw):  # noqa: F811
    buyer, counter, _ = people
    if not new:
        known(sup, branch)
    inv = sent(buyer, paper(branch, sup, [(a, qty, price)], ref=ref, **kw))
    if pic:
        assert put(buyer, inv, picture(pic)).status_code == 201
    return count(counter, inv, qty if got is None else got)


def hand(c, inv, **kw):
    now = c.get(f"{URL}/{inv['id']}").json()
    return c.post(f"{URL}/{inv['id']}/cash", {"version": now["version"], "amount": (now["waiting"] or {}).get("amount", "0"), **kw})


def test_paid_at_the_door_and_checked_afterwards(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    buyer, counter, boss = people
    inv = came(people, branch, supplier(), product(owner), delivery="3")
    assert counter.get(f"{URL}/{inv['id']}").json()["cash"] == {"problem": None, "left": "20.000", "branch_left": "100.000"}
    r = hand(counter, inv)
    assert r.status_code == 201, r.content
    done = r.json()
    assert done["status"] == "approved" and done["approved"] is None and done["balance"] == "0.000" and done["cash_to_check"] and done["cash_paid"]["amount"] == "13.000"
    assert balance("GRNI") == 0 and balance("AP_SUPPLIERS") == 0 and SupplierPayment.objects.filter(method="cash", cash_session=drawer).count() == 2
    books_ok(t)
    posted = JournalEntry.objects.count()
    assert [x["id"] for x in boss.get(f"{URL}?cash=unchecked").json()["results"]] == [inv["id"]]
    assert counter.post(f"{URL}/{inv['id']}/cash-ok", {}).status_code == 403
    assert code(boss.post(f"{URL}/{inv['id']}/cash-problem", {})) == "reason_required"
    seen = boss.post(f"{URL}/{inv['id']}/cash-problem", {"reason": "the paper says another shop"}).json()
    assert seen["cash_paid"]["problem"] and seen["cash_paid"]["note"] == "the paper says another shop" and not seen["cash_to_check"]
    assert code(boss.post(f"{URL}/{inv['id']}/cash-ok", {})) == "invoice_cash_checked"
    period = FiscalPeriod.objects.get(legal_entity=branch.legal_entity, start_date__lte=accounting_date(), end_date__gte=accounting_date())
    told = lambda: [(f["level"], f["amount"]) for f in checklist(period) if f["code"] == "invoices_cash_problem"]                   # noqa: E731
    assert seen["cash_problem_open"] and told() == [("reason", "13.000")]
    assert [x["id"] for x in boss.get(f"{URL}?cash=open").json()["results"]] == [inv["id"]]
    assert code(boss.patch(API + "stock/settings", {"invoice_approval": False})) == "invoice_approval_waiting"
    assert counter.post(f"{URL}/{inv['id']}/cash-settled", {"reason": "done"}).status_code == 403
    assert code(boss.post(f"{URL}/{inv['id']}/cash-settled", {})) == "reason_required"
    assert JournalEntry.objects.count() == posted                                        # the check posts nothing
    sup = PurchaseInvoice.objects.get(id=inv["id"]).supplier
    more = came(people, branch, sup, product(owner, "Second"), qty=1, ref="INV-2", pic="red")
    posted = JournalEntry.objects.count()                                                # with the receipt of the second invoice
    assert code(hand(counter, more)) == "invoice_cash_problem_first"                     # no more cash to this supplier until it is put right
    over = boss.post(f"{URL}/{inv['id']}/cash-settled", {"reason": "the shop gave it back"}).json()
    assert over["cash_paid"]["settled"] and over["cash_paid"]["problem"] and not over["cash_problem_open"] and told() == []
    assert code(boss.post(f"{URL}/{inv['id']}/cash-settled", {"reason": "again"})) == "invoice_cash_no_problem"
    assert JournalEntry.objects.count() == posted and not boss.get(f"{URL}?cash=unchecked").json()["results"]
    assert AuditLog.objects.filter(action="inventory.invoice_cash_on_arrival").exists() and AuditLog.objects.filter(action="inventory.invoice_cash_checked").exists()


def test_what_stands_in_the_way(shop, people, drawer, monkeypatch):  # noqa: F811
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup = product(owner), supplier()
    bare = came(people, branch, sup, a, pic=None)
    assert code(hand(counter, bare)) == "invoice_cash_paper"
    assert put(counter, bare, picture("blue")).status_code == 201                       # whoever counted may add it at the door
    with monkeypatch.context() as m:
        m.setattr(invoices, "accounting_date", lambda: accounting_date() + timedelta(days=1))
        assert code(hand(counter, bare)) == "invoice_cash_today"
    assert hand(counter, bare, amount="9").status_code == 409 and hand(counter, bare, version=99).status_code == 409
    more = came(people, branch, sup, a, qty=1, got=2, ref="INV-2", pic="red")
    assert code(hand(counter, more)) == "invoice_cash_undecided"                         # one more than the paper says
    waiting = sent(buyer, paper(branch, sup, [(a, 1, "5")], ref="INV-3"))
    assert counter.post(f"{URL}/{waiting['id']}/cash", {"version": 2, "amount": "5"}).status_code == 409      # nothing has come
    assert not SupplierBill.objects.exists() and not SupplierPayment.objects.exists()
    books_ok(t)


def test_the_limit_is_for_a_supplier_and_a_day(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    counter = people[1]
    a, sup = product(owner), supplier()
    assert hand(counter, came(people, branch, sup, a, qty=3)).status_code == 201         # 15 of 20
    second = came(people, branch, sup, a, qty=2, ref="INV-2", pic="red")
    r = hand(counter, second)
    assert code(r) == "invoice_cash_limit" and r.json()["error"]["details"]["left"] == "5.000"
    assert hand(counter, came(people, branch, sup, a, qty=1, ref="INV-3", pic="blue")).status_code == 201       # exactly the rest
    assert code(hand(counter, came(people, branch, supplier("Other"), a, qty=5, ref="INV-4", pic="green"))) == "invoice_cash_limit"
    PurchaseInvoice.objects.filter(cash_on__isnull=False).update(cash_on=accounting_date() - timedelta(days=1))
    assert hand(counter, second).status_code == 201                                      # another day
    BuyingSettings.objects.update(cash_limit=0)
    assert code(hand(counter, came(people, branch, supplier("Third"), a, qty=1, ref="INV-5", pic="black"))) == "invoice_cash_limit"
    books_ok(t)


def test_eight_of_ten_are_paid_and_the_rest_waits(shop, people, drawer):  # noqa: F811
    """Never more than what came; the second delivery goes the ordinary way."""
    t, owner, branch = shop
    _, counter, boss = people
    inv = came(people, branch, supplier(), product(owner), qty=10, got=8, price="2")
    assert code(hand(counter, inv, amount="20")) == "invoice_changed"
    done = hand(counter, inv).json()
    assert done["status"] == "partial" and done["cash_paid"]["amount"] == "16.000" and balance("AP_SUPPLIERS") == 0
    count(counter, inv, 2)
    assert code(hand(counter, inv)) == "invoice_cash_first_only"
    assert approve(boss, inv["id"])["cash_to_check"]                                     # an approval of the rest is not the check of the cash
    assert boss.post(f"{URL}/{inv['id']}/cash-ok", {}).status_code == 200
    books_ok(t)


def test_needs_an_open_drawer_and_keeps_to_the_law(shop, people, monkeypatch):  # noqa: F811
    t, owner, branch = shop
    counter = people[1]
    inv = came(people, branch, supplier(), product(owner))
    assert code(hand(counter, inv)) == "no_open_session" and not SupplierBill.objects.exists()
    open_session(branch, D("100"), owner, source="owner")
    monkeypatch.setattr(law, "rules", lambda *a, **k: [CashRule(mode="whole", amount=D("9"), starts_on=accounting_date())])
    assert code(hand(counter, inv)) == "cash_over_limit" and not SupplierBill.objects.exists()
    assert PurchaseInvoice.objects.get(id=inv["id"]).status == "accounting" and balance("GRNI") == D("-10")
    books_ok(t)


def test_one_person_does_not_do_all_of_it(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    buyer, counter, boss = people
    a = product(owner)
    mine = came((buyer, buyer, boss), branch, supplier(), a)
    assert buyer.get(f"{URL}/{mine['id']}").json()["cash"]["problem"] == "invoice_cash_alone"
    assert code(hand(buyer, mine)) == "invoice_cash_alone" and not SupplierBill.objects.exists()
    assert hand(counter, mine).status_code == 201                                        # somebody else hands the money over
    sup = known(supplier("Other"), branch)
    r = boss.post(API + "inventory/receipts", {"branch_id": branch.id, "supplier_id": sup.id, "lines": [{"product_id": a.id, "qty": "1", "unit_cost": "5"}]})
    assert r.status_code == 201, r.content
    own = sent(boss, paper(branch, sup, [(a, 1, "5")], ref="INV-2"))                     # goods already in stock, brought in by the same person
    assert put(boss, own, picture("red")).status_code == 201
    assert boss.post(f"{URL}/{own['id']}/take-receipt", {"receipt_id": r.json()["id"]}).status_code == 200
    assert code(hand(boss, own)) == "invoice_cash_alone"
    books_ok(t)


def test_a_shop_of_one_person_may_pay_and_it_is_marked(shop, drawer):  # noqa: F811
    t, owner, branch = shop
    boss = client_for(owner, t)
    done = hand(boss, came((boss, boss, boss), branch, supplier(), product(owner))).json()
    assert done["alone"] and done["cash_to_check"]
    assert boss.post(f"{URL}/{done['id']}/cash-ok", {}).status_code == 200


def test_a_second_person_checks(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    buyer, counter, boss = people
    inv = came(people, branch, supplier(), product(owner))
    assert hand(boss, inv).status_code == 201
    add_member(t, "acc@x.test", "accountant")
    assert code(boss.post(f"{URL}/{inv['id']}/cash-ok", {})) == "needs_second_person"


def test_who_may_pay(shop, people, drawer, company_b):  # noqa: F811
    from rest_framework.test import APIClient

    t, owner, branch = shop
    inv = came(people, branch, supplier(), product(owner))
    body = {"version": inv["version"], "amount": "10"}
    far = client_for(add_member(t, "far@x.test", "branch_manager", branch=second_branch(t)), t)
    hair = client_for(add_member(t, "hair@x.test", "service_provider"), t)
    tb = company_b[0]
    with tenant_context(tb.id):
        TenantFeature.objects.update_or_create(tenant=tb, feature=Feature.objects.get(code="purchase_orders"), defaults={"enabled": True})
        other = client_for(User.objects.get(email="owner@gentle.test"), tb)
    for c in (far, hair, other, APIClient()):
        for step in ("cash", "cash-ok"):
            assert c.post(f"{URL}/{inv['id']}/{step}", body).status_code in (401, 403, 404)
    with tenant_context(t.id):
        assert not SupplierPayment.objects.exists() and hand(people[1], inv).status_code == 201


def _together(t, *jobs):
    out = []

    def go(job):
        try:
            with tenant_context(t.id):
                job()
                out.append("ok")
        except Exception as e:  # noqa: BLE001
            out.append(getattr(e, "code", repr(e)))
        finally:
            connection.close()
    all_ = [threading.Thread(target=go, args=(j,)) for j in jobs]
    [x.start() for x in all_]
    [x.join() for x in all_]
    return sorted(out)


@pytest.mark.django_db(transaction=True)
def test_two_at_once_share_one_limit(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    a, sup = product(owner), supplier()
    rows = [came(people, branch, sup, a, qty=3, ref=f"INV-{n}", pic=c) for n, c in ((1, "white"), (2, "red"))]
    pay = [lambda i=i: invoices.pay_on_arrival(PurchaseInvoice.objects.get(id=i["id"]), user=owner, version=i["version"], amount=D("15")) for i in rows]
    assert _together(t, *pay) == ["invoice_cash_limit", "ok"]
    books_ok(t)


@pytest.mark.django_db(transaction=True)
def test_two_suppliers_at_once_share_the_day(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    BuyingSettings.objects.update(cash_day_limit=25)
    a = product(owner)
    rows = [came(people, branch, supplier(n), a, qty=3, pic=c) for n, c in (("One", "white"), ("Two", "red"))]
    pay = [lambda i=i: invoices.pay_on_arrival(PurchaseInvoice.objects.get(id=i["id"]), user=owner, version=i["version"], amount=D("15")) for i in rows]
    assert _together(t, *pay) == ["invoice_cash_day_limit", "ok"]
    books_ok(t)


@pytest.mark.django_db(transaction=True)
def test_paid_while_it_is_being_approved(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    inv = came(people, branch, supplier(), product(owner))
    one = {"user": owner, "version": inv["version"], "amount": D("10")}
    out = _together(t, lambda: invoices.pay_on_arrival(PurchaseInvoice.objects.get(id=inv["id"]), **one),
                    lambda: invoices.approve(PurchaseInvoice.objects.get(id=inv["id"]), may_accept=True, **one))
    assert out == ["ok", "purchase_wrong_status"] and SupplierBill.objects.count() == 1 and SupplierPayment.objects.count() in (0, 1)
    books_ok(t)


def test_closing_a_month_names_it(shop, people, drawer):  # noqa: F811
    from apps.accounting.models import FiscalPeriod
    t, owner, branch = shop
    inv = came(people, branch, supplier(), product(owner))
    assert hand(people[1], inv).status_code == 201
    period = FiscalPeriod.objects.get(legal_entity=branch.legal_entity, start_date__lte=accounting_date(), end_date__gte=accounting_date())
    found = {f["code"]: f for f in checklist(period)}
    assert found["invoices_cash_to_check"]["level"] == "reason" and found["invoices_cash_to_check"]["amount"] == "10.000"


def test_the_switch(shop, people):  # noqa: F811
    t, owner, branch = shop
    buyer, counter, boss = people
    url = API + "stock/settings"

    def turn(**v):
        return boss.patch(url, v, format="json")
    inv = sent(buyer, paper(branch, supplier(), [(product(owner), 1, "5")]))
    assert code(turn(invoice_approval=False)) == "invoice_approval_waiting"
    assert code(turn(cash_limit=None)) == "invoice_cash_limit_needed"
    assert turn(cash_limit="-1").status_code == 400
    assert code(turn(cash_day_limit=None)) == "invoice_cash_limit_needed" and turn(cash_day_limit="-1").status_code == 400
    assert buyer.patch(url, {"invoice_approval": False}, format="json").status_code == 403
    assert buyer.post(f"{URL}/{inv['id']}/cancel", {"reason": "x"}).status_code == 200
    assert turn(invoice_approval=False, cash_limit=None, cash_day_limit=None).json()["invoice_approval"] is False
    assert code(turn(invoice_approval=True)) == "invoice_cash_limit_needed"
    assert code(turn(invoice_approval=True, cash_limit="5")) == "invoice_cash_limit_needed"
    TenantFeature.objects.filter(feature__code="purchase_orders").update(enabled=False)
    assert turn(invoice_approval=True, cash_limit="0", cash_day_limit="0").status_code == 403                # there would be no screen to write them in
    TenantFeature.objects.filter(feature__code="purchase_orders").update(enabled=True)
    assert turn(invoice_approval=True, cash_limit="0", cash_day_limit="0").json()["cash_limit"] == "0.000"
    assert AuditLog.objects.filter(action="inventory.buying_settings").exists()


def test_a_branch_without_the_screens_keeps_its_bills(shop, people):  # noqa: F811
    t, owner, branch = shop
    boss = people[2]
    g = grn(owner, branch, product(owner), 1)
    bill = {"supplier_ref": "X", "amount": str(g.total)}
    assert code(boss.post(API + f"inventory/receipts/{g.id}/bill", bill)) == "bill_needs_approval"
    TenantFeature.objects.filter(feature__code="purchase_orders").update(enabled=False)
    assert boss.post(API + f"inventory/receipts/{g.id}/bill", bill).status_code == 201


def test_never_more_than_the_drawer_holds(shop, people):  # noqa: F811
    t, owner, branch = shop
    counter = people[1]
    open_session(branch, D("9.999"), owner, source="owner")
    a = product(owner)
    inv = came(people, branch, supplier(), a)
    r = hand(counter, inv)
    assert code(r) == "invoice_cash_drawer" and not r.json()["error"].get("details")      # the amount is not told
    assert not SupplierBill.objects.exists() and balance("GRNI") == D("-10")
    assert hand(counter, came(people, branch, supplier("Other"), a, qty=1, ref="INV-2", pic="red")).status_code == 201
    assert code(hand(counter, inv)) == "invoice_cash_drawer"                             # 4.999 left
    books_ok(t)


def test_one_total_for_the_branch_whatever_the_supplier(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    _, counter, _ = people
    BuyingSettings.objects.update(cash_day_limit=25)
    a = product(owner)
    assert hand(counter, came(people, branch, supplier("One"), a, qty=3)).status_code == 201
    two = came(people, branch, supplier("Two"), a, qty=3, pic="red")
    r = hand(counter, two)
    assert code(r) == "invoice_cash_day_limit" and r.json()["error"]["details"]["left"] == "10.000"
    assert counter.get(f"{URL}/{two['id']}").json()["cash"] == {"problem": "invoice_cash_day_limit", "left": "20.000", "branch_left": "10.000"}
    assert hand(counter, came(people, branch, supplier("Three"), a, qty=2, pic="blue")).status_code == 201         # exactly the rest
    b2 = second_branch(t)
    PurchaseInvoice.objects.filter(cash_on__isnull=False, supplier__name="One").update(branch=b2)                   # another branch has its own
    assert hand(counter, two).status_code == 201
    PurchaseInvoice.objects.filter(cash_on__isnull=False).update(cash_on=accounting_date() - timedelta(days=1))
    assert hand(counter, came(people, branch, supplier("Four"), a, qty=4, pic="green")).status_code == 201         # another day
    books_ok(t)


def test_a_new_supplier_waits_for_the_first_approval(shop, people, drawer):  # noqa: F811
    t, owner, branch = shop
    _, counter, boss = people
    a, sup = product(owner), supplier("New")
    first = came(people, branch, sup, a, new=True)
    assert counter.get(f"{URL}/{first['id']}").json()["cash"]["problem"] == "invoice_cash_new_supplier"
    assert code(hand(counter, first)) == "invoice_cash_new_supplier" and not SupplierBill.objects.exists()
    approve(boss, first["id"])
    assert hand(counter, came(people, branch, sup, a, new=True, ref="INV-2", pic="red")).status_code == 201
    # cash that turned out wrong does not make a supplier known; cash found right does
    other = known(supplier("Other"), branch)
    paid = hand(counter, came(people, branch, other, a, ref="INV-3", pic="blue")).json()
    PurchaseInvoice.objects.filter(number=f"OLD-{other.id}").delete()
    later = came(people, branch, other, a, qty=1, new=True, ref="INV-4", pic="green")
    assert code(hand(counter, later)) == "invoice_cash_new_supplier"
    assert boss.post(f"{URL}/{paid['id']}/cash-problem", {"reason": "nobody knows them"}).status_code == 200
    assert code(hand(counter, later)) == "invoice_cash_new_supplier"
    PurchaseInvoice.objects.filter(id=paid["id"]).update(cash_problem=False, check_note="")
    assert hand(counter, later).status_code == 201
    books_ok(t)
