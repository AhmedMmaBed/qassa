"""Phase 10: reports and insights. The figures are compared with the ledger, the stock cards and the screens that already show them."""
import io
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest

from apps.accounting.services.finance import profit_summary
from apps.core.dates import accounting_date, business_date
from apps.features.models import Feature, TenantFeature
from apps.finance.services import tax
from apps.inventory.models import GoodsReceipt, ProductCategory, ProductUnit, StockMove, Supplier, Unit
from apps.inventory.services import purchasing, stock
from apps.pos.models import CashSession
from apps.pos.services import reports as salon_reports
from apps.pos.services import sales as pos
from apps.reporting import api, insights  # noqa: F401 -- api fills the list of reports
from apps.reporting.buying import price_steps
from apps.reporting.core import REPORTS, Ctx, Table, change
from apps.tenancy.models import Branch, Membership
from tests.conftest import add_member
from tests.test_features import make_shop
from tests.test_retail_products import client_for, code, product, sell, shop  # noqa: F401 -- fixture

API = "/api/v1/"


def ctx(days=1, **kw):
    today = business_date()
    return Ctx(today - timedelta(days=days - 1), today, cost=True, **kw)


def run(name, c=None, compare="") -> Table:
    return REPORTS[name].fn(c or ctx(), compare)


def refund(inv, line, amount, owner, restock=0):
    return pos.credit_note(inv, lines=[(line.id, D(amount), D(restock))], reason="back", refund=pos.PaymentIn("cash", D(amount)), user=owner)


def everything_on(t):
    for f in Feature.objects.exclude(code="pharmacy"):
        TenantFeature.objects.update_or_create(tenant=t, feature=f, defaults={"enabled": True})


class Clock:
    now = datetime(2026, 10, 14, 9, tzinfo=UTC)      # a fixed Wednesday, so the year's end never changes a result


@contextmanager
def ago(days):
    """Do something as if it were that many days earlier: the posted documents themselves cannot be moved."""
    was, Clock.now = Clock.now, Clock.now - timedelta(days=days)
    try:
        yield
    finally:
        Clock.now = was


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr("django.utils.timezone.now", lambda: Clock.now)


# ---------- figures ----------
def test_net_sales_agree_with_the_ledger_and_the_old_report(shop):  # noqa: F811
    t, owner, branch = shop
    e = branch.legal_entity
    tax.register(e, number="TRN", starts_on=accounting_date(), default={"code": "VAT", "name_ar": "ضريبة", "percent": "10"}, user=owner)
    drinks = ProductCategory.objects.create(name_ar="عصائر", name_en="Drinks")
    a = product(owner, name="Cola", price="1.100", qty=50, cost="0.400", branch=branch, category=drinks)
    b = product(owner, name="Rice", price="5.500", qty=50, cost="3.000", branch=branch)
    one = sell(t, owner, branch, [{"product_id": a.id, "qty": D(4)}, {"product_id": b.id, "qty": D(1)}])
    sell(t, owner, branch, [{"product_id": a.id, "qty": D(2), "discount": D("0.200")}])
    refund(one, one.lines.get(product=a), "2.200", owner, restock=2)
    today = business_date()
    x = run("sales_by_product")
    assert x.totals["net"] == D(profit_summary(today, accounting_date())["profit"]["revenue"])     # without tax, after discounts and returns
    assert sum(r["net"] for r in x.rows) == x.totals["net"]
    old = salon_reports.sales(d_from=today, d_to=today, branch_ids=None, show_cost=True)["stats"]
    assert D(old["sales"]) == x.totals["net"] + x.totals["tax"]
    assert D(old["discounts"]) == x.totals["discount"] == D("0.200") and D(old["returns"]) == x.totals["returns"] == D("2.200")
    cola = next(r for r in x.rows if r["sku"] == a.sku)
    assert (cola["qty"], cola["invoices"], cola["gross"], cola["net"]) == (6, 2, D("6.600"), D("3.818"))
    p = run("profit_by_category")
    assert p.totals["cost"] == D(profit_summary(today, accounting_date())["profit"]["cogs"]) == D("4.600")     # 4 cola and 1 rice
    assert p.totals["profit"] == D(profit_summary(today, accounting_date())["profit"]["gross"])
    assert {r["name"][1]: r["cost"] for r in p.rows} == {"Drinks": D("1.600"), "None": D("3.000")}
    f = {c.key: v for c, v in x.facts}
    assert f["basket"] == (x.totals["net"] + D(2)) / 2 and f["items"] == D("3.50")
    # each way of cutting the same sales adds up to the same total
    for name in ("sales_daily", "sales_hourly", "sales_monthly", "sales_by_branch", "sales_by_register", "sales_by_cashier", "sales_by_category", "sales_by_brand", "sales_by_customer"):
        y = run(name)
        assert sum(r["net"] for r in y.rows) == x.totals["net"], name
        assert y.totals["net"] == x.totals["net"], name


