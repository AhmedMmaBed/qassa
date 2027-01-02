"""The company's accounting policies: what its accountant chose, from which day, and who approved the sheet (texts: policy_text.py).
Choices and approvals are only ever added. A choice reaches statements and entries dated from its first day; earlier ones, and
whatever undoes an earlier entry, keep the accounts they had."""
import hashlib
import json
from datetime import date, timedelta

from django.db import IntegrityError, transaction

from apps.accounting.models import FiscalPeriod, FiscalYear
from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date
from apps.core.errors import DomainError
from apps.finance.models import AccountingPolicy, PolicyApproval
from apps.finance.policy_text import CHOICES, ESTIMATES, FACTS, FIFO_FACT, FIFO_RULES, STATEMENT, STOCK_METHOD, STOCK_METHODS, VERSION
from apps.tenancy.models import LegalEntity

FEATURE, FIFO = "accounting_policies", "fifo_costing"
NEVER, APPROVED_AS_IS, REMARKS, CHANGED = "never", "approved", "remarks", "changed"
APPROVED = (APPROVED_AS_IS, REMARKS)


def in_use(tenant_id) -> bool:
    from apps.features.services import resolve
    return FEATURE in resolve.anywhere(tenant_id)


# ---------- choices ----------
def _live(entity_id):
    return AccountingPolicy.objects.filter(legal_entity_id=entity_id, withdraws__isnull=True, withdrawn_by__isnull=True)


def chosen(entity_id, key: str, on: date) -> str | None:
    """The company's own choice in force on that day; None: it never made one."""
    return _live(entity_id).filter(key=key, valid_from__lte=on).order_by("-valid_from", "-id").values_list("value", flat=True).first()


def value(entity_id, key: str, on: date) -> str:
    return chosen(entity_id, key, on) or next(iter(CHOICES[key][2]))


def _lock(entity):
    """Choices and approvals of one company, one after the other: nobody approves a sheet while it changes."""
    LegalEntity.objects.select_for_update(no_key=True).get(id=entity.id)


def choose(entity, *, key, value: str, valid_from: date, reason: str, user) -> AccountingPolicy:
    if key not in CHOICES or value not in CHOICES[key][2]:
        raise DomainError(code="policy_unknown")
    if not reason.strip():
        raise DomainError(code="reason_required")
    if valid_from < accounting_date():
        raise DomainError(code="policy_date_past")
    with transaction.atomic():
        _lock(entity)
        if FiscalPeriod.objects.select_for_update().filter(legal_entity=entity, start_date__lte=valid_from, end_date__gte=valid_from, status="closed").exists():
            raise DomainError(code="policy_date_closed")
        if chosen(entity.id, key, valid_from) == value:
            raise DomainError(code="policy_same")
        p = AccountingPolicy.objects.create(legal_entity=entity, key=key, value=value, valid_from=valid_from, reason=reason.strip(), created_by=user)
        audit("accounting.policy_chosen", tenant_id=entity.tenant_id, actor=user, obj=p, reason=p.reason, data={"key": key, "value": value, "from": str(valid_from)})
    return p


def withdraw(policy, *, reason: str, user) -> AccountingPolicy:
    """Only a choice that has not begun: after that, entries and statements may rest on it."""
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        _lock(policy.legal_entity)
        if policy.withdraws_id or AccountingPolicy.objects.filter(withdraws=policy).exists():
            raise DomainError(code="policy_withdrawn")
        if policy.valid_from <= accounting_date():
            raise DomainError(code="policy_started")
        w = AccountingPolicy.objects.create(legal_entity=policy.legal_entity, key=policy.key, value=policy.value, valid_from=policy.valid_from,
                                            reason=reason.strip(), withdraws=policy, created_by=user)
        audit("accounting.policy_withdrawn", tenant_id=policy.tenant_id, actor=user, obj=policy, reason=w.reason, data={"key": policy.key, "value": policy.value})
    return w


