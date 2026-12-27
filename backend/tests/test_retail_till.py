"""Phase 3: registers, cash moves, X/Z, held carts, quotations, price overrides, PIN approval, store credit and exchanges."""
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction

from apps.accounting.models import Account, CashTransfer
from apps.accounting.services import treasury
from apps.accounting.services.finance import record_expense
from apps.accounting.services.integrity import check_books
from apps.audit.models import AuditLog
from apps.core.dates import accounting_date, business_date
from apps.core.errors import DomainError
from apps.customers.models import Customer
from apps.features.models import Feature, TenantFeature, TenantLimit
from apps.inventory.models import StockLevel
from apps.pos.models import (CashMovement, CashSession, CreditNote, HeldSale, Invoice, Payment, PosDevice, Quotation, Register, StoreCreditEntry)
from apps.pos.services import offline, sales, store_credit
from apps.pos.services.shift_report import shift_report
from apps.tenancy.context import set_register, tenant_context
from apps.tenancy.models import Membership
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_products import API, balance, product, sell
from tests.test_retail_products import client_for as _client_for
from tests.test_retail_products import shop as base_shop  # noqa: F401


@pytest.fixture
def shop(base_shop):  # noqa: F811
    """A shop that switched on everything this phase added (each is off until the owner turns it on)."""
    t, owner, branch = base_shop
    for f in ("retail_pos", "held_sales", "quotations", "exchanges", "store_credit", "registers"):
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    return t, owner, branch


def client_for(user, tenant):
    c = _client_for(user, tenant)
    send = c.post
    c.post = lambda path, data=None, **kw: send(path, data, **{"format": "json", "HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex, **kw})
    return c


@pytest.fixture(autouse=True)
def no_register():
    set_register(None)
    yield
    set_register(None)


def member(t, user):
    return Membership.objects.get(user=user, tenant=t)


def body(branch, lines, pay=None, **kw):
    return {"branch_id": branch.id, "lines": lines, "payments": [{"method": "cash", "amount": pay}] if pay else [], **kw}


# ---------- registers ----------
def test_two_registers_have_two_drawers_and_never_mix(shop):
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=20, branch=branch)
    c = client_for(owner, t)
    a, b = (c.post(API + "pos/registers", {"branch_id": branch.id, "name": n}).json()["id"] for n in ("كاشير 1", "كاشير 2"))
    for r in (a, b):
        assert c.post(API + "pos/sessions", {"branch_id": branch.id, "opening_float": "10"}, HTTP_X_REGISTER=str(r)).status_code == 201
    assert code(c.post(API + "pos/sessions", {"branch_id": branch.id, "opening_float": "1"}, HTTP_X_REGISTER=str(a))) == "session_already_open"
    lines = [{"product_id": p.id, "qty": "3"}]
    assert code(c.post(API + "pos/checkout", body(branch, lines, "3"))) == "register_required"      # two drawers, none chosen
    r = c.post(API + "pos/checkout", body(branch, lines, "3"), HTTP_X_REGISTER=str(b))
    assert r.status_code == 201, r.content
    sa, sb = CashSession.objects.get(register=a), CashSession.objects.get(register=b)
    assert (sales.expected_cash(sa), sales.expected_cash(sb)) == (D("10"), D("13"))
    assert code(c.post(API + "pos/checkout", body(branch, lines, "3"), HTTP_X_REGISTER="999999")) in {"register_unknown", "no_open_session"}
    set_register(a)
    acc = Account.objects.filter(type="expense", is_postable=True, is_control=False).first()
    record_expense(entity=branch.legal_entity, branch=branch, amount=D("2"), paid_from="cash", description="ماء", reference="", user=owner, account=acc, expense_date=accounting_date())
    assert sales.expected_cash(sa) == D("8") and sales.expected_cash(sb) == D("13")
    assert code(c.patch(API + f"pos/registers/{a}", {"is_active": False})) == "register_has_open_session"
    assert code(c.post(API + "pos/registers", {"branch_id": branch.id, "name": "كاشير 1"})) == "name_exists"


def test_branch_without_registers_works_as_before(shop):
    t, owner, branch = shop
    p = product(owner, price="1.000", qty=5, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id}])
    assert inv.cash_session.register_id is None
    with pytest.raises(IntegrityError), transaction.atomic():
        CashSession.objects.create(branch=branch, opening_float=0, opened_by=owner)