def test_a_gift_card_sold_is_not_a_sale(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=5, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}, {"gift_card": {"amount": "10.000"}, "qty": D(1)}])
    x = run("sales_daily")
    assert x.totals["net"] == D("1.000") and x.totals["invoices"] == 1
    assert run("sales_by_payment").totals["net"] == D("11.000")


def test_comparison_and_growth(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=50, branch=branch)
    with ago(7):
        sell(t, owner, branch, [{"product_id": p.id, "qty": D(4)}])
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(6)}])
    x = run("sales_by_product", ctx(7), "previous")
    assert (x.rows[0]["net"], x.rows[0]["net_before"], x.rows[0]["change"]) == (D(6), D(4), D("50.0"))
    assert x.totals["net_before"] == D(4) and x.totals["change"] == D("50.0")
    assert [r["net"] for r in run("sales_daily", ctx(8)).rows] == [D(4)] + [0] * 6 + [D(6)]          # days without sales are shown
    assert change(D(5), D(0)) is None and change(D(0), D(5)) == D(-100)
    c = Ctx(date(2024, 2, 29), date(2024, 3, 1))
    assert c.before("year").d_from == date(2023, 2, 28) and c.before("previous").d_to == date(2024, 2, 28) and c.before("previous").length == c.length


def test_stock_value_and_movements_agree_with_the_cards(shop):  # noqa: F811
    t, owner, branch = shop
    a = product(owner, name="A", price="2.000", qty=10, cost="1.000", branch=branch)
    b = product(owner, name="B", price="2.000", qty=4, cost="0.500", branch=branch)
    sell(t, owner, branch, [{"product_id": a.id, "qty": D(3)}])
    purchasing.adjust(branch=branch, product_id=b.id, qty_delta=D(-1), reason="broken", user=owner, cause="damaged")
    v = run("stock_value")
    assert v.totals["value"] == D("8.500") and v.totals["selling"] == D(20) and v.totals["expected"] == D("11.500")
    m = {r["sku"]: r for r in run("stock_move_totals").rows}
    assert (m[a.sku]["opening"], m[a.sku]["received"], m[a.sku]["sold"], m[a.sku]["closing"]) == (0, 10, -3, 7)
    assert (m[b.sku]["lost"], m[b.sku]["closing"]) == (-1, 3)
    d = run("stock_discrepancies")
    assert [(r["sku"], r["written_off"], r["value"]) for r in d.rows] == [(b.sku, D(-1), D("-0.500"))]
    turn = {r["sku"]: r for r in run("stock_turnover").rows}[a.sku]
    assert (turn["cost"], turn["opening"], turn["closing"], turn["turns"]) == (3, 0, 7, D("0.86"))     # 3 / 3.5
    assert len(run("stock_now").rows) == 2 and len(run("stock_moves").rows) == 4


def test_aging_takes_the_oldest_as_sold_first(shop):  # noqa: F811
    t, owner, branch = shop
    with ago(100):
        p = product(owner, price="2.000", qty=10, cost="1.000", branch=branch)
    stock.receive(branch_id=branch.id, product_id=p.id, qty=D(5), unit_cost=D("1.000"))
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(8)}])
    r = run("stock_aging").rows[0]
    assert (r["on_hand"], r["d30"], r["d180"], r["older"], r["old_value"]) == (7, 5, 2, 0, 2)


