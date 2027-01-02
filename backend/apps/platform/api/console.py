"""Platform console (owner of the SaaS): dashboard, subscription invoices, support tickets, leads, support access.
Salon side: its own tickets and subscription invoices. Public: the 'contact us' form."""
import datetime
import json
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field, inline_serializer
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money
from apps.platform.models import Lead, Plan, PlatformInvoice, Subscription, SupportAccess, SupportTicket, TicketMessage
from apps.platform.services import billing, shots, tickets
from apps.platform.services.leads import save_lead
from apps.platform.services.signup import REVIEW_AFTER_DAYS
from apps.tenancy.api.base import IsPlatformStaff, TenantAPIView, branch_for
from apps.tenancy.models import Branch, Membership, Tenant

ZERO = Decimal("0.000")
SUPPORT_MINUTES = 60


def _mrr() -> Decimal:
    subs = Subscription.objects.select_related("plan").filter(tenant__status__in=[Tenant.Status.ACTIVE, Tenant.Status.PAST_DUE])
    return money(sum((billing.monthly_value(s) for s in subs), ZERO))


class DashboardView(APIView):
    """Real figures only (no sample data)."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=dict)
    def get(self, request):
        today = business_date()
        by_status = dict(Tenant.objects.values_list("status").annotate(n=Count("id")))
        overdue = PlatformInvoice.objects.filter(status=PlatformInvoice.Status.ISSUED, due_on__lt=today)
        months = []
        d = today.replace(day=1)
        for _ in range(6):
            months.append(d)
            d = (d - datetime.timedelta(days=1)).replace(day=1)
        history = []
        for m in reversed(months):
            end = billing.add_month(m)
            q = PlatformInvoice.objects.filter(period_start__gte=m, period_start__lt=end).exclude(status=PlatformInvoice.Status.VOID)
            history.append({"month": m.isoformat()[:7], "invoiced": str(q.aggregate(s=Sum("amount"))["s"] or ZERO),
                            "collected": str(q.filter(status=PlatformInvoice.Status.PAID).aggregate(s=Sum("amount"))["s"] or ZERO)})
        plans = [{"code": p.code, "name_ar": p.name_ar, "name_en": p.name_en,
                  "tenants": Subscription.objects.filter(plan=p).exclude(tenant__status=Tenant.Status.SUSPENDED).count()}
                 for p in Plan.objects.order_by("sort")]
        renewals = [{"tenant_id": s.tenant_id, "name": s.tenant.name, "status": s.tenant.status, "plan": s.plan.name_ar,
                     "plan_en": s.plan.name_en, "period_end": s.current_period_end}
                    for s in Subscription.objects.select_related("tenant", "plan")
                    .exclude(tenant__status=Tenant.Status.SUSPENDED).order_by("current_period_end")[:6]]
        waiting = [{"id": t.id, "subject": t.subject, "tenant": t.tenant.name, "priority": t.priority, "status": t.status}
                   for t in SupportTicket.objects.select_related("tenant").exclude(status=SupportTicket.Status.CLOSED)[:6]]
        mrr = _mrr()
        return Response({
            "tenants": {k: by_status.get(k, 0) for k in Tenant.Status.values},
            "branches": Branch.unscoped.filter(is_active=True).count(),
            "mrr": str(mrr), "arr": str(mrr * 12),
            "overdue": {"count": overdue.count(), "amount": str(overdue.aggregate(s=Sum("amount"))["s"] or ZERO)},
            "new_leads": Lead.objects.filter(status=Lead.Status.NEW).count(),
            "history": history, "plans": plans, "renewals": renewals, "tickets": waiting,
        })


class SubInvoiceOut(serializers.ModelSerializer):
    tenant_name = serializers.CharField(source="tenant.name")
    plan_name_ar = serializers.CharField(source="plan.name_ar")
    plan_name_en = serializers.CharField(source="plan.name_en")
    overdue = serializers.SerializerMethodField()

    class Meta:
        model = PlatformInvoice
        fields = ["id", "number", "tenant", "tenant_name", "plan_name_ar", "plan_name_en", "period_start", "period_end", "kind", "lines", "amount",
                  "due_on", "status", "overdue", "paid_at", "paid_method", "paid_reference"]

    def get_overdue(self, obj) -> bool:
        return obj.status == PlatformInvoice.Status.ISSUED and obj.due_on < business_date()


class PlatformInvoicesView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(parameters=[OpenApiParameter("status", str), OpenApiParameter("tenant_id", int)], responses=SubInvoiceOut(many=True))
    def get(self, request):
        qs = PlatformInvoice.objects.select_related("tenant", "plan")
        st = request.query_params.get("status")
        if st == "overdue":
            qs = qs.filter(status=PlatformInvoice.Status.ISSUED, due_on__lt=business_date())
        elif st:
            qs = qs.filter(status=st)
        if request.query_params.get("tenant_id"):
            qs = qs.filter(tenant_id=request.query_params["tenant_id"])
        return Response(SubInvoiceOut(qs[:300], many=True).data)

    @extend_schema(request=None, responses=dict)
    def post(self, request):
        """Run billing now (the same job runs every night)."""
        issued = billing.issue_due()
        past_due = billing.mark_overdue()
        audit("platform.billing_run", actor=request.user, data={"issued": len(issued), "past_due": past_due})
        return Response({"issued": len(issued), "past_due": past_due})


class ExtrasIn(serializers.Serializer):
    branches = serializers.IntegerField(min_value=0, max_value=200, required=False)
    registers = serializers.IntegerField(min_value=0, max_value=500, required=False)
    pda = serializers.IntegerField(min_value=0, max_value=500, required=False)


class TenantBillingIn(serializers.Serializer):
    plan_code = serializers.SlugField(required=False)      # only to ask what another plan would cost; the plan is changed on the company itself
    cycle = serializers.ChoiceField(choices=Subscription.Cycle.choices, required=False)
    extras = ExtrasIn(required=False)
    preview = serializers.BooleanField(default=False)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class TenantBillingView(APIView):
    """How a company pays and what it bought on top of its plan. PUT invoices what is owed now; with `preview` it only says how much."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=dict)
    def get(self, request, pk):
        sub = get_object_or_404(Subscription.objects.select_related("plan"), tenant_id=pk)
        return Response(billing_out(sub))

    @extend_schema(request=TenantBillingIn, responses=dict)
    def put(self, request, pk):
        tenant = get_object_or_404(Tenant.objects.filter(subscription__isnull=False), pk=pk)
        s = TenantBillingIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        plan = None
        if v.get("plan_code"):
            plan = Plan.objects.filter(code=v["plan_code"], is_active=True).first()
            if plan is None or not v["preview"]:
                raise DomainError(code="plan_unknown")
        if not v["preview"] and not v["reason"].strip():
            raise DomainError(code="reason_required")
        out = billing.change(tenant, user=request.user, reason=v["reason"], plan=plan, cycle=v.get("cycle"), new=v.get("extras"), preview=v["preview"])
        return Response(out | billing_out(Subscription.objects.select_related("plan").get(tenant=tenant)))


