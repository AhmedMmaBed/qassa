"""Purchase requests, supplier quotations, purchase orders, returns to suppliers, landed costs, supplier accounts."""
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.accounting.api.banks import BankIn
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.core.money import money, qty_text
from apps.core.services.infra import idempotent
from apps.inventory.api.retail import _page
from apps.inventory.api.stock import BatchIn, P, batch_rows, warehouse_for
from apps.inventory.api.views import PieceIn, SupplierSerializer
from apps.inventory.models import (GoodsReceipt, GoodsReceiptLine, LandedCost, PurchaseOrder, PurchaseRequest, Rfq, Supplier, SupplierBill, SupplierReturn)
from apps.inventory.services import payables, procurement, purchasing, supplier_accounts
from apps.tenancy.api.base import TenantAPIView, branch_for

QTY = dict(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
MONEY = dict(max_digits=18, decimal_places=3, min_value=0)
COST = dict(max_digits=18, decimal_places=6, min_value=0)
FEATURE = "purchase_orders"
# who sees what goods are bought for: those who order, approve or receive them, and those who see profit
BUYERS = ("inventory.order", "inventory.order.approve", "inventory.purchase", "report.view.cost_profit")

# a supplier's whole account: recording a purchase at the till is not enough
ACCOUNTS = ("inventory.order", "inventory.order.approve", "report.view.cost_profit")


def _text(**kw):
    return serializers.CharField(required=False, allow_blank=True, default="", **kw)


def _mine(request, qs, field="branch"):
    """Rows of the branches this member works in, narrowed by ?branch_id= and ?status=."""
    b, st = request.query_params.get("branch_id"), request.query_params.get("status")
    ids = request.membership.branch_ids()
    if b:
        qs = qs.filter(**{field: branch_for(request, b)})
    elif ids is not None:
        qs = qs.filter(**{f"{field}__in": ids})
    return qs.filter(status__in=st.split(",")) if st else qs


def _one(request, qs, pk, branch=lambda o: o.branch_id):
    obj = get_object_or_404(qs, pk=pk)
    branch_for(request, branch(obj))
    return obj


def _valid(serializer, request):
    s = serializer(data=request.data)
    s.is_valid(raise_exception=True)
    return s.validated_data


def _need(request, perm):
    if not request.membership.has_perm(perm):
        raise PermissionDenied(f"Missing permission: {perm}")


def _who(u):
    return (u.full_name or u.email.split("@")[0]) if u else None


def _product(p):
    return {"product_id": p.id, "sku": p.sku, "name_ar": p.name_ar, "name_en": p.name_en, "track_batch": p.track_batch, "track_expiry": p.track_expiry,
            "track_serial": p.track_serial, "unit": p.base_unit.name_ar if p.base_unit else ""}


def _branch(b):
    return {"branch_id": b.id, "branch": b.name_ar, "branch_en": b.name_en}


# ---------- requests ----------
class WantIn(serializers.Serializer):
    product_id = serializers.IntegerField()
    qty = serializers.DecimalField(**QTY)
    note = _text(max_length=200)


class PurchaseRequestIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    needed_on = serializers.DateField(required=False, allow_null=True)
    note = _text(max_length=300)
    lines = WantIn(many=True)


class PurchaseNoteIn(serializers.Serializer):
    reason = _text(max_length=200)


def _requests():
    return PurchaseRequest.objects.select_related("branch", "created_by", "decided_by").prefetch_related("lines__product__base_unit", "orders", "rfqs").order_by("-id")


def request_out(r):
    return {"id": r.id, "number": r.number, **_branch(r.branch), "status": r.status, "needed_on": r.needed_on, "note": r.note, "by": _who(r.created_by),
            "at": r.created_at, "decided_by": _who(r.decided_by), "decision_note": r.decision_note,
            "lines": [{**_product(ln.product), "qty": qty_text(ln.qty), "note": ln.note} for ln in r.lines.all()],
            "orders": [{"id": o.id, "number": o.number} for o in r.orders.all()], "rfqs": [{"id": q.id, "number": q.number} for q in r.rfqs.all()]}


class RequestsView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": "inventory.view", "POST": "inventory.order"}

    @extend_schema(parameters=[P("branch_id", int), P("status")], responses=dict)
    def get(self, request):
        return Response(_page(request, _mine(request, _requests()), lambda rows: [request_out(r) for r in rows]))

    @extend_schema(request=PurchaseRequestIn, responses={201: dict})
    @idempotent
    def post(self, request):
        v = _valid(PurchaseRequestIn, request)
        r = procurement.request(branch=branch_for(request, v["branch_id"]), lines=v["lines"], user=request.user, needed_on=v.get("needed_on"), note=v["note"])
        return Response(request_out(_requests().get(id=r.id)), status=status.HTTP_201_CREATED)


class RequestStepView(TenantAPIView):
    """approve, reject (reason needed), cancel."""
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.order"}

    @extend_schema(operation_id="purchasing_requests_step", request=PurchaseNoteIn, responses=dict)
    @idempotent
    def post(self, request, pk, action):
        r, v = _one(request, _requests(), pk), _valid(PurchaseNoteIn, request)
        if action in ("approve", "reject"):
            _need(request, procurement.APPROVE)
            procurement.decide(r, user=request.user, approve=action == "approve", note=v["reason"])
        elif action == "cancel":
            procurement.cancel_request(r, user=request.user, note=v["reason"])
        else:
            raise DomainError(code="bad_action")
        return Response(request_out(_requests().get(id=pk)))


# ---------- quotations ----------
class RfqIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    request_id = serializers.IntegerField(required=False, allow_null=True)
    supplier_ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=20)
    answer_by = serializers.DateField(required=False, allow_null=True)
    note = _text(max_length=300)
    lines = WantIn(many=True)


