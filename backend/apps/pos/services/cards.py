"""The manager's card: a barcode the branch manager scans at a cashier's till to allow one thing (D-019).

The number is worked out from the server's secret, the member and the card's version, so nothing that opens a till is kept
in the database and a card can be printed again. A new version (lost card) makes the old one useless at once. It is sent with
the request it allows, in headers that no log or idempotency record keeps, and gives only what its owner may do in that branch.
Digits only, so that a scanner types the same thing whatever the keyboard's language."""
import hashlib
import hmac
from contextlib import contextmanager

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import PermissionDenied

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.tenancy.models import Membership
from apps.tenancy.services import till

# what is allowed → the permission its owner must have
NEEDS = {"return": "pos.return", "void": "pos.return", "close": "cash.variance.approve", "discount": "pos.discount.override"}
WITH_PIN = ("return", "close", "discount")       # where money moves: the PIN as well, when the company asks for it
MAX_WRONG, WINDOW = 10, 3600         # wrong cards for one cashier in an hour


def code_of(m: Membership) -> str:
    """20 digits: the member's number and a signature of 12."""
    mac = hmac.new(settings.SECRET_KEY.encode(), f"manager-card:{m.tenant_id}:{m.id}:{m.card_version}".encode(), hashlib.sha256).digest()
    return f"{m.id:08d}{int.from_bytes(mac, 'big') % 10**12:012d}"


def may_have(m: Membership) -> bool:
    """Whoever may approve a return, and signs in without a second step: a card must not be a way round it."""
    return m.is_active and m.user.is_active and not m.user.mfa_required and m.has_perm("pos.return")


def out_of_reach(actor: Membership, m: Membership) -> str:
    """Why the actor may not take or stop this card, "" when they may: it approves in its owner's name, so the rules of editing a user apply."""
    if actor.role.key == "owner":
        return ""
    if m.role.key == "owner":
        return "owner_only"
    theirs, mine = m.branch_ids(), actor.branch_ids()
    if mine is not None and (theirs is None or theirs - mine):
        return "branch_not_yours"
    return "permission_not_yours" if any(m.has_perm(p) and not actor.has_perm(p) for p in NEEDS.values()) else ""


def on(branch, switch: str = "till_card") -> bool:
    s = till.switches(branch.id)
    return s["till_card"] and s[switch]


def _wrong(request, reason, data=None):
    key = f"card-fail:{request.tenant_id}:{request.user.id}"
    cache.add(key, 0, WINDOW)
    try:
        cache.incr(key)
    except ValueError:       # it ended between the two
        cache.set(key, 1, WINDOW)
    audit("pos.card_refused", tenant_id=request.tenant_id, actor=request.user, data={"why": reason, **(data or {})}, ip=request.META.get("REMOTE_ADDR"))


def check(request, branch, action: str) -> Membership:
    """The manager whose card came with the request. Raises when there is none, or it does not allow this here."""
    code = request.headers.get("X-Manager-Card", "").strip()
    if not code:
        raise DomainError(code="card_needed")
    if cache.get(f"card-fail:{request.tenant_id}:{request.user.id}", 0) >= MAX_WRONG:
        raise DomainError(code="card_locked")
    m = None
    if len(code) == 20 and code.isascii() and code.isdigit():
        m = Membership.objects.select_related("user", "role").filter(id=int(code[:8]), tenant_id=request.tenant_id).first()
    if m is None or not hmac.compare_digest(code, code_of(m)):
        _wrong(request, "unknown")
        raise DomainError(code="card_unknown")
    if m.card_stopped or not may_have(m):
        _wrong(request, "stopped", {"membership": m.id})
        raise DomainError(code="card_stopped")
    branches = m.branch_ids()
    if not m.has_perm(NEEDS[action]) or (branches is not None and branch.id not in branches):
        _wrong(request, "not_allowed", {"membership": m.id, "branch": branch.id})
        raise DomainError(code="approval_not_allowed")
    if action in WITH_PIN and on(branch, "till_card_pin"):
        _check_pin(request, m)
    return m


def _check_pin(request, m):
    from apps.tenancy.api.pin import check_member_pin
    if not m.pin_hash:
        raise DomainError(code="card_no_pin")
    pin = request.headers.get("X-Manager-Pin", "")
    if not pin:
        raise DomainError(code="card_pin_needed")
    ok, why = check_member_pin(m.id, pin, tenant_id=request.tenant_id, ip=request.META.get("REMOTE_ADDR"), data={"cashier": request.user.id})
    if not ok:
        if why == "pin_locked":
            raise DomainError(code="pin_locked")
        _wrong(request, "pin", {"membership": m.id})
        raise DomainError(code="card_pin_wrong")


@contextmanager
def approved(request, branch, action: str, *, needed: bool, obj=None, data=None):
    """`with approved(...) as manager:` — None when the signed-in person may do it alone or no card is asked for. `needed`: whether
    someone without the permission needs a card (True) or may go on as before (False). What was done is written down once it is done."""
    m = None
    if needed and not request.membership.has_perm(NEEDS[action]):
        if not on(branch):
            raise PermissionDenied(f"Missing permission: {NEEDS[action]}")
        m = check(request, branch, action)
    yield m
    if m is not None:
        audit("pos.card_approved", tenant_id=request.tenant_id, actor=m.user, obj=obj, ip=request.META.get("REMOTE_ADDR"),
              data={"action": action, "cashier": request.user.id, "branch": branch.id, "card": m.card_version, **(data or {})})
