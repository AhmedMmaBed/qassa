"""The chart of accounts and where each kind of entry goes. Entries are never changed. A posting rule moves new entries only;
moving an account in the tree also changes which line of the reports its earlier entries are shown on (saved report versions stay)."""
from django.db import IntegrityError, transaction

from apps.accounting.models import Account, AccountRoleMapping, AccountType, JournalLine
from apps.accounting.services import banks
from apps.accounting.services.finance import balance_of
from apps.accounting.services.tree import free_code, home
from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.finance.templates import TEMPLATES
from apps.tenancy.models import LegalEntity


def _raise(code, **details):
    raise DomainError(code=code, details=details)


def role_or(entity_id, role, default):
    """`role` when the company gave it an account, otherwise `default`."""
    return role if role and AccountRoleMapping.objects.filter(legal_entity_id=entity_id, role=role).exists() else default


def add_rows(entity, rows, user) -> list[Account]:
    """Add template accounts that are missing (safe to repeat). A code already taken by something else gets a suffix."""
    made = []
    with transaction.atomic():
        by_code = {a.code: a for a in Account.objects.filter(legal_entity=entity)}
        taken = set(AccountRoleMapping.objects.filter(legal_entity=entity).values_list("account_id", flat=True))
        roles = set(AccountRoleMapping.objects.filter(legal_entity=entity).values_list("role", flat=True))
        for code, ar, en, kind, parent, control, role in rows:
            if role in roles or (role is None and any(a.name_en == en for a in by_code.values())):
                continue
            own = next((a for a in by_code.values() if role == "BAD_DEBTS" and a.name_en == en and a.type == kind and a.is_postable and a.is_active and a.id not in taken), None)
            if own:      # added before this kind of entry existed: it only needs its role
                AccountRoleMapping.objects.create(legal_entity=entity, role=role, account=own)
                continue
            free = free_code(by_code, code)
            acc = by_code[free] = Account.objects.create(legal_entity=entity, code=free, name_ar=ar, name_en=en, type=kind, parent=home(by_code, parent, kind), is_control=control)
            if role:
                AccountRoleMapping.objects.create(legal_entity=entity, role=role, account=acc)
            made.append(acc)
        if made:
            audit("accounting.accounts_added", tenant_id=entity.tenant_id, actor=user, obj=entity, data={"codes": [a.code for a in made]})
    return made


def apply_template(entity, name, user) -> list[Account]:
    return add_rows(entity, (TEMPLATES.get(name) or _raise("template_unknown"))[2], user)


def _parent(entity, parent_id, kind, acc=None):
    """The account to go under. It may have entries and a posting rule: it keeps them, and its total takes in what is under it."""
    if parent_id is None:
        return None
    p = Account.objects.filter(legal_entity=entity, id=parent_id).first() or _raise("account_unknown")
    if p.type != kind:
        raise DomainError(code="account_parent_type")
    if p.is_control:          # its balance is the sum of customers, suppliers, stock…: nothing may be entered beside them
        raise DomainError(code="account_parent_control")
    if not p.is_active:
        raise DomainError(code="account_parent_stopped")
    at = p
    while acc is not None and at is not None:
        if at.id == acc.id:
            raise DomainError(code="account_parent_loop")
        at = at.parent
    return p


def _lock(entity):
    LegalEntity.objects.select_for_update(no_key=True).get(id=entity.id)      # one change of the tree at a time


def add_account(entity, *, code, name_ar, name_en, type, parent_id, user, is_postable=True) -> Account:
    """parent_id None: a new top-level account; its type says which statement it belongs to."""
    if type not in AccountType.values:
        raise DomainError(code="account_parent_type")
    try:
        with transaction.atomic():
            _lock(entity)
            acc = Account.objects.create(legal_entity=entity, code=code.strip(), name_ar=name_ar.strip(), name_en=name_en.strip(), type=type,
                                         parent=_parent(entity, parent_id, type), is_postable=is_postable)
            audit("accounting.account_added", tenant_id=entity.tenant_id, actor=user, obj=acc, data={"code": acc.code, "parent": acc.parent and acc.parent.code})
    except IntegrityError:
        raise DomainError(code="account_code_taken")
    return acc


KEEP = object()


