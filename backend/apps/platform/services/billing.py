"""Platform subscription billing (D-010): one invoice per company and period (a month, or a year), one more when something is added
before the period ends, manual payment recording.

No money moves here and nothing is marked paid without a person recording a reference."""
import calendar
import datetime
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.services.infra import enqueue, outbox_handler
from apps.platform.models import PlatformInvoice, PlatformSettings, Subscription
from apps.tenancy.models import Tenant

GRACE_DAYS = 7
BILLABLE = {Tenant.Status.TRIAL, Tenant.Status.ACTIVE, Tenant.Status.PAST_DUE}


EXTRAS = {"branches": ("extra_branches", "branch_price"), "registers": ("extra_registers", "register_price"), "pda": ("extra_pda", "pda_price")}
PDA_NOTE = "bought with the subscription"


def bought(sub, kind: str) -> int:
    """How many of `kind` the company bought on top of its plan."""
    return getattr(sub, EXTRAS[kind][0]) if kind in EXTRAS else 0


def extras(sub) -> dict:
    return {k: bought(sub, k) for k in EXTRAS}


def _line(kind, qty, price, months, share=Decimal(1), days=None) -> dict:
    out = {"kind": kind, "qty": qty, "price": str(price), "months": months, "amount": str(money(price * qty * months * share))}
    return out | ({"days": days} if days is not None else {})


def _total(lines) -> Decimal:
    return money(sum((Decimal(x["amount"]) for x in lines), Decimal(0)))


def period_lines(sub, cycle: str | None = None) -> list[dict]:
    """A whole period: the plan and what was bought on top. A year costs the plan's `yearly_months` months."""
    p = sub.plan
    months = p.yearly_months if (cycle or sub.cycle) == Subscription.Cycle.YEARLY and p.yearly_months else 1
    return [_line("plan", 1, p.monthly_price, months)] + [
        _line(k, bought(sub, k), getattr(p, price), months) for k, (_, price) in EXTRAS.items() if bought(sub, k) and getattr(p, price) is not None]


def monthly_value(sub) -> Decimal:
    """What the subscription brings in a month; a paid year is spread over its twelve months."""
    total = _total(period_lines(sub))
    return total / 12 if sub.cycle == Subscription.Cycle.YEARLY and sub.plan.yearly_months else total


def _paid_period(sub):
    """The invoice covering the period now running, with everything billed in that period. None in a trial."""
    cover = PlatformInvoice.objects.filter(tenant_id=sub.tenant_id, kind=PlatformInvoice.Kind.PERIOD, period_end=sub.current_period_end).exclude(
        status=PlatformInvoice.Status.VOID).first()
    if cover is None:
        return None, []
    added = PlatformInvoice.objects.filter(tenant_id=sub.tenant_id, kind=PlatformInvoice.Kind.ADDED, period_end=cover.period_end).exclude(
        status=PlatformInvoice.Status.VOID)
    first = cover.lines or [_line("plan", 1, cover.amount, 1)]
    return cover, first + [x for i in added for x in i.lines]


def added_lines(sub, plan, new: dict, today) -> tuple[list[dict], datetime.date | None]:
    """What is owed now for changes made before the period ends: the days left, of what this period has not been billed for already.
    Nothing is given back for what is taken away. Another plan is charged at once only in a paid year; in a month it counts from the next invoice."""
    cover, billed = _paid_period(sub)
    if cover is None:
        return [], None
    start = max(today, cover.period_start)
    left, whole = (cover.period_end - start).days + 1, (cover.period_end - cover.period_start).days + 1
    if left <= 0:
        return [], None
    months, share, out = billed[0]["months"], Decimal(left) / Decimal(whole), []
    if whole > 31 and plan.id != sub.plan_id:
        more = plan.monthly_price - sum((Decimal(x["price"]) for x in billed if x["kind"] == "plan"), Decimal(0))
        if more > 0:
            out.append(_line("plan", 1, more, months, share, left))
    for k, (_, price) in EXTRAS.items():
        n = new[k] - max(bought(sub, k), sum(x["qty"] for x in billed if x["kind"] == k))
        if n > 0:
            out.append(_line(k, n, getattr(plan, price), months, share, left))
    return out, start


