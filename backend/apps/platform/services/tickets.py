"""Support tickets: who sees them, and who is told on WhatsApp. Messages leave through the outbox, so a slow gateway never holds the page."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.errors import DomainError
from apps.core.services.infra import enqueue, outbox_handler
from apps.identity.models import User
from apps.notifications import whatsapp
from apps.platform.models import PlatformSettings, SupportTicket, TicketMessage
from apps.platform.services.leads import digits_once, line, sales_number

ALERTS_AN_HOUR = 10      # for one company, then the team reads the rest in the console: nobody can flood its phones


def visible(membership):
    """Everyone sees the tickets they opened; those who manage the company see all of its tickets."""
    qs = SupportTicket.objects.filter(tenant_id=membership.tenant_id)
    return qs if membership.has_perm("org.manage") else qs.filter(created_by=membership.user)


def open_ticket(tenant, user, *, subject, body, priority, branch=None, details=None) -> SupportTicket:
    with transaction.atomic():
        ticket = SupportTicket.objects.create(tenant=tenant, subject=subject, priority=priority, created_by=user, branch=branch, details=details or {})
        _tell_team(ticket, TicketMessage.objects.create(ticket=ticket, author=user, body=body))
    return ticket


def reply(ticket, user, *, body, status=None, from_platform) -> SupportTicket:
    """Without a status, a reply passes the ticket to the other side."""
    body = body.strip()
    if not body and not status:
        raise DomainError(code="reply_empty")
    with transaction.atomic():
        ticket = SupportTicket.objects.select_for_update().get(pk=ticket.pk)
        waited = ticket.status == SupportTicket.Status.OPEN      # the team has been told and has not answered yet
        ticket.status = status or (SupportTicket.Status.PENDING if from_platform else SupportTicket.Status.OPEN)
        ticket.save(update_fields=["status", "updated_at"])
        if body:
            m = TicketMessage.objects.create(ticket=ticket, author=user, from_platform=from_platform, body=body)
            if from_platform:
                if whatsapp.platform_available():
                    enqueue("platform.ticket_reply", {"message": m.id}, dedupe_key=f"ticket_reply:{m.id}")
            elif not waited:
                _tell_team(ticket, m)
    return ticket


def support_numbers() -> list[str]:
    return digits_once(PlatformSettings.get().support_numbers) or digits_once([sales_number()])


def _tell_team(ticket, message):
    recent = TicketMessage.objects.filter(ticket__tenant=ticket.tenant_id, from_platform=False, created_at__gte=timezone.now() - timedelta(hours=1)).count()
    if recent > ALERTS_AN_HOUR or not whatsapp.platform_available():
        return
    for to in support_numbers():      # one event each: a number that fails is tried again without repeating the message to the others
        enqueue("platform.ticket", {"message": message.id, "to": to}, dedupe_key=f"ticket:{message.id}:{to}")


def _message(ev):
    return TicketMessage.objects.select_related("ticket__tenant", "ticket__branch", "ticket__created_by").filter(pk=ev.payload["message"]).first()


@outbox_handler("platform.ticket")
def notify_team(ev):
    """The subject and where it is from. What the person wrote stays in the console."""
    m, to = _message(ev), ev.payload["to"]
    if m is None or to not in support_numbers():
        return
    t = m.ticket
    first = not t.messages.filter(id__lt=m.id).exists()
    rows = [("الشركة", t.tenant.name), ("الفرع", t.branch.name_ar if t.branch else ""), ("الموضوع", t.subject), ("الصفحة", t.details.get("page", ""))]
    whatsapp.send_platform_text(to, "\n".join([f"KUW1: {'طلب دعم جديد' if first else 'رد من العميل على طلب الدعم'} رقم {t.id}", "",
                                               *(f"{k}: {line(v)}" for k, v in rows if v), "", "الرد من لوحة المنصة، صفحة الدعم."]), kind="ticket")


def who_hears(ticket):
    """Whoever opened it, while they still work there and have a number; otherwise the company's owner."""
    staff = User.objects.filter(is_active=True, memberships__tenant=ticket.tenant_id, memberships__is_active=True).exclude(phone="")
    return staff.filter(pk=ticket.created_by_id).first() or staff.filter(memberships__role__key="owner", memberships__tenant=ticket.tenant_id).first()


@outbox_handler("platform.ticket_reply")
def notify_company(ev):
    m = _message(ev)
    person = m and who_hears(m.ticket)
    if person:
        whatsapp.send_platform_text(person.phone, f"KUW1: رد على طلب الدعم رقم {m.ticket_id} ({line(m.ticket.subject)}):\n\n{m.body[:900]}", kind="ticket")
