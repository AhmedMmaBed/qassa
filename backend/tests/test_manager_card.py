"""D-019: the manager's card allows one thing at a cashier's till, and nothing changes while the switches are off."""
import json
from decimal import Decimal as D

import pytest
from django.contrib.auth.hashers import make_password
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.core.models import IdempotencyRecord
from apps.pos.models import CashSession, CreditNote
from apps.pos.services import cards
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership, SalonSettings
from tests.conftest import add_member, client_for
from tests.test_retail_products import product, sell, shop  # noqa: F401 -- fixture

API = "/api/v1/"


@pytest.fixture
def till(shop):  # noqa: F811
    cache.clear()
    t, owner, branch = shop
    p = product(owner, name="Tea", price="2.000", qty=20, branch=branch)
    inv = sell(t, owner, branch, [{"product_id": p.id, "qty": D(2)}])
    boss, cashier = add_member(t, "boss@shop.test", "branch_manager", branch), add_member(t, "c@shop.test", "cashier", branch)
    class Till:
        pass
    x = Till()
    x.t, x.branch, x.inv, x.owner = t, branch, inv, owner
    x.line = inv.lines.get().id
    x.boss, x.cashier = Membership.objects.get(user=boss, tenant=t), cashier
    x.c = client_for(cashier, t)
    x.session = CashSession.objects.get(status="open")
    return x


def turn(x, **on):
    with tenant_context(x.t.id):
        SalonSettings.objects.update_or_create(tenant_id=x.t.id, defaults=on)


def give_back(x, key="k1", amount="2.000", **headers):
    return x.c.post(f"{API}pos/invoices/{x.inv.id}/credit-notes", {"reason": "changed mind", "lines": [{"invoice_line_id": x.line, "amount": amount, "restock_qty": "1"}],
                    "refund": {"method": "cash", "amount": amount}}, format="json", HTTP_IDEMPOTENCY_KEY=key, **headers)


def code(r):
    return r.json()["error"]["code"]


def test_off_means_as_before(till):
    card = cards.code_of(till.boss)
    assert give_back(till, HTTP_X_MANAGER_CARD=card).status_code == 403
    assert till.c.post(API + "pos/voids", {"branch_id": till.branch.id, "kind": "line", "items": ["Tea"]}, format="json").status_code == 204
    assert till.c.post(f"{API}pos/sessions/{till.session.id}/close", {"counted_cash": "0"}, format="json").status_code == 200
    # the other switches do nothing without the card itself
    turn(till, till_card_void=True, till_card_close=True)
    assert till.c.post(API + "pos/voids", {"branch_id": till.branch.id, "kind": "line", "items": ["Tea"]}, format="json").status_code == 204


def test_a_return_with_the_card(till):
    turn(till, till_card=True)
    assert code(give_back(till)) == "card_needed"
    r = give_back(till, HTTP_X_MANAGER_CARD=cards.code_of(till.boss))
    assert r.status_code == 201, r.content
    assert r.json()["credit_notes"][0]["approved_by_name"] == "boss"
    with tenant_context(till.t.id):
        cn = CreditNote.objects.get()
        assert (cn.issued_by_id, cn.approved_by_id) == (till.cashier.id, till.boss.user_id)
        log = AuditLog.objects.get(action="pos.card_approved")
        assert log.actor_id == till.boss.user_id and log.data["cashier"] == till.cashier.id and log.data["amount"] == "2.000"
        # the number is nowhere in what is kept
        kept = json.dumps([list(AuditLog.objects.values_list("data", flat=True)), list(IdempotencyRecord.objects.values_list("response_body", flat=True))], default=str)
    assert cards.code_of(till.boss) not in kept


def test_a_refused_return_is_not_written_down_as_approved(till):
    turn(till, till_card=True)
    assert give_back(till, amount="99.000", HTTP_X_MANAGER_CARD=cards.code_of(till.boss)).status_code == 422
    with tenant_context(till.t.id):
        assert not AuditLog.objects.filter(action="pos.card_approved").exists() and not CreditNote.objects.exists()


