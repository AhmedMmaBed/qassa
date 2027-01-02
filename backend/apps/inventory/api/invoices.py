"""Supplier invoices with a stock and an accounting approval (services/invoices.py)."""
from decimal import Decimal

from django.db.models import Q
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.accounting.api.banks import BankIn
from apps.core.errors import DomainError
from apps.core.files import secure_file_response
from apps.core.money import qty_text
from apps.core.services.infra import idempotent
from apps.inventory.api.procurement import COST, FEATURE, MONEY, QTY, _branch, _buy_units, _mine, _need, _one, _orders, _product, _text, _valid, _who
from apps.inventory.api.retail import _page
from apps.inventory.api.stock import BatchIn, P, batch_rows, warehouse_for
from apps.inventory.api.views import PieceIn
from apps.inventory.models import GoodsReceipt, PurchaseInvoice, SupplierReturn
from apps.inventory.services import invoices, papers, payables, purchasing
from apps.tenancy.api.base import TenantAPIView, branch_for

ACCEPT = "accounting.journal.post"
WRITE = ("inventory.order", "inventory.purchase")
SEE = (*WRITE, invoices.APPROVE, "report.view.cost_profit")
S = PurchaseInvoice.Status


class InvoiceLineIn(serializers.Serializer):
    id = serializers.IntegerField(required=False, allow_null=True)
    product_id = serializers.IntegerField()
    order_line_id = serializers.IntegerField(required=False, allow_null=True)
    unit_id = serializers.IntegerField(required=False, allow_null=True)
    qty = serializers.DecimalField(**QTY)
    unit_cost = serializers.DecimalField(**COST)
    discount = serializers.DecimalField(**MONEY, required=False, default=0)


class InvoiceEditIn(serializers.Serializer):
    supplier_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    supplier_ref = _text(max_length=60)
    ref_note = _text(max_length=200)
    invoice_date = serializers.DateField(required=False, allow_null=True)
    due_date = serializers.DateField(required=False, allow_null=True)
    discount = serializers.DecimalField(**MONEY, required=False, default=0)
    delivery = serializers.DecimalField(**MONEY, required=False, default=0)
    tax = serializers.DecimalField(**MONEY, required=False, default=0)
    total = serializers.DecimalField(**MONEY, required=False, default=0)      # as printed on the paper
    note = _text(max_length=300)
    lines = InvoiceLineIn(many=True, max_length=300)


class InvoiceIn(InvoiceEditIn):
    branch_id = serializers.IntegerField()
    order_id = serializers.IntegerField(required=False, allow_null=True)


class CountedIn(serializers.Serializer):
    qty = serializers.DecimalField(**QTY)
    batches = BatchIn(many=True, required=False, default=list)
    serials = serializers.ListField(child=PieceIn(), required=False, default=list, max_length=2000)


class CountedLineIn(CountedIn):
    line_id = serializers.IntegerField()


class CountedExtraIn(CountedIn):
    product_id = serializers.IntegerField()
    unit_cost = serializers.DecimalField(**COST)


class InvoiceCountIn(serializers.Serializer):
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    lines = CountedLineIn(many=True, required=False, default=list)
    extras = CountedExtraIn(many=True, required=False, default=list)


class InvoiceExtraIn(serializers.Serializer):
    receipt_id = serializers.IntegerField()
    action = serializers.ChoiceField(choices=["free", "later"])


class InvoiceApproveIn(serializers.Serializer):
    version = serializers.IntegerField()
    amount = serializers.DecimalField(**MONEY)
    posted_on = serializers.DateField(required=False, allow_null=True)
    reason = _text(max_length=200)
    extras = InvoiceExtraIn(many=True, required=False, default=list)


class InvoiceCashIn(serializers.Serializer):
    version = serializers.IntegerField()
    amount = serializers.DecimalField(**MONEY)