# ---------- how goods are costed ----------
def stock_method(entity_id) -> str:
    return LegalEntity.objects.values_list("stock_method", flat=True).get(id=entity_id)


def goods_moved(entity_id) -> bool:
    from apps.inventory.models import StockMove
    return StockMove.objects.filter(branch__legal_entity_id=entity_id).exists()


def set_stock_method(entity, *, method: str, accountant: str, user) -> None:
    """Only while nothing was ever costed: the database refuses it after the first movement, and makes a first receipt and this wait for each other.
    accountant: who agreed, as the owner says. It is on record beside the owner's name."""
    accountant = accountant.strip()
    if not accountant:
        raise DomainError(code="policy_accountant_required")
    try:
        with transaction.atomic():
            row = LegalEntity.objects.select_for_update(no_key=True).get(id=entity.id)
            was = row.stock_method
            if was == method:
                raise DomainError(code="policy_same")
            if goods_moved(entity.id):
                raise DomainError(code="stock_method_locked")
            row.stock_method = method
            row.save(update_fields=["stock_method"])
            audit("accounting.stock_method_chosen", tenant_id=entity.tenant_id, actor=user, obj=row, data={"was": was, "method": method, "accountant": accountant})
    except IntegrityError as e:
        if getattr(e.__cause__, "sqlstate", "") != "23001":          # restrict_violation: goods arrived meanwhile
            raise
        raise DomainError(code="stock_method_locked") from e


# ---------- the sheet and its approval ----------
def sheet(entity) -> dict:
    """What is approved: every choice as it stands with what is already decided for later, and every fact, in the words shown."""
    today, rows = accounting_date(), {}
    fifo = stock_method(entity.id) == LegalEntity.StockMethod.FIFO
    facts = {"average_cost": FIFO_FACT} | FIFO_RULES | {c: v for c, v in FACTS.items() if c != "average_cost"} if fifo else FACTS       # the same line of the sheet
    for p in _live(entity.id).order_by("valid_from", "id"):
        rows.setdefault(p.key, []).append(p)
    out = []
    for key, (name, about, values) in CHOICES.items():
        now = [p for p in rows.get(key, []) if p.valid_from <= today]
        out.append({"code": key, "name": name, "help": about, "values": values, "value": now[-1].value if now else next(iter(values)),
                    "since": now[-1].valid_from.isoformat() if now else None,
                    "next": [[p.valid_from.isoformat(), p.value] for p in rows.get(key, []) if p.valid_from > today]})
    return json.loads(json.dumps({"version": VERSION, "statement": STATEMENT, "choices": out, "facts": [{"code": c, "text": v} for c, v in facts.items()]}))


def digest(content: dict) -> str:
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def approve(entity, *, seen: str, name: str, capacity: str, licence: str, remarks: list[dict], user) -> PolicyApproval:
    """`seen`: the digest of the sheet on the approver's screen, so that nobody approves a sheet that changed meanwhile."""
    name, licence = name.strip(), licence.strip()
    if capacity == PolicyApproval.Capacity.LICENSED and not licence:
        raise DomainError(code="policy_licence_required")
    remarks = [{"code": r["code"], "agree": r["agree"], "note": r["note"].strip()} for r in remarks if not r["agree"] or r["note"].strip()]
    codes = [r["code"] for r in remarks]
    if any(not r["note"] for r in remarks):
        raise DomainError(code="policy_note_required")
    with transaction.atomic():
        _lock(entity)
        content = sheet(entity)
        if digest(content) != seen:
            raise DomainError(code="policy_sheet_changed")
        if not {x["code"] for x in content["choices"] + content["facts"]}.issuperset(codes) or len(codes) != len(set(codes)):
            raise DomainError(code="policy_unknown")
        a = PolicyApproval.objects.create(legal_entity=entity, sheet=content, sha256=seen, name=name, capacity=capacity, remarks=remarks, created_by=user,
                                          licence=licence if capacity == PolicyApproval.Capacity.LICENSED else "", with_remarks=any(not r["agree"] for r in remarks))
        audit("accounting.policies_approved", tenant_id=entity.tenant_id, actor=user, obj=a,
              data={"name": name, "capacity": capacity, "sha256": seen, "with_remarks": a.with_remarks})
    return a


