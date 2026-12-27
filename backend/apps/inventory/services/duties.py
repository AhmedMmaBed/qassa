"""Whoever wrote a document does not approve it, unless nobody else in the company could."""
from apps.core.errors import DomainError
from apps.tenancy.models import Membership


def second_person(tenant_id, user, writers, permission, *, places=()) -> None:
    """writers: the ids of everybody whose work is being judged. places: (branch, warehouse or None) the approver must be allowed in.
    Call it after the document is locked."""
    if user.id not in writers:
        return
    others = Membership.objects.select_related("role", "user").filter(tenant_id=tenant_id, is_active=True, user__is_active=True).exclude(user__in=writers)
    for m in others:
        if m.has_perm(permission) and all(_covers(m, *p) for p in places):
            raise DomainError(code="needs_second_person")


def _covers(m, branch_id, warehouse_id) -> bool:
    branches, places = m.branch_ids(), m.place_ids()
    return (branches is None or branch_id in branches) and (places is None or (warehouse_id or 0) in places)