def billing_out(sub) -> dict:
    lines = billing.period_lines(sub)
    return {"cycle": sub.cycle, "yearly_months": sub.plan.yearly_months, "current_period_end": sub.current_period_end, "extras": billing.extras(sub),
            "prices": {k: None if getattr(sub.plan, f) is None else str(getattr(sub.plan, f)) for k, (_, f) in billing.EXTRAS.items()},
            "next_invoice": {"amount": str(billing._total(lines)), "lines": lines}}


class InvoiceActionIn(serializers.Serializer):
    action = serializers.ChoiceField(choices=["pay", "void"])
    method = serializers.ChoiceField(choices=["bank", "knet", "cash", "other"], required=False, default="bank")
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class PlatformInvoiceActionView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=InvoiceActionIn, responses=SubInvoiceOut)
    def post(self, request, pk):
        inv = get_object_or_404(PlatformInvoice.objects.all(), pk=pk)
        s = InvoiceActionIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if v["action"] == "pay":
            inv = billing.record_payment(inv, method=v["method"], reference=v["reference"], user=request.user)
        else:
            inv = billing.void(inv, reason=v["reason"], user=request.user)
        return Response(SubInvoiceOut(PlatformInvoice.objects.select_related("tenant", "plan").get(id=inv.id)).data)


