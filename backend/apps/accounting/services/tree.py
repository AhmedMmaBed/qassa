"""The chart as a tree. An account without a posting rule of its own counts, in reports, with the nearest account above it that
has one: a bank opened under "Bank" is cash, and is reported on the bank's line."""
from apps.accounting.models import Account, AccountRoleMapping


def nearest(entity_id, own: dict) -> dict:
    """account id → own[id], or that of the nearest account above it. Accounts with neither are left out."""
    parents = dict(Account.objects.filter(legal_entity_id=entity_id).values_list("id", "parent_id"))
    out = {}
    for a in parents:
        at, seen = a, set()
        while at is not None and at not in own and at not in seen:
            seen.add(at)
            at = parents.get(at)
        if at in own:
            out[a] = own[at]
    return out


def roles(entity_id) -> dict:
    """account id → the set of posting rules it counts with."""
    own = {}
    for role, acc in AccountRoleMapping.objects.filter(legal_entity_id=entity_id).values_list("role", "account_id"):
        own.setdefault(acc, set()).add(role)
    return nearest(entity_id, own)


def accounts_of(entity_id, *names) -> list[int]:
    """The accounts of these posting rules, with what was opened under them."""
    return [a for a, r in roles(entity_id).items() if r & set(names)]


def home(by_code: dict, code, kind):
    """Where a starter account goes: under its group, or the company's own top account of that type if the group's number now belongs to something else."""
    p = by_code.get(code)
    if p is not None and p.type == kind and not p.is_postable:
        return p
    return next((a for a in sorted(by_code.values(), key=lambda a: a.id) if a.type == kind and a.parent_id is None), None)


def free_code(by_code: dict, code) -> str:
    free, n = code, 1
    while free in by_code:
        n += 1
        free = f"{code}-{n}"
    return free
