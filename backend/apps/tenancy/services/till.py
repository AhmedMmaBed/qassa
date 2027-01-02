"""The till's switches (D-018), for the company and for each branch (D-022).

The company's value is in SalonSettings and is what every branch follows. A branch keeps only what it decided for itself,
so a change for the whole company still reaches the branches that did not."""
from decimal import Decimal

from apps.core.money import money
from apps.tenancy.models import BranchTillSettings, SalonSettings

SWITCHES = tuple(f.name for f in SalonSettings._meta.get_fields() if f.name.startswith("till_"))      # most are on or off; some are a choice or an amount


def plain(v):
    """As it is kept in a branch's JSON and sent to the screens: an amount is text, as everywhere else."""
    return str(money(v)) if isinstance(v, Decimal) else v


def company() -> dict[str, bool | str]:
    s = SalonSettings.objects.first() or SalonSettings()
    return {k: plain(SalonSettings._meta.get_field(k).to_python(getattr(s, k))) for k in SWITCHES}


def own(branch_id: int | None = None) -> dict[int, dict[str, bool | str]]:
    """What each branch decided for itself. A switch that no longer exists is left out."""
    q = BranchTillSettings.objects.all()
    if branch_id is not None:
        q = q.filter(branch_id=branch_id)
    return {b: {k: v for k, v in kept.items() if k in SWITCHES} for b, kept in q.values_list("branch_id", "own")}


def switches(branch_id: int) -> dict[str, bool | str]:
    """What holds at the tills of this branch."""
    return {**company(), **own(branch_id).get(branch_id, {})}
