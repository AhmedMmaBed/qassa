"""D-026: when a shift should be closed, a count made without knowing the figure, and the difference that waits for nobody."""
from datetime import datetime, time, timedelta
from threading import Barrier, Thread
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.accounting.models import JournalEntry
from apps.audit.models import AuditLog
from apps.core.dates import business_date
from apps.identity.models import User
from apps.pos.models import CashSession
from apps.pos.services import cards, shift_rules
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership
from tests.conftest import add_member, client_for
from tests.test_manager_card import code, till  # noqa: F401 -- fixture
from tests.test_retail_products import shop  # noqa: F401 -- fixture

API = "/api/v1/"


def rules(till, **on):  # noqa: F811
    r = client_for(till.owner, till.t).patch(f"{API}till-settings/{till.branch.id}", on, format="json")
    assert r.status_code == 200, r.content
    return r.json()["own"]


def reopened(till, amount="20"):  # noqa: F811
    """A shift that starts with a known amount and sells nothing."""
    held = till.c.get(f"{API}pos/drawer?branch_id={till.branch.id}").json()["held"]
    till.c.post(f"{API}pos/sessions/{till.session.id}/close", {"counted_cash": held or "0"}, format="json")
    r = till.c.post(API + "pos/sessions", {"branch_id": till.branch.id, "opening_float": amount, "float_source": "safe"}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


def close(c, s, amount, **h):
    return c.post(f"{API}pos/sessions/{s['id']}/close", {"counted_cash": amount}, format="json", **h)


def posted(till, s):  # noqa: F811
    with tenant_context(till.t.id):
        return JournalEntry.objects.filter(source_type="pos.cash_session", source_id=str(s["id"]), event_type="cash.variance").count()


def test_when_it_is_due():
    kw = ZoneInfo("Asia/Kuwait")
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=kw)  # noqa: E731
    due = shift_rules.due_at
    assert due(at(10, 9), time(22), "") is None
    assert due(at(10, 9), time(22), "8") == at(10, 17) and due(at(10, 20), time(22), "8") == at(11, 4)
    assert due(at(10, 9), time(22), "day") == at(10, 22)
    assert due(at(10, 17), time(2), "day") == at(11, 2)             # closes after midnight
    assert due(at(10, 22, 30), time(22), "day") == at(11, 22)       # opened after closing time


def test_off_means_as_before(till):  # noqa: F811
    s = reopened(till)
    assert s["expected_now"] == "20.000" and s["close_due_at"] is None
    r = close(till.c, s, "19.950").json()
    assert (r["variance"], r["variance_status"]) == ("-0.050", "pending") and posted(till, s) == 0


def test_the_reminder_is_a_time_and_stops_nothing(till):  # noqa: F811
    assert rules(till, till_shift_end="8") == {"till_shift_end": "8"}
    s = reopened(till)
    assert datetime.fromisoformat(s["close_due_at"]) - datetime.fromisoformat(s["opened_at"]) == timedelta(hours=8)
    assert close(till.c, s, "20").json()["close_due_at"] is None
    bad = client_for(till.owner, till.t).patch(f"{API}till-settings/{till.branch.id}", {"till_shift_end": "7"}, format="json")
    assert bad.status_code == 400


def test_the_count_is_made_without_the_figure(till):  # noqa: F811
    rules(till, till_blind_count=True)
    s = reopened(till)
    entity = till.branch.legal_entity_id
    row = lambda c: next(x for x in c.get(f"{API}pos/sessions?branch_id={till.branch.id}").json() if x["id"] == s["id"])  # noqa: E731
    drawer = lambda c: next(p["amount"] for p in c.get(f"{API}accounting/treasury?legal_entity_id={entity}").json()["places"] if p["kind"] == "drawer")  # noqa: E731
    report = f"{API}pos/sessions/{s['id']}/report"
    assert s["expected_now"] is None and row(till.c)["expected_now"] is None and drawer(till.c) is None
    assert till.c.get(f"{API}pos/drawer?branch_id={till.branch.id}").json()["held"] is None
    assert code(till.c.get(report)) == "count_first"
    move = till.c.post(API + "accounting/transfers", {"legal_entity_id": entity, "from_kind": "drawer", "from_branch_id": till.branch.id, "to_kind": "safe",
                                                       "to_branch_id": till.branch.id, "amount": "999"}, format="json", HTTP_IDEMPOTENCY_KEY="blind-move")
    assert code(move) == "transfer_not_enough" and "20.000" not in move.content.decode()
    owner = client_for(till.owner, till.t)
    assert row(owner)["expected_now"] == "20.000" and drawer(owner) == "20.000" and owner.get(report).status_code == 200
    r = close(till.c, s, "18").json()
    assert (r["expected_cash"], r["variance"], r["variance_status"]) == ("20.000", "-2.000", "pending")       # told once it is counted
    assert till.c.get(report).status_code == 200


