"""Who may do what: approving one's own work, prices, credit terms, costs and other branches' papers."""
import io
import json
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook

from apps.audit.models import AuditLog
from apps.core.errors import DomainError
from apps.core.services import tabular
from apps.customers.models import Customer, CustomerGroup
from apps.features.models import Feature, TenantFeature
from apps.imports.models import ImportJob
from apps.inventory.models import PriceList, PriceListItem, ProductUnit, Serial, Supplier, SupplierReturn, Unit, Warehouse
from apps.inventory.services import counts, payables, procurement, purchasing
from apps.loyalty.models import EarnRule, Promotion
from apps.pos.models import CashSession
from apps.pos.services import sales
from apps.tenancy.models import Membership, Role
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_hardening import race
from tests.test_retail_handheld import second_branch
from tests.test_retail_products import API, product, sheet
from tests.test_retail_stock import base_shop, client_for, grn, level, shop, stocked  # noqa: F401


@pytest.fixture(autouse=True)
def _features(shop):  # noqa: F811
    for f in ("customer_groups", "credit_limits", "price_lists", "import_center", "units", "purchase_orders", "product_catalogue", "barcode"):
        TenantFeature.objects.update_or_create(tenant=shop[0], feature=Feature.objects.get(code=f), defaults={"enabled": True})


def test_nobody_approves_their_own_count(shop):  # noqa: F811
    t, owner, branch = shop
    p = stocked(owner, branch, 10)
    boss = add_member(t, "boss@shop.test", "branch_manager", branch)
    clerk = add_member(t, "clerk@shop.test", "inventory_officer", branch)
    c = client_for(boss, t)
    for starter in (boss, clerk):           # started by them, or started by somebody else and counted by them
        n = counts.start(branch=branch, warehouse=None, scope="full", user=starter)
        counts.add(n, user=boss, product_id=p.id, qty="3")
        counts.submit(n, user=starter)
        assert code(c.post(API + f"stock/counts/{n.id}/approve", {})) == "needs_second_person"
        assert level(p, branch).qty == 10
        counts.cancel(n, user=owner, reason="x")
    n = counts.start(branch=branch, warehouse=None, scope="full", user=clerk)
    counts.add(n, user=clerk, product_id=p.id, qty="9")
    counts.submit(n, user=clerk)
    assert c.post(API + f"stock/counts/{n.id}/approve", {}).json()["status"] == "approved" and level(p, branch).qty == 9


def test_nobody_approves_or_settles_their_own_transfer(shop):  # noqa: F811
    t, owner, branch = shop
    b2, p = second_branch(), stocked(owner, branch, 10)
    boss = add_member(t, "boss@shop.test", "branch_manager", branch)
    Membership.objects.filter(user=boss).update(all_branches=True)
    c, o = client_for(boss, t), client_for(owner, t)
    url = API + f"stock/transfers/{c.post(API + 'stock/transfers', {'from_branch_id': branch.id, 'to_branch_id': b2.id, 'lines': [{'product_id': p.id, 'qty': '4'}]}).json()['id']}"
    assert code(c.post(url + "/approve", {})) == "needs_second_person"
    assert o.post(url + "/approve", {}).status_code == 200
    tr = c.post(url + "/send", {}).json()
    line = tr["lines"][0]["id"]
    assert c.post(url + "/receive", {"lines": [{"line_id": line, "qty": "1"}]}).json()["status"] == "review"
    lost = {"reason": "gone", "lines": [{"line_id": line, "lost": "3"}]}
    assert code(c.post(url + "/settle", lost)) == "needs_second_person"
    assert o.post(url + "/settle", lost).json()["status"] == "done"


def test_an_import_runs_with_the_rights_of_whoever_starts_it(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="10.000", sku="A1")
    officer = add_member(t, "o@shop.test", "inventory_officer", branch)
    o, c = client_for(owner, t), client_for(officer, t)
    pk = o.post(API + "imports", {"kind": "products", "file": sheet([["sku", "name", "sale price", "other"], ["A1", "Milk", "10", "1"]])}, format="multipart").json()["id"]
    url, opts = API + f"imports/{pk}", {"update_existing": True}
    assert o.post(url + "/check", opts).json()["status"] == "checked"
    # taking over the finished check of somebody else is not enough
    assert code(c.post(url + "/commit", {"skip_errors": True})) == "import_not_checked"
    r = c.post(url + "/check", {**opts, "mapping": {"sku": 0, "name_ar": 1, "sale_price": 3}}).json()
    assert [e["code"] for e in r["errors"]] == ["price_not_allowed"]
    # nor does the owner import what was matched differently since
    assert code(o.post(url + "/commit", {"skip_errors": True})) == "import_not_checked"
    c.post(url + "/commit", {"skip_errors": True})
    p.refresh_from_db()
    assert p.sale_price == 10 and ImportJob.objects.get().status == "done"
    assert AuditLog.objects.get(action="import.done").actor_id == officer.id