def test_fast_slow_and_dead(shop):  # noqa: F811
    t, owner, branch = shop
    with ago(200):
        fast, slow, dead = (product(owner, name=n, price="1.000", qty=q, branch=branch) for n, q in (("fast", 40), ("slow", 500), ("dead", 9)))
    new = product(owner, name="new", price="1.000", qty=5, branch=branch)
    sell(t, owner, branch, [{"product_id": fast.id, "qty": D(30)}, {"product_id": slow.id, "qty": D(1)}])
    c = ctx(90)
    assert [r["sku"] for r in run("stock_fast", c).rows] == [fast.sku, slow.sku]
    assert [r["sku"] for r in run("stock_slow", c).rows] == [slow.sku]
    assert [r["sku"] for r in run("stock_dead", c).rows] == [dead.sku]            # what arrived today is new, not dead
    assert new.sku not in {r["sku"] for r in run("stock_dead", c).rows}


def test_filters_cover_variants_and_sub_categories(shop):  # noqa: F811
    t, owner, branch = shop
    top = ProductCategory.objects.create(name_ar="أغذية")
    sub = ProductCategory.objects.create(name_ar="أجبان", parent=top)
    a, b = product(owner, name="A", price="1.000", qty=5, branch=branch, category=sub), product(owner, name="B", price="1.000", qty=5, branch=branch)
    sell(t, owner, branch, [{"product_id": a.id, "qty": D(1)}, {"product_id": b.id, "qty": D(2)}])
    assert run("sales_daily", ctx(category_id=top.id)).totals["net"] == D(1)
    assert run("sales_daily", ctx(product_id=b.id)).totals["net"] == D(2)
    assert run("stock_now", ctx(category_id=sub.id)).totals["on_hand"] == 4


def test_purchases_and_price_changes(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.000")
    s = Supplier.objects.create(name="Gulf")
    for cost in ("0.500", "0.600"):
        purchasing.receive_goods(branch=branch, supplier_id=s.id, lines=[purchasing.ReceiptLineIn(product_id=p.id, qty=D(10), unit_cost=D(cost))], user=owner)
    x = run("purchases_by_supplier")
    assert [(r["supplier"], r["receipts"], r["net"]) for r in x.rows] == [("Gulf", 2, D("11.000"))]
    r, = run("purchase_prices").rows
    assert (r["was"], r["now"], r["change"], r["margin"]) == (D("0.500"), D("0.600"), D("20.0"), D("40.0"))
    assert run("supplier_balances").rows[0]["waiting"] == D("11.000")
    assert GoodsReceipt.objects.count() == 2


# ---------- every report runs, in both languages, on file and on screen ----------
def test_every_report_opens_and_exports(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, name="=cmd|' /C calc'!A0", price="1.000", qty=20, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(2)}])
    everything_on(t)
    c = client_for(owner, t)
    listed = c.get(API + "reports/retail").json()
    assert {r["code"] for r in listed} == set(REPORTS) and len(REPORTS) >= 40
    from openpyxl import load_workbook
    for r in listed:
        q = f"?branch_id={branch.id}&category_id=1&warehouse_id=0"
        for extra in ("", "&compare=previous", "&compare=year"):
            res = c.get(f"{API}reports/retail/{r['code']}{q + extra if extra else ''}")
            assert res.status_code == 200, (r["code"], res.content[:300])
        body = c.get(f"{API}reports/retail/{r['code']}").json()
        for col in body["columns"]:
            assert c.get(f"{API}reports/retail/{r['code']}?sort=-{col['key']}&lang=en").status_code == 200, (r["code"], col)
            assert col["ar"] and col["en"]
        assert all(set(x) - {"_key"} == {k["key"] for k in body["columns"]} for x in body["rows"])
        for kind in ("xlsx", "csv"):
            f = c.get(f"{API}reports/retail/{r['code']}/file?type={kind}&lang=en")
            assert f.status_code == 200 and "attachment" in f["Content-Disposition"], r["code"]
        ws = load_workbook(io.BytesIO(c.get(f"{API}reports/retail/{r['code']}/file").content)).active
        assert not [x for row in ws.iter_rows() for x in row if x.data_type == "f"], r["code"]
    ws = load_workbook(io.BytesIO(c.get(API + "reports/retail/sales_by_product/file").content)).active
    cells = [x.value for row in ws.iter_rows() for x in row]
    assert p.name_ar in cells and 2 in cells            # a name that looks like a formula stays text; a quantity stays a number
    assert "'=cmd" in c.get(API + "reports/retail/sales_by_product/file?type=csv").content.decode()


