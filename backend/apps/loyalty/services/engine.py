"""Rewards Engine — Phase 1 foundation.

The authoritative source of a membership's balance. Every balance change goes through here and is written to
the append-only LoyaltyLedger in the same transaction, under a row lock on the membership, so:
  * concurrent POS terminals cannot double-earn or double-redeem (SELECT ... FOR UPDATE on the membership),
  * a repeated event with the same idempotency_key is applied once (unique ledger constraint + pre-check),
  * the cached balance always equals the sum of ledger deltas (reconcile()).

Not wired into checkout yet (that is Phase 3). Rule evaluation uses the program's published rule_version so
historical entries keep the rules they ran under.
"""
from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.core.errors import ConflictError, DomainError
from apps.loyalty.models import LoyaltyLedger, LoyaltyMembership, LoyaltyProgram, LoyaltyProgramVersion

EARNING_TYPES = {
    LoyaltyLedger.Type.EARN, LoyaltyLedger.Type.WELCOME_BONUS, LoyaltyLedger.Type.BIRTHDAY_BONUS,
    LoyaltyLedger.Type.REFERRAL_BONUS, LoyaltyLedger.Type.PROMOTIONAL_BONUS, LoyaltyLedger.Type.ADJUSTMENT,
    LoyaltyLedger.Type.REFUND, LoyaltyLedger.Type.REVERSAL,
}


# ---------- program rules ----------
def publish(program: LoyaltyProgram, *, user=None) -> LoyaltyProgram:
    """Snapshot the current draft rules into an immutable version and mark the program published."""
    from django.utils import timezone
    with transaction.atomic():
        check_one_points_system(program=program)
        p = LoyaltyProgram.objects.select_for_update().get(id=program.id)
        version = p.rule_version + 1
        LoyaltyProgramVersion.objects.create(program=p, version=version, rules=p.rules,
                                              effective_from=timezone.now(), created_by=user)
        p.rule_version = version
        p.status = LoyaltyProgram.Status.PUBLISHED
        p.save(update_fields=["rule_version", "status"])
    return p


def check_one_points_system(*, program=None, settings=None):
    """One sale must not earn points twice. Refuses a live points program next to the salon's own points
    (LoyaltySettings.enabled), and a second live points program, whose members would earn nothing.
    `program` is about to go live, or `settings` is about to be saved. Call it in the transaction that saves."""
    from apps.loyalty.models import LoyaltySettings
    current = LoyaltySettings.objects.select_for_update().first()      # one change at a time
    settings = settings or current
    live = LoyaltyProgram.objects.filter(kind=LoyaltyProgram.Kind.POINTS, status=LoyaltyProgram.Status.PUBLISHED, is_active=True)
    if program is not None:
        if program.kind != LoyaltyProgram.Kind.POINTS:
            return
        if live.exclude(id=program.id).exists():
            raise ConflictError(code="loyalty_one_points_program")
    elif not (settings and settings.rewards_enabled and live.exists()):
        return
    if settings and settings.enabled:
        raise ConflictError(code="loyalty_points_twice")


def points_for_amount(program: LoyaltyProgram, payable: Decimal) -> int:
    """Points earned for a paid amount, from the program's current POINTS rules.
    rules: {"points_per_kd": int, "multiplier": float?}. Never hardcoded here."""
    if program.kind != LoyaltyProgram.Kind.POINTS:
        return 0
    rules = program.rules or {}
    per_kd = int(rules.get("points_per_kd", 0))
    mult = Decimal(str(rules.get("multiplier", 1)))
    return int((Decimal(str(payable)) * per_kd * mult).to_integral_value(rounding="ROUND_FLOOR"))