def _says(choice, today: str) -> tuple:
    """(value in force today, what is decided for later). A decision that was approved in advance and has begun since is no change."""
    begun = [v for on, v in choice["next"] if on <= today]
    return (begun[-1] if begun else choice["value"], [x for x in choice["next"] if x[0] > today])


def _in_words(choice, today: str) -> list[str]:
    now, later = _says(choice, today)
    return ["؛ ".join([choice["values"][now][0], *[f"من {on}: {choice['values'][v][0]}" for on, v in later]]),
            "; ".join([choice["values"][now][1], *[f"from {on}: {choice['values'][v][1]}" for on, v in later]])]


def changes(old: dict, new: dict) -> list[dict]:
    """The lines that differ from the approved sheet: [{code, was, now}], each text as [Arabic, English] or None."""
    today, out = accounting_date().isoformat(), []
    before, after = ({c["code"]: c for c in s["choices"]} for s in (old, new))
    for code in {**before, **after}:
        a, b = before.get(code), after.get(code)
        if a and b and _says(a, today) == _says(b, today):
            if any(a[k] != b[k] for k in ("name", "help", "values")):
                out.append({"code": code, "was": a["help"], "now": b["help"]})
            continue
        out.append({"code": code, "was": a and _in_words(a, today), "now": b and _in_words(b, today)})
    before, after = ({f["code"]: f["text"] for f in s["facts"]} | {"statement": s["statement"]} for s in (old, new))
    return out + [{"code": c, "was": before.get(c), "now": after.get(c)} for c in {**before, **after} if before.get(c) != after.get(c)]


def state(entity, now: dict | None = None) -> dict:
    last = PolicyApproval.objects.filter(legal_entity=entity).first()
    if last is None:
        return {"state": NEVER, "approval": None, "changes": []}
    diff = changes(last.sheet, now or sheet(entity))
    return {"state": CHANGED if diff else REMARKS if last.with_remarks else APPROVED_AS_IS, "approval": last, "changes": diff}


def person(u) -> str:
    return u.full_name or u.email


def on_statement(entity, day: date | None = None) -> dict:
    """What is printed under a statement: whether the sheet was approved, for a company that uses it; and the choices in force on the
    statement's last day (`day`), always: they shape its figures even after the feature was switched off. Statements leave the company, so
    a user without a name stays unnamed: never the email."""
    made = {key: chosen(entity.id, key, day) for key in CHOICES if key not in ESTIMATES} if day else {}
    named = [{"name": list(CHOICES[k][0]), "value": list(CHOICES[k][2][v])} for k, v in made.items() if v]
    if (method := stock_method(entity.id)) != LegalEntity.StockMethod.AVERAGE:          # IAS 2.36; it never changed since the first goods
        named.append({"name": list(STOCK_METHOD), "value": list(STOCK_METHODS[method])})
    out = {"policy_choices": named} if named else {}
    if not in_use(entity.tenant_id):
        return out
    s = state(entity)
    a = s["approval"]
    return out | {"policies": {"state": s["state"], "name": a.name if a else "", "capacity": a.capacity if a else "", "on": accounting_date(a.created_at).isoformat() if a else None,
                                "by": a.created_by.full_name if a else ""}}


def year_of(entity, day: date) -> dict:
    """The financial year of that day, and the first day of the next: the usual day to change a policy."""
    y = FiscalYear.objects.filter(legal_entity=entity, start_date__lte=day, end_date__gte=day).first()
    start, end = (y.start_date, y.end_date) if y else (date(day.year, 1, 1), date(day.year, 12, 31))
    return {"start": start.isoformat(), "next_start": (end + timedelta(days=1)).isoformat()}