def _used(tenant_id) -> dict:
    from apps.pos.models import Register
    from apps.tenancy.models import Branch
    return {k: m.unscoped.filter(tenant_id=tenant_id, is_active=True).count() for k, m in (("branches", Branch), ("registers", Register))}


def change(tenant, *, user, reason: str, plan=None, cycle: str | None = None, new: dict | None = None, preview=False, today=None) -> dict:
    """Changes the plan, how it is paid, or what is bought on top of it, and invoices what is owed now. `preview` only says how much."""
    from apps.platform.services.limits import plan_limit
    today = today or business_date()
    with transaction.atomic():
        sub = Subscription.objects.select_for_update(of=("self",)).select_related("plan").get(tenant=tenant)
        to = plan or sub.plan
        want = extras(sub) | {k: v for k, v in (new or {}).items() if v is not None}
        for k, (_, price) in EXTRAS.items():
            if want[k] and getattr(to, price) is None:
                if plan is None or (new or {}).get(k):
                    raise DomainError(code="addon_not_sold", details={"addon": k, "plan": to.code})
                want[k] = 0                    # the new plan includes it or does not sell it
        way = cycle or sub.cycle
        if way == Subscription.Cycle.YEARLY and not to.yearly_months:
            if cycle:
                raise DomainError(code="yearly_not_sold", details={"plan": to.code})
            way = Subscription.Cycle.MONTHLY
        lines, start = added_lines(sub, to, want, today)
        before = {"plan": sub.plan.code, "cycle": sub.cycle, **extras(sub)}
        cut = {k for k in ("branches", "registers") if plan is not None or want[k] < bought(sub, k)}
        sub.plan, sub.cycle = to, way
        for k, (field, _) in EXTRAS.items():
            setattr(sub, field, want[k])
        used = _used(tenant.id) if cut else {}
        for k in sorted(cut):
            limit = plan_limit(sub, k)
            if limit is not None and used[k] > limit:
                raise DomainError(code=f"plan_limit_{k}", details={"limit": limit, "used": used[k], "plan": to.code})
        out = {"now": {"amount": str(_total(lines)), "lines": lines}, "next": {"amount": str(_total(period_lines(sub))), "lines": period_lines(sub)}}
        if preview:
            return out
        sub.save(update_fields=["plan", "cycle", *(f for f, _ in EXTRAS.values()), "updated_at"])
        _pda(sub, user)
        if lines and _total(lines) > 0:
            n = PlatformInvoice.objects.filter(tenant=tenant, kind=PlatformInvoice.Kind.ADDED).count() + 1
            inv = PlatformInvoice.objects.create(
                tenant=tenant, kind=PlatformInvoice.Kind.ADDED, number=f"SUB-{start:%Y%m%d}-{tenant.id:05d}-{n}", plan=to, period_start=start,
                period_end=sub.current_period_end, lines=lines, amount=_total(lines), due_on=today + datetime.timedelta(days=GRACE_DAYS))
            out["invoice"] = inv.number
        after = {"plan": to.code, "cycle": way, **want}
        if after != before:
            audit("platform.subscription_changed", tenant_id=tenant.id, actor=user, obj=sub, reason=reason,
                  data={"before": before, "after": after, "invoice": out.get("invoice")})
    return out


def _pda(sub, user):
    """Handhelds bought on top of a plan without them switch the handheld feature on, and off again when none is left."""
    from apps.features.models import FeatureGrant, PlanFeature
    from apps.features.services import manage
    live = FeatureGrant.objects.filter(tenant_id=sub.tenant_id, feature__code="pda", ended_at__isnull=True).first()
    if sub.extra_pda and not PlanFeature.objects.filter(plan=sub.plan, feature__code="pda").exists():
        if live and live.expires_at is not None:      # a trial would end under a paying customer
            manage.end_grant(sub.tenant, "pda", actor=user, reason=PDA_NOTE)
            live = None
        if live is None:
            manage.grant(sub.tenant, "pda", source="addon", actor=user, note=PDA_NOTE)
    elif live and live.note == PDA_NOTE:
        manage.end_grant(sub.tenant, "pda", actor=user, reason="no handheld in the subscription")


def add_month(d: datetime.date, anchor_day: int | None = None) -> datetime.date:
    """Next month on the anchor day (clamped to the month's length), so a 31st does not drift to the 28th forever."""
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return datetime.date(y, m, min(anchor_day or d.day, calendar.monthrange(y, m)[1]))


