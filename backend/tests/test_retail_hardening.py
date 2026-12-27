"""Phase 11: rules found missing or too loose by the reviews before release. Each test is one of them."""
import io
import threading
import time
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import connection
from django.utils import timezone

from apps.accounting.services.integrity import check_books
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import allocate
from apps.customers.models import Customer, CustomerGroup
from apps.features.models import Feature, TenantFeature
from apps.inventory.models import PriceList, PriceListItem, Product, Serial, StockLocation, StockMove, StockTransfer
from apps.inventory.services import counts, payables, purchasing, warranty
from apps.loyalty.models import Coupon, LoyaltySettings, PointsEntry
from apps.pos.models import CashSession, Invoice, Payment
from apps.pos.services import ledger, offline, sales
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership
from tests.conftest import add_member
from tests.test_retail_products import API, balance, do_import, product, sell
from tests.test_retail_promotions import offer, pay_with, sell_card
from tests.test_retail_stock import client_for, grn, level, second_branch, stocked
from tests.test_retail_stock import shop as stock_shop  # noqa: F401
from tests.test_retail_products import shop as base_shop  # noqa: F401

ON = ("promotions", "gift_cards", "store_credit", "customer_groups", "credit_limits", "price_lists", "wholesale_pricing", "import_center", "product_catalogue",
      "purchase_orders", "offline_pos")


@pytest.fixture
def shop(stock_shop):  # noqa: F811
    t, owner, b = stock_shop
    for f in ON:
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    return t, owner, b


def as_(role, t, b, *more, email=None):
    u = add_member(t, email or f"{role}@x.test", role, b)
    if more:
        m = Membership.objects.get(user=u)
        m.role.permissions = [*m.role.permissions, *more]
        m.role.save()
    return client_for(u, t)


# ---------- who may change what people pay ----------
def test_groups_with_prices_or_credit_need_their_permission(shop):
    t, owner, b = shop
    c, boss = as_("cashier", t, b), client_for(owner, t)
    pal = Customer.objects.create(full_name="Pal", phone="96555550009")
    assert c.post(API + "retail/customer-groups", {"name_ar": "mine", "wholesale": True}).status_code == 403
    plain = c.post(API + "retail/customer-groups", {"name_ar": "neighbours"})
    assert plain.status_code == 201 and c.patch(API + f"customers/{pal.id}", {"group": plain.json()["id"]}).status_code == 200
    assert c.patch(API + f"retail/customer-groups/{plain.json()['id']}", {"wholesale": True}).status_code == 403
    trade, late, listed = (CustomerGroup.objects.create(name_ar=n, **kw) for n, kw in (("trade", {"wholesale": True}), ("late", {"payment_days": 90}), ("listed", {})))
    PriceList.objects.create(name="L", customer_group=listed)
    for g in (trade, late, listed):
        assert c.patch(API + f"customers/{pal.id}", {"group": g.id}).status_code == 403
        assert c.post(API + "customers", {"full_name": "New", "phone": "55550010", "group": g.id}).status_code == 403
        assert boss.patch(API + f"customers/{pal.id}", {"group": g.id}).status_code == 200
    assert c.patch(API + f"customers/{pal.id}", {"notes": "x", "group": listed.id}).status_code == 200       # it stays as it was
    r = do_import(c, "customers", [["Name", "Phone", "Group"], ["Friend", "55550011", "trade"], ["Other", "55550012", "neighbours"]])
    assert (Customer.objects.filter(full_name="Friend").exists(), Customer.objects.get(full_name="Other").group.name_ar) == (False, "neighbours"), r.json()


