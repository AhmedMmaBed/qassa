"""Retail accounting: chart and posting rules, account movements, cash flow, cost and books checks, settlements of own payment methods, sales tax."""
import datetime
from datetime import timedelta
from decimal import Decimal

from drf_spectacular.utils import OpenApiParameter as P
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.accounting.api.banks import BankIn
from apps.accounting.api.finance_views import _branch, _date, _entity
from apps.accounting.api.views import company_wide
from apps.accounting.coa_template import SALON_COA
from apps.accounting.models import DEBIT_NORMAL, Account, AccountRoleMapping, JournalLine
from apps.accounting.services import banks
from apps.accounting.services.finance import _balances, balance_of
from apps.accounting.services.posting import resolve_role
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.services.infra import idempotent
from apps.finance.models import MethodSettlement, TaxFiling, TaxRate, TaxSetup
from apps.finance.services import chart, reconcile, reports, settlements, tax
from apps.finance.templates import LOSSES, TAX, TEMPLATES, WARRANTY
from apps.inventory.api.retail import _page
from apps.pos.models import PaymentMethod
from apps.tenancy.api.base import TenantAPIView

ZERO = Decimal("0.000")
ENTITY = P("legal_entity_id", int, required=True)
PERIOD = [ENTITY, P("from", str), P("to", str), P("branch_id", int)]
MONEY = dict(max_digits=18, decimal_places=3)


def _text(n):
    return serializers.CharField(max_length=n, required=False, allow_blank=True, default="")


def _valid(cls, request):
    s = cls(data=request.data)
    s.is_valid(raise_exception=True)
    return s.validated_data


def _company(request):
    """These concern the whole legal entity, never one branch of it."""
    company_wide(request)
    return _entity(request)


def _range(request):
    today = accounting_date()
    d_to = _date(request.query_params.get("to") or today.isoformat(), "to")
    d_from = _date(request.query_params.get("from") or d_to.replace(day=1).isoformat(), "from")
    if d_from > d_to:
        raise DomainError(code="bad_dates")
    return d_from, d_to


# ---------- chart and posting rules ----------
ROLE_NAMES = {role: (ar, en) for _, ar, en, _, _, _, _, role in SALON_COA if role} | {role: (ar, en) for _, ar, en, _, _, _, role in [*LOSSES, *WARRANTY, *TAX]}


def setup_out(entity):
    accounts = list(Account.objects.filter(legal_entity=entity).order_by("code"))
    used = set(JournalLine.objects.filter(entry__legal_entity=entity).order_by().values_list("account_id", flat=True).distinct())
    net, up = _balances(entity.id, datetime.date.max), {a.id: a.parent_id for a in accounts}
    own = {a.id: net.get(a.id, ZERO) * (1 if a.type in DEBIT_NORMAL else -1) for a in accounts}
    total = dict.fromkeys(own, ZERO)      # with everything under it
    for a, v in own.items():
        while a is not None:
            total[a] += v
            a = up[a]
    in_bank = {a.id for a in banks.options(entity.id)[1:]}
    roles = {}
    for role, acc in AccountRoleMapping.objects.filter(legal_entity=entity).values_list("role", "account_id"):
        roles[role] = acc
    names = {a.name_en for a in accounts}
    return {"accounts": [{"id": a.id, "code": a.code, "name_ar": a.name_ar, "name_en": a.name_en, "type": a.type, "parent": a.parent_id, "is_postable": a.is_postable,
                          "is_control": a.is_control, "is_active": a.is_active, "bank": a.id in in_bank, "takes_transfers": a.takes_transfers, "used": a.id in used, "own": str(own[a.id]), "total": str(total[a.id])} for a in accounts],
            "roles": [{"role": r, "account_id": roles.get(r), "name_ar": ar, "name_en": en} for r, (ar, en) in ROLE_NAMES.items() if r in roles or r in [x[-1] for x in [*LOSSES, *WARRANTY]]],
            "templates": [{"code": k, "name_ar": ar, "name_en": en, "accounts": [{"code": c, "name_ar": a, "name_en": e, "added": role in roles if role else e in names}
                                                                                 for c, a, e, _, _, _, role in rows]} for k, (ar, en, rows) in TEMPLATES.items()]}


class SetupView(TenantAPIView):
    required_feature = "retail_accounting"
    required_permissions = {"GET": "accounting.view"}

    @extend_schema(parameters=[ENTITY], responses=dict)
    def get(self, request):
        return Response(setup_out(_company(request)))


class TemplateIn(serializers.Serializer):
    template = serializers.CharField(max_length=20)