def test_packings_are_prices_too(shop):  # noqa: F811
    t, owner, branch = shop
    carton, piece = Unit.objects.get(code="carton"), Unit.objects.get(code="pc")
    p = product(owner, price="10.000", sku="A1", units=[{"unit": carton, "factor": D(24), "price": D("200.000")}])
    c = client_for(add_member(t, "o@shop.test", "inventory_officer", branch), t)
    url = API + f"retail/products/{p.id}"
    same = {"unit": carton.id, "factor": "24", "price": "200"}
    for units in ([], [{**same, "factor": "1"}], [{**same, "price": "1"}], [{"unit": carton.id, "factor": "1"}], [{**same, "price": None}]):
        assert c.patch(url, {"units": units}).status_code == 403, units
    assert c.patch(url, {"units": [same], "name_en": "ok"}).status_code == 200
    o = client_for(owner, t)
    assert o.patch(url, {"units": []}).status_code == 200                          # switched off by who may
    assert c.patch(url, {"units": [{"unit": carton.id, "factor": "1"}]}).status_code == 403
    assert c.patch(url, {"units": [same]}).status_code == 403
    assert o.patch(url, {"units": [same]}).status_code == 200
    assert piece.id == p.base_unit_id

    def bring(who, factor, price=None):
        head = ["sku", "name", "carton", "carton qty", *(["carton price"] if price is not None else [])]
        f = sheet([head, ["A1", "Milk", "carton", factor, *([price] if price is not None else [])]])
        pk = who.post(API + "imports", {"kind": "products", "file": f}, format="multipart").json()["id"]
        r = who.post(API + f"imports/{pk}/check", {"update_existing": True, "allow_repeat": True}).json()
        who.post(API + f"imports/{pk}/commit", {"skip_errors": True})
        u = ProductUnit.objects.get(product=p)
        return [e["code"] for e in r["errors"]], u.factor, u.price
    assert bring(c, "1") == (["price_not_allowed"], 24, D("200.000"))
    assert bring(c, "24") == ([], 24, D("200.000"))                                # no price in the sheet: it stays
    assert bring(c, "24", "") == ([], 24, D("200.000"))
    assert bring(o, "12", "110") == ([], 12, D("110.000"))


def test_a_suppliers_account_is_not_for_every_till(shop):  # noqa: F811
    t, owner, branch = shop
    b2, p = second_branch(), product(owner)
    here, there = grn(owner, branch, p, 1, "3.000"), grn(owner, b2, p, 1, "50.000")
    purchasing.record_bill(receipt=here, supplier_ref="HERE", amount="3", user=owner)
    purchasing.record_bill(receipt=there, supplier_ref="THERE", amount="50", user=owner)
    url = API + f"purchasing/suppliers/{here.supplier_id}"
    till = client_for(add_member(t, "k@shop.test", "cashier", branch), t)
    assert {till.get(url).status_code, till.get(url + "/statement").status_code} == {403}
    officer = client_for(add_member(t, "o@shop.test", "inventory_officer", branch), t)
    assert officer.get(url).json()["owed"] == "3.000"
    st = officer.get(url + "/statement").json()
    assert st["closing"] == "3.000" and "THERE" not in json.dumps(st)
    o = client_for(owner, t)
    assert o.get(url).json()["owed"] == o.get(url + "/statement").json()["closing"] == "53.000"


