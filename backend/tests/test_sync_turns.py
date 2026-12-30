"""Receipts sold without internet are taken in short turns (services/sync_turns.py): one company at a time, whoever waits goes first,
and a receipt that was not taken has no answer, so the device keeps it."""
import pytest
from django.core.cache import cache

from apps.accounting.models import JournalEntry
from apps.accounting.services.finance import cancelled
from apps.core.slots import slot
from apps.pos.models import Invoice, OfflineSale, PosDevice
from apps.pos.services import sync_turns
from apps.tenancy.context import tenant_context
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