class AccountIn(serializers.Serializer):
    code = serializers.RegexField(r"^[0-9][0-9.\-]*$", max_length=20)
    name_ar = serializers.CharField(max_length=150)
    name_en = _text(150)
    type = serializers.CharField(max_length=10)
    parent_id = serializers.IntegerField(allow_null=True, default=None)      # none: a new top-level account
    is_postable = serializers.BooleanField(default=True)                     # false: a heading, nothing is entered on it


class AccountNumberIn(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.RegexField(r"^[0-9][0-9.\-]*$", max_length=20)


class AccountEditIn(serializers.Serializer):
    code = serializers.RegexField(r"^[0-9][0-9.\-]*$", max_length=20, required=False)
    subs = AccountNumberIn(many=True, required=False)      # the new numbers of accounts under it, as approved on the screen
    parent_id = serializers.IntegerField(allow_null=True, required=False)
    name_ar = serializers.CharField(max_length=150, required=False)
    name_en = serializers.CharField(max_length=150, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)
    takes_transfers = serializers.BooleanField(required=False)      # a bank: customers' transfers arrive in it


class PostingRoleIn(serializers.Serializer):
    role = serializers.CharField(max_length=40)
    account_id = serializers.IntegerField()


class _SetupStep(TenantAPIView):
    required_feature = "retail_accounting"
    required_permissions = {"POST": "accounting.setup", "PATCH": "accounting.setup"}


class TemplateView(_SetupStep):
    @extend_schema(parameters=[ENTITY], request=TemplateIn, responses=dict)
    @idempotent
    def post(self, request):
        e, v = _company(request), _valid(TemplateIn, request)
        chart.apply_template(e, v["template"], request.user)
        return Response(setup_out(e))


class AccountsView(_SetupStep):
    @extend_schema(parameters=[ENTITY], request=AccountIn, responses={201: dict})
    @idempotent
    def post(self, request):
        e, v = _company(request), _valid(AccountIn, request)
        chart.add_account(e, user=request.user, **v)
        return Response(setup_out(e), status=status.HTTP_201_CREATED)


class AccountView(_SetupStep):
    @extend_schema(parameters=[ENTITY], request=AccountEditIn, responses=dict)
    def patch(self, request, pk):
        e, v = _company(request), _valid(AccountEditIn, request)
        chart.edit_account(get_object_or_404(Account.objects.filter(legal_entity=e), pk=pk), user=request.user, **v)
        return Response(setup_out(e))


class RoleView(_SetupStep):
    @extend_schema(parameters=[ENTITY], request=PostingRoleIn, responses=dict)
    @idempotent
    def post(self, request):
        e, v = _company(request), _valid(PostingRoleIn, request)
        chart.set_role(e, v["role"], v["account_id"], request.user)
        return Response(setup_out(e))


# ---------- reports ----------
class _Report(TenantAPIView):
    required_feature = "retail_accounting"
    required_permissions = {"GET": "accounting.view"}


class LedgerView(_Report):
    """One account's movements with the balance after each."""
    @extend_schema(parameters=[*PERIOD, P("account_id", int, required=True), P("page", int)], responses=dict)
    def get(self, request):
        e, branch, (d_from, d_to) = _entity(request), _branch(request, request.query_params.get("branch_id")), _range(request)
        acc = get_object_or_404(Account.objects.filter(legal_entity=e), pk=request.query_params.get("account_id") or 0)
        opening, rows, closing, sign = reports.account_ledger(e, acc, d_from, d_to, branch.id if branch else None)

        def out(page):
            page = list(page)
            bal = opening
            if page:
                a = page[0]
                bal += sign * reports._net(rows.order_by().filter(reports.before(a)))
            res = []
            for ln in page:
                bal += sign * (ln.debit - ln.credit)
                res.append({"id": ln.id, "entry_id": ln.entry_id, "number": ln.entry.number, "date": ln.entry.entry_date, "memo": ln.entry.memo, "description": ln.description,
                            "source": ln.entry.source_type, "branch_ar": ln.branch.name_ar if ln.branch else "", "branch_en": ln.branch.name_en if ln.branch else "",
                            "debit": str(ln.debit), "credit": str(ln.credit), "balance": str(bal)})
            return res
        return Response({**_page(request, rows, out), "account": {"id": acc.id, "code": acc.code, "name_ar": acc.name_ar, "name_en": acc.name_en},
                         "opening": str(opening), "closing": str(closing), "from": d_from, "to": d_to})


class CashFlowView(_Report):
    @extend_schema(parameters=PERIOD, responses=dict)
    def get(self, request):
        e, branch = _entity(request), _branch(request, request.query_params.get("branch_id"))
        return Response(reports.cash_flow(e, *_range(request), branch_id=branch.id if branch else None))


class CostCheckView(_Report):
    @extend_schema(parameters=[ENTITY, P("branch_id", int)], responses=dict)
    def get(self, request):
        e, branch = _entity(request), _branch(request, request.query_params.get("branch_id"))
        return Response(reports.cost_check(e, [branch.id] if branch else None))


class BooksCheckView(_Report):
    """Every document against its entry, every control account against its documents. Empty = they agree."""
    @extend_schema(parameters=[ENTITY], responses=dict)
    def get(self, request):
        return Response({"problems": reconcile.check(_company(request))})


# ---------- settling the company's own payment methods ----------
class MethodSettleIn(BankIn):
    method_id = serializers.IntegerField()
    settled_on = serializers.DateField()
    gross = serializers.DecimalField(**MONEY)
    fees = serializers.DecimalField(**MONEY, default=0)
    reference = serializers.CharField(max_length=80)


class ReasonIn(serializers.Serializer):
    reason = serializers.CharField(max_length=200)


def methods_out(e):
    open_, gone = settlements.owed(e), set(tax.reversed_ids(settlements.SOURCE))
    zero = {"taken": settlements.ZERO, "settled": settlements.ZERO, "fees": settlements.ZERO, "open": settlements.ZERO}
    return {"methods": [{"id": m.id, "name_ar": m.name_ar, "name_en": m.name_en, "is_active": m.is_active, **{k: str(open_.get(m.id, zero)[k]) for k in zero}}
                        for m in PaymentMethod.objects.all() if m.is_active or m.id in open_],
            "ledger": str(balance_of(e.id, resolve_role(e.id, "OTHER_PAYMENTS_CLEARING"))), "open": str(sum((x["open"] for x in open_.values()), settlements.ZERO)),
            "rows": [{"id": s.id, "method_ar": s.method.name_ar, "method_en": s.method.name_en, "settled_on": s.settled_on, "gross": str(s.gross), "fees": str(s.fees),
                      "net": str(s.gross - s.fees), "reference": s.reference, "cancelled": s.id in gone}
                     for s in MethodSettlement.objects.filter(legal_entity=e).select_related("method")[:200]]}


class MethodSettlementsView(TenantAPIView):
    required_feature = "retail_accounting"
    required_permissions = {"GET": "accounting.view", "POST": "accounting.journal.post"}

    @extend_schema(parameters=[ENTITY], responses=dict)
    def get(self, request):
        return Response(methods_out(_company(request)))

    @extend_schema(parameters=[ENTITY], request=MethodSettleIn, responses={201: dict})
    @idempotent
    def post(self, request):
        e, v = _company(request), _valid(MethodSettleIn, request)
        settlements.settle(e, user=request.user, **v)
        return Response(methods_out(e), status=status.HTTP_201_CREATED)


class MethodSettlementCancelView(TenantAPIView):
    required_feature = "retail_accounting"
    required_permissions = {"POST": "accounting.journal.reverse"}

    @extend_schema(parameters=[ENTITY], request=ReasonIn, responses=dict)
    @idempotent
    def post(self, request, pk):
        e, v = _company(request), _valid(ReasonIn, request)
        settlements.cancel(get_object_or_404(MethodSettlement.objects.filter(legal_entity=e), pk=pk), reason=v["reason"], user=request.user)
        return Response(methods_out(e))


# ---------- sales tax ----------
class NewTaxRateIn(serializers.Serializer):
    code = serializers.RegexField(r"^[A-Za-z0-9_\-]+$", max_length=12)
    name_ar = serializers.CharField(max_length=60)
    name_en = _text(60)
    kind = serializers.CharField(max_length=8, default="standard")
    percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0)