class QuotedCostIn(serializers.Serializer):
    line_id = serializers.IntegerField()
    unit_cost = serializers.DecimalField(**COST)


class QuotePickIn(serializers.Serializer):
    line_id = serializers.IntegerField()
    quote_id = serializers.IntegerField()


class RfqStepIn(serializers.Serializer):
    supplier_id = serializers.IntegerField(required=False)
    valid_until = serializers.DateField(required=False, allow_null=True)
    lead_days = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=1000)
    note = _text(max_length=300)
    costs = QuotedCostIn(many=True, required=False, default=list)
    picks = QuotePickIn(many=True, required=False, default=list)


def _rfqs():
    return Rfq.objects.select_related("branch", "created_by").prefetch_related("lines__product__base_unit", "quotes__supplier", "quotes__lines", "orders").order_by("-id")


def rfq_out(r):
    """The comparison: per line every offer and the lowest; per supplier the total of what was offered and how much is missing."""
    today, lines, quotes = accounting_date(), list(r.lines.all()), list(r.quotes.all())
    offers = {(o.line_id, q.id): o.unit_cost for q in quotes for o in q.lines.all()}
    live = {q.id for q in quotes if q.answered_at and not (q.valid_until and q.valid_until < today)}
    out = []
    for ln in lines:
        mine = {q.id: offers[ln.id, q.id] for q in quotes if (ln.id, q.id) in offers}
        good = [c for i, c in mine.items() if i in live]
        out.append({"id": ln.id, **_product(ln.product), "qty": qty_text(ln.qty), "offers": {str(i): str(c) for i, c in mine.items()},
                    "best": [i for i, c in mine.items() if i in live and c == min(good)] if good else []})
    return {"id": r.id, "number": r.number, **_branch(r.branch), "status": r.status, "answer_by": r.answer_by, "note": r.note, "by": _who(r.created_by), "at": r.created_at,
            "request_id": r.request_id, "lines": out, "orders": [{"id": o.id, "number": o.number} for o in r.orders.all()],
            "quotes": [{"id": q.id, "supplier_id": q.supplier_id, "supplier": q.supplier.name, "answered": bool(q.answered_at), "expired": bool(q.answered_at) and q.id not in live,
                        "valid_until": q.valid_until, "lead_days": q.lead_days, "note": q.note, "offered": sum((ln.id, q.id) in offers for ln in lines),
                        "total": str(money(sum((ln.qty * offers[ln.id, q.id] for ln in lines if (ln.id, q.id) in offers), Decimal("0"))))} for q in quotes]}


