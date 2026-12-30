"""Treasury: the company's own cash moving between a drawer, a safe, petty cash, the bank and the owner, and the cash a
shift opens with (docs/accounting/TREASURY_ARCHITECTURE.md). It works on the drawer the till already keeps: a move out of
an open drawer lowers what must be in it at the count. Nothing here is a sale, an expense or a customer's payment."""
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Q, Subquery, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounting.models import CashTransfer, Expense, JournalEntry, JournalLine
from apps.accounting.services import banks
from apps.accounting.services.finance import _take_back, balance_of, cancelled
from apps.accounting.services.posting import Line, post_entry, resolve_role
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date, business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.money import money
from apps.pos.models import CashMovement, CashSession, LateCash, Register
from apps.tenancy.context import get_register
from apps.tenancy.models import Branch, LegalEntity, SalonSettings

ZERO = Decimal("0.000")
ROLE = {"drawer": "CASH_DRAWER", "safe": "CASH_SAFE", "petty": "PETTY_CASH", "bank": "BANK", "owner": "OWNER_CURRENT"}
CASH = ("drawer", "safe", "petty")
POSTED = (CashTransfer.Status.TRANSIT, CashTransfer.Status.DONE)
UNEXPLAINED = "unexplained"
# what a cashier may name as the other side of an opening difference → (kind, whether it is the branch's own)
FLOAT_SOURCES = {"safe": ("safe", True), "main_safe": ("safe", False), "petty": ("petty", True), "bank": ("bank", False), "owner": ("owner", False)}


# ---------- what a place holds ----------
def till(branch, register_id=None) -> int | None:
    """The drawer of a branch a request means: the one named (0: the branch's single drawer), the till it comes from, the only
    one open, or the branch's single drawer. Several drawers and none named is refused: cash is never moved by guess."""
    if register_id == 0:
        return None
    mine = Register.objects.filter(branch=branch)
    if register_id:
        if not mine.filter(id=register_id).exists():
            raise DomainError(code="register_unknown")
        return register_id
    if (rid := get_register()) and mine.filter(id=rid, is_active=True).exists():
        return rid
    opened = list(CashSession.objects.filter(branch=branch, status=CashSession.Status.OPEN).values_list("register_id", flat=True)[:2])
    if len(opened) == 1:
        return opened[0]
    if opened or mine.filter(is_active=True).exists():
        raise DomainError(code="register_required")
    return None


def drawers(branch_id) -> list[int | None]:
    """Every drawer of a branch: its registers, and the branch's single drawer if it has no registers or was used before them."""
    ids = list(Register.objects.filter(branch_id=branch_id).order_by("id").values_list("id", flat=True))
    single = not ids or CashSession.objects.filter(branch_id=branch_id, register__isnull=True).exists()
    return [None, *ids] if single else ids


def last_closed(branch_id, register_id=None) -> CashSession | None:
    return (CashSession.objects.filter(branch_id=branch_id, register_id=register_id, status=CashSession.Status.CLOSED)
            .order_by("-closed_at", "-id").first())


def _since(branch_id, register_id, counted_at) -> Decimal:
    """Cash that entered or left the drawer while it had no open shift, after it was last counted (None: never counted)."""
    def total(qs):
        return qs.aggregate(s=Sum("amount"))["s"] or ZERO
    moves = CashTransfer.objects.filter(status__in=POSTED, opening_session__isnull=True)
    spent = ZERO
    if counted_at:
        moves = moves.filter(posted_at__gt=counted_at)
        # an expense dated before the last count was already missing from it. It came out of the drawer that was closed last
        closed = CashSession.objects.filter(branch_id=branch_id, closed_at__lte=OuterRef("created_at")).order_by("-closed_at", "-id")
        spent = total(Expense.objects.filter(branch_id=branch_id, paid_from="cash", cash_session__isnull=True, created_at__gt=counted_at,
                                             expense_date__gte=accounting_date(counted_at)).exclude(id__in=cancelled("expense", "recorded"))
                      .annotate(after=Subquery(closed.values("id")[:1]))
                      .filter(after__in=CashSession.objects.filter(branch_id=branch_id, register_id=register_id).values("id")))
    return (total(moves.filter(to_kind="drawer", to_branch_id=branch_id, to_register_id=register_id, to_session__isnull=True))
            - total(moves.filter(from_kind="drawer", from_branch_id=branch_id, from_register_id=register_id, from_session__isnull=True)) - spent)