class TaxRateIn(NewTaxRateIn):
    valid_from = serializers.DateField()


class TaxRegisterIn(serializers.Serializer):
    number = serializers.CharField(max_length=40)
    starts_on = serializers.DateField()
    ends_on = serializers.DateField(required=False, allow_null=True, default=None)
    default_code = _text(12)
    new_rate = NewTaxRateIn(required=False, allow_null=True, default=None)


class FilingIn(serializers.Serializer):
    date_to = serializers.DateField()
    reference = _text(80)


class TaxPayIn(BankIn):
    paid_on = serializers.DateField()
    reference = serializers.CharField(max_length=80)


def tax_out(e):
    s, today = TaxSetup.objects.filter(legal_entity=e).first(), accounting_date()
    gone, rates = set(tax.reversed_ids(tax.FILING)), list(TaxRate.objects.filter(legal_entity=e))
    current = {}
    for r in sorted(rates, key=lambda r: r.valid_from):
        if r.valid_from <= today:
            current[r.code] = r.id
    rows = list(TaxFiling.objects.filter(legal_entity=e).select_related("payment")[:100])
    last = next((f.id for f in rows if f.id not in gone), None)

    def filing(f):
        pay = getattr(f, "payment", None)
        return {"id": f.id, "from": f.date_from, "to": f.date_to, "output": str(f.output), "input": str(f.input), "due": str(f.output - f.input), "reference": f.reference,
                "cancelled": f.id in gone, "paid_on": pay.paid_on if pay else None, "paid_reference": pay.reference if pay else "", "can_cancel": f.id == last and pay is None,
                "figures": f.figures}
    return {"setup": {"number": s.number, "starts_on": s.starts_on, "ends_on": s.ends_on, "default_code": s.default_code} if s else None,
            "rates": [{"id": r.id, "code": r.code, "name_ar": r.name_ar, "name_en": r.name_en, "kind": r.kind, "percent": str(r.percent), "valid_from": r.valid_from,
                       "current": current.get(r.code) == r.id, "future": r.valid_from > today} for r in rates],
            "filings": [filing(f) for f in rows], "next_from": tax.next_period(e) if s else None, "latest_to": today - timedelta(days=1)}