# ---------- balance mutations ----------
def _apply(membership_id, *, entry_type, points_delta=0, stamps_delta=0, invoice=None, branch=None,
           employee=None, idempotency_key="", reason="", metadata=None, related=None, rule_version=None):
    """Core atomic mutation: lock the membership, enforce idempotency, write a ledger row and update the
    cached balance together. Returns (ledger_entry, created: bool)."""
    with transaction.atomic():
        m = LoyaltyMembership.objects.select_for_update().select_related("program").get(id=membership_id)
        if idempotency_key:
            existing = LoyaltyLedger.objects.filter(program=m.program_id, membership=m,
                                                    idempotency_key=idempotency_key).first()
            if existing is not None:
                return existing, False
        new_points = m.points_balance + points_delta
        new_stamps = m.stamps_balance + stamps_delta
        if new_points < 0 or new_stamps < 0:
            raise DomainError(code="loyalty_insufficient_balance",
                              details={"points": m.points_balance, "stamps": m.stamps_balance})
        m.points_balance, m.stamps_balance = new_points, new_stamps
        m.save(update_fields=["points_balance", "stamps_balance"])
        try:
            entry = LoyaltyLedger.objects.create(
                program=m.program, membership=m, customer_id=m.customer_id, branch=branch, entry_type=entry_type,
                points_delta=points_delta, stamps_delta=stamps_delta, points_after=new_points, stamps_after=new_stamps,
                invoice=invoice, related=related, rule_version=m.program.rule_version if rule_version is None else rule_version,
                idempotency_key=idempotency_key or "", employee=employee, reason=reason, metadata=metadata or {})
        except IntegrityError:
            # a concurrent request with the same idempotency_key won the race — return its entry
            existing = LoyaltyLedger.objects.filter(program=m.program_id, membership=m,
                                                    idempotency_key=idempotency_key).first()
            if existing is not None:
                return existing, False
            raise
    return entry, True


def earn(membership, *, points=0, stamps=0, entry_type=LoyaltyLedger.Type.EARN, **kw):
    if points < 0 or stamps < 0:
        raise DomainError(code="loyalty_earn_negative")
    if entry_type not in EARNING_TYPES:
        raise DomainError(code="loyalty_bad_entry_type")
    entry, _ = _apply(membership.id, entry_type=entry_type, points_delta=points, stamps_delta=stamps, **kw)
    return entry


def redeem(membership, *, points=0, stamps=0, **kw):
    """Spend points/stamps. Fails closed if the balance is insufficient; idempotent by key."""
    if points < 0 or stamps < 0:
        raise DomainError(code="loyalty_redeem_negative")
    if points == 0 and stamps == 0:
        raise DomainError(code="loyalty_redeem_empty")
    entry, _ = _apply(membership.id, entry_type=LoyaltyLedger.Type.REDEEM,
                      points_delta=-points, stamps_delta=-stamps, **kw)
    return entry


def reserve(membership, *, points, idempotency_key="", **kw):
    """Hold points for an in-flight redemption so a parallel terminal cannot spend them. Moves points from
    available to reserved; released or converted on checkout completion/cancel (Phase 3)."""
    if points <= 0:
        raise DomainError(code="loyalty_reserve_invalid")
    with transaction.atomic():
        m = LoyaltyMembership.objects.select_for_update().get(id=membership.id)
        if idempotency_key:
            ex = LoyaltyLedger.objects.filter(program=m.program_id, membership=m,
                                              entry_type=LoyaltyLedger.Type.RESERVATION, idempotency_key=idempotency_key).first()
            if ex is not None:
                return ex
        if m.points_balance < points:
            raise DomainError(code="loyalty_insufficient_balance", details={"points": m.points_balance})
        m.points_balance -= points
        m.reserved_points += points
        m.save(update_fields=["points_balance", "reserved_points"])
        return LoyaltyLedger.objects.create(program=m.program, membership=m, customer_id=m.customer_id,
                                            entry_type=LoyaltyLedger.Type.RESERVATION, points_delta=-points,
                                            points_after=m.points_balance, rule_version=m.program.rule_version,
                                            idempotency_key=idempotency_key or "", reason=kw.get("reason", ""),
                                            metadata=kw.get("metadata") or {})


