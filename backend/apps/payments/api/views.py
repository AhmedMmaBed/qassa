"""Salon, public, webhook and platform endpoints for KlickPay online payments (D-017)."""
from django.utils import timezone
import json
import secrets

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.files import secure_file_response
from apps.core.secrets import decrypt, encrypt
from apps.core.services.infra import idempotent
from apps.core.throttling import AtomicScopedRateThrottle as ScopedRateThrottle
from apps.payments.models import GatewayAccount, KycDocument, KycDocumentType, OnlinePayment, OnlineRefund
from apps.payments.services import kyc, links
from apps.tenancy.api.base import IsPlatformStaff, TenantAPIView, branch_for
from apps.tenancy.context import tenant_context


def webhook_url(acc) -> str:
    return f"{settings.QASSA['PUBLIC_ADMIN_URL'].rstrip('/')}/api/v1/payments/klickpay/webhook/{acc.webhook_token}" if acc.webhook_token else ""


def doc_out(d):
    return None if d is None else {"id": d.id, "status": d.status, "note": d.note, "name": d.original_name,
                                   "uploaded_at": d.uploaded_at, "reviewed_at": d.reviewed_at}


def checklist_out(acc=None):
    return [{"type": {"id": t.id, "code": t.code, "stage": t.stage, "name_ar": t.name_ar, "name_en": t.name_en, "help_ar": t.help_ar,
                      "help_en": t.help_en, "required": t.required}, "doc": doc_out(d)} for t, d in kyc.checklist(acc)]


def contract_out(acc):
    return {"name": acc.contract_name, "sent_at": acc.contract_sent_at} if acc.contract_sent_at else None


def op_out(op):
    from apps.payments.services.refunds import refundable
    return {"id": op.id, "reference": op.reference, "purpose": op.purpose, "invoice": op.invoice.number if op.invoice_id else "",
            "invoice_id": op.invoice_id, "appointment_id": op.appointment_id, "amount": str(op.amount),
            "refundable": str(refundable(op)) if op.status == "paid" else "0.000",
            "refunds": [{"id": r.id, "amount": str(r.amount), "status": r.status, "detail": r.detail, "created_at": r.created_at} for r in op.refunds.all()],
            "status": op.status, "method": op.method, "detail": op.detail, "payment_url": op.payment_url,
            "created_at": op.created_at, "settled_at": op.settled_at,
            "customer": (op.invoice.customer.full_name if op.invoice and op.invoice.customer_id
                         else op.appointment.customer.full_name if op.appointment and op.appointment.customer_id else "")}


# ---------- salon ----------
class DepositIn(serializers.Serializer):
    deposit_mode = serializers.ChoiceField(choices=["off", "fixed", "percent"], required=False)
    deposit_value = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, required=False)
    deposit_refund_hours = serializers.IntegerField(min_value=0, max_value=168, required=False)
    deposit_hold_minutes = serializers.IntegerField(min_value=5, max_value=120, required=False)

    def validate(self, d):
        if d.get("deposit_mode") == "percent" and d.get("deposit_value", 0) > 100:
            raise serializers.ValidationError({"deposit_value": "max 100"})
        return d


def deposit_out(acc):
    return {"mode": acc.deposit_mode, "value": str(acc.deposit_value), "refund_hours": acc.deposit_refund_hours,
            "hold_minutes": acc.deposit_hold_minutes}