class InvoiceStepIn(serializers.Serializer):
    reason = _text(max_length=200)
    confirm_prices = serializers.BooleanField(default=False)
    receipt_id = serializers.IntegerField(required=False)
    return_id = serializers.IntegerField(required=False)
    line_id = serializers.IntegerField(required=False)


class InvoicePayIn(BankIn):
    amount = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=Decimal("0.001"))
    method = serializers.ChoiceField(choices=["transfer", "cash"], default="transfer")
    reference = _text(max_length=60)


def _invoices():
    return (PurchaseInvoice.objects.select_related("branch", "warehouse", "supplier", "order", "created_by", "sent_by", "counted_by", "approved_by", "cash_by", "checked_by", "settled_by")
            .prefetch_related("lines__product__base_unit", "links__receipt", "bills__landed_cost", "files__created_by").order_by("-id"))


def _money_hidden(request, inv) -> bool:
    """Whoever only counts does not see what the paper says before the count is done."""
    return inv.status in (S.DRAFT, S.COUNTING) and _only_counts(request, inv)


def _only_counts(request, inv) -> bool:
    return inv.created_by_id != request.user.id and not any(request.membership.has_perm(p) for p in SEE if p != "inventory.purchase")


def _may_write(request, inv) -> None:
    """Somebody who only receives goods writes their own invoices, and never touches the paper they are to count."""
    if _only_counts(request, inv) or not any(request.membership.has_perm(p) for p in WRITE):
        raise PermissionDenied(f"Missing permission: {WRITE[0]}")


def row(request, inv) -> dict:
    out = {"id": inv.id, "number": inv.number, **_branch(inv.branch), "warehouse_id": inv.warehouse_id, "supplier_id": inv.supplier_id, "supplier": inv.supplier.name,
           "status": inv.status, "supplier_ref": inv.supplier_ref, "invoice_date": inv.invoice_date, "due_date": inv.due_date, "at": inv.created_at,
           "order": {"id": inv.order_id, "number": inv.order.number} if inv.order else None}
    if not _money_hidden(request, inv):
        out |= {"total": str(inv.total), "cash_to_check": inv.cash_on is not None and inv.checked_by_id is None,
                "cash_problem_open": inv.cash_problem and inv.settled_by_id is None}
    return out


def _step(who, at):
    return {"by": _who(who), "at": at} if who else None


def _compared(inv) -> dict:
    c = invoices.compare(inv)
    try:
        on, why = invoices.posting_date(inv, revalues=c["revalues"]), None
    except DomainError as e:          # shown before the button is pressed, and refused again by it
        on, why = None, e.code
    return {"amount": str(c["amount"]), "goods": str(c["goods"]), "delivery": str(c["delivery"]), "tax": str(c["tax"]), "difference": str(c["difference"]),
            "posted_on": on, "posting_problem": why, "today_only": c["revalues"],
            "receipts": [{"id": r["receipt"].id, "number": r["receipt"].number, "received_on": r["receipt"].received_on, "extra": r["extra"], "received_value": str(r["expected"]),
                          "lines": [{**_product(x["line"].product), "line_id": x.get("invoice_line"), "qty": qty_text(x["line"].qty), "kept": qty_text(x["kept"]),
                                     "received_value": str(x["received_value"]), "invoiced_value": None if x["invoiced_value"] is None else str(x["invoiced_value"]),
                                     "difference": str(x["difference"])} for x in r["lines"]]} for r in c["receipts"]]}


def _cash(request, inv) -> dict:
    """Whether it may be paid from the drawer now, before the approval, and why not."""
    try:
        invoices.cash_allowed(inv, invoices.compare(inv), request.user)
        why = None
    except DomainError as e:
        why = e.code
    return {"problem": why, "left": str(invoices.cash_left(inv)), "branch_left": str(invoices.branch_cash_left(inv))}


