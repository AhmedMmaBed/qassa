"""Receipts sold without internet are taken in short turns, one company at a time, so the other tills go on selling meanwhile.

A turn stores receipts for TURN seconds and leaves the rest without an answer. The devices already know that case: a receipt with
no answer stays on the device and is sent again, by itself, within half a minute. Nothing is refused and nothing is lost.
A company that has just had its turn lets the others go first, as long as somebody is waiting, and between two turns there is a pause as
long as the turn was: a long queue takes about half of one worker, not all of it."""
import time
from collections.abc import Callable
from contextlib import contextmanager

from django.core.cache import cache

from apps.core.slots import slot

TURN = 2             # seconds; the receipt in hand is always finished
REST = 10            # after its turn, a company waits this long if others are waiting
WAITING = 35         # a device asks again every 30 seconds: after this, the one that was waiting has gone
SLOT_SECONDS = 90    # more than a worker may live (gunicorn stops one at 60)
SLOT, NEXT = "offline-sync:slot", "offline-sync:waiting"


@contextmanager
def turn(tenant_id: int):
    """Yields a function that says whether there is time for one more receipt."""
    had = f"offline-sync:had:{tenant_id}"
    rests = cache.get(had) is not None
    if rests and cache.get(NEXT) not in (None, tenant_id):
        yield _never
        return
    with slot(SLOT, SLOT_SECONDS) as got:
        if not got:
            if not rests:
                cache.set(NEXT, tenant_id, WAITING)
            yield _never
            return
        if cache.get(NEXT) == tenant_id:
            cache.delete(NEXT)
        began = time.monotonic()
        cache.set(had, 1, SLOT_SECONDS)      # from the start: this company's other tills do not take the place of the one waiting
        try:
            yield _until(began + TURN)
        finally:
            cache.set(had, 1, REST)
    if cache.get(NEXT) is not None:
        cache.add(SLOT, "pause", max(1, round(time.monotonic() - began)))


def _never() -> bool:
    return False


def _until(ends: float) -> Callable[[], bool]:
    first = True

    def more() -> bool:
        nonlocal first
        if first:
            first = False
            return True
        return time.monotonic() < ends
    return more