def test_paging_and_sorting(shop):  # noqa: F811
    t, owner, branch = shop
    ps = [product(owner, name=f"P{i:03d}", price="1.000", qty=i + 1, branch=branch) for i in range(103)]
    c = client_for(owner, t)
    one, two = (c.get(f"{API}reports/retail/stock_aging?sort=on_hand&page={n}").json() for n in (1, 2))
    assert (one["count"], one["pages"], len(one["rows"]), len(two["rows"])) == (103, 2, 100, 3)
    assert one["rows"][0]["on_hand"] == "1" and two["rows"][-1]["on_hand"] == "103" and one["totals"]["on_hand"] == str(sum(range(1, 104)))
    assert c.get(f"{API}reports/retail/stock_moves?page=2").json()["rows"][-1]["sku"] == ps[0].sku
    assert code(c.get(f"{API}reports/retail/stock_now?category_id=x")) == "filter_invalid"
    assert c.get(f"{API}reports/retail/nothing").status_code == 404


# ---------- who sees what ----------
def test_cost_profit_and_company_reports_need_their_permissions(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=5, cost="0.333", branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    clerk = client_for(add_member(t, "clerk@shop.test", "cashier"), t)
    seen = {r["code"] for r in clerk.get(API + "reports/retail").json()}
    assert "sales_daily" in seen and "stock_now" in seen
    assert not seen & {"profit_by_product", "profit_net", "stock_value", "stock_turnover", "payables", "cash_flow", "expenses", "purchase_prices", "supplier_balances", "receivables"}
    assert clerk.get(API + "reports/retail/profit_by_product").status_code == 403
    body = clerk.get(API + "reports/retail/stock_now").json()
    assert "value" not in body["totals"] and "cost" not in {x["key"] for x in body["columns"]} and "0.333" not in str(body)
    assert "v_d30" not in str(clerk.get(API + "reports/retail/stock_aging").json())
    assert clerk.get(API + "reports/retail/stock_now/file").status_code == 403                 # exporting is a permission of its own
    keys = {c["key"] for i in clerk.get(API + "insights").json()["items"] for c in i["columns"]}
    assert "value" not in keys


def test_branch_place_and_company_limits(shop):  # noqa: F811
    t, owner, main = shop
    other = Branch.objects.create(legal_entity=main.legal_entity, name_ar="آخر", code="B2", business_type="retail")
    p = product(owner, price="1.000", qty=5, branch=main)
    stock.receive(branch_id=other.id, product_id=p.id, qty=D(7), unit_cost=D("0.300"))
    sell(t, owner, main, [{"product_id": p.id, "qty": D(1)}])
    u = add_member(t, "m@shop.test", "branch_manager", branch=other)
    m = Membership.objects.get(user=u)
    c = client_for(u, t)
    assert c.get(API + "reports/retail/stock_now").json()["totals"]["on_hand"] == "7"
    assert c.get(API + "reports/retail/sales_daily").json()["totals"]["net"] == "0.000"
    assert c.get(f"{API}reports/retail/stock_now?branch_id={main.id}").status_code == 403
    assert "supplier_balances" not in {r["code"] for r in c.get(API + "reports/retail").json()}
    m.places = [999]
    m.save()
    assert c.get(API + "reports/retail/stock_now").json()["count"] == 0
    assert c.get(API + "reports/retail/stock_now?warehouse_id=0").status_code == 403


def test_another_company_sees_nothing_and_the_feature_is_enforced(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=5, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    x = make_shop("two@shop.test", name="Two")
    from apps.identity.models import User
    c = client_for(User.objects.get(email="two@shop.test"), x)
    assert c.get(API + "reports/retail/sales_by_product").json()["count"] == 0
    assert c.get(f"{API}reports/retail/sales_by_product?product_id={p.id}").json()["count"] == 0
    assert c.get(f"{API}reports/retail/sales_daily?branch_id={branch.id}").status_code in (403, 404, 422)
    assert c.get(f"{API}insights/together/{p.id}").json()["items"] == []
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="retail_reports"), defaults={"enabled": False})
    mine = client_for(owner, t)
    assert code(mine.get(API + "reports/retail")) == code(mine.get(API + "reports/retail/sales_daily")) == "feature_disabled"