def test_a_file_is_no_way_around_the_price_permission(shop):
    t, owner, b = shop
    p = stocked(owner, b, name="A", price="10.000", sku="A1", min_price=D("9"), max_discount_percent=D("5"))
    c = as_("inventory_officer", t, b)
    for change in ({"sale_price": "1.000"}, {"open_price": True}, {"max_discount_percent": "100"}):
        assert c.patch(API + f"retail/products/{p.id}", change).status_code == 403
    assert c.patch(API + f"inventory/products/{p.id}", {"sale_price": "1.000"}).status_code == 403
    assert c.patch(API + f"inventory/products/{p.id}", {"name_en": "Milk"}).status_code == 200
    rows = [["SKU", "Name", "Sale price", "Minimum price"], ["A1", "A", "1.000", "0.500"]]
    do_import(c, "products", rows, update_existing=True)
    p.refresh_from_db()
    assert (p.sale_price, p.min_price, p.open_price) == (D("10.000"), D("9.000"), False)
    do_import(c, "products", [["SKU", "Name", "Sale price"], ["A1", "Fresh milk", "10.000"]], update_existing=True)
    p.refresh_from_db()
    assert p.name_ar == "Fresh milk"
    do_import(client_for(owner, t), "products", rows, update_existing=True, allow_repeat=True)
    p.refresh_from_db()
    assert p.sale_price == D("1.000")


def test_price_lists_stay_inside_the_managers_branches(shop):
    t, owner, b = shop
    other, pal = second_branch(t), Customer.objects.create(full_name="Secret Name", phone="96555550009")
    theirs, everyone = PriceList.objects.create(name="B2", branch=other), PriceList.objects.create(name="All", customer=pal)
    c = as_("branch_manager", t, b, "catalog.price.change")
    assert c.patch(API + f"retail/price-lists/{theirs.id}", {"priority": 5}).status_code == 404
    for r in (c.patch(API + f"retail/price-lists/{everyone.id}", {"priority": 5}), c.delete(API + f"retail/price-lists/{everyone.id}"), c.post(API + "retail/price-lists", {"name": "Mine"})):
        assert (r.status_code, r.json()["error"]["code"]) == (422, "price_list_own_branches")
    r = c.post(API + "retail/price-lists", {"name": "Mine", "branch": b.id})
    assert r.status_code == 201 and c.patch(API + f"retail/price-lists/{r.json()['id']}", {"priority": 3}).status_code == 200
    assert c.patch(API + f"retail/price-lists/{r.json()['id']}", {"branch": None}).status_code == 422
    seen = as_("inventory_officer", t, b).get(API + "retail/price-lists").json()
    assert "Secret Name" not in str(seen) and "B2" not in str(seen) and "Secret Name" in str(client_for(owner, t).get(API + "retail/price-lists").json())


def test_costs_are_for_those_who_order_or_see_profit(shop):
    t, owner, b = shop
    p = stocked(owner, b, name="A", price="10.000", purchase_price=D("2"))
    pl = PriceList.objects.create(name="M")
    PriceListItem.objects.create(price_list=pl, product=p, method="markup", value=D("25"))
    keeper, cashier = as_("inventory_officer", t, b), as_("cashier", t, b)
    assert "avg_cost" in keeper.get(API + f"retail/products/{p.id}").json() and "avg_cost" not in cashier.get(API + f"retail/products/{p.id}").json()
    for c, shown in ((keeper, True), (cashier, False)):
        rule = c.get(API + f"retail/prices/check?branch_id={b.id}&product_id={p.id}").json()["rule"]
        assert rule["method"] == "markup" and ("value" in rule) is shown
    m = Membership.objects.get(user__email="cashier@x.test")
    m.role.permissions = ["inventory.view"]
    m.role.save()
    for path in (f"history?product_id={p.id}", "orders", "returns", "rfqs", "performance"):
        assert cashier.get(API + "purchasing/" + path).status_code == 403, path


