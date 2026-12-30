"""Live pieces of the public marketing pages (frontend/site). The pages are built as plain HTML; nginx puts these pieces
in when a page is requested, so prices, trial length, headline and contact details always come from the platform console."""
import json

from django.conf import settings
from django.http import Http404, HttpResponse
from django.template.loader import render_to_string
from django.utils.html import escape
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.platform.models import Plan, PlatformSettings
from apps.platform.services import signup

UNLIMITED = 99   # same rule as the plans screen: 99 or more is shown as "unlimited"
CURRENCY = {"ar": "د.ك", "en": "KWD"}
TEXT = {
    "ar": {"month": "شهر", "branch": "فرع", "branches": "فروع", "no_branch_limit": "فروع بلا حدود", "user": "مستخدم", "users": "مستخدم",
           "no_user_limit": "مستخدمون بلا حدود", "pick": "اطلب تجربة {n} يومًا", "feature": "الميزة", "popular": "ننصح بها",
           "whatsapp": "واتساب", "wa_us": "راسلنا عبر واتساب", "wa_text": "مرحبًا، أرغب في معرفة المزيد عن نظام KUW1 لإدارة أعمالي.", "yes": "متوفر", "no": "غير متوفر", "compare": "مقارنة الباقات", "year": "أو {price} للسنة كاملة، بسعر {n} أشهر",
           "start": "ابدأ تجربتك الآن", "start_help": "افتح حسابك بنفسك في دقيقتين، دون بطاقة.",
           "till": "كاشير", "tills": "كاشيرات", "no_till_limit": "كاشيرات بلا حدود", "shop": "للمحلات", "salon": "للصالونات"},
    "en": {"month": "month", "branch": "branch", "branches": "branches", "no_branch_limit": "Unlimited branches", "user": "user", "users": "users",
           "no_user_limit": "Unlimited users", "pick": "Request a {n}-day trial", "feature": "Feature", "popular": "Recommended",
           "whatsapp": "WhatsApp", "wa_us": "WhatsApp us", "wa_text": "Hello, I would like to learn more about KUW1 for my business.", "yes": "Included", "no": "Not included", "compare": "Plan comparison", "year": "or {price} for a full year, the price of {n} months",
           "start": "Start your trial now", "start_help": "Open the account yourself in two minutes, no card.",
           "till": "till", "tills": "tills", "no_till_limit": "Unlimited tills", "shop": "For shops", "salon": "For salons"},
}


def _limit(n, one, many, unlimited):
    return unlimited if n >= UNLIMITED else f"{n} {one if n == 1 else many}"


def _yearly(p, lang):
    """The price of a year, where a year is sold for less than twelve months."""
    if not 0 < p.yearly_months < 12:
        return ""
    text = TEXT[lang]["year"].format(price=f"{p.monthly_price * p.yearly_months:,.3f} {CURRENCY[lang]}", n=p.yearly_months)
    return text.replace("11 أشهر", "11 شهرًا")


def _plans(lang):
    from apps.features.models import PlanLimit
    t, tills = TEXT[lang], dict(PlanLimit.objects.filter(key="registers").values_list("plan_id", "value"))
    return [{"code": p.code, "business": p.business, "name": (p.name_en if lang == "en" else "") or p.name_ar, "price": f"{p.monthly_price:,.3f}", "raw": str(p.monthly_price), "yearly": _yearly(p, lang),
             "highlight": p.highlight, "features": (p.features_en if lang == "en" else p.features_ar) or [],
             "limits": f"{_limit(p.max_branches, t['branch'], t['branches'], t['no_branch_limit'])} · "
                       f"{_limit(p.max_staff, t['user'], t['users'], t['no_user_limit'])}"
                       + (f" · {_limit(tills.get(p.id, UNLIMITED), t['till'], t['tills'], t['no_till_limit'])}" if p.business == Plan.Business.SHOP else "")}
            for p in Plan.objects.filter(is_active=True).order_by("sort")]