# ---------- insights ----------
def test_reorder_suggests_whole_packs_less_what_is_coming(shop):  # noqa: F811
    t, owner, branch = shop
    with ago(40):
        p = product(owner, price="1.000", qty=100, branch=branch)
    for back in range(28, 0, -1):
        with ago(back):
            stock.issue(branch_id=branch.id, product_id=p.id, qty=D(3), kind=StockMove.Kind.SALE)
    r, = insights.reorder(ctx())
    assert (r["on_hand"], r["pace"], r["cover"]) == (16, D("2.10"), 7)          # 84 pieces in the 40 days it has been here
    assert r["suggested"] == 35             # 2.1 a day for 7 + 14 days, 6 to be safe, less 16
    carton = Unit.objects.get(code="carton")
    ProductUnit.objects.create(product=p, unit=carton, factor=D(12), for_purchase=True)
    assert insights.reorder(ctx())[0]["suggested"] == 36
    p.max_stock = D(20)
    p.save()
    assert insights.reorder(ctx())[0]["suggested"] == 12
    product(owner, name="Fine", price="1.000", qty=1000, branch=branch)         # nothing sold, no reorder level: nothing to say
    new = product(owner, name="Out", price="1.000", reorder_level=D(5))
    assert {x["_key"]: x["suggested"] for x in insights.reorder(ctx())} == {p.id: 12, new.id: 5}
    everything_on(t)
    res = client_for(owner, t).post(API + "purchasing/requests", {"branch_id": branch.id, "needed_on": None, "note": "", "lines": [{"product_id": p.id, "qty": "12"}]}, format="json", HTTP_IDEMPOTENCY_KEY="r1")
    assert res.status_code == 201, res.content
    assert [x["_key"] for x in insights.reorder(ctx())] == [new.id]             # asked for already


def test_expiry_risk_counts_what_the_pace_cannot_sell(shop):  # noqa: F811
    t, owner, branch = shop
    today = business_date()
    with ago(10):
        p = product(owner, price="1.000", track_batch=True, track_expiry=True)
        for n, left, q in (("A", 9, 30), ("B", 19, 30)):
            stock.receive(branch_id=branch.id, product_id=p.id, qty=D(q), unit_cost=D("0.500"), batches=[{"number": n, "expires_on": today + timedelta(days=left), "qty": D(q)}])
    with ago(1):
        stock.issue(branch_id=branch.id, product_id=p.id, qty=D(10), kind=StockMove.Kind.SALE)       # one a day for ten days, all from A
    # ten more of A go in its ten days; ten of B in the ten after
    assert [(r["batch"], r["on_hand"], r["risk"], r["value"]) for r in insights.expiry(ctx()).rows] == [("A", 20, 10, 5), ("B", 30, 20, 10)]


def test_unusual_rates_need_a_real_difference():
    D_ = D
    assert insights.unusual({1: D_("1.0"), 2: D_("1.2"), 3: D_("0.8"), 4: D_("9.0")}, {}, D_(3)) == {4: (D_("1.0"), "others")}
    assert insights.unusual({1: D_("4.0"), 2: D_("4.2"), 3: D_("5.0")}, {}, D_(3)) == {}
    assert insights.unusual({1: D_("9.0")}, {1: D_("2.0")}, D_(3)) == {1: (D_("2.0"), "self")}
    assert insights.unusual({1: D_("9.0")}, {}, D_(3)) == {}                         # nothing to compare with: say nothing
    assert insights.unusual({1: D_("2.0")}, {1: D_("0.1")}, D_(3)) == {}             # too small to matter


