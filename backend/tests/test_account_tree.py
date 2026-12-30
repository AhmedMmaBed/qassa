"""The chart as the owner arranges it: numbers, accounts under accounts, new top-level accounts. Expected figures are written by hand."""
from decimal import Decimal as D

import pytest

from apps.accounting.models import Account, AccountRoleMapping, JournalLine
from apps.accounting.services import finance, xbrl
from apps.accounting.services.integrity import check_books
from apps.accounting.services.ledger import install_chart, trial_balance
from apps.accounting.services.posting import Line, post_entry, resolve_role
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.finance.services import chart, reports
from apps.reporting.core import REPORTS, Ctx
from tests.conftest import add_member
from tests.test_retail_products import code, shop  # noqa: F401 -- fixture
from tests.test_retail_stock import client_for

pytestmark = pytest.mark.django_db
API = "/api/v1/accounting/setup"


def at(e, number):
    return Account.objects.get(legal_entity=e, code=number)


def new(e, user, number, parent, kind="asset", **kw):
    return chart.add_account(e, code=number, name_ar=f"حساب {number}", name_en="", type=kind, parent_id=parent and parent.id, user=user, **kw)


def entry(e, user, debit, credit, amount):
    return post_entry(legal_entity_id=e.id, entry_date=accounting_date(), user=user, kind="manual", memo="x",
                      source_type="manual", source_id=f"t{JournalLine.objects.count()}", event_type="manual", lines=[Line(debit, debit=D(amount)), Line(credit, credit=D(amount))])


def refused(err, f, *a, **k):
    with pytest.raises(DomainError) as x:
        f(*a, **k)
    assert x.value.code == err


