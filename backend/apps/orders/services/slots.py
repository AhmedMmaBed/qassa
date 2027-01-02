"""The times a shop delivers in, and which of them still have room."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db.models import Count
from django.utils import timezone

from apps.core.errors import DomainError
from apps.orders.models import Order, Slot


@dataclass(frozen=True)
class Choice:
    day: date
    slot: Slot

    @property
    def value(self) -> str:
        return f"{self.day.isoformat()}_{self.slot.id}"


def used() -> bool:
    return Slot.objects.filter(is_active=True).exists()


def choices(shop, now=None) -> list[Choice]:
    now = timezone.localtime(now)
    first, slots = now.date(), list(Slot.objects.filter(is_active=True).order_by("start", "end"))
    days = [first + timedelta(days=i) for i in range(shop.days_ahead + 1)]
    taken = {(x["day"], x["slot_start"], x["slot_end"]): x["n"] for x in Order.objects.filter(day__range=(days[0], days[-1])).exclude(status=Order.Status.CANCELLED)
             .values("day", "slot_start", "slot_end").annotate(n=Count("id")).order_by()} if slots else {}
    soonest = now + timedelta(hours=shop.notice_hours)
    return [Choice(d, s) for d in days for s in slots if d.weekday() in s.days and datetime.combine(d, s.start, now.tzinfo) >= soonest
            and (s.most is None or taken.get((d, s.start, s.end), 0) < s.most)]


def pick(shop, value: str) -> Choice | None:
    """The chosen time, if there is still room in it. None when the shop has no times at all."""
    if not used():
        return None
    found = next((c for c in choices(shop) if c.value == value), None)
    if found is None:
        raise DomainError(code="order_slot")
    return found
