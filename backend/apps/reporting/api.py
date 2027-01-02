"""One endpoint for every retail report: the list a member may open, one report's rows, and its file."""
import csv
import hashlib
import io
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.core.errors import DomainError
from apps.core.money import money
from apps.features.services import resolve
from apps.inventory.api.stock import may_use
from apps.inventory.services import layers
from apps.pos.api.report_views import _range, _SafeCsv, _scope
from apps.reporting import buying, finance, insights, sales, sections, stock  # noqa: F401 -- each fills the list of reports
from apps.reporting.core import COST, REPORTS, Col, Ctx, Pages, Report, ordered, plain
from apps.tenancy.api.base import TenantAPIView

PAGE, EXPORT_MAX = 100, 50000
P = OpenApiParameter
PARAMS = [P("from", str), P("to", str), P("compare", str, enum=["previous", "year"]), P("branch_id", int), P("warehouse_id", int, description="0 = shop floor"),
          P("product_id", int), P("category_id", int), P("brand_id", int), P("supplier_id", int), P("days", int)]


def usable_for(request) -> set[str]:
    if not hasattr(request, "_usable"):       # asked once for each report in the list
        request._usable = resolve.anywhere(request.tenant_id)
    return request._usable


def may_open(request, x) -> bool:
    """x: a report or an insight."""
    me, usable = request.membership, usable_for(request)
    return (any(me.has_perm(p) for p in x.perms) and (not x.feature or x.feature in usable) and not (getattr(x, "whole_company", False) and me.branch_ids() is not None))


def find(request, code) -> Report:
    r = REPORTS.get(code)
    if r is None:
        raise NotFound()
    if not may_open(request, r):
        raise PermissionDenied("No access to this report")
    return r


def _int(request, key):
    v = request.query_params.get(key, "")
    if v == "":
        return None
    if not v.isdigit() or len(v) > 9:
        raise DomainError(code="filter_invalid", details={"field": key})
    return int(v)


def context(request, filters) -> Ctx:
    """Only the filters the report knows are read, so an ignored one is never mistaken for an applied one."""
    d_from, d_to = _range(request)
    place = _int(request, "warehouse_id") if "place" in filters else None
    if place is not None:
        may_use(request, place)
    get = {f: _int(request, f"{f}_id") if f in filters else None for f in ("product", "category", "brand", "supplier")}
    return Ctx(d_from, d_to, _scope(request) if "branch" in filters else None, request.membership.place_ids(), place, *get.values(),
               days=min(_int(request, "days") or 30, 730), cost=request.membership.has_perm(COST))


def run(request, r: Report):
    compare = request.query_params.get("compare", "") if "compare" in r.filters else ""
    if compare not in ("", "previous", "year"):
        raise DomainError(code="filter_invalid", details={"field": "compare"})
    ctx = context(request, r.filters)
    if r.whole_company:
        ctx.branch_ids = None
    t = r.fn(ctx, compare)
    if not ctx.cost:
        t.cols = [c for c in t.cols if not c.cost]
        t.facts = [f for f in t.facts if not f[0].cost]
    return ctx, compare, t


def column(c):
    return {"key": c.key, "type": c.type, "ar": c.ar, "en": c.en}


def line(cols, row):
    return {c.key: plain(c, row.get(c.key)) for c in cols} | ({"_key": row["_key"]} if row.get("_key") else {})


class RetailReportsView(TenantAPIView):
    required_feature = "retail_reports"

    @extend_schema(operation_id="retail_reports_list", responses={200: {"type": "array", "items": {"type": "object"}}})
    def get(self, request):
        fifo = layers.costing() != "average"

        def note(r):
            return dict(zip(("note_ar", "note_en"), r.fifo_note if fifo and r.fifo_note else (r.note_ar, r.note_en), strict=True))
        return Response([{"code": r.code, "group": r.group, "ar": r.ar, "en": r.en, **note(r), "filters": r.filters} for r in REPORTS.values() if may_open(request, r)])