class AccountView(TenantAPIView):
    """The salon's KlickPay account: where the opening stands, the documents checklist, and the booking-deposit policy."""
    required_permissions = {"GET": "org.manage", "PATCH": "org.manage"}
    closed_in_review = ("PATCH",)

    @extend_schema(request=DepositIn, responses=dict)
    def patch(self, request):
        s = DepositIn(data=request.data)
        s.is_valid(raise_exception=True)
        acc = kyc.account()
        for k, v in s.validated_data.items():
            setattr(acc, k, v)
        acc.save()
        audit("payments.deposit_policy", tenant_id=request.tenant_id, actor=request.user, obj=acc, data={k: str(v) for k, v in s.validated_data.items()})
        return Response({"deposit": deposit_out(acc)})

    @extend_schema(responses=dict)
    def get(self, request):
        acc = kyc.account()
        return Response({"deposit": deposit_out(acc), "status": acc.status, "review_note": acc.review_note, "active": acc.status == GatewayAccount.Status.ACTIVE,
                         "submitted_at": acc.submitted_at, "activated_at": acc.activated_at, "checklist": checklist_out(acc),
                         "contract": contract_out(acc)})


class ContractFileView(TenantAPIView):
    """The contract the platform uploaded, for the salon to download and sign."""
    required_permissions = {"GET": "org.manage"}

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request):
        acc = kyc.account()
        if not acc.contract_file:
            _not_found()
        return secure_file_response(acc.contract_file.open("rb"), filename=acc.contract_name)


class KycUploadView(TenantAPIView):
    parser_classes = [MultiPartParser]
    required_permissions = {"POST": "org.manage"}
    closed_in_review = ("POST",)

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request):
        f = request.FILES.get("file")
        if f is None:
            raise DomainError(code="kyc_file_type")
        d = kyc.upload(request.data.get("doc_type"), f, request.user)
        audit("payments.kyc_uploaded", tenant_id=request.tenant_id, actor=request.user, obj=d, data={"type": d.doc_type.code})
        return Response(doc_out(d), status=201)


class KycSubmitView(TenantAPIView):
    required_permissions = {"POST": "org.manage"}
    closed_in_review = ("POST",)

    @extend_schema(request=None, responses=dict)
    def post(self, request):
        acc = kyc.submit(request.user)
        audit("payments.kyc_submitted", tenant_id=request.tenant_id, actor=request.user, obj=acc)
        return Response({"status": acc.status})


class KycFileView(TenantAPIView):
    required_permissions = {"GET": "org.manage"}

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk):
        d = get_object_or_404(KycDocument.objects.all(), pk=pk)
        return secure_file_response(d.file.open("rb"), filename=d.original_name)


class OnlinePaymentsView(TenantAPIView):
    required_permissions = {"GET": "pos.invoices.view"}

    @extend_schema(responses=dict)
    def get(self, request):
        qs = OnlinePayment.objects.select_related("invoice__customer", "appointment__customer").prefetch_related("refunds").order_by("-id")
        allowed = request.membership.branch_ids()
        if allowed is not None:
            qs = qs.filter(Q(invoice__branch_id__in=allowed) | Q(appointment__branch_id__in=allowed))
        if request.query_params.get("invoice"):
            qs = qs.filter(invoice_id=request.query_params["invoice"])
        return Response([op_out(o) for o in qs[:200]])


class PayLinkIn(serializers.Serializer):
    send = serializers.BooleanField(default=False)


class InvoicePayLinkView(TenantAPIView):
    """Issue (or reuse) a KlickPay link for the invoice balance; optionally send it from the salon's WhatsApp number."""
    required_permissions = {"POST": "pos.sell"}
    closed_in_review = ("POST",)

    @extend_schema(request=PayLinkIn, responses=dict)
    def post(self, request, pk):
        from apps.notifications import whatsapp
        from apps.pos.api.views import _invoice
        s = PayLinkIn(data=request.data)
        s.is_valid(raise_exception=True)
        inv = _invoice(request, pk)
        op = links.create_invoice_link(inv, request.user)
        lang = inv.customer.preferred_language
        text = (f"أهلاً {inv.customer.full_name.split(' ')[0]}، هذا رابط دفع الفاتورة {inv.number} بمبلغ {op.amount} د.ك:\n{op.payment_url}" if lang == "ar"
                else f"Hi {inv.customer.full_name.split(' ')[0]}, here is the payment link for invoice {inv.number} ({op.amount} KWD):\n{op.payment_url}")
        sent = False
        if s.validated_data["send"] and inv.customer.whatsapp_opt_in:
            try:
                whatsapp.send_text(inv.customer.phone, text, kind="pay_link", preview=f"pay link {inv.number}")
                sent = True
            except DomainError:
                sent = False
        return Response({**op_out(op), "sent": sent, "text": text, "phone": inv.customer.phone})


