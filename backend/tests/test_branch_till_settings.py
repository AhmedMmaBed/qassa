"""D-022: every branch may have till switches of its own; the server goes by the branch, not by what the screen says."""
from threading import Barrier, Thread

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.identity.models import User
from apps.pos.services import cards
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, BranchTillSettings, SalonSettings
from tests.conftest import add_member, client_for
from tests.test_manager_card import code, till  # noqa: F401 -- fixture
from tests.test_retail_products import shop  # noqa: F401 -- fixture

API = "/api/v1/"


@pytest.fixture
def two(company_a):
    t, _, branches = company_a
    a, b = list(branches.values())[:2]
    return t, client_for(User.objects.get(email="owner@mykids.test"), t), a, b


def here(c, b):
    return c.get(f"{API}salon-settings?branch_id={b.id}").json()


def put(c, b, **on):
    return c.patch(f"{API}till-settings/{b.id}", on, format="json")


def test_a_branch_follows_the_company_until_it_decides(two):
    t, owner, a, b = two
    owner.patch(API + "salon-settings", {"till_quick_cash": True}, format="json")
    assert here(owner, a)["till_quick_cash"] and here(owner, b)["till_quick_cash"]
    r = put(owner, a, till_quick_cash=False, till_card=True)
    assert r.status_code == 200 and r.json()["own"] == {"till_quick_cash": False, "till_card": True}
    assert (here(owner, a)["till_quick_cash"], here(owner, a)["till_card"]) == (False, True)
    assert (here(owner, b)["till_quick_cash"], here(owner, b)["till_card"]) == (True, False)
    assert owner.get(API + "salon-settings").json()["till_card"] is False            # the company's own did not move
    rows = {x["id"]: x["own"] for x in owner.get(API + "till-settings").json()["branches"]}
    assert rows[a.id] == {"till_quick_cash": False, "till_card": True} and rows[b.id] == {}
    with tenant_context(t.id):
        assert AuditLog.objects.filter(action="org.till_settings", data={"till_quick_cash": False, "till_card": True}).count() == 1
    assert put(owner, a, till_quick_cash=None).json()["own"] == {"till_card": True}   # as the company again
    assert here(owner, a)["till_quick_cash"] is True


def test_only_the_switches_and_only_yes_or_no(two):
    t, owner, a, _ = two
    assert put(owner, a, till_card="maybe").status_code == 400
    assert put(owner, a, tenant_id=99, knet_reference=False, own={"till_card": True}).json()["own"] == {}


def test_who_may(two, company_b):
    t, owner, a, b = two
    path = f"{API}till-settings/{a.id}"
    assert APIClient().get(API + "till-settings").status_code in (401, 403)
    assert APIClient().patch(path, {"till_card": True}, format="json").status_code in (401, 403)
    cashier = client_for(add_member(t, "c@mykids.test", "cashier", a), t)
    assert cashier.get(API + "till-settings").status_code == 403 and cashier.patch(path, {"till_card": True}, format="json").status_code == 403
    assert cashier.get(f"{API}salon-settings?branch_id={a.id}").status_code == 200
    assert cashier.get(f"{API}salon-settings?branch_id={b.id}").status_code == 403     # not their branch
    # manages one branch: sees it, and changes neither it nor the company
    one = client_for(add_member(t, "one@mykids.test", "operations_manager", a), t)
    assert [x["id"] for x in one.get(API + "till-settings").json()["branches"]] == [a.id]
    assert code(put(one, a, till_card=True)) == "till_settings_company"
    assert put(one, b, till_card=True).status_code == 403
    assert code(one.patch(API + "salon-settings", {"till_card": True}, format="json")) == "till_settings_company"
    assert one.patch(API + "salon-settings", {"receipt_footer_en": "Thanks", "till_card": False}, format="json").status_code == 200   # the receipt, with the switches as they are
    # the general manager
    gm = client_for(add_member(t, "gm@mykids.test", "operations_manager"), t)
    assert put(gm, a, till_card=True).status_code == 200
    # another company
    other = client_for(User.objects.get(email="owner@gentle.test"), company_b[0])
    assert code(put(other, a, till_card=False)) == "branch_unknown"
    assert code(other.get(f"{API}salon-settings?branch_id={a.id}")) == "branch_unknown"
    assert a.id not in [x["id"] for x in other.get(API + "till-settings").json()["branches"]]
    assert here(owner, a)["till_card"] is True


def test_the_card_goes_by_the_branch(till):  # noqa: F811
    boss = client_for(till.owner, till.t)
    void = lambda **h: till.c.post(API + "pos/voids", {"branch_id": till.branch.id, "kind": "line", "items": ["Tea"]}, format="json", **h)  # noqa: E731
    with tenant_context(till.t.id):
        other = Branch.objects.create(tenant=till.t, legal_entity=till.branch.legal_entity, name_ar="فرع", code="B2", business_type=till.branch.business_type)
    assert put(boss, other, till_card=True, till_card_void=True).status_code == 200
    assert void().status_code == 204                                                   # another branch's rule
    assert put(boss, till.branch, till_card=True, till_card_void=True).status_code == 200
    assert code(void()) == "card_needed"
    assert void(HTTP_X_MANAGER_CARD=cards.code_of(till.boss)).status_code == 204
    # on for the company, off here
    with tenant_context(till.t.id):
        SalonSettings.objects.update_or_create(tenant_id=till.t.id, defaults={"till_card": True, "till_card_void": True, "till_card_close": True})
    put(boss, till.branch, till_card=False, till_card_void=None)
    assert void().status_code == 204
    assert till.c.post(f"{API}pos/sessions/{till.session.id}/close", {"counted_cash": "0"}, format="json").status_code == 200
    # the list of cards for a branch: only those that work there
    names = lambda b: {x["id"] for x in boss.get(f"{API}manager-cards?branch_id={b.id}").json()}  # noqa: E731
    assert till.boss.id in names(till.branch) and till.boss.id not in names(other) and names(other)


@pytest.mark.django_db(transaction=True)
def test_two_switches_at_once_are_both_kept(two):
    t, _, a, _ = two
    user, gate, got = User.objects.get(email="owner@mykids.test"), Barrier(2), []

    def press(k):
        try:
            c = client_for(user, t)
            gate.wait()
            got.append(put(c, a, **{k: True}).status_code)
        finally:
            connection.close()
    both = [Thread(target=press, args=(k,)) for k in ("till_card", "till_quick_cash")]
    [x.start() for x in both]
    [x.join() for x in both]
    with tenant_context(t.id):
        assert got == [200, 200] and BranchTillSettings.objects.get(branch=a).own == {"till_card": True, "till_quick_cash": True}


def test_saving_one_setting_does_not_undo_another(two, monkeypatch):
    """The owner turns a switch on between the reading and the saving of someone else's receipt text."""
    t, owner, *_ = two
    owner.get(API + "salon-settings")
    save = SalonSettings.save

    def late(self, *a, **kw):
        SalonSettings.objects.filter(pk=self.pk).update(till_card=True)
        save(self, *a, **kw)
    monkeypatch.setattr(SalonSettings, "save", late)
    assert owner.patch(API + "salon-settings", {"receipt_footer_en": "Thanks"}, format="json").status_code == 200
    got = owner.get(API + "salon-settings").json()
    assert got["till_card"] is True and got["receipt_footer_en"] == "Thanks"
