"""What the handheld app needs beyond the stock endpoints: tasks for the people on the floor and each person's own history."""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import qty_text
from apps.core.services.infra import idempotent
from apps.inventory.api.retail import _page
from apps.inventory.api.stock import P, may_use, my_places, warehouse_for
from apps.inventory.models import PurchaseOrder, StockCount, StockMove, StockTask, StockTransfer
from apps.tenancy.api.base import TenantAPIView, branch_for
from apps.tenancy.models import Membership

ASSIGN = "inventory.count.approve"      # whoever signs off the counts hands out the work


def _tasks():
    return StockTask.objects.select_related("branch", "warehouse", "assigned_to__user", "created_by", "closed_by", "count", "order", "transfer")


def task_out(t, me=None) -> dict:
    doc = t.count or t.order or t.transfer
    return {"id": t.id, "kind": t.kind, "title": t.title, "note": t.note, "status": t.status, "due_on": t.due_on,
            "late": t.status == "open" and t.due_on is not None and t.due_on < business_date(),
            "branch_id": t.branch_id, "branch_name": t.branch.name_ar, "branch_name_en": t.branch.name_en,
            "warehouse_id": t.warehouse_id, "place": t.warehouse.name if t.warehouse_id else "",
            "assigned_to": t.assigned_to_id, "assigned_name": t.assigned_to.user.full_name if t.assigned_to_id else "", "mine": me is not None and t.assigned_to_id == me,
            "count_id": t.count_id, "order_id": t.order_id, "transfer_id": t.transfer_id, "document": doc.number if doc else "",
            "by": t.created_by.full_name, "at": t.created_at, "result": t.result,
            "closed_by": t.closed_by.full_name if t.closed_by_id else "", "closed_at": t.closed_at}


class StockTaskIn(serializers.Serializer):
    branch_id = serializers.IntegerField()
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    kind = serializers.ChoiceField(choices=StockTask.Kind.choices)
    title = serializers.CharField(max_length=120)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    assigned_to = serializers.IntegerField(required=False, allow_null=True)
    due_on = serializers.DateField(required=False, allow_null=True)
    count_id = serializers.IntegerField(required=False, allow_null=True)
    order_id = serializers.IntegerField(required=False, allow_null=True)
    transfer_id = serializers.IntegerField(required=False, allow_null=True)


def _able(m: Membership, branch_id, warehouse_id) -> bool:
    """Could this person do stock work in that place at all?"""
    branches, places = m.branch_ids(), m.place_ids()
    return m.has_perm("inventory.view") and (branches is None or branch_id in branches) and (places is None or (warehouse_id or 0) in places)


def _team():
    return Membership.objects.select_related("user", "role").filter(is_active=True, user__is_active=True).order_by("user__full_name")


class TaskPeopleView(TenantAPIView):
    """Who a task in this place can be given to: names only."""
    required_feature = "pda"
    required_permissions = {"GET": ASSIGN}

    @extend_schema(parameters=[P("branch_id", int, required=True), P("warehouse_id", int)], responses=dict)
    def get(self, request):
        branch = branch_for(request, request.query_params.get("branch_id"))
        wh = warehouse_for(request, branch, request.query_params.get("warehouse_id"))
        return Response([{"id": m.id, "name": m.user.full_name} for m in _team().filter(tenant_id=request.tenant_id) if _able(m, branch.id, wh.id if wh else None)])