class RetailReportView(TenantAPIView):
    required_feature = "retail_reports"

    @extend_schema(parameters=[*PARAMS, P("page", int), P("sort", str, description="a column's key; - before it for the largest first"), P("lang", str, enum=["ar", "en"])], responses=dict)
    def get(self, request, code):
        r = find(request, code)
        ctx, compare, t = run(request, r)
        page, sort = _int(request, "page") or 1, request.query_params.get("sort", "")
        rows, lazy = t.rows, isinstance(t.rows, Pages)
        col = next((c for c in t.cols if c.key == sort.lstrip("-")), None)
        if col and not lazy:
            rows = ordered(rows, col, sort.startswith("-"), int(request.query_params.get("lang") == "en"))
        n = len(rows)
        was = ctx.before(compare) if compare else None
        return Response({"code": r.code, "from": ctx.d_from, "to": ctx.d_to, "compare": {"from": was.d_from, "to": was.d_to} if was else None,
                         "columns": [column(c) for c in t.cols], "rows": [line(t.cols, x) for x in rows[(page - 1) * PAGE:page * PAGE]], "sortable": not lazy,
                         "totals": {c.key: plain(c, t.totals[c.key]) for c in t.cols if t.totals.get(c.key) is not None and c.type not in ("text", "name", "date", "time")} if n else {},
                         "facts": [column(c) | {"value": plain(c, v)} for c, v in t.facts], "count": n, "page": page, "pages": max((n + PAGE - 1) // PAGE, 1)})


TITLES = {"ar": ("من", "إلى", "الإجمالي"), "en": ("From", "To", "Total")}


def cell(c, v, lang):
    """A spreadsheet's value: numbers stay numbers, text stays text."""
    if v is None:
        return ""
    if c.type == "name":
        return v[lang]
    if c.type == "money":
        return money(v)
    if c.type == "time":
        return timezone.localtime(v).strftime("%Y-%m-%d %H:%M")
    if c.type == "date":
        return v.isoformat()
    return v


class RetailReportFileView(TenantAPIView):
    """The whole report as .xlsx or .csv. Recorded in the audit log."""
    required_feature = "retail_reports"
    required_permissions = {"GET": "data.export"}

    @extend_schema(parameters=[*PARAMS, P("type", str, enum=["xlsx", "csv"]), P("lang", str, enum=["ar", "en"])], responses={200: bytes})
    def get(self, request, code):
        from apps.audit.services.log import record as audit
        r = find(request, code)
        ctx, _, t = run(request, r)
        if len(t.rows) > EXPORT_MAX:
            raise DomainError(code="export_too_large", details={"max": EXPORT_MAX})
        kind, lang = request.query_params.get("type", "xlsx"), int(request.query_params.get("lang") == "en")
        if kind not in ("xlsx", "csv"):
            raise DomainError(code="filter_invalid", details={"field": "type"})
        words = TITLES["en" if lang else "ar"]
        head = [[r.en if lang else r.ar]] + ([[words[0], ctx.d_from.isoformat(), words[1], ctx.d_to.isoformat()]] if "period" in r.filters else [])
        head += [[c.en if lang else c.ar, cell(c, v, lang)] for c, v in t.facts]
        table = [[c.en if lang else c.ar for c in t.cols], *([cell(c, x.get(c.key), lang) for c in t.cols] for x in t.rows[:])]
        if t.totals and len(t.rows):
            sums = [cell(c, t.totals.get(c.key), lang) if c.type not in ("text", "name", "date", "time") else "" for c in t.cols]
            table.append([words[2], *sums[1:]] if sums[0] == "" else sums)
        audit("report.exported", tenant_id=request.tenant_id, actor=request.user, data={"report": code, "type": kind, "rows": len(t.rows), "from": ctx.d_from.isoformat(), "to": ctx.d_to.isoformat()})
        body, mime = (_xlsx if kind == "xlsx" else _csv)([*head, [], *table], len(head) + 2, bool(lang))
        resp = HttpResponse(body, content_type=mime)
        resp["Content-Disposition"] = f'attachment; filename="qassa-{code}-{ctx.d_to.isoformat()}.{kind}"'
        return resp


def _csv(rows, header_at, english):
    buf = io.StringIO()
    w = _SafeCsv(csv.writer(buf))
    for x in rows:
        w.writerow([str(v) if v != "" else "" for v in x])
    return "\ufeff" + buf.getvalue(), "text/csv; charset=utf-8"


def _xlsx(rows, header_at, english):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("KUW1")
    ws.sheet_view.rightToLeft = not english
    ws.freeze_panes = f"A{header_at + 1}"
    for i in range(1, 27):
        ws.column_dimensions[chr(64 + i)].width = 18
    for n, x in enumerate(rows, start=1):
        out = []
        for v in x:
            c = WriteOnlyCell(ws, value=ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v)
            if isinstance(v, str):
                c.data_type = "s"       # a name that starts with = is a name, not a formula
            if n in (1, header_at):
                c.font = Font(bold=True)
            out.append(c)
        ws.append(out)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class InsightsView(TenantAPIView):
    """What deserves a look today, for the company or one branch. Worked out on the spot from the company's own records."""
    required_feature = "insights"

    @extend_schema(parameters=[P("branch_id", int), P("only", str)], responses=dict)
    def get(self, request):
        import time
        from django.core.cache import cache
        ctx, out, only = context(request, ("branch",)), [], request.query_params.get("only", "")
        me = [x.code for x in insights.INSIGHTS.values() if may_open(request, x)]
        kept = "insights:" + hashlib.sha256(repr((request.tenant_id, sorted(me), ctx, only, sorted(r for r in REPORTS if may_open(request, REPORTS[r])))).encode()).hexdigest()
        if hit := cache.get(kept):
            return Response(hit)
        began = time.monotonic()
        for x in insights.INSIGHTS.values():
            if only not in ("", x.code) or not may_open(request, x):
                continue
            f = x.fn(ctx)
            if not f.rows:
                continue
            cols = [c for c in f.cols if ctx.cost or not c.cost]
            report = x.report if x.report and may_open(request, REPORTS[x.report]) and "retail_reports" in usable_for(request) else ""
            shown = f.rows if only else f.rows[:insights.LIMIT]
            out.append({"code": x.code, "level": f.level, "nature": x.nature, "ar": x.ar, "en": x.en, "why_ar": x.why_ar, "why_en": x.why_en, "report": report, "columns": [column(c) for c in cols],
                        "rows": [line(cols, r) for r in shown[:500]], "count": len(f.rows) + f.more})
        order = [insights.URGENT, insights.LOOK, insights.INFO]
        found = {"as_of": timezone.now().isoformat(), "items": sorted(out, key=lambda x: order.index(x["level"]))}
        if time.monotonic() - began > 2:       # a very large shop: the answer is kept for a quarter of an hour, and says when it was worked out
            cache.set(kept, found, 900)
        return Response(found)


class SectionView(TenantAPIView):
    """The summary of one section of a shop: only the figures and lists whose own page this member may open."""

    @extend_schema(operation_id="section_summary", parameters=[P("branch_id", int)], responses=dict)
    def get(self, request, code):
        import time
        from django.core.cache import cache
        if code not in sections.ITEMS or request.membership.tenant.default_business_type != "retail":
            raise NotFound()
        ctx = context(request, ("branch",))
        ctx._usable = usable_for(request)
        mine = [x for x in sections.ITEMS[code] if may_open(request, x)]
        kept = "section:" + hashlib.sha256(repr((request.tenant_id, code, [x.code for x in mine], ctx, "hardware" in ctx._usable)).encode()).hexdigest()
        if hit := cache.get(kept):
            return Response(hit)
        began, figures, lists = time.monotonic(), [], []
        for x in mine:
            got = x.fn(ctx)
            head = {"code": x.code, "ar": x.ar, "en": x.en, "to": x.to, "all_branches": x.all_branches}
            if x.type:
                was = got if isinstance(got, sections.Beside) else None
                v = was.value if was else got
                if v is not None:
                    c = Col(x.code, x.type, x.ar, x.en)
                    figures.append(head | {"type": x.type, "value": plain(c, v), "beside": {"ar": was.ar, "en": was.en, "value": plain(c, was.was)} if was else None})
                continue
            cols, n = [c for c in got.cols if ctx.cost or not c.cost], len(got.rows)
            most = 20 if x.look == "checks" else 7 if x.look == "days" else sections.FIRST
            lists.append(head | {"look": x.look, "columns": [column(c) for c in cols], "rows": [line(cols, r) for r in got.rows[:most]], "count": n})
        found = {"code": code, "as_of": timezone.now().isoformat(), "figures": figures, "lists": lists}
        if time.monotonic() - began > 1:       # a very large shop: kept for five minutes, and the screen says when it was worked out
            cache.set(kept, found, 300)
        return Response(found)


class TogetherView(TenantAPIView):
    """What is often bought with one product: a suggestion for the cashier or the shelf."""
    required_feature = "insights"
    required_permissions = {"GET": ("pos.sell", "pos.invoices.view")}

    @extend_schema(parameters=[P("branch_id", int)], responses=dict)
    def get(self, request, pk):
        found = insights.pairs(context(request, ("branch",)), pk)[:5]
        names = stock.product_names([r["b"] for r in found])
        return Response({"items": [{"product_id": r["b"], "name_ar": names[r["b"]]["name"][0], "name_en": names[r["b"]]["name"][1], "times": r["times"], "confidence": str(r["confidence"])} for r in found]})


class TillTogetherView(TenantAPIView):
    """What the till suggests with a product: often bought with it here, sellable now, never restricted goods. Worked out at most once an hour for each product."""
    required_feature = "retail_pos"
    required_permissions = {"GET": "pos.sell"}

    @extend_schema(operation_id="pos_together", parameters=[P("branch_id", int, required=True)], responses=dict)
    def get(self, request, pk):
        from django.core.cache import cache
        from apps.features.services import goods
        from apps.inventory.api.retail import filter_products, product_out
        from apps.tenancy.api.base import branch_for
        from apps.tenancy.services import till
        branch = branch_for(request, request.query_params.get("branch_id"))
        if not till.switches(branch.id)["till_together"]:       # the switch in the till settings
            return Response({"results": []})
        kept = f"till-together:{request.tenant_id}:{branch.id}:{pk}"
        ids = cache.get(kept)
        if ids is None:
            ids = [r["b"] for r in insights.pairs(context(request, ("branch",)), pk)[:10]]
            cache.set(kept, ids, 3600)
        rows = {p.id: p for p in filter_products({"till": "true"}).filter(id__in=ids)}
        kinds = goods.kinds_of(rows.values())
        out = [product_out(rows[i], branch_id=branch.id) for i in ids if i in rows and not kinds[i]]
        return Response({"results": [p for p in out if not p["stocked"] or Decimal(p["stock"]) > 0][:5]})