def _renumber(entity, acc, codes: dict, user):
    """The numbers approved for the accounts under this one, all or nothing. They are cleared first, so numbers may change places."""
    rows = {a.id: a for a in Account.objects.filter(legal_entity=entity)}
    for pk in codes:
        at = rows.get(pk)
        while at is not None and at.id != acc.id:
            at = rows.get(at.parent_id)
        if at is None or pk == acc.id:
            raise DomainError(code="account_unknown")
    changed = {pk: c for pk, c in codes.items() if rows[pk].code != c}
    if len({*changed.values(), acc.code}) != len(changed) + 1:
        raise DomainError(code="account_code_taken")
    for pk in changed:
        Account.objects.filter(id=pk).update(code=f"~{pk}")
    for pk, c in changed.items():
        Account.objects.filter(id=pk).update(code=c)
    if changed:
        audit("accounting.accounts_renumbered", tenant_id=entity.tenant_id, actor=user, obj=acc, data={"codes": [[rows[pk].code, c] for pk, c in changed.items()]})


def edit_account(acc, *, user, code=None, name_ar=None, name_en=None, is_active=None, parent_id=KEEP, subs=(), takes_transfers=None) -> Account:
    """subs: the numbers approved for accounts under this one, [{id, code}].
    The number, the names and the place in the tree are labels: entries point at the account itself, so they stay as they are."""
    entity = acc.legal_entity
    try:
        with transaction.atomic():
            _lock(entity)
            acc = Account.objects.select_for_update(of=("self",)).select_related("parent").get(id=acc.id)
            before = {"code": acc.code, "name_ar": acc.name_ar, "parent": acc.parent and acc.parent.code}
            if is_active is False and acc.is_active:
                if AccountRoleMapping.objects.filter(account=acc).exists():
                    raise DomainError(code="account_has_role")
                if balance_of(acc.legal_entity_id, acc) != 0:
                    raise DomainError(code="account_has_balance")
                if acc.children.filter(is_active=True).exists():
                    raise DomainError(code="account_has_subs")
            if parent_id is not KEEP and parent_id != acc.parent_id:
                acc.parent = _parent(entity, parent_id, acc.type, acc)
            if is_active and not acc.is_active and acc.parent and not acc.parent.is_active:      # where it ends up, moved or not
                raise DomainError(code="account_parent_stopped")
            for field, v in (("code", code), ("name_ar", name_ar), ("name_en", name_en), ("is_active", is_active)):
                if v is not None:
                    setattr(acc, field, v.strip() if isinstance(v, str) else v)
            if takes_transfers is not None or is_active is False:
                acc.takes_transfers = bool(takes_transfers) and acc.is_active
            if acc.takes_transfers:      # one bank at a time
                Account.objects.filter(legal_entity=entity, takes_transfers=True).exclude(id=acc.id).update(takes_transfers=False)
            Account.objects.filter(id=acc.id).update(code=f"~{acc.id}")
            _renumber(entity, acc, {x["id"]: x["code"] for x in subs}, user)
            acc.save(update_fields=["code", "name_ar", "name_en", "is_active", "parent", "takes_transfers"])
            if acc.takes_transfers and (takes_transfers or parent_id is not KEEP):      # still one of the banks where it is now
                banks.named(entity.id, acc.id)
            if is_active is False or parent_id is not KEEP:
                banks.keep_arrivals(entity.id)
            audit("accounting.account_changed", tenant_id=acc.tenant_id, actor=user, obj=acc,
                  data={"code": acc.code, "name_ar": acc.name_ar, "parent": acc.parent and acc.parent.code, "active": acc.is_active, "takes_transfers": acc.takes_transfers, "before": before})
    except IntegrityError:
        raise DomainError(code="account_code_taken")
    return acc


def set_role(entity, role, account_id, user) -> AccountRoleMapping:
    """Point a kind of entry at another account. A balance-sheet role moves only while its account is empty: what is in it is
    read back later (refunds, settlements, the books check) through the role."""
    with transaction.atomic():
        m = AccountRoleMapping.objects.select_for_update(of=("self",)).select_related("account").filter(legal_entity=entity, role=role).first() or _raise("account_role_unmapped", role=role)
        new = Account.objects.filter(legal_entity=entity, id=account_id).first() or _raise("account_unknown")
        old = m.account
        if new.id == old.id:
            return m
        if new.type != old.type or new.is_control != old.is_control or not new.is_postable or not new.is_active:
            raise DomainError(code="role_account_unfit")
        if old.type in ("asset", "liability", "equity"):
            if old.is_control and (JournalLine.objects.filter(account=old).exists() or AccountRoleMapping.objects.filter(account=new).exists()):
                raise DomainError(code="role_in_use")
            if balance_of(entity.id, old) != 0:
                raise DomainError(code="role_in_use")
        m.account = new
        m.save(update_fields=["account"])
        if role == "BANK":
            banks.keep_arrivals(entity.id)
        audit("accounting.role_changed", tenant_id=entity.tenant_id, actor=user, obj=m, data={"role": role, "from": old.code, "to": new.code})
    return m