def release(membership, *, points, idempotency_key="", **kw):
    """Return reserved points to the available balance (redemption cancelled)."""
    if points <= 0:
        raise DomainError(code="loyalty_reserve_invalid")
    with transaction.atomic():
        m = LoyaltyMembership.objects.select_for_update().get(id=membership.id)
        if m.reserved_points < points:
            raise ConflictError(code="loyalty_reservation_mismatch", details={"reserved": m.reserved_points})
        m.reserved_points -= points
        m.points_balance += points
        m.save(update_fields=["points_balance", "reserved_points"])
        return LoyaltyLedger.objects.create(program=m.program, membership=m, customer_id=m.customer_id,
                                            entry_type=LoyaltyLedger.Type.RELEASE_RESERVATION, points_delta=points,
                                            points_after=m.points_balance, rule_version=m.program.rule_version,
                                            idempotency_key=idempotency_key or "", reason=kw.get("reason", ""),
                                            metadata=kw.get("metadata") or {})


# ---------- reconciliation ----------
def reconcile(membership) -> dict:
    """Sum the ledger deltas and compare to the cached balance. RESERVATION/RELEASE net to zero on points
    (they move points between available and reserved, both reflected in points_delta), so the ledger sum of
    points_delta equals available points. Returns the computed vs cached figures and whether they match."""
    from django.db.models import Sum
    rows = LoyaltyLedger.objects.filter(membership=membership).aggregate(p=Sum("points_delta"), s=Sum("stamps_delta"))
    computed_points = rows["p"] or 0
    computed_stamps = rows["s"] or 0
    m = LoyaltyMembership.objects.get(id=membership.id)
    return {"computed_points": computed_points, "cached_points": m.points_balance,
            "computed_stamps": computed_stamps, "cached_stamps": m.stamps_balance,
            "ok": computed_points == m.points_balance and computed_stamps == m.stamps_balance}


def rewards_enabled(tenant_id=None) -> bool:
    """Per-tenant feature flag for the new Rewards module (LoyaltySettings.rewards_enabled). Works with or
    without an active tenant context: pass tenant_id to query unscoped (e.g. from public endpoints)."""
    from apps.loyalty.models import LoyaltySettings
    if tenant_id is not None:
        s = LoyaltySettings.unscoped.filter(tenant_id=tenant_id).first()
    else:
        s = LoyaltySettings.objects.first()
    return bool(s and s.rewards_enabled)


# ---------- manual adjustment ----------
def adjust(membership, *, points_delta=0, stamps_delta=0, employee=None, reason="", idempotency_key="", branch=None):
    """Authorised manual correction (staff scanner). Signed delta; fails closed if it would go negative."""
    if points_delta == 0 and stamps_delta == 0:
        raise DomainError(code="loyalty_adjust_empty")
    entry, _ = _apply(membership.id, entry_type=LoyaltyLedger.Type.ADJUSTMENT, points_delta=points_delta,
                      stamps_delta=stamps_delta, employee=employee, reason=reason, branch=branch,
                      idempotency_key=idempotency_key)
    return entry


def reverse(membership, *, points=0, stamps=0, invoice=None, related=None, employee=None, reason="",
            idempotency_key=""):
    """Reduce a balance to undo an earlier earn (refund/return). Negative delta; capped by the caller so it
    never drives the balance below zero (the membership has a non-negative check constraint)."""
    if points < 0 or stamps < 0:
        raise DomainError(code="loyalty_reverse_invalid")
    if points == 0 and stamps == 0:
        return None
    entry, _ = _apply(membership.id, entry_type=LoyaltyLedger.Type.REVERSAL, points_delta=-points,
                      stamps_delta=-stamps, invoice=invoice, related=related, employee=employee, reason=reason,
                      idempotency_key=idempotency_key)
    return entry


# ---------- POS integration (Phase 3) ----------
def active_points_program(tenant_id):
    """The tenant's live POINTS program, if any (first published+active). Returns None when loyalty is off or
    no points program is published — callers then skip silently so checkout is never blocked."""
    return (LoyaltyProgram.unscoped.filter(tenant_id=tenant_id, kind=LoyaltyProgram.Kind.POINTS,
                                           status=LoyaltyProgram.Status.PUBLISHED, is_active=True)
            .order_by("id").first())