def test_returns_and_drawer_alerts(shop):  # noqa: F811
    t, owner, branch = shop
    with ago(60):
        p = product(owner, price="1.000", qty=500, branch=branch)
    with ago(1):
        invs = [sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}]) for _ in range(22)]
        for inv in invs[:4]:
            refund(inv, inv.lines.get(), "1.000", owner)
    assert insights.odd_returns(ctx()).rows == []                                    # alone and without a past: nothing to compare with
    with ago(45):
        for _ in range(20):
            sell(t, owner, branch, [{"product_id": p.id, "qty": D(1)}])
    r, = insights.odd_returns(ctx()).rows
    assert (r["times"], r["invoices"], r["rate"], r["usual"], r["basis"][1]) == (4, 22, D("18.2"), 0, "Their own past")

    def shift(variance):
        CashSession.objects.create(branch=branch, status="closed", opened_by=owner, closed_by=owner, opening_float=0, expected_cash=5, counted_cash=5 + D(variance), variance=D(variance), closed_at=Clock.now - timedelta(days=2))
    for v in ("-1", "-2", "0.500"):
        shift(v)
    assert insights.drawer(ctx()).rows == []
    shift("-1")
    r, = insights.drawer(ctx()).rows
    assert (r["short"], r["lost"], r["over"]) == (3, 4, D("0.500"))


def test_bought_together(shop):  # noqa: F811
    t, owner, branch = shop
    tea, sugar, soap = (product(owner, name=n, price="1.000", qty=500, branch=branch) for n in ("Tea", "Sugar", "Soap"))
    with ago(1):
        for _ in range(6):
            sell(t, owner, branch, [{"product_id": tea.id, "qty": D(1)}, {"product_id": sugar.id, "qty": D(1)}])
        for _ in range(10):
            sell(t, owner, branch, [{"product_id": soap.id, "qty": D(1)}])
        sell(t, owner, branch, [{"product_id": tea.id, "qty": D(1)}, {"product_id": soap.id, "qty": D(1)}])
    r, = insights.pairs(ctx())
    assert (r["a"], r["b"], r["times"], r["confidence"], r["lift"]) == (sugar.id, tea.id, 6, D("100.0"), D("2.4"))
    one, = insights.pairs(ctx(), tea.id)
    assert (one["a"], one["b"], one["times"], one["lift"]) == (tea.id, sugar.id, 6, D("2.4"))
    got = client_for(owner, t).get(f"{API}insights/together/{tea.id}").json()["items"]
    assert [x["product_id"] for x in got] == [sugar.id]


def test_trend_cost_and_missing(shop):  # noqa: F811
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=200, branch=branch)
    s = Supplier.objects.create(name="Gulf")
    for back, q in ((40, 20), (2, 5)):
        with ago(back):
            sell(t, owner, branch, [{"product_id": p.id, "qty": D(q)}])
    assert insights.trend(ctx()).rows[0]["change"] == D("-75.0")
    for cost in ("0.500", "0.900"):
        purchasing.receive_goods(branch=branch, supplier_id=s.id, lines=[purchasing.ReceiptLineIn(product_id=p.id, qty=D(1), unit_cost=D(cost))], user=owner)
    r, = insights.cost_up(ctx()).rows
    assert (r["change"], r["margin"]) == (D("80.0"), D("10.0"))
    assert insights.missing(ctx()).rows == [] and insights.season(ctx()).rows == []
    body = client_for(owner, t).get(API + "insights").json()
    assert [i["code"] for i in body["items"]][0] in ("cost_up", "reorder")


