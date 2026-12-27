"""A supplier's account and when they can be cleared."""
from decimal import Decimal as D

from apps.inventory.models import Supplier
from apps.inventory.services import payables, purchasing, supplier_accounts
from apps.tenancy.models import Branch, LegalEntity
from tests.conftest import add_member
from tests.test_retail_products import API, product, sell
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_stock import client_for, grn, shop  # noqa: F401


def buy(owner, branch, p, qty, cost="2.000", **kw):
    return purchasing.purchase(branch=branch, user=owner, supplier_name="Supplier", supplier_ref="S-1", lines=[purchasing.PurchaseLineIn(product_id=p.id, qty=D(qty), unit_cost=D(cost))], **kw)


def account(c, s, **q):
    r = c.get(API + f"purchasing/accounts/{s.id}", q)
    assert r.status_code == 200, r.content
    return r.json()


def test_statement_balance_and_clearance(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    p = product(owner, name="A", price="5.000")
    g = buy(owner, branch, p, 10, pay="transfer", paid_amount="5.000", reference="TRX1")
    s = Supplier.objects.get()
    a = account(c, s)
    assert [(r["kind"], r["amount"], r["balance"]) for r in a["rows"]] == [("goods", "20.000", "20.000"), ("payment", "-5.000", "15.000")]
    assert a["rows"][0]["number"] == g.number and a["rows"][1]["method"] == "transfer" and a["rows"][1]["reference"] == "TRX1"
    assert (a["totals"]["goods"], a["totals"]["paid_transfer"], a["closing"]) == ("20.000", "5.000", "15.000")
    assert a["clearance"]["why"] == "owed" and not a["clearance"]["clear"]

    payables.send_back(receipt=g, lines=[{"line_id": g.lines.get().id, "qty": D(2)}], reason="broken", user=owner)
    purchasing.pay_bill(bill=g.bill, amount=D("11"), reference="TRX2", user=owner)
    a = account(c, s)
    k = a["clearance"]
    assert k["clear"] and (k["bought"], k["returned"], k["paid"], k["balance"]) == ("20.000", "4.000", "16.000", "0.000") and a["closing"] == str(payables.owed(supplier_accounts.Papers(None, s)))
    assert [(x["qty"], x["returned"], x["value"]) for x in a["goods"]] == [("10", "2", "20.000")]
    assert account(c, s, to="2020-01-31", **{"from": "2020-01-01"})["clearance"]["clear"]        # the clearance does not depend on the period on screen
    late = account(c, s, to="2099-01-31", **{"from": "2099-01-01"})
    assert late["rows"] == [] and late["opening"] == "0.000"

    # goods that came without an invoice are money still to pay
    more = grn(owner, branch, p, 3)
    a = account(c, s)
    assert a["clearance"]["why"] == "unbilled" and a["clearance"]["unbilled"] == "6.000" and a["unbilled"][0]["number"] == more.number and a["closing"] == "0.000"
    row = c.get(API + "purchasing/accounts").json()["suppliers"][0]
    assert (row["balance"], row["unbilled"]) == ("0.000", "6.000")
    payables.send_back(receipt=more, lines=[{"line_id": more.lines.get().id, "qty": D(3)}], reason="late", user=owner)
    assert account(c, s)["clearance"]["clear"]


def test_money_the_supplier_owes_us(shop):  # noqa: F811
    t, owner, branch = shop
    c = client_for(owner, t)
    p = product(owner, name="A", price="5.000")
    sell(t, owner, branch, [{"product_id": product(owner, name="B", price="50.000", qty=1, branch=branch).id, "qty": "1"}])       # cash in the drawer
    g = buy(owner, branch, p, 10, pay="cash")
    doc = payables.send_back(receipt=g, lines=[{"line_id": g.lines.get().id, "qty": D(1)}], reason="broken", user=owner)
    s = Supplier.objects.get()
    a = account(c, s)
    assert a["clearance"]["why"] == "credit" and a["closing"] == "-2.000" and a["totals"]["paid_cash"] == "20.000"
    assert c.get(API + "purchasing/accounts").json()["suppliers"][0]["balance"] == "-2.000"
    payables.refund(doc=doc, amount=D("2"), method="transfer", reference="R1", user=owner)
    a = account(c, s)
    assert a["clearance"]["clear"] and a["clearance"]["refunded"] == "2.000" and a["rows"][-1]["kind"] == "refund"
    assert account(c, Supplier.objects.create(name="New"))["clearance"]["why"] == "nothing"


def test_who_sees_it_and_for_which_company(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, name="A", price="5.000")
    buy(owner, branch, p, 1)
    s = Supplier.objects.get()
    assert client_for(add_member(t, "till@shop.test", "cashier", branch), t).get(API + f"purchasing/accounts/{s.id}").status_code == 403
    second = Branch.objects.create(tenant=t, legal_entity=branch.legal_entity, code="B2", name_ar="Second", business_type=branch.business_type)
    buy(owner, second, p, 5)
    some = client_for(add_member(t, "one@shop.test", "inventory_officer", branch), t)
    a = account(some, s)
    assert a["closing"] == "2.000" and a["clearance"]["why"] == "partial"           # one branch cannot speak for the company
    assert some.get(API + "purchasing/accounts").json()["suppliers"][0]["balance"] == "2.000"
    other = LegalEntity.objects.create(tenant=t, name_ar="Other company")
    c = client_for(owner, t)
    a = account(c, s)
    assert a["clearance"] is None and len(a["entities"]) == 2 and a["closing"] == "12.000"
    assert account(c, s, entity_id=branch.legal_entity_id)["clearance"]["why"] == "owed"
    a = account(c, s, entity_id=other.id)
    assert a["rows"] == [] and a["clearance"]["why"] == "nothing"
    assert some.get(API + f"purchasing/accounts/{s.id}", {"entity_id": other.id}).status_code in (400, 422)
