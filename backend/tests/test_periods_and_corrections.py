"""Decisions 1 (deferred revenue), 5 (years), 6 (corrections through the document) and 8 (closing checklist).
The expected amounts are written by hand from the scenario, not taken from the code under test."""
from datetime import date, timedelta
from decimal import Decimal as D
from threading import Barrier, Thread

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.accounting.models import Account, FiscalPeriod, FiscalYear, JournalEntry, JournalLine, ReportVersion
from apps.accounting.services import closing, deferred, finance
from apps.accounting.services.integrity import check_books
from apps.accounting.services.ledger import close_period, create_fiscal_year, open_next_year
from apps.accounting.services.posting import Line, post_entry, resolve_role, reverse_entry
from apps.accounting.tasks import open_next_years
from apps.audit.models import AuditLog
from apps.core.errors import DomainError
from apps.pos.services import sales
from apps.tenancy.context import tenant_context

from .conftest import client_for
from .test_accounting_review_fixes import base_salon, clock, drawer, expense, package, salon  # noqa: F401
from .test_phase3_operations import checkout, open_drawer

pytestmark = pytest.mark.django_db
Y = timezone.localdate().year


def code_of(action):
    with pytest.raises(DomainError) as e:
        action()
    return e.value.code


def total(s, role):
    acc = resolve_role(s["entity"].id, role)
    return sum((x.debit - x.credit for x in JournalLine.objects.filter(account=acc)), D("0"))


def month(s, n, year=Y):
    return FiscalPeriod.objects.get(legal_entity=s["entity"], start_date=date(year, n, 1))


# ---------- years ----------
def test_a_year_cannot_be_closed_before_it_has_ended(salon, clock):  # noqa: F811
    s = salon
    with tenant_context(s["t"].id):
        fy = FiscalYear.objects.get()
        clock(Y, 6, 10, 12, 0)
        expense(s, "10", paid_from="bank")
        assert code_of(lambda: finance.close_year(fy, s["owner"])) == "year_not_ended"
        clock(Y, 12, 31, 23, 59)
        assert code_of(lambda: finance.close_year(fy, s["owner"])) == "year_not_ended"
        assert not JournalEntry.objects.filter(source_type="fiscal_year").exists() and not fy.periods.filter(status="closed").exists()
        clock(Y + 1, 1, 1, 0, 1)
        assert finance.close_year(fy, s["owner"]).entry_date == date(Y, 12, 31)


def test_the_next_year_is_opened_a_month_ahead_and_closes_nothing(salon, clock):  # noqa: F811
    s = salon
    clock(Y, 11, 30, 12, 0)
    open_next_years()
    with tenant_context(s["t"].id):
        assert FiscalYear.objects.count() == 1
    clock(Y, 12, 1, 0, 40)
    open_next_years()
    open_next_years()
    with tenant_context(s["t"].id):
        new = FiscalYear.objects.get(name=str(Y + 1))
        assert (new.start_date, new.end_date, new.periods.count()) == (date(Y + 1, 1, 1), date(Y + 1, 12, 31), 12)
        assert FiscalPeriod.objects.filter(status="open").count() == 24
        assert open_next_year(s["entity"]) is False


def test_the_database_refuses_overlapping_years_and_periods(salon):  # noqa: F811
    s = salon
    with tenant_context(s["t"].id):
        for make in (lambda: FiscalYear.objects.create(legal_entity=s["entity"], name="x", start_date=date(Y, 7, 1), end_date=date(Y + 1, 6, 30)),
                     lambda: FiscalPeriod.objects.create(legal_entity=s["entity"], fiscal_year=FiscalYear.objects.get(), number=13,
                                                         start_date=date(Y, 12, 31), end_date=date(Y + 1, 1, 31))):
            with pytest.raises(DatabaseError), transaction.atomic():
                make()


