"""Offline selling (D-013).

The browser keeps a snapshot of prices, products, packages, coupons, loyalty settings and customers, and sells
from it while the internet is down. Each receipt gets the device's next sequence number and an HMAC-SHA256
signature made with the device's secret. When the connection returns the receipts are posted here in order:

* a receipt is posted at most once (unique uuid, unique device+seq) — resending is safe;
* the signature proves the receipt came unchanged from that registered device;
* the invoice keeps what the customer actually paid: if a coupon, points or a package session were no longer
  valid when the receipt arrived (e.g. used meanwhile on another device), the same amount is kept as a discount
  and the receipt goes to REVIEW for a manager — it is never silently changed or dropped;
* what cannot be posted (stock missing, closed period…) stays in CONFLICT and can be retried after fixing;
* a sale first sent with internet whose answer never came back carries that request's Idempotency-Key as `attempt`: if the
  request did make an invoice, the receipt is joined to it instead of being posted again;
* a missing sequence number means a receipt was lost or deleted from that browser — shown to managers.
"""
import hashlib
import hmac
import json
import logging
import re
import secrets
import uuid as uuidlib
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.money import allocate, money
from apps.features.services import cash
from apps.platform.services.limits import check_limit
from apps.pos.models import LateCash, OfflineSale, PosDevice
from apps.pos.services import late_cash, sales
from apps.tenancy.services.till import switches

PROMO_ERRORS = {"coupon_invalid", "coupon_used_up", "coupon_min_total", "points_insufficient", "points_below_minimum",
                "loyalty_disabled", "points_need_customer", "package_used_up", "package_expired", "package_unknown"}
MAX_AGE = timedelta(days=7)        # an offline receipt older than this is refused (clock tampering / forgotten tablet)


class _Mismatch(Exception):
    def __init__(self, total):
        self.total = total



def _shift_open(branch) -> bool:
    """Whether the branch's shift was open when the snapshot was taken: the offline till does not sell while it is closed."""
    from apps.pos.models import CashSession
    from apps.tenancy.context import get_register
    till = {"register_id": get_register()} if get_register() else {}
    return CashSession.objects.filter(branch=branch, status=CashSession.Status.OPEN, **till).exists()


def _salon_receipt() -> dict:
    """Salon settings the offline till needs: how staff is picked, and whether the receipt names them."""
    from apps.tenancy.models import SalonSettings
    from apps.tenancy.context import get_tenant_id
    from apps.pos.services.sales import cash_limit
    from apps.tenancy.services.training import in_training
    s = SalonSettings.objects.first()
    return {"training": in_training(get_tenant_id()), "staff_assignment": s.staff_assignment if s else "line", "show_staff_on_receipt": s.show_staff_on_receipt if s else True,
            "knet_reference": s.knet_reference if s else True, "cash_limit": str(cash_limit()),
            "cash_rounding": s.cash_rounding if s else False,
            **({k: getattr(s, k) for k in ("receipt_header_ar", "receipt_header_en", "receipt_footer_ar", "receipt_footer_en",
                                           "commercial_registration", "show_customer_on_receipt", "show_payments_on_receipt")} if s else {})}

log = logging.getLogger(__name__)