class RfqsView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS, "POST": "inventory.order"}

    @extend_schema(operation_id="purchasing_rfqs_all", parameters=[P("branch_id", int), P("status")], responses=dict)
    def get(self, request):
        return Response(_page(request, _mine(request, _rfqs()), lambda rows: [rfq_out(r) for r in rows]))

    @extend_schema(request=RfqIn, responses={201: dict})
    @idempotent
    def post(self, request):
        v = _valid(RfqIn, request)
        r = procurement.ask(branch=branch_for(request, v.pop("branch_id")), user=request.user, **v)
        return Response(rfq_out(_rfqs().get(id=r.id)), status=status.HTTP_201_CREATED)


class RfqView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS}

    @extend_schema(operation_id="purchasing_rfqs_one", responses=dict)
    def get(self, request, pk):
        return Response(rfq_out(_one(request, _rfqs(), pk)))


class RfqStepView(TenantAPIView):
    """answer (one supplier's prices), award (picks → draft orders), cancel."""
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.order"}

    @extend_schema(operation_id="purchasing_rfqs_step", request=RfqStepIn, responses=dict)
    @idempotent
    def post(self, request, pk, action):
        r, v = _one(request, _rfqs(), pk), _valid(RfqStepIn, request)
        if action == "answer":
            procurement.answer(r, supplier_id=v.get("supplier_id"), costs={x["line_id"]: x["unit_cost"] for x in v["costs"]}, user=request.user,
                               valid_until=v.get("valid_until"), lead_days=v.get("lead_days"), note=v["note"])
        elif action == "award":
            procurement.award(r, picks={x["line_id"]: x["quote_id"] for x in v["picks"]}, user=request.user)
        elif action == "cancel":
            procurement.cancel_rfq(r, user=request.user)
        else:
            raise DomainError(code="bad_action")
        return Response(rfq_out(_rfqs().get(id=pk)))


# ---------- orders ----------
class OrderLineIn(serializers.Serializer):
    product_id = serializers.IntegerField()
    unit_id = serializers.IntegerField(required=False, allow_null=True)
    qty = serializers.DecimalField(**QTY)
    unit_cost = serializers.DecimalField(**COST)
    discount = serializers.DecimalField(**MONEY, required=False, default=0)


class OrderEditIn(serializers.Serializer):
    supplier_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    expected_on = serializers.DateField(required=False, allow_null=True)
    discount = serializers.DecimalField(**MONEY, required=False, default=0)
    note = _text(max_length=300)
    lines = OrderLineIn(many=True)


class OrderIn(OrderEditIn):
    branch_id = serializers.IntegerField()
    request_id = serializers.IntegerField(required=False, allow_null=True)


class OrderArrivedIn(serializers.Serializer):
    line_id = serializers.IntegerField()
    qty = serializers.DecimalField(**QTY)
    batches = BatchIn(many=True, required=False, default=list)
    serials = serializers.ListField(child=PieceIn(), required=False, default=list, max_length=2000)


class OrderReceiveIn(BankIn):
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    lines = OrderArrivedIn(many=True)
    notes = _text(max_length=300)
    supplier_ref = _text(max_length=60)
    pay = serializers.ChoiceField(choices=["later", "cash", "transfer"], default="later")
    tax = serializers.DecimalField(**MONEY, default=0)      # on top of the goods, when the invoice came with them
    reference = _text(max_length=60)


def _orders():
    return (PurchaseOrder.objects.select_related("branch", "warehouse", "supplier", "created_by", "submitted_by", "approved_by", "closed_by", "request", "rfq")
            .prefetch_related("lines__product__base_unit", "lines__product__units__unit", "receipts__bill", "receipts__returns").order_by("-id"))


def _match(o) -> dict:
    """Order, receipts and invoices side by side. `ok`: everything that came is invoiced at the ordered price."""
    came = billed = Decimal("0")
    waiting = different = 0
    for g in o.receipts.all():
        should = g.total - sum((x.total for x in g.returns.all() if x.before_bill), Decimal("0"))
        came += should
        bill = getattr(g, "bill", None)
        if bill is None:
            waiting += should > 0
        else:
            billed += bill.amount
            different += bill.amount != should
    state = "none" if not o.receipts.all() else "different" if different else "waiting" if waiting else "ok"
    return {"state": state, "ordered": str(o.total), "received": str(money(came)), "billed": str(money(billed))}