@pytest.mark.django_db(transaction=True)
def test_many_requests_open_the_new_year_once(salon):  # noqa: F811
    s, gate, errors = salon, Barrier(6), []

    def run():
        try:
            gate.wait()
            with tenant_context(s["t"].id):
                create_fiscal_year(s["entity"], Y + 1)
        except Exception as e:  # noqa: BLE001
            errors.append(e)
        finally:
            connection.close()
    threads = [Thread(target=run) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    with tenant_context(s["t"].id):
        assert errors == [] and FiscalYear.objects.count() == 2 and FiscalPeriod.objects.count() == 24


# ---------- corrections go through the document ----------
def test_entries_made_by_documents_are_not_reversed_from_the_journal(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id}], [{"method": "cash", "amount": "5.000"}])
    c = client_for(s["owner"], s["t"])
    with tenant_context(s["t"].id):
        manual = post_entry(legal_entity_id=s["entity"].id, entry_date=timezone.localdate(), user=s["owner"],
                            lines=[Line("RENT", debit="7"), Line("BANK", credit="7")])
        automatic = list(JournalEntry.objects.exclude(source_type="").values_list("id", "event_type"))
        assert {"invoice.issued", "payment.received"} <= {e for _, e in automatic}
    for i, (pk, _) in enumerate(automatic):
        r = c.post(f"/api/v1/accounting/journal-entries/{pk}/reverse", {"reason": "wrong"}, format="json", HTTP_IDEMPOTENCY_KEY=f"r{i}")
        assert r.json()["error"]["code"] == "je_reverse_source", r.content
    assert c.post(f"/api/v1/accounting/journal-entries/{manual.id}/reverse", {"reason": "wrong"}, format="json", HTTP_IDEMPOTENCY_KEY="m").status_code == 201
    with tenant_context(s["t"].id):
        assert check_books(s["entity"]) == []


def test_cancelling_an_expense_takes_back_everything_it_did_once(salon):  # noqa: F811
    s, today = salon, timezone.localdate()
    c = client_for(s["owner"], s["t"])
    with tenant_context(s["t"].id):
        e = expense(s, "450", paid_from="accrued")
        finance.pay_accrued(e, paid_on=today, reference="T1", user=s["owner"])
        assert (total(s, "RENT"), total(s, "BANK"), total(s, "ACCRUED_EXPENSES")) == (450, -450, 0)
    url = f"/api/v1/accounting/expenses/{e.id}/cancel"
    assert c.post(url, {"reason": "entered twice"}, format="json", HTTP_IDEMPOTENCY_KEY="1").status_code == 200
    assert c.post(url, {"reason": "entered twice"}, format="json", HTTP_IDEMPOTENCY_KEY="2").json()["error"]["code"] == "already_cancelled"
    assert [x["cancelled"] for x in c.get(f"/api/v1/accounting/expenses?legal_entity_id={s['entity'].id}").json()] == [True]
    with tenant_context(s["t"].id):
        assert (total(s, "RENT"), total(s, "BANK"), total(s, "ACCRUED_EXPENSES")) == (0, 0, 0)
        assert check_books(s["entity"]) == []


def test_a_cash_expense_is_not_cancelled_after_its_drawer_was_counted(salon):  # noqa: F811
    s = salon
    open_drawer(s)   # float 20
    with tenant_context(s["t"].id):
        e = expense(s, "5")
        sales.close_session(drawer(s), D("15"), s["owner"])
        assert code_of(lambda: finance.cancel_expense(e, reason="wrong", user=s["owner"])) == "expense_drawer_closed"
        assert total(s, "RENT") == 5


def test_a_cancelled_asset_leaves_no_cost_and_no_depreciation(salon, clock):  # noqa: F811
    s = salon
    clock(Y, 3, 20, 12, 0)
    with tenant_context(s["t"].id):
        add = lambda paid: finance.add_asset(entity=s["entity"], branch=None, name="كرسي", acquired_on=date(Y, 1, 10), cost="120", residual_value=0,  # noqa: E731
                                             life_months=12, paid_from=paid, reference="", user=s["owner"])
        kept, wrong = add("bank"), add("payable")
        for m in (1, 2):
            finance.run_depreciation(s["entity"], date(Y, m, 1), s["owner"])
        finance.cancel_asset(wrong, reason="entered twice", user=s["owner"])
        assert (total(s, "FIXED_ASSETS"), total(s, "ACCUMULATED_DEPRECIATION"), total(s, "DEPRECIATION_EXPENSE"), total(s, "AP_SUPPLIERS")) == (120, -20, 20, 0)
        assert finance.run_depreciation(s["entity"], date(Y, 3, 1), s["owner"]) == {"month": f"{Y}-03", "posted": 1, "already_posted": 0, "total": "10.000"}
        assert (finance.accumulated(kept, date(Y, 12, 31)), finance.accumulated(wrong, date(Y, 12, 31))) == (30, 0)
        assert check_books(s["entity"]) == []


