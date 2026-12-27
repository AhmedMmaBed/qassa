"""The customer's store credit: given for returned goods, spent on new ones. Dr/Cr CUSTOMER_WALLET is posted by the payment."""
from decimal import Decimal

from django.db.models import Sum

from apps.core.errors import DomainError
from apps.core.money import money
from apps.customers.models import Customer
from apps.features.services import resolve
from apps.pos.models import StoreCreditEntry

ZERO = Decimal("0.000")


def balance(customer, legal_entity_id) -> Decimal:
    return money(StoreCreditEntry.objects.filter(customer=customer, legal_entity_id=legal_entity_id).aggregate(s=Sum("amount"))["s"] or ZERO)


def check(customer, legal_entity_id, spending) -> None:
    """Call inside the transaction that records the entry: the customer row stays locked, so two tills cannot spend it twice."""
    if customer is None:
        raise DomainError(code="store_credit_needs_customer")
    resolve.require(customer.tenant_id, "store_credit")
    Customer.objects.select_for_update().get(id=customer.id)
    if spending > 0 and (have := balance(customer, legal_entity_id)) < spending:
        raise DomainError(code="store_credit_not_enough", details={"balance": str(have)})


def move(source, target, note, user) -> None:
    """Two customers became one: what the shop owes the first is now owed to the second. The ledger does not change."""
    for r in StoreCreditEntry.objects.filter(customer=source).values("legal_entity_id").annotate(s=Sum("amount")):
        if r["s"]:
            for who, amount in ((source, -r["s"]), (target, r["s"])):
                StoreCreditEntry.objects.create(legal_entity_id=r["legal_entity_id"], customer=who, amount=amount, note=note, created_by=user)


def record(customer, amount, payment, user) -> StoreCreditEntry:
    return StoreCreditEntry.objects.create(legal_entity_id=payment.invoice.legal_entity_id, customer=customer, amount=money(amount), payment=payment, created_by=user)
