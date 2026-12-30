"""Offline cash sales that reach the server after their drawer was counted: the same money is never in the books twice,
and only a certain match is settled without a person. Expected figures are written by hand."""
import threading
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.accounting.models import FiscalPeriod, JournalEntry
from apps.accounting.services import closing
from apps.accounting.services.integrity import check_books
from apps.accounting.services.ledger import close_period, create_fiscal_year, reopen_period
from apps.pos.models import CashSession, Invoice, LateCash, OfflineSale, PosDevice, Register
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_offline import device as register
from tests.test_offline import drawer, receipt, sync
from tests.test_phase3_operations import balance, salon  # noqa: F401

pytestmark = pytest.mark.django_db
D = Decimal


def device(s):
    """A device registered an hour ago, like the drawer."""
    d = register(s)
    with tenant_context(s["t"].id):
        PosDevice.objects.filter(id=d["id"]).update(created_at=timezone.now() - timedelta(hours=1))
    return d


def who(s, name):
    return client_for(s[name], s["t"])


def cut(s, dev, seq, ago=10, method="cash", total="5.000"):
    return receipt(dev, seq, [{"service_id": s["cut"].id, "unit_price": total}], total, [{"method": method, "amount": total, "reference": "K1" if method == "knet" else ""}],
                   minutes_ago=ago)


def count(s, amount, approve=True):
    """Close the open drawer with this count; the manager approves the difference."""
    sid = who(s, "cashier").get("/api/v1/pos/sessions", {"branch_id": s["b"]["HAW"].id}).json()[0]["id"]
    r = who(s, "cashier").post(f"/api/v1/pos/sessions/{sid}/close", {"counted_cash": amount}, format="json")
    assert r.status_code == 200, r.content
    if approve and r.json()["variance_status"] == "pending":
        assert who(s, "manager").post(f"/api/v1/pos/sessions/{sid}/approve").status_code == 200
    return sid


def approve(s, sale_id, user="manager"):
    return who(s, user).post(f"/api/v1/pos/offline/sales/{sale_id}/approve-cash")


def books(s):
    with tenant_context(s["t"].id):
        return check_books(s["entity"])


def money_in_books(s):
    return balance(s, "CASH_DRAWER"), balance(s, "CASH_OVER_SHORT"), balance(s, "SERVICE_REVENUE")


@pytest.fixture
def base(salon):  # noqa: F811
    """What the drawer held before: its opening cash."""
    drawer(salon)
    with tenant_context(salon["t"].id):
        x = CashSession.objects.get()
        salon["float"] = x.opening_float
        create_fiscal_year(salon["entity"], timezone.localtime(x.opened_at).year)   # just after midnight on 1 January that is last year
    assert x.opening_status == "none" or who(salon, "manager").post(f"/api/v1/pos/sessions/{x.id}/approve-opening", {}, format="json").status_code == 200
    salon["dev"] = device(salon)
    salon["start"] = money_in_books(salon)
    return salon


def change(s):
    return tuple(a - b for a, b in zip(money_in_books(s), s["start"]))


def test_a_late_sale_takes_the_place_of_the_approved_overage(base):
    s = base
    sid = count(s, str(s["float"] + 5))
    assert change(s) == (D("5"), D("-5"), D("0"))
    item = cut(s, s["dev"], 1)
    r = sync(s, s["dev"], item)[0]
    assert (r["status"], r["flags"], r["late_cash"]["status"]) == ("synced", [], "matched")
    assert change(s) == (D("5"), D("0"), D("-5"))              # 5 counted, 5 earned, no overage
    assert sync(s, s["dev"], item)[0]["invoice_id"] == r["invoice_id"] and change(s) == (D("5"), D("0"), D("-5"))
    with tenant_context(s["t"].id):                            # the shift itself is as it was counted
        x = CashSession.objects.get(id=sid)
        assert (x.expected_cash, x.counted_cash, x.variance, x.variance_status) == (s["float"], s["float"] + 5, D("5"), "approved")
        assert Invoice.objects.count() == 1 and Invoice.objects.get().offline_at < x.closed_at
        e = JournalEntry.objects.get(source_type="pos.late_cash")
        assert e.entry_date == timezone.localtime(x.closed_at).date()
    rep = who(s, "cashier").get(f"/api/v1/pos/sessions/{sid}/report").json()
    assert (rep["drawer"]["received"], rep["late_cash"], rep["difference_left"], rep["late_cash_waiting"]) == ("0.000", "5.000", "0.000", False)
    assert books(s) == []


