"""Requests from the public site: saved once, and the sales team is told."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.services.infra import enqueue, outbox_handler
from apps.notifications import whatsapp
from apps.platform.models import Lead, Plan, PlatformSettings

INDUSTRY = {"salon_men": "صالون رجالي", "salon_women": "صالون نسائي", "salon_kids": "صالون أطفال", "retail": "تجزئة", "supermarket": "بقالة أو سوبرماركت",
            "restaurant": "مطعم أو مقهى", "wholesale": "جملة أو توزيع", "other": "نشاط آخر"}
METHOD = {"phone": "مكالمة", "whatsapp": "واتساب", "email": "بريد إلكتروني"}
NOTE_MAX = 500                   # the rest of a long note is read in the console
ALERTS_AN_HOUR = 10              # then one message says that there are more, so nobody can flood the sales number
MESSAGES_AN_HOUR = 30            # to all the numbers together: with a long list the notice comes after fewer requests
SAME_FOR = timedelta(hours=24)   # the same form sent again (double click, back button, retry) is one request


def looks_automatic(fields: dict) -> bool:
    """What our own form cannot send: its script always adds the page's language, and its list holds only the codes of real plans.
    A guess, so the request is kept. Someone whose browser runs no scripts lands here too."""
    return not fields.get("language") or fields["phone"].endswith("0000000") or bool(
        fields.get("plan_code") and not Plan.objects.filter(code=fields["plan_code"]).exists())


def save_lead(fields: dict, ip) -> Lead:
    with transaction.atomic():
        PlatformSettings.objects.select_for_update().filter(pk=PlatformSettings.get().pk).first()   # two copies at once: the second waits
        old = Lead.objects.filter(created_at__gte=timezone.now() - SAME_FOR, **fields).first()
        if old:
            return old
        suspect = looks_automatic(fields)
        lead = Lead.objects.create(ip=ip, status=Lead.Status.SUSPECT if suspect else Lead.Status.NEW, **fields)
        numbers = [] if suspect else team_numbers()
        if numbers and whatsapp.platform_available():
            recent = Lead.objects.filter(created_at__gte=timezone.now() - timedelta(hours=1)).exclude(status=Lead.Status.SUSPECT).count()
            most = max(1, min(ALERTS_AN_HOUR, MESSAGES_AN_HOUR // len(numbers)))
            if recent <= most + 1:
                for to in numbers:   # one event each: a number that fails is tried again without repeating the message to the others
                    enqueue("platform.lead", {"lead": lead.id, "more": recent > most, "to": to}, dedupe_key=f"lead:{lead.id}:{to}")
    return lead


def team_numbers() -> list[str]:
    """Who is told: the sales number and the others the owner listed, each once."""
    return digits_once([sales_number(), *PlatformSettings.get().lead_numbers])


def sales_number() -> str:
    return PlatformSettings.get().sales_whatsapp or settings.QASSA["SALES_WHATSAPP"]


def digits_once(numbers) -> list[str]:
    numbers = ["".join(c for c in n if c.isdigit()) for n in numbers]
    return list(dict.fromkeys(n for n in numbers if n))


def line(v, most=200) -> str:
    """Typed text on one line, so that it cannot pass for a line of ours."""
    v = " ".join(str(v).split())
    return v if len(v) <= most else v[:most].rstrip() + "…"


def _text(lead: Lead) -> str:
    """One line for each thing the person filled in."""
    plan = Plan.objects.filter(code=lead.plan_code).values_list("name_ar", flat=True).first() if lead.plan_code else ""
    rows = [("الاسم", lead.contact_name), ("النشاط", lead.salon_name), ("الجوال", f"+{lead.phone.lstrip('+')}"), ("البريد", lead.email),
            ("نوع النشاط", INDUSTRY.get(lead.industry, "")), ("عدد الفروع", lead.branches), ("المدينة", lead.city),
            ("المنتج", f"KUW1 {'POS' if lead.product == 'pos' else lead.product.capitalize()}" if lead.product else ""), ("الباقة", plan or lead.plan_code),
            ("النظام الحالي", lead.current_system), ("طريقة التواصل", METHOD.get(lead.contact_method, "")),
            ("لغة الطلب", {"ar": "العربية", "en": "الإنجليزية"}.get(lead.language, "")), ("ملاحظات", line(lead.message, NOTE_MAX))]
    return "\n".join([f"KUW1: طلب جديد من الموقع رقم {lead.id}", "", *(f"{k}: {line(v, NOTE_MAX + 1)}" for k, v in rows if v)])


@outbox_handler("platform.lead")
def notify_sales(ev):
    """The owner asked for the details in the message. They are read when it is sent: the queue holds the request's number and who is told,
    and a request deleted meanwhile is not sent, nor to a number taken off the list meanwhile."""
    numbers, lead = team_numbers(), Lead.objects.filter(pk=ev.payload["lead"]).first()
    to = ev.payload.get("to") or next(iter(numbers), "")   # events queued before there was a list name no number
    if to in numbers and lead:
        more = "KUW1: وصلت طلبات كثيرة من الموقع خلال ساعة. الباقي في لوحة المنصة، صفحة طلبات التواصل."
        whatsapp.send_platform_text(to, more if ev.payload.get("more") else _text(lead), kind="lead")
