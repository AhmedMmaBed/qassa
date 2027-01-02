"""The picture of the page that comes with a support ticket. It may show a shop's sales and salaries, so: one for a ticket, only from whoever
opened it, drawn again here (nothing hidden in the file survives), every opening is in the audit log, and it is deleted after a while.
It is never in the backups, which are kept for over a year (deploy/backup/qassa_backup.py)."""
import io
import warnings
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from PIL import Image

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.core.files import secure_file_response
from apps.platform.models import SupportTicket

MOST_BYTES = 3 * 1024 * 1024
MOST_PIXELS = 12_000_000
LONGEST = 2000
KEPT_CLOSED = timedelta(days=30)
KEPT_FORGOTTEN = timedelta(days=90)      # a ticket nobody closes, since its last message


def _redrawn(f) -> bytes:
    if f is None:
        raise DomainError(code="shot_type")
    if f.size > MOST_BYTES:
        raise DomainError(code="shot_too_big")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(f, formats=["JPEG"])
            if img.width * img.height > MOST_PIXELS:      # known from the header, before anything is unpacked
                raise DomainError(code="shot_too_big")
            # A picture can be drawn in many passes, and a made-up one repeats a tiny pass until it holds the server for minutes.
            # Browsers write one pass; the marker of a pass cannot occur inside the picture's own data
            f.seek(0)
            if img.info.get("progressive") or f.read().count(b"\xff\xda") != 1:
                raise DomainError(code="shot_type")
            f.seek(0)
            img = img.convert("RGB")
            img.thumbnail((LONGEST, LONGEST))
            clean = Image.new("RGB", img.size)
            clean.paste(img)
            out = io.BytesIO()
            clean.save(out, "JPEG", quality=82)
    except DomainError:
        raise
    except Exception as e:      # whatever a broken or hostile file makes the reader say
        raise DomainError(code="shot_type") from e
    return out.getvalue()


def attach(ticket, user, f) -> SupportTicket:
    data = _redrawn(f)
    with transaction.atomic():
        ticket = SupportTicket.objects.select_for_update().get(pk=ticket.pk)
        if ticket.created_by_id != user.pk or ticket.status == SupportTicket.Status.CLOSED or ticket.shot:
            raise DomainError(code="shot_not_now")
        ticket.shot.save("", ContentFile(data), save=False)
        ticket.save(update_fields=["shot"])
        audit("support.shot_sent", tenant_id=ticket.tenant_id, actor=user, obj=ticket)
    return ticket


def show(ticket, user):
    """The caller has already decided that this person may see the ticket."""
    if not ticket.shot:
        raise Http404
    try:
        f = ticket.shot.open("rb")
    except FileNotFoundError as e:      # after a restore: the backups do not hold it
        raise Http404 from e
    audit("support.shot_opened", tenant_id=ticket.tenant_id, actor=user, obj=ticket)
    return secure_file_response(f, filename=f"ticket-{ticket.pk}.jpg", content_type="image/jpeg")


def forget_old() -> int:
    now = timezone.now()
    due = SupportTicket.objects.exclude(shot="").filter(
        Q(status=SupportTicket.Status.CLOSED, updated_at__lt=now - KEPT_CLOSED) | Q(updated_at__lt=now - KEPT_FORGOTTEN))
    n = 0
    for t in due:
        t.shot.storage.delete(t.shot.name)      # the file first: if this stops halfway, the next night finds the ticket again
        SupportTicket.objects.filter(pk=t.pk).update(shot="")      # leaves updated_at alone
        audit("support.shot_deleted", tenant_id=t.tenant_id, obj=t)
        n += 1
    _sweep(now)
    return n


def _sweep(now):
    """A file no ticket names: an upload that was undone, or a company that was deleted."""
    root = Path(settings.MEDIA_ROOT)
    for p in (root / "support").glob("*/*.jpg"):
        if p.stat().st_mtime < (now - timedelta(days=1)).timestamp() and not SupportTicket.objects.filter(shot=str(p.relative_to(root))).exists():
            p.unlink(missing_ok=True)