def order_row(o):
    return {"id": o.id, "number": o.number, **_branch(o.branch), "warehouse_id": o.warehouse_id, "warehouse": o.warehouse.name if o.warehouse else None,
            "supplier_id": o.supplier_id, "supplier": o.supplier.name, "status": o.status, "expected_on": o.expected_on,
            "late": o.status in ("approved", "partial") and bool(o.expected_on) and o.expected_on < accounting_date(), "total": str(o.total), "at": o.created_at,
            "match": _match(o)}


def _buy_units(p):
    return [{"id": u.id, "name_ar": u.unit.name_ar, "name_en": u.unit.name_en, "factor": qty_text(u.factor), "for_purchase": u.for_purchase} for u in p.units.all()]


def order_out(o):
    def step(who, at):
        return {"by": _who(who), "at": at} if who else None
    return {**order_row(o), "discount": str(o.discount), "note": o.note, "reason": o.reason, "supplier_phone": o.supplier.phone, "supplier_email": o.supplier.email,
            "request": {"id": o.request_id, "number": o.request.number} if o.request else None, "rfq": {"id": o.rfq_id, "number": o.rfq.number} if o.rfq else None,
            "created": step(o.created_by, o.created_at), "submitted": step(o.submitted_by, o.submitted_at), "approved": step(o.approved_by, o.approved_at),
            "closed": step(o.closed_by, o.closed_at),
            "lines": [{"id": ln.id, **_product(ln.product), "units": _buy_units(ln.product), "unit_name": ln.unit_name, "unit_factor": qty_text(ln.unit_factor), "qty": qty_text(ln.qty),
                       "base_qty": qty_text(ln.base_qty), "unit_cost": str(ln.unit_cost), "discount": str(ln.discount), "net": str(ln.net),
                       "received": qty_text(ln.received), "left": qty_text(ln.base_qty - ln.received)} for ln in o.lines.all()],
            "receipts": [{"id": g.id, "number": g.number, "received_on": g.received_on, "total": str(g.total),
                          "bill": {"id": g.bill.id, "supplier_ref": g.bill.supplier_ref, "amount": str(g.bill.amount)} if hasattr(g, "bill") else None} for g in o.receipts.all()]}


class OrdersView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS, "POST": "inventory.order"}

    @extend_schema(operation_id="purchasing_orders_all", parameters=[P("branch_id", int), P("status"), P("supplier_id", int), P("q")], responses=dict)
    def get(self, request):
        qs, q, sup = _mine(request, _orders()), request.query_params.get("q", "").strip(), request.query_params.get("supplier_id", "")
        if q:
            qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q))
        if sup.isdigit():
            qs = qs.filter(supplier_id=int(sup))
        return Response(_page(request, qs, lambda rows: [order_row(o) for o in rows]))

    @extend_schema(request=OrderIn, responses={201: dict})
    @idempotent
    def post(self, request):
        v = _valid(OrderIn, request)
        branch = branch_for(request, v.pop("branch_id"))
        o = procurement.order(branch=branch, warehouse=warehouse_for(request, branch, v.pop("warehouse_id", None)), user=request.user, **v)
        return Response(order_out(_orders().get(id=o.id)), status=status.HTTP_201_CREATED)


class OrderView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS, "PUT": "inventory.order"}

    @extend_schema(operation_id="purchasing_orders_one", responses=dict)
    def get(self, request, pk):
        return Response(order_out(_one(request, _orders(), pk)))

    @extend_schema(request=OrderEditIn, responses=dict)
    def put(self, request, pk):
        o, v = _one(request, _orders(), pk), _valid(OrderEditIn, request)
        procurement.edit(o, warehouse=warehouse_for(request, o.branch, v.pop("warehouse_id", None)), user=request.user, **v)
        return Response(order_out(_orders().get(id=pk)))


class OrderStepView(TenantAPIView):
    """submit, approve, send-back (reason), close (reason; cancels an order nothing arrived for)."""
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.order"}

    @extend_schema(operation_id="purchasing_orders_step", request=PurchaseNoteIn, responses=dict)
    @idempotent
    def post(self, request, pk, action):
        o, v, user = _one(request, _orders(), pk), _valid(PurchaseNoteIn, request), request.user
        if action in ("approve", "send-back"):
            _need(request, procurement.APPROVE)
        if action == "submit":
            procurement.submit(o, user=user)
        elif action == "approve":
            procurement.approve(o, user=user)
        elif action == "send-back":
            procurement.send_back(o, user=user, reason=v["reason"])
        elif action == "close":
            procurement.close(o, user=user, reason=v["reason"])
        else:
            raise DomainError(code="bad_action")
        return Response(order_out(_orders().get(id=pk)))