def test_profit_on_sales_is_tied_to_the_cost_of_sales_in_the_books(shop):  # noqa: F811
    t, owner, branch = shop
    p, s = product(owner, price="5.000"), Supplier.objects.create(name="Gulf")
    g = purchasing.receive_goods(branch=branch, supplier_id=s.id, lines=[purchasing.ReceiptLineIn(product_id=p.id, qty=D(10), unit_cost=D(1))], user=owner)
    sell(t, owner, branch, [{"product_id": p.id, "qty": D(5)}])
    purchasing.record_bill(receipt=g, supplier_ref="B", amount="14", user=owner, accept_difference=True, note="dearer")       # 2 of the 4 belong to what was sold
    purchasing.adjust(branch=branch, product_id=p.id, qty_delta=-1, reason="count", user=owner)                               # 1.400
    x = run("profit_by_product")
    f = {c.key: v for c, v in x.facts}
    assert (x.totals["cost"], x.totals["profit"], f["books_cost"], f["other_cost"]) == (D("5.000"), D("20.000"), D("8.400"), D("3.400"))
    gross = D(profit_summary(business_date(), accounting_date())["profit"]["gross"])
    assert x.totals["profit"] - f["other_cost"] == gross == D("16.600")
    assert not {"مجمل الربح", "Gross profit"} & {n for c in x.cols for n in (c.ar, c.en)}
    assert "books_cost" not in {c.key for c, _ in run("profit_by_product", ctx(product_id=p.id)).facts}


def test_price_changes_compare_receipts_of_the_same_branches(shop):  # noqa: F811
    from apps.tenancy.models import Branch
    t, owner, branch = shop
    b2 = Branch.objects.create(legal_entity=branch.legal_entity, name_ar="الثاني", code="B2", business_type="retail")
    p, s = product(owner), Supplier.objects.create(name="Gulf")
    for b, cost in ((b2, "0.900"), (branch, "0.500")):
        purchasing.receive_goods(branch=b, supplier_id=s.id, lines=[purchasing.ReceiptLineIn(product_id=p.id, qty=D(1), unit_cost=D(cost))], user=owner)
    assert len(run("purchase_prices").rows) == 1 and run("purchase_prices", ctx(branch_ids=[branch.id])).rows == []


def test_a_price_is_compared_with_the_receipt_just_before_it(shop):  # noqa: F811
    """Whoever supplied it, also before the period or earlier the same day; free goods are not a price."""
    t, owner, branch = shop
    p, other = product(owner), product(owner)
    gulf, sea = Supplier.objects.create(name="Gulf"), Supplier.objects.create(name="Sea")
    today = business_date()

    def came(supplier, cost, days_ago, what=p):
        with ago(days_ago):
            purchasing.receive_goods(branch=branch, supplier_id=supplier.id, lines=[purchasing.ReceiptLineIn(product_id=what.id, qty=D(1), unit_cost=D(cost))], user=owner)
    came(gulf, "0.500", 90)
    came(sea, "0.700", 3)                  # changed since before the period
    came(gulf, "0.700", 2)                 # the same price
    came(gulf, "0.000", 1)                 # a gift
    came(gulf, "0.900", 0)
    came(sea, "0.800", 0)                  # later the same day
    came(sea, "9.000", 0, other)           # its first receipt
    rows = price_steps(ctx(31))
    assert [(r["was"], r["now"], r["was_from"], (today - r["was_on"]).days) for r in rows] == [
        (D("0.900"), D("0.800"), "Gulf", 0), (D("0.700"), D("0.900"), "Gulf", 2), (D("0.500"), D("0.700"), "Gulf", 90)]
    assert [r["now"] for r in price_steps(ctx(31, supplier_id=sea.id))] == [D("0.800"), D("0.700")]       # compared with Gulf's
    assert price_steps(ctx(31, product_id=other.id)) == []


# ---------- what each finding is, and the ones that compare ----------
def test_every_finding_says_what_it_is(shop):  # noqa: F811
    t, owner, branch = shop
    product(owner, name="Low", price="1.000", qty=1, branch=branch, reorder_level=D(5))
    assert {x.nature for x in insights.INSIGHTS.values()} == {"fact", "indicator", "prediction", "suggestion"}
    assert all(insights.INSIGHTS[c].nature != "fact" for c in ("reorder", "expiry", "season"))       # never shown as something that happened
    item, = [i for i in client_for(owner, t).get(API + "insights").json()["items"] if i["code"] == "reorder"]
    assert item["nature"] == "suggestion"