def drawer_holds(branch_id, register_id=None) -> Decimal:
    """What must be in a drawer now: the open shift's expected cash, or the last count and what moved since.
    Before the branch's first shift: what the books say, so cash entered with the opening balances is not entered again."""
    from apps.pos.services.sales import expected_cash
    session = CashSession.objects.filter(branch_id=branch_id, register_id=register_id, status=CashSession.Status.OPEN).first()
    if session:
        return expected_cash(session)
    if last := last_closed(branch_id, register_id):
        return money(last.counted_cash + _since(branch_id, register_id, last.closed_at))
    if CashSession.objects.filter(branch_id=branch_id).exists():   # a new register beside drawers in use
        return money(_since(branch_id, register_id, None))
    return max(ZERO, balance(Branch.objects.values_list("legal_entity_id", flat=True).get(id=branch_id), "drawer", branch_id))


def drawer_in_books(branch_id) -> Decimal:
    """All the branch's drawers together, as the ledger should have them: less the differences still waiting for approval,
    plus late offline cash still waiting,
    and the moves recorded before the treasury (pos.CashMovement), which have no entry."""
    s = CashSession.objects.filter(branch_id=branch_id)
    if not s.exists():
        return drawer_holds(branch_id)
    waiting = ((s.filter(variance_status="pending").aggregate(s=Sum("variance"))["s"] or ZERO)
               + (s.filter(opening_status="pending").aggregate(s=Sum("opening_variance"))["s"] or ZERO))
    old = {k: CashMovement.objects.filter(session__branch_id=branch_id, kind=k).aggregate(s=Sum("amount"))["s"] or ZERO for k in ("add", "drop")}
    # posted with its sale, not yet taken off the drawer that was counted before it arrived
    late = LateCash.objects.filter(session__branch_id=branch_id, status="pending").aggregate(s=Sum("amount"))["s"] or ZERO
    return sum((drawer_holds(branch_id, r) for r in drawers(branch_id)), ZERO) - waiting + late - old["add"] + old["drop"]


def balance(entity_id, kind: str, branch_id=None) -> Decimal:
    """Ledger balance of a place. A safe without a branch is the main safe."""
    q = JournalLine.objects.filter(entry__legal_entity_id=entity_id, entry__status=JournalEntry.Status.POSTED, account=resolve_role(entity_id, ROLE[kind]))
    if kind in CASH:
        q = q.filter(branch_id=branch_id)
    s = q.aggregate(d=Sum("debit"), c=Sum("credit"))
    return (s["d"] or ZERO) - (s["c"] or ZERO)


def in_banks(entity_id) -> list[tuple]:
    """(account, what the books have in it) for each bank; "Bank" itself first."""
    return [(a, balance_of(entity_id, a)) for a in banks.options(entity_id)]


def _account(t, side):
    """The posting account of one side of a move."""
    kind = getattr(t, f"{side}_kind")
    return banks.account(t.legal_entity_id, getattr(t, f"{side}_bank_id")) if kind == "bank" else ROLE[kind]


def _require_cash(entity_id, kind, branch_id, amount, register_id=None):
    if kind not in CASH:   # the bank and the owner are not counted here
        return
    held = drawer_holds(branch_id, register_id) if kind == "drawer" else balance(entity_id, kind, branch_id)
    if amount > held:
        raise DomainError(code="transfer_not_enough", details={"available": str(held)})


# ---------- who may ----------
def _company_level(kind, branch_id) -> bool:
    return kind == "bank" or (kind == "safe" and branch_id is None)


def _reaches(membership, kind, branch_id) -> bool:
    """The place is within the member's branches; the main safe and the bank need all of them."""
    allowed = membership.branch_ids()
    return allowed is None or (branch_id in allowed if branch_id is not None else not _company_level(kind, branch_id))