class TasksView(TenantAPIView):
    """The open work of the caller: given to them, or to anyone in their places. ?all=1 shows a supervisor everybody's."""
    required_feature = "pda"
    required_permissions = {"GET": "inventory.view", "POST": ASSIGN}

    @extend_schema(operation_id="stock_tasks_list", parameters=[P("branch_id", int), P("status"), P("all"), P("page", int), P("page_size", int)], responses=dict)
    def get(self, request):
        q, me = request.query_params, request.membership
        qs, mine = _tasks().filter(my_places(request)), me.branch_ids()
        if q.get("branch_id"):
            qs = qs.filter(branch=branch_for(request, q["branch_id"]))
        elif mine is not None:
            qs = qs.filter(branch_id__in=mine)
        if not (q.get("all") == "1" and me.has_perm(ASSIGN)):
            qs = qs.filter(Q(assigned_to=me.pk) | Q(assigned_to__isnull=True))
        st = q.get("status", "open")
        if st in StockTask.Status.values:
            qs = qs.filter(status=st)
        qs = qs.order_by("due_on", "id") if st == "open" else qs.order_by("-id")
        return Response(_page(request, qs, lambda rows: [task_out(t, me.pk) for t in rows]))

    @extend_schema(request=StockTaskIn, responses={201: dict})
    @idempotent
    def post(self, request):
        s = StockTaskIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        branch = branch_for(request, v["branch_id"])
        wh = warehouse_for(request, branch, v.get("warehouse_id"))
        who = None
        if v.get("assigned_to"):
            who = _team().filter(tenant_id=request.tenant_id, id=v["assigned_to"]).first()
            if who is None or not _able(who, branch.id, wh.id if wh else None):
                raise DomainError(code="member_unknown")
        docs = {}
        for name, model, here in (("count", StockCount, Q(branch=branch)), ("order", PurchaseOrder, Q(branch=branch)), ("transfer", StockTransfer, Q(from_branch=branch) | Q(to_branch=branch))):
            if v.get(f"{name}_id"):
                docs[name] = model.objects.filter(here, id=v[f"{name}_id"]).first()
                if docs[name] is None:
                    raise DomainError(code="document_unknown")
        with transaction.atomic():
            t = StockTask.objects.create(branch=branch, warehouse=wh, kind=v["kind"], title=v["title"], note=v["note"], assigned_to=who, due_on=v.get("due_on"),
                                         created_by=request.user, **docs)
            audit("inventory.task_added", tenant_id=t.tenant_id, actor=request.user, obj=t, data={"kind": t.kind, "title": t.title, "to": t.assigned_to_id})
        return Response(task_out(t, request.membership.pk), status=status.HTTP_201_CREATED)


class StockTaskStepIn(serializers.Serializer):
    result = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class TaskStepView(TenantAPIView):
    """done (whoever it was given to, or a supervisor) or cancel (a supervisor)."""
    required_feature = "pda"
    required_permissions = {"POST": "inventory.view"}

    @extend_schema(operation_id="stock_tasks_step", request=StockTaskStepIn, responses=dict)
    @idempotent
    def post(self, request, pk, action):
        s = StockTaskStepIn(data=request.data)
        s.is_valid(raise_exception=True)
        if action not in ("done", "cancel"):
            raise DomainError(code="bad_action")
        boss = request.membership.has_perm(ASSIGN)
        with transaction.atomic():
            t = get_object_or_404(StockTask.objects.select_for_update(), pk=pk)
            branch_for(request, t.branch_id)
            may_use(request, t.warehouse_id)
            if not boss and (action == "cancel" or t.assigned_to_id not in (None, request.membership.pk)):
                raise PermissionDenied("Not your task")
            if t.status != StockTask.Status.OPEN:
                raise DomainError(code="task_closed")
            t.status = StockTask.Status.DONE if action == "done" else StockTask.Status.CANCELLED
            t.result, t.closed_by, t.closed_at = s.validated_data["result"], request.user, timezone.now()
            t.save(update_fields=["status", "result", "closed_by", "closed_at"])
            audit(f"inventory.task_{t.status}", tenant_id=t.tenant_id, actor=request.user, obj=t, reason=t.result)
        return Response(task_out(_tasks().get(id=t.id), request.membership.pk))


class MyMovesView(TenantAPIView):
    """What the caller themself moved, received, counted or wrote off, newest first."""
    required_feature = "pda"
    required_permissions = {"GET": "inventory.view"}

    @extend_schema(parameters=[P("page", int), P("page_size", int)], responses=dict)
    def get(self, request):
        qs = (StockMove.objects.filter(created_by=request.user).exclude(source_type__in=["pos.invoice", "pos.credit_note"])
              .select_related("product", "branch", "warehouse").order_by("-id"))
        return Response(_page(request, qs, lambda rows: [
            {"id": m.id, "product_id": m.product_id, "sku": m.product.sku, "name_ar": m.product.name_ar, "name_en": m.product.name_en, "kind": m.kind, "qty": qty_text(m.qty),
             "branch_name": m.branch.name_ar, "branch_name_en": m.branch.name_en, "place": m.warehouse.name if m.warehouse_id else "", "reason": m.reason, "at": m.created_at} for m in rows]))