# ---------- money ----------
def test_what_a_gift_card_paid_never_becomes_cash(shop):
    t, owner, b = shop
    a, cheap = stocked(owner, b, name="A", price="8.000"), stocked(owner, b, name="B", price="3.000")
    _, card, secret = sell_card(t, owner, b)
    c = client_for(owner, t)

    def swap(inv, cart, leftover="cash", back="8.000"):
        return c.post(API + f"pos/invoices/{inv.id}/exchange", {"reason": "x", "leftover": leftover, "cart": {"branch_id": b.id, "lines": [cart], "payments": []},
                                                              "returns": [{"invoice_line_id": inv.lines.get().id, "amount": back, "restock_qty": "1"}]})
    inv = pay_with(t, owner, b, a, 1, ("gift", D("8.000"), secret))
    r = swap(inv, {"gift_card": {"amount": "8.000"}, "qty": "1"})
    assert r.json()["error"]["code"] == "gift_card_by_gift_card"
    new = Invoice.objects.get(id=swap(inv, {"product_id": a.id, "qty": "1"}).json()["id"])
    assert (new.payments.get().method, card.entries.order_by("-id").first().amount) == ("gift", D("-8.000"))
    third = Invoice.objects.get(id=swap(new, {"product_id": cheap.id, "qty": "1"}).json()["id"])       # 5.000 left over: back on the card
    r = c.post(API + f"pos/invoices/{third.id}/credit-notes", {"reason": "x", "lines": [{"invoice_line_id": third.lines.get().id, "amount": "3.000", "restock_qty": "1"}],
                                                             "refund": {"method": "cash", "amount": "3.000"}})
    assert r.status_code == 201, r.json()
    from apps.pos.services import gift_cards
    assert gift_cards.balance(card) == D("20.000") and not Payment.objects.filter(direction="out").exclude(method="gift").exists()
    # part cash, part card: the cash may come back as cash, no more
    mixed = pay_with(t, owner, b, a, 1, ("gift", D("6.000"), secret), ("cash", D("2.000")))
    new = Invoice.objects.get(id=swap(mixed, {"product_id": cheap.id, "qty": "1"}).json()["id"])
    out = dict(Payment.objects.filter(invoice=mixed, direction="out").values_list("method").annotate(s=__import__("django.db.models", fromlist=["Sum"]).Sum("amount")))
    assert out == {"gift": D("6.000"), "cash": D("2.000")} and new.payments.get().method == "gift"
    assert gift_cards.balance(card) == D("17.000") and not check_books(b.legal_entity)


def test_a_line_comes_back_once_in_a_return(shop):
    t, owner, b = shop
    p, q = stocked(owner, b, name="P", price="10.000"), stocked(owner, b, name="Q", price="10.000")
    inv = sell(t, owner, b, [{"product_id": p.id}, {"product_id": q.id}])
    x = {"invoice_line_id": inv.lines.first().id, "amount": "10.000", "restock_qty": "1"}
    r = client_for(owner, t).post(API + f"pos/invoices/{inv.id}/credit-notes", {"lines": [x, x], "reason": "r", "refund": {"method": "cash", "amount": "20.000"}})
    assert (r.status_code, r.json()["error"]["code"], level(p, b).qty) == (422, "return_line_twice", D("9"))


def test_shares_are_never_negative_and_always_add_up():
    for total, weights in (("0.150", ["0.150"] * 20), ("0.001", ["5"] * 7), ("10", ["1", "1", "1"]), ("2.999", ["0.001", "2.998", "0.500"]), ("-0.150", ["1"] * 20), ("5", ["0", "1", "0"])):
        parts, sign = allocate(D(total), [D(w) for w in weights]), 1 if D(total) > 0 else -1
        assert sum(parts) == D(total) and all(x * sign >= 0 for x in parts), parts
    assert all(x <= D("0.150") for x in allocate(D("2.900"), [D("0.150")] * 20))


def test_a_small_discount_on_many_small_lines(shop):
    t, owner, b = shop
    ps = [stocked(owner, b, cost="0.050", name=f"P{i}", price="0.150") for i in range(20)]
    Coupon.objects.create(code="FIVE", kind="percent", value=5, valid_from=business_date(), valid_to=business_date())
    inv = sell(t, owner, b, [{"product_id": p.id} for p in ps], coupon_code="FIVE")
    assert (inv.total, sum(x.discount for x in inv.lines.all())) == (D("2.850"), D("0.150")) and not check_books(b.legal_entity)