def next_end(sub) -> datetime.date:
    """Last day of the period after the current one: a month later, or twelve."""
    d, anchor = sub.current_period_end, period_anchor(sub.current_period_end)
    for _ in range(12 if sub.cycle == Subscription.Cycle.YEARLY and sub.plan.yearly_months else 1):
        d = add_month(d, anchor_day=anchor)
    return d


def period_anchor(period_end: datetime.date) -> int:
    """Renew on the day the current period ends; a period ending on a month's last day renews on each month's last day
    (Jan 31 → Feb 28 → Mar 31), so short months don't pull the date earlier for good. Independent of the trial length."""
    last = calendar.monthrange(period_end.year, period_end.month)[1]
    return 31 if period_end.day == last else period_end.day


def issue_due(today: datetime.date | None = None) -> list[PlatformInvoice]:
    """Invoice every company whose covered period has ended. Idempotent (one invoice per period)."""
    today = today or business_date()
    out = []
    for sub in Subscription.objects.select_related("tenant", "plan").filter(tenant__status__in=BILLABLE,
                                                                             current_period_end__lte=today).exclude(
            trial_closes=True, tenant__status=Tenant.Status.TRIAL):      # nobody agreed to pay yet: close_trials
        with transaction.atomic():
            sub = Subscription.objects.select_for_update().select_related("tenant", "plan").get(id=sub.id)
            while sub.current_period_end <= today:
                start = sub.current_period_end + datetime.timedelta(days=1)
                end, lines = next_end(sub), period_lines(sub)
                inv, created = PlatformInvoice.objects.get_or_create(
                    tenant=sub.tenant, period_start=start, kind=PlatformInvoice.Kind.PERIOD,
                    # number = tenant + period start: unique even when two periods start in the same month
                    defaults={"number": f"SUB-{start:%Y%m%d}-{sub.tenant_id:05d}", "plan": sub.plan, "period_end": end,
                              "lines": lines, "amount": _total(lines), "due_on": start + datetime.timedelta(days=GRACE_DAYS)})
                sub.current_period_end = end
                if created:
                    out.append(inv)
            sub.save(update_fields=["current_period_end", "updated_at"])
    return out


def trial_closes_on(tenant) -> datetime.date | None:
    """The last day of a trial that ends by itself. None for a company we opened, or one with a subscription."""
    sub = getattr(tenant, "subscription", None)
    return sub.current_period_end if sub and sub.trial_closes else None


def close_trials(today: datetime.date | None = None) -> int:
    """Companies opened on the site whose trial is over: their owner still sees everything and adds nothing. Nothing is erased."""
    today = today or business_date()
    n = 0
    for sub in Subscription.objects.filter(trial_closes=True, tenant__status=Tenant.Status.TRIAL, current_period_end__lt=today):
        with transaction.atomic():
            t = Tenant.objects.select_for_update().get(id=sub.tenant_id)
            if t.status != Tenant.Status.TRIAL or not Subscription.objects.filter(id=sub.id, trial_closes=True, current_period_end__lt=today).exists():
                continue
            t.status = Tenant.Status.READ_ONLY
            t.save(update_fields=["status"])
            audit("platform.trial_ended", tenant_id=t.id, obj=t, data={"by": "billing", "trial_end": sub.current_period_end.isoformat()})
            n += 1
    return n


def subscribe(tenant, today: datetime.date | None = None) -> None:
    """Our team recorded that a company opened on the site subscribed. The days it was closed for are not billed."""
    sub = Subscription.objects.select_for_update().get(tenant=tenant)
    if sub.trial_closes:
        sub.trial_closes = False
        sub.current_period_end = max(sub.current_period_end, today or business_date())
        sub.save(update_fields=["trial_closes", "current_period_end", "updated_at"])


REMIND_BEFORE = (1, 7)         # days


def remind_trials(today: datetime.date | None = None) -> int:
    """A message to the owner a week before the trial ends and the day before. Each goes out once."""
    today = today or business_date()
    n = 0
    for sub in Subscription.objects.filter(trial_closes=True, tenant__status=Tenant.Status.TRIAL, current_period_end__gt=today,
                                           current_period_end__lte=today + datetime.timedelta(days=max(REMIND_BEFORE))):
        left = next(d for d in REMIND_BEFORE if (sub.current_period_end - today).days <= d)
        enqueue("platform.trial_reminder", {"tenant": sub.tenant_id, "end": sub.current_period_end.isoformat()},
                dedupe_key=f"trial:{sub.tenant_id}:{sub.current_period_end}:{left}")
        n += 1
    return n