def test_cards_that_are_not_good(till):
    turn(till, till_card=True)
    old = cards.code_of(till.boss)
    owner = client_for(till.owner, till.t)
    wrong = old[:-1] + str((int(old[-1]) + 1) % 10)
    assert code(give_back(till, HTTP_X_MANAGER_CARD=wrong)) == "card_unknown"
    assert code(give_back(till, HTTP_X_MANAGER_CARD="٣" * 20)) == "card_unknown"
    assert owner.post(f"{API}manager-cards/{till.boss.id}/stop").json()["stopped"] is True
    assert code(give_back(till, HTTP_X_MANAGER_CARD=old)) == "card_stopped"
    new = owner.post(f"{API}manager-cards/{till.boss.id}/renew").json()["code"]            # lost: a new one, and the old one is dead
    assert new != old and code(give_back(till, HTTP_X_MANAGER_CARD=old)) == "card_unknown"
    with tenant_context(till.t.id):
        other = Branch.objects.create(tenant_id=till.t.id, legal_entity=till.branch.legal_entity, name_ar="آخر", name_en="Other", code="OTH")
    away = Membership.objects.get(user=add_member(till.t, "away@shop.test", "branch_manager", other), tenant=till.t)
    assert code(give_back(till, HTTP_X_MANAGER_CARD=cards.code_of(away))) == "approval_not_allowed"       # a manager of another branch
    mine = Membership.objects.get(user=till.cashier, tenant=till.t)
    assert code(give_back(till, HTTP_X_MANAGER_CARD=cards.code_of(mine))) == "card_stopped"               # a cashier has no card
    assert give_back(till, HTTP_X_MANAGER_CARD=new).status_code == 201


def test_guessing_is_stopped(till):
    turn(till, till_card=True)
    for i in range(10):
        assert code(give_back(till, HTTP_X_MANAGER_CARD=f"{till.boss.id:08d}{i:012d}")) == "card_unknown"
    assert code(give_back(till, HTTP_X_MANAGER_CARD=cards.code_of(till.boss))) == "card_locked"


def test_the_pin_as_well(till):
    turn(till, till_card=True, till_card_pin=True)
    card = {"HTTP_X_MANAGER_CARD": cards.code_of(till.boss)}
    assert code(give_back(till, **card)) == "card_no_pin"
    Membership.objects.filter(id=till.boss.id).update(pin_hash=make_password("4711"))
    assert code(give_back(till, **card)) == "card_pin_needed"
    assert code(give_back(till, HTTP_X_MANAGER_PIN="0000", **card)) == "card_pin_wrong"
    assert Membership.objects.get(id=till.boss.id).pin_failures == 1
    assert give_back(till, HTTP_X_MANAGER_PIN="4711", **card).status_code == 201


def test_items_leave_the_cart_only_with_the_card(till):
    turn(till, till_card=True, till_card_void=True, till_card_pin=True)
    body = {"branch_id": till.branch.id, "kind": "line", "items": ["Tea × 1"], "total": "2.000"}
    assert code(till.c.post(API + "pos/voids", body, format="json")) == "card_needed"
    with tenant_context(till.t.id):
        assert not AuditLog.objects.filter(action="pos.line_voided").exists()
    assert till.c.post(API + "pos/voids", body, format="json", HTTP_X_MANAGER_CARD=cards.code_of(till.boss)).status_code == 204     # no PIN for this one
    assert client_for(till.boss.user, till.t).post(API + "pos/voids", body, format="json").status_code == 204                       # the manager's own till


def test_the_shift_is_closed_by_the_manager(till):
    turn(till, till_card=True, till_card_close=True)
    url, body = f"{API}pos/sessions/{till.session.id}/close", {"counted_cash": "3.000"}
    assert code(till.c.post(url, body, format="json")) == "card_needed"
    assert till.c.post(url, body, format="json", HTTP_X_MANAGER_CARD=cards.code_of(till.boss)).status_code == 200
    with tenant_context(till.t.id):
        s = CashSession.objects.get(id=till.session.id)
    assert (s.closed_by_id, s.close_approved_by_id, s.variance_status) == (till.cashier.id, till.boss.user_id, "pending")
    assert till.c.get(f"{API}pos/sessions/{s.id}/report").json()["approved_by"] == "boss@shop.test"


