"""Trade customers' links into the shop. A link stands for a sign-in: whoever has it sees that customer's prices, so only its hash is kept and the company may end it."""
import hashlib
import secrets

from django.db import transaction

from apps.audit.services.log import record as audit
from apps.customers.models import Customer
from apps.orders.models import TradeKey

COOKIE, DAYS = "trade", 90


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@transaction.atomic
def issue(customer: Customer, user) -> str:
    """A new link. The one before it stops working."""
    token = secrets.token_urlsafe(32)
    Customer.objects.select_for_update().get(id=customer.id)        # two at once: the later link is the one that works
    TradeKey.objects.update_or_create(customer=customer, defaults={"token_hash": _digest(token), "created_by": user})
    audit("shop.trade_link", tenant_id=customer.tenant_id, actor=user, obj=customer, data={"customer": customer.id})
    return token


def end(key: TradeKey, user) -> None:
    audit("shop.trade_link_ended", tenant_id=key.tenant_id, actor=user, obj=key.customer, data={"customer": key.customer_id})
    key.delete()


def holder(token: str) -> Customer | None:
    """Whose link this is, in this shop's company."""
    key = TradeKey.objects.select_related("customer__group", "customer__merged_into").filter(token_hash=_digest(token)).first() if token and len(token) < 100 else None
    c = key and key.customer.current
    return c if c and c.is_active else None
