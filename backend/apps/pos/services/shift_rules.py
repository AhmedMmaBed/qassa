"""How a branch closes its shifts (D-026): when the till is reminded, who is told what the drawer should hold, and which
difference waits for nobody. Each is a till setting of the branch, off until the owner turns it on."""
from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import Abs
from django.utils import timezone

from apps.core.dates import business_date, day_bounds
from apps.pos.models import CashSession
from apps.tenancy.services import till

TOLD = ("cash.variance.approve", "accounting.view", "accounting.journal.post")      # who decides on differences, or reads or keeps the books


def due_at(opened_at, closes_at, every: str) -> datetime | None:
    """When a shift opened then should be closed. A reminder only: nothing stops selling."""
    if not every:
        return None
    if every != "day":
        return opened_at + timedelta(hours=int(every))
    opened = timezone.localtime(opened_at)
    end = opened.replace(hour=closes_at.hour, minute=closes_at.minute, second=0, microsecond=0)
    return end if end > opened else end + timedelta(days=1)      # closes after midnight, or was opened after closing time


def hidden_from(membership, branch_id: int) -> bool:
    """Whether this member counts without being told what the open drawer should hold."""
    return not any(membership.has_perm(p) for p in TOLD) and till.switches(branch_id)["till_blind_count"]


def allowed(session: CashSession) -> bool:
    """Whether the difference passes alone. The limit is for the drawer's whole business day, over and short added up, so
    closing and opening again does not start it over. A drawer has one open shift, so its closes come one after the other."""
    limit = Decimal(till.switches(session.branch_id)["till_variance_limit"])
    if not 0 < abs(session.variance) <= limit:
        return False
    start, end = day_bounds(business_date(session.closed_at))
    passed = CashSession.objects.filter(branch_id=session.branch_id, register_id=session.register_id, closed_at__gte=start, closed_at__lt=end,
                                        variance_status=CashSession.Variance.APPROVED, variance_approved_by__isnull=True).exclude(id=session.id)
    return abs(session.variance) + (passed.aggregate(s=Sum(Abs("variance")))["s"] or 0) <= limit
