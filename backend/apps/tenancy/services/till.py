"""The till's switches (D-018), for the company and for each branch (D-022).

The company's value is in SalonSettings and is what every branch follows. A branch keeps only what it decided for itself,
so a change for the whole company still reaches the branches that did not."""
from apps.tenancy.models import BranchTillSettings, SalonSettings

SWITCHES = tuple(f.name for f in SalonSettings._meta.get_fields() if f.name.startswith("till_"))


def company() -> dict[str, bool]:
    s = SalonSettings.objects.first() or SalonSettings()
    return {k: getattr(s, k) for k in SWITCHES}


def own(branch_id: int | None = None) -> dict[int, dict[str, bool]]:
    """What each branch decided for itself. A switch that no longer exists is left out."""
    q = BranchTillSettings.objects.all()
    if branch_id is not None:
        q = q.filter(branch_id=branch_id)
    return {b: {k: v for k, v in kept.items() if k in SWITCHES} for b, kept in q.values_list("branch_id", "own")}


def switches(branch_id: int) -> dict[str, bool]:
    """What holds at the tills of this branch."""
    return {**company(), **own(branch_id).get(branch_id, {})}