def may_approve(membership, from_kind, from_branch_id) -> bool:
    return membership is not None and membership.has_perm("cash.variance.approve") and _reaches(membership, from_kind, from_branch_id)


def may_confirm(membership) -> bool:
    return membership.has_perm("cash.variance.approve") or membership.has_perm("accounting.journal.post")


def _limit():
    settings = SalonSettings.objects.first()
    return settings.transfer_limit if settings else None


def _check_may_cancel(t, user, membership):
    """Called on the locked row: a request may have been approved a moment ago. Taking back a posted move takes the money
    out of where it went, so it needs both places, and above the limit someone who may change the limit."""
    manages = membership.has_perm("cash.variance.approve") or membership.has_perm("accounting.journal.reverse")
    if not manages and not (t.status == CashTransfer.Status.PENDING and t.created_by_id == user.id):
        raise PermissionDenied("Not allowed")
    if t.status == CashTransfer.Status.PENDING:
        return
    # a deposit on its way has not reached the bank: only the place it left
    places = [(t.from_kind, t.from_branch_id)] + ([(t.to_kind, t.to_branch_id)] if t.status == CashTransfer.Status.DONE else [])
    if not all(_reaches(membership, k, b) for k, b in places):
        raise DomainError(code="all_branches_required")
    limit = _limit()
    if limit is not None and t.amount > limit and not membership.has_perm("org.manage"):
        raise PermissionDenied("Above the approval limit")


def _needs_second_person(membership, amount, from_kind, from_branch_id) -> bool:
    limit = _limit()
    if may_approve(membership, from_kind, from_branch_id):
        return limit is not None and amount > limit
    return _company_level(from_kind, from_branch_id) or limit is None or amount > limit


def _someone_elses_drawer(user, *sides) -> bool:
    """In a branch with registers, moving cash alone is for one's own open drawer: a shortage must not be passed to a colleague's.
    Whose it is comes from the shift, not from what the device says."""
    tills = [(b.id, reg) for kind, b, reg in sides if kind == "drawer" and reg]
    return len(tills) > 1 or any(not CashSession.objects.filter(branch_id=b, register_id=r, status=CashSession.Status.OPEN, opened_by=user).exists()
                                 for b, r in tills)


# ---------- transfers ----------
def lock_entity(entity_id):
    """Cash moves of one company one after the other, so the same money is never moved twice (sales are not held up)."""
    LegalEntity.objects.select_for_update(no_key=True).get(id=entity_id)


def _open_drawer(kind, branch_id, register_id):
    if kind != "drawer":
        return None
    return CashSession.objects.select_for_update().filter(branch_id=branch_id, register_id=register_id, status=CashSession.Status.OPEN).first()


def _entry(t, event, on, debit, credit, user):
    main_safe = any(k == "safe" and b is None for k, b in ((t.from_kind, t.from_branch_id), (t.to_kind, t.to_branch_id)))
    post_entry(legal_entity_id=t.legal_entity_id, entry_date=on, user=user, kind="auto", source_type="cash_transfer", source_id=str(t.id),
               # a line without a branch takes the entry's: the main safe must stay without one
               branch_id=None if main_safe else (t.from_branch_id or t.to_branch_id), event_type=event,
               memo=f"Cash {t.from_kind} → {t.to_kind} {t.reference}".strip(),
               lines=[Line(debit[0], debit=t.amount, branch_id=debit[1]), Line(credit[0], credit=t.amount, branch_id=credit[1])])


