"""Automatic service messages over the salon's WhatsApp (D-012): booking confirmation / change, reminder, receipt.

Events are written to the outbox in the same transaction as the booking or invoice, so a message is only
attempted for something that really happened. A salon without a connected number simply gets a 'failed'
row in its message log — nothing is retried for hours and nothing is reported as sent."""
import logging
from datetime import timedelta

from django.utils import timezone

from apps.core.money import qty_text
from apps.core.models import OutboxEvent
from apps.core.services.infra import enqueue, outbox_handler
from apps.tenancy.context import tenant_context

log = logging.getLogger("qassa.whatsapp")
TZ_FMT = "%Y-%m-%d %H:%M"

TEXT = {
    "booking.confirmed": {
        "ar": "أهلاً {name} 👋\nتم تأكيد حجزك في {salon} — {branch}.\n🗓 {when}\n✂️ {services}\nللإلغاء أو التعديل، تواصل معنا قبل الموعد بساعة على الأقل.",
        "en": "Hi {name} 👋\nYour booking at {salon} — {branch} is confirmed.\n🗓 {when}\n✂️ {services}\nTo cancel or change, contact us at least 1 hour before."},
    "booking.changed": {
        "ar": "أهلاً {name}، تم تغيير موعدك في {salon} — {branch}.\n🗓 الموعد الجديد: {when}\n✂️ {services}",
        "en": "Hi {name}, your appointment at {salon} — {branch} has changed.\n🗓 New time: {when}\n✂️ {services}"},
    "booking.reminder": {
        "ar": "تذكير من {salon} ⏰\nموعدك اليوم الساعة {when} في فرع {branch}.\n✂️ {services}\nبانتظارك!",
        "en": "Reminder from {salon} ⏰\nYour appointment is at {when} at {branch}.\n✂️ {services}\nSee you soon!"},
    "receipt": {
        "ar": "شكرًا لزيارتك {salon} 🌟\nفاتورة رقم {number} · {date}\n\n{services}\n\nالإجمالي: {total} د.ك\n{points}",
        "en": "Thank you for visiting {salon} 🌟\nInvoice {number} · {date}\n\n{services}\n\nTotal: {total} KWD\n{points}"},
    "feedback": {
        "ar": "أهلاً {name} 🌟\nكيف كانت زيارتك اليوم إلى {salon}؟\nقيّمنا في ثوانٍ: {link}",
        "en": "Hi {name} 🌟\nHow was your visit to {salon} today?\nRate us in a second: {link}"},
    "winback": {
        "ar": "اشتقنا إليك يا {name} 💚\nمضت فترة على آخر زيارة لك إلى {salon}.{offer}\nاحجز من التطبيق أو راسلنا هنا.",
        "en": "We miss you, {name} 💚\nIt's been a while since your last visit to {salon}.{offer}\nBook in the app or message us here."},
    "rebook": {
        "ar": "أهلاً {name} ✂️\nمضى {days} يوماً على آخر {service} لك في {salon} — وهذا عادةً موعد الزيارة التالية.\nاحجز من التطبيق أو راسلنا هنا لنحدد لك موعداً.",
        "en": "Hi {name} ✂️\nYour last {service} at {salon} was {days} days ago — it's usually time for the next one.\nBook in the app or message us here."},
    "installment.due": {
        "ar": "أهلاً {name} 🌸\nتذكير لطيف من {salon}: القسط {seq} من {count} بقيمة {amount} د.ك يستحق يوم {date}.\nالمتبقي على الفاتورة {number}: {left} د.ك.\nشكرًا لك 💚",
        "en": "Hi {name} 🌸\nA gentle reminder from {salon}: instalment {seq} of {count}, {amount} KWD, is due on {date}.\nLeft on invoice {number}: {left} KWD.\nThank you 💚"},
    "installment.late": {
        "ar": "أهلاً {name} 🌸\nمن {salon}: القسط {seq} من {count} بقيمة {amount} د.ك كان مستحقًا يوم {date} ولم يُسدَّد بعد.\nالمتبقي على الفاتورة {number}: {left} د.ك.\nيسعدنا تسديده في زيارتك القادمة أو تواصلي معنا هنا.",
        "en": "Hi {name} 🌸\nFrom {salon}: instalment {seq} of {count}, {amount} KWD, was due on {date} and is still open.\nLeft on invoice {number}: {left} KWD.\nYou can settle it on your next visit or message us here."},
}
FEEDBACK_DELAY = 2 * 3600
LATE_AFTER = (1, 7)   # days after the due date a 'still open' reminder goes out (once each)