def _may_take(inv) -> list[dict]:
    """Goods of this supplier that are in stock and were never invoiced."""
    if inv.status not in (S.COUNTING, S.ACCOUNTING, S.PARTIAL):
        return []
    rows = GoodsReceipt.objects.filter(branch_id=inv.branch_id, supplier_id=inv.supplier_id, bill__isnull=True, paper__isnull=True).order_by("-id")[:50]
    return [{"id": g.id, "number": g.number, "received_on": g.received_on, "total": str(g.total)} for g in rows]


def _may_replace(inv) -> list[dict]:
    """Returns of this invoice's goods, and whether the supplier is sending new ones instead of crediting them."""
    links = {x.receipt_id: x for x in inv.links.all() if not x.extra}
    rows = SupplierReturn.objects.filter(receipt_id__in=links).select_related("replacement").order_by("id") if links and inv.status != S.CANCELLED else []
    return [{"id": r.id, "number": r.number, "returned_on": r.returned_on, "total": str(r.total), "replaced": hasattr(r, "replacement"), "credit": str(payables.open_credit(r))}
            for r in rows if r.created_at >= links[r.receipt_id].created_at]


def invoice_out(request, inv) -> dict:
    hidden = _money_hidden(request, inv)
    lines = []
    for ln in inv.lines.all():
        mine = {"id": ln.id, **_product(ln.product), "unit_name": ln.unit_name, "unit_factor": qty_text(ln.unit_factor), "received": qty_text(ln.received)}
        if not hidden:
            mine |= {"order_line_id": ln.order_line_id, "units": _buy_units(ln.product), "qty": qty_text(ln.qty), "base_qty": qty_text(ln.base_qty), "unit_cost": str(ln.unit_cost), "discount": str(ln.discount),
                     "net": str(ln.net), "billed": qty_text(ln.billed), "dropped": qty_text(ln.dropped), "open": qty_text(ln.open_qty),
                     "claim": str(ln.claim)}
        lines.append(mine)
    out = {**row(request, inv), "version": inv.version, "note": inv.note, "reason": inv.reason, "lines": lines, "alone": inv.alone, "amount_hidden": hidden,
           "created": _step(inv.created_by, inv.created_at), "sent": _step(inv.sent_by, inv.sent_at), "counted": _step(inv.counted_by, inv.counted_at),
           "approved": _step(inv.approved_by, inv.approved_at)}
    if hidden:
        return out
    return {**out, "ref_note": inv.ref_note, "discount": str(inv.discount), "goods": str(inv.goods), "delivery": str(inv.delivery), "tax": str(inv.tax), "balance": str(invoices.balance(inv)),
            "files": [{"id": f.id, "name": f.name, "kind": f.kind, "size": f.size, "by": _who(f.created_by), "at": f.created_at} for f in inv.files.all()],
            "may_take": _may_take(inv), "returns": _may_replace(inv),
            "far_prices": invoices.far_prices(inv) if inv.status == S.DRAFT else [],
            "waiting": _compared(inv) if inv.status == S.ACCOUNTING else None, "cash": _cash(request, inv) if inv.status == S.ACCOUNTING else None,
            "cash_paid": {**_step(inv.cash_by, inv.cash_on), "amount": str(inv.cash_paid), "checked": _step(inv.checked_by, inv.checked_at), "problem": inv.cash_problem,
                          "note": inv.check_note, "settled": _step(inv.settled_by, inv.settled_at), "settled_note": inv.settled_note} if inv.cash_on else None,
            "receipts": [{"id": g.id, "number": g.number, "received_on": g.received_on, "total": str(g.total), "extra": x.extra} for x in inv.links.all() for g in [x.receipt]],
            "bills": [{"id": b.id, "kind": "goods" if b.receipt_id else "delivery", "amount": str(b.amount), "tax": str(b.tax), "due_date": b.due_date,
                       "balance": str(purchasing.bill_balance(b))} for b in inv.bills.all()]}


def _answer(request, inv, code=status.HTTP_200_OK):
    return Response(invoice_out(request, _invoices().get(id=inv.id)), status=code)