def test_leaving_a_credit_group_takes_the_credit_permission(shop):  # noqa: F811
    t, owner, branch = shop
    g, plain = CustomerGroup.objects.create(name_ar="آجل", credit_limit=D("25")), CustomerGroup.objects.create(name_ar="عادي")
    who = Customer.objects.create(full_name="x", phone="96555512345", group=g)
    boss, o = client_for(add_member(t, "b@shop.test", "branch_manager", branch), t), client_for(owner, t)
    url, group = API + f"customers/{who.id}", API + f"retail/customer-groups/{g.id}"
    for to in (None, plain.id):
        assert boss.patch(url, {"group": to}).status_code == 403
    assert boss.patch(group, {"is_active": False}).status_code == 403
    assert boss.patch(url, {"full_name": "y"}).status_code == 200 and boss.patch(url, {"group": g.id}).status_code == 200
    assert boss.patch(group, {"name_en": "Credit"}).status_code == 200
    assert boss.patch(API + f"retail/customer-groups/{plain.id}", {"is_active": False}).status_code == 200
    assert o.patch(group, {"is_active": False}).status_code == 200 and o.patch(url, {"group": None}).status_code == 200


def test_a_percentage_over_cost_is_hidden_with_the_cost(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner)
    pl = PriceList.objects.create(name="L")
    PriceListItem.objects.create(price_list=pl, product=p, method="markup", value=D("25"))
    PriceListItem.objects.create(price_list=pl, method="percent", value=D("5"))
    url = API + f"retail/price-lists/{pl.id}"
    seen = lambda who: {x["method"]: x["value"] for x in who.get(url).json()["items"]}   # noqa: E731
    o, k = client_for(owner, t), client_for(add_member(t, "k@shop.test", "cashier", branch), t)
    assert seen(k) == {"markup": None, "percent": "5.000"} and seen(o)["markup"] == "25.000"
    # sent back unseen, it stays; a new one needs a value
    assert o.patch(url, {"items": [{"product": p.id, "method": "markup", "value": None}]}).status_code == 200
    assert seen(o) == {"markup": "25.000"}
    assert code(o.patch(url, {"items": [{"product": p.id, "method": "margin", "value": None}]})) == "price_value_missing"


def test_a_small_file_cannot_hold_endless_text(shop, monkeypatch):  # noqa: F811
    wb = Workbook()
    for _ in range(50):
        wb.active.append(["x" * 500] * 100)
    f = io.BytesIO()
    wb.save(f)
    assert len(f.getvalue()) < 50_000
    monkeypatch.setattr(tabular, "MAX_TEXT", 1_000_000)
    with pytest.raises(DomainError) as e:
        tabular.read_table(SimpleUploadedFile("a.xlsx", f.getvalue()), max_rows=1000)
    assert e.value.code == "import_too_big"
    assert tabular.read_table(SimpleUploadedFile("a.csv", b"a,b,,\n1,,,\n,,,\n")) == [["a", "b"], ["1"]]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("what", ["refund", "payment"])
def test_cash_never_lands_in_a_drawer_being_closed(shop, monkeypatch, what):  # noqa: F811
    t, owner, branch = shop
    g = grn(owner, branch, product(owner), 10, "10.000")
    bill = purchasing.record_bill(receipt=g, supplier_ref="B", amount="100", user=owner)
    if what == "refund":
        purchasing.pay_bill(bill=bill, amount="100", reference="r", user=owner)
        payables.send_back(receipt=g, lines=[{"line_id": g.lines.get().id, "qty": 2}], reason="bad", user=owner)
        doc = SupplierReturn.objects.get()
        act = lambda: payables.refund(doc=doc, amount="20", method="cash", user=owner)   # noqa: E731
    else:
        act = lambda: purchasing.pay_bill(bill=bill, amount="20", method="cash", user=owner)   # noqa: E731
    s = sales.open_session(branch, "0", owner)
    said = []

    def second():
        try:
            act()
        except DomainError as e:
            said.append(e.code)
            raise
    out = race(t, lambda: sales.close_session(s, "0", owner), second, sales, "next_number", monkeypatch)
    assert out["first"] == "ok" and said == ["no_open_session"], out
    s = CashSession.objects.get(id=s.id)
    assert s.expected_cash == sales.expected_cash(s) == 0