def settings_for(tenant_id):
    from apps.notifications.models import MessagingSettings
    obj, _ = MessagingSettings.objects.get_or_create(tenant_id=tenant_id)
    return obj


def _when(dt, lang):
    local = timezone.localtime(dt)
    return local.strftime(TZ_FMT) if lang == "en" else local.strftime("%d/%m %H:%M")


# ---------- producers (called inside the booking / invoice transaction) ----------
def booking_created(appt):
    if appt.customer_id and appt.status == "booked":
        enqueue("wa.booking", {"appointment_id": appt.id, "kind": "booking.confirmed", "starts_at": appt.starts_at.isoformat()},
                tenant_id=appt.tenant_id, dedupe_key=f"appt:{appt.id}:confirmed")


def booking_rescheduled(appt):
    if appt.customer_id:
        enqueue("wa.booking", {"appointment_id": appt.id, "kind": "booking.changed", "starts_at": appt.starts_at.isoformat()},
                tenant_id=appt.tenant_id, dedupe_key=f"appt:{appt.id}:changed:{appt.starts_at.isoformat()}")


def invoice_issued(inv):
    if inv.customer_id:
        enqueue("wa.receipt", {"invoice_id": inv.id}, tenant_id=inv.tenant_id, dedupe_key=f"inv:{inv.id}:receipt")
        enqueue("wa.feedback", {"invoice_id": inv.id}, tenant_id=inv.tenant_id, dedupe_key=f"inv:{inv.id}:feedback",
                delay_seconds=FEEDBACK_DELAY)


def queue_winback(today=None) -> int:
    """Daily: one 'we miss you' message per absence — to opted-in customers whose last paid visit was winback_days ago or more.
    A new visit resets it, so nobody gets it twice for the same absence."""
    from django.db.models import Max
    from apps.notifications.models import MessagingSettings
    from apps.pos.models import Invoice
    from apps.core.dates import business_date
    today = today or business_date()
    n = 0
    for s in MessagingSettings.unscoped.filter(winback=True):
        with tenant_context(s.tenant_id):
            cutoff = today - timedelta(days=s.winback_days)
            last = (Invoice.objects.filter(customer__isnull=False, customer__is_active=True, customer__whatsapp_opt_in=True,
                                           customer__marketing_opt_in=True)
                    .values("customer_id").annotate(last=Max("business_date"), last_id=Max("id")).filter(last__lte=cutoff,
                                                                                                      last__gt=cutoff - timedelta(days=60)))
            for r in last:
                key = f"cust:{r['customer_id']}:winback:{r['last_id']}"
                if OutboxEvent.objects.filter(topic="wa.winback", dedupe_key=key).exists():
                    continue
                enqueue("wa.winback", {"customer_id": r["customer_id"]}, tenant_id=s.tenant_id, dedupe_key=key)
                n += 1
    return n