def test_a_small_difference_waits_for_nobody(till):  # noqa: F811
    assert rules(till, till_variance_limit="1") == {"till_variance_limit": "1.000"}
    for counted, status, entries in (("19.500", "approved", 1), ("20.500", "approved", 1), ("18.999", "pending", 0), ("20.000", "none", 0)):
        s = reopened(till)
        r = close(till.c, s, counted).json()
        assert (r["variance_status"], r["variance_approved_by"], posted(till, s)) == (status, None, entries), counted
        till.session.id = s["id"]
    with tenant_context(till.t.id):
        assert AuditLog.objects.filter(action="cash.session.closed", data__within_limit=True).count() == 2
    for bad in ("-1", "101", "0.0001", "abc"):
        r = client_for(till.owner, till.t).patch(f"{API}till-settings/{till.branch.id}", {"till_variance_limit": bad}, format="json")
        assert r.status_code == 400, bad


def test_the_limit_is_for_the_whole_day_of_a_drawer(till, monkeypatch):  # noqa: F811
    rules(till, till_variance_limit="5")

    def short(by):
        s = reopened(till)
        r = close(till.c, s, str(20 - by)).json()
        till.session.id = s["id"]
        return r["variance_status"]
    assert [short(2), short(2), short(2), short(1), short(1)] == ["approved", "approved", "pending", "approved", "pending"]
    monkeypatch.setattr(shift_rules, "business_date", lambda at: business_date(at) + timedelta(days=1))       # the next day starts over
    assert short(5) == "approved"


def test_what_a_person_approved_is_not_counted(till):  # noqa: F811
    rules(till, till_variance_limit="1")
    s = reopened(till)
    assert close(till.c, s, "17").json()["variance_status"] == "pending"
    assert client_for(till.boss.user, till.t).post(f"{API}pos/sessions/{s['id']}/approve").status_code == 200
    till.session.id = s["id"]
    assert close(till.c, reopened(till), "19").json()["variance_status"] == "approved"


def test_who_reads_the_books_is_told(till):  # noqa: F811
    rules(till, till_blind_count=True)
    with tenant_context(till.t.id):
        for role, hidden in (("cashier", True), ("auditor", False), ("accountant", False), ("branch_manager", False)):
            add_member(till.t, f"{role}.told@shop.test", role, till.branch)
            m = Membership.objects.get(user__email=f"{role}.told@shop.test")
            assert shift_rules.hidden_from(m, till.branch.id) is hidden, role


def test_in_a_closed_month_a_person_decides(till, monkeypatch):  # noqa: F811
    rules(till, till_variance_limit="1")
    s = reopened(till)
    monkeypatch.setattr("apps.pos.services.late_cash.month_open", lambda *a: False)
    assert close(till.c, s, "19.900").json()["variance_status"] == "pending" and posted(till, s) == 0


def test_with_the_card_and_blind(till):  # noqa: F811
    rules(till, till_card=True, till_card_close=True, till_blind_count=True)
    s = {"id": till.session.id}
    assert code(close(till.c, s, "0")) == "card_needed"
    r = close(till.c, s, "0", HTTP_X_MANAGER_CARD=cards.code_of(till.boss))
    assert r.status_code == 200 and r.json()["expected_cash"] is not None


def test_who_may(till, company_b):  # noqa: F811
    path, s = f"{API}pos/sessions/{till.session.id}", {"id": till.session.id}
    assert close(client_for(till.owner, till.t), {"id": 0}, "0").status_code == 404
    assert close(APIClient(), s, "0").status_code in (401, 403) and APIClient().get(path + "/report").status_code in (401, 403)
    assert close(client_for(add_member(till.t, "prov@shop.test", "service_provider", till.branch), till.t), s, "0").status_code == 403
    other = client_for(User.objects.get(email="owner@gentle.test"), company_b[0])
    assert close(other, s, "0").status_code == 404
    with tenant_context(till.t.id):
        assert CashSession.objects.get(id=till.session.id).status == "open"
    # a cashier does not loosen the limit, nor does a manager of this branch alone
    one = client_for(add_member(till.t, "one@shop.test", "operations_manager", till.branch), till.t)
    set_ = lambda c: c.patch(f"{API}till-settings/{till.branch.id}", {"till_variance_limit": "50"}, format="json")  # noqa: E731
    assert set_(till.c).status_code == 403 and code(set_(one)) == "till_settings_company"
    assert code(one.patch(API + "salon-settings", {"till_variance_limit": "50"}, format="json")) == "till_settings_company"
    same = one.patch(API + "salon-settings", {"till_variance_limit": "0", "till_shift_end": "", "receipt_footer_en": "Hi"}, format="json")
    assert same.status_code == 200


@pytest.mark.django_db(transaction=True)
def test_closed_twice_at_once_is_posted_once(till):  # noqa: F811
    rules(till, till_variance_limit="5")
    s, gate, got = reopened(till), Barrier(2), []

    def press():
        try:
            c = client_for(till.owner, till.t)
            gate.wait()
            got.append(close(c, s, "19").status_code)
        finally:
            connection.close()
    both = [Thread(target=press) for _ in range(2)]
    [x.start() for x in both]
    [x.join() for x in both]
    assert sorted(got)[0] == 200 and sorted(got)[1] != 200 and posted(till, s) == 1
