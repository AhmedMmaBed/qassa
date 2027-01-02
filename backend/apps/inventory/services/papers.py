"""The supplier's paper itself: pictures and PDFs kept with its purchase invoice, as long as the invoice is.
Pictures are written afresh, so nothing hidden in them (place, phone) is kept. Files never leave through a public address."""
import hashlib
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.catalog.services.images import to_jpeg
from apps.core.dates import business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.files import validate_upload
from apps.inventory.models import PurchaseInvoice, PurchaseInvoiceFile

ALLOWED = {"jpg", "png", "webp", "pdf"}
MAX_BYTES = 10 * 1024 * 1024
MOST = 10                   # files on one invoice
SIDE = 2400                 # the small print must stay readable
FORGET = timedelta(days=90)
FOLDER = "purchases"
S = PurchaseInvoice.Status


def _open(inv) -> PurchaseInvoice:
    inv = PurchaseInvoice.objects.select_for_update().get(id=inv.id)
    if inv.status == S.CANCELLED:
        raise ConflictError(code="purchase_wrong_status", details={"status": inv.status})
    return inv


def attach(inv, f, *, user) -> PurchaseInvoiceFile:
    if f is None:
        raise DomainError(code="invoice_file_type")
    if f.size > MAX_BYTES:
        raise DomainError(code="invoice_file_too_big")
    try:
        kind = validate_upload(f, ALLOWED)
    except DomainError as e:
        raise DomainError(code="invoice_file_type") from e
    f.seek(0)
    raw = f.read()
    f.seek(0)
    data = raw if kind == "pdf" else to_jpeg(f, side=SIDE, quality=85, most=MAX_BYTES)
    key = hashlib.sha256(raw).hexdigest()
    row = PurchaseInvoiceFile(tenant_id=inv.tenant_id, invoice=inv, kind="pdf" if kind == "pdf" else "jpg", name=Path(f.name or "").name[:120] or "invoice", size=len(data),
                              sha256=key, created_by=user)
    try:
        with transaction.atomic():
            inv = _open(inv)
            if (used := PurchaseInvoiceFile.objects.filter(sha256=key).select_related("invoice").first()) is not None:
                raise DomainError(code="invoice_file_used", details={"number": used.invoice.number})
            if inv.files.count() >= MOST:
                raise DomainError(code="invoice_files_many", details={"limit": MOST})
            row.file.save("", ContentFile(data), save=False)
            row.save()
            audit("inventory.invoice_file_added", tenant_id=inv.tenant_id, actor=user, obj=inv, data={"number": inv.number, "file": row.id, "name": row.name, "sha256": key})
    except IntegrityError as e:            # the same paper, on another invoice, at the same moment
        _remove(row.file)
        raise DomainError(code="invoice_file_used", details={"number": ""}) from e
    return row


def _remove(file) -> None:
    if file:
        file.storage.delete(file.name)


def detach(row, *, user) -> None:
    """While nothing was done on the strength of it: a draft whose goods have not come."""
    with transaction.atomic():
        inv = _open(row.invoice)
        if inv.status != S.DRAFT or inv.links.exists():
            raise DomainError(code="invoice_file_fixed")
        audit("inventory.invoice_file_removed", tenant_id=inv.tenant_id, actor=user, obj=inv, data={"number": inv.number, "file": row.id, "name": row.name, "sha256": row.sha256})
        file = row.file
        row.delete()
        transaction.on_commit(lambda: _remove(file))


def let_go(inv) -> None:
    """The invoice was cancelled: its paper may be used for another one, and is not kept for ever."""
    inv.files.update(sha256="", forget_on=business_date() + FORGET)


def forget_old() -> int:
    """Every night, for all companies."""
    n = 0
    # unscoped: a nightly job of the system, with no company of its own
    for row in PurchaseInvoiceFile.unscoped.filter(forget_on__lte=business_date()):
        _remove(row.file)                  # the file first: if this stops halfway, the next night finds the row again
        PurchaseInvoiceFile.unscoped.filter(id=row.id).delete()
        n += 1
    _sweep()
    return n


def _sweep() -> None:
    """A file no row names: an upload that was undone, training work that was erased. A week old, so that nothing in progress is touched."""
    root, old = Path(settings.MEDIA_ROOT), (timezone.now() - timedelta(days=7)).timestamp()
    for p in (root / FOLDER).glob("*/*"):
        # unscoped: see forget_old
        if p.is_file() and p.stat().st_mtime < old and not PurchaseInvoiceFile.unscoped.filter(file=str(p.relative_to(root))).exists():
            p.unlink(missing_ok=True)