def queue_reminders(now=None) -> int:
    """Run every 15 minutes: queue a reminder for bookings starting within each salon's reminder window."""
    from apps.booking.models import Appointment
    from apps.notifications.models import MessagingSettings
    now = now or timezone.now()
    n = 0
    off = set(MessagingSettings.unscoped.filter(reminder=False).values_list("tenant_id", flat=True))
    hours = dict(MessagingSettings.unscoped.values_list("tenant_id", "reminder_hours"))
    for a in Appointment.unscoped.filter(status="booked", customer__isnull=False, starts_at__gt=now,
                                         starts_at__lte=now + timedelta(hours=48)).only("id", "tenant_id", "starts_at"):
        if a.tenant_id in off or a.starts_at > now + timedelta(hours=hours.get(a.tenant_id, 3)):
            continue
        key = f"appt:{a.id}:reminder:{a.starts_at.isoformat()}"
        if OutboxEvent.objects.filter(topic="wa.booking", dedupe_key=key).exists():
            continue
        enqueue("wa.booking", {"appointment_id": a.id, "kind": "booking.reminder", "starts_at": a.starts_at.isoformat()},
                tenant_id=a.tenant_id, dedupe_key=key)
        n += 1
    return n


# ---------- handlers ----------
def _send(tenant_id, customer, kind, text, preview):
    from apps.notifications import whatsapp
    try:
        whatsapp.send_text(customer.phone, text, kind=kind, preview=preview)
    except whatsapp.ChannelUnavailable as e:
        log.info("auto message %s for tenant %s not sent: %s", kind, tenant_id, e)   # logged as failed; not retried


@outbox_handler("wa.booking")
def handle_booking(ev):
    from apps.booking.models import Appointment
    with tenant_context(ev.tenant_id):
        kind = ev.payload["kind"]
        s = settings_for(ev.tenant_id)
        if (kind == "booking.reminder" and not s.reminder) or (kind != "booking.reminder" and not s.booking_confirmation):
            return
        a = (Appointment.objects.select_related("customer", "beneficiary", "branch", "tenant")
             .prefetch_related("items__service").filter(id=ev.payload["appointment_id"]).first())
        if a is None or a.customer is None or not a.customer.whatsapp_opt_in or a.status != "booked":
            return
        if a.deposit_status in {"pending", "expired"}:
            return   # confirmed only once the deposit is paid (sent again from the payment confirmation)
        from datetime import datetime
        # compare instants, not strings: the same time can be written as +03:00 or +00:00
        if a.starts_at != datetime.fromisoformat(ev.payload["starts_at"]) or a.starts_at <= timezone.now():
            return                                    # moved again or already past: this message is stale
        lang = a.customer.preferred_language
        services = "، ".join(i.service.name_ar if lang == "ar" else (i.service.name_en or i.service.name_ar) for i in a.items.all())
        name = (a.beneficiary.full_name if a.beneficiary_id else a.customer.full_name).split(" ")[0]
        text = TEXT[kind][lang].format(name=name, salon=a.tenant.name, branch=a.branch.name_en if lang == "en" and a.branch.name_en else a.branch.name_ar,
                                       when=_when(a.starts_at, lang), services=services)
        _send(ev.tenant_id, a.customer, kind, text, f"{kind} {_when(a.starts_at, 'en')}")


@outbox_handler("wa.receipt")
def handle_receipt(ev):
    from apps.loyalty.services import points
    from apps.pos.models import Invoice
    with tenant_context(ev.tenant_id):
        if not settings_for(ev.tenant_id).receipt:
            return
        inv = Invoice.objects.select_related("customer", "tenant").filter(id=ev.payload["invoice_id"]).first()
        if inv is None or inv.customer is None or not inv.customer.whatsapp_opt_in:
            return
        _send(ev.tenant_id, inv.customer, "receipt", receipt_text(inv), f"receipt {inv.number}")


# what the salon may write in its receipt message
RECEIPT_FIELDS = ["salon", "branch", "customer", "number", "date", "services", "total", "paid", "points"]


_FIELD = __import__("re").compile(r"\{([a-z_]{1,20})\}")


def render_receipt(template: str, values: dict) -> str:
    """Only plain {word} is replaced (no format specs like {x:>999999}). Stray braces: "" so the built-in text is sent."""
    if "{" in _FIELD.sub("", template) or "}" in _FIELD.sub("", template):
        return ""
    out = _FIELD.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), template[:2000])
    return "\n".join(line.rstrip() for line in out.strip().splitlines())


