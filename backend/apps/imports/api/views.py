import csv
import io

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.features.services import resolve
from apps.imports.models import ImportJob
from apps.imports.services import jobs
from apps.imports.services.kinds import KINDS
from apps.tenancy.api.base import TenantAPIView, branch_for


def shows_rows(request, job) -> bool:
    """A sheet may hold what the goods cost: whoever may not see costs sees only the sheets they uploaded."""
    with_cost = {"unit_cost", "purchase_price"} & {c.key for c in jobs.kind_of(job.kind).columns}
    return not with_cost or job.created_by_id == request.user.id or request.membership.has_perm("report.view.cost_profit")


class JobOut(serializers.ModelSerializer):
    progress = serializers.SerializerMethodField()
    sample = serializers.SerializerMethodField()
    errors = serializers.SerializerMethodField()
    created_by = serializers.CharField(source="created_by.full_name")

    class Meta:
        model = ImportJob
        fields = ["id", "kind", "filename", "status", "headers", "row_count", "mapping", "options", "progress", "result", "errors", "sample",
                  "created_by", "created_at", "finished_at"]

    def get_progress(self, obj) -> int:
        return jobs.progress(obj)

    def get_sample(self, obj) -> list[list[str]]:
        return [r[1:] for r in obj.rows[:10]] if shows_rows(self.context["request"], obj) else []

    def get_errors(self, obj) -> list[dict]:
        return obj.errors[:100] if shows_rows(self.context["request"], obj) else [{**e, "value": ""} for e in obj.errors[:100]]


class _ImportView(TenantAPIView):
    """Everyone with a permission one kind needs may open the center; each kind then checks its own."""
    required_feature = "import_center"

    def _may(self, request, code):
        kind = jobs.kind_of(code)
        if not request.membership.has_perm(kind.permission):
            raise PermissionDenied(f"Missing permission: {kind.permission}")
        if kind.feature != "import_center":
            resolve.require(request.tenant_id, kind.feature)
        return kind

    def _out(self, job):
        return JobOut(job, context={"request": self.request}).data

    def _job(self, request, pk):
        job = get_object_or_404(ImportJob.objects.select_related("created_by"), pk=pk)
        self._may(request, job.kind)
        return job


class ImportKindsView(_ImportView):
    @extend_schema(responses=dict)
    def get(self, request):
        usable = resolve.anywhere(request.tenant_id)
        return Response([{"code": k.code, "needs_branch": k.needs_branch, "all_or_nothing": k.all_or_nothing,
                          "columns": [{"key": c.key, "name_ar": c.ar, "name_en": c.en, "required": c.required} for c in k.columns]}
                         for k in KINDS.values() if request.membership.has_perm(k.permission) and k.feature in usable])


class ImportTemplateView(_ImportView):
    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, kind):
        from openpyxl import Workbook
        k = self._may(request, kind)
        lang = "en" if request.query_params.get("lang") == "en" else "ar"
        wb = Workbook()
        ws = wb.active
        ws.sheet_view.rightToLeft = lang == "ar"
        for i, c in enumerate(k.columns, start=1):
            ws.cell(1, i, getattr(c, lang))
            ws.cell(2, i, c.sample).number_format = "@"
            ws.column_dimensions[ws.cell(1, i).column_letter].width = 20
        out = io.BytesIO()
        wb.save(out)
        r = HttpResponse(out.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = f'attachment; filename="{k.code}.xlsx"'
        return r


class ImportsView(_ImportView):
    parser_classes = [MultiPartParser]

    @extend_schema(operation_id="imports_list", responses=JobOut(many=True))
    def get(self, request):
        kinds = [k.code for k in KINDS.values() if request.membership.has_perm(k.permission)]
        return Response(JobOut(ImportJob.objects.select_related("created_by").defer("rows").filter(kind__in=kinds).order_by("-id")[:50], many=True, context={"request": request}).data)

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses={201: JobOut})
    def post(self, request):
        code = request.data.get("kind", "")
        self._may(request, code)
        job = jobs.upload(code, request.FILES.get("file"), user=request.user, tenant_id=request.tenant_id)
        return Response(self._out(job), status=status.HTTP_201_CREATED)


class ImportJobView(_ImportView):
    @extend_schema(operation_id="imports_one", responses=JobOut)
    def get(self, request, pk):
        return Response(self._out(self._job(request, pk)))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        """Throw away an upload that was never imported. A finished import stays in the history."""
        from apps.core.errors import DomainError
        job = self._job(request, pk)
        if job.status in (ImportJob.Status.DONE, ImportJob.Status.RUNNING, ImportJob.Status.CHECKING):
            raise DomainError(code="import_done")
        job.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CheckIn(serializers.Serializer):
    mapping = serializers.DictField(child=serializers.IntegerField(allow_null=True), required=False)
    update_existing = serializers.BooleanField(default=False)
    allow_repeat = serializers.BooleanField(default=False)
    branch_id = serializers.IntegerField(required=False, allow_null=True)


class ImportCheckView(_ImportView):
    @extend_schema(request=CheckIn, responses=JobOut)
    def post(self, request, pk):
        job = self._job(request, pk)
        s = CheckIn(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        options = {"update_existing": v["update_existing"], "allow_repeat": v["allow_repeat"]}
        if v.get("branch_id"):
            options["branch_id"] = branch_for(request, v["branch_id"]).id
        return Response(self._out(jobs.start(job.id, user=request.user, commit=False, mapping=v.get("mapping"), options=options)))


class CommitIn(serializers.Serializer):
    skip_errors = serializers.BooleanField(default=False)


class ImportCommitView(_ImportView):
    @extend_schema(request=CommitIn, responses=JobOut)
    def post(self, request, pk):
        job = self._job(request, pk)
        s = CommitIn(data=request.data)
        s.is_valid(raise_exception=True)
        if job.options.get("branch_id"):
            branch_for(request, job.options["branch_id"])
        return Response(self._out(jobs.start(job.id, user=request.user, commit=True, options=s.validated_data)))


class ImportErrorsView(_ImportView):
    """Every problem with its row number, as a CSV the shop can fix and upload again."""
    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk):
        job = self._job(request, pk)
        if not shows_rows(request, job):
            raise PermissionDenied("Missing permission: report.view.cost_profit")
        rows = {r[0]: r[1:] for r in job.rows}
        safe = lambda v: f"'{v}" if str(v)[:1] in "=+-@\t\r" else v     # noqa: E731 — a cell never becomes a formula
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["row", "error", "value", *map(safe, job.headers)])
        for e in job.errors:
            w.writerow([e["row"], e["code"], safe(e["value"]), *map(safe, rows.get(e["row"], []))])
        r = HttpResponse("\ufeff" + out.getvalue(), content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = f'attachment; filename="import-{job.id}-errors.csv"'
        return r