def test_goods_go_back_at_the_price_of_the_invoice(shop):
    t, owner, b = shop
    for billed in ("90", "115"):
        p = product(owner, name=billed)
        g = grn(owner, b, p, 10, "10.000")
        bill = purchasing.record_bill(receipt=g, supplier_ref=billed, amount=billed, user=owner, accept_difference=True, note="agreed")
        purchasing.pay_bill(bill=bill, amount=billed, reference="r", user=owner)
        docs = [payables.send_back(receipt=g, lines=[{"line_id": g.lines.get().id, "qty": q}], reason="bad", user=owner) for q in (3, 3, 4)]
        assert sum(d.total for d in docs) == D(billed) and docs[0].total == D(billed) * 3 / 10
        for d in docs:
            payables.refund(doc=d, amount=d.total, method="transfer", reference="r", user=owner)
    assert balance("AP_SUPPLIERS") == 0 and balance("INVENTORY_RETAIL") == 0 and not check_books(b.legal_entity)


def test_many_small_sales_do_not_drift_from_the_ledger(shop):
    t, owner, b = shop
    p = stocked(owner, b, 240, cost="0.0125", price="0.025")
    sold = [sell(t, owner, b, [{"product_id": p.id}]) for _ in range(9)]
    for inv in sold[:5]:
        sales.credit_note(inv, lines=[(inv.lines.get().id, D("0.025"), 1)], reason="r", refund=None, user=owner)
    lv = level(p, b)
    assert not check_books(b.legal_entity) and lv.value == balance("INVENTORY_RETAIL")
    assert -sum(StockMove.objects.filter(product=p, kind="sale").values_list("value", flat=True)) == D("0.112")      # not 9 × 0.013


def test_points_are_for_what_was_kept(shop):
    t, owner, b = shop
    LoyaltySettings.objects.update_or_create(defaults={"enabled": True, "points_per_kd": 1, "point_value": D("0.010")})
    cu = Customer.objects.create(full_name="c", phone="50000001")
    p = stocked(owner, b, 100, price="1.000")
    inv = sell(t, owner, b, [{"product_id": p.id, "qty": 50}], pay=D("0"), customer_id=cu.id)
    ln = inv.lines.get().id
    sales.credit_note(inv, lines=[(ln, D("40"), 40)], reason="r", refund=None, user=owner)
    sales.collect(inv, [sales.PaymentIn("cash", D("10"))], user=owner)
    assert PointsEntry.objects.get(invoice=inv, kind="earn").points == 10
    sales.credit_note(inv, lines=[(ln, D("4"), 4)], reason="r", refund=None, user=owner)
    assert sum(PointsEntry.objects.filter(invoice=inv).values_list("points", flat=True)) == 6


# ---------- stock ----------
def test_two_counts_book_a_shortage_once(shop):
    t, owner, b = shop
    p = stocked(owner, b, 10)
    both = [counts.start(branch=b, warehouse=None, scope="products", product_ids=[p.id], user=owner) for _ in range(2)]
    for c in both:
        counts.add(c, user=owner, product_id=p.id, qty=8)
        counts.submit(c, user=owner)
    sell(t, owner, b, [{"product_id": p.id}])
    for c in both:
        counts.approve(c, user=owner)
    assert level(p, b).qty == D("7") and not check_books(b.legal_entity)


def test_no_replacement_for_a_piece_that_was_refunded(shop):
    t, owner, b = shop
    p = product(owner, price="100", track_serial=True, warranty_months=12)
    grn(owner, b, p, 2, "60", serials=["A", "B"])
    inv = sell(t, owner, b, [{"product_id": p.id, "serials": ["A"]}])
    claim = warranty.open_claim(branch=b, serial=Serial.objects.get(serial="A"), problem="x", user=owner)
    sales.credit_note(inv, lines=[(inv.lines.get().id, D("100"), 1, ["A"])], reason="r", refund=sales.PaymentIn("cash", D("100")), user=owner)
    with pytest.raises(DomainError) as e:
        warranty.update_claim(claim, user=owner, status="done", outcome="replaced", replacement=Serial.objects.get(serial="B"))
    assert e.value.code == "serial_not_sold" and warranty.update_claim(claim, user=owner, status="done", outcome="rejected").status == "done"