class InvoicesView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": SEE, "POST": WRITE}

    @extend_schema(operation_id="purchasing_invoices_all", parameters=[P("branch_id", int), P("status"), P("q"), P("cash")], responses=dict)
    def get(self, request):
        qs, q = _mine(request, _invoices()), request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q) | Q(supplier_ref__icontains=q))
        if request.query_params.get("cash") == "unchecked":
            qs = qs.filter(id__in=invoices.unchecked())
        elif request.query_params.get("cash") == "open":       # not checked, or checked and not put right
            qs = qs.filter(id__in=invoices.unchecked() | invoices.problems())
        return Response(_page(request, qs, lambda rows: [row(request, i) for i in rows]))

    @extend_schema(request=InvoiceIn, responses={201: dict})
    @idempotent
    def post(self, request):
        v = _valid(InvoiceIn, request)
        branch, order_id = branch_for(request, v.pop("branch_id")), v.pop("order_id", None)
        order = _one(request, _orders(), order_id) if order_id else None
        inv = invoices.create(branch=branch, user=request.user, order=order, warehouse=warehouse_for(request, branch, v.pop("warehouse_id", None)), **v)
        return _answer(request, inv, status.HTTP_201_CREATED)


class InvoiceView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": SEE, "PUT": WRITE}

    @extend_schema(operation_id="purchasing_invoices_one", responses=dict)
    def get(self, request, pk):
        return Response(invoice_out(request, _one(request, _invoices(), pk)))

    @extend_schema(request=InvoiceEditIn, responses=dict)
    def put(self, request, pk):
        inv, v = _one(request, _invoices(), pk), _valid(InvoiceEditIn, request)
        _may_write(request, inv)
        invoices.edit(inv, user=request.user, warehouse=warehouse_for(request, inv.branch, v.pop("warehouse_id", None)), **v)
        return _answer(request, inv)


class InvoiceCountView(TenantAPIView):
    """The stock approval: what really came."""
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=InvoiceCountIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        inv, v = _one(request, _invoices(), pk), _valid(InvoiceCountIn, request)
        place = warehouse_for(request, inv.branch, v.get("warehouse_id") or inv.warehouse_id)
        invoices.count(inv, user=request.user, warehouse=place, lines=[{**x, "batches": batch_rows(x["batches"])} for x in v["lines"]],
                       extras=[{**x, "batches": batch_rows(x["batches"])} for x in v["extras"]])
        return _answer(request, inv, status.HTTP_201_CREATED)


class InvoiceApproveView(TenantAPIView):
    """The accounting approval."""
    required_feature = FEATURE
    required_permissions = {"POST": invoices.APPROVE}

    @extend_schema(request=InvoiceApproveIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        inv, v = _one(request, _invoices(), pk), _valid(InvoiceApproveIn, request)
        invoices.approve(inv, user=request.user, version=v["version"], amount=v["amount"], posted_on=v.get("posted_on"), reason=v["reason"],
                         may_accept=request.membership.has_perm(ACCEPT), extras={x["receipt_id"]: x["action"] for x in v["extras"]})
        return _answer(request, inv, status.HTTP_201_CREATED)


class InvoicePayView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=InvoicePayIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        inv, v = _one(request, _invoices(), pk), _valid(InvoicePayIn, request)
        invoices.pay(inv, user=request.user, **v)
        return _answer(request, inv, status.HTTP_201_CREATED)


class InvoiceCashView(TenantAPIView):
    """Cash from the open drawer when the goods come, before the accounting approval and up to the company's limit."""
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=InvoiceCashIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        inv, v = _one(request, _invoices(), pk), _valid(InvoiceCashIn, request)
        invoices.pay_on_arrival(inv, user=request.user, **v)
        return _answer(request, inv, status.HTTP_201_CREATED)


class InvoiceFilesView(TenantAPIView):
    """A picture or a PDF of the paper."""
    required_feature = FEATURE
    required_permissions = {"POST": SEE}        # whoever writes the invoice, approves it or has counted its goods, checked below
    parser_classes = [MultiPartParser]
    throttle_scope = "purchase_file"

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses={201: dict})
    def post(self, request, pk):
        inv = _one(request, _invoices(), pk)
        counted = inv.status not in (S.DRAFT, S.COUNTING) and request.membership.has_perm("inventory.purchase")      # they may be paying for it at the door
        if not counted and not request.membership.has_perm(invoices.APPROVE):
            _may_write(request, inv)
        papers.attach(inv, request.FILES.get("file"), user=request.user)
        return _answer(request, inv, status.HTTP_201_CREATED)


