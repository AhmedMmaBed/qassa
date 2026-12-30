"""How a branch closes its shifts (D-025): when the till is reminded, who is told what the drawer should hold, and which
difference waits for nobody. Each is a till setting of the branch, off until the owner turns it on."""
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.pos.models import CashSession
from apps.tenancy.services import till

TOLD = ("cash.variance.approve", "accounting.journal.post")      # who decides on differences, or keeps the books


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
    limit = Decimal(till.switches(session.branch_id)["till_variance_limit"])
    return 0 < abs(session.variance) <= limit
