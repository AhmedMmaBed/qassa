"""What the management app tells people: decisions that wait for them, work given to them, stock running low, a day that ended.

Nothing here runs inside a sale or any other request that writes: a task looks every two minutes at what is waiting and writes one
alert for each. A broken alert can therefore never stop a till. Who sees an alert is worked out when it is read, with the same
permissions, features, branches and places as the screen it opens."""
import logging
from dataclasses import dataclass
from datetime import timedelta

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.core.dates import business_date
from apps.notifications.models import Alert, AlertPreference, AlertRead
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership, Tenant

log = logging.getLogger("qassa.alerts")
KEEP = timedelta(days=60)


@dataclass(frozen=True)
class Kind:
    severity: str
    any_of: tuple[str, ...]
    features: tuple[str, ...]
    ar: str      # for the phone's notification: no numbers, no names
    en: str
    placed: bool = False     # only for people who handle that place


KINDS = {
    "approval.request": Kind("action", ("inventory.order.approve",), ("management_app", "purchase_orders"), "طلب شراء ينتظر موافقتك", "A purchase request waits for you"),
    "approval.order": Kind("action", ("inventory.order.approve",), ("management_app", "purchase_orders"), "أمر شراء ينتظر موافقتك", "A purchase order waits for you"),
    "approval.transfer": Kind("action", ("inventory.transfer.approve",), ("management_app", "stock_transfers"), "تحويل مخزون ينتظر موافقتك", "A stock transfer waits for you", True),
    "approval.count": Kind("action", ("inventory.count.approve",), ("management_app", "stocktaking"), "جرد ينتظر موافقتك", "A stock count waits for you", True),
    "approval.drawer": Kind("urgent", ("cash.variance.approve",), ("management_app",), "وردية أُغلقت بفرق وتنتظر قرارك", "A shift closed with a difference and waits for you"),
    "order.new": Kind("urgent", ("orders.manage",), ("management_app", "ecommerce"), "طلب جديد من المتجر الإلكتروني", "A new order from the online shop"),
    "task.mine": Kind("action", ("inventory.view",), ("pda",), "لديك مهمة جديدة في المخزن", "You have a new stock task"),
    "stock.low": Kind("info", ("inventory.view",), ("management_app", "product_catalogue"), "منتجات وصلت إلى حد إعادة الطلب", "Products reached their reorder level"),
    "day.summary": Kind("info", ("cash.variance.approve",), ("management_app",), "ملخص أمس جاهز", "Yesterday's summary is ready"),
    # a finding of apps/reporting/insights.py, with that finding's own permissions (a test compares them); its name says which
    "insight.expiry": Kind("action", ("inventory.view",), ("management_app", "insights", "expiry"), "بضاعة قد تنتهي قبل بيعها", "Goods may expire unsold", True),
    "insight.cost_up": Kind("info", ("inventory.order", "inventory.order.approve", "report.view.cost_profit"), ("management_app", "insights"), "أسعار شراء زادت", "Purchase prices went up"),
    "insight.margin": Kind("action", ("report.view.cost_profit",), ("management_app", "insights"), "منتجات تحتاج مراجعة السعر", "Products whose price needs a look"),
    "insight.returns": Kind("action", ("cash.variance.approve", "report.view.cost_profit"), ("management_app", "insights"), "مرتجعات تحتاج نظرة", "Returns worth a look"),
    "insight.drawer": Kind("action", ("cash.variance.approve",), ("management_app", "insights"), "الصندوق يحتاج نظرة", "The drawer needs a look"),
}
TOLD_WHEN_URGENT = ("expiry", "cost_up", "margin")       # the others whenever there is something to show


# ---------- reading ----------
def allowed_kinds(membership, usable: set[str]) -> list[str]:
    may = membership.permissions()
    return [k for k, v in KINDS.items() if usable.issuperset(v.features) and not may.isdisjoint(v.any_of)]


def visible(membership, usable: set[str]):
    """The alerts this member may see now. An unsaved membership (someone of the platform helping) sees none."""
    if membership.pk is None:
        return Alert.objects.none()
    kinds, branches, places = allowed_kinds(membership, usable), membership.branch_ids(), membership.place_ids()
    qs = (Alert.objects.filter(kind__in=kinds, created_at__gte=membership.created_at).filter(Q(member=None) | Q(member=membership))
          .exclude(by_user_ids__contains=[membership.user_id]))
    if branches is not None:
        qs = qs.filter(Q(branch=None) | Q(branch__in=branches))
    if places is not None:
        qs = qs.exclude(Q(kind__in=[k for k in kinds if KINDS[k].placed]) & (Q(place=None) | ~Q(place__in=places)))
    return qs


