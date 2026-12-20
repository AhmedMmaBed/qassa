"""Loyalty Rewards Engine — Phase 1 foundation: idempotent earn/redeem, reservations, reconciliation,
and real parallel-PostgreSQL concurrency (no double-earn / no overspend)."""
import threading

import pytest
from django.db import connection

from apps.customers.models import Customer
from apps.loyalty.models import LoyaltyLedger, LoyaltyMembership, LoyaltyProgram
from apps.loyalty.services import engine
from apps.tenancy.context import tenant_context
from tests.conftest import company_a  # noqa: F401


def _program(tid, rules=None):
    with tenant_context(tid):
        p = LoyaltyProgram.objects.create(kind=LoyaltyProgram.Kind.POINTS, name_ar="نقاط", slug="pts",
                                          rules=rules or {"points_per_kd": 10})
        return engine.publish(p)


def _member(tid, program, phone="96551110000"):
    with tenant_context(tid):
        c = Customer.objects.create(full_name="ع", phone=phone)
        return LoyaltyMembership.objects.create(program=program, customer=c)


@pytest.mark.django_db
def test_publish_snapshots_rules_and_bumps_version(company_a):
    tid = company_a[0].id
    p = _program(tid, {"points_per_kd": 10, "multiplier": 2})
    assert p.rule_version == 1 and p.status == "published"
    with tenant_context(tid):
        assert p.versions.count() == 1
        assert engine.points_for_amount(p, "5.000") == 100   # 5 * 10 * 2


@pytest.mark.django_db
def test_earn_is_idempotent(company_a):
    tid = company_a[0].id
    p = _program(tid)
    m = _member(tid, p)
    with tenant_context(tid):
        e1 = engine.earn(m, points=50, idempotency_key="inv-1")
        e2 = engine.earn(m, points=50, idempotency_key="inv-1")   # retry, same key
        assert e1.id == e2.id
        m.refresh_from_db()
        assert m.points_balance == 50
        assert LoyaltyLedger.objects.filter(membership=m).count() == 1


@pytest.mark.django_db
def test_redeem_cannot_exceed_balance(company_a):
    tid = company_a[0].id
    p = _program(tid)
    m = _member(tid, p)
    with tenant_context(tid):
        engine.earn(m, points=30, idempotency_key="e1")
        with pytest.raises(Exception) as ei:
            engine.redeem(m, points=50, idempotency_key="r1")
        assert getattr(ei.value, "code", "") == "loyalty_insufficient_balance"
        engine.redeem(m, points=20, idempotency_key="r2")
        m.refresh_from_db()
        assert m.points_balance == 10
        assert engine.reconcile(m)["ok"]


@pytest.mark.django_db
def test_reserve_and_release(company_a):
    tid = company_a[0].id
    p = _program(tid)
    m = _member(tid, p)
    with tenant_context(tid):
        engine.earn(m, points=100, idempotency_key="e1")
        engine.reserve(m, points=40, idempotency_key="res1")
        m.refresh_from_db()
        assert m.points_balance == 60 and m.reserved_points == 40
        assert engine.reconcile(m)["ok"]          # available (ledger sum) still matches cache
        engine.release(m, points=40)
        m.refresh_from_db()
        assert m.points_balance == 100 and m.reserved_points == 0
        assert engine.reconcile(m)["ok"]


@pytest.mark.django_db(transaction=True)
def test_concurrent_earn_same_key_applied_once(company_a):
    """Many terminals replay the same earn event concurrently: it must be applied exactly once."""
    tid = company_a[0].id
    p = _program(tid)
    m = _member(tid, p, phone="96551110001")
    N, barrier, errs = 6, threading.Barrier(6), []

    def worker():
        barrier.wait()
        try:
            with tenant_context(tid):
                engine.earn(LoyaltyMembership.objects.get(id=m.id), points=25, idempotency_key="sale-9")
        except Exception as e:  # noqa: BLE001
            errs.append(repr(e))
        finally:
            connection.close()

    ts = [threading.Thread(target=worker) for _ in range(N)]
    for t in ts: t.start()
    for t in ts: t.join(timeout=30)
    assert errs == []
    with tenant_context(tid):
        m.refresh_from_db()
        assert m.points_balance == 25                                   # applied once, not 6×
        assert LoyaltyLedger.objects.filter(membership=m, idempotency_key="sale-9").count() == 1
        assert engine.reconcile(m)["ok"]


@pytest.mark.django_db(transaction=True)
def test_concurrent_redeem_never_overspends(company_a):
    """8 terminals each try to redeem 30 of a 100 balance: at most 3 can succeed (90), never more."""
    tid = company_a[0].id
    p = _program(tid)
    m = _member(tid, p, phone="96551110002")
    with tenant_context(tid):
        engine.earn(m, points=100, idempotency_key="seed")
    N, barrier, ok, lock = 8, threading.Barrier(8), [], threading.Lock()

    def worker(i):
        barrier.wait()
        try:
            with tenant_context(tid):
                engine.redeem(LoyaltyMembership.objects.get(id=m.id), points=30, idempotency_key=f"r{i}")
            with lock: ok.append(i)
        except Exception as e:  # noqa: BLE001
            assert getattr(e, "code", "") == "loyalty_insufficient_balance", repr(e)
        finally:
            connection.close()

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(N)]
    for t in ts: t.start()
    for t in ts: t.join(timeout=30)
    with tenant_context(tid):
        m.refresh_from_db()
        assert len(ok) == 3 and m.points_balance == 10
        assert m.points_balance >= 0 and engine.reconcile(m)["ok"]
