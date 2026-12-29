"""Customer app, beside booking: the wallet (cards, gift cards, coupons, credit), past visits and their rating, notices, and the
customer's own details. Everything here is the signed-in customer's own: ids from the app are looked up among theirs only."""
import secrets
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import DecimalField, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.booking.models import Appointment
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.customers.api.app import AppView, me_payload
from apps.customers.models import Customer
from apps.customers.services import crm
from apps.features.services import resolve
from apps.loyalty.models import Coupon, CustomerPackage, LoyaltyMembership, LoyaltyProgram, PointsEntry, Promotion
from apps.loyalty.services import engine, points
from apps.loyalty.services.promotions import room
from apps.notifications.auto import settings_for
from apps.notifications.models import Feedback
from apps.pos.models import GiftCard, Invoice, StoreCreditEntry
from apps.pos.services import gift_cards
from apps.pos.services.sales import coupon_refusal, invoice_state

ZERO = Decimal("0.000")
PAGE = 20
RATE_WITHIN = timedelta(days=60)
SOON = timedelta(days=14)         # something of theirs is about to end


# ---------------- wallet ----------------
def _program(p) -> dict:
    from apps.loyalty.api.rewards import _public_rules
    return {"program_id": p.id, "kind": p.kind, "name_ar": p.name_ar, "name_en": p.name_en, "rules": _public_rules(p)}


def _target(p) -> int:
    """How many stamps or points bring the reward; 0 when the programme does not say."""
    key = {LoyaltyProgram.Kind.STAMP: "stamps_target", LoyaltyProgram.Kind.POINTS: "reward_points"}.get(p.kind)
    return int((p.rules or {}).get(key) or 0) if key else 0


def _have(m) -> int:
    return m.stamps_balance if m.program.kind == LoyaltyProgram.Kind.STAMP else m.points_balance


def _live_programs():
    return LoyaltyProgram.objects.filter(status=LoyaltyProgram.Status.PUBLISHED, is_active=True).order_by("id")


def _cards(c) -> tuple[list, list]:
    """The customer's cards, and the programmes they can still join."""
    if not engine.rewards_enabled(c.tenant_id):
        return [], []
    mine = list(LoyaltyMembership.objects.select_related("program").filter(customer=c, program__in=_live_programs()).order_by("id"))
    cards = [{**_program(m.program), "number": m.number, "status": m.status, "stamps": m.stamps_balance, "points": m.points_balance, "tier": m.tier,
              "target": _target(m.program), "reward_ready": 0 < _target(m.program) <= _have(m)} for m in mine]
    return cards, [_program(p) for p in _live_programs().exclude(id__in=[m.program_id for m in mine])]


def _gift_cards(c, usable) -> list:
    if "gift_cards" not in usable:
        return []
    out = []
    for g in GiftCard.objects.filter(customer=c).exclude(status=GiftCard.Status.VOID).order_by("-id")[:50]:
        given = bool(g.recipient)        # what someone else has left on a present is not shown to who bought it
        left = gift_cards.balance(g)
        if left <= 0 and not given:
            continue
        out.append({"id": g.id, "last4": g.last4, "amount": str(g.amount), "balance": None if given else str(left), "recipient": g.recipient,
                    "expires_on": g.expires_on.isoformat() if g.expires_on else None,
                    "state": "blocked" if g.status == GiftCard.Status.BLOCKED else "expired" if gift_cards.expired_on(g) else "active"})
    return out


def _coupons(c, usable) -> list:
    """Coupons made for this customer alone. The general ones are the shop's to announce."""
    if "coupons" not in usable:
        return []
    today = business_date()
    rows = Coupon.objects.select_related("promotion").filter(customer=c, is_active=True, valid_to__gte=today).order_by("valid_to", "id")[:50]
    return [{"id": k.id, "code": k.code, "kind": k.kind, "value": str(k.value), "min_total": str(k.min_total), "valid_to": k.valid_to.isoformat(),
             "name_ar": k.promotion.name_ar if k.promotion_id else "", "name_en": k.promotion.name_en if k.promotion_id else ""}
            for k in rows if coupon_refusal(k, c, today, "promotions" in usable) is None]


def _credit(c, usable) -> Decimal | None:
    if "store_credit" not in usable:
        return None
    return money(StoreCreditEntry.objects.filter(customer=c).aggregate(s=Sum("amount"))["s"] or ZERO)


def _owed(c) -> Decimal:
    states = (invoice_state(i) for i in Invoice.objects.filter(customer_id__in=c.all_ids, is_credit=True))
    return money(sum((max(s["balance"], ZERO) for s in states), ZERO))


def _offers(c, usable) -> list:
    """Offers running today that this customer could get without a code."""
    if "promotions" not in usable:
        return []
    today, group = business_date(), c.group_id if "customer_groups" in usable else None
    rows = (Promotion.objects.filter(is_active=True, needs_code=False).filter(Q(valid_from__isnull=True) | Q(valid_from__lte=today))
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today)).order_by("-priority", "id"))
    return [{"id": p.id, "name_ar": p.name_ar, "name_en": p.name_en, "valid_to": p.valid_to.isoformat() if p.valid_to else None, "branches": p.branches}
            for p in rows if (not p.customer_groups or group in p.customer_groups) and (not p.limited or (left := room(p, c)) is None or left > 0)][:20]


