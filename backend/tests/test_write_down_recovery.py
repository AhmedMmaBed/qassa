"""Written-down goods whose price recovers (IAS 2.33), on average cost and first in, first out, and the list looked at before closing."""
import threading
from datetime import date
from decimal import Decimal as D

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.accounting.models import FiscalYear, JournalEntry
from apps.accounting.services import finance
from apps.accounting.services.ledger import create_fiscal_year
from apps.audit.models import AuditLog
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.finance.services import reports
from apps.identity.models import User
from apps.inventory.models import StockLayer, StockValueChange, Warehouse
from apps.inventory.services import purchasing, stock
from apps.tenancy.context import tenant_context
from apps.tenancy.models import LegalEntity
from tests.conftest import add_member
from tests.test_accounting_review_fixes import clock  # noqa: F401 -- fixture
from tests.test_features import code, make_shop
from tests.test_retail_procurement import base_shop, books_ok, carry, down, freight, send, shop  # noqa: F401
from tests.test_retail_products import API, balance, product, sell
from tests.test_retail_reports import refund
from tests.test_retail_stock import client_for, grn, level, second_branch

URL = API + "inventory/write-back"


@pytest.fixture(params=["average", "fifo"])
def both(request, shop):  # noqa: F811
    LegalEntity.objects.filter(tenant=shop[0]).update(stock_method=request.param)
    shop[2].legal_entity.refresh_from_db()
    return shop


def up(branch, p, to, owner, wh=None):
    return purchasing.write_back(branch=branch, product_id=p.id, unit_value=D(to), reason="المورد رفع السعر", user=owner, warehouse=wh)


def refused(why, *args):
    with pytest.raises(DomainError) as e:
        up(*args)
    assert e.value.code == why


def money(p, branch):
    return level(p, branch).value, balance("INVENTORY_LOSSES"), balance("COGS_PRODUCTS")


def test_in_two_steps_and_never_past_the_cost(both):
    t, owner, branch = both
    p = product(owner)
    grn(owner, branch, p, 10, "2.000")
    refused("write_back_nothing", branch, p, "3", owner)
    down(branch, p, "1", owner)
    refused("write_back_not_higher", branch, p, "1", owner)
    refused("write_back_not_higher", branch, p, "0.5", owner)
    assert up(branch, p, "1.4", owner) == 4 and money(p, branch) == (14, 6, 0)
    assert up(branch, p, "9", owner) == 6 and money(p, branch) == (20, 0, 0)
    refused("write_back_nothing", branch, p, "9", owner)
    assert JournalEntry.objects.filter(source_type="inventory.write_down", event_type="stock.written_back").count() == 2
    assert AuditLog.objects.filter(action="inventory.written_back").count() == 2
    books_ok(t)


def test_only_for_the_pieces_still_there(both):
    t, owner, branch = both
    p = product(owner)
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    stock.issue(branch_id=branch.id, product_id=p.id, qty=6)
    assert up(branch, p, "5", owner) == 4 and level(p, branch).value == 8


def test_goods_moved_away_take_their_loss_along(both):
    t, owner, branch = both
    p, wh = product(owner), Warehouse.objects.create(branch=branch, name="Store")
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    carry(owner, p, 4, (branch.id, None), (branch.id, wh.id))
    assert up(branch, p, "2", owner, wh) == 4 and up(branch, p, "2", owner) == 6
    assert level(p, branch).value + level(p, branch, wh).value == 20 and balance("INVENTORY_LOSSES") == 0
    books_ok(t)


@pytest.mark.parametrize("to,losses", [("1.500", 0), ("2", 0)])
def test_sent_back_to_the_supplier_after_a_recovery(both, to, losses):
    """The whole receipt goes back at its price: whatever was still written down comes back, and nothing lands in the cost of sales."""
    t, owner, branch = both
    c, p = client_for(owner, t), product(owner)
    g = grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    up(branch, p, to, owner)
    send(c, g, "4")
    assert money(p, branch) == (6 * D(to), 6 * (2 - D(to)), 0)
    send(c, g, "6")
    assert money(p, branch) == (0, losses, 0)
    books_ok(t)


def test_freight_after_a_recovery_is_measured_against_the_new_value(both):
    t, owner, branch = both
    c, p = client_for(owner, t), product(owner)
    g = grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    up(branch, p, "1.5", owner)
    freight(c, g, "2")
    assert money(p, branch) == (15, 7, 0)                    # they still sell for 15
    books_ok(t)


def test_two_layers_get_back_what_each_lost(shop):  # noqa: F811
    t, owner, branch = shop
    LegalEntity.objects.filter(tenant=t).update(stock_method="fifo")
    p = product(owner)
    for cost in ("1.500", "3.000"):
        grn(owner, branch, p, 10, cost)
    down(branch, p, "1", owner)                              # 5 and 20 lost
    assert up(branch, p, "1.5", owner) == 10
    assert [(x.value, x.written_down, x.floor) for x in StockLayer.objects.order_by("root_id")] == [(12, 3, D("1.5")), (18, 12, D("1.5"))]
    books_ok(t)


def listed(branch):
    return [(x["name_ar"], D(x["qty"]), D(x["value"]), D(x["lost"]), x["to"] and D(x["to"]), D(x["above"])) for x in reports.cost_check(branch.legal_entity)["written_down"]]