class InvoiceFileView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": SEE, "DELETE": WRITE}

    def _file(self, request, pk, file_id):
        """It says how much was invoiced, so whoever is still to count does not see it."""
        inv = _one(request, _invoices(), pk)
        if _money_hidden(request, inv):
            raise PermissionDenied("Hidden until the goods are counted")
        row = inv.files.filter(id=file_id).first()
        if row is None:
            raise Http404
        return inv, row

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk, file_id):
        inv, row = self._file(request, pk, file_id)
        try:
            f = row.file.open("rb")
        except FileNotFoundError as e:
            raise Http404 from e
        return secure_file_response(f, filename=f"{inv.number}-{row.id}.{row.kind}", content_type="application/pdf" if row.kind == "pdf" else "image/jpeg")

    @extend_schema(responses=dict)
    def delete(self, request, pk, file_id):
        inv, row = self._file(request, pk, file_id)
        _may_write(request, inv)
        papers.detach(row, user=request.user)
        return _answer(request, inv)


class InvoiceStepView(TenantAPIView):
    """send, send-back (reason), cancel (reason), take-receipt (receipt_id), replacement (return_id), drop-claim (line_id, reason),
    cash-ok and cash-problem (reason): the check of cash paid before the approval; cash-settled (reason): what was done about a problem."""
    required_feature = FEATURE
    required_permissions = {"POST": SEE}        # each step asks for its own below

    @extend_schema(operation_id="purchasing_invoices_step", request=InvoiceStepIn, responses=dict)
    @idempotent
    def post(self, request, pk, action):
        inv, v, user, m = _one(request, _invoices(), pk), _valid(InvoiceStepIn, request), request.user, request.membership
        if action in ("send", "cancel", "take-receipt", "replacement"):
            _may_write(request, inv)
        if action == "send":
            invoices.send(inv, user=user, confirm_prices=v["confirm_prices"])
        elif action == "send-back":
            if inv.status == S.ACCOUNTING or not m.has_perm("inventory.purchase"):      # whoever counts may return it before the count
                _need(request, invoices.APPROVE)
            invoices.send_back(inv, user=user, reason=v["reason"])
        elif action == "cancel":
            invoices.cancel(inv, user=user, reason=v["reason"])
        elif action == "take-receipt":
            invoices.take_receipt(inv, _one(request, GoodsReceipt.objects.all(), v.get("receipt_id")), user=user)
        elif action == "replacement":
            invoices.expect_replacement(inv, _one(request, SupplierReturn.objects.select_related("receipt"), v.get("return_id"), lambda r: r.receipt.branch_id), user=user)
        elif action in ("cash-ok", "cash-problem"):
            _need(request, invoices.APPROVE)
            invoices.check_cash(inv, user=user, problem=action == "cash-problem", note=v["reason"])
        elif action == "cash-settled":
            _need(request, invoices.APPROVE)
            invoices.settle_cash(inv, user=user, note=v["reason"])
        elif action == "drop-claim":
            _need(request, ACCEPT)
            invoices.drop_claim(inv, user=user, line_id=v.get("line_id"), reason=v["reason"])
        else:
            raise DomainError(code="bad_action")
        return _answer(request, inv)