def test_each_side_of_a_transfer_decides_about_its_own_stock(shop):
    t, owner, b = shop
    other, p = second_branch(t), stocked(owner, b, name="A", price="10.000")
    boss = client_for(owner, t)
    tid = boss.post(API + "stock/transfers", {"from_branch_id": b.id, "to_branch_id": other.id, "lines": [{"product_id": p.id, "qty": "5"}]}).json()["id"]
    there, here = as_("branch_manager", t, other, email="there@x.test"), as_("branch_manager", t, b, email="here@x.test")
    assert there.post(API + f"stock/transfers/{tid}/cancel", {"reason": "x"}).status_code == 403
    for who, step in ((here, "approve"), (boss, "send")):       # whoever sent it does not write off what is missing
        assert who.post(API + f"stock/transfers/{tid}/{step}", {}).status_code == 200
    line = StockTransfer.objects.get(id=tid).lines.get().id
    assert there.post(API + f"stock/transfers/{tid}/receive", {"lines": [{"line_id": line, "qty": "1"}]}).status_code == 200
    settle = {"reason": "gone", "lines": [{"line_id": line, "lost": "4"}]}
    assert there.post(API + f"stock/transfers/{tid}/settle", settle).status_code == 403
    assert here.post(API + f"stock/transfers/{tid}/settle", {"reason": "x", "lines": [{"line_id": line, "found": "4"}]}).status_code == 403
    r = here.post(API + f"stock/transfers/{tid}/settle", settle)
    assert r.status_code == 200, r.json()


def test_a_batch_is_held_back_by_someone_who_manages_every_place_it_is_in(shop):
    t, owner, b = shop
    other = second_branch(t)
    p = product(owner, track_batch=True)
    grn(owner, b, p, 5, batches=[{"number": "L1", "qty": D(5)}])
    c = as_("inventory_officer", t, b)
    batch = p.batches.get()
    assert c.patch(API + f"stock/batches/{batch.id}", {"status": "blocked", "reason": "x"}).status_code == 200
    grn(owner, other, p, 5, batches=[{"number": "L1", "qty": D(5)}])
    assert c.patch(API + f"stock/batches/{batch.id}", {"status": "active", "reason": "x"}).status_code == 403
    shelf = StockLocation.objects.create(branch=other, name="S")
    assert c.delete(API + f"stock/locations/{shelf.id}").status_code in (403, 422)


# ---------- receipts made offline ----------
def _offline(t, owner, b):
    sales.open_session(b, "0", owner)
    CashSession.objects.update(opened_at=timezone.now() - timedelta(hours=2))
    dev, c = offline.register_device(branch=b, name="T", user=owner), as_("cashier", t, b)

    def send(*sales_):
        items = []
        for seq, lines, total, more in sales_:
            pl = {"uuid": str(uuid.uuid4()), "seq": seq, "created_at": (timezone.now() - timedelta(minutes=5)).isoformat(), "lines": lines,
                  "payments": [{"method": "cash", "amount": total, "reference": ""}], "total": total, **more}
            items.append({"payload": pl, "signature": offline.sign(dev.secret, pl)})
        return c.post(API + "pos/offline/sync", {"device_id": dev.id, "sales": items}).json()["results"]
    return send