class OrderReceiveView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=OrderReceiveIn, responses={201: dict})
    @idempotent
    def post(self, request, pk):
        o, v = _one(request, _orders(), pk), _valid(OrderReceiveIn, request)
        grn = procurement.receive(o, user=request.user, warehouse=warehouse_for(request, o.branch, v.get("warehouse_id")), notes=v["notes"], supplier_ref=v["supplier_ref"],
                                  pay=v["pay"], bank_id=v["bank_id"], reference=v["reference"], tax=v["tax"], lines=[{**x, "batches": batch_rows(x["batches"])} for x in v["lines"]])
        return Response({**order_out(_orders().get(id=pk)), "receipt": {"id": grn.id, "number": grn.number, "total": str(grn.total)}}, status=status.HTTP_201_CREATED)


# ---------- after the goods arrived ----------
def _receipt_branch(o):
    return o.receipt.branch_id


class ReceiptView(TenantAPIView):
    """One receipt with everything that happened to it: invoice, returns, landed costs."""
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        g = _one(request, GoodsReceipt.objects.select_related("supplier", "branch", "warehouse", "bill", "order").prefetch_related("lines__product__base_unit", "lines__landed"), pk)
        gone, bill = purchasing.returned_qty(g.lines.all()), getattr(g, "bill", None)
        costs = LandedCost.objects.select_related("bill__supplier").filter(lines__receipt_line__receipt=g).distinct()
        return Response({"id": g.id, "number": g.number, **_branch(g.branch), "warehouse_id": g.warehouse_id, "warehouse": g.warehouse.name if g.warehouse else None,
                         "supplier_id": g.supplier_id, "supplier": g.supplier.name, "received_on": g.received_on, "total": str(g.total),
                         "expected_bill": str(purchasing.expected_bill(g)), "order": {"id": g.order_id, "number": g.order.number} if g.order else None,
                         "bill": {"id": bill.id, "supplier_ref": bill.supplier_ref, "amount": str(bill.amount), "tax": str(bill.tax), "balance": str(purchasing.bill_balance(bill))} if bill else None,
                         "lines": [{"id": ln.id, **_product(ln.product), "qty": qty_text(ln.qty), "returned": qty_text(gone.get(ln.id, 0)),
                                    "left": qty_text(ln.qty - gone.get(ln.id, Decimal("0"))), "unit_cost": str(ln.unit_cost), "line_total": str(ln.line_total),
                                    "landed": str(money(sum((x.amount for x in ln.landed.all()), Decimal("0"))))} for ln in g.lines.all()],
                         "landed": [{"number": c.number, "kind": c.kind, "supplier": c.bill.supplier.name, "amount": str(c.bill.amount)} for c in costs]})


class SupplierReturnLineIn(serializers.Serializer):
    line_id = serializers.IntegerField()
    qty = serializers.DecimalField(**QTY)
    batches = BatchIn(many=True, required=False, default=list)
    serials = serializers.ListField(child=serializers.CharField(max_length=60), required=False, default=list, max_length=2000)


class SupplierReturnIn(serializers.Serializer):
    receipt_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=200)
    lines = SupplierReturnLineIn(many=True)


def _returns():
    return (SupplierReturn.objects.select_related("receipt__branch", "receipt__supplier", "created_by")
            .prefetch_related("lines__receipt_line__product__base_unit", "applied__bill", "refunds").order_by("-id"))


def return_out(d):
    return {"id": d.id, "number": d.number, **_branch(d.receipt.branch), "receipt_id": d.receipt_id, "receipt": d.receipt.number, "supplier_id": d.receipt.supplier_id,
            "supplier": d.receipt.supplier.name, "returned_on": d.returned_on, "total": str(d.total), "tax": str(d.tax), "reason": d.reason, "by": _who(d.created_by), "before_bill": d.before_bill,
            "open": str(payables.open_credit(d)), "lines": [{**_product(x.receipt_line.product), "qty": qty_text(x.qty), "amount": str(x.amount)} for x in d.lines.all()],
            "applied": [{"bill": a.bill.supplier_ref, "amount": str(a.amount), "on": a.paid_on} for a in d.applied.all()],
            "refunds": [{"method": r.method, "reference": r.reference, "amount": str(r.amount), "on": r.received_on} for r in d.refunds.all()]}


