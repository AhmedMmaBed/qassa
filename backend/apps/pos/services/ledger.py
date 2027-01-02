"""Accounting events of the POS (architecture §6.2, examples 1, 3, 4, 7 and §6.3 cash over/short).
These are the proposed postings pending the accountant's approval of the matrix; the accounts come from
AccountRoleMapping, never hard-coded numbers. Each event posts at most once (source_type/source_id/event_type)."""
from decimal import Decimal

from apps.accounting.services import banks
from apps.accounting.services.posting import Line, post_entry
from apps.core.money import money
from apps.core.dates import accounting_date, business_date

METHOD_ROLE = {"cash": "CASH_DRAWER", "knet": "KNET_CLEARING", "transfer": "BANK", "online": "GATEWAY_CLEARING", "deposit": "CUSTOMER_DEPOSITS",
               "custom": "OTHER_PAYMENTS_CLEARING", "store": "CUSTOMER_WALLET", "gift": "GIFT_CARDS"}


REVENUE_ROLE = {"service": "SERVICE_REVENUE", "product": "PRODUCT_REVENUE", "package": "CONTRACT_LIABILITY_PACKAGES", "giftcard": "GIFT_CARDS"}


def inv_date(inv):
    """Entry date of an invoice: when it was really issued (offline: when the sale happened on the till)."""
    return accounting_date(inv.offline_at or inv.issued_at)


def _by_role(pairs):
    out = {}
    for role, amount in pairs:
        if amount:
            out[role] = out.get(role, Decimal("0")) + amount
    return out


def post_invoice(inv, lines, user):
    """Dr AR_CUSTOMERS / Cr revenue by line kind (services, products) — or the package liability for packages sold
    (§6.2 ex. 5: collection is not revenue),
    and the gift card liability for gift cards sold. Net of discounts (§6.3). Sales tax inside the lines goes to TAX_OUTPUT."""
    if inv.total == 0:
        return None
    credits = _by_role([*((REVENUE_ROLE[ln.kind], ln.line_total - ln.tax) for ln in lines), ("TAX_OUTPUT", inv.tax_total)])
    return post_entry(legal_entity_id=inv.legal_entity_id, entry_date=inv_date(inv), user=user, kind="auto",
                      branch_id=inv.branch_id, source_type="pos.invoice", source_id=str(inv.id), event_type="invoice.issued",
                      memo=f"Invoice {inv.number}",
                      lines=[Line("AR_CUSTOMERS", debit=inv.total, branch_id=inv.branch_id, description=inv.number),
                             *[Line(role, credit=v, branch_id=inv.branch_id, description=inv.number) for role, v in credits.items()]])


def post_cogs(inv, cost, user):
    """Products sold: Dr COGS_PRODUCTS / Cr INVENTORY_RETAIL at the value of the stock moves (§6.2 ex. 2)."""
    if cost <= 0:
        return None
    return post_entry(legal_entity_id=inv.legal_entity_id, entry_date=inv_date(inv), user=user, kind="auto",
                      branch_id=inv.branch_id, source_type="pos.invoice", source_id=str(inv.id), event_type="invoice.cogs",
                      memo=f"COGS {inv.number}",
                      lines=[Line("COGS_PRODUCTS", debit=cost, branch_id=inv.branch_id), Line("INVENTORY_RETAIL", credit=cost, branch_id=inv.branch_id)])


def post_package_redemptions(inv, lines, user):
    """Sessions used from a package: Dr CONTRACT_LIABILITY_PACKAGES / Cr SERVICE_REVENUE at the value fixed at sale.
    The sessions that finish a package release exactly what is left of its price (10.000 / 6 = 1.667 would release 10.002)."""
    from apps.loyalty.models import CustomerPackage
    from apps.pos.models import InvoiceLine
    by_pkg = {}
    for ln in lines:
        if ln.redeemed_package_id:
            by_pkg[ln.redeemed_package_id] = by_pkg.get(ln.redeemed_package_id, Decimal("0")) + ln.unit_price * ln.qty
    for pkg in CustomerPackage.objects.select_related("sold_on_line").filter(id__in=by_pkg, sessions_left=0):
        before = sum((x.unit_price * x.qty for x in InvoiceLine.objects.filter(redeemed_package=pkg).exclude(invoice=inv)), Decimal("0"))
        by_pkg[pkg.id] = max(pkg.sold_on_line.line_total - before, Decimal("0"))
    value = money(sum(by_pkg.values(), Decimal("0")))
    if value <= 0:
        return None
    return post_entry(legal_entity_id=inv.legal_entity_id, entry_date=inv_date(inv), user=user, kind="auto",
                      branch_id=inv.branch_id, source_type="pos.invoice", source_id=str(inv.id), event_type="package.redeemed",
                      memo=f"Package sessions {inv.number}",
                      lines=[Line("CONTRACT_LIABILITY_PACKAGES", debit=value, branch_id=inv.branch_id),
                             Line("SERVICE_REVENUE", credit=value, branch_id=inv.branch_id)])