def test_offers_on_offline_receipts_are_checked(shop):
    t, owner, b = shop
    p, q = stocked(owner, b, name="A", price="10.000", min_price=D("9")), stocked(owner, b, name="B", price="1.000")
    good, wrong = offer("percent", "50", [q], branches=[b.id]), offer("percent", "50", [q], branches=[second_branch(t).id])
    all_ = offer("percent", "50", name="everything", outs=[q])
    send = _offline(t, owner, b)

    def line(product, price, *offers):
        return [{"product_id": product.id, "qty": "1", "unit_price": price, "offers": [{"id": o.id, "amount": a} for o, a in offers]}]
    flags = [r["flags"] for r in send((1, line(q, "1.000", (good, "0.500")), "0.500", {}),
                                      (2, line(q, "1.000", (wrong, "0.500")), "0.500", {}),                              # another branch's
                                      (3, line(p, "10.000", (good, "5.000")), "5.000", {}),                              # another product's
                                      (4, line(q, "1.000", (good, "0.500"), (good, "0.250")), "0.250", {}),              # twice
                                      (5, line(q, "1.000", (all_, "0.500")), "0.500", {}),                               # left out of it
                                      (6, line(p, "10.000", (all_, "5.000")), "5.000", {}))]                             # under the minimum price
    assert flags[0] == [] and all("offer_changed:0" in f for f in flags[1:]), flags


def test_a_receipt_the_books_refuse_does_not_stop_the_next(shop, monkeypatch):
    from django.db import IntegrityError
    t, owner, b = shop
    q = stocked(owner, b, name="B", price="1.000")
    send, real = _offline(t, owner, b), sales.checkout

    def checkout(data, **kw):
        if kw["offline"].ref.endswith("-1"):
            raise IntegrityError("no")
        return real(data, **kw)
    monkeypatch.setattr(sales, "checkout", checkout)
    one = [{"product_id": q.id, "qty": "1", "unit_price": "1.000"}]
    r = send((1, one, "1.000", {}), (2, one, "1.000", {}))
    assert [(x["status"], x["error"]) for x in r] == [("conflict", "offline_refused"), ("synced", "")]


# ---------- files ----------
def test_a_long_sheet_is_not_read_to_its_end(monkeypatch):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from openpyxl import Workbook
    from openpyxl.worksheet._read_only import ReadOnlyWorksheet

    from apps.core.services import tabular
    wb = Workbook()
    wb.active["A1"] = "Name"
    for i in range(2, 60):
        wb.active[f"A{i}"] = "x"
    wb.active["XFD30000"] = "x"
    f, real, seen = io.BytesIO(), ReadOnlyWorksheet.iter_rows, []
    wb.save(f)

    def rows(self, *a, **k):
        for r in real(self, *a, **k):
            seen.append(len(r))
            yield r
    monkeypatch.setattr(ReadOnlyWorksheet, "iter_rows", rows)
    with pytest.raises(DomainError) as e:
        tabular.read_table(SimpleUploadedFile("a.xlsx", f.getvalue()), max_rows=10)
    assert e.value.code == "import_too_many" and len(seen) == 12 and max(seen) <= tabular.MAX_COLS
    monkeypatch.setattr(tabular, "MAX_UNPACKED", 1000)
    with pytest.raises(DomainError):
        tabular.read_table(SimpleUploadedFile("a.xlsx", f.getvalue()), max_rows=100)
    assert len(tabular.read_table(SimpleUploadedFile("a.csv", b"Name\nA\n\nB\n\n\n"), max_rows=5)) == 4


# ---------- at the same moment ----------
def race(t, first, second, module, name, monkeypatch):
    """`first` stops for a moment just before `name`, holding what it has locked; `second` starts then."""
    go, out, orig = threading.Event(), {}, getattr(module, name)

    def slow(*a, **k):
        if threading.current_thread().name == "first" and not go.is_set():
            go.set()
            time.sleep(1.2)
        return orig(*a, **k)
    monkeypatch.setattr(module, name, slow)

    def run(who, fn):
        try:
            if who == "second":
                go.wait(10)
            with tenant_context(t.id):
                fn()
            out[who] = "ok"
        except Exception as e:  # noqa: BLE001
            out[who] = f"{type(e).__name__}: {e}"
        finally:
            connection.close()
    threads = [threading.Thread(target=run, args=x, name=x[0]) for x in (("first", first), ("second", second))]
    for x in threads:
        x.start()
    for x in threads:
        x.join()
    return out