def canonical(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sign(secret: str, payload: dict) -> str:
    return hmac.new(secret.encode(), canonical(payload), hashlib.sha256).hexdigest()


@transaction.atomic
def register_device(*, branch, name: str, user) -> PosDevice:
    from apps.pos.services.sales import _register
    till = _register(branch)      # the counter this tablet stands at: its offline receipts go to that drawer
    check_limit(branch.tenant_id, "pos_devices", lambda: PosDevice.objects.filter(is_active=True).count())
    d = PosDevice.objects.create(branch=branch, name=name.strip()[:60] or "POS", secret=secrets.token_hex(32), registered_by=user, register=till)
    audit("pos.device_registered", tenant_id=d.tenant_id, actor=user, obj=d, data={"branch": branch.id, "name": d.name})
    return d


def bundle(branch, membership) -> dict:
    """Everything the till needs to sell without internet, priced for today's business day."""
    from apps.catalog.models import Service
    from apps.catalog.services.pricing import price_on
    from apps.core.dates import business_date
    from apps.customers.models import Customer
    from apps.inventory.models import Product, StockLevel
    from apps.loyalty.models import Coupon, CustomerPackage, LoyaltySettings, PackagePlan
    from apps.loyalty.services import points
    from apps.staff.models import StaffMember
    today = business_date()
    services = []
    for s in Service.objects.select_related("category").filter(is_active=True, category__business_type=branch.business_type):
        p = price_on(s, branch.id, today)
        if p is not None or s.open_price:
            services.append({"id": s.id, "name_ar": s.name_ar, "name_en": s.name_en, "price": str(p or "0"), "open_price": s.open_price,
                             "category": s.category.name_ar})
    from apps.pos.services import offline_retail
    shop = offline_retail.bundle(branch, today) if offline_retail.wanted(branch) else None
    stock = dict(StockLevel.objects.filter(branch=branch, warehouse=None).values_list("product_id", "qty"))
    products = [{"id": p.id, "name_ar": p.name_ar, "name_en": p.name_en, "price": str(p.sale_price or "0"), "open_price": p.open_price,
                 "qty": str(stock.get(p.id, 0))}
                for p in Product.objects.filter(Q(sale_price__isnull=False) | Q(open_price=True), is_active=True, kind="retail", track_serial=False)] if shop is None else []
    plans = [{"id": p.id, "name_ar": p.name_ar, "name_en": p.name_en, "price": str(p.price), "sessions": p.sessions, "service_id": p.service_id}
             for p in PackagePlan.objects.select_related("service__category").filter(is_active=True, service__category__business_type=branch.business_type)]
    coupons = [{"code": c.code, "kind": c.kind, "value": str(c.value), "min_total": str(c.min_total),
                "left": None if c.max_uses is None else max(0, c.max_uses - c.used_count)}
               # a code made for one customer, or counted for each customer, needs the server
               for c in Coupon.objects.filter(is_active=True, valid_from__lte=today, valid_to__gte=today, customer=None, per_customer=None).exclude(kind=Coupon.Kind.PROMO)]
    cfg = LoyaltySettings.objects.first()
    pkgs = {}
    for k in CustomerPackage.objects.filter(voided=False, sessions_left__gt=0, expires_on__gte=today):
        pkgs.setdefault(k.customer_id, []).append({"id": k.id, "service_id": k.service_id, "sessions_left": k.sessions_left,
                                                   "session_value": str(k.session_value), "name_ar": k.plan.name_ar if k.plan_id else ""})
    customers = [{"id": c.id, "full_name": c.full_name, "phone": c.phone, "points": points.balance(c) if cfg and cfg.enabled else 0,
                  "packages": pkgs.get(c.id, []), "beneficiaries": [{"id": b.id, "full_name": b.full_name} for b in c.beneficiaries.all()], **({"group": c.group_id} if shop else {})}
                 for c in Customer.objects.prefetch_related("beneficiaries").filter(is_active=True).order_by("-id")[:5000]]
    staff = [{"id": s.id, "name_ar": s.full_name_ar, "name_en": s.full_name_en}
             for s in StaffMember.objects.filter(is_active=True, branch_links__branch=branch).distinct()]
    return {"generated_at": timezone.now().isoformat(), "business_date": today.isoformat(), "branch_id": branch.id,
            "services": services, "products": products, "plans": plans, "coupons": coupons, "staff": staff, "customers": customers,
            "loyalty": {"enabled": bool(cfg and cfg.enabled), "point_value": str(cfg.point_value) if cfg else "0",
                        "min_redeem": cfg.min_redeem if cfg else 0},
            "discount_limit_percent": str(membership.discount_limit_percent),
            "shift_open": _shift_open(branch), **({"retail": shop} if shop else {}), **_salon_receipt(),
            "till_one_press": switches(branch.id)["till_one_press"], "cash_rules": cash.describe(branch),
            **({"cash_limit": "0.000"} if branch.business_type == "retail" else {})}


# what a receipt made offline may say about a line; everything else is decided here
OFFLINE_LINE = {"service_id", "qty", "discount", "staff_id", "product_id", "package_plan_id", "redeem_package_id", "unit_price", "unit_id", "barcode", "offers"}


def _checkout_in(device, p):
    return sales.CheckoutIn(
        branch=device.branch, lines=[sales.LineIn(**{k: v for k, v in x.items() if k in OFFLINE_LINE}) for x in p["lines"]],
        payments=[sales.PaymentIn(**{k: x[k] for k in ("method", "amount", "reference", "method_id", "rounding") if k in x}) for x in p["payments"]], customer_id=p.get("customer_id"), beneficiary_id=p.get("beneficiary_id"),
        coupon_code=p.get("coupon_code", ""), redeem_points=int(p.get("redeem_points") or 0),
        tip=Decimal(str(p.get("tip") or 0)), tip_staff_id=p.get("tip_staff_id"))


def _post(device, sale_payload, at, ref, user, membership):
    """Post the receipt; if a promotion is no longer valid, keep the paid amount as a discount and flag it."""
    expected = money(sale_payload["total"])
    ctx = sales.OfflineCtx(at=at, ref=ref, register_id=device.register_id)
    try:
        with transaction.atomic():
            inv = sales.checkout(_checkout_in(device, sale_payload), user=user, membership=membership, offline=ctx)
            if inv.total != expected:
                raise _Mismatch(inv.total)
            return inv, ctx.flags
    except (DomainError, _Mismatch) as e:
        code = getattr(e, "code", None)
        if isinstance(e, DomainError) and code not in PROMO_ERRORS:
            raise
        reason = code or f"total_differs:{e.total}"
    # fallback: same lines and prices, no coupon / points — the promotion amount becomes a reviewed discount
    p = dict(sale_payload)
    p["coupon_code"], p["redeem_points"] = "", 0
    lines = [dict(x) for x in p["lines"]]
    from apps.core.dates import business_date
    from apps.loyalty.models import CustomerPackage
    day = business_date(at)
    for x in lines:
        x.pop("barcode", None)       # a price label's rounding is inside the paid total, like every other difference here
        if not x.get("redeem_package_id"):
            continue
        pkg = CustomerPackage.objects.filter(id=x["redeem_package_id"], customer_id=p.get("customer_id"), voided=False).first()
        still_ok = pkg is not None and pkg.sessions_left >= Decimal(str(x.get("qty", 1))) and pkg.expires_on >= day
        if not still_ok:
            # the session was used up meanwhile (e.g. on another device): the visit stays free, as charged, for review
            x.pop("redeem_package_id")
            x["discount"] = str(money(Decimal(str(x["unit_price"])) * Decimal(str(x.get("qty", 1)))))
    def net(x):
        return money(Decimal(str(x["unit_price"])) * Decimal(str(x.get("qty", 1)))) - money(Decimal(str(x.get("discount") or 0))) - sum((money(o["amount"]) for o in x.get("offers") or ()), Decimal("0"))
    payable = [x for x in lines if not x.get("redeem_package_id") and net(x) > 0]
    gross = [net(x) for x in payable]
    extra = money(sum(gross, Decimal("0")) - expected)
    if extra < 0 or (extra > 0 and not payable):
        raise DomainError(code="offline_total_invalid")
    if extra > 0:
        for x, share in zip(payable, allocate(extra, gross)):
            x["discount"] = str(money(Decimal(str(x.get("discount") or 0)) + share))
    p["lines"] = lines
    ctx = sales.OfflineCtx(at=at, ref=ref, register_id=device.register_id, flags=[f"promotion_not_honoured:{reason}"])
    with transaction.atomic():
        inv = sales.checkout(_checkout_in(device, p), user=user, membership=membership, offline=ctx)
        if inv.total != expected:
            raise DomainError(code="offline_total_invalid", details={"server": str(inv.total), "paid": str(expected)})
    return inv, ctx.flags


class AttemptRunning(Exception):
    """The first request of this sale is still being worked on: the receipt stays on the device and is sent again."""


ATTEMPT_STUCK = timedelta(minutes=10)      # a request that has not finished by then was cut off with its server


def _first_attempt(device: PosDevice, payload: dict, *, checked=False):
    """What became of the online request this receipt repeats: its invoice, or None when it made none. From here on that key
    is taken, so a copy of the request still on its way cannot sell the same goods again. `checked`: a manager has looked and
    asks for the receipt to be posted although the request's end is not known."""
    from apps.core.models import IdempotencyRecord as Rec
    from apps.pos.models import Invoice
    key = payload.get("attempt")
    if not key:
        return None
    rec, new = Rec.objects.get_or_create(tenant_id=device.tenant_id, key=key, defaults={
        "method": "POST", "path": "offline", "request_hash": "offline", "state": Rec.State.DONE, "status_code": 409, "response_body": {}})
    if new or rec.path == "offline":
        return None
    if rec.state == Rec.State.IN_PROGRESS:
        if rec.created_at > timezone.now() - ATTEMPT_STUCK:
            raise AttemptRunning
        if checked:
            Rec.objects.filter(id=rec.id).update(path="offline", request_hash="offline", state=Rec.State.DONE, status_code=409, response_body={})
            return None
        # cut off half way: nobody can tell from here whether it sold, so a manager looks before it is posted
        raise DomainError(code="attempt_unknown")
    inv = Invoice.objects.filter(id=(rec.response_body or {}).get("id"), branch_id=device.branch_id).first() if rec.path.endswith("/pos/checkout") else None
    if inv is None or OfflineSale.objects.filter(invoice=inv).exists():
        raise DomainError(code="attempt_unknown")
    return inv


def _joined(inv, payload) -> list[str]:
    """How the receipt differs from the invoice it is joined to. Nothing is posted for the difference, so a manager looks at it."""
    from apps.inventory.models import ProductUnit
    factors = dict(ProductUnit.objects.filter(id__in=[x["unit_id"] for x in payload["lines"] if x.get("unit_id")]).values_list("id", "factor"))
    sold, said, paid, claimed = Counter(), Counter(), Counter(), Counter()
    for x in inv.lines.all():
        sold[(x.service_id, x.product_id, x.package_plan_id, x.redeemed_package_id, x.unit_factor if x.product_id else 1)] += x.qty
    for x in payload["lines"]:
        factor = factors.get(x["unit_id"], 0) if x.get("unit_id") else 1
        said[(x.get("service_id"), x.get("product_id"), x.get("package_plan_id"), x.get("redeem_package_id"), factor)] += Decimal(str(x.get("qty", 1)))
    for x in inv.payments.filter(direction="in"):
        paid[(x.method, x.custom_method_id)] += x.amount
    for x in payload["payments"]:
        claimed[(x["method"], x.get("method_id"))] += money(x["amount"])
    same_total = inv.total == money(payload["total"])
    flags = [] if same_total else [f"first_total_differs:{inv.total}"]
    return flags + [f for f, same in (("first_goods_differ", sold == said), ("first_payment_differs", paid == claimed if same_total else set(paid) == set(claimed)),
                                      ("first_customer_differs", inv.customer_id == payload.get("customer_id"))) if not same]


def receive(device: PosDevice, item: dict, *, user, membership) -> OfflineSale:
    """Store and post one offline receipt. Idempotent on uuid."""
    payload = item["payload"]
    if not hmac.compare_digest(sign(device.secret, payload), str(item.get("signature", ""))):
        raise DomainError(code="offline_signature_invalid")
    sale_uuid = uuidlib.UUID(str(payload["uuid"]))
    seq = int(payload["seq"])
    at = datetime.fromisoformat(payload["created_at"])
    if timezone.is_naive(at):
        raise DomainError(code="offline_time_invalid")
    now = timezone.now()
    if at > now + timedelta(minutes=5) or at < now - MAX_AGE:
        raise DomainError(code="offline_time_invalid")
    if payload.get("attempt") and not (isinstance(payload["attempt"], str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", payload["attempt"])):
        raise DomainError(code="offline_payload_invalid")      # refused before anything of it is stored
    ref = f"OFF-{device.id}-{seq}"
    # One transaction, device row locked: concurrent syncs of the same receipt wait, then find it posted.
    # If anything below fails, the invoice is rolled back with it — never an invoice without its receipt row.
    with transaction.atomic():
        PosDevice.objects.select_for_update().get(id=device.id)
        existing = OfflineSale.objects.filter(uuid=sale_uuid).first()
        if existing:
            return existing
        if OfflineSale.objects.filter(device=device, seq=seq).exists():
            raise DomainError(code="offline_seq_reused")
        status, flags, error, inv, first = OfflineSale.Status.SYNCED, [], "", None, None
        from apps.tenancy.models import Tenant
        live_at = Tenant.objects.values_list("live_at", flat=True).get(id=device.tenant_id)
        try:
            if live_at and at <= live_at:
                # sold while practising, sent after going live: not posted, but shown to a manager rather than dropped,
                # in case the tablet's clock was behind and the sale was real
                flags = ["training_sale"]
            else:
                first = _first_attempt(device, payload)
                if first is not None:
                    inv, flags = first, _joined(first, payload)
                else:
                    with transaction.atomic():
                        inv, flags = _post(device, payload, at, ref, user, membership)
            if flags:
                status = OfflineSale.Status.REVIEW
        except DomainError as e:
            status, error = OfflineSale.Status.CONFLICT, (e.code or "error")[:60]
        except IntegrityError:       # the books refused it: kept for a manager, and the receipts after it go on
            log.exception("offline receipt %s was refused by the database", ref)
            status, error = OfflineSale.Status.CONFLICT, "offline_refused"
        sale = OfflineSale.objects.create(device=device, uuid=sale_uuid, seq=seq, created_at_client=at, payload=payload,
                                          signature=item["signature"], status=status, flags=flags, error=error, invoice=inv, cashier=user)
        if first is None:      # joined to a sale made with internet: its cash was in the drawer's count like any other
            _settle_cash(sale, user)
    audit("pos.offline_sale", tenant_id=sale.tenant_id, actor=user, obj=sale,
          data={"ref": ref, "status": sale.status, "flags": sale.flags, "error": error, "invoice": inv.number if inv else None})
    return sale


def _settle_cash(sale, user) -> None:
    """Cash of a drawer already counted: matched with its overage, or left for a second person (services/late_cash.py)."""
    late = late_cash.settle(sale, user)
    if late and late.status == LateCash.Status.MATCHED:   # explained: nothing left to look at, unless something else differed
        sale.flags = [f for f in sale.flags if f != late_cash.FLAG]
        sale.status = OfflineSale.Status.REVIEW if sale.flags else OfflineSale.Status.SYNCED
        sale.save(update_fields=["flags", "status"])


def approve_cash(sale: OfflineSale, *, user) -> OfflineSale:
    with transaction.atomic():
        late_cash.approve(sale, user=user)
        sale = OfflineSale.objects.select_for_update().get(id=sale.id)
        if sale.status == OfflineSale.Status.REVIEW and set(sale.flags) == {late_cash.FLAG}:
            sale = acknowledge(sale, user=user)
    return sale


def retry(sale: OfflineSale, *, user, membership) -> OfflineSale:
    with transaction.atomic():
        sale = OfflineSale.objects.select_for_update().select_related("device__branch").get(id=sale.id)   # double click = one invoice
        if sale.status != OfflineSale.Status.CONFLICT:
            raise DomainError(code="offline_not_conflict")
        return _retry_locked(sale, user, membership)


def _retry_locked(sale, user, membership):
    try:
        with transaction.atomic():
            first = _first_attempt(sale.device, sale.payload, checked=True)
            inv, flags = (first, _joined(first, sale.payload)) if first is not None else _post(
                sale.device, sale.payload, sale.created_at_client, f"OFF-{sale.device_id}-{sale.seq}", user, membership)
            OfflineSale.objects.filter(id=sale.id).update(invoice=inv, flags=flags, error="",
                                                          status=OfflineSale.Status.REVIEW if flags else OfflineSale.Status.SYNCED)
            sale.refresh_from_db()
            if first is None:
                _settle_cash(sale, user)
    except AttemptRunning:
        raise DomainError(code="idempotency_in_progress")
    except (DomainError, IntegrityError) as e:
        OfflineSale.objects.filter(id=sale.id).update(error=(getattr(e, "code", None) or "offline_refused")[:60])
        sale.refresh_from_db()
        return sale
    audit("pos.offline_sale_retried", tenant_id=sale.tenant_id, actor=user, obj=sale, data={"status": sale.status})
    return sale


def acknowledge(sale: OfflineSale, *, user) -> OfflineSale:
    if sale.status != OfflineSale.Status.REVIEW:
        raise DomainError(code="offline_not_review")
    if LateCash.objects.filter(sale=sale, status=LateCash.Status.PENDING).exists():
        raise DomainError(code="late_cash_waiting")
    OfflineSale.objects.filter(id=sale.id).update(status=OfflineSale.Status.SYNCED, reviewed_by=user, reviewed_at=timezone.now())
    audit("pos.offline_sale_reviewed", tenant_id=sale.tenant_id, actor=user, obj=sale, data={"flags": sale.flags})
    sale.refresh_from_db()
    return sale


def gaps(device: PosDevice) -> list[int]:
    """Sequence numbers never received: receipts lost or deleted from that browser."""
    seqs = sorted(OfflineSale.objects.filter(device=device).values_list("seq", flat=True))
    if not seqs:
        return []
    have = set(seqs)
    live_at = device.tenant.live_at
    # receipts from before going live were erased on purpose: count from the first one received since
    first = seqs[0] if live_at and device.created_at < live_at else 1
    return [n for n in range(first, seqs[-1] + 1) if n not in have][:100]