def post_tip(inv, user):
    """The tip is collected with the payment but is not revenue: Dr AR / Cr TIPS_PAYABLE (§6.3)."""
    return post_entry(legal_entity_id=inv.legal_entity_id, entry_date=inv_date(inv), user=user, kind="auto",
                      branch_id=inv.branch_id, source_type="pos.invoice", source_id=str(inv.id), event_type="invoice.tip",
                      memo=f"Tip {inv.number}",
                      lines=[Line("AR_CUSTOMERS", debit=inv.tip, branch_id=inv.branch_id), Line("TIPS_PAYABLE", credit=inv.tip, branch_id=inv.branch_id)])


CLEARING = {"KNET_CLEARING", "GATEWAY_CLEARING"}


def refund_lines(legal_entity_id, role, amount, on, branch_id, desc):
    """Credit side of money going back. For KNET / the gateway only what is still unsettled in the clearing account is
    taken from it; the rest was already paid to the bank, so the provider will deduct it from a later settlement:
    a liability (PSP_PAYABLE) until then (accountant's review, refunds after settlement)."""
    if role not in CLEARING:
        return [Line(role, credit=amount, branch_id=branch_id, description=desc)]
    from apps.accounting.services.finance import balance_of
    from apps.accounting.services.posting import resolve_role
    open_ = max(balance_of(legal_entity_id, resolve_role(legal_entity_id, role), on), Decimal("0"))
    from_clearing = min(amount, money(open_))
    out = [Line(role, credit=from_clearing, branch_id=branch_id, description=desc)] if from_clearing > 0 else []
    if amount - from_clearing > 0:
        out.append(Line("PSP_PAYABLE", credit=money(amount - from_clearing), branch_id=branch_id, description=f"{desc} (after settlement)"))
    return out


def post_payment(p, inv, user, on=None):
    """Receipt: Dr cash/clearing / Cr AR.  Refund: Dr AR / Cr cash/clearing (or due-to-provider after settlement).
    AR moves by what the payment settles, the drawer by the cash itself; the difference is cash rounding (D-024)."""
    label = p.custom_method.name_ar if p.method == "custom" else p.method
    desc = f"{inv.number} {label}{(' ' + p.reference) if p.reference else ''}"
    day = on or accounting_date()
    role = banks.for_transfers(inv.legal_entity_id) if p.method == "transfer" else METHOD_ROLE[p.method]
    if p.direction == "in":
        lines = [Line(role, debit=p.amount, branch_id=p.branch_id, description=desc),
                 Line("AR_CUSTOMERS", credit=p.settled, branch_id=p.branch_id, description=desc)]
    else:
        lines = [Line("AR_CUSTOMERS", debit=p.settled, branch_id=p.branch_id, description=desc),
                 *(refund_lines(inv.legal_entity_id, role, p.amount, day, p.branch_id, desc) if p.amount else ())]
    if p.rounding:
        gain = p.rounding if p.direction == "in" else -p.rounding
        lines.append(Line("CASH_ROUNDING", branch_id=p.branch_id, description=desc, **({"credit": gain} if gain > 0 else {"debit": -gain})))
    return post_entry(legal_entity_id=inv.legal_entity_id, entry_date=day, user=user, kind="auto",
                      branch_id=p.branch_id, source_type="pos.payment", source_id=str(p.id),
                      event_type="payment.received" if p.direction == "in" else "refund.paid", memo=desc, lines=lines)