def test_the_closing_list_says_what_to_look_at_again(both):
    t, owner, branch = both
    p, other = product(owner, name="P"), product(owner, name="O")
    grn(owner, branch, other, 10, "2.000")
    g = grn(owner, branch, p, 10, "2.000")
    assert listed(branch) == []
    down(branch, p, "1", owner)
    assert listed(branch) == [("P", 10, 10, 10, 1, 0)]
    grn(owner, branch, p, 10, "2.000")                       # dearer ones beside them
    assert listed(branch) == [("P", 20, 30, 10, 1, 10)]
    up(branch, p, "9", owner)
    assert [x for x in listed(branch) if x[3]] == [] and g


def test_the_cheap_ones_leave_first_and_the_rest_is_listed(shop):  # noqa: F811
    t, owner, branch = shop
    LegalEntity.objects.filter(tenant=t).update(stock_method="fifo")
    p = product(owner, name="P")
    grn(owner, branch, p, 10, "1.000")
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1.200", owner)
    stock.issue(branch_id=branch.id, product_id=p.id, qty=10)
    assert listed(branch) == [("P", 10, 14, 6, D("1.2"), 2)]          # example 6 of the design


def test_pieces_brought_back_do_not_bring_an_old_estimate(shop):  # noqa: F811
    t, owner, branch = shop
    LegalEntity.objects.filter(tenant=t).update(stock_method="fifo")
    p = product(owner, name="P")
    grn(owner, branch, p, 2, "2.000")
    grn(owner, branch, p, 8, "2.000")
    down(branch, p, "1.500", owner)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(2)}])                   # the first layer is empty when the price falls again
    down(branch, p, "1", owner)
    refund(inv, inv.lines.get(), inv.total, owner, restock=2)
    assert listed(branch) == [("P", 10, 11, 9, 1, 1)]


def test_a_loss_of_a_closed_year_is_given_back_in_the_new_one(both, clock):  # noqa: F811
    t, owner, branch = both
    e, y = branch.legal_entity, accounting_date().year + 1
    for n in (y, y + 1):
        create_fiscal_year(e, n)
    clock(y, 12, 20, 12)
    p = product(owner)
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    clock(y + 1, 1, 5, 12)
    finance.close_year(FiscalYear.objects.get(legal_entity=e, name=str(y)), owner, reason="اختبار")

    def net(n):
        return D(finance.income_statement(e, date(n, 1, 1), date(n, 12, 31))["net_profit"])
    before = net(y)
    assert before == -10 and net(y + 1) == 0
    up(branch, p, "2", owner)
    assert JournalEntry.objects.get(event_type="stock.written_back").entry_date == date(y + 1, 1, 5)
    assert net(y) == before and net(y + 1) == 10 and level(p, branch).value == 20


def test_who_may_and_where(shop):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    body = {"branch_id": branch.id, "product_id": p.id, "reason": "price list of March", "unit_value": "1.500"}
    assert client_for(add_member(t, "officer@x.test", "inventory_officer"), t).post(URL, body).status_code == 403
    away = client_for(add_member(t, "away@x.test", "owner", second_branch(t)), t)
    assert away.post(URL, body).status_code in (403, 404)
    make_shop(email="o2@shop.test", name="Second")
    from apps.tenancy.models import Tenant
    other = Tenant.objects.get(name="Second")
    assert client_for(User.objects.get(email="o2@shop.test"), other).post(URL, body).status_code in (403, 404)
    with tenant_context(t.id):
        assert level(p, branch).value == 10
    assert c.post(URL, {**body, "unit_value": "-1"}).status_code == 400
    assert c.post(URL, {**body, "reason": ""}).status_code == 400
    assert code(c.post(URL, {**body, "unit_value": "0"})) == "write_back_not_higher"
    r = c.post(URL, body)
    assert r.status_code == 201 and r.json() == {"gain": "5.000"}, r.content
    with tenant_context(t.id):
        assert level(p, branch).value == 15 and StockValueChange.objects.count() == 2
    rows = c.get(API + f"retail/products/{p.id}/history", {"branch_id": branch.id}).json()["results"]
    assert {"cost_writedown", "cost_writeback"} <= {x["type"] for x in rows}
    assert APIClient().post(URL, body, format="json").status_code in (401, 403)


def test_the_same_request_twice_gives_back_once(shop):  # noqa: F811
    t, owner, branch = shop
    c, p = client_for(owner, t), product(owner)
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)
    body = {"branch_id": branch.id, "product_id": p.id, "reason": "x", "unit_value": "1.500"}
    a, b = (c.post(URL, body, HTTP_IDEMPOTENCY_KEY="same-key-000001") for _ in range(2))
    assert a.status_code == b.status_code == 201 and level(p, branch).value == 15


@pytest.mark.django_db(transaction=True)
def test_two_people_at_once_give_it_back_once(both):
    t, owner, branch = both
    p, got, gate = product(owner), [], threading.Barrier(2)
    grn(owner, branch, p, 10, "2.000")
    down(branch, p, "1", owner)

    def one():
        try:
            with tenant_context(t.id):
                gate.wait()
                got.append(up(branch, p, "2", owner))
        except DomainError as e:
            got.append(e.code)
        finally:
            connection.close()
    both_of = [threading.Thread(target=one) for _ in range(2)]
    [x.start() for x in both_of]
    [x.join() for x in both_of]
    assert sorted(map(str, got)) == ["10.000", "write_back_nothing"] and money(p, branch) == (20, 0, 0)