def receipt_values(inv, lang: str) -> dict:
    from django.utils import timezone

    from apps.loyalty.services import points
    en = lang == "en"
    rows = []
    for ln in inv.lines.select_related("staff").order_by("id"):
        name = ln.name_en if en and ln.name_en else ln.name_ar
        staff = ""
        if ln.staff_id:
            staff = (ln.staff.full_name_en if en and ln.staff.full_name_en else ln.staff.full_name_ar) or ""
        qty = f"{qty_text(ln.qty)}{f' {ln.unit_name}' if ln.unit_name else ''}× " if ln.qty != 1 or ln.unit_name else ""
        rows.append(f"• {qty}{name}{f' ({staff})' if staff else ''} — {ln.line_total}")
    bal = points.balance(inv.customer) if inv.customer_id else 0
    paid = [p.method if p.method != "custom" else f"custom:{p.custom_method.name_en if en and p.custom_method.name_en else p.custom_method.name_ar}"
            for p in inv.payments.filter(direction="in").select_related("custom_method")]
    names = {"cash": ("نقدًا", "Cash"), "knet": ("كي-نت", "KNET"), "transfer": ("تحويل", "Transfer"), "online": ("دفع إلكتروني", "Online")}
    return {
        "salon": inv.tenant.name,
        "branch": (inv.branch.name_en if en and inv.branch.name_en else inv.branch.name_ar),
        "customer": (inv.customer.full_name.split(" ")[0] if inv.customer_id else ""),
        "number": inv.number,
        "date": timezone.localtime(inv.issued_at).strftime("%Y-%m-%d %H:%M"),
        "services": "\n".join(rows),
        "total": str(inv.total),
        "paid": " + ".join(dict.fromkeys(m[7:] if m.startswith("custom:") else names.get(m, (m, m))[1 if en else 0] for m in paid)),
        "points": "" if not bal else (f"Your points: {bal}" if en else f"رصيد نقاطك: {bal}"),
    }


def receipt_text(inv, lang: str | None = None) -> str:
    """The receipt message in the customer's language (Arabic for walk-ins), in the salon's own wording if set."""
    lang = lang or (inv.customer.preferred_language if inv.customer_id else "ar")
    lang = "en" if lang == "en" else "ar"
    cfg = settings_for(inv.tenant_id)
    custom = (cfg.receipt_template_en if lang == "en" else cfg.receipt_template_ar).strip()
    values = receipt_values(inv, lang)
    return (render_receipt(custom, values) if custom else "") or render_receipt(TEXT["receipt"][lang], values)


def ready(tenant_id) -> bool:
    """Can this salon send from its own number right now (as last known)?"""
    from django.conf import settings as dj
    from apps.notifications.models import WhatsAppChannel
    name = dj.QASSA.get("WHATSAPP_ADAPTER", "disabled")
    if name == "console":
        return dj.ENVIRONMENT != "production"
    return name == "evolution" and WhatsAppChannel.objects.filter(tenant_id=tenant_id, state=WhatsAppChannel.State.OPEN).exists()