class SupplierReturnsView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS, "POST": "inventory.purchase"}

    @extend_schema(parameters=[P("branch_id", int), P("supplier_id", int)], responses=dict)
    def get(self, request):
        qs, sup = _mine(request, _returns(), "receipt__branch"), request.query_params.get("supplier_id", "")
        return Response(_page(request, qs.filter(receipt__supplier_id=int(sup)) if sup.isdigit() else qs, lambda rows: [return_out(d) for d in rows]))

    @extend_schema(request=SupplierReturnIn, responses={201: dict})
    @idempotent
    def post(self, request):
        v = _valid(SupplierReturnIn, request)
        g = _one(request, GoodsReceipt.objects.select_related("branch"), v["receipt_id"])
        d = payables.send_back(receipt=g, warehouse=warehouse_for(request, g.branch, v.get("warehouse_id")), reason=v["reason"], user=request.user,
                               lines=[{**x, "batches": batch_rows(x["batches"])} for x in v["lines"]])
        return Response(return_out(_returns().get(id=d.id)), status=status.HTTP_201_CREATED)


class DebitApplyIn(serializers.Serializer):
    bill_id = serializers.IntegerField()
    amount = serializers.DecimalField(**MONEY)


class ReturnApplyView(TenantAPIView):
    """Use what is left of a debit note on another bill of the same supplier."""
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=DebitApplyIn, responses=dict)
    @idempotent
    def post(self, request, pk):
        d, v = _one(request, _returns(), pk, _receipt_branch), _valid(DebitApplyIn, request)
        bill = get_object_or_404(SupplierBill.objects.select_related("receipt", "branch"), pk=v["bill_id"])
        branch_for(request, bill.place.id)
        payables.use_credit(doc=d, bill=bill, amount=v["amount"], user=request.user)
        return Response(return_out(_returns().get(id=pk)))


class SupplierRefundIn(BankIn):
    amount = serializers.DecimalField(**MONEY)
    method = serializers.ChoiceField(choices=["transfer", "cash"], default="transfer")
    reference = _text(max_length=60)


class ReturnRefundView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"POST": "inventory.purchase"}

    @extend_schema(request=SupplierRefundIn, responses=dict)
    @idempotent
    def post(self, request, pk):
        d, v = _one(request, _returns(), pk, _receipt_branch), _valid(SupplierRefundIn, request)
        payables.refund(doc=d, user=request.user, **v)
        return Response(return_out(_returns().get(id=pk)))


class LandedCostIn(serializers.Serializer):
    receipt_ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=50)
    supplier_id = serializers.IntegerField()
    supplier_ref = serializers.CharField(max_length=60)
    kind = serializers.ChoiceField(choices=LandedCost.Kind.choices)
    method = serializers.ChoiceField(choices=LandedCost.Method.choices, default="value")
    amount = serializers.DecimalField(**MONEY)
    due_date = serializers.DateField(required=False, allow_null=True)
    tax = serializers.DecimalField(**MONEY, default=0)      # inside amount
    note = _text(max_length=200)


def landed_out(c):
    lines = list(c.lines.all())
    return {"id": c.id, "number": c.number, "kind": c.kind, "method": c.method, "supplier": c.bill.supplier.name, "supplier_ref": c.bill.supplier_ref, "amount": str(c.bill.amount), "tax": str(c.bill.tax),
            "on": c.bill.bill_date, "bill_id": c.bill_id, "balance": str(purchasing.bill_balance(c.bill)), "note": c.note,
            "receipts": sorted({x.receipt_line.receipt.number for x in lines}), "to_stock": str(money(sum((x.to_stock for x in lines), Decimal("0")))),
            "lines": [{**_product(x.receipt_line.product), "amount": str(x.amount), "to_stock": str(x.to_stock)} for x in lines]}


