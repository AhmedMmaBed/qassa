"""The history of a record: who may read it, what it says, and what it never says."""
import importlib
import json
import re
from decimal import Decimal as D
from pathlib import Path

import pytest
from django.apps import apps
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.audit.services import history
from apps.audit.services.log import record, verify_chain
from apps.identity.models import User
from apps.pos.models import Invoice
from apps.pos.services import cards
from apps.tenancy.models import Branch, Membership, Role
from tests.conftest import add_member, client_for
from tests.test_features import make_shop
from tests.test_manager_card import give_back, till, turn  # noqa: F401 -- fixture
from tests.test_retail_products import shop  # noqa: F401 -- fixture

API = "/api/v1/"


def url(inv, kind="invoice"):
    return f"{API}history/{kind}/{inv.id}"


def rows(who, x):
    r = client_for(who, x.t).get(url(x.inv))
    assert r.status_code == 200, r.content
    return r.json()["rows"]


def reader(t, email, branch=None, **change):
    """Someone who sees invoices and the log, and nothing more unless it is said."""
    u = add_member(t, email, "auditor", branch)
    Membership.objects.filter(user=u, tenant=t).update(**change)
    return u


def one(found, action):
    got = [x for x in found if x["action"] == action]
    assert len(got) == 1, [x["action"] for x in found]
    return got[0]


def said(row):
    return {d["field"]: d["value"] for d in row["details"]}


def test_who_may_read(till):  # noqa: F811
    assert APIClient().get(url(till.inv), HTTP_X_TENANT=str(till.t.id)).status_code in (401, 403)
    assert client_for(till.owner, till.t).get(url(till.inv)).status_code == 200
    assert till.c.get(url(till.inv)).status_code == 403                                    # a cashier sees the invoice, not the log
    log_only = reader(till.t, "log@shop.test", denied_permissions=["pos.invoices.view"])
    assert client_for(log_only, till.t).get(url(till.inv)).status_code == 403              # the log, not the invoice
    owner = client_for(till.owner, till.t)
    assert owner.get(url(till.inv, "salary")).status_code == 404
    assert owner.get(f"{API}history/invoice/{till.inv.id + 999}").status_code == 404
    for method in (owner.post, owner.put, owner.patch, owner.delete):
        assert method(url(till.inv)).status_code in (403, 405)


def test_another_company(till):  # noqa: F811
    t = make_shop("other@shop.test")
    stranger = User.objects.get(memberships__tenant=t, memberships__role__key="owner")
    assert client_for(till.owner, till.t).get(url(till.inv)).status_code == 200
    assert client_for(stranger, t).get(url(till.inv)).status_code == 404
    assert client_for(stranger, till.t).get(url(till.inv)).status_code == 403
    # a row another company wrote about the same number is not ours
    record("pos.invoice.collected", tenant_id=t.id, actor=stranger, object_type="Invoice", object_id=till.inv.id, data={"amount": "77.000"})
    assert "77.000" not in json.dumps(rows(till.owner, till))


def test_another_branch(till):  # noqa: F811
    b = till.branch
    far = Branch.objects.create(legal_entity=b.legal_entity, name_ar="فرع آخر", code="FAR", business_type=b.business_type)
    here, there = reader(till.t, "here@shop.test", b), reader(till.t, "there@shop.test", far)
    assert client_for(here, till.t).get(url(till.inv)).status_code == 200
    assert client_for(there, till.t).get(url(till.inv)).status_code == 403


def test_a_branch_manager_sees_their_own_branch_only(till):  # noqa: F811
    b = till.branch
    far = Branch.objects.create(legal_entity=b.legal_entity, name_ar="فرع آخر", code="FAR", business_type=b.business_type)
    here = add_member(till.t, "manager@shop.test", "branch_manager", b)
    there = add_member(till.t, "far.manager@shop.test", "branch_manager", far)
    assert one(rows(here, till), "pos.invoice.issued")
    assert client_for(there, till.t).get(url(till.inv)).status_code == 403


def test_branch_managers_from_before_get_it(till):  # noqa: F811
    move = importlib.import_module("apps.tenancy.migrations.0036_branch_manager_history")
    roles = Role.objects.filter(is_system=True)
    before = {}
    for role in roles:
        role.permissions = sorted(set(role.permissions) - {"audit.view"})
        role.save(update_fields=["permissions"])
        before[role.key] = role.permissions
    move.grant(apps, None)
    for role in roles.all():
        assert set(role.permissions) - set(before[role.key]) == ({"audit.view"} if role.key == "branch_manager" else set())


def test_an_invoice_with_its_return_and_approval(till):  # noqa: F811
    turn(till, till_card=True)
    assert give_back(till, HTTP_X_MANAGER_CARD=cards.code_of(till.boss)).status_code == 201
    got = rows(till.owner, till)
    assert [x["at"] for x in got] == sorted((x["at"] for x in got), reverse=True)
    sale = one(got, "pos.invoice.issued")
    assert said(sale) == {"total": "4.000", "paid": "4.000"} and sale["who"]["kind"] == "person" and not sale["from_record"]
    back = one(got, "pos.credit_note.issued")
    assert said(back) == {"total": "2.000", "refund": "2.000"} and back["reason"] == "changed mind" and back["who"]["name"] == "c"
    ok = one(got, "pos.card_approved")
    assert ok["who"]["name"] == "boss" and said(ok) == {"amount": "2.000", "cashier": "c"}
    assert verify_chain(till.t.id) == (True, None)