def for_reader(membership, usable: set[str]):
    """Without what they muted, and with `read` on each."""
    pref = AlertPreference.objects.filter(user=membership.user).first()
    return visible(membership, usable).exclude(kind__in=pref.muted if pref else []).annotate(read=Exists(AlertRead.objects.filter(alert=OuterRef("pk"), user=membership.user)))


def unread(membership, usable: set[str]):
    return for_reader(membership, usable).filter(read=False, settled_at=None)


# ---------- writing ----------
def _waiting() -> dict[str, list[dict]]:
    """Everything open in every company, by kind: the same documents, in the same states, as the approvals screen (a test compares them)."""
    from apps.inventory.models import PurchaseOrder, PurchaseRequest, StockCount, StockTask, StockTransfer
    from apps.orders.models import Order
    from apps.pos.models import CashSession

    def row(o, branch_id, at, by, number, place=None, member_id=None):
        return {"tenant_id": o.tenant_id, "object_id": o.id, "branch_id": branch_id, "at": at, "by": sorted({b for b in by if b}), "number": number, "place": place, "member_id": member_id}
    return {
        "approval.request": [row(o, o.branch_id, o.created_at, [o.created_by_id], o.number) for o in PurchaseRequest.unscoped.filter(status="requested")],
        "approval.order": [row(o, o.branch_id, o.submitted_at or o.created_at, [o.submitted_by_id or o.created_by_id], o.number) for o in PurchaseOrder.unscoped.filter(status="submitted")],
        "approval.transfer": [row(o, o.from_branch_id, o.requested_at, [o.requested_by_id], o.number, o.from_warehouse_id or 0) for o in StockTransfer.unscoped.filter(status="requested")],
        "approval.count": [row(o, o.branch_id, o.submitted_at, [o.submitted_by_id], o.number, o.warehouse_id or 0) for o in StockCount.unscoped.filter(status="review")],
        "approval.drawer": [row(o, o.branch_id, o.closed_at, [o.opened_by_id, o.closed_by_id], f"#{o.z_number or o.id}") for o in CashSession.unscoped.filter(variance_status="pending")],
        "order.new": [row(o, o.branch_id, o.created_at, [], o.number) for o in Order.unscoped.filter(status="new")],
        "task.mine": [row(o, o.branch_id, o.created_at, [o.created_by_id], "", None, o.assigned_to_id) for o in StockTask.unscoped.filter(status="open", assigned_to__isnull=False)],
    }


def _write(tenant_id: int, rows: list[Alert]) -> list[Alert]:
    """New ones only: the same thing is told once, however often it is looked at."""
    have = set(Alert.unscoped.filter(tenant_id=tenant_id, dedupe_key__in=[a.dedupe_key for a in rows]).values_list("dedupe_key", flat=True))
    new = [a for a in rows if a.dedupe_key not in have]
    Alert.unscoped.bulk_create(new, ignore_conflicts=True)
    return list(Alert.unscoped.filter(tenant_id=tenant_id, dedupe_key__in=[a.dedupe_key for a in new]))


def scan(now=None) -> int:
    from apps.features.services.resolve import anywhere
    from apps.notifications import push
    now, by_tenant, n = now or timezone.now(), {}, 0
    for kind, rows in _waiting().items():
        for r in rows:
            by_tenant.setdefault(r["tenant_id"], []).append((kind, r))
    open_kinds = [k for k in KINDS if k.startswith("approval.") or k in ("task.mine", "order.new")]
    with_open = set(Alert.unscoped.filter(settled_at=None, kind__in=open_kinds).values_list("tenant_id", flat=True))
    for tenant_id in set(by_tenant) | with_open:
        try:
            with tenant_context(tenant_id):
                usable, now_waiting, rows = anywhere(tenant_id), set(), []
                for kind, r in by_tenant.get(tenant_id, []):
                    key = f"{kind}:{r['object_id']}:{r['at'].isoformat() if r['at'] else ''}:{r['member_id'] or ''}"
                    now_waiting.add(key)
                    if usable.issuperset(KINDS[kind].features):
                        rows.append(Alert(tenant_id=tenant_id, kind=kind, severity=KINDS[kind].severity, branch_id=r["branch_id"], place=r["place"], member_id=r["member_id"],
                                          by_user_ids=r["by"], object_id=r["object_id"], data={"number": r["number"], "at": r["at"].isoformat() if r["at"] else None}, dedupe_key=key))
                Alert.objects.filter(settled_at=None, kind__in=open_kinds).exclude(dedupe_key__in=now_waiting).update(settled_at=now)
                new = _write(tenant_id, rows)
                # what was already old when it was first seen (the first run after an update) stays inside the app
                fresh = (now - timedelta(hours=24)).isoformat()
                push.queue([a for a in new if (a.data.get("at") or "") >= fresh])
                n += len(new)
        except Exception:  # noqa: BLE001 — one company's trouble must not silence the others
            log.exception("alerts of company %s", tenant_id)
    return n


