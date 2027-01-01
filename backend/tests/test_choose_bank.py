"""Naming the bank of each payment: Warba and the Commercial Bank under "Bank". Expected figures are written by hand."""
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from django.db import IntegrityError, InternalError, connection, transaction

from apps.accounting.models import Account, CashTransfer, JournalLine
from apps.accounting.services import treasury
from apps.accounting.services.integrity import check_books
from apps.accounting.services.posting import resolve_role
from apps.core.dates import accounting_date
from apps.finance.models import TaxFiling
from apps.finance.services import chart, reports, tax
from apps.finance.templates import TAX
from apps.pos.services import sales
from apps.staff.models import StaffMember
from apps.staff.services import commissions, tips
from apps.tenancy.context import tenant_context
from tests.conftest import add_member
from tests.test_account_tree import at, entry, new, refused
from tests.test_commission_corrections import books, cancel, cancel_recovery, code, give_back, recover
from tests.test_commission_payout import earned, pay, row  # noqa: F401 -- fixture
from tests.test_phase3_operations import salon  # noqa: F401 -- fixture
from tests.test_retail_products import product, sell, shop  # noqa: F401 -- fixture
from tests.test_retail_stock import client_for

pytestmark = pytest.mark.django_db
API = "/api/v1/"


@pytest.fixture
def two(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    entry(e, owner, "BANK", "CAPITAL", "1000")
    bank = at(e, "1102")
    s = SimpleNamespace(t=t, owner=owner, branch=branch, e=e, bank=bank, warba=new(e, owner, "110201", bank), cbk=new(e, owner, "110202", bank), c=client_for(owner, t))
    s.q = f"?legal_entity_id={e.id}"
    return s


def held(s):
    """What the books have in: Bank itself, Warba, the Commercial Bank."""
    return [str(v) for _, v in treasury.in_banks(s.e.id)]


def move(s, frm, to, amount, c=None, **kw):
    return (c or s.c).post(f"{API}accounting/transfers", {"legal_entity_id": s.e.id, "from_kind": frm, "to_kind": to, "amount": amount, **kw})


def today():
    return str(accounting_date())


def test_the_banks_of_a_company(two):
    s = two
    new(s.e, s.owner, "110203", s.bank, is_postable=False)          # a heading: nothing is entered on it
    chart.edit_account(new(s.e, s.owner, "110204", s.bank), user=s.owner, is_active=False)
    assert [b["id"] for b in s.c.get(f"{API}accounting/banks{s.q}").json()["banks"]] == [s.bank.id, s.warba.id, s.cbk.id]
    places = [p for p in s.c.get(f"{API}accounting/treasury{s.q}").json()["places"] if p["kind"] == "bank"]
    assert [(p["bank"], p["amount"]) for p in places] == [(None, "1000.000"), (s.warba.id, "0.000"), (s.cbk.id, "0.000")]


def test_money_moves_between_the_banks(two):
    s = two
    r = move(s, "bank", "bank", "600", to_bank_id=s.warba.id, reference="M1", confirmed_on=today())      # the old balance goes to its bank
    assert (r.status_code, r.json()["status"], r.json()["to_bank"]) == (201, "done", s.warba.id)
    assert held(s) == ["400.000", "600.000", "0.000"]
    t = move(s, "bank", "bank", "100", from_bank_id=s.warba.id, to_bank_id=s.cbk.id).json()              # not arrived yet
    assert t["status"] == "in_transit" and held(s) == ["400.000", "500.000", "0.000"]
    s.c.post(f"{API}accounting/transfers/{t['id']}/confirm", {"confirmed_on": today(), "reference": "M2"})
    assert held(s) == ["400.000", "500.000", "100.000"]
    s.c.post(f"{API}accounting/transfers/{t['id']}/cancel", {"reason": "wrong bank"})
    assert held(s) == ["400.000", "600.000", "0.000"]
    flow = reports.cash_flow(s.e, accounting_date(), accounting_date())
    assert (flow["net"], flow["balanced"]) == ("1000.000", True)                                         # nothing came in or went out
    for bad in ({}, {"to_bank_id": s.bank.id}, {"from_bank_id": s.warba.id, "to_bank_id": s.warba.id}):
        assert move(s, "bank", "bank", "1", **bad).json()["error"]["code"] == "transfer_places_invalid"


def test_a_deposit_reaches_its_bank_and_the_record_stays(two):
    s = two
    move(s, "owner", "safe", "50")
    t = move(s, "safe", "bank", "50", to_bank_id=s.cbk.id, reference="D1", confirmed_on=today()).json()
    assert held(s) == ["1000.000", "0.000", "50.000"]
    move(s, "bank", "safe", "20", from_bank_id=s.cbk.id)
    assert held(s) == ["1000.000", "0.000", "30.000"]
    with pytest.raises((InternalError, IntegrityError)), transaction.atomic():
        CashTransfer.objects.filter(id=t["id"]).update(to_bank=s.warba)


def test_only_a_bank_of_the_company_can_be_named(two):
    s = two
    for wrong in (at(s.e, "1101").id, resolve_role(s.e.id, "RENT").id, 10**9):
        assert move(s, "bank", "owner", "1", from_bank_id=wrong).json()["error"]["code"] == "bank_unknown"
    chart.edit_account(s.cbk, user=s.owner, is_active=False)
    assert move(s, "bank", "owner", "1", from_bank_id=s.cbk.id).json()["error"]["code"] == "bank_unknown"
    assert held(s) == ["1000.000", "0.000"]


def test_every_payment_by_the_bank_can_name_it(two, monkeypatch):
    s = two
    entry(s.e, s.owner, s.warba, "CAPITAL", "500")
    w, rent = s.warba.id, resolve_role(s.e.id, "RENT").id

    def left(expected):
        assert held(s) == ["1000.000", expected, "0.000"]
    body = {"expense_date": today(), "account_id": rent, "description": "rent", "amount": "10"}
    first = s.c.post(f"{API}accounting/expenses{s.q}", {**body, "paid_from": "bank", "bank_id": w}).json()
    left("490.000")
    s.c.post(f"{API}accounting/expenses/{first['id']}/cancel", {"reason": "entered twice"})            # goes back to the bank it left
    left("500.000")
    owed = s.c.post(f"{API}accounting/expenses{s.q}", {**body, "paid_from": "accrued"}).json()
    s.c.post(f"{API}accounting/expenses/{owed['id']}/pay", {"paid_on": today(), "reference": "R", "bank_id": w})
    left("490.000")
    assert s.c.post(f"{API}accounting/assets{s.q}", {"name": "Chair", "acquired_on": today(), "cost": "40", "life_months": 10, "paid_from": "bank", "bank_id": w}).status_code == 201
    left("450.000")
    milk = product(s.owner)
    got = s.c.post(f"{API}inventory/purchases", {"branch_id": s.branch.id, "supplier_name": "Farm", "supplier_ref": "F1", "pay": "transfer", "reference": "P1", "paid_amount": "5", "bank_id": w,
                                                 "lines": [{"product_id": milk.id, "qty": "10", "unit_cost": "2"}]})
    assert got.status_code == 201
    left("445.000")
    s.c.post(f"{API}inventory/bills/{got.json()['bill']['id']}/payments", {"amount": "15", "reference": "P2", "bank_id": w})
    left("430.000")
    entry(s.e, s.owner, "KNET_CLEARING", "CAPITAL", "100")
    assert s.c.post(f"{API}accounting/settlements{s.q}", {"channel": "knet", "settled_on": today(), "gross": "100", "fees": "1", "reference": "K1", "bank_id": w}).status_code == 201
    left("529.000")
    staff = StaffMember.objects.create(full_name_ar="سارة", full_name_en="Sara")
    monkeypatch.setattr(commissions, "balance", lambda x: D("20"))
    monkeypatch.setattr(tips, "owed", lambda x: D("20"))
    commissions.pay_out(staff=staff, amount="9", reference="C1", legal_entity_id=s.e.id, branch_id=s.branch.id, user=s.owner, bank_id=w)
    tips.pay_out(staff=staff, branch=s.branch, amount="3", method="bank", reference="T1", user=s.owner, bank_id=w)
    left("517.000")
    chart.add_rows(s.e, TAX, s.owner)
    f = TaxFiling.objects.create(legal_entity=s.e, date_from=accounting_date(), date_to=accounting_date(), output=D("7"), input=D("0"), created_by=s.owner)
    tax.pay_filing(f, paid_on=accounting_date(), reference="X1", user=s.owner, bank_id=w)
    left("510.000")


def test_customers_transfers_arrive_in_the_chosen_bank(two):
    s = two
    milk = product(s.owner, price="4.000", qty=10, branch=s.branch)

    def transfer_sale(ref):
        from apps.tenancy.models import Membership
        if sales.open_session_for(s.branch.id) is None:
            sales.open_session(s.branch, "0", s.owner)
        data = sales.CheckoutIn(branch=s.branch, lines=[sales.LineIn(product_id=milk.id, qty=1)], payments=[sales.PaymentIn("transfer", D("4"), ref)])
        return sales.checkout(data, user=s.owner, membership=Membership.objects.get(user=s.owner, tenant=s.t))
    transfer_sale("A1")
    assert held(s) == ["1004.000", "0.000", "0.000"]                    # none chosen: as before
    url = f"{API}accounting/setup/accounts"
    assert s.c.patch(f"{url}/{s.warba.id}{s.q}", {"takes_transfers": True}).status_code == 200
    transfer_sale("A2")
    assert held(s) == ["1004.000", "4.000", "0.000"]
    rows = {a["id"]: a for a in s.c.patch(f"{url}/{s.cbk.id}{s.q}", {"takes_transfers": True}).json()["accounts"]}
    assert (rows[s.cbk.id]["takes_transfers"], rows[s.warba.id]["takes_transfers"]) == (True, False)
    assert (rows[s.cbk.id]["bank"], rows[s.bank.id]["bank"]) == (True, False)
    transfer_sale("A3")
    assert held(s) == ["1004.000", "4.000", "4.000"]
    drawer = at(s.e, "1101")
    refused("bank_unknown", chart.edit_account, drawer, user=s.owner, takes_transfers=True)      # not a bank
    assert Account.objects.get(takes_transfers=True).id == s.cbk.id
    entry(s.e, s.owner, "CAPITAL", s.cbk, "4")
    chart.edit_account(s.cbk, user=s.owner, is_active=False)            # stopped: back to "Bank" itself
    transfer_sale("A4")
    assert held(s) == ["1008.000", "4.000"]
    assert [x for x in check_books(s.e) if x["check"] != "INVENTORY_RETAIL"] == []


def test_who_sees_the_names_of_the_banks(two):
    s = two
    seller = add_member(s.t, "chair@shop.test", "service_provider")
    assert client_for(seller, s.t).get(f"{API}accounting/banks{s.q}").status_code == 403
    buyer = add_member(s.t, "buyer@shop.test", "cashier")
    got = client_for(buyer, s.t).get(f"{API}accounting/banks{s.q}")
    assert got.status_code == 200 and all(set(b) == {"id", "name_ar", "name_en"} for b in got.json()["banks"])      # no balances


def test_a_bank_stays_while_money_is_on_its_way_to_it(two):
    s = two
    t = move(s, "bank", "bank", "10", to_bank_id=s.warba.id).json()
    assert t["status"] == "in_transit"
    refused("account_in_transit", chart.edit_account, s.warba, user=s.owner, is_active=False)
    refused("account_in_transit", chart.edit_account, s.warba, user=s.owner, parent_id=at(s.e, "11").id)     # no longer one of the banks
    s.warba.refresh_from_db()
    assert s.warba.is_active and s.warba.parent_id == s.bank.id
    chart.edit_account(s.cbk, user=s.owner, is_active=False)                 # nothing on its way to this one
    s.c.post(f"{API}accounting/transfers/{t['id']}/cancel", {"reason": "not sent"})
    chart.edit_account(s.warba, user=s.owner, is_active=False)
    assert held(s) == ["1000.000"]


def test_commission_money_returns_to_the_bank_it_left(earned):  # noqa: F811
    """Paid from the second bank and cancelled; then repaid by the employee into it, and that cancelled too."""
    s, st, inv = earned
    with tenant_context(s["t"].id):
        e = s["b"]["HAW"].legal_entity
        second = new(e, s["owner"], "110202", at(e, "1102"))

    def bank():
        with tenant_context(s["t"].id):
            return [str(v) for _, v in treasury.in_banks(e.id)]
    main, zero = bank()
    paid = str(D(row(s, st)["balance"]))
    assert pay(s, st, "p1", amount=paid, method="bank", reference="C1", bank_id=second.id).status_code == 201
    assert bank() == [main, f"-{paid}"]
    assert cancel(s, st, "c1").status_code == 201
    assert bank() == [main, zero]
    assert pay(s, st, "p2", amount=paid, method="bank", reference="C2", bank_id=second.id).status_code == 201
    give_back(s, inv)
    body = {"amount": "1.000", "method": "bank", "reference": "R1"}
    assert code(recover(s, st, "r0", bank_id=10**9, **body)) == "bank_unknown"
    assert recover(s, st, "r1", bank_id=second.id, **body).status_code == 201
    assert bank() == [main, str(D("1.000") - D(paid))]
    assert cancel_recovery(s, st, "c2").status_code == 201
    assert bank() == [main, f"-{paid}"]
    assert books(s) == []


def test_a_version_without_the_column_can_still_add_accounts(company_a):
    """Going back to the version before 0014 leaves the column in place, and that version does not fill it."""
    t, entity, _ = company_a
    with tenant_context(t.id), connection.cursor() as c:
        old = Account.objects.filter(legal_entity=entity, is_postable=True).first()
        names = ", ".join(f'"{f.column}"' for f in Account._meta.concrete_fields if f.column not in ("id", "code", "takes_transfers"))
        c.execute(f"INSERT INTO accounting_account (code, {names}) SELECT '99001', {names} FROM accounting_account WHERE id = %s RETURNING takes_transfers", [old.id])
        assert c.fetchone() == (False,)