def test_a_cancelled_settlement_puts_the_money_back_in_clearing(salon):  # noqa: F811
    s, today = salon, timezone.localdate()
    open_drawer(s)
    checkout(s, s["cashier"], [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id}], [{"method": "knet", "amount": "5.000", "reference": "K1"}])
    with tenant_context(s["t"].id):
        st = finance.settle_clearing(entity=s["entity"], channel="knet", settled_on=today, gross="5", fees="0.1", reference="A", user=s["owner"])
        assert (total(s, "KNET_CLEARING"), total(s, "BANK"), total(s, "PAYMENT_FEES")) == (0, D("4.9"), D("0.1"))
        finance.cancel_settlement(st, reason="wrong amount", user=s["owner"])
        assert (total(s, "KNET_CLEARING"), total(s, "BANK"), total(s, "PAYMENT_FEES")) == (5, 0, 0)
        assert finance.clearing_status(s["entity"])[0]["last_settlement"] is None


# ---------- closing a month ----------
def test_missing_depreciation_needs_a_reason_and_the_closing_is_frozen(salon, clock):  # noqa: F811
    s = salon
    clock(Y, 3, 1, 12, 0)
    c = client_for(s["owner"], s["t"])
    with tenant_context(s["t"].id):
        finance.add_asset(entity=s["entity"], branch=None, name="كرسي", acquired_on=date(Y, 1, 10), cost="120", residual_value=0, life_months=12,
                          paid_from="bank", reference="", user=s["owner"])
        feb = month(s, 2)
    found = c.get(f"/api/v1/accounting/periods/{feb.id}/checklist").json()
    assert [(f["code"], f["level"], f.get("items")) for f in found if f["level"] != "info"] == [("depreciation_missing", "reason", [f"{Y}-01", f"{Y}-02"])]
    r = c.post(f"/api/v1/accounting/periods/{feb.id}/close", {}, format="json")
    assert r.json()["error"]["code"] == "period_close_needs_reason"
    assert c.post(f"/api/v1/accounting/periods/{feb.id}/close", {"reason": "المحاسب هيسجله في مارس"}, format="json").json()["status"] == "closed"
    with tenant_context(s["t"].id):
        assert AuditLog.objects.get(action="period.closed").reason == "المحاسب هيسجله في مارس"
        rv = ReportVersion.objects.get(kind="period_close")
        assert rv.data["reason"] == rv.note and rv.data["checks"][0]["code"] == "depreciation_missing" and rv.data["trial_balance"]["balanced"] and finance.verify(rv)
        with pytest.raises(DatabaseError), transaction.atomic():
            ReportVersion.objects.filter(id=rv.id).update(note="x")
        for m in (1, 3):
            finance.run_depreciation(s["entity"], date(Y, m, 1), s["owner"])
        assert closing._missing_depreciation(s["entity"].id, date(Y, 3, 31)) == [f"{Y}-02"]


def test_nobody_can_close_over_a_document_without_its_entry(salon, clock, monkeypatch):  # noqa: F811
    s = salon
    clock(Y, 3, 5, 12, 0)
    from apps.accounting.services import integrity
    monkeypatch.setattr(integrity, "check_books", lambda e: [{"check": "invoice_without_entry", "documents": [7]}])
    with tenant_context(s["t"].id):
        assert code_of(lambda: close_period(month(s, 2), s["owner"], reason="I accept")) == "period_close_blocked"
        assert month(s, 2).status == "open" and not ReportVersion.objects.exists()


def test_every_finding_of_check_books_is_understood_by_the_checklist(salon, clock, monkeypatch):  # noqa: F811
    s = salon
    clock(Y, 3, 5, 12, 0)
    from apps.accounting.services import integrity
    monkeypatch.setattr(integrity, "check_books", lambda e: [{"check": "returned_more_than_sold", "documents": ["CN-1"]}])
    with tenant_context(s["t"].id):
        assert closing.checklist(month(s, 2))[0] == {"code": "returned_more_than_sold", "level": "reason", "count": 1, "items": ["CN-1"]}
        assert close_period(month(s, 2), s["owner"], reason="old return, explained").status == "closed"


def test_a_sale_made_offline_and_not_posted_blocks_its_month(salon, clock):  # noqa: F811
    from apps.pos.models import OfflineSale
    from apps.pos.services import offline
    s = salon
    clock(Y, 3, 5, 12, 0)
    with tenant_context(s["t"].id):
        dev = offline.register_device(branch=s["b"]["HAW"], name="till", user=s["owner"])
        sale = OfflineSale.objects.create(device=dev, uuid="6f1c1f0e-0000-4000-8000-000000000001", seq=1, created_at_client=timezone.now() - timedelta(days=7),
                                          payload={}, signature="x", status="conflict", error="stock_insufficient", cashier=s["cashier"])
        assert code_of(lambda: close_period(month(s, 2), s["owner"], reason="I accept")) == "period_close_blocked"
        OfflineSale.objects.filter(id=sale.id).update(status="review")
        assert code_of(lambda: close_period(month(s, 2), s["owner"])) == "period_close_needs_reason"
        assert close_period(month(s, 1), s["owner"]).status == "closed"   # before the sale: not concerned