def daily(today=None) -> int:
    """In the morning: one line for the day that ended, one for each branch with goods to order again. Old alerts go."""
    from apps.features.services.resolve import anywhere
    from apps.notifications import push
    from apps.pos.models import Invoice
    from apps.pos.services.stock_levels import low_stock
    from apps.tenancy.models import Branch
    today, n = today or business_date(), 0
    yesterday = today - timedelta(days=1)
    for t in Tenant.objects.exclude(status__in=[Tenant.Status.SUSPENDED, Tenant.Status.READ_ONLY]):
        try:
            with tenant_context(t.id):
                Alert.objects.filter(created_at__lt=timezone.now() - KEEP).delete()
                usable, rows = anywhere(t.id), []

                def add(kind, branch_id=None, **data):
                    if usable.issuperset(KINDS[kind].features):
                        rows.append(Alert(tenant_id=t.id, kind=kind, severity=KINDS[kind].severity, branch_id=branch_id, data=data, dedupe_key=f"{kind}:{branch_id or 0}:{today}"))
                if "management_app" not in usable:
                    continue
                if Invoice.objects.filter(business_date=yesterday).exists():
                    add("day.summary", date=str(yesterday))
                if "product_catalogue" in usable:
                    for b in Branch.objects.filter(is_active=True):
                        if count := low_stock([b.id])["low"]:
                            add("stock.low", b.id, count=count)
                new = _write(t.id, rows)
                push.queue(new)
                n += len(new)
        except Exception:  # noqa: BLE001
            log.exception("daily alerts of company %s", t.id)
        try:
            n += findings(t.id, today)
        except Exception:  # noqa: BLE001 — a finding that fails never holds back the day's summary
            log.exception("findings of company %s", t.id)
    return n


def findings(tenant_id: int, today) -> int:
    """What the insights found in each branch, at most once a week each. A count and nothing else: the figures are on the screen it opens."""
    from apps.features.services.resolve import anywhere
    from apps.notifications import push
    from apps.reporting.core import Ctx
    from apps.reporting.insights import INSIGHTS, URGENT
    from apps.tenancy.models import Branch
    year, week, _ = today.isocalendar()
    with tenant_context(tenant_id):
        usable, rows = anywhere(tenant_id), []
        kinds = [k for k, v in KINDS.items() if k.startswith("insight.") and usable.issuperset(v.features)]
        if not kinds:
            return 0
        for b in Branch.objects.filter(is_active=True):
            keys = {k: f"{k}:{b.id}:{year}-{week}" for k in kinds}
            told = set(Alert.objects.filter(dedupe_key__in=keys.values()).values_list("dedupe_key", flat=True))
            ctx = Ctx(today, today, [b.id], cost=True)
            for k, key in keys.items():
                if key in told:
                    continue
                code = k.removeprefix("insight.")
                f = INSIGHTS[code].fn(ctx)
                if f.rows and (f.level == URGENT or code not in TOLD_WHEN_URGENT):
                    rows.append(Alert(tenant_id=tenant_id, kind=k, severity=KINDS[k].severity, branch_id=b.id, data={"count": len(f.rows) + f.more}, dedupe_key=key))
        new = _write(tenant_id, rows)
        push.queue(new)
        return len(new)


def readers(alert) -> list[Membership]:
    """Everyone who would find it in their app and did not mute it. Called inside the company's context."""
    from apps.features.services.resolve import anywhere
    usable = anywhere(alert.tenant_id)
    return [m for m in Membership.objects.select_related("role", "user").filter(tenant_id=alert.tenant_id, is_active=True, user__is_active=True)
            if unread(m, usable).filter(pk=alert.pk).exists()]
