"""Part of the upgrade rehearsal, run on the throw-away copy only:  python manage.py shell < rehearsal_daily.py
Daily work in one version: a sale with commission, a return, a payment link, the payment service's webhook, an employee's record, closing
the till. Everything is undone at the end, and nothing goes out. Prints no names and no amounts."""
import hashlib
import hmac
import json
import os
import sys
import time
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.db import connection, transaction
from django.test import Client, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounting.services import treasury
from apps.accounting.services.integrity import check_books
from apps.catalog.models import Service
from apps.core.secrets import encrypt
from apps.customers.models import Customer
from apps.features.models import Feature, FeatureGrant, TenantFeature
from apps.features.services import resolve
from apps.payments.models import GatewayAccount, OnlinePayment
from apps.payments.services import klickpay, links
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.staff.models import CommissionEntry, StaffMember
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership, Tenant

if os.environ.get("POSTGRES_PASSWORD") != "rehearsal-only":
    sys.exit("only on the rehearsal copy")
override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}).enable()      # the copy has no Redis


def step(name, f):
    try:
        with transaction.atomic():
            out = f()
            with connection.cursor() as c:
                c.execute("set constraints all immediate")
                c.execute("set constraints all deferred")
        print(f"{name}: ok {out or ''}")
        return out
    except Exception as e:
        where = e.__traceback__
        while where.tb_next:
            where = where.tb_next
        print(f"{name}: FAILED {type(e).__name__} {getattr(e, 'code', '')} at {os.path.basename(where.tb_frame.f_code.co_filename)}:{where.tb_lineno}")


def work(t):
    made = {}
    m = next(x for x in Membership.objects.filter(tenant=t, is_active=True).select_related("user").order_by("id") if x.has_perm("staff.manage") and x.has_perm("pos.sell"))
    branch = Invoice.objects.order_by("-id").first().branch
    books = sum(len(check_books(x)) for x in type(branch.legal_entity).objects.all())
    if sales.open_session_for(branch.id) is None:
        sales.open_session(branch, treasury.drawer_holds(branch.id), m.user, membership=m)
    staff = StaffMember.objects.filter(is_active=True, commission_percent__gt=0, branch_links__branch=branch).order_by("id").first()
    if staff is None:
        staff = StaffMember.objects.filter(is_active=True, branch_links__branch=branch).order_by("id").first()
        StaffMember.objects.filter(id=staff.id).update(commission_percent=10)

    def sell(customer=None, paid=True):
        why = []
        for s in Service.objects.filter(is_active=True).order_by("id")[:60]:
            try:
                with transaction.atomic():
                    lines = [sales.LineIn(service_id=s.id, staff_id=staff.id)]
                    total = Decimal(sales.quote(sales.CheckoutIn(branch=branch, lines=lines))["total"])
                    if not 0 < total < 10:
                        continue
                    return sales.checkout(sales.CheckoutIn(branch=branch, lines=lines, customer_id=customer, payments=[sales.PaymentIn("cash", total)] if paid else []), user=m.user, membership=m)
            except Exception as e:
                why.append(str(getattr(e, "code", "") or type(e).__name__))
        raise RuntimeError(sorted(set(why)))

    def sale():
        made["inv"] = sell()
        assert CommissionEntry.objects.filter(invoice_line__invoice=made["inv"]).exists(), "no commission"
        return "with commission"

    def back():
        ln = made["inv"].lines.first()
        sales.credit_note(made["inv"], lines=[(ln.id, ln.line_total)], reason="rehearsal", refund=sales.PaymentIn("cash", made["inv"].total), user=m.user)

    def link():
        # an unpaid invoice of a customer, and a link for it: the service itself is never called
        f = Feature.objects.filter(code="online_payments").first()      # only the newer version asks for it
        open_before = resolve.has(t.id, "online_payments") if f else True
        if not open_before:
            FeatureGrant.objects.create(tenant=t, feature=f, source="addon", starts_at=timezone.now(), note="rehearsal")
            TenantFeature.objects.update_or_create(tenant=t, feature=f, defaults={"enabled": True})
            cache.clear()
        acc = GatewayAccount.objects.order_by("id").first() or GatewayAccount.objects.create()
        GatewayAccount.objects.filter(id=acc.id).update(status="active", environment="production", client_id="x", client_secret_enc=encrypt("x"))
        inv = next((i for i in Invoice.objects.filter(customer__isnull=False).order_by("-id")[:300] if sales.invoice_state(i)["balance"] > 0), None)
        inv = inv or sell((Customer.objects.order_by("id").first() or Customer.objects.create(full_name="Rehearsal", phone="96550000000")).id, paid=False)
        with mock.patch.object(klickpay, "create_link", return_value={"payment_id": "REHEARSAL", "payment_url": "https://example.invalid/x"}):
            op = links.create_invoice_link(inv, m.user)
        assert OnlinePayment.objects.filter(id=op.id, status="created").exists()
        return "" if open_before else "(the company does not have online payments; opened for the trial)"

    def person():
        c = APIClient()
        c.force_login(m.user)
        c.credentials(HTTP_X_TENANT=str(t.id))
        r = c.patch(f"/api/v1/staff/{staff.id}", {"full_name_en": "Rehearsal", "commission_percent": "12.50"}, format="json", secure=True)
        assert r.status_code == 200, r.status_code
        with tenant_context(t.id):
            assert StaffMember.objects.get(id=staff.id).commission_percent == Decimal("12.50")

    def close():
        s = sales.open_session_for(branch.id)
        s = sales.close_session(s, sales.expected_cash(s), m.user)
        assert s.status == "closed" and s.variance == 0

    for name, f in (("sale", sale), ("return", back), ("payment link", link), ("closing the till", close)):
        step(name, f)
    after = sum(len(check_books(x)) for x in type(branch.legal_entity).objects.all())
    print("books:", "same as before" if after == books else f"{after - books:+} differences")
    step("employee's record", person)


