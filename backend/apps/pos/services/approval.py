"""A manager approves one sale at the cashier's till with their own PIN, without signing the cashier out.

The PIN is checked exactly like a PIN sign-in (same locks, same tablet limit, never an account that needs MFA). The answer
is a signed note: this company, branch, cashier and manager, valid for five minutes and for one use. What it allows is
still limited by the manager's own permissions, read again when it is used."""
import secrets
from contextlib import contextmanager

from django.core import signing
from django.core.cache import cache

from apps.core.errors import DomainError
from apps.tenancy.models import Membership
from apps.tenancy.permissions_catalog import PIN_MANAGER_MAX

SALT, MAX_AGE = "pos.approval", 300


def issue(approver: Membership, *, branch_id: int, cashier_id: int) -> str:
    return signing.dumps({"t": approver.tenant_id, "b": branch_id, "m": approver.id, "c": cashier_id, "n": secrets.token_hex(12)}, salt=SALT)


def read(token: str, *, permission: str, tenant_id: int, branch_id: int, cashier_id: int) -> tuple[Membership, str]:
    """The approving membership and the cache key that marks the note as used."""
    try:
        d = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        raise DomainError(code="approval_expired")
    if (d["t"], d["b"], d["c"]) != (tenant_id, branch_id, cashier_id) or permission not in PIN_MANAGER_MAX:
        raise DomainError(code="approval_expired")
    m = Membership.objects.select_related("user", "role").filter(id=d["m"], tenant_id=tenant_id, is_active=True, user__is_active=True).first()
    branches = m.branch_ids() if m else set()
    if m is None or not m.has_perm(permission) or (branches is not None and branch_id not in branches):
        raise DomainError(code="approval_not_allowed")
    return m, f"pos-approval:{d['n']}"


@contextmanager
def approved(token: str, **scope):
    """`with approved(token, ...) as approver:` uses the note once; if the sale is refused, it can be used for the next try."""
    if not token:
        yield None
        return
    m, key = read(token, **scope)
    if not cache.add(key, 1, MAX_AGE + 60):
        raise DomainError(code="approval_expired")
    try:
        yield m
    except Exception:
        cache.delete(key)
        raise