# ---------- deferred revenue ----------
def test_deferred_revenue_moves_and_agrees_with_the_packages(salon, package, clock):  # noqa: F811
    """50.000 for 5 sessions in March; one session in March, two in April; expired in the end with 2 sessions unused."""
    s = salon
    clock(Y, 3, 10, 12, 0)
    pkg, redeem = package("50.000", 5)
    assert redeem(1, key="a").status_code == 201
    clock(Y, 4, 10, 12, 0)
    assert redeem(1, key="b").status_code == redeem(1, key="c").status_code == 201
    get = lambda a, b: client_for(s["owner"], s["t"]).get(f"/api/v1/accounting/deferred-revenue?legal_entity_id={s['entity'].id}&from={a}&to={b}").json()  # noqa: E731
    pick = lambda m: [m[k] for k in ("opening", "received", "earned", "refunded", "other", "closing", "documents", "difference", "expired")]  # noqa: E731
    march, april = get(f"{Y}-03-01", f"{Y}-03-31"), get(f"{Y}-04-01", f"{Y}-04-30")
    assert pick(march["packages"]) == ["0.000", "50.000", "10.000", "0.000", "0.000", "40.000", "40.000", "0.000", "0.000"]
    assert pick(april["packages"]) == ["40.000", "0.000", "20.000", "0.000", "0.000", "20.000", "20.000", "0.000", "0.000"]
    assert [(p["left"], p["owed"], p["expired"]) for p in april["open_packages"]] == [(2, "20.000", False)]
    clock(Y, 12, 20, 12, 0)   # expired: still owed, nothing goes to revenue by itself
    end = get(f"{Y}-12-01", f"{Y}-12-20")
    assert (end["packages"]["closing"], end["packages"]["expired"], end["packages"]["earned"]) == ("20.000", "20.000", "0.000")


def test_deferred_revenue_shows_a_difference_instead_of_hiding_it(salon, package):  # noqa: F811
    s, today = salon, timezone.localdate()
    package("50.000", 5)
    with tenant_context(s["t"].id):
        post_entry(legal_entity_id=s["entity"].id, entry_date=today, kind="auto", source_type="t", source_id="1", event_type="x",
                   lines=[Line("CONTRACT_LIABILITY_PACKAGES", debit="1"), Line("SERVICE_REVENUE", credit="1")])
        p = deferred.report(s["entity"], today, today)["packages"]
        assert (p["other"], p["closing"], p["documents"], p["difference"]) == ("-1.000", "49.000", "50.000", "-1.000")


def test_deposits_received_used_kept_and_refunded(salon):  # noqa: F811
    """Three deposits of 5.000: one still held, one kept after a no-show, one refunded."""
    from apps.booking.models import Appointment
    from apps.payments.models import OnlinePayment, OnlineRefund
    from apps.payments.services import deposits, refunds
    s, today = salon, timezone.localdate()
    with tenant_context(s["t"].id):
        ops = []
        for i in range(3):
            a = Appointment.objects.create(branch=s["b"]["HAW"], customer=s["cust"], starts_at=timezone.now() + timedelta(days=2, hours=i),
                                           ends_at=timezone.now() + timedelta(days=2, hours=i, minutes=30), deposit_amount=5, deposit_status="pending",
                                           business_date=today + timedelta(days=2))
            op = OnlinePayment.objects.create(reference=f"D{i}", purpose="deposit", appointment=a, amount=5)
            ops.append(deposits.apply_paid(op, D("5"), "KNET"))
        post_entry(legal_entity_id=s["entity"].id, entry_date=today, kind="auto", source_type="payments.deposit", source_id=f"{ops[1].id}:kept",
                   event_type="deposit.forfeited", lines=[Line("CUSTOMER_DEPOSITS", debit="5"), Line("OTHER_INCOME", credit="5")])
        refunds.apply_success(OnlineRefund.objects.create(online_payment=ops[2], amount=5, reason="x"))
        d = deferred.report(s["entity"], today, today)["deposits"]
        assert [d[k] for k in ("opening", "received", "used", "refunded", "kept", "other", "closing", "documents", "difference")] == [
            "0.000", "15.000", "0.000", "5.000", "5.000", "0.000", "5.000", "5.000", "0.000"]
        assert check_books(s["entity"]) == []