def test_register_limit_and_other_branch(shop):
    t, owner, branch = shop
    TenantLimit.objects.create(tenant=t, key="registers", value=1)
    c = client_for(owner, t)
    assert c.post(API + "pos/registers", {"branch_id": branch.id, "name": "1"}).status_code == 201
    assert code(c.post(API + "pos/registers", {"branch_id": branch.id, "name": "2"})) == "plan_limit_registers"


def test_offline_receipt_goes_to_its_tablets_drawer(shop):
    t, owner, branch = shop
    regs = [Register.objects.create(branch=branch, name=n) for n in "AB"]
    for r in regs:
        set_register(r.id)
        sales.open_session(branch, "0", owner)
    d = offline.register_device(branch=branch, name="tab", user=owner)
    assert d.register_id == regs[1].id
    set_register(None)
    from django.utils import timezone
    assert sales.session_at(branch.id, timezone.now(), d.register_id).register_id == regs[1].id
    assert offline._shift_open(branch)


# ---------- drawer and safe, X and Z ----------
def cash_differences(branch):
    """The product helper puts stock in without its entry, so only the cash checks are read here."""
    return [x for x in check_books(branch.legal_entity) if x["check"].startswith("CASH")]


def move(c, branch, frm, to, amount, HTTP_X_REGISTER=None, **kw):
    """frm and to: a register's id, 0 for the branch's single drawer, or another place."""
    side = lambda s, x: {f"{s}_kind": "drawer" if isinstance(x, int) else x, f"{s}_branch_id": None if x in ("bank", "owner") and x != 0 else branch.id,   # noqa: E731
                         f"{s}_register": x if isinstance(x, int) else None}
    return c.post(API + "accounting/transfers", {"legal_entity_id": branch.legal_entity_id, "amount": amount, **side("from", frm), **side("to", to), **kw},
                  **({"HTTP_X_REGISTER": HTTP_X_REGISTER} if HTTP_X_REGISTER else {}))


def test_cash_moves_and_z_number(shop):
    t, owner, branch = shop
    p = product(owner, price="50.000", qty=5, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id}])
    s = sales.open_session_for(branch.id)
    c = client_for(owner, t)
    r = move(c, branch, 0, "safe", "40", note="للخزنة")
    assert r.status_code == 201 and r.json()["status"] == "done" and sales.expected_cash(s) == D("10")
    assert balance("CASH_DRAWER") == D("10") and balance("CASH_SAFE") == D("40")       # the move has its own entry
    assert move(c, branch, "safe", 0, "5").status_code == 201 and sales.expected_cash(s) == D("15")
    assert code(move(c, branch, 0, "safe", "15.001")) == "transfer_not_enough"
    x = shift_report(s)
    assert x["kind"] == "X" and x["z_number"] is None and [(m["kind"], m["amount"]) for m in x["cash_movements"]] == [("drop", "40.000"), ("add", "5.000")]
    sales.close_session(s, D("15"), owner)
    s.refresh_from_db()
    assert (s.status, s.variance, s.z_number) == ("closed", D("0"), 1)
    assert shift_report(s)["kind"] == "Z"
    assert cash_differences(branch) == []


def test_moves_recorded_before_the_treasury_still_count(shop):
    """They had no entry: the drawer was short of them, the ledger was not."""
    t, owner, branch = shop
    p = product(owner, price="50.000", qty=5, branch=branch)
    sell(t, owner, branch, [{"product_id": p.id}])
    s = sales.open_session_for(branch.id)
    CashMovement.objects.create(session=s, kind="drop", amount=D("40"), user=owner)
    CashMovement.objects.create(session=s, kind="add", amount=D("5"), user=owner)
    assert sales.expected_cash(s) == D("15") and balance("CASH_DRAWER") == D("50") and cash_differences(branch) == []
    assert [m["kind"] for m in shift_report(s)["cash_movements"]] == ["drop", "add"]
    with pytest.raises(Exception, match="immutable"), transaction.atomic():
        CashMovement.objects.update(amount=1)