def _post(t: CashTransfer, user) -> None:
    """Take the money out of its place. The drawers are the ones open now: that is when the cash moves in the books."""
    if t.opening_session_id is None:
        _require_cash(t.legal_entity_id, t.from_kind, t.from_branch_id, t.amount, t.from_register_id)
        t.from_session = _open_drawer(t.from_kind, t.from_branch_id, t.from_register_id)
        t.to_session = _open_drawer(t.to_kind, t.to_branch_id, t.to_register_id)
    waits = t.to_kind == "bank" and t.confirmed_on is None
    on_the_way = waits or (t.confirmed_on is not None and t.confirmed_on > t.moved_on)   # it reached the bank on a later day
    t.status, t.posted_at = (CashTransfer.Status.TRANSIT if waits else CashTransfer.Status.DONE), timezone.now()
    _save(t)
    _entry(t, "moved", t.moved_on, ("CASH_IN_TRANSIT" if on_the_way else _account(t, "to"), t.to_branch_id), (_account(t, "from"), t.from_branch_id), user)
    if on_the_way and not waits:
        _entry(t, "banked", t.confirmed_on, (_account(t, "to"), None), ("CASH_IN_TRANSIT", None), user)


def _save(t):
    try:
        with transaction.atomic():
            t.save()
    except IntegrityError as exc:
        if "uniq_bank_deposit_slip" in str(exc):
            raise ConflictError(code="transfer_reference_used", message="This deposit slip is already recorded") from exc
        raise


def _check_confirmation(t, confirmed_on: date, reference: str):
    if not reference.strip():
        raise DomainError(code="payment_reference_required")
    if not t.moved_on <= confirmed_on <= accounting_date():
        raise DomainError(code="transfer_date_invalid")


def _bank(entity, named):
    return named.id if named else resolve_role(entity.id, "BANK").id


def transfer(*, entity, from_kind, to_kind, amount, user, membership, from_branch=None, to_branch=None, from_register=None, to_register=None,
             from_bank_id=None, to_bank_id=None, reference="", note="", moved_on: date | None = None, confirmed_on: date | None = None) -> CashTransfer:
    """Record a move. It is posted at once, or waits for a second person (`_needs_second_person`). Cash sent to the bank
    stays in transit until the bank's slip is recorded; with the slip in hand (confirmed_on), it reaches the bank at once."""
    amount, today = money(amount), accounting_date()
    moved_on = moved_on or today
    if amount <= 0:
        raise DomainError(code="amount_invalid")
    sides = ((from_kind, from_branch), (to_kind, to_branch))
    from_till = till(from_branch, from_register) if from_kind == "drawer" and from_branch else None
    to_till = till(to_branch, to_register) if to_kind == "drawer" and to_branch else None
    from_bank = banks.named(entity.id, from_bank_id) if from_kind == "bank" else None
    to_bank = banks.named(entity.id, to_bank_id) if to_kind == "bank" else None
    between_banks = from_kind == to_kind == "bank" and _bank(entity, from_bank) != _bank(entity, to_bank)
    if (from_kind, from_branch, from_till) == (to_kind, to_branch, to_till) and not between_banks or not (between_banks or any(k in CASH for k, _ in sides)):
        raise DomainError(code="transfer_places_invalid")
    for kind, branch in sides:
        if (kind in ("drawer", "petty") and branch is None) or (kind in ("bank", "owner") and branch is not None):
            raise DomainError(code="transfer_places_invalid")
        if branch is not None and branch.legal_entity_id != entity.id:   # between two companies it is a debt, not a transfer
            raise DomainError(code="transfer_entities")
    if moved_on > today or (moved_on != today and "drawer" in (from_kind, to_kind)):   # a drawer is counted, never changed backwards
        raise DomainError(code="transfer_date_invalid")
    t = CashTransfer(legal_entity=entity, from_kind=from_kind, from_branch=from_branch, to_kind=to_kind, to_branch=to_branch, amount=amount,
                     from_register_id=from_till, to_register_id=to_till, from_bank=from_bank, to_bank=to_bank, moved_on=moved_on, business_date=business_date() if moved_on == today else moved_on, reference=reference.strip(),
                     note=note.strip(), created_by=user, status=CashTransfer.Status.PENDING)
    if to_kind == "bank" and confirmed_on:
        _check_confirmation(t, confirmed_on, reference)
        if may_confirm(membership):   # anyone else's deposit stays in transit, with its slip number, until it is confirmed
            t.confirmed_on, t.confirmed_by = confirmed_on, user
    with transaction.atomic():
        lock_entity(entity.id)
        _require_cash(entity.id, from_kind, t.from_branch_id, amount, from_till)
        if (_needs_second_person(membership, amount, from_kind, t.from_branch_id)
                or not may_approve(membership, from_kind, t.from_branch_id)
                and _someone_elses_drawer(user, (from_kind, from_branch, from_till), (to_kind, to_branch, to_till))):
            for side in ((from_kind, t.from_branch_id, from_till), (to_kind, t.to_branch_id, to_till)):
                _open_drawer(*side)   # waits for a shift being closed: it must see this request
            t.save()
        else:
            _save(t)
            _post(t, user)
        audit("cash.transfer.recorded", tenant_id=t.tenant_id, actor=user, obj=t,
              data={"amount": str(amount), "from": [from_kind, t.from_branch_id, from_till], "to": [to_kind, t.to_branch_id, to_till],
                    "banks": [t.from_bank_id, t.to_bank_id], "status": t.status})
    return t