def post_credit_note(cn, inv, cn_lines, user, restock, replaced=()):
    """Dr SALES_RETURNS (or the package liability for an unused package) / Cr AR_CUSTOMERS; products put back on the
    shelf: Dr INVENTORY_RETAIL / Cr COGS_PRODUCTS at the cost they left with (restock, from the stock moves; §6.2 ex. 7).
    replaced: a piece given under warranty came back instead of the sold one; the difference in cost goes back where the replacement was charged.
    Without a movement: the part of a written-down piece's later costs that is a loss (−), or a loss given back."""
    debits = _by_role([*(({"package": "CONTRACT_LIABILITY_PACKAGES", "giftcard": "GIFT_CARDS"}.get(c.invoice_line.kind, "SALES_RETURNS"), c.amount - c.tax) for c in cn_lines),
                       *(("TAX_OUTPUT", c.tax) for c in cn_lines)])
    entry = post_entry(legal_entity_id=inv.legal_entity_id, entry_date=accounting_date(cn.issued_at), user=user, kind="auto",
                       branch_id=inv.branch_id, source_type="pos.credit_note", source_id=str(cn.id),
                       event_type="credit_note.issued", memo=f"Credit note {cn.number} for {inv.number}",
                       lines=[*[Line(role, debit=v, branch_id=inv.branch_id, description=cn.number) for role, v in debits.items()],
                              Line("AR_CUSTOMERS", credit=cn.total, branch_id=inv.branch_id, description=cn.number)])
    from apps.inventory.services import purchasing
    others = [(purchasing.charged_to(move, "INVENTORY_RETAIL", "COGS_PRODUCTS") if move else "INVENTORY_LOSSES", move.branch_id if move else inv.branch_id, v)
              for move, v in replaced if v]
    if restock > 0 or others:
        post_entry(legal_entity_id=inv.legal_entity_id, entry_date=accounting_date(cn.issued_at), user=user, kind="auto",
                   branch_id=inv.branch_id, source_type="pos.credit_note", source_id=str(cn.id), event_type="credit_note.restock",
                   memo=f"Restock {cn.number}",
                   lines=[Line(a, branch_id=b, **({"debit": v} if v > 0 else {"credit": -v})) for a, b, v in
                          [("INVENTORY_RETAIL", inv.branch_id, restock), ("COGS_PRODUCTS", inv.branch_id, sum((v for *_, v in others), Decimal("0")) - restock),
                           *((a, b, -v) for a, b, v in others)] if v])
    return entry


def post_bad_debt(doc, inv, user):
    """A debt that will not be paid: Dr BAD_DEBTS (other expenses until the company has that account) / Cr AR_CUSTOMERS.
    An operating expense, outside cost of sales. Output tax is not reduced."""
    from apps.finance.services.chart import role_or
    return post_entry(legal_entity_id=inv.legal_entity_id, entry_date=accounting_date(), user=user, kind="auto", branch_id=inv.branch_id,
                      source_type="pos.bad_debt", source_id=str(doc.id), event_type="debt.written_off", memo=f"Bad debt {doc.number} for {inv.number}",
                      lines=[Line(role_or(inv.legal_entity_id, "BAD_DEBTS", "OTHER_EXPENSES"), debit=doc.amount, branch_id=inv.branch_id, description=doc.number),
                             Line("AR_CUSTOMERS", credit=doc.amount, branch_id=inv.branch_id, description=doc.number)])


def post_bad_debt_back(back, inv, user):
    """Part of a write-off is owed again, dated today: Dr AR_CUSTOMERS / Cr the account the write-off went to."""
    from apps.accounting.models import JournalLine
    from apps.finance.services.chart import role_or
    doc = back.bad_debt
    account = JournalLine.objects.select_related("account").get(entry__source_type="pos.bad_debt", entry__source_id=str(doc.id), entry__event_type="debt.written_off", debit__gt=0).account
    if not account.is_active or not account.is_postable:
        account = role_or(inv.legal_entity_id, "BAD_DEBTS", "OTHER_EXPENSES")
    return post_entry(legal_entity_id=inv.legal_entity_id, entry_date=accounting_date(), user=user, kind="auto", branch_id=inv.branch_id,
                      source_type="pos.bad_debt_back", source_id=str(back.id), event_type="debt.restored", memo=f"Bad debt {doc.number}: {back.kind}",
                      lines=[Line("AR_CUSTOMERS", debit=back.amount, branch_id=inv.branch_id, description=doc.number),
                             Line(account, credit=back.amount, branch_id=inv.branch_id, description=doc.number)])


def post_cash_variance(session, legal_entity_id, user):
    return post_cash_difference(session, session.variance, session.closed_at, "cash.variance", legal_entity_id, user)


def post_cash_difference(session, diff, at, event, legal_entity_id, user):
    """Shortage: Dr CASH_OVER_SHORT / Cr CASH_DRAWER. Overage: the reverse."""
    amount, short = abs(diff), diff < 0
    return post_entry(legal_entity_id=legal_entity_id, entry_date=accounting_date(at), user=user, kind="auto",
                      branch_id=session.branch_id, source_type="pos.cash_session", source_id=str(session.id),
                      event_type=event, memo=f"Cash {'shortage' if short else 'overage'} session {session.id}",
                      lines=[Line("CASH_OVER_SHORT", branch_id=session.branch_id, **({"debit": amount} if short else {"credit": amount})),
                             Line("CASH_DRAWER", branch_id=session.branch_id, **({"credit": amount} if short else {"debit": amount}))])