def test_each_register_is_its_own_drawer_in_the_treasury(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    a, b = (Register.objects.create(branch=branch, name=n).id for n in ("A", "B"))

    def start(reg, amount, source=""):
        return c.post(API + "pos/sessions", {"branch_id": branch.id, "opening_float": amount, "float_source": source}, HTTP_X_REGISTER=str(reg))
    sa, sb = (CashSession.objects.get(id=start(r, n, "owner").json()["id"]) for r, n in ((a, "20"), (b, "30")))
    ledger = balance("CASH_DRAWER")
    assert ledger == D("50")
    # between two drawers of one branch: the branch's cash stays as it was
    assert move(c, branch, a, b, "5").status_code == 201
    assert (sales.expected_cash(sa), sales.expected_cash(sb), balance("CASH_DRAWER")) == (D("15"), D("35"), ledger)
    assert code(move(c, branch, a, a, "1")) == "transfer_places_invalid"
    assert code(move(c, branch, a, "safe", "15.001")) == "transfer_not_enough"          # the other drawer's cash is not its own
    r = c.post(API + "accounting/transfers", {"legal_entity_id": branch.legal_entity_id, "amount": "1", "from_kind": "drawer", "from_branch_id": branch.id,
                                              "to_kind": "safe", "to_branch_id": branch.id})
    assert code(r) == "register_required"                                                # two open drawers and none named
    assert code(move(c, branch, 999999, "safe", "1")) == "register_unknown"
    # one closes: its count is remembered for it alone, and a move of the other does not touch it
    sales.close_session(sa, D("15"), owner)
    assert move(c, branch, b, "safe", "35").status_code == 201 and sales.expected_cash(sb) == 0
    assert (treasury.drawer_holds(branch.id, a), treasury.drawer_holds(branch.id, b), balance("CASH_DRAWER")) == (D("15"), D("0"), D("15"))
    assert c.get(API + "pos/drawer", {"branch_id": branch.id}, HTTP_X_REGISTER=str(a)).json()["held"] == "15.000"
    # taken from the closed drawer: missing at its next opening, not at the other's
    m = move(c, branch, a, "safe", "4").json()
    assert m["from_register"] == a and treasury.drawer_holds(branch.id, a) == D("11")
    again = start(a, "11")
    assert again.status_code == 201 and again.json()["opening_status"] == "none"
    places = c.get(API + "accounting/treasury", {"legal_entity_id": branch.legal_entity_id}).json()["places"]
    assert [(x["name"], x["amount"]) for x in places if x["kind"] == "drawer" and x["branch"] == branch.id] == [("A", "11.000"), ("B", "0.000")]
    assert cash_differences(branch) == []
    with pytest.raises(Exception, match="immutable|frozen|cannot"), transaction.atomic():
        CashTransfer.objects.filter(id=m["id"]).update(from_register=b)


def test_drawer_used_before_the_registers_keeps_its_cash(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    r = c.post(API + "pos/sessions", {"branch_id": branch.id, "opening_float": "20", "float_source": "owner"})
    s = CashSession.objects.get(id=r.json()["id"])
    sales.close_session(s, D("20"), owner)
    r = Register.objects.create(branch=branch, name="A")
    assert (treasury.drawer_holds(branch.id), treasury.drawer_holds(branch.id, r.id)) == (D("20"), D("0"))
    assert move(c, branch, 0, r.id, "20").status_code == 201
    assert (treasury.drawer_holds(branch.id), treasury.drawer_holds(branch.id, r.id), balance("CASH_DRAWER")) == (D("0"), D("20"), D("20"))
    assert cash_differences(branch) == []


# ---------- held carts ----------
def test_held_cart_comes_back_once(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    cart = {"lines": [{"product_id": 1, "qty": "2"}], "note": "x"}
    h = c.post(API + f"pos/held?branch_id={branch.id}", {"label": "أم محمد", "cart": cart, "total": "2"}, format="json")
    assert h.status_code == 201, h.content
    assert len(c.get(API + f"pos/held?branch_id={branch.id}").json()) == 1
    back = c.post(API + f"pos/held/{h.json()['id']}/resume")
    assert back.json()["cart"] == cart
    again = c.post(API + f"pos/held/{h.json()['id']}/resume")
    assert again.status_code == 409 and code(again) == "held_taken"
    assert c.post(API + f"pos/held?branch_id={branch.id}", {"cart": {"lines": []}}, format="json").status_code == 400
    assert HeldSale.objects.get().status == "resumed" and c.get(API + f"pos/held?branch_id={branch.id}").json() == []


# ---------- quotations ----------
def test_quotation_keeps_its_prices_until_its_date(shop):
    t, owner, branch = shop
    p = product(owner, price="2.000", qty=0, branch=branch)
    c = client_for(owner, t)
    q = c.post(API + "pos/quotations", body(branch, [{"product_id": p.id, "qty": "5", "discount": "1"}], valid_days=3, customer_name="شركة النور"), format="json")
    assert q.status_code == 201, q.content       # nothing in stock: still quoted
    q = q.json()
    assert (q["total"], q["subtotal"], q["number"][:3]) == ("9.000", "10.000", "QT-")
    p.sale_price = D("3.000")
    p.save()
    from apps.inventory.services import stock
    stock.receive(branch_id=branch.id, product_id=p.id, qty=D("10"), unit_cost=D("1"))
    sales.open_session(branch, "0", owner)
    assert c.post(API + "pos/quote", {"branch_id": branch.id, "quotation_id": q["id"]}, format="json").json()["total"] == "9.000"
    # what the client sends as lines is ignored
    sold = c.post(API + "pos/checkout", body(branch, [{"product_id": p.id, "qty": "1"}], "9", quotation_id=q["id"]), format="json")
    assert sold.status_code == 201, sold.content
    assert sold.json()["total"] == "9.000" and D(sold.json()["lines"][0]["qty"]) == 5
    row = Quotation.objects.get()
    assert row.status == "sold" and row.invoice_id == sold.json()["id"]
    assert code(c.post(API + "pos/checkout", body(branch, [], "9", quotation_id=q["id"]), format="json")) == "quotation_not_open"
    old = c.post(API + "pos/quotations", body(branch, [{"product_id": p.id}]), format="json").json()
    Quotation.objects.filter(id=old["id"]).update(valid_until=business_date() - timedelta(days=1))
    assert code(c.post(API + "pos/checkout", body(branch, [], "3", quotation_id=old["id"]), format="json")) == "quotation_expired"
    assert c.delete(API + f"pos/quotations/{old['id']}").json()["status"] == "cancelled"
    assert Invoice.objects.count() == 1


# ---------- price override and approval ----------
def cashier(t, branch):
    return add_member(t, "cashier@shop.test", "cashier", branch=branch)


def test_cashier_cannot_change_a_price_alone_but_a_manager_can_approve_by_pin(shop):
    from django.contrib.auth.hashers import make_password
    t, owner, branch = shop
    p = product(owner, price="2.000", qty=5, branch=branch)
    sales.open_session(branch, "0", owner)
    u = cashier(t, branch)
    u = getattr(u, "user", u)
    c = client_for(u, t)
    cart = body(branch, [{"product_id": p.id, "override_price": "1.500"}], "1.5")
    assert code(c.post(API + "pos/checkout", cart, format="json")) == "price_override_forbidden"
    Membership.objects.filter(user=owner).update(pin_hash=make_password("4821"))
    d = offline.register_device(branch=branch, name="till", user=owner)
    head = {"HTTP_X_DEVICE": f"{d.id}.{d.secret}"}
    boss = c.get(API + "pos/approvals", **head).json()
    assert [x["id"] for x in boss] == [member(t, owner).id]
    ask = {"membership_id": boss[0]["id"], "pin": "4821", "cart": cart}
    assert code(c.post(API + "pos/approvals", ask)) == "device_not_registered"
    assert code(c.post(API + "pos/approvals", {**ask, "pin": "0000"}, **head)) == "invalid_credentials"
    given = c.post(API + "pos/approvals", ask, **head).json()
    token = given["approval"]
    assert given["total"] == "1.500"
    # for this cart only: another quantity, price, discount or customer, or a quotation, needs its own
    line = cart["lines"][0]
    other = Customer.objects.create(full_name="x", phone="55512345")
    for changed in ({"lines": [{**line, "qty": "4"}]}, {"lines": [{**line, "override_price": "0.001"}]}, {"lines": [{**line, "discount": "1"}]},
                    {"lines": [line, line]}, {"customer_id": other.id}, {"coupon_code": "ABC"}):
        assert code(c.post(API + "pos/checkout", {**cart, **changed, "approval": token}, format="json")) == "approval_other_cart", changed
    assert code(c.post(API + "pos/quotations", {**cart, "approval": token}, format="json")) == "approval_other_cart"
    # a sale that fails gives the approval back
    unpaid = {**cart, "approval": token, "payments": [{"method": "knet", "amount": "1.5"}]}
    assert code(c.post(API + "pos/checkout", unpaid, format="json")) == "payment_reference_required"
    r = c.post(API + "pos/checkout", {**cart, "approval": token}, format="json")
    assert r.status_code == 201, r.content
    inv = Invoice.objects.get(id=r.json()["id"])
    assert (inv.total, inv.discount_approved_by, inv.issued_by) == (D("1.500"), owner, u)
    assert inv.lines.get().price_rule == {"rule": "override", "normal": "2.000"}
    assert code(c.post(API + "pos/checkout", {**cart, "approval": token}, format="json")) == "approval_expired"      # once only
    assert code(c.post(API + "pos/checkout", {**cart, "approval": "junk"}, format="json")) == "approval_expired"
    said = AuditLog.objects.get(action="pos.approved").data
    assert (said["total"], said["cashier"], said["prices"]) == ("1.500", u.id, [{"product": p.id, "price": "1.500"}])


def test_an_approval_is_for_the_total_the_manager_saw(shop):
    from apps.pos.services import approval
    t, owner, branch = shop
    p = product(owner, price="2.000", qty=9, branch=branch)
    q = product(owner, "other", price="3.000", qty=9, branch=branch)
    sales.open_session(branch, "0", owner)
    u = cashier(t, branch)
    u = getattr(u, "user", u)
    c = client_for(u, t)
    cart = body(branch, [{"product_id": p.id, "qty": "1", "override_price": "1.500"}, {"product_id": q.id, "qty": "1"}], "14.5")
    from apps.pos.api.views import CheckoutIn
    s = CheckoutIn(data=cart)
    s.is_valid(raise_exception=True)

    def note(kind):
        return approval.issue(member(t, owner), branch_id=branch.id, cashier_id=u.id, cart=s.validated_data, kind=kind, total="4.500")
    tok = note("sale")
    type(q).objects.filter(id=q.id).update(sale_price="13.000")
    assert code(c.post(API + "pos/checkout", {**cart, "expected_total": "14.500", "approval": tok}, format="json")) == "price_changed"
    type(q).objects.filter(id=q.id).update(sale_price="3.000")
    r = c.post(API + "pos/quotations", {**cart, "payments": [], "approval": note("quotation")}, format="json")
    assert r.status_code == 201 and r.json()["total"] == "4.500", r.content
    cart["payments"][0]["amount"] = "4.5"
    assert c.post(API + "pos/checkout", {**cart, "approval": tok}, format="json").status_code == 201


def test_a_cashier_moves_only_their_own_drawer_alone(shop):
    from apps.tenancy.models import SalonSettings
    t, owner, branch = shop
    SalonSettings.objects.update_or_create(tenant=t, defaults={"transfer_limit": "20"})
    a, b = (Register.objects.create(branch=branch, name=n).id for n in ("A", "B"))
    u = cashier(t, branch)
    u = getattr(u, "user", u)
    c, boss = client_for(u, t), client_for(owner, t)
    for who, reg in ((c, a), (boss, b)):
        assert who.post(API + "pos/sessions", {"branch_id": branch.id, "opening_float": "0"}, HTTP_X_REGISTER=str(reg)).status_code == 201
    assert move(boss, branch, "owner", a, "15").json()["status"] == "done" == move(boss, branch, "owner", b, "15").json()["status"]
    held = lambda: (treasury.drawer_holds(branch.id, a), treasury.drawer_holds(branch.id, b))   # noqa: E731
    for frm, to in ((a, b), (b, a), (b, "safe"), ("safe", b)):
        if frm == "safe":
            move(boss, branch, "owner", "safe", "5")
        r = move(c, branch, frm, to, "5", HTTP_X_REGISTER=str(b))
        assert r.status_code == 201 and r.json()["status"] == "pending", (frm, to, r.content)
        assert held() == (D("15"), D("15"))
        boss.post(API + f"accounting/transfers/{r.json()['id']}/cancel", {"reason": "test"})
    assert move(c, branch, a, "safe", "5").json()["status"] == "done" and held() == (D("10"), D("15"))      # their own, within the limit
    assert move(boss, branch, a, b, "5").json()["status"] == "done"                                      # who may approve is not held back


def test_gift_card_numbers_cannot_be_guessed_by_paying(shop):
    from django.core.cache import cache
    t, owner, branch = shop
    TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code="gift_cards"), defaults={"enabled": True})
    p = product(owner, price="2.000", qty=5, branch=branch)
    sales.open_session(branch, "0", owner)
    cache.clear()
    c = client_for(owner, t)

    def pay(n):
        return c.post(API + "pos/checkout", {**body(branch, [{"product_id": p.id}]), "payments": [{"method": "gift", "amount": "2", "reference": f"99990000{n:04d}"}]})
    assert {code(pay(n)) for n in range(10)} == {"gift_card_unknown"}
    assert {c.post(API + "gift-cards/check", {"code": f"88880000{n:04d}"}).status_code for n in range(5)} == {422}     # the same count
    assert pay(99).status_code == 429
    cache.clear()


def test_approval_is_for_one_cashier_and_branch(shop):
    from apps.pos.services import approval
    t, owner, branch = shop
    m = member(t, owner)
    cart = {"branch_id": branch.id, "lines": [{"product_id": 1, "qty": D("2.000"), "discount": "0"}]}
    tok = approval.issue(m, branch_id=branch.id, cashier_id=owner.id, cart=cart, kind="sale", total="2.000")
    ok = dict(cart={"branch_id": branch.id, "lines": [{"product_id": 1, "qty": "2", "discount": D("0.000")}]}, kind="sale", permission="pos.discount.override", tenant_id=t.id, branch_id=branch.id, cashier_id=owner.id)
    assert approval.read(tok, **ok)[0] == m
    for wrong in ({"cashier_id": owner.id + 1}, {"branch_id": branch.id + 1}, {"tenant_id": t.id + 1}, {"permission": "accounting.journal.post"}):
        with pytest.raises(DomainError):
            approval.read(tok, **{**ok, **wrong})
    Membership.objects.filter(id=m.id).update(is_active=False)
    with pytest.raises(DomainError) as e:
        approval.read(tok, **ok)
    assert e.value.code == "approval_not_allowed"


def test_offline_receipt_cannot_name_its_own_prices(shop):
    t, owner, branch = shop
    d = PosDevice.objects.create(branch=branch, name="x", secret="s", registered_by=owner)
    data = offline._checkout_in(d, {"lines": [{"product_id": 1, "fixed_price": "0.001", "override_price": "0.001"}],
                                    "payments": [{"method": "store", "amount": "1", "exchange": True}]})
    assert data.lines[0].fixed_price is None and data.lines[0].override_price is None and data.payments[0].exchange is False


# ---------- store credit and exchange ----------
def test_return_to_store_credit_then_spend_it(shop):
    t, owner, branch = shop
    p = product(owner, price="10.000", qty=9, branch=branch)
    cust = Customer.objects.create(full_name="Mona", phone="+96555550101")
    inv = sell(t, owner, branch, [{"product_id": p.id}], customer_id=cust.id)
    c = client_for(owner, t)
    r = c.post(API + f"pos/invoices/{inv.id}/credit-notes", {"reason": "مقاس", "lines": [{"invoice_line_id": inv.lines.get().id, "amount": "10", "restock_qty": "1"}],
                                                          "refund": {"method": "store", "amount": "10"}}, format="json")
    assert r.status_code == 201, r.content
    assert store_credit.balance(cust, branch.legal_entity_id) == D("10") and balance("CUSTOMER_WALLET") == D("-10")
    s = sales.open_session_for(branch.id)
    assert sales.expected_cash(s) == D("10")                      # no cash went out
    buy = {**body(branch, [{"product_id": p.id}]), "customer_id": cust.id, "payments": [{"method": "store", "amount": "10.001"}]}
    assert c.post(API + "pos/checkout", buy, format="json").status_code == 422
    buy["payments"] = [{"method": "store", "amount": "4"}, {"method": "cash", "amount": "6"}]
    assert c.post(API + "pos/checkout", buy, format="json").status_code == 201
    assert store_credit.balance(cust, branch.legal_entity_id) == D("6") == -balance("CUSTOMER_WALLET")
    assert c.get(API + f"customers/{cust.id}/store-credit?branch_id={branch.id}").json()["balance"] == "6.000"
    assert code(c.post(API + "pos/checkout", {**buy, "customer_id": None}, format="json")) == "store_credit_needs_customer"
    with pytest.raises(Exception, match="immutable"), transaction.atomic():
        StoreCreditEntry.objects.update(amount=100)


def _exchange(c, inv, branch, give_back, new_lines, pay=None, leftover="cash", restock="1"):
    return c.post(API + f"pos/invoices/{inv.id}/exchange", {"reason": "مقاس", "leftover": leftover, "cart": body(branch, new_lines, pay),
                  "returns": [{"invoice_line_id": inv.lines.first().id, "amount": give_back, "restock_qty": restock}]}, format="json")


def test_exchange_for_dearer_goods_takes_the_difference(shop):
    t, owner, branch = shop
    a, b = product(owner, "A", "5.000", qty=3, branch=branch), product(owner, "B", "8.000", qty=3, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": a.id}])
    c = client_for(owner, t)
    assert _exchange(c, inv, branch, "5", [{"product_id": b.id}], "2.999").status_code == 422      # a shortfall undoes the whole exchange
    assert CreditNote.objects.count() == 0 and StockLevel.objects.get(product=a).qty == 2
    r = _exchange(c, inv, branch, "5", [{"product_id": b.id}], "3")
    assert r.status_code == 201, r.content
    assert r.json()["total"] == "8.000" and sales.invoice_state(Invoice.objects.get(id=r.json()["id"]))["balance"] == 0
    assert (StockLevel.objects.get(product=a).qty, StockLevel.objects.get(product=b).qty) == (3, 2)
    assert balance("CUSTOMER_WALLET") == 0 and balance("AR_CUSTOMERS") == 0 and balance("CASH_DRAWER") == D("8")
    assert sales.expected_cash(sales.open_session_for(branch.id)) == D("8")
    assert sales.invoice_state(inv)["balance"] == 0


def test_exchange_for_cheaper_goods_gives_the_rest_back(shop):
    t, owner, branch = shop
    a, b = product(owner, "A", "5.000", qty=3, branch=branch), product(owner, "B", "2.000", qty=9, branch=branch)
    c = client_for(owner, t)
    inv = sell(t, owner, branch, [{"product_id": a.id}])
    assert _exchange(c, inv, branch, "5", [{"product_id": b.id}]).status_code == 201
    assert sales.expected_cash(sales.open_session_for(branch.id)) == D("2") == balance("CASH_DRAWER")
    assert code(_exchange(c, sell(t, owner, branch, [{"product_id": a.id}]), branch, "5", [{"product_id": b.id}], leftover="store")) == "store_credit_needs_customer"
    cust = Customer.objects.create(full_name="Ali", phone="+96555550102")
    inv = sell(t, owner, branch, [{"product_id": a.id}], customer_id=cust.id)
    assert _exchange(c, inv, branch, "5", [{"product_id": b.id}], leftover="store").status_code == 201
    assert store_credit.balance(cust, branch.legal_entity_id) == D("3") == -balance("CUSTOMER_WALLET")
    assert Payment.objects.filter(method="store").count() == 5


def test_exchange_leaves_out_what_is_on_its_way_back_online(shop):
    from apps.payments.models import OnlinePayment, OnlineRefund
    from apps.payments.services.refunds import one_at_a_time
    t, owner, branch = shop
    a, b = product(owner, "A", "5.000", qty=3, branch=branch), product(owner, "B", "1.000", qty=9, branch=branch)
    c = client_for(owner, t)
    inv = sell(t, owner, branch, [{"product_id": a.id, "qty": "2"}])
    sales.credit_note(inv, lines=[(inv.lines.get().id, D("5"), 1)], reason="r", refund=None, user=owner)
    paid = OnlinePayment.objects.create(reference="P1", invoice=inv, amount=D("10"), status="paid")
    refund = OnlineRefund.objects.create(online_payment=paid, amount=D("5"), status="pending", reason="r")
    with one_at_a_time(inv):                                  # a refund of this invoice is being sent right now
        assert code(_exchange(c, inv, branch, "5", [{"product_id": b.id}])) == "refund_in_progress"
    drawer = sales.expected_cash(sales.open_session_for(branch.id))
    assert _exchange(c, inv, branch, "5", [{"product_id": b.id}]).status_code == 201
    assert drawer - sales.expected_cash(sales.open_session_for(branch.id)) == D("4") == drawer - balance("CASH_DRAWER")
    assert sales.invoice_state(inv)["balance"] == -refund.amount      # what is left is exactly what is on its way


# ---------- off means off ----------
def test_features_off_refuse_and_notes_print(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    p = product(owner, price="1.000", qty=5, branch=branch)
    sales.open_session(branch, "0", owner)
    r = c.post(API + "pos/checkout", body(branch, [{"product_id": p.id}], "1", note="هدية"), format="json")
    assert r.json()["note"] == "هدية"
    for f in ("held_sales", "quotations", "exchanges", "registers", "retail_pos"):
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": False})
    for call in (c.get(API + f"pos/held?branch_id={branch.id}"), c.get(API + f"pos/quotations?branch_id={branch.id}"), c.get(API + f"pos/registers?branch_id={branch.id}"),
                 _exchange(c, Invoice.objects.get(), branch, "1", [{"product_id": p.id}]), c.get(API + "pos/approvals"),
                 c.post(API + "pos/checkout", body(branch, [{"product_id": p.id, "override_price": "0.5"}], "0.5"), format="json")):
        assert call.status_code == 403 and code(call) == "feature_disabled", call.content


def test_cart_voids_are_audited_and_companies_are_apart(shop):
    t, owner, branch = shop
    c = client_for(owner, t)
    assert c.post(API + "pos/voids", {"branch_id": branch.id, "kind": "line", "items": ["حليب × 2"], "total": "1"}, format="json").status_code == 204
    assert AuditLog.objects.filter(action="pos.line_voided").count() == 1
    from tests.test_features import make_shop
    t2 = make_shop(email="other@shop.test", name="Other")
    from apps.identity.models import User
    c2 = client_for(User.objects.get(email="other@shop.test"), t2)
    h = HeldSale.objects.create(branch=branch, cart={"lines": [1]}, created_by=owner)
    assert c2.post(API + f"pos/held/{h.id}/resume").status_code == 404
    assert c2.get(API + f"pos/held?branch_id={branch.id}").status_code == 422       # not their branch
    with tenant_context(t2.id), pytest.raises(IntegrityError), transaction.atomic():
        HeldSale.objects.create(branch=branch, cart={}, created_by=owner)
