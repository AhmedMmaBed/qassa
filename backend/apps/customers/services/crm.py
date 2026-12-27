"""Duplicates, joining them, segments and consent."""
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Max, Q, Sum

from apps.audit.services.log import record as audit
from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.customers.models import Beneficiary, ConsentEvent, Customer, CustomerAddress


def plain(name: str) -> str:
    """Two spellings of one name read the same: no diacritics, one form of alef, ya and ta marbuta, single spaces."""
    s = "".join(ch for ch in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(ch)).replace("ـ", "")
    s = re.sub("[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def duplicates() -> list[dict]:
    """Groups of customers that look like one person, with why: the same email, the same tax number, the same name, or phones
    that end alike (written once with a country code and once without). A suggestion only; nothing is joined by itself."""
    rows = list(Customer.objects.filter(is_active=True).values("id", "full_name", "phone", "email", "tax_number", "created_at"))
    groups = {}
    for r in rows:
        name = plain(r["full_name"])
        for why, key in (("email", r["email"].strip().lower()), ("tax_number", r["tax_number"].strip()), ("phone", r["phone"][-8:] if len(r["phone"]) >= 8 else ""),
                         ("name", name if len(name.split()) > 1 else "")):
            if key:
                groups.setdefault((why, key), []).append(r)
    out, seen = [], set()
    for (why, _), g in groups.items():
        ids = tuple(sorted(r["id"] for r in g))
        if len(ids) > 1 and ids not in seen:
            seen.add(ids)
            out.append({"why": why, "customers": [{k: r[k] for k in ("id", "full_name", "phone", "email", "created_at")} for r in sorted(g, key=lambda r: r["id"])]})
    return out[:200]


def merge(keep: Customer, drop: Customer, *, reason: str, user) -> Customer:
    """Join `drop` to `keep`. Issued documents are not touched: they keep the name they were issued to and are read together with
    `keep`'s. What is still alive (bookings, packages, cards, balances, addresses, prices) moves. There is no undo."""
    from apps.booking.models import Appointment
    from apps.inventory.models import PriceList
    from apps.loyalty.models import Coupon, CustomerPackage, LoyaltyMembership, LoyaltyLedger
    from apps.loyalty.services import engine, points
    from apps.pos.models import GiftCard, HeldSale, InstallmentPlan, Quotation
    from apps.pos.services import store_credit
    if not reason.strip():
        raise DomainError(code="reason_required")
    if keep.id == drop.id:
        raise DomainError(code="merge_same_customer")
    with transaction.atomic():
        rows = {c.id: c for c in Customer.objects.select_for_update().filter(id__in=[keep.id, drop.id]).order_by("id")}
        keep, drop = rows[keep.id], rows[drop.id]
        if not keep.is_active or not drop.is_active:
            raise DomainError(code="merge_inactive")
        note = f"merge {drop.id} > {keep.id}"
        store_credit.move(drop, keep, note, user)
        have = points.balance(drop)
        points.record(drop, -have, "adjust", note=note)
        points.record(keep, have, "adjust", note=note)
        for m in LoyaltyMembership.objects.filter(customer=drop):
            other = LoyaltyMembership.objects.filter(customer=keep, program=m.program).first()
            if other is None:
                LoyaltyMembership.objects.filter(id=m.id).update(customer=keep)
                continue
            if m.points_balance or m.stamps_balance:
                engine.adjust(m, points_delta=-m.points_balance, stamps_delta=-m.stamps_balance, employee=user, reason=note, idempotency_key=f"merge:{m.id}:out")
                engine.adjust(other, points_delta=m.points_balance, stamps_delta=m.stamps_balance, employee=user, reason=note, idempotency_key=f"merge:{m.id}:in")
            LoyaltyMembership.objects.filter(id=m.id).update(status=LoyaltyMembership.Status.SUSPENDED)
        for model in (Appointment, CustomerPackage, GiftCard, Coupon, PriceList, InstallmentPlan):
            model.objects.filter(customer=drop).update(customer=keep)
        Quotation.objects.filter(customer=drop, status=Quotation.Status.OPEN).update(customer=keep)
        CustomerAddress.objects.filter(customer=drop).update(customer=keep, is_default=False)
        mine = Beneficiary.objects.filter(customer=drop)
        if Beneficiary.objects.filter(customer=keep, relation="self").exists():
            mine.filter(relation="self").update(relation="other", is_active=False)     # past visits still name them
        mine.update(customer=keep)
        Customer.objects.filter(referred_by=drop).exclude(id=keep.id).update(referred_by=keep)
        Customer.objects.filter(merged_into=drop).update(merged_into=keep)
        for name in ("email", "company_name", "tax_number", "group_id", "credit_limit", "payment_days"):
            if getattr(keep, name) in ("", None):
                setattr(keep, name, getattr(drop, name))
        keep.tags = sorted({*keep.tags, *drop.tags})
        keep.notes = "\n".join(x for x in (keep.notes, drop.notes) if x)
        if keep.referred_by_id in (drop.id, keep.id):
            keep.referred_by = None
        if keep.marketing_opt_in and not drop.marketing_opt_in and ConsentEvent.objects.filter(customer=drop, channel="marketing", given=False).exists():
            keep.marketing_opt_in = False      # they refused under one of the two names: a refusal wins
            consent(keep, "marketing", False, "merge", user)
        keep.save()
        drop.is_active, drop.merged_into, drop.marketing_opt_in, drop.referred_by = False, keep, False, None
        drop.save()
        audit("customer.merged", tenant_id=keep.tenant_id, actor=user, obj=keep, reason=reason, data={"from": drop.id, "into": keep.id})
    return keep


def consent(customer, channel: str, given: bool, source: str, user=None) -> None:
    ConsentEvent.objects.create(customer=customer, channel=channel, given=given, source=source, recorded_by=user)


RULES = {"groups", "kind", "tags", "min_spent", "min_visits", "within_days", "away_days", "marketing"}


def segment(rules: dict):
    """The customers a segment holds today. Spending and visits count what is left after returns, over the last `within_days` (all time without it);
    `away_days`: did not buy for that long, but did before."""
    from apps.pos.models import CreditNote, Invoice
    today, qs = business_date(), Customer.objects.filter(is_active=True)
    if rules.get("groups"):
        qs = qs.filter(group_id__in=rules["groups"])
    if rules.get("kind"):
        qs = qs.filter(kind=rules["kind"])
    for tag in rules.get("tags") or []:
        qs = qs.filter(tags__contains=[tag])
    if rules.get("marketing"):
        qs = qs.filter(marketing_opt_in=True)
    if any(rules.get(k) for k in ("min_spent", "min_visits", "away_days")):
        since = Q(business_date__gt=today - timedelta(days=rules["within_days"])) if rules.get("within_days") else Q()
        home = dict(Customer.objects.filter(merged_into__isnull=False).values_list("id", "merged_into_id"))
        stats = {}
        for r in Invoice.objects.filter(customer__isnull=False).values("customer_id").annotate(n=Count("id", filter=since), spent=Sum("total", filter=since), last=Max("business_date")):
            s = stats.setdefault(home.get(r["customer_id"], r["customer_id"]), [0, Decimal("0"), None])
            s[0], s[1], s[2] = s[0] + r["n"], s[1] + (r["spent"] or 0), max(filter(None, (s[2], r["last"])))
        back = Q(invoice__business_date__gt=today - timedelta(days=rules["within_days"])) if rules.get("within_days") else Q()
        for r in CreditNote.objects.filter(back, invoice__customer__isnull=False).values("invoice__customer_id").annotate(s=Sum("total")):
            stats[home.get(r["invoice__customer_id"], r["invoice__customer_id"])][1] -= r["s"]
        qs = qs.filter(id__in=[cid for cid, (n, spent, last) in stats.items() if n >= (rules.get("min_visits") or 0) and spent >= Decimal(str(rules.get("min_spent") or 0))
                               and (not rules.get("away_days") or last <= today - timedelta(days=rules["away_days"]))])
    return qs.order_by("-id")
