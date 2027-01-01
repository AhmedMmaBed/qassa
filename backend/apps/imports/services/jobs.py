"""An import from upload to history. Checking and importing run the same code; checking rolls everything back."""
import hashlib

from django.db import connection, transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.services.tabular import _norm, cell_text, read_table
from apps.identity.models import User
from apps.imports.models import ImportJob
from apps.imports.services.kinds import KINDS, Ctx, Kind
from apps.tenancy.services.review import IMPORT_FILES, IMPORT_ROWS, InReview, in_review

MAX_ROWS = 50_000
MAX_BYTES = 15 * 1024 * 1024
INLINE_ROWS = 500           # up to this many rows are answered at once; more run in the background
MAX_ERRORS = 5000
S = ImportJob.Status


def kind_of(code) -> Kind:
    if code not in KINDS:
        raise DomainError(code="import_kind_unknown")
    return KINDS[code]


def suggest(kind: Kind, headers: list[str]) -> dict:
    """Our column -> position in the sheet, from the header names."""
    lookup = {}
    for c in kind.columns:
        for name in (c.key, c.ar, c.en, *c.aliases):
            lookup.setdefault(_norm(name), c.key)
    out = {}
    for i, h in enumerate(headers):
        key = lookup.get(_norm(h))
        if key and key not in out:
            out[key] = i
    return out


def upload(kind_code, f, *, user, tenant_id) -> ImportJob:
    kind = kind_of(kind_code)
    if f is None:
        raise DomainError(code="import_bad_file")
    if f.size > MAX_BYTES:
        raise DomainError(code="import_too_big")
    checksum = hashlib.sha256(f.read()).hexdigest()
    f.seek(0)
    table = read_table(f, MAX_ROWS)
    headers = [cell_text(h)[:80] for h in table[0]]
    rows = [[n, *(cell_text(v)[:500] for v in r[:len(headers)])] for n, r in enumerate(table[1:], start=2) if any(v not in (None, "") for v in r)]
    if not rows:
        raise DomainError(code="import_empty")
    if in_review(tenant_id) and (len(rows) > IMPORT_ROWS or ImportJob.objects.count() >= IMPORT_FILES):
        raise InReview(code="in_review_limit", details={"limit": IMPORT_ROWS})
    job = ImportJob.objects.create(kind=kind.code, filename=(f.name or "")[-200:], checksum=checksum, headers=headers, rows=rows, row_count=len(rows),
                                   mapping=suggest(kind, headers), created_by=user)
    audit("import.uploaded", tenant_id=tenant_id, actor=user, obj=job, data={"kind": kind.code, "rows": len(rows)})
    return job


def _set_mapping(job, mapping, options):
    kind = kind_of(job.kind)
    keys = {c.key for c in kind.columns}
    if mapping is not None:
        clean = {k: int(i) for k, i in mapping.items() if i is not None}
        if set(clean) - keys or any(not 0 <= i < len(job.headers) for i in clean.values()) or len(set(clean.values())) != len(clean):
            raise DomainError(code="import_mapping_invalid")
        job.mapping = clean
    missing = [c.key for c in kind.columns if c.required and c.key not in job.mapping]
    if missing:
        raise DomainError(code="import_columns_missing", details={"missing": missing})
    if kind.needs_branch and not options.get("branch_id"):
        raise DomainError(code="branch_required")
    job.options = options


def start(job_id, *, user, commit: bool, mapping=None, options=None) -> ImportJob:
    """Queue (or run at once) a check or the import itself, with the rights of `user`, whoever uploaded the file. Importing twice is
    refused: the job is already done. What somebody else checked is checked again first: they may have matched the columns differently."""
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().get(id=job_id)
        if job.status in (S.CHECKING, S.RUNNING):
            raise DomainError(code="import_busy")
        if job.status == S.DONE:
            raise DomainError(code="import_done")
        if commit:
            if job.status != S.CHECKED or job.options.get("checked_by") != user.id:
                raise DomainError(code="import_not_checked")
            if job.errors and (kind_of(job.kind).all_or_nothing or not (options or {}).get("skip_errors")):
                raise DomainError(code="import_has_errors", details={"errors": len(job.errors)})
            if not job.options.get("allow_repeat") and ImportJob.objects.filter(kind=job.kind, checksum=job.checksum, status=S.DONE).exists():
                raise DomainError(code="import_repeated")
        else:
            _set_mapping(job, mapping, {**(options or {}), "checked_by": user.id})
            job.errors, job.result = [], {}
        job.status, job.progress = S.RUNNING if commit else S.CHECKING, 0
        job.save()
    if job.row_count <= INLINE_ROWS:
        execute(job.id, commit=commit, user_id=user.id)
    else:
        from apps.imports.tasks import run_job
        transaction.on_commit(lambda: run_job.delay(job.tenant_id, job.id, commit, user.id))
    return ImportJob.objects.get(id=job.id)


def _rows(job) -> list[dict]:
    m = job.mapping
    return [{"_row": r[0], **{k: r[i + 1] if i + 1 < len(r) else "" for k, i in m.items()}} for r in job.rows]


def execute(job_id, *, commit: bool, user_id):
    """All or nothing: a failure in the middle leaves no trace in the data, and the job can be run again."""
    job = ImportJob.objects.get(id=job_id)
    user = User.objects.get(id=user_id)
    kind, total = kind_of(job.kind), job.row_count
    ctx = Ctx(user=user, options={**job.options, "job_id": job.id}, tick=lambda i: None)
    if total > INLINE_ROWS:
        ctx.tick = _progress(job.id, max(total // 50, 1))
    try:
        with transaction.atomic():
            kind.run(_rows(job), ctx)
            if not commit or (ctx.errors and kind.all_or_nothing):
                transaction.set_rollback(True)
            else:
                connection.check_constraints()
    except DomainError as e:
        _finish(job, S.FAILED, ctx, error=e.code, details=e.details)
        return
    except Exception:
        _finish(job, S.FAILED, ctx, error="import_failed")
        raise
    if commit and ctx.errors and kind.all_or_nothing:
        _finish(job, S.FAILED, ctx, error="import_has_errors")
        return
    _finish(job, S.DONE if commit else S.CHECKED, ctx)


def _finish(job, status, ctx, error="", details=None):
    job.status, job.progress = status, job.row_count
    job.errors = ctx.errors[:MAX_ERRORS]
    job.result = {"created": ctx.created, "updated": ctx.updated, "skipped": ctx.skipped, "error_count": len(ctx.errors),
                  **{k: v for k, v in ctx.extra.items() if k in ("new_categories", "new_brands", "value")}, **({"error": error, "details": details or {}} if error else {})}
    if status == S.DONE:
        job.rows, job.finished_at = [], timezone.now()      # what was imported lives in its own tables now
        audit("import.done", tenant_id=job.tenant_id, actor=ctx.user, obj=job, data={"kind": job.kind, **job.result})
    job.save()


def _progress(job_id, step):
    """Written outside the import's own transaction (through the cache), so the screen sees it move."""
    from django.core.cache import cache

    def tick(i):
        if i % step == 0:
            cache.set(f"import-progress:{job_id}", i, 3600)
    return tick


def progress(job) -> int:
    from django.core.cache import cache
    return cache.get(f"import-progress:{job.id}", 0) if job.status in (S.CHECKING, S.RUNNING) else job.progress