def queue_rebook(today=None) -> int:
    """Daily: 'time for the next one' when a service's usual interval (rebook_days) has passed since the customer's visit —
    unless they have come back or booked since. Marketing consent required. Two days' slack covers a missed run."""
    from apps.booking.models import Appointment
    from apps.catalog.models import Service
    from apps.core.dates import business_date
    from apps.notifications.models import MessagingSettings
    from apps.pos.models import Invoice, InvoiceLine
    today = today or business_date()
    n = 0
    for s in MessagingSettings.unscoped.filter(rebook=True):
        with tenant_context(s.tenant_id):
            for svc in Service.objects.filter(rebook_days__gt=0, is_active=True):
                due = today - timedelta(days=svc.rebook_days)
                lines = (InvoiceLine.objects.filter(service=svc, invoice__business_date__gte=due - timedelta(days=2),
                                                    invoice__business_date__lte=due, invoice__customer__isnull=False,
                                                    invoice__customer__whatsapp_opt_in=True, invoice__customer__marketing_opt_in=True)
                         .select_related("invoice"))
                for ln in lines:
                    inv = ln.invoice
                    if Invoice.objects.filter(customer_id=inv.customer_id, id__gt=inv.id).exists() or \
                            Appointment.objects.filter(customer_id=inv.customer_id, status="booked", starts_at__gt=timezone.now()).exists():
                        continue
                    key = f"inv:{inv.id}:rebook"
                    if OutboxEvent.objects.filter(topic="wa.rebook", dedupe_key=key).exists():
                        continue
                    enqueue("wa.rebook", {"invoice_id": inv.id, "service_id": svc.id, "days": (today - inv.business_date).days}, tenant_id=s.tenant_id, dedupe_key=key)
                    n += 1
    return n


@outbox_handler("wa.rebook")
def handle_rebook(ev):
    from apps.catalog.models import Service
    from apps.pos.models import Invoice
    with tenant_context(ev.tenant_id):
        inv = Invoice.objects.select_related("customer", "beneficiary", "tenant").filter(id=ev.payload["invoice_id"]).first()
        svc = Service.objects.filter(id=ev.payload["service_id"]).first()
        if not settings_for(ev.tenant_id).rebook or inv is None or svc is None:
            return
        c = inv.customer
        if not (c.whatsapp_opt_in and c.marketing_opt_in and c.is_active):
            return
        lang = c.preferred_language
        name = (inv.beneficiary.full_name if inv.beneficiary_id else c.full_name).split(" ")[0]
        service = svc.name_en if lang == "en" and svc.name_en else svc.name_ar
        _send(ev.tenant_id, c, "rebook", TEXT["rebook"][lang].format(name=name, service=service, salon=inv.tenant.name,
                                                                    days=ev.payload["days"]), f"rebook {inv.number}")


@outbox_handler("wa.feedback")
def handle_feedback(ev):
    import secrets
    from django.conf import settings
    from apps.notifications.models import Feedback
    from apps.pos.models import Invoice
    with tenant_context(ev.tenant_id):
        if not settings_for(ev.tenant_id).feedback:
            return
        inv = Invoice.objects.select_related("customer", "beneficiary", "tenant").filter(id=ev.payload["invoice_id"]).first()
        if inv is None or inv.customer is None or not inv.customer.whatsapp_opt_in or Feedback.objects.filter(invoice=inv).exists():
            return
        fb = Feedback.objects.create(invoice=inv, customer=inv.customer, branch_id=inv.branch_id, token=secrets.token_urlsafe(18))
        lang = inv.customer.preferred_language
        name = (inv.beneficiary.full_name if inv.beneficiary_id else inv.customer.full_name).split(" ")[0]
        link = f"{settings.QASSA['PUBLIC_ADMIN_URL'].rstrip('/')}/rate/{fb.token}"
        _send(ev.tenant_id, inv.customer, "feedback", TEXT["feedback"][lang].format(name=name, salon=inv.tenant.name, link=link),
              f"feedback {inv.number}")


