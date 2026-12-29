"""The chart of accounts and where each kind of entry goes. Changes affect new entries only."""
from django.db import IntegrityError, transaction

from apps.accounting.models import Account, AccountRoleMapping, JournalLine
from apps.accounting.services.finance import balance_of
from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.finance.templates import TEMPLATES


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
            free, n = code, 1
            while free in by_code:
                n += 1
                free = f"{code}-{n}"
            acc = by_code[free] = Account.objects.create(legal_entity=entity, code=free, name_ar=ar, name_en=en, type=kind, parent=by_code.get(parent), is_control=control)
            if role:
                AccountRoleMapping.objects.create(legal_entity=entity, role=role, account=acc)
            made.append(acc)
        if made:
            audit("accounting.accounts_added", tenant_id=entity.tenant_id, actor=user, obj=entity, data={"codes": [a.code for a in made]})
    return made


def apply_template(entity, name, user) -> list[Account]:
    return add_rows(entity, (TEMPLATES.get(name) or _raise("template_unknown"))[2], user)


def add_account(entity, *, code, name_ar, name_en, type, parent_id, user) -> Account:
    parent = Account.objects.filter(legal_entity=entity, id=parent_id).first() or _raise("account_unknown")
    if parent.type != type:
        raise DomainError(code="account_parent_type")
    if JournalLine.objects.filter(account=parent).exists():
        raise DomainError(code="account_parent_used")
    try:
        with transaction.atomic():
            acc = Account.objects.create(legal_entity=entity, code=code.strip(), name_ar=name_ar.strip(), name_en=name_en.strip(), type=type, parent=parent)
    except IntegrityError:
        raise DomainError(code="account_code_taken")
    audit("accounting.account_added", tenant_id=entity.tenant_id, actor=user, obj=acc, data={"code": acc.code})
    return acc


def edit_account(acc, *, user, name_ar=None, name_en=None, is_active=None) -> Account:
    if is_active is False and acc.is_active:
        if AccountRoleMapping.objects.filter(account=acc).exists():
            raise DomainError(code="account_has_role")
        if balance_of(acc.legal_entity_id, acc) != 0:
            raise DomainError(code="account_has_balance")
    for field, v in (("name_ar", name_ar), ("name_en", name_en), ("is_active", is_active)):
        if v is not None:
            setattr(acc, field, v.strip() if isinstance(v, str) else v)
    acc.save(update_fields=["name_ar", "name_en", "is_active"])
    audit("accounting.account_changed", tenant_id=acc.tenant_id, actor=user, obj=acc, data={"code": acc.code, "active": acc.is_active})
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
        audit("accounting.role_changed", tenant_id=entity.tenant_id, actor=user, obj=m, data={"role": role, "from": old.code, "to": new.code})
    return m