def _comparison(plans):
    """Rows of the comparison table. A plan has every feature of the plans before it; its own first line
    ("Everything in <previous plan>") says so and is not a feature."""
    inherits = {p["features"][0] for p in plans[1:] if p["features"]}
    names = [f for f in dict.fromkeys(f for p in plans for f in p["features"]) if f not in inherits]
    return [{"name": f, "has": [any(f in q["features"] for q in plans[:i + 1]) for i in range(len(plans))]} for f in names]


def _render(part, lang):
    s, t = PlatformSettings.get(), TEXT[lang]
    whatsapp = "".join(c for c in (s.sales_whatsapp or settings.QASSA["SALES_WHATSAPP"]) if c.isdigit())
    ctx = {"lang": lang, "t": t, "currency": CURRENCY[lang], "whatsapp": whatsapp, "email": s.support_email or settings.QASSA["SALES_EMAIL"]}
    if part == "headline":
        return escape(getattr(s, f"headline_{lang}"))
    if part == "sub":
        return escape(getattr(s, f"sub_{lang}"))
    if part == "trial":
        return str(s.trial_days)
    if part == "signup":      # nothing at all while owners cannot open a company themselves
        return render_to_string("platform/site_signup.html", ctx).strip() if signup.is_open(s) else ""
    if part in ("contact", "contact-line"):
        return render_to_string(f"platform/site_{part.replace('-', '_')}.html", ctx).strip()
    plans = _plans(lang)
    if not plans:
        return ""
    if part == "from":
        cheapest = min(Plan.objects.filter(is_active=True).values_list("monthly_price", flat=True))
        return f"{cheapest:,.3f} {CURRENCY[lang]}"
    if part in ("plans", "prices"):   # the cards alone, or with the comparison under them. Shops and salons are compared with their own kind; a heading only when both are sold
        groups = [(kind, [p for p in plans if p["business"] == kind]) for kind in (Plan.Business.SHOP, Plan.Business.SALON)]
        groups = [{"title": t[kind], "plans": ps, "rows": _comparison(ps) if part == "prices" and len(ps) > 1 else []} for kind, ps in groups if ps]
        return render_to_string("platform/site_prices.html", {**ctx, "groups": groups, "titled": len(groups) > 1, "pick": t["pick"].format(n=s.trial_days)}).strip()
    if part == "plan-options":
        return render_to_string("platform/site_plan_options.html", {"plans": plans}).strip()
    if part == "plans-text":   # llms.txt (plain text)
        return "\n".join(" ".join(f"- {p['name']}: {p['price']} {CURRENCY[lang]} / {t['month']}{' ' + p['yearly'] if p['yearly'] else ''} ({p['limits']}): {', '.join(p['features'])}".split())
                         for p in plans)
    # offers: a member of the SoftwareApplication object in the page's JSON-LD, with its leading comma
    offers = [{"@type": "Offer", "name": p["name"], "price": p["raw"], "priceCurrency": "KWD", "url": f"https://kuw1.com/{lang}/pricing",
               "priceSpecification": {"@type": "UnitPriceSpecification", "price": p["raw"], "priceCurrency": "KWD", "unitCode": "MON"}} for p in plans]
    out = json.dumps(offers, ensure_ascii=False)
    for c in "<>&":   # the text sits inside a <script> element
        out = out.replace(c, f"\\u{ord(c):04x}")
    return f',"offers":{out}'


PARTS = {"headline", "sub", "trial", "from", "plans", "prices", "plan-options", "offers", "contact", "contact-line", "plans-text", "signup"}


class PublicSitePartView(APIView):
    """One piece of a marketing page as HTML (or text). Empty when there is nothing to show: the page keeps its own text."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(operation_id="v1_public_site_part_retrieve", responses={(200, "text/html"): str})
    def get(self, request, lang, part):
        if lang not in TEXT or part not in PARTS:
            raise Http404
        kind = "text/plain" if part == "plans-text" else "text/html"
        r = HttpResponse(_render(part, lang), content_type=f"{kind}; charset=utf-8")
        r["X-Robots-Tag"] = "noindex"
        return r