@outbox_handler("wa.winback")
def handle_winback(ev):
    from apps.customers.models import Customer
    from apps.loyalty.models import Coupon
    from apps.core.dates import business_date
    with tenant_context(ev.tenant_id):
        s = settings_for(ev.tenant_id)
        c = Customer.objects.select_related("tenant").filter(id=ev.payload["customer_id"]).first()
        if not s.winback or c is None or not (c.whatsapp_opt_in and c.marketing_opt_in and c.is_active):
            return
        lang = c.preferred_language
        offer = ""
        today = business_date()
        cp = Coupon.objects.filter(code__iexact=s.winback_coupon, is_active=True, valid_from__lte=today, valid_to__gte=today).first() \
            if s.winback_coupon else None
        if cp and (cp.max_uses is None or cp.used_count < cp.max_uses):
            v = f"{cp.value:f}".rstrip("0").rstrip(".") + "%" if cp.kind == "percent" else (f"{cp.value} د.ك" if lang == "ar" else f"{cp.value} KWD")
            offer = (f"\nخصيصاً لك: خصم {v} بالرمز {cp.code} حتى {cp.valid_to:%d/%m}." if lang == "ar"
                     else f"\nFor you: {v} off with code {cp.code} until {cp.valid_to:%d/%m}.")
        _send(ev.tenant_id, c, "winback", TEXT["winback"][lang].format(name=c.full_name.split(" ")[0], salon=c.tenant.name, offer=offer),
              "winback")


# ---------- instalments ----------
def installment_text(plan, row, lang=None, today=None) -> tuple[str, str]:
    """(text, kind) for the part `row` of `plan` — 'late' once its date has passed."""
    from decimal import Decimal
    from apps.pos.services.installments import schedule
    rows = schedule(plan, today)
    c = plan.customer
    lang = lang or c.preferred_language
    kind = "installment.late" if row.status == "late" else "installment.due"
    left = sum((r.left for r in rows), Decimal("0"))
    text = TEXT[kind][lang].format(name=c.full_name.split(" ")[0], salon=plan.tenant.name, seq=row.seq, count=len(rows),
                                   amount=f"{row.left:.3f}", date=row.due_date.strftime("%d/%m/%Y"), number=plan.invoice.number,
                                   left=f"{left:.3f}")
    return text, kind


def queue_installments(today=None) -> int:
    """Daily: remind before a part is due (installment_days_before) and, if still open, 1 and 7 days after. Each once."""
    from apps.core.dates import business_date
    from apps.pos.models import Installment
    today = today or business_date()
    n = 0
    tenants = set(Installment.unscoped.filter(due_date__gte=today - timedelta(days=max(LATE_AFTER)),
                                              due_date__lte=today + timedelta(days=14)).values_list("tenant_id", flat=True))
    for tid in tenants:   # salons that never opened their message settings get the default (on, 2 days before)
        with tenant_context(tid):
            s = settings_for(tid)
            if not s.installment_reminder:
                continue
            want = {today + timedelta(days=s.installment_days_before): "due"}
            want.update({today - timedelta(days=d): f"late{d}" for d in LATE_AFTER})
            for it in Installment.objects.filter(due_date__in=list(want), plan__customer__whatsapp_opt_in=True,
                                                 plan__customer__is_active=True).only("id", "due_date"):
                key = f"inst:{it.id}:{want[it.due_date]}"
                if OutboxEvent.objects.filter(topic="wa.installment", dedupe_key=key).exists():
                    continue
                enqueue("wa.installment", {"installment_id": it.id, "on": today.isoformat()}, tenant_id=tid, dedupe_key=key)
                n += 1
    return n


@outbox_handler("wa.installment")
def handle_installment(ev):
    from apps.pos.models import Installment
    from apps.pos.services.installments import schedule
    with tenant_context(ev.tenant_id):
        it = Installment.objects.select_related("plan__customer", "plan__invoice", "plan__tenant").filter(id=ev.payload["installment_id"]).first()
        if it is None or not settings_for(ev.tenant_id).installment_reminder:
            return
        from datetime import date
        on = date.fromisoformat(ev.payload["on"]) if ev.payload.get("on") else None
        row = next((r for r in schedule(it.plan, on) if r.id == it.id), None)
        c = it.plan.customer
        if row is None or row.left <= 0 or not (c.whatsapp_opt_in and c.is_active):
            return   # paid or written off meanwhile: nothing to remind
        text, kind = installment_text(it.plan, row, today=on)
        _send(ev.tenant_id, c, kind, text, f"installment {it.plan.invoice.number} #{row.seq}")