def test_the_overage_may_be_approved_after_the_sale_arrives(base):
    s = base
    sid = count(s, str(s["float"] + 5), approve=False)
    assert sync(s, s["dev"], cut(s, s["dev"], 1))[0]["late_cash"]["status"] == "matched"
    assert books(s) == []
    assert who(s, "manager").post(f"/api/v1/pos/sessions/{sid}/approve").status_code == 200
    assert change(s) == (D("5"), D("0"), D("-5")) and books(s) == []


def test_one_overage_is_used_once_and_a_part_of_it_stays(base):
    s = base
    count(s, str(s["float"] + 12))
    one, two, three = (sync(s, s["dev"], cut(s, s["dev"], n, ago=12 - n))[0] for n in (2, 1, 3))      # out of order
    assert [x["late_cash"]["status"] for x in (one, two, three)] == ["matched", "matched", "pending"]
    assert three["late_cash"]["covered"] == "2.000" and three["status"] == "review" and three["flags"] == ["drawer_closed_before_sync"]
    assert books(s) == []                                      # waiting is not a hidden difference
    assert approve(s, three["id"]).json()["status"] == "synced"
    assert change(s) == (D("12"), D("3"), D("-15"))            # 15 sold, 12 counted: 3 short
    assert approve(s, three["id"]).json()["error"]["code"] == "late_cash_not_waiting"
    assert change(s) == (D("12"), D("3"), D("-15")) and books(s) == []


def test_without_an_overage_a_second_person_decides_and_the_month_waits(base):
    s = base
    count(s, str(s["float"]))
    sale = sync(s, s["dev"], cut(s, s["dev"], 1))[0]
    assert sale["late_cash"]["status"] == "pending" and change(s) == (D("5"), D("0"), D("-5"))
    with tenant_context(s["t"].id):
        period = FiscalPeriod.objects.get(start_date__lte=timezone.localdate(), end_date__gte=timezone.localdate())
        assert ("late_cash_waiting", "block") in {(f["code"], f["level"]) for f in closing.checklist(period)}
    assert who(s, "manager").post(f"/api/v1/pos/offline/sales/{sale['id']}/acknowledge").json()["error"]["code"] == "late_cash_waiting"
    assert approve(s, sale["id"], "cashier").status_code == 403
    assert approve(s, sale["id"]).status_code == 200
    assert change(s) == (D("0"), D("5"), D("-5"))              # sold 5, nothing more in the drawer: short by 5


def test_who_ran_the_shift_does_not_approve_its_late_cash(base):
    s = base
    count(s, str(s["float"]))
    sale = sync(s, s["dev"], cut(s, s["dev"], 1), user=s["manager"])[0]
    assert approve(s, sale["id"]).json()["error"]["code"] == "variance_self_approval"
    assert approve(s, sale["id"], "owner").status_code == 200


def test_a_sale_between_shifts_is_kept_and_waits(base):
    """Another till closed the drawer while this one was still selling without internet: there was no way to post it before."""
    s = base
    count(s, str(s["float"] + 5))
    r = sync(s, s["dev"], cut(s, s["dev"], 1, ago=-1))[0]                 # a minute after the count
    assert r["invoice_id"] and r["late_cash"]["status"] == "pending"      # the overage was there before the sale


def test_a_device_without_its_counter_never_picks_a_drawer_by_guess(base):
    s = base
    count(s, str(s["float"] + 5))
    with tenant_context(s["t"].id):
        a, b = (Register.objects.create(branch=s["b"]["HAW"], name=n) for n in "AB")
        past = timezone.now() - timedelta(minutes=50)
        with patch("django.utils.timezone.now", return_value=past):
            for reg in (a, b):
                CashSession.objects.create(branch=s["b"]["HAW"], register=reg, opening_float=0, opened_by=s["cashier"])
        CashSession.objects.filter(register__isnull=False).update(status="closed", closed_by=s["cashier"], closed_at=timezone.now(),
                                                                  expected_cash=0, counted_cash=5, variance=5, variance_status="pending")
    assert sync(s, s["dev"], cut(s, s["dev"], 1))[0]["late_cash"]["status"] == "pending"
    with tenant_context(s["t"].id):
        PosDevice.objects.update(register=b)
    assert sync(s, s["dev"], cut(s, s["dev"], 2))[0]["late_cash"]["status"] == "matched"
    with tenant_context(s["t"].id):
        assert LateCash.objects.get(status="matched").session.register_id == b.id