# ---------- support tickets ----------
class MessageOut(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = TicketMessage
        fields = ["id", "from_platform", "author_name", "body", "created_at"]

    def get_author_name(self, obj) -> str:
        return obj.author.full_name or obj.author.email


class TicketOut(serializers.ModelSerializer):
    tenant_name = serializers.CharField(source="tenant.name")
    branch_name_ar = serializers.CharField(source="branch.name_ar", default="")
    branch_name_en = serializers.CharField(source="branch.name_en", default="")
    messages = MessageOut(many=True)
    has_shot = serializers.SerializerMethodField()

    def get_has_shot(self, t) -> bool:
        return bool(t.shot)

    class Meta:
        model = SupportTicket
        fields = ["id", "tenant", "tenant_name", "branch_name_ar", "branch_name_en", "subject", "priority", "status", "details", "has_shot", "created_at", "updated_at",
                  "messages"]


def _full(qs):
    return qs.select_related("tenant", "branch").prefetch_related("messages__author")


CODE = r"^[a-z0-9_.-]{1,60}$"
PAGE = r"^/[a-z_/:-]{0,120}$"      # words only: our pages replace numbers, names and tokens in an address with ":x"


class PageCheckIn(serializers.Serializer):
    id = serializers.RegexField(CODE)
    level = serializers.ChoiceField(choices=["ok", "warn", "bad"])


class SeenErrorIn(serializers.Serializer):
    at = serializers.DateTimeField()
    method = serializers.ChoiceField(choices=["GET", "POST", "PUT", "PATCH", "DELETE"])
    path = serializers.RegexField(PAGE)
    status = serializers.IntegerField(min_value=0, max_value=599)
    code = serializers.RegexField(CODE)


class DetailsIn(serializers.Serializer):
    """What the help button sends by itself. Codes and our own addresses only; anything else is refused, so nothing private slips in."""
    page = serializers.RegexField(PAGE, required=False)
    version = serializers.RegexField(r"^[A-Za-z0-9.+_-]{1,40}$", required=False)
    device = serializers.RegexField(r"^[A-Za-z0-9 .·-]{1,60}$", required=False)
    checks = PageCheckIn(many=True, required=False, max_length=20)
    errors = SeenErrorIn(many=True, required=False, max_length=10)


class TicketIn(serializers.Serializer):
    subject = serializers.CharField(max_length=200)
    body = serializers.CharField(max_length=5000)
    priority = serializers.ChoiceField(choices=SupportTicket.Priority.choices, default="mid")
    branch_id = serializers.IntegerField(required=False, allow_null=True)
    details = DetailsIn(required=False)


class ReplyIn(serializers.Serializer):
    body = serializers.CharField(max_length=5000, required=False, allow_blank=True, default="")
    status = serializers.ChoiceField(choices=SupportTicket.Status.choices, required=False)


class TicketFilter(serializers.Serializer):
    status = serializers.ChoiceField(choices=SupportTicket.Status.choices, required=False)


def _listed(request, qs, most):
    f = TicketFilter(data=request.query_params)
    f.is_valid(raise_exception=True)
    return Response(TicketOut(_full(qs.filter(**f.validated_data))[:most], many=True).data)


def _reply(request, ticket, **who):
    s = ReplyIn(data=request.data)
    s.is_valid(raise_exception=True)
    v = s.validated_data
    if not who["from_platform"] and v.get("status") != SupportTicket.Status.CLOSED:
        v.pop("status", None)   # the company may only close; otherwise its reply reopens the ticket
    ticket = tickets.reply(ticket, request.user, **v, **who)
    return Response(TicketOut(_full(SupportTicket.objects).get(id=ticket.id)).data)


class PlatformTicketsView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(parameters=[TicketFilter], responses=TicketOut(many=True))
    def get(self, request):
        return _listed(request, SupportTicket.objects.all(), 200)


class PlatformTicketReplyView(APIView):
    """Platform answers; whoever asked is told on WhatsApp from the platform number when available."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=ReplyIn, responses=TicketOut)
    def post(self, request, pk):
        return _reply(request, get_object_or_404(SupportTicket.objects.all(), pk=pk), from_platform=True)


class PlatformTicketShotView(APIView):
    """The picture that came with a ticket, for our team. Every opening is in the company's audit log."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk):
        return shots.show(get_object_or_404(SupportTicket.objects.all(), pk=pk), request.user)


class EachPerson(ScopedRateThrottle):
    """Counted for each person: a whole shop is often behind one address."""
    def get_ident(self, request):
        return f"user:{request.user.pk}" if request.user.is_authenticated else super().get_ident(request)


class WritesThrottled(TenantAPIView):
    """Reading is free; what is written here reaches our team's phones."""
    throttle_classes = [EachPerson]
    post_scope = "ticket"

    def get_throttles(self):
        self.throttle_scope = self.post_scope if self.request.method == "POST" else None
        return super().get_throttles()


class MyTicketsView(WritesThrottled):
    """The company's tickets. No permission is required, on purpose: any member may ask for help, a cashier too. What each of them
    sees is decided in services/tickets.py (visible)."""

    @extend_schema(parameters=[TicketFilter], responses=TicketOut(many=True))
    def get(self, request):
        return _listed(request, tickets.visible(request.membership), 100)

    @extend_schema(request=TicketIn, responses={201: TicketOut})
    def post(self, request):
        s = TicketIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch_id = v.pop("branch_id", None)
        # the checked details as JSON holds them: a time is text
        details = json.loads(json.dumps(v.pop("details", {}), default=lambda x: x.isoformat()))
        t = tickets.open_ticket(request.membership.tenant, request.user, **v, details=details, branch=branch_for(request, branch_id) if branch_id else None)
        return Response(TicketOut(_full(SupportTicket.objects).get(id=t.id)).data, status=status.HTTP_201_CREATED)


class MyTicketReplyView(WritesThrottled):
    """No permission is required, for the same reason; someone else's ticket is not found."""

    @extend_schema(request=ReplyIn, responses=TicketOut)
    def post(self, request, pk):
        return _reply(request, get_object_or_404(tickets.visible(request.membership), pk=pk), from_platform=False)


class MyTicketShotView(WritesThrottled):
    """The picture of the page. No permission is required, for the same reason: whoever may see the ticket may see it, and only whoever
    opened the ticket may add it (services/shots.py)."""
    parser_classes = [MultiPartParser]
    post_scope = "ticket_shot"

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk):
        return shots.show(get_object_or_404(tickets.visible(request.membership), pk=pk), request.user)

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses={201: TicketOut})
    def post(self, request, pk):
        t = shots.attach(get_object_or_404(tickets.visible(request.membership), pk=pk), request.user, request.FILES.get("file"))
        return Response(TicketOut(_full(SupportTicket.objects).get(id=t.id)).data, status=status.HTTP_201_CREATED)


