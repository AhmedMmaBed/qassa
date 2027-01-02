"""Receipts sold without internet are taken in short turns (services/sync_turns.py): one company at a time, whoever waits goes first,
and a receipt that was not taken has no answer, so the device keeps it."""
import threading
import time
from contextlib import nullcontext

import pytest
from django.core.cache import cache
from django.db import connection

from apps.accounting.models import JournalEntry
from apps.accounting.services.finance import cancelled
from apps.core.slots import slot
from apps.pos.models import Invoice, OfflineSale, PosDevice
from apps.pos.services import sync_turns
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_offline import device, drawer, receipt, sync
from tests.test_phase3_operations import salon  # noqa: F401

pytestmark = pytest.mark.django_db


def items(s, dev, n):
    return [receipt(dev, i, [{"service_id": s["cut"].id, "unit_price": "5.000", "staff_id": s["staff"][0].id}], "5.000") for i in range(1, n + 1)]


def test_while_another_company_has_its_turn_nothing_is_taken_and_nothing_is_lost(salon):
    s = salon
    drawer(s)
    dev = device(s)
    sold = items(s, dev, 2)
    with slot(sync_turns.SLOT, 60) as got:
        assert got and sync(s, dev, *sold) == []
    with tenant_context(s["t"].id):
        assert not OfflineSale.objects.exists() and not Invoice.objects.exists() and PosDevice.objects.get().last_sync_at is None
    assert [x["status"] for x in sync(s, dev, *sold)] == ["synced"] * 2      # the same receipts, sent again
    with tenant_context(s["t"].id):
        assert Invoice.objects.count() == 2


def test_a_long_queue_is_taken_in_parts_in_order_and_each_receipt_once(salon, monkeypatch):
    s = salon
    drawer(s)
    dev = device(s)
    sold = items(s, dev, 3)
    monkeypatch.setattr(sync_turns, "TURN", 0)       # time for the receipt in hand only
    seen = []
    while sold:
        r = sync(s, dev, *sold)
        assert len(r) == 1
        seen.append(r[0]["seq"])
        sold = [x for x in sold if x["payload"]["uuid"] != r[0]["uuid"]]
    assert seen == [1, 2, 3]
    with tenant_context(s["t"].id):
        assert Invoice.objects.count() == 3


def test_the_place_is_free_again_after_a_turn_and_after_an_error():
    with pytest.raises(ZeroDivisionError), sync_turns.turn(1):
        raise ZeroDivisionError
    with sync_turns.turn(2) as more:
        assert more()


def test_whoever_just_had_a_turn_lets_the_one_waiting_go_first():
    with sync_turns.turn(1) as one:
        assert one()
        with sync_turns.turn(2) as two:
            assert not two()                          # waits
    with sync_turns.turn(1) as one:
        assert not one()                              # asks again at once: 2 is waiting
    pause_is_over()
    with sync_turns.turn(2) as two:
        assert two()
    with sync_turns.turn(1) as one:
        assert one()                                  # nobody waits any more


def pause_is_over():
    assert cache.get(sync_turns.SLOT) == "pause"
    cache.delete(sync_turns.SLOT)


def test_a_pause_follows_a_turn_only_while_somebody_waits():
    with sync_turns.turn(1):
        pass
    assert cache.get(sync_turns.SLOT) is None         # a till alone sends its whole queue without stopping
    with sync_turns.turn(1):
        with sync_turns.turn(2):
            pass
    with sync_turns.turn(3) as three:
        assert not three()                            # the tills sell meanwhile
    pause_is_over()
    with sync_turns.turn(3) as three:
        assert three()


def test_asking_again_and_again_does_not_push_out_the_one_waiting():
    with sync_turns.turn(1):
        with sync_turns.turn(2):
            pass
        for _ in range(5):
            with sync_turns.turn(1) as one:
                assert not one()
    assert cache.get(sync_turns.NEXT) == 2


