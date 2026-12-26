"""Requests from the public site: saved once, and the sales team is told."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.services.infra import enqueue, outbox_handler
from apps.notifications import whatsapp
from apps.platform.models import Lead, PlatformSettings

SAME_FOR = timedelta(hours=24)   # the same form sent again (double click, back button, retry) is one request


def save_lead(fields: dict, ip) -> Lead:
    with transaction.atomic():
        PlatformSettings.objects.select_for_update().filter(pk=PlatformSettings.get().pk).first()   # two copies at once: the second waits
        old = Lead.objects.filter(created_at__gte=timezone.now() - SAME_FOR, **fields).first()
        if old:
            return old
        lead = Lead.objects.create(ip=ip, **fields)
        if _sales_number() and whatsapp.platform_available():
            enqueue("platform.lead", {"lead": lead.id}, dedupe_key=f"lead:{lead.id}")
    return lead


def _sales_number() -> str:
    return "".join(c for c in (PlatformSettings.get().sales_whatsapp or settings.QASSA["SALES_WHATSAPP"]) if c.isdigit())


@outbox_handler("platform.lead")
def notify_sales(ev):
    """No name or number in the message: the details stay in the platform console."""
    to = _sales_number()
    if to:
        whatsapp.send_platform_text(to, f"KUW1: طلب جديد من الموقع رقم {ev.payload['lead']}. التفاصيل في لوحة المنصة، صفحة طلبات التواصل.", kind="lead")
