"""The company's banks: the account of the "Bank" posting rule, and the accounts opened under it, one for each bank.
A payment names the bank it leaves or reaches; without a name it is entered on "Bank" itself, as before there were several."""
from apps.accounting.models import Account, AccountRoleMapping, CashTransfer
from apps.accounting.services import tree
from apps.core.errors import DomainError


def options(entity_id) -> list[Account]:
    """"Bank" itself first, then those under it that can be entered on."""
    main = AccountRoleMapping.objects.filter(legal_entity_id=entity_id, role="BANK").values_list("account_id", flat=True).first()
    found = Account.objects.filter(id__in=tree.accounts_of(entity_id, "BANK"), is_active=True, is_postable=True, is_control=False)
    return sorted(found, key=lambda a: (a.id != main, a.code))


def named(entity_id, bank_id) -> Account | None:
    """The account of a bank a request names; None: none was named."""
    if bank_id is None:
        return None
    return next((a for a in options(entity_id) if a.id == bank_id), None) or _unknown()


def _unknown():
    raise DomainError(code="bank_unknown")


def account(entity_id, bank_id) -> Account | str:
    """What a posting line takes: the named bank, or the posting rule."""
    return named(entity_id, bank_id) or "BANK"


def keep_arrivals(entity_id):
    """After a change to the accounts: every bank with money on its way to it can still receive it."""
    waiting = CashTransfer.objects.filter(legal_entity_id=entity_id, status=CashTransfer.Status.TRANSIT, to_bank__isnull=False).values_list("to_bank_id", flat=True)
    if set(waiting) - {a.id for a in options(entity_id)}:
        raise DomainError(code="account_in_transit")


def for_transfers(entity_id) -> Account | str:
    """Where customers' transfers arrive, and where they are paid back from: the bank the company chose for them."""
    if not Account.objects.filter(legal_entity_id=entity_id, takes_transfers=True).exists():
        return "BANK"
    return next((a for a in options(entity_id) if a.takes_transfers), "BANK")