def test_who_prints_cards(till):
    owner = client_for(till.owner, till.t)
    rows = owner.get(API + "manager-cards").json()
    assert till.boss.id in [r["id"] for r in rows] and all("code" not in r for r in rows)
    assert owner.post(f"{API}manager-cards/{till.boss.id}/print").json()["code"] == cards.code_of(till.boss)
    for who in (till.c, client_for(till.boss.user, till.t)):
        assert who.get(API + "manager-cards").status_code == 403
        assert who.post(f"{API}manager-cards/{till.boss.id}/print").status_code == 403
    mine = Membership.objects.get(user=till.cashier, tenant=till.t)
    assert code(owner.post(f"{API}manager-cards/{mine.id}/print")) == "card_not_for_member"
    till.boss.user.mfa_required = True
    till.boss.user.save()
    assert code(owner.post(f"{API}manager-cards/{till.boss.id}/print")) == "card_not_for_member"


def test_nobody_takes_a_card_that_reaches_further(till):
    with tenant_context(till.t.id):
        other = Branch.objects.create(tenant_id=till.t.id, legal_entity=till.branch.legal_entity, name_ar="آخر", name_en="Other", code="OTH")
    owner_card = Membership.objects.get(user=till.owner, tenant=till.t)
    far = Membership.objects.get(user=add_member(till.t, "far@shop.test", "branch_manager", other), tenant=till.t)
    ops = Membership.objects.get(user=add_member(till.t, "ops@shop.test", "branch_manager", till.branch), tenant=till.t)
    ops.extra_permissions = ["org.manage"]
    ops.save()
    c = client_for(ops.user, till.t)
    before = {m.id: m.card_version for m in Membership.objects.filter(tenant=till.t)}
    for act in ("print", "renew", "stop", "start"):
        for m, why in ((owner_card, "owner_only"), (far, "branch_not_yours")):
            r = c.post(f"{API}manager-cards/{m.id}/{act}")
            assert r.status_code == 422 and code(r) == why
    till.boss.all_branches = True
    till.boss.save()
    assert code(c.post(f"{API}manager-cards/{till.boss.id}/print")) == "branch_not_yours"
    assert {m.id: m.card_version for m in Membership.objects.filter(tenant=till.t)} == before
    locked = {r["id"]: r["locked"] for r in c.get(API + "manager-cards").json()}
    assert locked == {owner_card.id: True, far.id: True, till.boss.id: True, ops.id: False}
    owner = client_for(till.owner, till.t)
    assert all(owner.post(f"{API}manager-cards/{m.id}/print").status_code == 200 for m in (owner_card, far, till.boss))


def test_a_discount_with_the_card_needs_no_registered_till(till):
    with tenant_context(till.t.id):
        p = till.inv.lines.get().product_id
    body = {"cart": {"branch_id": till.branch.id, "lines": [{"product_id": p, "qty": "1", "override_price": "0.500"}], "payments": []}, "kind": "sale"}
    assert code(till.c.post(API + "pos/approvals", body, format="json", HTTP_X_MANAGER_CARD=cards.code_of(till.boss))) == "device_not_registered"
    turn(till, till_card=True)
    r = till.c.post(API + "pos/approvals", body, format="json", HTTP_X_MANAGER_CARD=cards.code_of(till.boss))
    assert r.status_code == 200 and r.json()["total"] == "0.500", r.content
    turn(till, till_card_pin=True)          # a photographed card must not sell for less
    card = {"HTTP_X_MANAGER_CARD": cards.code_of(till.boss)}
    Membership.objects.filter(id=till.boss.id).update(pin_hash=make_password("4711"))
    assert code(till.c.post(API + "pos/approvals", body, format="json", **card)) == "card_pin_needed"
    assert code(till.c.post(API + "pos/approvals", body, format="json", HTTP_X_MANAGER_PIN="0000", **card)) == "card_pin_wrong"
    assert till.c.post(API + "pos/approvals", body, format="json", HTTP_X_MANAGER_PIN="4711", **card).status_code == 200