class MyInvoicesView(TenantAPIView):
    required_permissions = {"GET": "org.manage"}

    @extend_schema(responses=SubInvoiceOut(many=True))
    def get(self, request):
        return Response(SubInvoiceOut(PlatformInvoice.objects.select_related("tenant", "plan")
                                   .filter(tenant_id=request.tenant_id).exclude(status=PlatformInvoice.Status.VOID)[:36], many=True).data)


# ---------- leads (public 'contact us') ----------
LEAD_SOURCE = ("source_page", "source_referrer", "source_campaign", "source_landing")


class LeadIn(serializers.ModelSerializer):
    website = serializers.CharField(required=False, allow_blank=True, write_only=True)  # honeypot: humans leave it empty

    class Meta:
        model = Lead
        fields = ["salon_name", "contact_name", "phone", "email", "business_type", "branches", "plan_code", "city", "message", "website",
                  "industry", "product", "current_system", "contact_method", "language", *LEAD_SOURCE]


class PublicLeadView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "lead"

    @extend_schema(request=LeadIn, responses={201: dict})
    def post(self, request):
        from apps.customers.services.phone import normalize_phone as normalize
        data = {k: request.data.get(k) for k in request.data}
        for f in (*LEAD_SOURCE, "current_system"):   # extra details never cost us a request
            data[f] = str(data.get(f) or "").replace("\0", "")[:Lead._meta.get_field(f).max_length]
        for f, known in (("industry", Lead.INDUSTRIES), ("product", Lead.PRODUCTS), ("contact_method", Lead.ContactMethod.values), ("language", ("ar", "en"))):
            data[f] = data.get(f) if data.get(f) in known else ""
        s = LeadIn(data=data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        if v.pop("website", ""):
            return Response({"ok": True}, status=status.HTTP_201_CREATED)   # silently drop bots
        v["phone"] = normalize(v["phone"])
        if v["industry"].startswith("salon_"):
            v["business_type"] = v["industry"].removeprefix("salon_")
        if v["industry"] in ("retail", "supermarket", "wholesale"):
            v["business_type"] = "retail"
        if v.get("business_type") not in ("kids", "men", "women", "retail"):
            v["business_type"] = "kids"
        save_lead(v, request.META.get("REMOTE_ADDR"))
        return Response({"ok": True}, status=status.HTTP_201_CREATED)


LeadCompany = inline_serializer("LeadCompany", {
    "id": serializers.IntegerField(), "status": serializers.CharField(), "in_review": serializers.BooleanField(), "slug": serializers.CharField(),
    "wanted_name": serializers.CharField(), "trial_ends": serializers.DateField(allow_null=True), "data_due": serializers.BooleanField()}, allow_null=True)


class LeadOut(serializers.ModelSerializer):
    company = serializers.SerializerMethodField()     # the one its owner opened on the site

    @extend_schema_field(LeadCompany)
    def get_company(self, obj):
        t = obj.tenant
        if t is None:
            return None
        ends, made = billing.trial_closes_on(t), getattr(t, "signup", None)
        return {"id": t.id, "status": t.status, "in_review": t.in_review, "slug": t.slug, "wanted_name": made.wanted_name if made else "", "trial_ends": ends,
                "data_due": bool(ends and t.status == Tenant.Status.READ_ONLY and (business_date() - ends).days >= REVIEW_AFTER_DAYS)}

    class Meta:
        model = Lead
        fields = ["id", "salon_name", "contact_name", "phone", "email", "business_type", "branches", "plan_code", "city",
                  "message", "industry", "product", "current_system", "contact_method", "language", *LEAD_SOURCE, "status", "notes", "created_at", "company"]
        read_only_fields = [f for f in fields if f not in ("status", "notes")]


class PlatformLeadsView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=LeadOut(many=True))
    def get(self, request):
        return Response(LeadOut(Lead.objects.select_related("tenant__subscription", "tenant__signup")[:300], many=True).data)