def test_banks_under_the_bank(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    bank, capital = resolve_role(e.id, "BANK"), resolve_role(e.id, "CAPITAL")
    entry(e, owner, bank, capital, "100")                      # the bank is in use already, and has a posting rule
    warba, tijari = new(e, owner, "110201", bank), new(e, owner, "110202", bank)
    entry(e, owner, warba, capital, "30")
    entry(e, owner, tijari, warba, "10")                       # from one bank to the other: not a cash flow
    c = client_for(owner, t)
    rows = {a["code"]: a for a in c.get(f"{API}?legal_entity_id={e.id}").json()["accounts"]}
    assert [(rows[k]["own"], rows[k]["total"]) for k in ("1102", "110201", "110202")] == [("100.000", "130.000"), ("20.000", "20.000"), ("10.000", "10.000")]
    assert rows["11"]["own"] == "0.000" and rows["1"]["total"] == rows["3"]["total"] == "130.000"
    today = accounting_date()
    flow = reports.cash_flow(e, today, today)
    assert (flow["net"], flow["closing"], flow["balanced"]) == ("130.000", "130.000", True)
    assert xbrl.mapping(e.id)[warba.id] == "ifrs-full:CashAndCashEquivalents"
    sheet = finance.balance_sheet(e, today)
    assert sheet["total_assets"] == "130.000" and sheet["balanced"] and trial_balance(e.id, today, today)["balanced"]
    assert resolve_role(e.id, "BANK").id == bank.id            # the system goes on where it was
    assert [x for x in check_books(e) if x["check"] != "INVENTORY_RETAIL"] == []


def test_costs_under_a_cost_account_are_in_the_gross_profit(shop):  # noqa: F811
    _, owner, branch = shop
    e, today = branch.legal_entity, accounting_date()
    mine = new(e, owner, "510101", resolve_role(e.id, "COGS_PRODUCTS"), "expense")
    post_entry(legal_entity_id=e.id, entry_date=today, user=owner, kind="auto", branch_id=branch.id,
               lines=[Line(mine, debit=D(4), branch_id=branch.id), Line("CAPITAL", credit=D(4), branch_id=branch.id)])
    assert finance.income_statement(e, today, today)["gross_profit"] == "-4.000"
    p = finance.profit_summary(today, today)["profit"]
    assert (p["cogs"], p["gross"], p["net"]) == ("4.000", "-4.000", "-4.000")
    ctx = Ctx(today, today, cost=True)
    by_branch = REPORTS["profit_net"].fn(ctx, "")
    assert [[r[k] for k in ("cogs", "gross", "expenses", "net")] for r in by_branch.rows if r["net"]] == [[4, -4, 0, -4]]
    assert (by_branch.totals["gross"], REPORTS["cogs"].fn(ctx, "").totals["cost"], REPORTS["expenses"].fn(ctx, "").totals["amount"]) == (-4, 4, 0)
    assert xbrl.mapping(e.id)[mine.id] == "ifrs-full:CostOfSales"


def test_renumbering_keeps_the_books_and_never_doubles_an_account(shop):  # noqa: F811
    _, owner, branch = shop
    e = branch.legal_entity
    bank, safe = resolve_role(e.id, "BANK"), resolve_role(e.id, "CASH_SAFE")
    je = entry(e, owner, bank, resolve_role(e.id, "CAPITAL"), "5")
    chart.edit_account(bank, code="1010", user=owner)
    chart.edit_account(at(e, "11"), code="10", user=owner)
    chart.edit_account(at(e, "5"), code="9", user=owner)
    n = Account.objects.filter(legal_entity=e).count()
    install_chart(e)
    assert Account.objects.filter(legal_entity=e).count() == n and resolve_role(e.id, "BANK").code == "1010"
    assert finance.balance_of(e.id, bank) == 5 and je.lines.filter(account=bank).exists()
    # a company from before the safe existed, which used the safe's number for something else
    AccountRoleMapping.objects.filter(legal_entity=e, role="CASH_SAFE").delete()
    chart.edit_account(safe, code="7777", name_en="Old", user=owner)
    own = new(e, owner, "1106", at(e, "10"))
    got = resolve_role(e.id, "CASH_SAFE")
    assert got.id not in (own.id, safe.id) and got.code == "1106-2" and got.parent.code == "1"
    chart.apply_template(e, "retail", owner)                    # its group was renumbered too
    assert resolve_role(e.id, "EXPIRY_LOSSES").parent.code == "9"


def test_the_numbers_under_an_account_follow_when_approved(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    c, q = client_for(owner, t), f"?legal_entity_id={e.id}"
    assets, bank, cash = at(e, "1"), at(e, "1102"), at(e, "1101")
    je = entry(e, owner, bank, resolve_role(e.id, "CAPITAL"), "5")
    url = f"{API}/accounts/{assets.id}{q}"
    numbers = lambda *a: [Account.objects.get(id=x.id).code for x in a]      # noqa: E731
    group = at(e, "11")
    # refused as a whole: a number in use elsewhere, one twice, an account that is not under it
    for subs, err in (([{"id": group.id, "code": "1001"}, {"id": bank.id, "code": "2101"}], "account_code_taken"),
                      ([{"id": group.id, "code": "1001"}, {"id": bank.id, "code": "1001"}], "account_code_taken"),
                      ([{"id": group.id, "code": "100"}], "account_code_taken"),
                      ([{"id": at(e, "2").id, "code": "200"}], "account_unknown"), ([{"id": assets.id, "code": "200"}], "account_unknown")):
        assert code(c.patch(url, {"code": "100", "subs": subs}, format="json")) == err
        assert numbers(assets, group, bank) == ["1", "11", "1102"]
    r = c.patch(url, {"code": "100", "subs": [{"id": group.id, "code": "1001"}, {"id": bank.id, "code": "100101"}, {"id": cash.id, "code": "100102"}]}, format="json")
    assert r.status_code == 200 and numbers(assets, group, bank, cash) == ["100", "1001", "100101", "100102"]
    # two numbers change places
    assert c.patch(url, {"subs": [{"id": bank.id, "code": "100102"}, {"id": cash.id, "code": "100101"}]}, format="json").status_code == 200
    assert numbers(assets, bank, cash) == ["100", "100102", "100101"]
    # not approved: only the account itself
    assert c.patch(url, {"code": "1"}, format="json").status_code == 200 and numbers(assets, group, bank) == ["1", "1001", "100102"]
    assert finance.balance_of(e.id, bank) == 5 and je.lines.filter(account=bank).exists() and resolve_role(e.id, "BANK").id == bank.id


def test_a_new_top_account_with_groups_of_its_own(shop):  # noqa: F811
    _, owner, branch = shop
    e, today = branch.legal_entity, accounting_date()
    top = new(e, owner, "6", None, is_postable=False)
    group = new(e, owner, "61", top, is_postable=False)
    leaf = new(e, owner, "6101", group)
    refused("je_account_not_postable", entry, e, owner, top, leaf, "1")
    entry(e, owner, leaf, resolve_role(e.id, "CAPITAL"), "7")
    sheet = finance.balance_sheet(e, today)
    assert sheet["total_assets"] == "7.000" and sheet["balanced"]
    chart.edit_account(leaf, parent_id=at(e, "11").id, user=owner)
    assert Account.objects.get(id=leaf.id).parent.code == "11" and finance.balance_of(e.id, leaf) == 7


def test_what_is_refused(shop):  # noqa: F811
    _, owner, branch = shop
    e = branch.legal_entity
    bank = resolve_role(e.id, "BANK")
    sub = new(e, owner, "110201", bank)
    for role in ("AR_CUSTOMERS", "AP_SUPPLIERS", "INVENTORY_RETAIL"):
        a = resolve_role(e.id, role)
        refused("account_parent_control", new, e, owner, "99", a, a.type)
    refused("account_code_taken", chart.edit_account, sub, code="1101", user=owner)
    refused("account_parent_type", chart.edit_account, sub, parent_id=at(e, "2").id, user=owner)
    refused("account_parent_type", new, e, owner, "99", None, "money")
    refused("account_parent_loop", chart.edit_account, bank, parent_id=sub.id, user=owner)
    refused("account_parent_loop", chart.edit_account, bank, parent_id=bank.id, user=owner)
    mine = new(e, owner, "88", at(e, "11"))
    under = new(e, owner, "8801", mine)
    refused("account_has_subs", chart.edit_account, mine, is_active=False, user=owner)
    chart.edit_account(under, is_active=False, user=owner)
    chart.edit_account(mine, is_active=False, user=owner)
    refused("account_parent_stopped", chart.edit_account, under, is_active=True, user=owner)
    refused("account_parent_stopped", new, e, owner, "8802", mine)


def test_api_and_permissions(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    c, q, bank = client_for(owner, t), f"?legal_entity_id={e.id}", resolve_role(e.id, "BANK")
    r = c.post(f"{API}/accounts{q}", {"code": "110201", "name_ar": "بنك وربة", "type": "asset", "parent_id": bank.id}, format="json", HTTP_IDEMPOTENCY_KEY="w1")
    assert r.status_code == 201, r.content
    assert c.post(f"{API}/accounts{q}", {"code": "6", "name_ar": "أصول أخرى", "type": "asset", "is_postable": False}, format="json", HTTP_IDEMPOTENCY_KEY="w2").status_code == 201
    sub = at(e, "110201")
    assert c.patch(f"{API}/accounts/{sub.id}{q}", {"code": "110250"}, format="json").status_code == 200
    assert Account.objects.get(id=sub.id).parent_id == bank.id                     # not mentioned, not moved
    assert code(c.patch(f"{API}/accounts/{sub.id}{q}", {"code": "1102"}, format="json")) == "account_code_taken"
    assert c.patch(f"{API}/accounts/{sub.id}{q}", {"code": "بنك"}, format="json").status_code == 400
    cashier = client_for(add_member(t, "k@shop.test", "cashier", branch), t)
    assert cashier.patch(f"{API}/accounts/{sub.id}{q}", {"code": "1"}, format="json").status_code == 403


def test_an_account_does_not_start_again_under_a_stopped_one(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    top = new(e, owner, "1190", at(e, "11"))
    sub = new(e, owner, "119001", top)
    for a in (sub, top):
        chart.edit_account(a, user=owner, is_active=False)
    c, url = client_for(owner, t), f"{API}/accounts/{sub.id}?legal_entity_id={e.id}"
    r = c.patch(url, {"is_active": True, "parent_id": top.id})          # the screen always sends the place
    assert r.json()["error"]["code"] == "account_parent_stopped"
    assert c.patch(url, {"is_active": True, "parent_id": at(e, "11").id}).status_code == 200


def test_a_saved_report_stays_when_an_account_is_moved(shop):  # noqa: F811
    from apps.accounting.models import ReportVersion
    _, owner, branch = shop
    e, today = branch.legal_entity, accounting_date()
    mine = new(e, owner, "510101", resolve_role(e.id, "COGS_PRODUCTS"), "expense")
    entry(e, owner, mine, resolve_role(e.id, "CAPITAL"), "4")
    saved = finance.income_statement(e, today, today)
    v = ReportVersion.objects.create(legal_entity=e, kind="income_statement", params={}, data=saved, sha256="x", created_by=owner)
    chart.edit_account(mine, user=owner, parent_id=None)
    assert finance.income_statement(e, today, today)["gross_profit"] == "0.000"      # the live report follows the tree
    v.refresh_from_db()
    assert v.data["gross_profit"] == "-4.000"