def test_a_slot_that_ran_out_and_went_to_another_is_not_freed_by_the_first():
    with slot("x", 60):
        cache.set("x", "another", 60)
    assert cache.get("x") == "another"


def test_cancelled_documents_are_found_and_the_other_entries_are_not(salon):
    """The same documents as before, with and without the kind of event, and only this company's."""
    from apps.accounting.services.posting import Line, post_entry, reverse_entry
    from apps.core.dates import accounting_date
    s = salon
    with tenant_context(s["t"].id):
        entity = s["b"]["HAW"].legal_entity_id
        for doc in ("7", "8"):
            post_entry(legal_entity_id=entity, entry_date=accounting_date(), lines=[Line("BANK", debit=5), Line("CASH_DRAWER", credit=5)], user=s["manager"],
                       kind="auto", source_type="expense", source_id=doc, event_type="recorded")
        reverse_entry(JournalEntry.objects.get(source_id="7", source_type="expense"), on=accounting_date(), user=s["manager"], reason="wrong", by_source=True)
        assert cancelled("expense", "recorded") == cancelled("expense") == [7]
        assert cancelled("expense", "paid") == cancelled("asset") == []


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("turns", [True, False])
def test_five_tills_of_a_branch_come_back_at_once_while_a_sixth_sells(salon, monkeypatch, turns):
    """No two invoices share a number, none is missing, and each receipt is there once. With the turns off, the locks alone keep it so."""
    s = salon
    drawer(s)
    if not turns:
        monkeypatch.setattr(sync_turns, "turn", lambda tenant: nullcontext(lambda: True))
    devs = [device(s) for _ in range(5)]
    sold = {d["id"]: items(s, d, 4) for d in devs}
    wrong, gate = [], threading.Barrier(6)

    def till(d):
        left = list(sold[d["id"]])
        for _ in range(300):
            answered = {x["uuid"] for x in sync(s, d, *left)}
            left = [x for x in left if x["payload"]["uuid"] not in answered]
            if not left:
                return
            time.sleep(.02)
        wrong.append(f"{len(left)} receipts never taken")

    def live():
        c = client_for(s["cashier"], s["t"])
        for i in range(4):
            r = c.post("/api/v1/pos/checkout", {"branch_id": s["b"]["HAW"].id, "lines": [{"service_id": s["cut"].id, "staff_id": s["staff"][0].id, "qty": 1}],
                                                "payments": [{"method": "cash", "amount": "5.000"}]}, format="json", HTTP_IDEMPOTENCY_KEY=f"live-{i}")
            assert r.status_code == 201, r.content

    def run(work, *a):
        try:
            gate.wait(20)
            work(*a)
        except Exception as e:  # noqa: BLE001
            wrong.append(repr(e))
        finally:
            connection.close()
    threads = [threading.Thread(target=run, args=(till, d)) for d in devs] + [threading.Thread(target=run, args=(live,))]
    [x.start() for x in threads]
    [x.join() for x in threads]
    assert wrong == []
    for d in devs:
        sync(s, d, *sold[d["id"]])                    # everything once more: nothing new
    with tenant_context(s["t"].id):
        numbers = sorted(int(n.rsplit("-", 1)[1]) for n in Invoice.objects.values_list("number", flat=True))
        assert numbers == list(range(numbers[0], numbers[0] + 24))
        assert sorted(Invoice.objects.exclude(offline_ref="").values_list("offline_ref", flat=True)) == sorted(f"OFF-{d['id']}-{n}" for d in devs for n in range(1, 5))


def test_the_number_printed_offline_finds_the_invoice(salon):
    s = salon
    drawer(s)
    dev = device(s)
    done = sync(s, dev, *items(s, dev, 2))
    c = client_for(s["manager"], s["t"])
    find = lambda q: [x["number"] for x in c.get("/api/v1/pos/invoices", {"q": q}).json()]      # noqa: E731
    assert find(f"off-{dev['id']}-2") == [done[1]["invoice_number"]]
    assert find(f"OFF-{dev['id']}-3") == []