class WalletView(AppView):
    @extend_schema(responses=dict)
    def get(self, request):
        c, usable = request.customer, resolve.anywhere(request.tenant.id)
        cards, joinable = _cards(c)
        cfg = points.settings_for()
        history = PointsEntry.objects.filter(customer=c).order_by("-id")[:20] if cfg and cfg.enabled else []
        credit = _credit(c, usable)
        return Response({
            "cards": cards, "joinable": joinable, "gift_cards": _gift_cards(c, usable), "coupons": _coupons(c, usable), "offers": _offers(c, usable),
            "store_credit": str(credit) if credit is not None else None, "owed": str(_owed(c)),
            "points_min": cfg.min_redeem if cfg and cfg.enabled else None,
            "points_history": [{"kind": e.kind, "points": e.points, "at": e.created_at.isoformat()} for e in history]})


class JoinProgramView(AppView):
    """The signed-in customer takes a card in a published programme. Asking twice gives the same card."""
    @extend_schema(request=None, responses=dict)
    def post(self, request, pk):
        from apps.loyalty.api.rewards import _enroll
        if not engine.rewards_enabled(request.tenant.id):
            raise DomainError(code="loyalty_disabled_tenant")
        _enroll(get_object_or_404(_live_programs(), pk=pk), request.customer)
        return Response({"cards": _cards(request.customer)[0]})


# ---------------- visits ----------------
def _visits(c):
    return Invoice.objects.filter(customer_id__in=c.all_ids).annotate(back=Coalesce(Sum("credit_notes__total"), ZERO, output_field=DecimalField()))


def _ratings(c, invoices, on: bool) -> dict:
    """{invoice id: its rating, or None when it can still be rated}. Absent: it cannot be rated."""
    asked = dict(Feedback.objects.filter(invoice__in=invoices).values_list("invoice_id", "rating"))
    since = timezone.now() - RATE_WITHIN
    out = {}
    for i in invoices:
        if asked.get(i.id) is not None:
            out[i.id] = asked[i.id]
        elif (on or i.id in asked) and i.issued_at >= since and not 0 < i.total <= i.back:      # everything came back: nothing to rate
            out[i.id] = None
    return out


class VisitsView(AppView):
    """What the customer bought, newest first. Amounts are the invoice's own."""
    @extend_schema(parameters=[OpenApiParameter("before", int, description="Invoices older than this id")], responses=dict)
    def get(self, request):
        c, qs = request.customer, _visits(request.customer)
        before = request.query_params.get("before", "")
        if before.isdecimal():
            qs = qs.filter(id__lt=int(before))
        rows = list(qs.select_related("branch").prefetch_related("lines").order_by("-id")[:PAGE + 1])
        page, rated = rows[:PAGE], _ratings(c, rows[:PAGE], settings_for(request.tenant.id).feedback)
        return Response({"next": page[-1].id if len(rows) > PAGE else None, "items": [{
            "id": i.id, "number": i.number, "date": i.business_date.isoformat(), "branch_ar": i.branch.name_ar, "branch_en": i.branch.name_en,
            "total": str(i.total), "returned": str(money(i.back)), "owed": str(max(invoice_state(i)["balance"], ZERO)) if i.is_credit else "0.000",
            "points_redeemed": i.points_redeemed, "rating": rated.get(i.id), "can_rate": i.id in rated and rated[i.id] is None,
            "lines": [{"name_ar": ln.name_ar, "name_en": ln.name_en, "qty": f"{ln.qty.normalize():f}", "total": str(ln.line_total)} for ln in i.lines.all()]}
            for i in page]})


