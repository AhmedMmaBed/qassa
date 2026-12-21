"""R2 regression: refund concurrency is safe against REAL parallel PostgreSQL connections.

These tests use threads with independent DB connections and `transaction=True` so that
`select_for_update()` row locking is actually exercised (SQLite could not prove this). The guarantee:
the sum of non-failed refunds can never exceed the original payment, no matter how many requests race.
"""
import threading

import pytest
from django.db import connection

from apps.payments.models import OnlinePayment, OnlineRefund
from apps.payments.services import refunds
from apps.tenancy.context import tenant_context
from tests.test_klickpay import _paid_online_invoice, kpr  # noqa: F401
from tests.test_phase3_operations import salon  # noqa: F401


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


def _op_for(inv_id, tid):
    with tenant_context(tid):
        return OnlinePayment.objects.get(invoice_id=inv_id)


@pytest.mark.django_db(transaction=True)
def test_concurrent_full_refunds_reserve_only_once(salon, kpr):
    """Six threads each try to refund the full amount at once; exactly one may reserve it."""
    s = salon
    kpr.refund_code = "INSUFFICIENT_BALANCE"   # gateway leaves the refund 'pending' (no ledger posting), still reserved
    _p, _t, _sec, inv, _m = _paid_online_invoice(s, kpr)
    tid = s["t"].id
    op = _op_for(inv["id"], tid)
    amount = op.amount   # 15.000
    with tenant_context(tid):
        assert refunds.refundable(op) == amount

    N = 6
    barrier = threading.Barrier(N)
    results = {"ok": 0, "too_much": 0, "other": []}
    lock = threading.Lock()

    def worker():
        barrier.wait()  # align all threads so they contend on the row lock together
        try:
            with tenant_context(tid):
                refunds.request(op, amount, reason="race", user=None)
            with lock:
                results["ok"] += 1
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", None)
            with lock:
                if code == "refund_too_much":
                    results["too_much"] += 1
                else:
                    results["other"].append(repr(e))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert results["other"] == [], f"unexpected errors: {results['other']}"
    assert results["ok"] == 1, f"expected exactly one reservation, got {results['ok']}"
    assert results["too_much"] == N - 1
    # authoritative check straight from the DB: total non-failed refunds never exceed the payment
    op = _op_for(inv["id"], tid)
    with tenant_context(tid):
        done = sum((r.amount for r in OnlineRefund.objects.filter(online_payment=op)
                    .exclude(status=OnlineRefund.Status.FAILED)), start=type(amount)(0))
        assert done == amount
        assert refunds.refundable(op) == 0


@pytest.mark.django_db(transaction=True)
def test_concurrent_partial_refunds_never_exceed_total(salon, kpr):
    """Many partial refunds racing: their accepted sum must not exceed the payment."""
    s = salon
    kpr.refund_code = "INSUFFICIENT_BALANCE"
    _p, _t, _sec, inv, _m = _paid_online_invoice(s, kpr)
    tid = s["t"].id
    op = _op_for(inv["id"], tid)
    total = op.amount  # 15.000
    part = total / 4   # 3.750 each; 8 threads request 30.000 worth, only 4 can fit
    N = 8
    barrier = threading.Barrier(N)
    ok = []
    lock = threading.Lock()

    def worker(i):
        barrier.wait()
        try:
            with tenant_context(tid):
                r = refunds.request(op, part, reason=f"p{i}", user=None)
            with lock:
                ok.append(r.amount)
        except Exception as e:  # noqa: BLE001
            assert getattr(e, "code", None) == "refund_too_much", repr(e)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert sum(ok, start=type(total)(0)) <= total
    op = _op_for(inv["id"], tid)
    with tenant_context(tid):
        assert refunds.refundable(op) >= 0
        done = total - refunds.refundable(op)
        assert done <= total


@pytest.mark.django_db(transaction=True)
def test_idempotent_refund_request_returns_same_row(salon, kpr):
    """A retried request with the same Idempotency-Key reserves once, not twice."""
    s = salon
    kpr.refund_code = "INSUFFICIENT_BALANCE"
    _p, _t, _sec, inv, _m = _paid_online_invoice(s, kpr)
    tid = s["t"].id
    op = _op_for(inv["id"], tid)
    with tenant_context(tid):
        r1 = refunds.request(op, op.amount / 3, reason="x", user=None, idempotency_key="abc:1")
        r2 = refunds.request(op, op.amount / 3, reason="x", user=None, idempotency_key="abc:1")
        assert r1.id == r2.id
        assert OnlineRefund.objects.filter(online_payment=op).count() == 1
