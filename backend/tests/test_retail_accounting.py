"""Phase 7: sales tax, the chart and posting rules, settlements of own payment methods, account movements, cash flow, cost and books checks."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import DatabaseError, connection, transaction

from apps.accounting.models import Account, AccountRoleMapping
from apps.accounting.services import finance
from apps.accounting.services.ledger import create_fiscal_year
from apps.accounting.services.posting import resolve_role
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.features.models import Feature, TenantFeature
from apps.finance.models import MethodSettlement, TaxFiling, TaxRate, TaxSetup
from apps.finance.services import chart, reconcile, reports, settlements, tax
from apps.inventory.models import StockLevel, Supplier
from apps.inventory.services import payables, purchasing
from apps.pos.models import Invoice, Payment, PaymentMethod
from apps.pos.services import sales
from apps.tenancy.models import LegalEntity, Membership
from tests.conftest import add_member
from tests.test_features import make_shop
from tests.test_retail_products import balance, code, product, sell, shop  # noqa: F401 -- fixture
from tests.test_retail_stock import client_for

API = "/api/v1/accounting/"
STD = {"code": "VAT", "name_ar": "ضريبة", "percent": "10"}


@pytest.fixture
def taxed(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    tax.register(e, number="TRN-1", starts_on=accounting_date(), default=STD, user=owner)
    tax.add_rate(e, code="zero", name_ar="صفرية", percent="0", kind="zero", valid_from=accounting_date() , user=owner)
    return t, owner, branch, e


def books(e):
    """The shelves of these tests are filled without a document, so the stock account is checked on its own where it matters."""
    assert [x for x in reconcile.check(e) if x["check"] != "INVENTORY_RETAIL"] == []


# ---------- sales tax ----------
def test_without_registration_nothing_changes(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.100", qty=5, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    ln = inv.lines.get()
    assert (inv.tax_total, inv.tax_number, ln.tax, ln.tax_code) == (0, "", 0, "")
    assert balance("PRODUCT_REVENUE") == D("-1.100")
    assert not AccountRoleMapping.objects.filter(role="TAX_OUTPUT").exists()


def test_tax_is_inside_the_price(taxed):
    t, owner, branch, e = taxed
    a = product(owner, price="1.100", qty=10, branch=branch)
    z = product(owner, name="Bread", price="0.500", qty=10, branch=branch, tax_category="ZERO")
    inv = sell(t, owner, branch, [{"product_id": a.id, "qty": D(3)}, {"product_id": z.id, "qty": D(2)}])
    assert (inv.total, inv.tax_total, inv.tax_number) == (D("4.300"), D("0.300"), "TRN-1")
    assert [(x.tax_code, x.tax_percent, x.tax) for x in inv.lines.order_by("id")] == [("VAT", D(10), D("0.300")), ("ZERO", D(0), D(0))]
    assert balance("PRODUCT_REVENUE") == D("-4.000") and balance("TAX_OUTPUT") == D("-0.300") and balance("AR_CUSTOMERS") == 0
    books(e)
    r = tax.tax_return(e, accounting_date(), accounting_date())
    assert r["output"] == "0.300" and r["due"] == "0.300" and D(r["manual_output"]) == 0
    assert {x["code"]: x["net"] for x in r["sales"]} == {"VAT": "3.000", "ZERO": "1.000"}


def test_discount_lowers_the_tax(taxed):
    t, owner, branch, e = taxed
    p = product(owner, price="1.100", qty=5, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(1), "discount": D("0.100")}])
    assert inv.total == D("1.000") and inv.tax_total == D("0.091")
    books(e)


def test_returns_give_back_exactly_the_tax(taxed):
    t, owner, branch, e = taxed
    p = product(owner, price="1.000", qty=5, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    ln = inv.lines.get()
    parts = [D("0.333"), D("0.333"), D("0.334")]
    got = []
    for x in parts:
        cn = sales.credit_note(inv, lines=[(ln.id, x)], reason="r", refund=sales.PaymentIn("cash", x), user=owner)
        got.append(cn.lines.get().tax)
    assert sum(got) == inv.tax_total == D("0.091")
    assert balance("TAX_OUTPUT") == 0 and balance("SALES_RETURNS") + balance("PRODUCT_REVENUE") == 0
    books(e)


def test_the_database_keeps_tax_inside_the_line(taxed):
    t, owner, branch, _ = taxed
    p = product(owner, price="1.000", qty=5, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    with pytest.raises(DatabaseError), transaction.atomic():
        with connection.cursor() as c:
            c.execute("UPDATE pos_invoiceline SET tax = 0 WHERE invoice_id = %s", [inv.id])


def test_rates_change_from_a_date(taxed):
    t, owner, branch, e = taxed
    today = accounting_date()
    tax.add_rate(e, code="VAT", name_ar="ضريبة", percent="15", valid_from=today + timedelta(days=3), user=owner)
    assert tax.taxer(e.id, today).of(D("1.100"))["tax"] == D("0.100")
    assert tax.taxer(e.id, today + timedelta(days=3)).of(D("1.150"))["tax"] == D("0.150")
    assert tax.taxer(e.id, today - timedelta(days=1)) is None
    for kw, err in ((dict(code="VAT", percent="5", valid_from=today - timedelta(days=1)), "tax_rate_past"), (dict(code="VAT", percent="5", valid_from=today), "tax_rate_exists"),
                    (dict(code="X", percent="0", valid_from=today), "tax_percent_invalid"), (dict(code="X", percent="5", kind="zero", valid_from=today), "tax_percent_invalid")):
        with pytest.raises(DomainError) as x:
            tax.add_rate(e, name_ar="x", user=owner, **kw)
        assert x.value.code == err
    with pytest.raises(DomainError):
        tax.drop_rate(TaxRate.objects.get(code="ZERO"), owner)
    tax.drop_rate(TaxRate.objects.get(percent=15), owner)
    tax.register(e, number="TRN-1", starts_on=today, ends_on=today, default="VAT", user=owner)      # deregistered tonight
    assert tax.taxer(e.id, today) and tax.taxer(e.id, today + timedelta(days=1)) is None


def test_registration_rules(shop):  # noqa: F811
    _, owner, branch = shop
    e, today = branch.legal_entity, accounting_date()
    for kw, err in ((dict(number=" ", starts_on=today, default=STD), "tax_number_required"), (dict(number="1", starts_on=today - timedelta(days=1), default=STD), "tax_start_past"),
                    (dict(number="1", starts_on=today, default="NOPE"), "tax_rate_missing"), (dict(number="1", starts_on=today, ends_on=today - timedelta(days=1), default=STD), "tax_end_invalid")):
        with pytest.raises(DomainError) as x:
            tax.register(e, user=owner, **kw)
        assert x.value.code == err
    assert not TaxSetup.objects.exists() and not TaxRate.objects.exists()
    tax.register(e, number="1", starts_on=today, default=STD, user=owner)
    with pytest.raises(DomainError) as x:
        tax.register(e, number="1", starts_on=today + timedelta(days=1), default="VAT", user=owner)
    assert x.value.code == "tax_already_started"


def receive(owner, branch, p, qty="10", cost="1.000"):
    sup = Supplier.objects.first() or Supplier.objects.create(name="Sup")
    return purchasing.receive_goods(branch=branch, supplier_id=sup.id, user=owner, lines=[purchasing.ReceiptLineIn(product_id=p.id, qty=D(qty), unit_cost=D(cost))])


def test_input_tax_on_a_bill_and_a_return_to_the_supplier(taxed):
    t, owner, branch, e = taxed
    p = product(owner, price="3.000")
    g = receive(owner, branch, p)
    with pytest.raises(DomainError) as x:
        purchasing.record_bill(receipt=g, supplier_ref="1", amount="11.000", user=owner)         # a difference unless the tax is named
    assert x.value.code == "bill_amount_mismatch"
    bill = purchasing.record_bill(receipt=g, supplier_ref="1", amount="11.000", tax="1.000", user=owner)
    assert balance("TAX_INPUT") == D("1.000") and balance("AP_SUPPLIERS") == D("-11.000") and StockLevel.objects.get(product=p).avg_cost == D("1.000")
    line = g.lines.get().id
    docs = [payables.send_back(receipt=g, lines=[{"line_id": line, "qty": D(q)}], reason="r", user=owner) for q in (3, 3, 4)]
    assert sum(d.tax for d in docs) == D("1.000") and sum(d.total for d in docs) == bill.amount
    assert balance("TAX_INPUT") == 0 and balance("AP_SUPPLIERS") == 0 and purchasing.bill_balance(bill) == 0
    books(e)


def test_input_tax_needs_registration(shop):  # noqa: F811
    _, owner, branch = shop
    g = receive(owner, branch, product(owner))
    with pytest.raises(DomainError) as x:
        purchasing.record_bill(receipt=g, supplier_ref="1", amount="11", tax="1", user=owner)
    assert x.value.code == "tax_not_registered"


def test_landed_cost_carries_only_the_net(taxed):
    t, owner, branch, e = taxed
    p = product(owner, price="3.000")
    g = receive(owner, branch, p)
    payables.add_landed_cost(receipts=[g], supplier_id=g.supplier_id, kind="freight", amount="2.200", tax="0.200", method="value", supplier_ref="F", user=owner)
    assert StockLevel.objects.get(product=p).avg_cost == D("1.200") and balance("TAX_INPUT") == D("0.200")
    books(e)


def test_quick_purchase_with_tax_through_the_api(taxed):
    t, owner, branch, e = taxed
    p, c = product(owner, price="3.000"), client_for(owner, t)
    r = c.post("/api/v1/inventory/purchases", {"branch_id": branch.id, "supplier_name": "S", "tax": "0.500", "pay": "transfer", "reference": "x",
                                               "lines": [{"product_id": p.id, "qty": "5", "unit_cost": "1"}]}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["bill"]["amount"] == "5.500" and r.json()["bill"]["tax"] == "0.500" and D(r.json()["bill"]["balance"]) == 0
    books(e)


def test_tax_screens_through_the_api(shop):  # noqa: F811
    t, owner, branch = shop
    e, c, today = branch.legal_entity, client_for(owner, t), accounting_date()
    q = f"?legal_entity_id={e.id}"
    assert code(c.get(f"{API}tax{q}")) == "feature_disabled"           # never on by itself
    TenantFeature.objects.create(tenant=t, feature=Feature.objects.get(code="tax"), enabled=True)
    assert c.get(f"{API}tax{q}").json()["setup"] is None and code(c.get(f"{API}tax/return{q}")) == "tax_not_registered"
    r = c.post(f"{API}tax{q}", {"number": "T1", "starts_on": today.isoformat(), "new_rate": {"code": "vat", "name_ar": "ضريبة", "percent": "10"}})
    assert r.status_code == 200 and r.json()["setup"]["default_code"] == "VAT" and r.json()["rates"][0]["current"], r.content
    r = c.post(f"{API}tax/rates{q}", {"code": "VAT", "name_ar": "ضريبة", "percent": "12", "valid_from": (today + timedelta(days=9)).isoformat()})
    new = next(x for x in r.json()["rates"] if x["future"])
    assert [(x["code"], x["percent"]) for x in c.get(f"{API}tax/codes").json()["codes"]] == [("VAT", "10.00")]
    assert c.delete(f"{API}tax/rates/{new['id']}{q}").status_code == 200
    p = product(owner, price="1.100", qty=5, branch=branch)
    cart = {"branch_id": branch.id, "lines": [{"product_id": p.id, "qty": "1"}], "payments": []}
    assert c.post("/api/v1/pos/quote", cart).json()["tax_total"] == "0.100"
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    got = c.get(f"/api/v1/pos/invoices/{inv.id}").json()
    assert got["tax_total"] == "0.100" and got["tax_number"] == "T1" and got["lines"][0]["tax"] == "0.100"
    assert c.get(f"{API}tax/return{q}&from={today}&to={today}").json()["due"] == "0.100"
    assert code(c.post(f"{API}tax/filings{q}", {"date_to": today.isoformat()})) == "tax_period_invalid"


def test_packages_and_gift_cards(taxed):
    t, owner, branch, e = taxed
    lines = [{"kind": "package", "ln": None, "total": D("10")}]
    with pytest.raises(DomainError) as x:
        sales._add_tax(lines, branch, accounting_date())
    assert x.value.code == "tax_package_unsupported"
    card = [{"kind": "giftcard", "ln": None, "total": D("10")}]
    sales._add_tax(card, branch, accounting_date())
    assert card[0]["tax"]["tax"] == 0


def test_filing_paying_and_taking_back(taxed, monkeypatch):
    t, owner, branch, e = taxed
    p = product(owner, price="1.100", qty=100, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(50)}])                       # 5.000 output
    g = receive(owner, branch, p, qty="10", cost="1")
    purchasing.record_bill(receipt=g, supplier_ref="1", amount="11", tax="1", user=owner)
    today = accounting_date()
    with pytest.raises(DomainError) as x:
        tax.file_return(e, date_to=today, reference="", user=owner)                    # the day is not over
    assert x.value.code == "tax_period_invalid"
    monkeypatch.setattr(tax, "accounting_date", lambda *a: today + timedelta(days=1))
    f = tax.file_return(e, date_to=today, reference="Q", user=owner)
    assert (f.output, f.input) == (D("5.000"), D("1.000")) and balance("TAX_PAYABLE") == D("-4.000") and balance("TAX_OUTPUT") == 0 and balance("TAX_INPUT") == 0
    assert tax.tax_return(e, today, today)["due"] == "4.000"                           # the filing's own entry is not part of it
    books(e)
    with pytest.raises(DomainError):
        tax.file_return(e, date_to=today, reference="", user=owner)
    tax.cancel_filing(f, reason="wrong", user=owner)
    assert balance("TAX_PAYABLE") == 0 and balance("TAX_OUTPUT") == D("-5.000") and tax.next_period(e) == today
    books(e)
    assert tax.tax_return(e, today, today)["due"] == "4.000"
    f2 = tax.file_return(e, date_to=today, reference="Q", user=owner)
    with pytest.raises(DomainError):
        tax.pay_filing(f2, paid_on=today + timedelta(days=2), reference="T1", user=owner)
    tax.pay_filing(f2, paid_on=today, reference="T1", user=owner)
    assert balance("TAX_PAYABLE") == 0 and balance("BANK") == D("-4.000")
    for call in (lambda: tax.pay_filing(f2, paid_on=today, reference="T2", user=owner), lambda: tax.cancel_filing(f2, reason="x", user=owner), lambda: tax.pay_filing(f, paid_on=today, reference="T", user=owner)):
        with pytest.raises(DomainError):
            call()
    books(e)
    with pytest.raises(DatabaseError), transaction.atomic():
        TaxFiling.objects.filter(id=f2.id).update(output=0)


def test_tax_api_needs_the_feature_and_permission(db):
    t = make_shop(codes={"product_sales", "cashier_shifts", "purchasing", "accounting", "product_catalogue", "retail_accounting", "barcode"})
    from apps.identity.models import User
    owner = User.objects.get(email="owner@shop.test")
    from apps.tenancy.context import tenant_context
    with tenant_context(t.id):
        e = LegalEntity.objects.get()
        c = client_for(owner, t)
        assert code(c.get(f"{API}tax?legal_entity_id={e.id}")) == "feature_disabled"
        assert c.get(f"{API}setup?legal_entity_id={e.id}").status_code == 200


# ---------- chart and posting rules ----------
def test_losses_move_to_their_own_accounts_only_after_the_template(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    p = product(owner, qty=10, cost="1.000", branch=branch)
    purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="x", user=owner, cause="expired")
    purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="x", user=owner, cause="count")
    assert balance("INVENTORY_LOSSES") == 1 and balance("COGS_PRODUCTS") == 1
    assert len(chart.apply_template(e, "food", owner)) == 7 and chart.apply_template(e, "food", owner) == [] and len(chart.apply_template(e, "electronics", owner)) == 2
    purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="x", user=owner, cause="expired")
    purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="x", user=owner, cause="count")
    purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="x", user=owner, cause="damaged", role="WARRANTY_COSTS")
    assert balance("INVENTORY_LOSSES") == 1 and balance("COGS_PRODUCTS") == 1
    assert balance("EXPIRY_LOSSES") == balance("COUNT_DIFFERENCES") == balance("WARRANTY_COSTS") == 1
    from apps.accounting.services.finance import income_statement
    today = accounting_date()
    assert income_statement(e, today, today)["gross_profit"] == "-2.000"      # both count differences, before and after the account existed
    books(e)


def test_template_steps_around_a_taken_code(shop):  # noqa: F811
    _, owner, branch = shop
    e = branch.legal_entity
    parent = Account.objects.get(legal_entity=e, code="5")
    chart.add_account(e, code="5104", name_ar="خاص", name_en="Own", type="expense", parent_id=parent.id, user=owner)
    chart.apply_template(e, "retail", owner)
    assert resolve_role(e.id, "EXPIRY_LOSSES").code == "5104-2"
    for kw, err in ((dict(code="5104", type="expense", parent_id=parent.id), "account_code_taken"), (dict(code="9", type="asset", parent_id=parent.id), "account_parent_type"),
                    (dict(code="9", type="asset", parent_id=0), "account_unknown")):
        with pytest.raises(DomainError) as x:
            chart.add_account(e, name_ar="x", name_en="", user=owner, **kw)
        assert x.value.code == err


def test_roles_are_changed_safely(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    p = product(owner, price="1.000", qty=5, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    rev = Account.objects.get(legal_entity=e, code="4")
    mine = chart.add_account(e, code="4999", name_ar="مبيعات المتجر", name_en="Shop sales", type="revenue", parent_id=rev.id, user=owner)
    chart.set_role(e, "PRODUCT_REVENUE", mine.id, owner)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    assert finance.balance_of(e.id, mine) == D("-1.000")
    cash = chart.add_account(e, code="1199", name_ar="صندوق", name_en="Till", type="asset", parent_id=Account.objects.get(legal_entity=e, code="11").id, user=owner)
    for role, acc, err in (("CASH_DRAWER", cash.id, "role_in_use"), ("PRODUCT_REVENUE", cash.id, "role_account_unfit"), ("AR_CUSTOMERS", cash.id, "role_account_unfit"), ("NOPE", cash.id, "account_role_unmapped")):
        with pytest.raises(DomainError) as x:
            chart.set_role(e, role, acc, owner)
        assert x.value.code == err
    for acc, err in ((mine, "account_has_role"), (resolve_role(e.id, "CASH_DRAWER"), "account_has_role")):
        with pytest.raises(DomainError) as x:
            chart.edit_account(acc, is_active=False, user=owner)
        assert x.value.code == err
    chart.edit_account(cash, is_active=False, name_ar="قديم", user=owner)
    assert not Account.objects.get(id=cash.id).is_active


def test_setup_api_and_permissions(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    c = client_for(owner, t)
    q = f"?legal_entity_id={e.id}"
    r = c.post(f"{API}setup/template{q}", {"template": "retail"}, format="json")
    assert r.status_code == 200 and all(a["added"] for a in next(x for x in r.json()["templates"] if x["code"] == "retail")["accounts"])
    acc = Account.objects.get(legal_entity=e, code="5310")
    assert c.patch(f"{API}setup/accounts/{acc.id}{q}", {"name_ar": "أكياس"}, format="json").status_code == 200
    assert code(c.post(f"{API}setup/template{q}", {"template": "x"}, format="json")) == "template_unknown"
    cashier = client_for(add_member(t, "k@shop.test", "cashier", branch), t)
    for url in ("setup", "cash-flow", "cost-check", "books-check", "method-settlements", "tax"):
        assert cashier.get(f"{API}{url}{q}").status_code == 403, url


# ---------- settlements ----------
def test_settling_an_own_payment_method(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    p = product(owner, price="10.000", qty=5, branch=branch)
    m = PaymentMethod.objects.create(name_ar="تابي", name_en="Tabby")
    other = PaymentMethod.objects.create(name_ar="ديما")
    mem = Membership.objects.get(user=owner, tenant=t)
    sales.open_session(branch, "0", owner)
    for x in (m, other):
        sales.checkout(sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id, qty=D(1))], payments=[sales.PaymentIn("custom", D(10), reference="r", method_id=x.id)]),
                       user=owner, membership=mem)
    today = accounting_date()
    kw = dict(settled_on=today, user=owner)
    s = settlements.settle(e, method_id=m.id, gross="6", fees="0.300", reference="S1", **kw)
    assert balance("BANK") == D("5.700") and balance("PAYMENT_FEES") == D("0.300") and settlements.owed(e)[m.id]["open"] == D("4.000")
    for args, err in ((dict(method_id=m.id, gross="4.001", fees=0, reference="S2"), "settlement_exceeds_clearing"), (dict(method_id=m.id, gross="1", fees=0, reference="S1"), "settlement_exists"),
                      (dict(method_id=m.id, gross="1", fees="1", reference="S3"), "settlement_values_invalid"), (dict(method_id=0, gross="1", fees=0, reference="S3"), "payment_method_unknown"),
                      (dict(method_id=m.id, gross="1", fees=0, reference="S4", settled_on=today - timedelta(days=1)), "settlement_exceeds_clearing")):    # before the sale
        with pytest.raises(DomainError) as x:
            settlements.settle(e, **{**kw, **args})
        assert x.value.code == err
    books(e)
    c = client_for(owner, t)
    r = c.post(f"{API}method-settlements/{s.id}/cancel?legal_entity_id={e.id}", {"reason": "typo"}, format="json")
    assert r.status_code == 200 and r.json()["rows"][0]["cancelled"] and r.json()["ledger"] == r.json()["open"] == "20.000"
    r = c.post(f"{API}method-settlements?legal_entity_id={e.id}", {"method_id": m.id, "settled_on": today.isoformat(), "gross": "10", "fees": "0.5", "reference": "S1"}, format="json")
    assert r.status_code == 201, r.content
    assert MethodSettlement.objects.count() == 2
    books(e)


def test_a_method_is_settled_from_its_own_sales_by_date(shop):  # noqa: F811
    t, owner, branch = shop
    e, p = branch.legal_entity, product(owner, price="10.000", qty=5, branch=branch)
    a, b = PaymentMethod.objects.create(name_ar="A"), PaymentMethod.objects.create(name_ar="B")
    mem, today = Membership.objects.get(user=owner, tenant=t), accounting_date()
    old = today - timedelta(days=10)
    create_fiscal_year(e, old.year)                         # early in January that is last year
    sales.open_session(branch, "0", owner)
    for x in (a, b):
        sales.checkout(sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=p.id, qty=D(1))], payments=[sales.PaymentIn("custom", D(10), reference="r", method_id=x.id)]),
                       user=owner, membership=mem)
    first = Payment.objects.get(custom_method=a)
    with connection.cursor() as cur:                        # as if A had been taken ten days ago
        cur.execute("SET session_replication_role = replica")
        cur.execute("UPDATE accounting_journalentry SET entry_date = %s WHERE source_type = 'pos.payment' AND source_id = %s", [old, str(first.id)])
        cur.execute("SET session_replication_role = origin")
    with pytest.raises(DomainError) as x:                   # the shared account holds 10 on that day, but none of it is B's
        settlements.settle(e, method_id=b.id, settled_on=old, gross="10", fees=0, reference="S1", user=owner)
    assert x.value.code == "settlement_exceeds_clearing" and x.value.details == {"open": "0.000"}
    settlements.settle(e, method_id=a.id, settled_on=old, gross="10", fees=0, reference="S1", user=owner)
    settlements.settle(e, method_id=b.id, settled_on=today, gross="10", fees=0, reference="S1", user=owner)
    assert balance("OTHER_PAYMENTS_CLEARING") == 0


# ---------- reports ----------
def test_account_movements_page_by_page(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    p = product(owner, price="1.000", qty=20, branch=branch)
    for _ in range(5):
        sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    c, acc = client_for(owner, t), resolve_role(e.id, "CASH_DRAWER")
    url = f"{API}account-ledger?legal_entity_id={e.id}&account_id={acc.id}&page_size=2&page="
    pages = [c.get(url + str(i)).json() for i in (1, 2, 3)]
    assert [x["balance"] for pg in pages for x in pg["results"]] == ["1.000", "2.000", "3.000", "4.000", "5.000"]
    assert pages[0]["closing"] == "5.000" and pages[0]["count"] == 5
    rev = c.get(url.replace(f"account_id={acc.id}", f"account_id={resolve_role(e.id, 'PRODUCT_REVENUE').id}") + "1").json()
    assert rev["closing"] == "5.000"        # shown on the account's own side


def test_cash_flow_agrees_with_the_cash_accounts(taxed):
    t, owner, branch, e = taxed
    p = product(owner, price="1.100", qty=20, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(10)}])
    g = receive(owner, branch, p, qty="2", cost="1")
    bill = purchasing.record_bill(receipt=g, supplier_ref="1", amount="2", user=owner)
    purchasing.pay_bill(bill=bill, amount=D(2), reference="", user=owner, method="cash")
    chart.apply_template(e, "retail", owner)
    rent = Account.objects.get(legal_entity=e, code="5310")
    finance.record_expense(entity=e, branch=branch, expense_date=accounting_date(), account=rent, amount="1", paid_from="bank", description="x", reference="r", user=owner)
    r = reports.cash_flow(e, accounting_date(), accounting_date())
    assert r["balanced"] and r["closing"] == "8.000" and {g["key"]: g["amount"] for g in r["groups"]} == {"customers": "11.000", "suppliers": "-2.000", "expenses": "-1.000"}
    later = reports.cash_flow(e, accounting_date() + timedelta(days=1), accounting_date() + timedelta(days=2))
    assert later["opening"] == later["closing"] == "8.000" and later["groups"] == []


def test_cost_check(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    good, zero, dear = product(owner, name="Good", price="2.000"), product(owner, name="Free", price="1.000"), product(owner, name="Dear", price="1.000")
    receive(owner, branch, good, cost="1")
    receive(owner, branch, zero, cost="0")
    receive(owner, branch, dear, cost="1.500")
    receive(owner, branch, dear, qty="1", cost="0.100")
    r = reports.cost_check(e)
    assert {x["name_ar"]: x["reasons"] for x in r["rows"]} == {"Free": ["no_cost"], "Dear": ["above_price", "far_from_last"]}
    assert D(r["difference"]) == 0 and r["value"] == r["ledger"]
    from apps.inventory.models import StockLevel, Warehouse
    StockLevel.objects.filter(product=dear).update(warehouse=Warehouse.objects.create(branch=branch, name="Back room"))
    r = reports.cost_check(e, limit=1)
    assert r["found"] == 2 and len(r["rows"]) == 1 and r["rows"][0]["warehouse"] == "Back room"      # the count is of all, the rows are the first


def test_other_company_and_branch_members(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    other = make_shop(email="o2@shop.test", name="Second")
    from apps.identity.models import User
    TenantFeature.objects.create(tenant=other, feature=Feature.objects.get(code="tax"), enabled=True)
    c = client_for(User.objects.get(email="o2@shop.test"), other)
    for url in ("setup", "tax", "cash-flow", "cost-check", "books-check"):
        assert c.get(f"{API}{url}?legal_entity_id={e.id}").status_code == 404, url
    acct = client_for(add_member(t, "a@shop.test", "accountant", branch), t)
    assert code(acct.get(f"{API}setup?legal_entity_id={e.id}")) == "all_branches_required"
    assert acct.get(f"{API}cash-flow?legal_entity_id={e.id}&branch_id={branch.id}").status_code == 200
    assert Invoice.objects.count() == 0
