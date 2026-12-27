"""A manager approves one sale at the cashier's till with their own PIN, without signing the cashier out.

The PIN is checked exactly like a PIN sign-in (same locks, same tablet limit, never an account that needs MFA). The answer
is a signed note: this company, branch, cashier, manager and cart with its total, valid for five minutes and for one use.
What it allows is still limited by the manager's own permissions, read again when it is used."""
import hashlib
import json
import secrets
from contextlib import contextmanager
from decimal import Decimal

from django.core import signing
from django.core.cache import cache

from apps.core.errors import DomainError
from apps.tenancy.models import Membership
from apps.tenancy.permissions_catalog import PIN_MANAGER_MAX

SALT, MAX_AGE = "pos.approval", 300


def digest(cart: dict, kind: str) -> str:
    """What the manager agrees to: every line as the cashier sent it, the customer, coupon and points. `cart` is validated CheckoutIn data."""
    def plain(v):
        if isinstance(v, Decimal):
            return format(v.normalize(), "f")
        if isinstance(v, dict):
            return {k: plain(Decimal(x) if k in ("qty", "discount") else x) for k, x in v.items() if x not in (None, "", [])}
        return [plain(x) for x in v] if isinstance(v, (list, tuple)) else v
    keep = {k: plain(cart.get(k) or None) for k in ("branch_id", "customer_id", "coupon_code", "redeem_points", "quotation_id", "lines")}
    return hashlib.sha256(json.dumps([kind, keep], sort_keys=True, default=str).encode()).hexdigest()[:32]


def issue(approver: Membership, *, branch_id: int, cashier_id: int, cart: dict, kind: str, total: str) -> str:
    return signing.dumps({"t": approver.tenant_id, "b": branch_id, "m": approver.id, "c": cashier_id, "k": digest(cart, kind), "a": total, "n": secrets.token_hex(12)}, salt=SALT)


def read(token: str, *, permission: str, tenant_id: int, branch_id: int, cashier_id: int, cart: dict, kind: str) -> tuple[Membership, Decimal, str]:
    """The approving membership, the total it approved, and the cache key that marks the note as used."""
    try:
        d = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        raise DomainError(code="approval_expired")
    if (d["t"], d["b"], d["c"]) != (tenant_id, branch_id, cashier_id) or permission not in PIN_MANAGER_MAX:
        raise DomainError(code="approval_expired")
    if d.get("k") != digest(cart, kind):
        raise DomainError(code="approval_other_cart")
    m = Membership.objects.select_related("user", "role").filter(id=d["m"], tenant_id=tenant_id, is_active=True, user__is_active=True).first()
    branches = m.branch_ids() if m else set()
    if m is None or not m.has_perm(permission) or (branches is not None and branch_id not in branches):
        raise DomainError(code="approval_not_allowed")
    return m, Decimal(d["a"]), f"pos-approval:{d['n']}"


@contextmanager
def approved(token: str, **scope):
    """`with approved(token, ...) as (approver, total):` uses the note once; if the sale is refused, it can be used for the next try."""
    if not token:
        yield None, None
        return
    m, total, key = read(token, **scope)
    if not cache.add(key, 1, MAX_AGE + 60):
        raise DomainError(code="approval_expired")
    try:
        yield m, total
    except Exception:
        cache.delete(key)
        raise
