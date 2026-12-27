"""Part of the upgrade rehearsal, run on the throw-away copy only:  python manage.py shell < rehearsal_sale.py
One cash sale of a service in the company with the most invoices. Prints no names and no amounts."""
import os
import sys
from decimal import Decimal

from django.db import connection
from django.db.models import Sum

from apps.accounting.models import JournalEntry
from apps.accounting.services import treasury
from apps.accounting.services.integrity import check_books
from apps.catalog.models import Service
from apps.pos.models import Invoice
from apps.pos.services import sales
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership, Tenant


def one_sale(t):
    m = next(x for x in Membership.objects.filter(tenant=t).select_related("user").order_by("id") if x.has_perm("pos.sell"))
    last = Invoice.objects.order_by("-id").first()
    branch = last.branch if last else Branch.objects.order_by("id").first()
    opened = sales.open_session_for(branch.id) is None
    if opened:
        sales.open_session(branch, treasury.drawer_holds(branch.id), m.user, membership=m)
    why = []
    for s in Service.objects.filter(is_active=True).order_by("id")[:40]:
        lines = [sales.LineIn(service_id=s.id)]
        try:
            total = Decimal(sales.quote(sales.CheckoutIn(branch=branch, lines=lines))["total"])
            if total <= 0 or total >= 10:
                continue
            inv = sales.checkout(sales.CheckoutIn(branch=branch, lines=lines, payments=[sales.PaymentIn("cash", total)]), user=m.user, membership=m)
            break
        except Exception as e:      # a service that needs a person or a price: try the next one
            why.append(getattr(e, "code", type(e).__name__))
    else:
        sys.exit(f"sale: FAILED, no service could be sold: {sorted(set(map(str, why)))}")
    paid = inv.payments.aggregate(s=Sum("amount"))["s"]
    e = JournalEntry.objects.filter(source_id=str(inv.id), source_type__contains="invoice").annotate(d=Sum("lines__debit"), c=Sum("lines__credit"))
    books = sum(len(check_books(x)) for x in type(branch.legal_entity).objects.all())
    print(f"sale: ok ({'shift opened for it' if opened else 'in the shift that was open'}); paid = total: {paid == inv.total == total}; "
          f"entries: {len(e)}, balanced: {bool(e) and all(x.d == x.c for x in e)}; differences in the books after it: {books}")


if os.environ.get("POSTGRES_PASSWORD") != "rehearsal-only":
    sys.exit("only on the rehearsal copy")
with connection.cursor() as c:
    c.execute("select t.id from tenancy_tenant t left join pos_invoice i on i.tenant_id = t.id group by t.id order by count(i.id) desc, t.id limit 1")
    tenant = Tenant.objects.get(id=c.fetchone()[0])
with tenant_context(tenant.id):
    one_sale(tenant)