def webhooks():
    """Every address the payment service already has: a wrong signature is refused, a right one is taken."""
    seen, live = [], GatewayAccount.unscoped.exclude(webhook_token=None).exclude(webhook_token="").count()
    if not live:
        GatewayAccount.unscoped.filter(id=GatewayAccount.unscoped.first().id).update(webhook_token="rehearsal")
    for acc in GatewayAccount.unscoped.exclude(webhook_token=None).exclude(webhook_token=""):
        GatewayAccount.unscoped.filter(id=acc.id).update(webhook_secret_enc=encrypt("rehearsal"))      # the live secret cannot be read on the copy
        raw, now = json.dumps({"event_type": "rehearsal", "payment_id": "none"}).encode(), str(int(time.time()))
        for key in ("wrong", "rehearsal"):
            r = Client().post(f"/api/v1/payments/klickpay/webhook/{acc.webhook_token}", raw, content_type="application/json", secure=True,
                              headers={"X-KlickPay-Signature": hmac.new(key.encode(), raw, hashlib.sha256).hexdigest(), "X-KlickPay-Timestamp": now})
            seen.append(r.status_code)
    assert seen == [401, 200] * (len(seen) // 2), seen
    return f"{live} addresses in use" + ("" if live else ", tried on a made-up one")


with connection.cursor() as c:
    c.execute("select t.id from tenancy_tenant t left join pos_invoice i on i.tenant_id = t.id group by t.id order by count(i.id) desc, t.id limit 1")
    tenant = Tenant.objects.get(id=c.fetchone()[0])
with transaction.atomic():
    with tenant_context(tenant.id):
        work(tenant)
    step("payment webhook", webhooks)
    transaction.set_rollback(True)
accs = list(GatewayAccount.unscoped.exclude(status="not_started").values_list("tenant_id", "status"))
has = len({i for i, _ in accs if resolve.has(i, "online_payments")}) if Feature.objects.filter(code="online_payments").exists() else "no such switch"
print(f"payment accounts started: {len(accs)}, active: {sum(s == 'active' for _, s in accs)}; companies that have online payments: {has}")
print("daily work: done, all undone")
