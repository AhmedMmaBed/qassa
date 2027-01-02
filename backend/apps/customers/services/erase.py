"""A customer deletes their account from the app (both stores require it).

Issued invoices are accounting records and cannot be deleted, so the customer row stays and loses everything that says
who they are: name, phone, email, notes and the people they booked for. The phone is free again: signing in later
starts a new, empty account. The audit log keeps only that customer number N was deleted."""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.booking.models import Appointment
from apps.booking.services.appointments import set_status
from apps.core.errors import DomainError
from apps.core.models import IdempotencyRecord
from apps.customers.models import Beneficiary, Customer, CustomerAddress, OtpChallenge

NAME = "عميل محذوف"


def owes(customer: Customer) -> bool:
    from apps.pos.models import Invoice
    from apps.pos.services.sales import invoice_state
    states = (invoice_state(i) for i in Invoice.objects.filter(customer_id__in=customer.all_ids, is_credit=True))
    return any(s["balance"] > 0 or s["written_off"] > 0 for s in states)      # a debt written off is still theirs, and can still be collected


def erase(customer: Customer) -> None:
    from apps.notifications.models import Feedback, WhatsAppMessage
    from apps.orders.models import Order, QuoteRequest, TradeKey
    from apps.orders.services.work import cancel as cancel_order
    from apps.pos.models import GiftCard, InstallmentPlan
    with transaction.atomic():
        c = Customer.objects.select_for_update().get(id=customer.id)
        if not c.is_active:
            return
        if owes(c):   # the salon still needs to know who owes it
            raise DomainError(code="account_has_debt", message="Settle the unpaid invoice with the salon first")
        S = Appointment.Status
        mine = Appointment.objects.filter(customer=c)
        if mine.filter(status__in=[S.ARRIVED, S.IN_SERVICE, S.COMPLETED]).exists():
            raise DomainError(code="account_visit_open", message="A visit is in progress; try again after it is paid")
        for a in mine.filter(status=S.BOOKED):
            set_status(a, S.CANCELLED, reason="account deleted by customer (app)", by_customer=True)
        IdempotencyRecord.objects.filter(tenant_id=c.tenant_id, path="/api/v1/app/bookings",
                                         response_body__id__in=list(mine.values_list("id", flat=True))).delete()
        mine.exclude(notes="").update(notes="")
        phones = [c.phone, *Customer.objects.filter(merged_into=c).values_list("phone", flat=True)]
        for o in Order.objects.filter(Q(phone__in=phones) | Q(customer_id__in=c.all_ids), status__in=Order.HOLDING):
            cancel_order(o, by="shop", reason="account deleted by customer (app)")
        Order.objects.filter(Q(phone__in=phones) | Q(customer_id__in=c.all_ids)).update(name=NAME, phone="", area="", block="", street="", building="", note="", gift_message="")
        QuoteRequest.objects.filter(Q(phone__in=phones) | Q(customer_id__in=c.all_ids)).update(name=NAME, phone="", note="", is_open=False)
        TradeKey.objects.filter(customer_id__in=c.all_ids).delete()
        InstallmentPlan.objects.filter(customer=c).exclude(note="").update(note="")
        Feedback.objects.filter(customer=c).exclude(comment="").update(comment="")
        OtpChallenge.objects.filter(phone=c.phone).delete()
        WhatsAppMessage.objects.filter(to=c.phone).update(to="", preview="")
        Beneficiary.objects.filter(customer=c).update(full_name=NAME, birth_date=None, gender="", notes="", is_active=False)
        for d in Customer.objects.filter(merged_into=c):       # duplicates joined to them are the same person
            Customer.objects.filter(id=d.id).update(full_name=NAME, phone=f"x{d.id}", email="", notes="", company_name="", tax_number="", tags=[])
        CustomerAddress.objects.filter(customer_id__in=c.all_ids).delete()
        GiftCard.objects.filter(customer=c).update(recipient="", message="")
        c.company_name, c.tax_number, c.tags = "", "", []
        c.full_name, c.phone, c.email, c.notes = NAME, f"x{c.id}", "", ""
        c.whatsapp_opt_in = c.marketing_opt_in = c.is_active = False
        c.save()
        audit("customer.deleted_by_self", tenant_id=c.tenant_id, obj=c, data={"at": timezone.now().isoformat()})