def test_branches_and_products_against_the_weeks_before(shop):  # noqa: F811
    t, owner, branch = shop
    with ago(70):
        p = product(owner, name="Tea", price="1.000", qty=200, branch=branch)
    with ago(40):
        sell(t, owner, branch, [{"product_id": p.id, "qty": D(20)}])
    with ago(2):
        sell(t, owner, branch, [{"product_id": p.id, "qty": D(5)}])
    assert insights.branches(ctx()).rows == []                                       # one branch: nothing beside it
    r, = insights.products(ctx()).rows
    assert (r["net"], r["net_before"], r["change"]) == (5, 20, D("-75.0"))
    b2 = Branch.objects.create(legal_entity=branch.legal_entity, name_ar="الثاني", name_en="Second", code="B2", business_type="retail")
    with ago(2):
        q = product(owner, name="Rice", price="5.000", qty=10, branch=b2)
        sell(t, owner, b2, [{"product_id": q.id, "qty": D(3)}])
    rows = insights.branches(ctx()).rows
    assert [(x["net"], x["share"], x["change"]) for x in rows] == [(15, D("75.0"), None), (5, D("25.0"), D("-75.0"))]
    assert insights.branches(ctx(branch_ids=[branch.id])).rows == []                 # who sees one branch learns nothing of the other
    m = add_member(t, "one@shop.test", "branch_manager", branch)
    body = client_for(m, t).get(API + "insights").json()
    assert "branches" not in [i["code"] for i in body["items"]] and "Rice" not in str(body)


def test_margin_names_a_loss_and_a_fall(shop):  # noqa: F811
    t, owner, branch = shop
    with ago(70):
        bad = product(owner, name="Bad", price="1.000", qty=100, cost="0.500", branch=branch)
        fell = product(owner, name="Fell", price="1.000", qty=100, cost="0.500", branch=branch)
        same = product(owner, name="Same", price="1.000", qty=100, cost="0.500", branch=branch)
    with ago(40):
        for p in (bad, fell, same):
            sell(t, owner, branch, [{"product_id": p.id, "qty": D(10)}])
    with ago(2):
        for p, off in ((bad, "6"), (fell, "2"), (same, "0")):
            sell(t, owner, branch, [{"product_id": p.id, "qty": D(10), "discount": D(off)}])
    f = insights.margin(ctx())
    assert [(r["_key"] if "_key" in r else r["name"][0], r["state"][1], r["profit"], r["margin_before"]) for r in f.rows] == [
        (f.rows[0].get("_key", f.rows[0]["name"][0]), "At a loss", D("-1.000"), D("50.0")), (f.rows[1].get("_key", f.rows[1]["name"][0]), "Margin fell", D("3.000"), D("50.0"))]
    assert f.level == "urgent" and len(f.rows) == 2
    clerk = add_member(t, "clerk@shop.test", "cashier", branch)
    got = client_for(clerk, t).get(API + "insights").json()["items"]
    assert not {"margin", "staff", "returns", "drawer"} & {i["code"] for i in got}
    assert not {"margin", "profit"} & {c["key"] for i in got for c in i["columns"]}


def test_people_at_the_till_need_enough_invoices_and_company(shop):  # noqa: F811
    t, owner, branch = shop
    other = add_member(t, "till@shop.test", "branch_manager", branch)
    with ago(40):
        p = product(owner, price="1.000", qty=500, branch=branch)
    with ago(2):
        for _ in range(20):
            sell(t, owner, branch, [{"product_id": p.id, "qty": D(2)}])
        for _ in range(19):
            sell(t, other, branch, [{"product_id": p.id, "qty": D(1)}])
    assert insights.staff(ctx()).rows == []
    with ago(2):
        sell(t, other, branch, [{"product_id": p.id, "qty": D(1)}])
    assert [(r["invoices"], r["net"], r["average"], r["change"]) for r in insights.staff(ctx()).rows] == [(20, 40, 2, None), (20, 20, 1, None)]