class RefundIn(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    reason = serializers.CharField(max_length=200)


class InvoiceOnlineRefundView(TenantAPIView):
    """Send money back to the card/KNET it came from. First issue the return (credit note) without a cash refund: the
    invoice then owes the customer; this refunds up to that, from the invoice's online payments."""
    required_permissions = {"POST": "pos.return"}

    @extend_schema(request=RefundIn, responses=dict)
    def post(self, request, pk):
        from apps.pos.api.views import _invoice
        from apps.payments.services import refunds
        s = RefundIn(data=request.data)
        s.is_valid(raise_exception=True)
        inv = _invoice(request, pk)
        with refunds.one_at_a_time(inv):
            return self._refund(request, inv, s.validated_data)

    def _refund(self, request, inv, v):
        from apps.pos.services.sales import owed_to_customer
        from apps.payments.services import refunds
        owed, amount = owed_to_customer(inv), v["amount"]
        if amount <= 0 or amount > owed:
            raise DomainError(code="refund_more_than_owed", details={"owed": str(max(owed, 0))})
        out, left = [], amount
        idem = request.headers.get("Idempotency-Key", "")
        for op in OnlinePayment.objects.filter(invoice=inv, status="paid").order_by("-id"):
            part = min(left, refunds.refundable(op))
            if part > 0:
                key = f"{idem}:{op.id}" if idem else ""
                out.append(refunds.request(op, part, reason=v["reason"], user=request.user, idempotency_key=key))
                left -= part
            if left <= 0:
                break
        if left > 0 and not out:
            raise DomainError(code="refund_no_online_payment")
        return Response({"refunds": [{"id": r.id, "amount": str(r.amount), "status": r.status, "detail": r.detail} for r in out],
                         "not_refunded": str(left)})


class RefundDecisionIn(serializers.Serializer):
    action = serializers.ChoiceField(choices=["done", "not_done", "again"])
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def validate(self, d):
        if d["action"] == "done" and not d["reference"]:
            raise serializers.ValidationError({"reference": "required"})
        if d["action"] == "not_done" and not d["note"]:
            raise serializers.ValidationError({"note": "required"})
        return d


class RefundDecisionView(TenantAPIView):
    """A refund KlickPay never answered: someone checks it at KlickPay and records what happened. It moves money in
    the books, so it is for whoever manages the KlickPay account, and not for the platform's accountant."""
    required_permissions = {"POST": "org.manage"}

    @extend_schema(request=RefundDecisionIn, responses=dict)
    @idempotent
    def post(self, request, pk):
        from apps.payments.services import refunds
        r = get_object_or_404(OnlineRefund.objects.select_related("online_payment__invoice", "online_payment__appointment"), pk=pk)
        op = r.online_payment
        branch_for(request, (op.invoice or op.appointment).branch_id)
        s = RefundDecisionIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        r = refunds.decide(r, v["action"], user=request.user, reference=v["reference"], note=v["note"])
        return Response({"id": r.id, "status": r.status, "detail": r.detail})


# ---------- public ----------
class PublicPayResultView(APIView):
    """The page KlickPay redirects to: shows the state and asks for a server-side check (never trusts the redirect)."""
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"

    @extend_schema(responses=dict)
    def get(self, request, ref):
        op = OnlinePayment.unscoped.select_related("invoice", "tenant").filter(reference=ref).first()
        if op is None:
            _not_found()
        with tenant_context(op.tenant_id):
            if op.status in OnlinePayment.PAYABLE:
                from apps.core.services.infra import enqueue
                import time
                enqueue("klickpay.confirm", {"online_payment_id": op.id}, tenant_id=op.tenant_id,
                        dedupe_key=f"op:{op.id}:check:{int(time.time()) // 20}")
            return Response({"status": op.status, "amount": str(op.amount), "invoice": op.invoice.number if op.invoice_id else "",
                             "purpose": op.purpose, "salon": op.tenant.name, "retail": op.tenant.default_business_type == "retail"})


def _not_found():
    e = DomainError(code="payment_not_found")
    e.status_code = 404
    raise e


@csrf_exempt
@require_POST
def klickpay_webhook(request, token):
    """Signed with the salon's own webhook secret (HMAC-SHA256 over the raw body). Answers fast; work goes to the outbox."""
    acc = GatewayAccount.unscoped.filter(webhook_token=token).first()
    if acc is None:
        return HttpResponse(status=404)
    raw = request.body
    if not links.verify(raw, request.headers.get("X-KlickPay-Signature", ""), request.headers.get("X-KlickPay-Timestamp", ""),
                        decrypt(acc.webhook_secret_enc)):
        return HttpResponse("signature", status=401)
    try:
        body = json.loads(raw)
        assert isinstance(body, dict)
    except (ValueError, AssertionError):
        return HttpResponse("body", status=400)
    return JsonResponse({"result": links.accept_webhook(acc, body, request.headers.get("X-KlickPay-Event", ""))})


# ---------- platform ----------
class PlatformAccountsView(APIView):
    """Every salon's KlickPay opening status, for the platform team acting as KlickPay's agent."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=dict, operation_id="platform_payments_accounts_list")
    def get(self, request):
        from apps.tenancy.models import Tenant
        accs = {a.tenant_id: a for a in GatewayAccount.unscoped.all()}
        docs = {r["tenant_id"]: r for r in KycDocument.unscoped.filter(is_current=True).values("tenant_id").annotate(
            n=Count("id"), rejected=Count("id", filter=Q(status="rejected")), accepted=Count("id", filter=Q(status="accepted")))}
        out = []
        for t in Tenant.objects.order_by("name"):
            a = accs.get(t.id)
            d = docs.get(t.id, {})
            out.append({"tenant_id": t.id, "tenant": t.name, "slug": t.slug, "status": a.status if a else "not_started",
                        "environment": a.environment if a else "staging", "docs": d.get("n", 0), "accepted": d.get("accepted", 0),
                        "rejected": d.get("rejected", 0), "has_credentials": bool(a and a.client_id and a.client_secret_enc),
                        "commission_percent": str(a.commission_percent) if a else "0.00",
                        "commission_fixed": str(a.commission_fixed) if a else "0.000", "submitted_at": a.submitted_at if a else None})
        return Response({"accounts": out, "required_types": KycDocumentType.objects.filter(is_active=True).count()})


class AccountAdminIn(serializers.Serializer):
    status = serializers.ChoiceField(choices=GatewayAccount.Status.choices, required=False)
    review_note = serializers.CharField(max_length=500, required=False, allow_blank=True)
    environment = serializers.ChoiceField(choices=GatewayAccount.Env.choices, required=False)
    client_id = serializers.CharField(max_length=200, required=False, allow_blank=True)
    client_secret = serializers.CharField(max_length=500, required=False, allow_blank=True, write_only=True)
    merchant_token = serializers.CharField(max_length=200, required=False, allow_blank=True)
    commission_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False)
    commission_fixed = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0, required=False)
    new_webhook_secret = serializers.BooleanField(default=False)


class PlatformAccountView(APIView):
    permission_classes = [IsPlatformStaff]

    def _out(self, acc, secret=None):
        with tenant_context(acc.tenant_id):
            return {"tenant_id": acc.tenant_id, "status": acc.status, "review_note": acc.review_note, "environment": acc.environment,
                    "client_id": acc.client_id, "has_secret": bool(acc.client_secret_enc), "merchant_token": acc.merchant_token,
                    "commission_percent": str(acc.commission_percent), "commission_fixed": str(acc.commission_fixed),
                    "webhook_url": webhook_url(acc), "has_webhook_secret": bool(acc.webhook_secret_enc),
                    **({"webhook_secret": secret} if secret else {}), "checklist": checklist_out(acc),
                    "contract": contract_out(acc), "sent_to_officer_at": acc.sent_to_officer_at}

    @extend_schema(responses=dict)
    def get(self, request, tenant_id):
        with tenant_context(tenant_id):
            return Response(self._out(kyc.account()))

    @extend_schema(request=AccountAdminIn, responses=dict)
    def patch(self, request, tenant_id):
        from django.utils import timezone
        s = AccountAdminIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        with tenant_context(tenant_id):
            acc = kyc.account()
            for k in ("review_note", "environment", "client_id", "merchant_token", "commission_percent", "commission_fixed"):
                if k in v:
                    setattr(acc, k, v[k].strip() if isinstance(v[k], str) else v[k])
            if v.get("client_secret"):
                acc.client_secret_enc = encrypt(v["client_secret"].strip())
            secret = None
            if v["new_webhook_secret"]:
                secret = secrets.token_urlsafe(32)        # shown once, to be set at KlickPay (/webhooks/config)
                acc.webhook_secret_enc, acc.webhook_token = encrypt(secret), acc.webhook_token or secrets.token_urlsafe(24)
            if "status" in v:
                if v["status"] == GatewayAccount.Status.ACTIVE and not (acc.client_id and acc.client_secret_enc and acc.webhook_secret_enc):
                    raise DomainError(code="gateway_incomplete")
                if v["status"] == GatewayAccount.Status.ACTIVE and not kyc.contract_ok(acc):
                    raise DomainError(code="contract_not_signed")
                if v["status"] == GatewayAccount.Status.NEEDS_CHANGES and not (v.get("review_note") or acc.review_note):
                    raise DomainError(code="kyc_note_required")
                if v["status"] == GatewayAccount.Status.ACTIVE and acc.status != GatewayAccount.Status.ACTIVE:
                    acc.activated_at = timezone.now()
                acc.status = v["status"]
            acc.save()
            audit("platform.gateway_account", tenant_id=tenant_id, actor=request.user, obj=acc,
                  data={k: str(x) for k, x in v.items() if k != "client_secret"} | {"secret_changed": bool(v.get("client_secret"))})
            return Response(self._out(acc, secret))


class ReviewIn(serializers.Serializer):
    accept = serializers.BooleanField()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PlatformKycReviewView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=ReviewIn, responses=dict)
    def post(self, request, pk):
        s = ReviewIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = get_object_or_404(KycDocument.unscoped.all(), pk=pk, is_current=True)
        with tenant_context(d.tenant_id):
            kyc.review(d, s.validated_data["accept"], s.validated_data["note"])
            acc = kyc.account()
            if not s.validated_data["accept"] and acc.status == GatewayAccount.Status.UNDER_REVIEW:
                # the salon sees exactly which document to fix; a rejected signed contract goes back to signing
                acc.status = (GatewayAccount.Status.CONTRACT if d.doc_type.stage == KycDocumentType.Stage.CONTRACT
                              else GatewayAccount.Status.NEEDS_CHANGES)
                acc.save(update_fields=["status", "updated_at"])
            audit("platform.kyc_review", tenant_id=d.tenant_id, actor=request.user, obj=d,
                  data={"accept": s.validated_data["accept"], "note": s.validated_data["note"]})
            return Response({**doc_out(d), "account_status": acc.status})


class PlatformKycFileView(APIView):
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk):
        d = get_object_or_404(KycDocument.unscoped.all(), pk=pk)
        audit("platform.kyc_viewed", tenant_id=d.tenant_id, actor=request.user, obj=d)
        return secure_file_response(d.file.open("rb"), filename=d.original_name)


class PlatformPaymentsReportView(APIView):
    """Per salon for a month: successful and failed online payments, and the platform's commission on the successful ones."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(responses=dict)
    def get(self, request):
        import datetime
        from decimal import Decimal
        from apps.core.money import money
        from apps.tenancy.models import Tenant
        m = request.query_params.get("month") or timezone.localdate().strftime("%Y-%m")
        try:
            y, mo = map(int, m.split("-"))
            start = datetime.date(y, mo, 1)
        except ValueError:
            raise DomainError(code="month_invalid")
        end = datetime.date(y + (mo == 12), mo % 12 + 1, 1)
        rows = {r["tenant_id"]: r for r in OnlinePayment.unscoped.filter(created_at__date__gte=start, created_at__date__lt=end)
                .values("tenant_id").annotate(
                    paid_n=Count("id", filter=Q(status="paid")), paid=Sum("amount", filter=Q(status="paid")),
                    failed_n=Count("id", filter=Q(status__in=["declined", "failed", "voided"])),
                    failed=Sum("amount", filter=Q(status__in=["declined", "failed", "voided"])),
                    pending_n=Count("id", filter=Q(status="created")), review_n=Count("id", filter=Q(status="review")))}
        from apps.payments.models import OnlineRefund
        refunded = dict(OnlineRefund.unscoped.filter(status="success", settled_at__date__gte=start, settled_at__date__lt=end)
                        .values("tenant_id").annotate(s=Sum("amount")).values_list("tenant_id", "s"))
        accs = {a.tenant_id: a for a in GatewayAccount.unscoped.all()}
        names = dict(Tenant.objects.values_list("id", "name"))
        out, tot = [], {"paid": Decimal(0), "commission": Decimal(0), "paid_n": 0, "failed_n": 0}
        for tid in sorted(set(rows) | {t for t, a in accs.items() if a.status == "active"}, key=lambda x: names.get(x, "")):
            r, a = rows.get(tid, {}), accs.get(tid)
            paid = money(r.get("paid") or 0)
            pct, fixed = (a.commission_percent, a.commission_fixed) if a else (Decimal(0), Decimal(0))
            comm = money(paid * pct / 100 + fixed * (r.get("paid_n") or 0))
            out.append({"tenant_id": tid, "tenant": names.get(tid, ""), "paid_count": r.get("paid_n", 0), "paid_amount": str(paid),
                        "failed_count": r.get("failed_n", 0), "failed_amount": str(money(r.get("failed") or 0)),
                        "pending_count": r.get("pending_n", 0), "review_count": r.get("review_n", 0),
                        "refunded_amount": str(money(refunded.get(tid) or 0)),
                        "commission_percent": str(pct), "commission_fixed": str(fixed), "commission": str(comm)})
            tot["paid"] += paid; tot["commission"] += comm; tot["paid_n"] += r.get("paid_n", 0); tot["failed_n"] += r.get("failed_n", 0)
        return Response({"month": m, "rows": out, "totals": {k: (str(money(v)) if isinstance(v, Decimal) else v) for k, v in tot.items()}})


class PlatformContractView(APIView):
    """Upload KlickPay's contract for the salon to sign (POST, multipart) or download it (GET)."""
    permission_classes = [IsPlatformStaff]
    parser_classes = [MultiPartParser]

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request, tenant_id):
        f = request.FILES.get("file")
        if f is None:
            raise DomainError(code="kyc_file_type")
        with tenant_context(tenant_id):
            acc = kyc.send_contract(kyc.account(), f, request.user)
            audit("platform.contract_sent", tenant_id=tenant_id, actor=request.user, obj=acc, data={"name": acc.contract_name})
            return Response({"status": acc.status, "contract": contract_out(acc)})

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, tenant_id):
        with tenant_context(tenant_id):
            acc = kyc.account()
            if not acc.contract_file:
                _not_found()
            return secure_file_response(acc.contract_file.open("rb"), filename=acc.contract_name)


