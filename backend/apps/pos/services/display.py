"""The screen the customer looks at. The till sends what is on the counter; the screen reads it with a link nobody can guess.
Nothing is kept: the cart lives a few minutes in the cache. Only what the serializer of the till's message names gets here:
no customer name or phone, no staff, no cost."""
import hashlib
import secrets

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.pos.models import PosDisplay

KEEP = 600


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _key(pk) -> str:
    return f"pos-display:{pk}"


@transaction.atomic
def add(*, branch, register, name, user) -> tuple[PosDisplay, str]:
    token = secrets.token_urlsafe(24)
    d = PosDisplay.objects.create(branch=branch, register=register, name=name.strip(), token_hash=digest(token), created_by=user)
    audit("pos.display_added", tenant_id=d.tenant_id, actor=user, obj=d, data={"name": d.name})
    return d, token


def remove(d: PosDisplay, user) -> None:
    with transaction.atomic():
        PosDisplay.objects.filter(id=d.id).update(is_active=False)
        audit("pos.display_removed", tenant_id=d.tenant_id, actor=user, obj=d, data={"name": d.name})
    cache.delete(_key(d.id))


def show(*, branch, register_id, state: dict) -> int:
    """To the screens of this register, or of the branch when it has no registers. Answers how many there are."""
    ids = list(PosDisplay.objects.filter(branch=branch, register_id=register_id, is_active=True).values_list("id", flat=True))
    for pk in ids:
        cache.set(_key(pk), state, KEEP)
    return len(ids)


def read(token: str) -> tuple[PosDisplay, dict] | None:
    from apps.tenancy.models import Tenant
    d = PosDisplay.unscoped.select_related("branch", "tenant").filter(token_hash=digest(token), is_active=True).first()
    if d is None or d.tenant.status == Tenant.Status.SUSPENDED:
        return None
    if d.last_seen_at is None or (timezone.now() - d.last_seen_at).total_seconds() > 60:
        PosDisplay.unscoped.filter(id=d.id).update(last_seen_at=timezone.now())
    return d, cache.get(_key(d.id)) or {"status": "idle"}