def membership_for(program, customer_id):
    return (LoyaltyMembership.unscoped.filter(tenant_id=program.tenant_id, program=program, customer_id=customer_id,
                                              status=LoyaltyMembership.Status.ACTIVE).first())


def earn_for_invoice(invoice, *, user=None):
    """Award points for a finalised, paid invoice through the live POINTS program, once (idempotent by invoice
    number). No-op — never raising past its own savepoint — when loyalty is off, no points program is live, or
    the customer has no membership, so it can be called from checkout without ever blocking a sale.

    Returns the ledger entry, or None when nothing was awarded."""
    from apps.loyalty.services.points import kept, may_earn
    if not rewards_enabled(invoice.tenant_id) or invoice.customer_id is None:
        return None
    try:
        with transaction.atomic():   # savepoint: a loyalty failure must not roll back the sale
            program = active_points_program(invoice.tenant_id)
            if program is None:
                return None
            m = membership_for(program, invoice.customer.current.id)
            if m is None:
                return None
            points = points_for_amount(program, kept(invoice) * may_earn(invoice))
            if points <= 0:
                return None
            return earn(m, points=points, entry_type=LoyaltyLedger.Type.EARN, invoice=invoice,
                        branch=invoice.branch, employee=user, idempotency_key=f"earn:{invoice.number}", reason="pos.sale")
    except Exception:   # pragma: no cover - defence in depth; earning is non-critical to the financial record
        import logging
        logging.getLogger("loyalty").exception("earn_for_invoice failed for invoice %s", invoice.number)
        return None


def reverse_for_return(invoice, credit_note, *, user=None):
    """Reverse earned points in proportion to a credit note, idempotent by credit-note number. Caps the
    reversal so it never exceeds what was earned for the invoice nor the member's current balance (points may
    already be spent — the remainder is left, and recorded in metadata). Savepoint-isolated like earn."""
    from django.db.models import Sum

    from apps.loyalty.services.points import kept
    if not rewards_enabled(invoice.tenant_id) or invoice.customer_id is None:
        return None
    try:
        with transaction.atomic():
            earn_rows = LoyaltyLedger.unscoped.filter(tenant_id=invoice.tenant_id, invoice=invoice,
                                                      entry_type=LoyaltyLedger.Type.EARN)
            earned = earn_rows.aggregate(s=Sum("points_delta"))["s"] or 0
            if earned <= 0:
                return None
            entry = earn_rows.first()
            m = LoyaltyMembership.unscoped.filter(tenant_id=invoice.tenant_id, id=entry.membership_id).first()
            if m is None:
                return None
            already = -(LoyaltyLedger.unscoped.filter(tenant_id=invoice.tenant_id, invoice=invoice,
                        entry_type=LoyaltyLedger.Type.REVERSAL).aggregate(s=Sum("points_delta"))["s"] or 0)
            base, left = kept(invoice, entry.created_at), kept(invoice)
            if base <= 0:
                return None

            def due(back) -> int:     # points for this much returned since they were earned
                return int((Decimal(earned) * back / base).to_integral_value(rounding="ROUND_FLOOR"))
            # this return's step in the running total: small returns add up exactly, and points a past return found spent stay spent
            target = due(base - left) - due(base - left - credit_note.total)
            want = min(target, earned - already)
            if want <= 0:
                return None
            capped = min(want, m.points_balance)   # cannot go negative; spent points are not clawed back
            meta = {"credit_note": credit_note.number, "wanted": want}
            if capped < want:
                meta["uncovered"] = want - capped   # points already spent before the refund
            if capped <= 0:
                return None
            return reverse(m, points=capped, invoice=invoice, related=entry, employee=user,
                           reason="pos.return", idempotency_key=f"reverse:{credit_note.number}")
    except Exception:   # pragma: no cover
        import logging
        logging.getLogger("loyalty").exception("reverse_for_return failed for CN %s", credit_note.number)
        return None