def test_a_clock_set_back_is_not_trusted(base):
    """A sale of the next shift, dated into the counted one to be covered by its overage."""
    s = base
    count(s, str(s["float"] + 5))
    assert who(s, "cashier").post("/api/v1/pos/sessions", {"branch_id": s["b"]["HAW"].id, "opening_float": str(s["float"] + 5)}, format="json").status_code == 201
    assert sync(s, s["dev"], cut(s, s["dev"], 1, ago=0))[0]["late_cash"] is None
    back = sync(s, s["dev"], cut(s, s["dev"], 2, ago=10))[0]
    assert (back["status"], back["late_cash"]["status"]) == ("review", "pending")
    # the other way round: the backdated receipt is there first, and the honest number before it contradicts it
    dev = device(s)
    sync(s, dev, cut(s, dev, 5, ago=20))
    assert sync(s, dev, cut(s, dev, 4, ago=10))[0]["late_cash"]["status"] == "pending"
    new = register(s)                                              # registered now, "sold" before that
    assert sync(s, new, cut(s, new, 1, ago=10))[0]["late_cash"]["status"] == "pending"
    listed = who(s, "manager").get("/api/v1/pos/offline/sales?status=late_cash").json()
    assert len(listed) == 4 and all(x["late_cash"] for x in listed)


def test_card_sales_and_open_drawers_have_nothing_to_settle(base):
    s = base
    assert sync(s, s["dev"], cut(s, s["dev"], 1))[0]["late_cash"] is None
    count(s, str(s["float"] + 5))
    assert sync(s, s["dev"], cut(s, s["dev"], 2, method="knet"))[0]["late_cash"] is None


def test_a_closed_month_stays_closed(base):
    s = base
    count(s, str(s["float"] + 5))
    with tenant_context(s["t"].id):
        period = FiscalPeriod.objects.get(start_date__lte=timezone.localdate(), end_date__gte=timezone.localdate())
        close_period(period, s["owner"], reason="test")
    sale = sync(s, s["dev"], cut(s, s["dev"], 1))[0]
    assert (sale["status"], sale["error"], sale["late_cash"]) == ("conflict", "period_closed", None)
    with tenant_context(s["t"].id):
        reopen_period(FiscalPeriod.objects.get(id=period.id), s["owner"], "late sale")
    r = who(s, "manager").post(f"/api/v1/pos/offline/sales/{sale['id']}/retry").json()
    assert (r["status"], r["late_cash"]["status"]) == ("synced", "matched") and change(s) == (D("5"), D("0"), D("-5"))


def test_nothing_is_kept_when_the_entry_fails(base, monkeypatch):
    s = base
    count(s, str(s["float"] + 5))
    from apps.pos.services import late_cash
    real, item = late_cash.post_entry, cut(s, s["dev"], 1)

    def crash(**k):
        raise RuntimeError("power cut")
    monkeypatch.setattr(late_cash, "post_entry", crash)
    with pytest.raises(RuntimeError):
        sync(s, s["dev"], item)
    with tenant_context(s["t"].id):
        assert not Invoice.objects.exists() and not OfflineSale.objects.exists() and not LateCash.objects.exists()
    monkeypatch.setattr(late_cash, "post_entry", real)
    assert sync(s, s["dev"], item)[0]["late_cash"]["status"] == "matched" and change(s) == (D("5"), D("0"), D("-5"))


def test_the_database_keeps_a_settled_match(base):
    s = base
    count(s, str(s["float"] + 5))
    sync(s, s["dev"], cut(s, s["dev"], 1))
    with tenant_context(s["t"].id):
        for change_ in ({"amount": 1}, {"status": "pending"}, {"posted_on": "2020-01-01"}):
            with pytest.raises(DatabaseError), transaction.atomic():
                LateCash.objects.update(**change_)
        with pytest.raises(DatabaseError), transaction.atomic():
            LateCash.objects.all().delete()


@pytest.mark.django_db(transaction=True)
def test_two_devices_at_once_share_one_overage(base, monkeypatch):
    from contextlib import nullcontext

    from apps.pos.services import sync_turns
    monkeypatch.setattr(sync_turns, "turn", lambda tenant: nullcontext(lambda: True))    # both at once: the locks alone must keep this right, not the turns
    s = base
    count(s, str(s["float"] + 5))
    devs = [s["dev"], device(s)]
    out, items = [], [cut(s, d, 1) for d in devs]

    def send(d, i):
        try:
            out.append(sync(s, d, i)[0]["late_cash"]["status"])
        finally:
            connection.close()
    th = [threading.Thread(target=send, args=x) for x in zip(devs, items)]
    [t.start() for t in th]
    [t.join() for t in th]
    assert sorted(out) == ["matched", "pending"]
    assert change(s) == (D("10"), D("0"), D("-10"))