class _Tax(TenantAPIView):
    required_feature = "tax"
    required_permissions = {"GET": "accounting.view", "POST": "accounting.setup", "DELETE": "accounting.setup"}


class TaxView(_Tax):
    @extend_schema(parameters=[ENTITY], responses=dict)
    def get(self, request):
        return Response(tax_out(_company(request)))

    @extend_schema(parameters=[ENTITY], request=TaxRegisterIn, responses=dict)
    @idempotent
    def post(self, request):
        """Register, or change the number, the default rate or the last day."""
        e, v = _company(request), _valid(TaxRegisterIn, request)
        rate = v["new_rate"]
        default = {**rate, "code": rate["code"].upper()} if rate else v["default_code"]
        tax.register(e, number=v["number"], starts_on=v["starts_on"], ends_on=v["ends_on"], default=default, user=request.user)
        return Response(tax_out(e))


class TaxCodesView(TenantAPIView):
    """The rates a product can be put on, for the product screen."""
    required_feature = "tax"
    required_permissions = {"GET": ("inventory.view", "accounting.view")}

    @extend_schema(responses=dict)
    def get(self, request):
        out = {r.code: {"code": r.code, "name_ar": r.name_ar, "name_en": r.name_en, "percent": str(r.percent)}
               for r in TaxRate.objects.filter(valid_from__lte=accounting_date()).order_by("valid_from")}
        return Response({"codes": sorted(out.values(), key=lambda x: x["code"])})


class TaxRatesView(_Tax):
    @extend_schema(parameters=[ENTITY], request=TaxRateIn, responses={201: dict})
    @idempotent
    def post(self, request):
        e, v = _company(request), _valid(TaxRateIn, request)
        tax.add_rate(e, user=request.user, **v)
        return Response(tax_out(e), status=status.HTTP_201_CREATED)


class TaxRateView(_Tax):
    @extend_schema(parameters=[ENTITY], responses=dict)
    def delete(self, request, pk):
        e = _company(request)
        tax.drop_rate(get_object_or_404(TaxRate.objects.filter(legal_entity=e), pk=pk), request.user)
        return Response(tax_out(e))


class TaxReturnView(_Tax):
    @extend_schema(parameters=[ENTITY, P("from", str), P("to", str)], responses=dict)
    def get(self, request):
        e = _company(request)
        if not TaxSetup.objects.filter(legal_entity=e).exists():
            raise DomainError(code="tax_not_registered")
        return Response(tax.tax_return(e, *_range(request)))


class TaxFilingsView(_Tax):
    required_permissions = {"POST": "accounting.journal.post"}

    @extend_schema(parameters=[ENTITY], request=FilingIn, responses={201: dict})
    @idempotent
    def post(self, request):
        e, v = _company(request), _valid(FilingIn, request)
        tax.file_return(e, user=request.user, **v)
        return Response(tax_out(e), status=status.HTTP_201_CREATED)


class TaxFilingPayView(_Tax):
    required_permissions = {"POST": "accounting.journal.post"}

    @extend_schema(parameters=[ENTITY], request=TaxPayIn, responses=dict)
    @idempotent
    def post(self, request, pk):
        e, v = _company(request), _valid(TaxPayIn, request)
        tax.pay_filing(get_object_or_404(TaxFiling.objects.filter(legal_entity=e), pk=pk), user=request.user, **v)
        return Response(tax_out(e))


class TaxFilingCancelView(_Tax):
    required_permissions = {"POST": "accounting.journal.reverse"}

    @extend_schema(parameters=[ENTITY], request=ReasonIn, responses=dict)
    @idempotent
    def post(self, request, pk):
        e, v = _company(request), _valid(ReasonIn, request)
        tax.cancel_filing(get_object_or_404(TaxFiling.objects.filter(legal_entity=e), pk=pk), reason=v["reason"], user=request.user)
        return Response(tax_out(e))