@outbox_handler("platform.trial_reminder")
def send_trial_reminder(ev):
    from apps.notifications import whatsapp
    from apps.platform.services.signup import owner_of
    sub = Subscription.objects.select_related("tenant").filter(tenant_id=ev.payload["tenant"]).first()
    if sub is None or not sub.trial_closes or sub.tenant.status != Tenant.Status.TRIAL or sub.current_period_end.isoformat() != ev.payload["end"]:
        return                         # subscribed, or the date changed, since it was written
    owner = owner_of(sub.tenant_id)
    if owner is None or not whatsapp.platform_available():
        return
    end = f"{sub.current_period_end:%d/%m/%Y}"
    sales = "".join(c for c in (PlatformSettings.get().sales_whatsapp or settings.QASSA["SALES_WHATSAPP"]) if c.isdigit())
    whatsapp.send_platform_text(owner.phone, (
        f"KUW1: تجربتك المجانية تنتهي يوم {end}. بعدها تبقى بياناتك ظاهرة لك، من دون إضافة جديدة عليها حتى تشترك.\nللاشتراك راسلنا: https://wa.me/{sales}"
        if owner.preferred_language == "ar" else
        f"KUW1: your free trial ends on {end}. After that you can still see your data, but nothing new can be added until you subscribe.\nTo subscribe, message us: https://wa.me/{sales}"),
        kind="trial")


def mark_overdue(today: datetime.date | None = None) -> int:
    """Active companies with an unpaid invoice past its due date become past_due (never suspended automatically)."""
    today = today or business_date()
    ids = set(PlatformInvoice.objects.filter(status=PlatformInvoice.Status.ISSUED, due_on__lt=today)
              .values_list("tenant_id", flat=True))
    n = 0
    for t in Tenant.objects.filter(id__in=ids, status__in=[Tenant.Status.ACTIVE, Tenant.Status.TRIAL]):
        t.status = Tenant.Status.PAST_DUE
        t.save(update_fields=["status"])
        audit("platform.tenant_past_due", tenant_id=t.id, obj=t, data={"by": "billing"})
        n += 1
    return n


def record_payment(inv: PlatformInvoice, *, method: str, reference: str, user) -> PlatformInvoice:
    if not reference.strip():
        raise DomainError(code="payment_reference_required")
    with transaction.atomic():
        inv = PlatformInvoice.objects.select_for_update().select_related("tenant").get(id=inv.id)
        if inv.status != PlatformInvoice.Status.ISSUED:
            raise DomainError(code="invoice_not_open", details={"status": inv.status})
        inv.status, inv.paid_at, inv.paid_method, inv.paid_reference, inv.recorded_by = (
            PlatformInvoice.Status.PAID, timezone.now(), method, reference.strip(), user)
        inv.save()
        t = inv.tenant
        still_open = PlatformInvoice.objects.filter(tenant=t, status=PlatformInvoice.Status.ISSUED,
                                                    due_on__lt=business_date()).exists()
        if t.status in (Tenant.Status.PAST_DUE, Tenant.Status.TRIAL) and not still_open:
            t.status = Tenant.Status.ACTIVE
            t.save(update_fields=["status"])
        audit("platform.invoice_paid", tenant_id=t.id, actor=user, obj=inv,
              data={"number": inv.number, "amount": str(inv.amount), "method": method, "reference": inv.paid_reference})
    return inv


def void(inv: PlatformInvoice, *, reason: str, user) -> PlatformInvoice:
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        inv = PlatformInvoice.objects.select_for_update().get(id=inv.id)   # not voiding an invoice paid a moment ago
        if inv.status != PlatformInvoice.Status.ISSUED:
            raise DomainError(code="invoice_not_open", details={"status": inv.status})
        inv.status = PlatformInvoice.Status.VOID
        inv.save(update_fields=["status"])
    audit("platform.invoice_void", tenant_id=inv.tenant_id, actor=user, obj=inv, data={"number": inv.number}, reason=reason)
    return inv