def _locked(t: CashTransfer, *statuses) -> CashTransfer:
    lock_entity(t.legal_entity_id)
    t = CashTransfer.objects.select_for_update().get(id=t.id)
    if t.status not in statuses:
        raise DomainError(code="transfer_state")
    return t


def approve(t: CashTransfer, *, user, membership) -> CashTransfer:
    with transaction.atomic():
        t = _locked(t, CashTransfer.Status.PENDING)
        if t.created_by_id == user.id:
            raise DomainError(code="transfer_self_approval")
        if not may_approve(membership, t.from_kind, t.from_branch_id):
            raise DomainError(code="all_branches_required")
        t.approved_by = user
        _post(t, user)
        audit("cash.transfer.approved", tenant_id=t.tenant_id, actor=user, obj=t, data={"amount": str(t.amount)})
    return t


def confirm(t: CashTransfer, *, confirmed_on: date, reference: str, user) -> CashTransfer:
    """The bank received it."""
    with transaction.atomic():
        t = _locked(t, CashTransfer.Status.TRANSIT)
        _check_confirmation(t, confirmed_on, reference)
        t.reference, t.confirmed_on, t.confirmed_by, t.status = reference.strip(), confirmed_on, user, CashTransfer.Status.DONE
        _save(t)
        _entry(t, "banked", confirmed_on, (_account(t, "to"), None), ("CASH_IN_TRANSIT", None), user)
        audit("cash.transfer.confirmed", tenant_id=t.tenant_id, actor=user, obj=t, data={"reference": t.reference, "on": str(confirmed_on)})
    return t


def cancel(t: CashTransfer, *, reason: str, user, membership) -> CashTransfer:
    """Take back a move: a request is dropped, a posted one is reversed. Not once a count has taken it into account."""
    if len(reason.strip()) < 3:
        raise DomainError(code="reason_required")
    with transaction.atomic():
        t = _locked(t, CashTransfer.Status.PENDING, *POSTED)
        _check_may_cancel(t, user, membership)
        if t.status != CashTransfer.Status.PENDING:
            if t.opening_session_id:
                raise DomainError(code="transfer_drawer_counted")
            for kind, branch_id, register_id, session_id in ((t.from_kind, t.from_branch_id, t.from_register_id, t.from_session_id),
                                                             (t.to_kind, t.to_branch_id, t.to_register_id, t.to_session_id)):
                if kind != "drawer":
                    continue
                counted = (_open_drawer(kind, branch_id, register_id) or CashSession()).id != session_id if session_id else (
                    CashSession.objects.filter(branch_id=branch_id, register_id=register_id, opened_at__gt=t.posted_at).exists())
                if counted:
                    raise DomainError(code="transfer_drawer_counted")
            if t.to_kind != "bank":
                _require_cash(t.legal_entity_id, t.to_kind, t.to_branch_id, t.amount, t.to_register_id)   # it may have been spent since
            _take_back("cash_transfer", t, reason, user)
        t.status, t.cancelled_by, t.cancel_reason = CashTransfer.Status.CANCELLED, user, reason.strip()
        t.save()
        audit("cash.transfer.cancelled", tenant_id=t.tenant_id, actor=user, obj=t, reason=reason)
    return t