class PlatformLeadDetailView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=LeadOut, responses=LeadOut)
    def patch(self, request, pk):
        lead = get_object_or_404(Lead.objects.all(), pk=pk)
        s = LeadOut(lead, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        """For good, when the person asks (the privacy policy promises it). The audit row can never be removed, so it
        holds the request's number only, nothing about the person."""
        from apps.platform.services.site_chat import forget_person
        with transaction.atomic():
            lead = get_object_or_404(Lead.objects.select_for_update(), pk=pk)
            lead.delete()
            forget_person(lead.phone)      # what they wrote on WhatsApp goes with the request
            audit("platform.lead_deleted", actor=request.user, object_type="Lead", object_id=pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- support access ----------
class SupportIn(serializers.Serializer):
    reason = serializers.CharField(min_length=10, max_length=300)


class SupportAccessView(APIView):
    """Platform staff open a read-only, time-limited view of one company, with a written reason; audited."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=SupportIn, responses={201: dict})
    def post(self, request, pk):
        tenant = get_object_or_404(Tenant.objects.all(), pk=pk)
        s = SupportIn(data=request.data)
        s.is_valid(raise_exception=True)
        acc = start_access(request.user, tenant, s.validated_data["reason"], SupportAccess.Kind.VIEW, SUPPORT_MINUTES)
        return Response({"tenant_id": tenant.id, "expires_at": acc.expires_at}, status=status.HTTP_201_CREATED)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        n = SupportAccess.objects.filter(staff=request.user, tenant_id=pk, ended_at__isnull=True).update(ended_at=timezone.now())
        if n:
            audit("platform.support_access_ended", tenant_id=pk, actor=request.user, acting_as_support=True)
        return Response(status=status.HTTP_204_NO_CONTENT)


def start_access(user, tenant, reason: str, kind: str, minutes: int) -> SupportAccess:
    """One company at a time: a new access ends the one before."""
    with transaction.atomic():
        SupportAccess.objects.filter(staff=user, ended_at__isnull=True).update(ended_at=timezone.now())
        acc = SupportAccess.objects.create(staff=user, tenant=tenant, reason=reason, kind=kind,
                                           expires_at=timezone.now() + datetime.timedelta(minutes=minutes))
        audit("platform.support_access_started" if kind == SupportAccess.Kind.VIEW else "platform.books_access_started", tenant_id=tenant.id,
              actor=user, obj=tenant, reason=reason, acting_as_support=True, data={"expires_at": acc.expires_at.isoformat()})
    return acc


def may_enter_books(user) -> bool:
    """Appointing and entering are two people's work, and someone of a customer's company never enters another's."""
    return (user.is_platform_accountant and not user.is_platform_staff and not user.is_superuser
            and not Membership.objects.filter(user=user, is_active=True).exists())


def active_support(user, tenant_id=None):
    if not (user and user.is_authenticated):
        return SupportAccess.objects.none()
    kinds = [k for k, may in ((SupportAccess.Kind.VIEW, user.is_platform_staff), (SupportAccess.Kind.BOOKS, may_enter_books(user))) if may]
    if not kinds:
        return SupportAccess.objects.none()
    qs = SupportAccess.objects.select_related("tenant").filter(staff=user, kind__in=kinds, ended_at__isnull=True, expires_at__gt=timezone.now())
    return qs.filter(tenant_id=tenant_id) if tenant_id else qs




class PublicSiteView(APIView):
    """Contact details, headline and trial length for the public site (no secrets)."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses=dict)
    def get(self, request):
        from django.conf import settings

        from apps.platform.models import PlatformSettings
        c = PlatformSettings.get()
        return Response({"whatsapp": c.sales_whatsapp or settings.QASSA["SALES_WHATSAPP"], "email": c.support_email or settings.QASSA["SALES_EMAIL"],
                         "trial_days": c.trial_days, "headline_ar": c.headline_ar, "headline_en": c.headline_en, "sub_ar": c.sub_ar, "sub_en": c.sub_en})


class PlatformSettingsSerializer(serializers.Serializer):
    support_email = serializers.EmailField(required=False, allow_blank=True)
    sales_whatsapp = serializers.CharField(max_length=20, required=False, allow_blank=True)
    lead_numbers = serializers.ListField(child=serializers.CharField(max_length=20, allow_blank=True), max_length=10, required=False)
    support_numbers = serializers.ListField(child=serializers.CharField(max_length=20, allow_blank=True), max_length=10, required=False)
    chat_facts = serializers.CharField(max_length=6000, required=False, allow_blank=True)
    headline_ar = serializers.CharField(max_length=200, required=False, allow_blank=True)
    headline_en = serializers.CharField(max_length=200, required=False, allow_blank=True)
    sub_ar = serializers.CharField(max_length=400, required=False, allow_blank=True)
    sub_en = serializers.CharField(max_length=400, required=False, allow_blank=True)
    trial_days = serializers.IntegerField(min_value=0, max_value=90, required=False)
    klickpay_officer_whatsapp = serializers.CharField(max_length=20, required=False, allow_blank=True)
    cash_limit = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, required=False)
    signup_open = serializers.BooleanField(required=False)
    signup_daily_limit = serializers.IntegerField(min_value=0, max_value=200, required=False)
    signup_check_ready = serializers.SerializerMethodField()      # without it the switch opens nothing

    def get_signup_check_ready(self, obj) -> bool:
        from apps.platform.services.signup import check_ready
        return check_ready()


class PlatformSettingsView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=PlatformSettingsSerializer)
    def get(self, request):
        from apps.platform.models import PlatformSettings
        return Response(PlatformSettingsSerializer(PlatformSettings.get()).data)

    @extend_schema(request=PlatformSettingsSerializer, responses=PlatformSettingsSerializer)
    def patch(self, request):
        from apps.customers.services.phone import normalize_phone
        from apps.platform.models import PlatformSettings
        s = PlatformSettingsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        c = PlatformSettings.get()
        for k in {"lead_numbers", "support_numbers"} & s.validated_data.keys():
            s.validated_data[k] = list(dict.fromkeys(normalize_phone(n) for n in s.validated_data[k] if n))
        for k, v in s.validated_data.items():
            setattr(c, k, normalize_phone(v) if k in {"sales_whatsapp", "klickpay_officer_whatsapp"} and v else v)
        c.save()
        audit("platform.settings", actor=request.user, data={k: str(v) for k, v in s.validated_data.items()})
        return Response(PlatformSettingsSerializer(c).data)


# ---------- conversations on the platform's WhatsApp number ----------
class SiteChatIn(serializers.Serializer):
    on = serializers.BooleanField()


class SiteChatOut(serializers.Serializer):
    on = serializers.BooleanField()
    available = serializers.BooleanField()
    suggestions = serializers.BooleanField()
    numbers = serializers.IntegerField()
    gateway_told = serializers.BooleanField(required=False)      # only in the answer to a switch


class PlatformNumberOut(serializers.ModelSerializer):
    sent_today = serializers.SerializerMethodField()
    wrong_phone = serializers.SerializerMethodField()      # linked to a phone nobody approved: not used
    first = serializers.SerializerMethodField()      # set on the server: cannot be deleted from here

    class Meta:
        from apps.notifications.models import PlatformNumber as model
        fields = ["id", "label", "purpose", "is_active", "per_day", "state", "phone", "checked_at", "sent_today", "first", "wrong_phone"]

    def get_sent_today(self, n) -> int:
        from apps.notifications.numbers import sent_today
        return sent_today(n)

    def get_wrong_phone(self, n) -> bool:
        return n.state == "open" and n.phone != n.approved_phone

    def get_first(self, n) -> bool:
        from apps.notifications.numbers import first_number
        return n.instance_name == first_number()


class PasswordIn(serializers.Serializer):
    password = serializers.CharField(max_length=200, write_only=True, trim_whitespace=False)


class PlatformNumberIn(PasswordIn):
    label = serializers.CharField(max_length=60)
    purpose = serializers.ChoiceField(choices=["codes", "chat"])
    per_day = serializers.IntegerField(min_value=1, max_value=5000, default=200)


class PlatformNumberPatch(PasswordIn):
    label = serializers.CharField(max_length=60, required=False)
    per_day = serializers.IntegerField(min_value=1, max_value=5000, required=False)
    is_active = serializers.BooleanField(required=False)


class NumbersAPIView(APIView):
    """The platform's own WhatsApp numbers (notifications/numbers.py). Staff may look. Whoever holds one of these phones reads the sign-in
    codes it sends, so every change needs a superuser and their password again."""
    permission_classes = [IsPlatformStaff]
    throttle_scope = "mfa"

    def get_throttles(self):
        from apps.core.throttling import AtomicScopedRateThrottle
        return [] if self.request.method == "GET" else [AtomicScopedRateThrottle()]

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method != "GET" and not request.user.is_superuser:
            self.permission_denied(request)

    def confirmed(self, request, serializer=PasswordIn) -> dict:
        s = serializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        if not request.user.check_password(data.pop("password")):
            raise DomainError(code="invalid_credentials")
        return data


class PlatformNumbersView(NumbersAPIView):
    @extend_schema(responses=PlatformNumberOut(many=True))
    def get(self, request):
        from apps.notifications import numbers
        return Response(PlatformNumberOut(numbers.every(), many=True).data)

    @extend_schema(request=PlatformNumberIn, responses={201: PlatformNumberOut})
    def post(self, request):
        from apps.notifications import numbers
        data = self.confirmed(request, PlatformNumberIn)
        with transaction.atomic():
            n = numbers.add(**data)
            audit("platform.wa_number_added", actor=request.user, obj=n, data=data)
        return Response(PlatformNumberOut(n).data, status=201)


class PlatformNumberView(NumbersAPIView):
    @extend_schema(responses=PlatformNumberOut)
    def get(self, request, pk):
        """With its state as the gateway sees it now: the screen asks while the code is being scanned."""
        from apps.notifications import numbers
        from apps.notifications.models import PlatformNumber
        return Response(PlatformNumberOut(numbers.check(get_object_or_404(PlatformNumber, pk=pk))).data)

    @extend_schema(request=PlatformNumberPatch, responses=PlatformNumberOut)
    def patch(self, request, pk):
        from apps.notifications import numbers
        from apps.notifications.models import PlatformNumber
        data = self.confirmed(request, PlatformNumberPatch)
        get_object_or_404(PlatformNumber, pk=pk)
        with transaction.atomic():
            n = numbers.change(pk, **data)
            audit("platform.wa_number_changed", actor=request.user, obj=n, data=data)
        return Response(PlatformNumberOut(n).data)

    @extend_schema(request=PasswordIn, responses={204: None})
    def delete(self, request, pk):
        from apps.notifications import numbers
        from apps.notifications.models import PlatformNumber
        self.confirmed(request)
        get_object_or_404(PlatformNumber, pk=pk)
        n = numbers.remove(pk)
        audit("platform.wa_number_removed", actor=request.user, data={"id": pk, "label": n.label, "purpose": n.purpose})
        return Response(status=204)


class PlatformNumberLinkView(NumbersAPIView):
    """A QR to scan from the number's own phone: whoever scans it links that phone. It is in this answer only."""

    @extend_schema(request=PasswordIn, responses=dict)
    def post(self, request, pk):
        from apps.notifications import numbers
        from apps.notifications.models import PlatformNumber
        self.confirmed(request)
        n = get_object_or_404(PlatformNumber, pk=pk)
        audit("platform.wa_number_link", actor=request.user, obj=n)
        out = numbers.link(n)
        r = Response({**PlatformNumberOut(n).data, "qr": out["qr"]})
        r["Cache-Control"] = "no-store"
        return r


class SiteChatView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=SiteChatOut)
    def get(self, request):
        from apps.platform.services import site_chat
        return Response(site_chat.state())

    @extend_schema(request=SiteChatIn, responses=SiteChatOut)
    def post(self, request):
        from apps.platform.services import site_chat
        s = SiteChatIn(data=request.data)
        s.is_valid(raise_exception=True)
        out = site_chat.switch(s.validated_data["on"])
        audit("platform.site_chat", actor=request.user, data={"on": out["on"]})
        return Response(out)


class SiteChatForgetIn(serializers.Serializer):
    phone = serializers.CharField(max_length=20)


class SiteChatForgetView(APIView):
    """Delete one person's conversation when they ask. The audit row can never be removed, so it does not say whose it was."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=SiteChatForgetIn, responses={200: dict})
    def post(self, request):
        from apps.customers.services.phone import normalize_phone
        from apps.platform.services.site_chat import forget_person
        s = SiteChatForgetIn(data=request.data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            deleted = forget_person(normalize_phone(s.validated_data["phone"]))
            audit("platform.site_chat_forgotten", actor=request.user, data={"deleted": deleted})
        return Response({"deleted": deleted})


class SiteChatHookView(APIView):
    """Called by our WhatsApp gateway only: public address, secret header. No throttle: every message comes from the gateway's one address,
    and a caller without the secret is turned away before anything is read."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(exclude=True)
    def post(self, request):
        from apps.platform.services import site_chat
        if not site_chat.is_ours(request.headers.get(site_chat.HOOK_HEADER, "")):
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        return Response({"result": site_chat.receive(request.data) if isinstance(request.data, dict) else "ignored"})