class SendToOfficerView(APIView):
    """Send KlickPay's accounts officer the salon's documents on WhatsApp: revocable links that open each file
    for 48 hours (F5). Re-sending supersedes any earlier links. From the platform number when it is connected;
    otherwise the ready message comes back to send by hand."""
    permission_classes = [IsPlatformStaff]

    @extend_schema(request=None, responses=dict)
    def post(self, request, tenant_id):
        from django.utils import timezone
        from apps.notifications import whatsapp
        from apps.platform.models import PlatformSettings
        from apps.tenancy.models import Tenant
        phone = PlatformSettings.get().klickpay_officer_whatsapp
        if not phone:
            raise DomainError(code="officer_phone_missing")
        tenant = get_object_or_404(Tenant.objects.all(), pk=tenant_id)
        base = settings.QASSA["PUBLIC_ADMIN_URL"].rstrip("/")
        with tenant_context(tenant_id):
            acc = kyc.account()
            grants = kyc.mint_officer_links(acc, request.user)   # revokes old grants, mints fresh 48h ones
            if not grants:
                raise DomainError(code="kyc_missing_documents", details={"missing": ["*"]})
            links = [(name, f"{base}/api/v1/public/kyc/{link.token}") for name, link in grants]
            text = kyc.officer_message(acc, tenant, links)
            sent = False
            if whatsapp.platform_available():
                try:
                    whatsapp.send_platform_text(phone, text, kind="klickpay_officer")
                    sent = True
                except DomainError:
                    sent = False
            acc.sent_to_officer_at = timezone.now()
            acc.save(update_fields=["sent_to_officer_at", "updated_at"])
            audit("platform.kyc_sent_to_officer", tenant_id=tenant_id, actor=request.user, obj=acc,
                  data={"documents": len(links), "sent": sent})
        return Response({"sent": sent, "phone": phone, "text": text, "documents": len(links)})