def test_an_order_is_not_approved_by_whoever_rewrote_it(shop):  # noqa: F811
    t, owner, branch = shop
    p, s = product(owner), Supplier.objects.create(name="Farm")
    clerk, boss = (add_member(t, f"{r}@shop.test", r, branch) for r in ("inventory_officer", "branch_manager"))
    lines = [{"product_id": p.id, "qty": D(1), "unit_cost": D("1")}]
    o = procurement.order(branch=branch, supplier_id=s.id, lines=lines, user=clerk)
    procurement.edit(o, user=boss, supplier_id=s.id, lines=[{**lines[0], "unit_cost": D("90")}])
    procurement.submit(o, user=clerk)
    with pytest.raises(DomainError) as e:
        procurement.approve(o, user=boss)
    assert e.value.code == "needs_second_person" and procurement.approve(o, user=owner).status == "approved"


def test_a_branch_reads_its_own_invoices_of_a_customer(shop):  # noqa: F811
    t, owner, branch = shop
    b2, p = second_branch(), stocked(owner, branch, 10, price="10.000")
    grn(owner, b2, p, 5)
    who = Customer.objects.create(full_name="x", phone="96555512345")
    sales.open_session(branch, "0", owner)
    sales.open_session(b2, "0", owner)
    inv = {b.id: sales.checkout(sales.CheckoutIn(branch=b, customer_id=who.id, lines=[sales.LineIn(product_id=p.id, qty=n)], payments=[]), user=owner,
                                membership=Membership.objects.get(user=owner)) for b, n in ((branch, 1), (b2, 2))}
    k, o = client_for(add_member(t, "k@shop.test", "cashier", branch), t), client_for(owner, t)
    url = API + f"customers/{who.id}/"
    mine, all_ = k.get(url + "account").json(), o.get(url + "account").json()
    assert (mine["owed"], [i["number"] for i in mine["invoices"]]) == ("30.000", [inv[branch.id].number]) and len(all_["invoices"]) == 2
    mine, all_ = k.get(url + "statement").json(), o.get(url + "statement").json()
    assert (mine["closing"], len(mine["rows"])) == ("10.000", 1) and (all_["closing"], len(all_["rows"])) == ("30.000", 2)


def test_a_merge_does_not_hand_out_credit(shop):  # noqa: F811
    t, owner, branch = shop
    a, b = (Customer.objects.create(full_name=n, phone=f"9655551234{i}", credit_limit=lim) for i, (n, lim) in enumerate((("a", None), ("b", D("500")))))
    role = Role.objects.create(tenant=t, key="merger", name_ar="m", name_en="m", permissions=["customers.view", "customers.manage", "customers.merge"])
    m = add_member(t, "m@shop.test", "cashier", branch)
    Membership.objects.filter(user=m).update(role=role)
    url, body = API + f"customers/{a.id}/merge", {"other_id": b.id, "reason": "same"}
    assert client_for(m, t).post(url, body).status_code == 403
    assert client_for(owner, t).post(url, body).status_code == 201


def test_loyalty_of_a_branch_member_stays_in_their_branch(shop):  # noqa: F811
    t, owner, branch = shop
    for f in ("promotions", "coupons", "loyalty"):
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    m = add_member(t, "b@shop.test", "branch_manager", branch)
    Membership.objects.filter(user=m).update(role=Role.objects.create(tenant=t, key="offers", name_ar="m", name_en="m", permissions=["catalog.view", "customers.view", "marketing.manage"]))
    b2, p = second_branch(), product(owner)
    here, there = (Promotion.objects.create(name_ar="x", kind="percent", value=D(5), branches=[b.id]) for b in (branch, b2))
    c, o = client_for(m, t), client_for(owner, t)
    make = lambda code_, promo: c.post(API + "loyalty/coupons", {"code": code_, "kind": "promo", "value": "0", "valid_from": "2020-01-01", "valid_to": "2099-01-01", "promotion": promo.id})   # noqa: E731
    assert code(make("THERE", there)) == "promotion_own_branches"
    r = make("HERE", here)
    assert r.status_code == 201, r.json()
    assert code(c.patch(API + f"loyalty/coupons/{r.json()['id']}", {"promotion": there.id})) == "promotion_own_branches"
    assert o.post(API + "loyalty/earn-rules", [{"product": p.id, "multiplier": "2"}]).status_code == 200
    assert code(c.post(API + "loyalty/earn-rules", [])) == "promotion_own_branches" and EarnRule.objects.count() == 1