class VisitRateIn(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class RateVisitView(AppView):
    """One rating for a visit, the same record the WhatsApp link fills."""
    @extend_schema(request=VisitRateIn, responses=dict)
    def post(self, request, pk):
        s = VisitRateIn(data=request.data)
        s.is_valid(raise_exception=True)
        c = request.customer
        inv = get_object_or_404(_visits(c), pk=pk)
        cfg = settings_for(request.tenant.id)
        rated = _ratings(c, [inv], cfg.feedback)
        if inv.id not in rated:
            raise DomainError(code="feedback_closed")
        try:
            with transaction.atomic():
                fb, _ = Feedback.objects.get_or_create(invoice=inv, defaults={"customer": inv.customer, "branch_id": inv.branch_id, "token": secrets.token_urlsafe(18)})
        except IntegrityError:           # the WhatsApp request was written at the same moment
            fb = Feedback.objects.get(invoice=inv)
        v = s.validated_data
        if not Feedback.objects.filter(id=fb.id, rating__isnull=True).update(rating=v["rating"], comment=v["comment"].strip(), rated_at=timezone.now()):
            raise DomainError(code="feedback_already_rated")
        return Response({"rating": v["rating"], "review_url": cfg.google_review_url if v["rating"] >= 4 else ""})


# ---------------- notices ----------------
def notices(c, usable) -> list:
    """What the customer should know now, worked out when it is read. `key` names one happening, so the app can remember what was seen."""
    now, today = timezone.now(), business_date()
    out = [{"key": f"booking:{a.id}:{int(a.starts_at.timestamp())}", "kind": "booking", "at": timezone.localtime(a.starts_at).isoformat()}
           for a in Appointment.objects.filter(customer=c, status=Appointment.Status.BOOKED, starts_at__gte=now, starts_at__lte=now + timedelta(days=2)).order_by("starts_at")]
    for k in _cards(c)[0]:
        if k["reward_ready"] and k["status"] == LoyaltyMembership.Status.ACTIVE:
            have = k["stamps"] if k["kind"] == LoyaltyProgram.Kind.STAMP else k["points"]
            out.append({"key": f"reward:{k['number']}:{have // k['target']}", "kind": "reward", "name_ar": k["name_ar"], "name_en": k["name_en"], "reward": k["rules"].get("reward") or ""})
    for p in CustomerPackage.objects.select_related("plan").filter(customer=c, voided=False, sessions_left__gt=0, expires_on__gte=today, expires_on__lte=today + SOON):
        out.append({"key": f"package:{p.id}", "kind": "package_ending", "name_ar": p.plan.name_ar, "name_en": p.plan.name_en, "n": p.sessions_left, "on": p.expires_on.isoformat()})
    for g in _gift_cards(c, usable):
        if g["state"] == "active" and g["balance"] is not None and g["expires_on"] and g["expires_on"] <= (today + SOON).isoformat():
            out.append({"key": f"gift:{g['id']}:{g['expires_on']}", "kind": "gift_ending", "last4": g["last4"], "on": g["expires_on"]})
    for e in PointsEntry.objects.filter(customer=c, kind=PointsEntry.Kind.GIFT, created_at__gte=now - SOON).order_by("-id"):
        out.append({"key": f"points:{e.id}", "kind": "points_gift", "n": e.points})
    if c.marketing_opt_in:         # offers only for who asked for them
        out += [{"key": f"coupon:{k['id']}", "kind": "coupon", "code": k["code"], "on": k["valid_to"]} for k in _coupons(c, usable)]
    recent = list(_visits(c).filter(issued_at__gte=now - SOON).order_by("-id")[:3])
    rated = _ratings(c, recent, settings_for(c.tenant_id).feedback)
    out += [{"key": f"rate:{i.id}", "kind": "rate", "visit": i.id, "on": i.business_date.isoformat()} for i in recent if i.id in rated and rated[i.id] is None]
    return out


class NoticesView(AppView):
    @extend_schema(responses=dict)
    def get(self, request):
        return Response({"items": notices(request.customer, resolve.anywhere(request.tenant.id))})


# ---------------- the customer's own details ----------------
class ProfileIn(serializers.Serializer):
    full_name = serializers.CharField(max_length=120, required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    preferred_language = serializers.ChoiceField(choices=["ar", "en"], required=False)
    whatsapp_opt_in = serializers.BooleanField(required=False)
    marketing_opt_in = serializers.BooleanField(required=False)


def profile_payload(c) -> dict:
    return {**me_payload(c), "email": c.email, "whatsapp_opt_in": c.whatsapp_opt_in, "marketing_opt_in": c.marketing_opt_in}


class ProfileView(AppView):
    """The phone is not changed here: it is how they sign in, and a new one would need its own code."""
    when_read_only = True

    @extend_schema(responses=dict)
    def get(self, request):
        return Response(profile_payload(request.customer))

    @extend_schema(request=ProfileIn, responses=dict)
    def post(self, request):
        s = ProfileIn(data=request.data)
        s.is_valid(raise_exception=True)
        if not request.tenant.writable and any(k not in ("whatsapp_opt_in", "marketing_opt_in") or v for k, v in s.validated_data.items()):
            raise DomainError(code="salon_read_only")        # only saying no to messages is still taken
        with transaction.atomic():
            c = Customer.objects.select_for_update().get(id=request.customer.id)
            changed = {k: v for k, v in s.validated_data.items() if getattr(c, k) != v}
            if changed:
                if "full_name" in changed:
                    c.beneficiaries.filter(relation="self", full_name=c.full_name).update(full_name=changed["full_name"])
                for k, v in changed.items():
                    setattr(c, k, v)
                c.save(update_fields=list(changed))
                for field, channel in (("whatsapp_opt_in", "service"), ("marketing_opt_in", "marketing")):
                    if field in changed:
                        crm.consent(c, channel, changed[field], "customer")
                audit("customer.updated_by_self", tenant_id=c.tenant_id, obj=c, data={"fields": sorted(changed)})
        return Response(profile_payload(c))