# A deliberately minimal interstitial: link previews / scanners render this and consume nothing; only the
# explicit POST streams the document. No document name or identity detail leaks into the page.
_OFFICER_PAGE = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>KlickPay — مستند</title></head><body style="font-family:system-ui;margin:0;display:grid;place-items:center;min-height:100vh;background:#f6f8f6">
<form method="post" style="text-align:center;padding:2rem"><p style="color:#333">مستند KYC الخاص بـ KlickPay. الرابط صالح لمدة محدودة.</p>
<button type="submit" style="font-size:1rem;padding:.7rem 1.6rem;border:0;border-radius:8px;background:#0CD273;color:#fff;cursor:pointer">عرض المستند</button></form>
</body></html>"""


class PublicOfficerFileView(APIView):
    """A document opened from the officer's WhatsApp link, backed by a revocable 48h grant (F5).

    GET renders a confirmation page only — safe for WhatsApp/scanner link previews, which consume nothing.
    POST (the officer pressing "view") validates the grant atomically, audits the opening, and streams the
    file. The grant can be revoked before expiry and is superseded whenever the documents are re-sent."""
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"

    def _page(self):
        from django.http import HttpResponse
        r = HttpResponse(_OFFICER_PAGE, content_type="text/html; charset=utf-8")
        r["Cache-Control"] = "no-store"
        r["X-Robots-Tag"] = "noindex, nofollow"
        r["X-Content-Type-Options"] = "nosniff"
        return r

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, token):
        if kyc.resolve_link(token) is None:   # 404 on a dead/forged token, no existence hint beyond that
            _not_found()
        return self._page()

    @extend_schema(request=None, responses={200: OpenApiTypes.BINARY})
    def post(self, request, token):
        link = kyc.resolve_link(token)
        if link is None:
            _not_found()
        d = kyc.consume_link(link)
        if d is None:
            _not_found()
        audit("payments.kyc_opened_by_officer", tenant_id=d.tenant_id, obj=d,
              data={"link": link.id, "views": link.views + 1}, ip=request.META.get("REMOTE_ADDR"))
        return secure_file_response(d.file.open("rb"), filename=d.original_name)