def test_a_sheet_with_costs_is_for_who_may_see_them(shop):  # noqa: F811
    t, owner, branch = shop
    o, c = client_for(owner, t), client_for(add_member(t, "k@shop.test", "inventory_officer", branch), t)
    f = lambda: sheet([["sku", "name", "cost"], ["A1", "Milk", "secret-7"]])   # noqa: E731
    pk = o.post(API + "imports", {"kind": "products", "file": f()}, format="multipart").json()["id"]
    o.post(API + f"imports/{pk}/check", {})
    seen, own = c.get(API + f"imports/{pk}"), o.get(API + f"imports/{pk}").json()
    assert "secret-7" not in seen.content.decode() and "secret-7" in json.dumps(own["sample"]) and own["errors"][0]["value"]
    assert "secret-7" not in c.get(API + "imports").content.decode() and c.get(API + f"imports/{pk}/errors").status_code == 403
    assert o.get(API + f"imports/{pk}/errors").status_code == 200
    mine = c.post(API + "imports", {"kind": "products", "file": f()}, format="multipart").json()
    assert mine["sample"][0][2] == "secret-7"


def test_a_piece_in_a_place_one_may_not_enter(shop):  # noqa: F811
    t, owner, branch = shop
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="serials"), defaults={"enabled": True})
    wh = Warehouse.objects.create(branch=branch, name="Store")
    grn(owner, branch, product(owner, track_serial=True), 1, serials=["S1"], warehouse=wh)
    k = add_member(t, "k@shop.test", "inventory_officer", branch)
    url = API + f"stock/serials/{Serial.objects.get().id}"
    c = client_for(k, t)
    assert c.get(url).status_code == 200
    m = Membership.objects.get(user=k)
    m.places = [0]
    m.save()
    assert c.get(url).status_code == 404


def test_a_strange_character_in_a_name_does_not_stop_the_sheet():
    from apps.reporting.api import _xlsx
    assert _xlsx([["a\x0bb", 1], ["=1", None]], 1, False)[0][:2] == b"PK"


@pytest.mark.django_db(transaction=True)
def test_a_debt_is_not_collected_into_a_drawer_being_closed(shop, monkeypatch):  # noqa: F811
    t, owner, branch = shop
    p, who = stocked(owner, branch, 10, price="10.000"), Customer.objects.create(full_name="x", phone="96555512345")
    s = sales.open_session(branch, "0", owner)
    inv = sales.checkout(sales.CheckoutIn(branch=branch, customer_id=who.id, lines=[sales.LineIn(product_id=p.id)], payments=[]), user=owner, membership=Membership.objects.get(user=owner))
    said = []

    def second():
        try:
            sales.collect(inv, [sales.PaymentIn("cash", D("10"))], user=owner)
        except DomainError as e:
            said.append(e.code)
            raise
    out = race(t, lambda: sales.close_session(s, "0", owner), second, sales, "next_number", monkeypatch)
    assert out["first"] == "ok" and said == ["no_open_session"], out
    assert inv.payments.count() == 0


def test_debtors_of_ones_own_branches(shop):  # noqa: F811
    t, owner, branch = shop
    b2, p = second_branch(), stocked(owner, branch, 10, price="10.000")
    grn(owner, b2, p, 5)
    who = Customer.objects.create(full_name="x", phone="96555512345")
    for b, n in ((branch, 1), (b2, 2)):
        sales.open_session(b, "0", owner)
        sales.checkout(sales.CheckoutIn(branch=b, customer_id=who.id, lines=[sales.LineIn(product_id=p.id, qty=n)], payments=[]), user=owner, membership=Membership.objects.get(user=owner))
    m = add_member(t, "c@shop.test", "cashier", branch)
    Membership.objects.filter(user=m).update(role=Role.objects.create(tenant=t, key="credit", name_ar="m", name_en="m", permissions=["customers.view", "customers.credit"]))
    seen = lambda u: [r["owed"] for r in client_for(u, t).get(API + "customers/debtors").json()]   # noqa: E731
    assert (seen(m), seen(owner)) == (["10.000"], ["30.000"])


def test_the_database_keeps_supplier_cash_inside_the_company(shop):  # noqa: F811
    from django.db import connection
    with connection.cursor() as c:
        c.execute("SELECT conrelid::regclass::text, pg_get_constraintdef(oid) FROM pg_constraint WHERE conname LIKE 'fk_inventory_supplier%cash_session%'")
        found = dict(c.fetchall())
    assert set(found) == {"inventory_supplierpayment", "inventory_supplierrefund"} and all("(tenant_id, cash_session_id)" in v for v in found.values())