def test_only_what_is_allowed_leaves(till):  # noqa: F811
    record("pos.invoice.collected", tenant_id=till.t.id, actor=till.owner, obj=till.inv, ip="10.9.8.7", reason="typed elsewhere",
           data={"amount": "1.000", "expected": "55.555", "secret": "s3cret"})
    record("pos.something_new", tenant_id=till.t.id, actor=till.owner, obj=till.inv, data={"cost": "44.444"}, reason="inner")
    record("platform.note", tenant_id=till.t.id, actor=till.owner, obj=till.inv)
    got = rows(till.owner, till)
    assert said(one(got, "pos.invoice.collected")) == {"amount": "1.000"}
    unknown = one(got, "other")
    assert unknown["details"] == [] and unknown["reason"] == "" and unknown["who"]["name"]
    text = json.dumps(got)
    for hidden in ("55.555", "s3cret", "10.9.8.7", "44.444", "inner", "typed elsewhere", "something_new", "platform."):
        assert hidden not in text


def test_the_platform_is_named_as_the_platform(till):  # noqa: F811
    helper = User.objects.create_user("helper@platform.test", "Staff-Pass-2026!", full_name="Helper Person", is_platform_staff=True)
    record("pos.invoice.collected", tenant_id=till.t.id, actor=helper, obj=till.inv, data={"amount": "1.000"}, acting_as_support=True)
    record("payments.link_created", tenant_id=till.t.id, actor=helper, obj=till.inv)      # from a platform screen: not marked in the row
    record("pos.age_checked", tenant_id=till.t.id, obj=till.inv)
    got = rows(till.owner, till)
    assert one(got, "pos.invoice.collected")["who"] == one(got, "payments.link_created")["who"] == {"kind": "support", "name": ""}
    assert one(got, "pos.age_checked")["who"] == {"kind": "auto", "name": ""}
    assert "Helper" not in json.dumps(got)


def test_steps_that_are_not_in_the_log(till):  # noqa: F811
    """A record older than the log shows what it says itself, and says so."""
    boss = till.boss.user
    inv = Invoice.objects.create(legal_entity=till.inv.legal_entity, branch=till.branch, number="OLD-1", subtotal=D(5), discount_total=D(1), total=D(4),
                                 business_date=till.inv.business_date, issued_by=till.cashier, discount_approved_by=boss)
    got = client_for(till.owner, till.t).get(url(inv)).json()["rows"]
    assert {(x["action"], x["who"]["name"], x["from_record"], x["id"]) for x in got} == {
        ("pos.invoice.issued", "c", True, None), ("record.discount_approved", "boss", True, None)}


def test_the_platform_on_an_old_record(till):  # noqa: F811
    helper = User.objects.create_user("helper@platform.test", "Staff-Pass-2026!", full_name="Helper Person", is_platform_staff=True)
    inv = Invoice.objects.create(legal_entity=till.inv.legal_entity, branch=till.branch, number="OLD-2", subtotal=D(4), discount_total=D(0), total=D(4),
                                 business_date=till.inv.business_date, issued_by=helper)
    got = client_for(till.owner, till.t).get(url(inv)).json()["rows"]
    assert one(got, "pos.invoice.issued")["who"] == {"kind": "support", "name": ""}


def test_a_long_history_says_it_is_cut(till, monkeypatch):  # noqa: F811
    for n in range(4):
        record("pos.invoice.collected", tenant_id=till.t.id, actor=till.owner, obj=till.inv, data={"amount": f"{n + 1}.000"})
    monkeypatch.setattr(history, "LIMIT", 3)
    r = client_for(till.owner, till.t).get(url(till.inv)).json()
    assert r["more"] is True and [said(x)["amount"] for x in r["rows"]] == ["4.000", "3.000", "2.000"]      # nothing is made up for the rest


def test_reading_writes_nothing(till):  # noqa: F811
    before = AuditLog.objects.count()
    rows(till.owner, till)
    assert AuditLog.objects.count() == before


def test_every_action_and_field_has_words():
    root = Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n"
    for lang in ("ar", "en"):
        hist = json.loads((root / f"{lang}.json").read_text(encoding="utf-8"))["hist"]
        assert {a.replace(".", "_") for a in history.ACTIONS} | {"other"} == set(hist["a"]), lang
        assert {f for a in history.ACTIONS.values() for f in a.shown} == set(hist["f"]), lang


def test_every_action_shown_is_one_the_code_writes():
    source = "".join(f.read_text(encoding="utf-8") for f in (Path(__file__).resolve().parents[1] / "apps").rglob("*.py")
                     if "migrations" not in f.parts and f.name != "history.py")
    made = {"cash.late_sale.pending", "cash.late_sale.matched", "gift_card.blocked", "gift_card.reopened"}      # the last word is put in by the code
    for a in history.ACTIONS:
        assert a in made or a.startswith("record.") or re.search(rf'["\']{re.escape(a)}["\']', source), a