def _cart(b, *ps):
    return sales.CheckoutIn(branch=b, lines=[sales.LineIn(product_id=p.id) for p in ps], payments=[sales.PaymentIn("cash", D("10") * len(ps))])


BOTH = {"first": "ok", "second": "ok"}


@pytest.mark.django_db(transaction=True)
def test_selling_while_a_count_is_approved(shop, monkeypatch):
    t, o, b = shop
    m = Membership.objects.get(user=o, tenant=t)
    sales.open_session(b, "0", o)
    p, q = stocked(o, b, 10, price="10"), stocked(o, b, 10, name="Q", price="10")
    c = counts.start(branch=b, warehouse=None, scope="products", product_ids=[p.id, q.id], user=o)
    for x in (p, q):
        counts.add(c, user=o, product_id=x.id, qty=9)
    counts.submit(c, user=o)
    assert race(t, lambda: sales.checkout(_cart(b, q, p), user=o, membership=m), lambda: counts.approve(c, user=o), ledger, "post_invoice", monkeypatch) == BOTH
    assert (level(p, b).qty, level(q, b).qty) == (D("8"), D("8")) and not check_books(b.legal_entity)


@pytest.mark.django_db(transaction=True)
def test_selling_while_something_is_exchanged(shop, monkeypatch):
    t, o, b = shop
    m = Membership.objects.get(user=o, tenant=t)
    sales.open_session(b, "0", o)
    p, q = stocked(o, b, 10, price="10"), stocked(o, b, 10, name="Q", price="10")
    inv = sales.checkout(_cart(b, p), user=o, membership=m)
    ln, new = inv.lines.get().id, sales.CheckoutIn(branch=b, lines=[sales.LineIn(product_id=q.id)])
    assert race(t, lambda: sales.checkout(_cart(b, q), user=o, membership=m),
                lambda: sales.exchange(inv, returns=[(ln, D("10"), 1)], data=new, reason="r", leftover="cash", user=o, membership=m), ledger, "post_invoice", monkeypatch) == BOTH
    assert (level(p, b).qty, level(q, b).qty) == (D("10"), D("8")) and not check_books(b.legal_entity)


@pytest.mark.django_db(transaction=True)
def test_paying_a_bill_while_its_goods_go_back(shop, monkeypatch):
    t, o, b = shop
    g = grn(o, b, product(o), 10, "10.000")
    bill = purchasing.record_bill(receipt=g, supplier_ref="B1", amount="100", user=o)
    back = {"receipt": g, "lines": [{"line_id": g.lines.get().id, "qty": 3}], "reason": "bad", "user": o}
    r = race(t, lambda: payables.send_back(**back), lambda: purchasing.pay_bill(bill=bill, amount="70", reference="r", user=o), payables, "_apply", monkeypatch)
    assert r == BOTH and purchasing.bill_balance(bill) == 0 and balance("AP_SUPPLIERS") == 0


def test_a_deadlock_is_tried_again_and_then_explained(db):
    from django.db import OperationalError

    from apps.core.errors import exception_handler
    from apps.core.services.infra import again_after_deadlock

    class Stopped(Exception):
        sqlstate = "40P01"

    def broken(n):
        def fn():
            fn.calls += 1
            if fn.calls <= n:
                raise OperationalError("deadlock detected") from Stopped()
            return "done"
        fn.calls = 0
        return fn
    from unittest import mock
    with mock.patch("apps.core.services.infra.connection") as conn:       # the test itself runs in a transaction
        conn.in_atomic_block = False
        assert again_after_deadlock(broken(2)) == "done"
        with pytest.raises(OperationalError) as e:
            again_after_deadlock(broken(3))
    r = exception_handler(e.value, {})
    assert (r.status_code, r.data["error"]["code"]) == (409, "busy_try_again")
    assert Product is not None