def refuse_if_waiting(branch_id, register_id=None):
    """A shift is not counted while a request to move its cash is unanswered: nobody could say what must be in it."""
    waiting = CashTransfer.objects.filter(Q(from_kind="drawer", from_branch_id=branch_id, from_register_id=register_id)
                                          | Q(to_kind="drawer", to_branch_id=branch_id, to_register_id=register_id),
                                          status=CashTransfer.Status.PENDING)
    if waiting.exists():
        raise DomainError(code="transfer_waiting")


# ---------- the cash a shift opens with ----------
def _post_opening(session: CashSession, source: str, user):
    """The opening difference, posted once: a transfer when the other side is known, else cash over or short."""
    diff, entity_id = session.opening_variance, session.branch.legal_entity_id
    if source == UNEXPLAINED:
        from apps.pos.services.ledger import post_cash_difference
        return post_cash_difference(session, diff, session.opened_at, "cash.opening_variance", entity_id, user)
    kind, own = FLOAT_SOURCES[source]
    other, drawer = (kind, session.branch if own else None), ("drawer", session.branch)
    (from_kind, from_branch), (to_kind, to_branch) = (other, drawer) if diff > 0 else (drawer, other)
    amount = abs(diff)
    if from_kind != "drawer":
        _require_cash(entity_id, from_kind, from_branch.id if from_branch else None, amount)
    t = CashTransfer.objects.create(
        legal_entity_id=entity_id, from_kind=from_kind, from_branch=from_branch, to_kind=to_kind, to_branch=to_branch, amount=amount,
        from_register_id=session.register_id if from_kind == "drawer" else None, to_register_id=session.register_id if to_kind == "drawer" else None,
        moved_on=accounting_date(session.opened_at), business_date=business_date(session.opened_at), status=CashTransfer.Status.PENDING,
        created_by=session.opened_by, approved_by=user if user.id != session.opened_by_id else None, opening_session=session)
    _post(t, user)


def _source_place(source, diff, branch_id):
    """Where the money comes from, for the approval rule."""
    if source == UNEXPLAINED or diff < 0:
        return "drawer", branch_id
    kind, own = FLOAT_SOURCES[source]
    return kind, branch_id if own else None


def explain_opening(session: CashSession, source: str, *, user, membership) -> None:
    """Called while the shift opens. A difference the person may settle alone is posted; any other waits for a manager."""
    place = _source_place(source, session.opening_variance, session.branch_id)
    session.float_source, session.opening_status = source, CashSession.Variance.PENDING
    if source != UNEXPLAINED and not _needs_second_person(membership, abs(session.opening_variance), *place):
        _post_opening(session, source, user)
        session.opening_status, session.opening_approved_by = CashSession.Variance.APPROVED, user
    session.save(update_fields=["float_source", "opening_status", "opening_approved_by"])


def approve_opening(session: CashSession, *, user, membership, source: str = "") -> CashSession:
    """A second person settles the opening difference: as the cashier said, or as they found it to be."""
    with transaction.atomic():
        lock_entity(session.branch.legal_entity_id)
        s = CashSession.objects.select_for_update(of=("self",)).select_related("branch", "opened_by").get(id=session.id)
        if s.opening_status != CashSession.Variance.PENDING:
            raise DomainError(code="variance_not_pending")
        if user.id == s.opened_by_id:
            raise DomainError(code="variance_self_approval")
        source = source or s.float_source
        if not may_approve(membership, *_source_place(source, s.opening_variance, s.branch_id)):
            raise DomainError(code="all_branches_required")
        _post_opening(s, source, user)
        s.float_source, s.opening_status, s.opening_approved_by = source, CashSession.Variance.APPROVED, user
        s.save(update_fields=["float_source", "opening_status", "opening_approved_by"])
        audit("cash.opening.approved", tenant_id=s.tenant_id, actor=user, obj=s, data={"difference": str(s.opening_variance), "source": source})
    return s