def test_what_managers_allowed_is_listed(till, company_b):
    """Who allowed what, for whoever runs the company; only the branches they work in."""
    turn(till, till_card=True, till_card_void=True)
    card = cards.code_of(till.boss)
    assert give_back(till, HTTP_X_MANAGER_CARD=card).status_code == 201
    assert till.c.post(API + "pos/voids", {"branch_id": till.branch.id, "kind": "line", "items": ["Tea"], "total": "2.000"}, format="json",
                       HTTP_X_MANAGER_CARD=card).status_code == 204
    owner = client_for(till.owner, till.t)
    rows = owner.get(API + "manager-approvals").json()
    assert [(x["action"], x["by"], x["cashier"], x["invoice"], x["amount"], x["items"]) for x in rows] == [
        ("void", "boss", "c", "", "2.000", ["Tea"]), ("return", "boss", "c", till.inv.number, "2.000", [])]
    assert card not in json.dumps(rows)
    with tenant_context(till.t.id):
        other = Branch.objects.create(tenant_id=till.t.id, legal_entity=till.branch.legal_entity, name_ar="آخر", name_en="Other", code="OTH")
    assert owner.get(f"{API}manager-approvals?branch_id={other.id}").json() == []
    assert len(owner.get(f"{API}manager-approvals?branch_id={till.branch.id}").json()) == 2
    assert till.c.get(API + "manager-approvals").status_code == 403
    for who, n in ((add_member(till.t, "there@shop.test", "owner", other), 0), (add_member(till.t, "here@shop.test", "owner", till.branch), 2)):    # runs one branch only
        Membership.objects.filter(user=who, tenant=till.t).update(all_branches=False)
        assert len(client_for(who, till.t).get(API + "manager-approvals").json()) == n
        assert client_for(who, till.t).get(f"{API}manager-approvals?branch_id={till.branch.id}").status_code == (200 if n else 403)
    stranger = client_for(Membership.objects.get(tenant=company_b[0], role__key="owner").user, company_b[0])
    assert stranger.get(API + "manager-approvals").json() == []
    assert code(stranger.get(f"{API}manager-approvals?branch_id={till.branch.id}")) == "branch_unknown"
    assert client_for(Membership.objects.get(tenant=company_b[0], role__key="owner").user, till.t).get(API + "manager-approvals").status_code == 403
    from rest_framework.test import APIClient
    assert APIClient().get(API + "manager-approvals").status_code in (401, 403)


def test_the_invoice_says_who_allowed_its_prices(till):
    """A price the cashier could not give alone: the invoice names the manager. An ordinary one names nobody."""
    turn(till, till_card=True)
    assert till.c.get(f"{API}pos/invoices/{till.inv.id}").json()["price_approved_by_name"] == ""
    with tenant_context(till.t.id):
        pid = till.inv.lines.get().product_id
    cart = {"branch_id": till.branch.id, "lines": [{"product_id": pid, "qty": "1", "override_price": "1.500"}]}
    ok = till.c.post(API + "pos/approvals", {"cart": cart, "kind": "sale"}, format="json", HTTP_X_MANAGER_CARD=cards.code_of(till.boss))
    assert ok.status_code == 200, ok.content
    r = till.c.post(API + "pos/checkout", {**cart, "approval": ok.json()["approval"], "payments": [{"method": "cash", "amount": "1.500"}]}, format="json", HTTP_IDEMPOTENCY_KEY="p1")
    assert r.status_code == 201, r.content
    assert r.json()["price_approved_by_name"] == "boss"
    row = client_for(till.owner, till.t).get(f"{API}manager-approvals?branch_id={till.branch.id}").json()[0]
    assert (row["action"], row["by"], row["cashier"], row["amount"]) == ("discount", "boss", "c", "1.500")