class LandedCostsView(TenantAPIView):
    required_feature = "landed_cost"
    required_permissions = {"GET": BUYERS, "POST": "inventory.purchase"}

    def _qs(self):
        return LandedCost.objects.select_related("bill__supplier").prefetch_related("lines__receipt_line__product__base_unit", "lines__receipt_line__receipt").order_by("-id")

    @extend_schema(parameters=[P("branch_id", int)], responses=dict)
    def get(self, request):
        return Response(_page(request, _mine(request, self._qs(), "bill__branch"), lambda rows: [landed_out(c) for c in rows]))

    @extend_schema(request=LandedCostIn, responses={201: dict})
    @idempotent
    def post(self, request):
        v = _valid(LandedCostIn, request)
        ids = set(v.pop("receipt_ids"))
        receipts = list(GoodsReceipt.objects.select_related("branch").filter(id__in=ids))
        if len(receipts) != len(ids):
            raise DomainError(code="receipt_unknown")
        for g in receipts:
            branch_for(request, g.branch_id)
        c = payables.add_landed_cost(receipts=receipts, user=request.user, **v)
        return Response(landed_out(self._qs().get(id=c.id)), status=status.HTTP_201_CREATED)


# ---------- suppliers ----------
def _period(request):
    today = accounting_date()
    try:
        d_to = date.fromisoformat(request.query_params.get("to") or today.isoformat())
        d_from = date.fromisoformat(request.query_params.get("from") or (d_to - timedelta(days=90)).isoformat())
    except ValueError:
        raise DomainError(code="date_invalid") from None
    if d_from > d_to:
        raise DomainError(code="date_invalid")
    return d_from, d_to


PERIOD = [P("from"), P("to")]


class SupplierView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": ACCOUNTS, "PATCH": "inventory.order"}

    def _out(self, request, s):
        p = supplier_accounts.Papers(request.membership.branch_ids(), s)
        owed = payables.owed(p)
        return {**SupplierSerializer(s).data, "owed": str(owed), "over_limit": s.credit_limit is not None and owed > s.credit_limit,
                "open_debit_notes": [{"id": d.id, "number": d.number, "open": str(o)} for d in p.returns
                                     if (o := payables.open_credit(d)) > 0]}

    @extend_schema(responses=dict)
    def get(self, request, pk):
        return Response(self._out(request, get_object_or_404(Supplier, pk=pk)))

    @extend_schema(request=SupplierSerializer, responses=dict)
    def patch(self, request, pk):
        sup = get_object_or_404(Supplier, pk=pk)
        s = SupplierSerializer(sup, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        fields = sorted(s.validated_data)
        s.save()
        audit("inventory.supplier_changed", tenant_id=request.tenant_id, actor=request.user, obj=sup, data={"fields": fields})
        return Response(self._out(request, sup))


class StatementView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": ACCOUNTS}

    @extend_schema(parameters=PERIOD, responses=dict)
    def get(self, request, pk):
        return Response(payables.statement(supplier_accounts.Papers(request.membership.branch_ids(), get_object_or_404(Supplier, pk=pk)), *_period(request)))


class PerformanceView(TenantAPIView):
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS}

    @extend_schema(parameters=PERIOD, responses=dict)
    def get(self, request):
        return Response(payables.performance(*_period(request), branch_ids=request.membership.branch_ids()))


class HistoryView(TenantAPIView):
    """What a product was bought for: every receipt, newest first."""
    required_feature = FEATURE
    required_permissions = {"GET": BUYERS}

    @extend_schema(parameters=[OpenApiParameter("product_id", int, required=True), P("supplier_id", int)], responses=dict)
    def get(self, request):
        pid, sup, ids = request.query_params.get("product_id", ""), request.query_params.get("supplier_id", ""), request.membership.branch_ids()
        qs = GoodsReceiptLine.objects.select_related("receipt__supplier", "receipt__branch").filter(product_id=int(pid) if pid.isdigit() else 0).order_by("-id")
        if sup.isdigit():
            qs = qs.filter(receipt__supplier_id=int(sup))
        if ids is not None:
            qs = qs.filter(receipt__branch_id__in=ids)
        return Response(_page(request, qs, lambda rows: [{"on": x.receipt.received_on, "number": x.receipt.number, "supplier_id": x.receipt.supplier_id,
                                                          "supplier": x.receipt.supplier.name, "branch": x.receipt.branch.name_ar, "qty": qty_text(x.qty),
                                                          "unit_cost": str(x.unit_cost)} for x in rows]))
