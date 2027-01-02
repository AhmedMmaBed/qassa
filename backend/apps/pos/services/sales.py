"""Checkout, collections, returns and the cash drawer. Prices always come from the server's price list."""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import DecimalField, F, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.booking.models import Appointment
from apps.catalog.models import Service
from apps.catalog.services.pricing import price_on
from apps.core.dates import accounting_date, business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.money import cost as unit_cost
from apps.core.money import money, qty_text
from apps.core.services.infra import lock_number, next_number
from apps.customers.models import Beneficiary, Customer
from apps.features.services import resolve
from apps.finance.services import tax as sales_tax
from apps.pos.models import CashSession, CreditNote, CreditNoteLine, Invoice, InvoiceLine, LateCash, Payment, Register
from apps.pos.services import bad_debts, gift_cards, ledger, quotations, receivables, rounding, store_credit
from apps.staff.models import StaffMember
from apps.tenancy.context import get_register
from apps.tenancy.models import Branch

ZERO = Decimal("0.000")


@dataclass
class LineIn:
    service_id: int | None = None
    qty: Decimal = Decimal("1")
    discount: Decimal = ZERO
    staff_id: int | None = None
    product_id: int | None = None          # a retail product
    package_plan_id: int | None = None     # sell a package
    redeem_package_id: int | None = None   # pay this service with one session of the customer's package
    unit_price: Decimal | None = None      # offline sync only: the price the customer was charged (D-013)
    unit_id: int | None = None             # products: sold in this packing (ProductUnit), e.g. a carton
    override_price: Decimal | None = None  # products: a price typed over the list price; needs approval
    fixed_price: Decimal | None = None     # set by the server only: the price promised in a quotation or an online order
    barcode: str = ""                      # products: what was scanned; a scale's price label fixes the line's total
    gift_card: dict | None = None          # sell a gift card: {amount, code, expires_on, recipient, message}
    offers: list[dict] = field(default_factory=list)   # offline sync only: the offers the till gave on this line [{id, amount}]
    serials: list[str] = field(default_factory=list)   # products tracked piece by piece: which pieces are sold

    def __post_init__(self):
        self.qty = Decimal(str(self.qty))  # offline receipts carry it as a number or as text


@dataclass
class PaymentIn:
    method: str
    amount: Decimal
    reference: str = ""
    # gift: `reference` is the card's code; only its last four characters are kept
    method_id: int | None = None   # custom: which of the salon's own methods
    exchange: bool = False         # store: goods given back in this very exchange, not the customer's balance; gift: the card that paid for them
    card: object = None            # exchange only: that card
    rounding: Decimal = ZERO       # cash only: how much of `amount` is rounding (services/rounding.py)

    @property
    def settled(self) -> Decimal:
        """What it pays of the invoice."""
        return money(money(self.amount) - money(self.rounding))


@dataclass
class CheckoutIn:
    branch: Branch
    lines: list[LineIn]
    payments: list[PaymentIn] = field(default_factory=list)
    customer_id: int | None = None
    beneficiary_id: int | None = None
    appointment_id: int | None = None
    expected_total: Decimal | None = None  # what the cashier saw; a mismatch means prices changed meanwhile
    coupon_code: str = ""
    redeem_points: int = 0
    tip: Decimal = ZERO
    tip_staff_id: int | None = None
    note: str = ""
    quotation_id: int | None = None
    age_checked: bool = False              # the cashier says they saw the Civil ID
    approver: object | None = None         # the Membership that approved at the till (see services/approval.py)
    with_driver: bool = False              # set by the server only: an online order leaves unpaid and is paid at the door (apps/orders)


# ---------- cash drawer ----------
def _register(branch):
    """The register this request comes from; None for a branch's single drawer."""
    rid = get_register()
    if rid is None:
        return None
    r = Register.objects.filter(id=rid, branch=branch, is_active=True).first()
    if r is None:
        raise DomainError(code="register_unknown")
    return r


def open_session(branch: Branch, opening_float, user, *, source: str = "", membership=None, denominations=None) -> CashSession:
    """Open a shift. Its cash must be what the drawer held at the last count (and what moved since); any difference says
    where it came from or went to: `source`, one of treasury.FLOAT_SOURCES, or "unexplained", which a manager must settle."""
    from apps.accounting.services import treasury
    register, counts = _register(branch), {}
    if denominations:
        opening_float, counts = count_denominations(denominations)
    opening_float = money(opening_float)
    try:
        with transaction.atomic():
            treasury.lock_entity(branch.legal_entity_id)
            if CashSession.objects.filter(branch=branch, register=register, status=CashSession.Status.OPEN).exists():
                raise ConflictError(code="session_already_open", message="This branch already has an open drawer")
            held = treasury.drawer_holds(branch.id, register.id if register else None)
            diff = money(opening_float - held)
            if diff and not source:
                raise DomainError(code="float_mismatch", message="The opening cash differs from what the drawer held", details={"expected": str(held)})
            s = CashSession.objects.create(branch=branch, register=register, opening_float=opening_float, opened_by=user, opening_variance=diff,
                                           opening_denominations=counts)
            if diff:
                treasury.explain_opening(s, source, user=user, membership=membership)
            audit("cash.session.opened", tenant_id=s.tenant_id, actor=user, obj=s,
                  data={"float": str(s.opening_float), "held": str(held), "source": s.float_source})
    except IntegrityError as exc:
        if "one_open_session_per_" not in str(exc):
            raise
        raise ConflictError(code="session_already_open", message="This branch already has an open drawer") from exc
    return s


def open_session_for(branch_id, lock=False) -> CashSession | None:
    """The open drawer this request works with: the register's own, else the branch's. Two open drawers and no register
    chosen is refused: money must never land in a drawer by guess. lock: wait for whoever is closing it, and see it closed."""
    qs = CashSession.objects.filter(branch_id=branch_id, status=CashSession.Status.OPEN).order_by(F("register_id").asc(nulls_first=True))
    if lock:
        qs = qs.select_for_update()
    if rid := get_register():
        return qs.filter(register_id=rid).first()
    found = list(qs[:2])
    if len(found) > 1 and found[0].register_id is not None:
        raise DomainError(code="register_required")
    return found[0] if found else None


@dataclass
class OfflineCtx:
    """An offline receipt being posted (D-013): the moment it happened, its printed reference, and the
    differences found while posting (they put the receipt up for a manager's review, never silently)."""
    at: datetime
    ref: str
    flags: list = field(default_factory=list)
    register_id: int | None = None


def session_at(branch_id, at, register_id=None) -> CashSession | None:
    """The drawer that was open at that moment (an offline cash sale belongs to it even if it closed since)."""
    till = {"register_id": register_id} if register_id else {}
    return (CashSession.objects.filter(branch_id=branch_id, opened_at__lte=at, **till)
            .filter(Q(closed_at__isnull=True) | Q(closed_at__gt=at)).order_by("-opened_at").first())


def _offline_drawer(branch_id, offline) -> CashSession | None:
    """The drawer an offline cash sale went into, locked so that it is not closed meanwhile without counting this sale."""
    from apps.pos.services.late_cash import last_closed_before
    found = session_at(branch_id, offline.at, offline.register_id) or last_closed_before(branch_id, offline.at, offline.register_id)
    return CashSession.objects.select_for_update(no_key=True).get(id=found.id) if found else None


def drawer_movements(session: CashSession) -> dict:
    """What entered (+) and left (-) the drawer during the shift, by kind. Each movement is in one kind only."""
    from apps.accounting.services.finance import drawer_expenses
    from apps.accounting.services.treasury import POSTED

    def total(qs):
        return money(qs.aggregate(s=Sum("amount"))["s"] or ZERO)
    cash = session.payments.filter(method="cash")
    # an offline sale received after the count is not part of what was expected: the shift report shows it apart
    late = LateCash.objects.filter(session=session).values("sale__invoice_id")
    return {"received": total(cash.filter(direction="in").exclude(invoice_id__in=late)), "refunded": -total(cash.filter(direction="out")),
            "tips": -total(session.tip_payouts.filter(method="cash")), "commissions": total(session.commission_payouts), "suppliers": total(session.supplier_refunds) - total(session.supplier_payments),
            "expenses": -money(drawer_expenses(session)),
            "moved_in": total(session.transfers_in.filter(status__in=POSTED)) + total(session.movements.filter(kind="add")),
            "moved_out": -total(session.transfers_out.filter(status__in=POSTED)) - total(session.movements.filter(kind="drop"))}


def expected_cash(session: CashSession) -> Decimal:
    return money(session.opening_float + sum(drawer_movements(session).values(), ZERO))


# Kuwaiti dinar notes and coins, largest first (value in KWD)
DENOMINATIONS = ["20.000", "10.000", "5.000", "1.000", "0.500", "0.250", "0.100", "0.050", "0.020", "0.010", "0.005"]


def count_denominations(counts: dict) -> tuple[Decimal, dict]:
    """Total of a drawer count. Unknown denominations, negative or non-integer counts are refused."""
    clean, total = {}, Decimal("0.000")
    for key, n in (counts or {}).items():
        if key not in DENOMINATIONS:
            raise DomainError(code="denomination_unknown", details={"denomination": key})
        if not isinstance(n, int) or isinstance(n, bool) or n < 0 or n > 100000:
            raise DomainError(code="denomination_count_invalid", details={"denomination": key})
        if n:
            clean[key] = n
            total += Decimal(key) * n
    return money(total), clean


def close_session(session: CashSession, counted, user, notes="", denominations=None, approved_by=None) -> CashSession:
    from apps.accounting.services.treasury import refuse_if_waiting
    from apps.pos.services import late_cash, shift_rules
    with transaction.atomic():
        s = CashSession.objects.select_for_update().get(id=session.id)
        if s.status != CashSession.Status.OPEN:
            raise DomainError(code="session_not_open")
        refuse_if_waiting(s.branch_id, s.register_id)
        s.expected_cash = expected_cash(s)
        if denominations:  # the server computes the total from the count; a typed total is ignored
            counted, s.denominations = count_denominations(denominations)
        elif counted is None:
            if s.expected_cash != 0:
                raise DomainError(code="count_required")
            counted = 0   # no cash ever went into this drawer (no float, no cash sales): nothing to count
        s.counted_cash = money(counted)
        s.variance = money(s.counted_cash - s.expected_cash)
        s.status, s.closed_by, s.closed_at, s.notes = CashSession.Status.CLOSED, user, timezone.now(), notes
        s.variance_status = CashSession.Variance.NONE if s.variance == 0 else CashSession.Variance.PENDING
        # up to the branch's limit it goes to the books at once, with nobody's approval on it; in a closed month a person decides
        small = shift_rules.allowed(s) and late_cash.month_open(s, accounting_date(s.closed_at))
        if small:
            s.variance_status = CashSession.Variance.APPROVED
        s.close_approved_by = approved_by
        s.z_number = next_number(s.tenant_id, f"z:{s.branch_id}:{s.register_id or 0}")
        s.save()
        if small:
            ledger.post_cash_variance(s, s.branch.legal_entity_id, user)
        audit("cash.session.closed", tenant_id=s.tenant_id, actor=user, obj=s,
              data={"expected": str(s.expected_cash), "counted": str(s.counted_cash), "variance": str(s.variance),
                    "denominations": s.denominations, "within_limit": small})
    return s


def approve_variance(session: CashSession, user, membership) -> CashSession:
    with transaction.atomic():
        s = CashSession.objects.select_for_update().select_related("branch").get(id=session.id)
        if s.variance_status != CashSession.Variance.PENDING:
            raise DomainError(code="variance_not_pending")
        if user.id in {s.closed_by_id, s.opened_by_id}:
            raise DomainError(code="variance_self_approval", message="The person who ran the drawer cannot approve its variance")
        ledger.post_cash_variance(s, s.branch.legal_entity_id, user)
        s.variance_status, s.variance_approved_by = CashSession.Variance.APPROVED, user
        s.save(update_fields=["variance_status", "variance_approved_by"])
        audit("cash.variance.approved", tenant_id=s.tenant_id, actor=user, obj=s, data={"variance": str(s.variance)})
    return s


# ---------- invoice balance ----------
def invoice_state(inv: Invoice) -> dict:
    agg = {d: inv.payments.filter(direction=d).aggregate(s=Sum(rounding.SETTLED))["s"] or ZERO for d in ("in", "out")}
    credited = inv.credit_notes.aggregate(s=Sum("total"))["s"] or ZERO
    paid, lost = money(agg["in"] - agg["out"]), bad_debts.written_off(inv)
    return {"paid": paid, "credited": money(credited), "balance": money(inv.total + inv.tip - credited - paid - lost),
            "refundable": paid, "written_off": lost}


def fully_paid(inv: Invoice) -> bool:
    """Nothing is owed because it was paid, not because it was written off."""
    state = invoice_state(inv)
    return state["balance"] == 0 and state["written_off"] == 0


def _knet_reference_required() -> bool:
    from apps.tenancy.models import SalonSettings
    s = SalonSettings.objects.first()
    return s.knet_reference if s else True


def cash_limit() -> Decimal:
    """The platform's single limit, for salons. Shops follow the rules of their activity (features/services/cash.py)."""
    from apps.platform.models import PlatformSettings
    return PlatformSettings.get().cash_limit


def _check_cash_limit(inv, payments, offline, branch_id):
    """The limit is on the sale, not on one payment: what was already paid in cash counts, at checkout or later. Tips are
    not part of the sale. A sale already made without internet is kept, and shown to a manager."""
    from apps.features.services import cash as law
    from apps.tenancy.models import Branch
    new = money(sum((p.settled for p in payments if p.method == "cash" and money(p.amount) > 0), ZERO))
    if new <= 0:
        return
    found = law.rules(inv.branch) + (law.rules(Branch.objects.get(id=branch_id)) if branch_id != inv.branch_id else [])
    if not found:
        return
    before = {d: inv.payments.filter(direction=d, method="cash").aggregate(s=Sum(rounding.SETTLED))["s"] or ZERO for d in ("in", "out")}
    if bad := law.broken(found, inv.total, before["in"] - before["out"] + new - (money(inv.tip) if inv.tip else ZERO)):
        code, details = bad
        if offline is None:
            raise DomainError(code=code, message="This much cash is not accepted for this sale", details=details)
        offline.flags.append(code)


def _take_payments(inv, payments: list[PaymentIn], user, session_needed_branch, offline=None, at_checkout=False):
    _check_cash_limit(inv, payments, offline, session_needed_branch)
    created = []
    for p in payments:
        amount = money(p.amount)
        if amount <= 0:
            continue
        if p.method not in Payment.Method.values or p.method in {Payment.Method.ONLINE, Payment.Method.DEPOSIT}:   # only the system records these
            raise DomainError(code="payment_method_unknown")
        custom, reference = None, p.reference.strip()
        if p.method == "store":
            reference = reference or inv.number
            if offline:
                raise DomainError(code="store_credit_offline")
            if not p.exchange:
                store_credit.check(inv.customer and inv.customer.current, inv.legal_entity_id, amount)
        card = None
        if p.method == "gift":
            if offline:
                raise DomainError(code="gift_card_offline")
            card = p.card if p.exchange else gift_cards.take(reference, amount, inv.legal_entity_id, inv.tenant_id, inv.branch_id, user)
            reference = f"****{card.last4}"
        if p.method == "custom":
            from apps.pos.models import PaymentMethod
            custom = PaymentMethod.objects.filter(id=p.method_id, is_active=True).first() if p.method_id else None
            if custom is None:
                raise DomainError(code="payment_method_unknown")
            if custom.needs_reference and not p.reference.strip():
                raise DomainError(code="payment_reference_required", details={"method": custom.name_ar})
        elif p.method not in {"cash", "store"} and not reference and (p.method != "knet" or _knet_reference_required()):
            raise DomainError(code="payment_reference_required", details={"method": p.method})
        session = None
        if p.method == "cash":
            session = _offline_drawer(session_needed_branch, offline) if offline else open_session_for(session_needed_branch)
            if session is None:
                raise DomainError(code="no_open_session", message="Open the cash drawer first")
            if offline and session.status != CashSession.Status.OPEN:
                offline.flags.append("drawer_closed_before_sync")
        pay = Payment.objects.create(branch_id=session_needed_branch, invoice=inv, direction="in", method=p.method, amount=amount, rounding=money(p.rounding),
                                     custom_method=custom, reference=reference, cash_session=session,
                                     business_date=inv.business_date if at_checkout else business_date(), received_by=user)
        # writing the row waited for whoever was closing this session, and keeps it from being closed until this commits
        if session and not offline and not CashSession.objects.filter(id=session.id, status=CashSession.Status.OPEN).exists():
            raise DomainError(code="no_open_session", message="Open the cash drawer first")
        if p.method == "store" and not p.exchange:
            store_credit.record(inv.customer.current, -amount, pay, user)
        if card:
            gift_cards.spent(card, pay, user)
        # checkout: the sale's own date (offline: when it happened); a later collection: today
        ledger.post_payment(pay, inv, user, on=ledger.inv_date(inv) if at_checkout else None)
        created.append(pay)
    return created


# ---------- checkout ----------
def _plan_lines(data: CheckoutIn, branch, today, customer, offline=None, need_stock=True):
    """Price every line from the server's data. Returns planned lines: dicts with everything needed to write them."""
    from apps.inventory.models import Product, ProductUnit, StockLevel
    from apps.loyalty.models import CustomerPackage, PackagePlan
    from apps.features.services import goods
    from apps.inventory.services import pricing
    planned, pricer, used = [], None, {}   # used: sessions taken from each package by the lines before this one
    for i, ln in enumerate(data.lines):
        if not ln.product_id and (ln.qty < 1 or ln.qty > 50 or ln.qty != ln.qty.to_integral_value()):
            raise DomainError(code="qty_invalid", details={"position": i})
        if ln.staff_id and not StaffMember.objects.filter(id=ln.staff_id).exists():
            raise DomainError(code="staff_unknown", details={"position": i})
        disc = money(ln.discount or 0)
        if ln.gift_card is not None:
            resolve.require(branch.tenant_id, "gift_cards", branch_id=branch.id)
            if offline:
                raise DomainError(code="gift_card_offline")
            amount = money(ln.gift_card["amount"])
            if amount <= 0 or ln.qty != 1 or disc:
                raise DomainError(code="gift_card_amount", details={"position": i})
            planned.append(dict(kind="giftcard", name_ar="كارت هدية", name_en="Gift card", price=amount, ln=ln, disc=ZERO))
            continue
        if ln.product_id:
            p = Product.objects.select_related("base_unit").filter(id=ln.product_id, is_active=True, kind=Product.Kind.RETAIL).first()
            if p is None or p.type == Product.Type.VARIABLE:
                raise DomainError(code="product_unknown", details={"position": i})
            unit = None
            if ln.unit_id:
                unit = ProductUnit.objects.select_related("unit").filter(id=ln.unit_id, product=p, is_active=True, for_sale=True).first()
                if unit is None:
                    raise DomainError(code="unit_unknown", details={"position": i})
            pricer = pricer or pricing.Pricer(branch, customer, today)
            label = _label_price(ln, p, pricer, unit, offline)
            _check_qty(ln.qty, p, unit, i)
            quoted = pricer.price(p, ln.qty, unit)
            if quoted.amount is None and not p.open_price:
                raise DomainError(code="product_unknown", details={"position": i})
            if p.open_price:   # priced at the till: the cashier's price is the line's price
                if ln.unit_price is None or money(ln.unit_price) <= 0:
                    raise DomainError(code="price_required", details={"position": i})
                price = money(ln.unit_price)
            factor = unit.factor if unit else Decimal("1")
            base = (ln.qty * factor).quantize(Decimal("0.001"), ROUND_HALF_UP)
            if base <= 0:
                raise DomainError(code="qty_invalid", details={"position": i})
            needs = ([(p, base)] if p.stocked else
                     [(c.component, (c.qty * base).quantize(Decimal("0.001"), ROUND_HALF_UP)) for c in p.components.select_related("component")]
                     if p.type == Product.Type.BUNDLE else [])
            for item, need in needs if need_stock else ():
                lvl = StockLevel.objects.filter(branch=branch, product=item, warehouse=None).first()
                if lvl is None or lvl.available < need:
                    raise DomainError(code="stock_insufficient", details={"position": i, "product": item.name_ar, "available": str(lvl.available if lvl else 0)})
            price = price if p.open_price else _offline_price(offline, ln, quoted.amount, i)
            rule = {"rule": "open_price"} if p.open_price else quoted.rule if quoted.rule.get("rule") != "product_price" else {}
            changed = False
            if ln.fixed_price is not None:
                price, rule = ln.fixed_price, {"rule": "quotation" if data.quotation_id else "online_order"}
            elif ln.override_price is not None and not p.open_price:
                if money(ln.override_price) <= 0:
                    raise DomainError(code="price_required", details={"position": i})
                changed = money(ln.override_price) != price
                if changed:
                    price, rule, label = money(ln.override_price), {"rule": "override", "normal": str(price)}, None
            floor = pricing.base_unit_floor(p, factor)
            planned.append(dict(kind="product", product=p, name_ar=p.name_ar, name_en=p.name_en, price=price, ln=ln, disc=disc, needs=needs, floor=floor,
                                factor=factor, unit_name=unit.unit.name_ar if unit else "", label=label,
                                unit=unit, changed=changed, rule=rule))
            continue
        if ln.package_plan_id:
            plan = PackagePlan.objects.select_related("service__category").filter(id=ln.package_plan_id, is_active=True).first()
            if plan is None or plan.service.category.business_type != branch.business_type:
                raise DomainError(code="package_unknown", details={"position": i})
            if customer is None:
                raise DomainError(code="package_needs_customer")
            if ln.qty != 1:
                raise DomainError(code="qty_invalid", details={"position": i})
            planned.append(dict(kind="package", plan=plan, service=plan.service, name_ar=plan.name_ar, name_en=plan.name_en,
                                price=_offline_price(offline, ln, plan.price, i), ln=ln, disc=disc))
            continue
        svc = Service.objects.select_related("category").filter(id=ln.service_id, is_active=True).first()
        if svc is None:
            raise DomainError(code="service_unknown", details={"position": i})
        if svc.category.business_type != branch.business_type:
            raise DomainError(code="service_not_for_branch", details={"position": i})
        if ln.redeem_package_id:
            pkg = (CustomerPackage.objects.select_for_update().filter(id=ln.redeem_package_id, customer=customer, voided=False).first()
                   if customer else None)
            if pkg is None or pkg.service_id != svc.id:
                raise DomainError(code="package_unknown", details={"position": i})
            if pkg.expires_on < today:
                raise DomainError(code="package_expired", details={"position": i})
            left_now = pkg.sessions_left - used.get(pkg.id, 0)
            if left_now < ln.qty:
                raise DomainError(code="package_used_up", details={"position": i})
            # the session is valued at what the customer paid for it; the line itself costs nothing now.
            # The last session takes what is left of the package, so 10.000 / 3 releases 3.333 + 3.333 + 3.334
            # (several sessions at once: post_package_redemptions releases exactly what is left)
            value = pkg.session_value
            used[pkg.id] = used.get(pkg.id, 0) + ln.qty
            if left_now == ln.qty:
                left = money(pkg.sold_on_line.line_total - pkg.session_value * (pkg.sessions_total - left_now))
                if money(left / ln.qty) * ln.qty == left:
                    value = money(left / ln.qty)
            planned.append(dict(kind="service", service=svc, name_ar=svc.name_ar, name_en=svc.name_en, price=value,
                                ln=ln, disc=money(value * ln.qty), package=pkg))
            continue
        if svc.open_price:   # priced at the till: the cashier's price is the line's price
            if ln.unit_price is None or money(ln.unit_price) <= 0:
                raise DomainError(code="price_required", details={"position": i})
            planned.append(dict(kind="service", service=svc, name_ar=svc.name_ar, name_en=svc.name_en, price=money(ln.unit_price), ln=ln, disc=disc))
            continue
        price = price_on(svc, branch.id, today)
        if price is None and not (offline and ln.unit_price is not None):
            raise DomainError(code="service_has_no_price", details={"position": i, "service": svc.id})
        price = _offline_price(offline, ln, price, i)
        planned.append(dict(kind="service", service=svc, name_ar=svc.name_ar, name_en=svc.name_en, price=price, ln=ln, disc=disc))
    goods.mark(planned, branch, today, offline)
    for p in planned:
        p["gross"] = money(p["price"] * p["ln"].qty)
        if p.get("label"):      # the scale printed the total: the rounding of the weight is not the cashier's discount
            p["promo"] = max(p["gross"] - p["label"], ZERO)
        if p["disc"] < 0 or p["disc"] > p["gross"]:
            raise DomainError(code="discount_invalid")
    return planned


def _check_qty(qty, product, unit, position):
    """Whole pieces unless the unit it is sold in can be split (kilo, metre)."""
    decimals = unit.unit.decimals if unit else product.base_unit.decimals if product.base_unit_id else 0
    whole_only = Decimal("50") if product.base_unit_id is None else Decimal("99999")   # a plain salon product keeps its old limit
    if qty <= 0 or qty > whole_only or qty != qty.quantize(Decimal(1).scaleb(-decimals)):
        raise DomainError(code="qty_invalid", details={"position": position, "decimals": decimals})


def _label_price(ln, product, pricer, unit, offline=None):
    """A scale label that carries the price: the quantity follows from it. Read again here, never trusted from the screen."""
    if not ln.barcode or unit is not None or product.type != "weighted":
        return None
    from apps.inventory.services import barcodes
    hit = barcodes.scan(ln.barcode)
    if hit["product"].id != product.id or hit["price"] is None:
        return None
    unit_price = money(ln.unit_price) if offline and ln.unit_price is not None else pricer.price(product, Decimal("1")).amount
    if not unit_price:
        return None
    ln.qty = (hit["price"] / unit_price).quantize(Decimal("0.001"), ROUND_UP)
    return hit["price"]


def _offline_price(offline, ln, server_price, position):
    """Online: always the server's price. Offline: the customer paid the cached price — keep it, flag a difference."""
    if offline is None or ln.unit_price is None:
        return server_price
    charged = money(ln.unit_price)
    if server_price is None or money(server_price) != charged:
        offline.flags.append(f"price_changed:{position}")
    return charged


def _add_tax(planned, branch, on):
    """The tax inside each line, for a company registered for sales tax. Totals do not change."""
    taxer = sales_tax.taxer(branch.legal_entity_id, on)
    for p in planned:
        if taxer is None or p["kind"] == "giftcard":
            p["tax"] = {"tax_code": "", "tax_percent": ZERO, "tax": ZERO}
        elif p["kind"] == "package":
            raise DomainError(code="tax_package_unsupported")
        else:
            p["tax"] = taxer.of(p["total"], p["product"].tax_category if p.get("product") else "")
    return taxer


def _too_cheap(p) -> bool:
    """The cashier's own discount takes a product under its minimum price or over its largest discount."""
    if not p.get("product") or p["disc"] <= 0:
        return False
    limit = p["product"].max_discount_percent
    return (limit is not None and p["disc"] * 100 > limit * p["gross"]) or (p["floor"] is not None and p["gross"] - p["disc"] < money(p["floor"] * p["ln"].qty))


def _net(p):
    return p["gross"] - p["disc"] - p.get("promo", ZERO)


@dataclass
class Benefits:
    """What the cart got beyond the cashier's own discount."""
    coupon: object | None = None
    coupon_disc: Decimal = ZERO
    points: int = 0
    points_disc: Decimal = ZERO
    offers: list = field(default_factory=list)      # [{promotion, amount}]


def _coupon(code, customer, today, with_offers):
    """The coupon, locked so its uses cannot be passed by two tills together."""
    from apps.loyalty.models import Coupon
    coupon = Coupon.objects.select_for_update().filter(code__iexact=code, is_active=True).first()
    if coupon is None:
        raise DomainError(code="coupon_invalid")
    if refused := coupon_refusal(coupon, customer, today, with_offers):
        raise refused
    return coupon


def coupon_refusal(coupon, customer, today, with_offers) -> DomainError | None:
    """Why this customer cannot use this coupon today; None when they can. The customer app asks the same question."""
    from apps.loyalty.models import Coupon
    if not (coupon.valid_from <= today <= coupon.valid_to) or (coupon.kind == Coupon.Kind.PROMO and not with_offers):
        return DomainError(code="coupon_invalid")
    if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
        return DomainError(code="coupon_used_up")
    if (coupon.customer_id or coupon.per_customer) and customer is None:
        return DomainError(code="coupon_needs_customer")
    if coupon.customer_id and coupon.customer_id not in customer.all_ids:
        return DomainError(code="coupon_other_customer")
    if coupon.per_customer:
        used = (Invoice.objects.filter(coupon=coupon, customer_id__in=customer.all_ids).annotate(back=Coalesce(Sum("credit_notes__total"), ZERO, output_field=DecimalField()))
                .exclude(total__gt=0, back__gte=F("total")).count())
        if used >= coupon.per_customer:
            return DomainError(code="coupon_used_by_customer", details={"max": coupon.per_customer})
    return None


def _apply_promotions(planned, data, customer, today, *, lock=False, offline=None) -> Benefits:
    """Offers first, then the coupon, then points. Spread over the payable lines in proportion (never on package sessions or gift cards)."""
    from apps.core.money import allocate
    from apps.loyalty.models import Coupon
    from apps.loyalty.services import points as pts
    from apps.loyalty.services import promotions
    out = Benefits()
    coupon = _coupon(data.coupon_code.strip(), customer, today, offline is None) if data.coupon_code.strip() else None
    if offline is None:       # an offline receipt says which offers it gave
        goods = [promotions.Item(key=i, product=p["product"], qty=p["ln"].qty, factor=p["factor"], net=_net(p),
                                 room=None if p["floor"] is None else max(_net(p) - money(p["floor"] * p["ln"].qty), ZERO),
                                 special=p["rule"].get("rule") in {"price_list", "wholesale"})
                 for i, p in enumerate(planned) if p["kind"] == "product" and _net(p) > 0 and not p["changed"] and not p.get("no_offers") and p["ln"].fixed_price is None]
        if goods or (coupon is not None and coupon.kind == Coupon.Kind.PROMO):
            out.offers = promotions.Offers(data.branch, customer, coupon=coupon, lock=lock).apply(goods)
            for it in goods:
                planned[it.key]["promo"] = planned[it.key].get("promo", ZERO) + it.off
                planned[it.key]["offers"] = it.offers
    else:
        from apps.pos.services import offline_retail
        out.offers = offline_retail.take_offers(planned, offline, data.branch)
    payable = [p for p in planned if "package" not in p and p["kind"] != "giftcard" and not p.get("no_offers") and _net(p) > 0]
    base = money(sum((_net(p) for p in payable), ZERO))
    if coupon is not None:
        if base < coupon.min_total:
            raise DomainError(code="coupon_min_total", details={"min_total": str(coupon.min_total)})
        out.coupon = coupon
        if coupon.kind == Coupon.Kind.PROMO:
            if not any(o["promotion"].id == coupon.promotion_id for o in out.offers):
                raise DomainError(code="coupon_not_for_cart")
        else:
            out.coupon_disc = money(base * coupon.value / 100) if coupon.kind == Coupon.Kind.PERCENT else min(money(coupon.value), base)
    if data.redeem_points:
        if customer is None:
            raise DomainError(code="points_need_customer")
        out.points, out.points_disc = pts.redemption(customer, data.redeem_points, money(base - out.coupon_disc))
    extra = money(out.coupon_disc + out.points_disc)
    if extra > 0 and payable:
        weights = [_net(p) for p in payable]
        for p, share in zip(payable, allocate(extra, weights)):
            p["promo"] = p.get("promo", ZERO) + share
    return out


def _customer(pk) -> Customer | None:
    """A till may still hold the number of a duplicate that was joined to another customer."""
    c = Customer.objects.select_related("merged_into").filter(id=pk).first() if pk else None
    return c and c.current


def checkout(data: CheckoutIn, *, user, membership, offline: OfflineCtx | None = None) -> Invoice:
    from apps.inventory.services import layers, stock, tracked
    from apps.loyalty.models import CustomerPackage
    from apps.loyalty.services import points as pts, promotions
    from apps.staff.services import commissions
    if not data.lines and not data.quotation_id:
        raise DomainError(code="invoice_empty")
    branch = data.branch
    today = business_date(offline.at) if offline else business_date()
    if not offline and open_session_for(branch.id) is None:
        # no sale of any kind while the branch's shift is closed: every invoice belongs to a shift (and its report)
        raise DomainError(code="no_open_session", message="Open the shift before selling")
    customer = beneficiary = appointment = None
    if data.customer_id:
        customer = _customer(data.customer_id) or _raise("customer_unknown")
    if data.beneficiary_id:
        beneficiary = Beneficiary.objects.filter(id=data.beneficiary_id, customer=customer).first() or _raise("beneficiary_unknown")

    with transaction.atomic():
        if data.appointment_id:
            appointment = (Appointment.objects.select_for_update().filter(id=data.appointment_id, branch=branch).first()
                           or _raise("appointment_unknown"))
            if appointment.status == Appointment.Status.INVOICED:
                raise ConflictError(code="appointment_already_invoiced")
            # revenue is recognised at the invoice, so a booking is billed only once the service is under way or done
            # (accountant's review); money taken before the visit is a deposit (CUSTOMER_DEPOSITS), not revenue
            if appointment.status not in {Appointment.Status.COMPLETED, Appointment.Status.IN_SERVICE}:
                raise DomainError(code="appointment_not_billable", details={"status": appointment.status})
            customer = customer or appointment.customer
            beneficiary = beneficiary or appointment.beneficiary

        if data.redeem_points and customer is not None:
            # Serialise points redemption per customer: pts.redemption() reads an unlocked
            # SUM over the ledger, so two parallel checkouts could both pass the balance
            # check and together redeem more points than the customer holds. Locking the
            # customer row here makes the balance read + negative entry write atomic.
            Customer.objects.select_for_update().get(id=customer.id)
        promised = quotations.apply(data, today) if data.quotation_id else None    # locks it; its lines and prices replace the cart
        customer = customer or (promised.customer if promised else None)
        planned = _plan_lines(data, branch, today, customer, offline)
        age = max((p.get("min_age", 0) for p in planned), default=0)
        if age and not data.age_checked:
            raise DomainError(code="age_check_needed", details={"age": age})
        # the cashier's own discount limit applies to manual discounts only (not coupons, points or packages)
        max_pct = max((p["disc"] * 100 / p["gross"] for p in planned if "package" not in p and p["gross"] > 0), default=ZERO)
        approved_by = promised.approved_by if promised else None
        by = data.approver or (membership if membership.has_perm("pos.discount.override") else None)   # who may allow more than the limit
        approver = by.user if data.approver else user
        if promised is None and any(p.get("changed") for p in planned):
            if by is None:
                raise DomainError(code="price_override_forbidden")
            approved_by = approver
        if promised is None and max_pct > membership.discount_limit_percent:
            if offline is not None and by is None:
                offline.flags.append("discount_over_limit")
            elif by is None:
                raise DomainError(code="discount_over_limit", details={"limit": str(membership.discount_limit_percent)})
            approved_by = approver
        if promised is None and any(_too_cheap(p) for p in planned):    # the product's own floor: same approval as passing the cashier's limit
            if offline is not None and by is None:
                offline.flags.append("price_below_minimum")
            elif by is None:
                raise DomainError(code="price_below_minimum")
            approved_by = approver
        got = _apply_promotions(planned, data, customer, today, lock=True, offline=offline)
        coupon, points = got.coupon, got.points
        for p in planned:
            p["disc"] = money(p["disc"] + p.get("promo", ZERO))
            p["total"] = money(p["gross"] - p["disc"])
        subtotal = money(sum((p["gross"] for p in planned), ZERO))
        discount_total = money(sum((p["disc"] for p in planned), ZERO))
        total = money(subtotal - discount_total)
        tip = money(data.tip or 0)
        if tip < 0:
            raise DomainError(code="tip_invalid")
        if tip > 0 and not data.tip_staff_id:
            raise DomainError(code="tip_needs_staff")

        if data.expected_total is not None and money(data.expected_total) != total:
            raise ConflictError(code="price_changed", message="Prices changed; review the cart", details={"total": str(total)})
        paying = money(sum((p.settled for p in data.payments), ZERO))
        from apps.payments.services import deposits
        deposit_op = deposits.paid_deposit(appointment)
        deposit = min(deposit_op.amount, total + tip) if deposit_op else ZERO   # paid online at booking, applied first
        if paying + deposit > total + tip:
            raise DomainError(code="overpayment", details={"total": str(total + tip), "paying": str(paying), "deposit": str(deposit)})
        paying = money(paying + deposit)
        is_credit = paying < total + tip
        rounding.check(data.payments, closes=not is_credit, offline=offline)
        if is_credit:
            if not membership.has_perm("pos.credit_sale") and not data.with_driver:
                raise DomainError(code="credit_sale_forbidden")
            if customer is None:
                raise DomainError(code="credit_sale_needs_customer")
            if tip > 0:
                raise DomainError(code="tip_needs_full_payment")
            if not data.with_driver:
                receivables.check_limit(customer, money(total + tip - paying), branch)
        if any(p["kind"] == "giftcard" for p in planned):
            if is_credit:
                raise DomainError(code="gift_card_needs_payment")
            if any(p.method == "gift" and money(p.amount) > 0 for p in data.payments):
                raise DomainError(code="gift_card_by_gift_card")

        taxed = _add_tax(planned, branch, accounting_date(offline.at if offline else timezone.now()))
        seq = next_number(branch.tenant_id, f"invoice:{branch.legal_entity_id}:{today.year}")
        inv = Invoice.objects.create(
            legal_entity_id=branch.legal_entity_id, branch=branch, number=f"INV-{today.year}-{seq:06d}",
            customer=customer, beneficiary=beneficiary, appointment=appointment,
            cash_session=session_at(branch.id, offline.at, offline.register_id) if offline else open_session_for(branch.id),
            offline_ref=offline.ref if offline else "", offline_at=offline.at if offline else None,
            subtotal=subtotal, discount_total=discount_total, total=total, is_credit=is_credit, business_date=today,
            tax_total=sum((p["tax"]["tax"] for p in planned), ZERO), tax_number=taxed.number if taxed else "",
            issued_by=user, discount_approved_by=approved_by, coupon=coupon, points_redeemed=points, tip=tip,
            tip_staff_id=data.tip_staff_id if tip > 0 else None, note=data.note.strip())
        if promised:
            quotations.sold(promised, inv)
        lines, cost_out, held = [], ZERO, layers.Held()
        goods = {item.id for p in planned for item, _ in p.get("needs", ())}
        stock.lock_levels(goods, (branch.id, None))
        if goods and layers.used(branch.legal_entity):
            held.read(branch_id=branch.id, warehouse=None, product_id__in=goods)
        for p in planned:
            ln = p["ln"]
            cost, parts, pieces, own = ZERO, [], [], {"batches": [], "serials": []}
            for item, need in p.get("needs", ()):
                move = stock.issue(branch_id=branch.id, product_id=item.id, qty=need, source=("pos.invoice", inv.id), user=user, held=held,
                                   serials=tracked.of_product(ln.serials, item) if item.track_serial else None)
                cost_out -= move.value
                cost, track = move.unit_cost, tracked.snapshot(move, item, today)
                pieces += [(x, item) for x in move.took_serials]
                if item.id != p["product"].id:
                    parts.append({"product_id": item.id, "name_ar": item.name_ar, "qty": str(need), "unit_cost": str(move.unit_cost),
                                  **{k: v for k, v in track.items() if v}})
                else:
                    own = track
            if parts:
                base = (ln.qty * p["factor"]).quantize(Decimal("0.001"), ROUND_HALF_UP)
                cost = unit_cost(sum((Decimal(x["qty"]) * Decimal(x["unit_cost"]) for x in parts), ZERO) / base)
            line = InvoiceLine.objects.create(
                invoice=inv, kind=p["kind"], service=p.get("service") if p["kind"] != "product" else None,
                product=p.get("product"), package_plan=p.get("plan"), redeemed_package=p.get("package"),
                staff_id=ln.staff_id, name_ar=p["name_ar"], name_en=p["name_en"], qty=ln.qty, unit_price=p["price"],
                discount=p["disc"], line_total=p["total"], unit_cost=cost, unit_name=p.get("unit_name", ""), unit_factor=p.get("factor", 1),
                price_rule=p.get("rule", {}), promotions=p.get("offers", []), components=parts, **p["tax"], **own)
            tracked.sold(pieces, line, today)
            if p["kind"] == "giftcard":
                gift_cards.issue(line, ln.gift_card, customer=customer, user=user)
            if p["kind"] == "package":
                plan = p["plan"]
                CustomerPackage.objects.create(customer=customer, plan=plan, service=plan.service, sold_on_line=line,
                                               sessions_total=plan.sessions, sessions_left=plan.sessions,
                                               session_value=money(line.line_total / plan.sessions),
                                               expires_on=today + __import__("datetime").timedelta(days=plan.validity_days))
            if "package" in p:
                CustomerPackage.objects.filter(id=p["package"].id).update(sessions_left=F("sessions_left") - int(ln.qty))
            lines.append(line)
        held.write()
        ledger.post_invoice(inv, lines, user)
        if age:       # who confirmed and when; never the ID number itself
            audit("pos.age_checked", tenant_id=inv.tenant_id, actor=user, obj=inv, data={"age": age})
        ledger.post_cogs(inv, cost_out, user)
        ledger.post_package_redemptions(inv, lines, user)
        if tip > 0:
            ledger.post_tip(inv, user)
        commissions.accrue(inv, lines, user)
        if coupon is not None:
            from apps.loyalty.models import Coupon
            Coupon.objects.filter(id=coupon.id).update(used_count=coupon.used_count + 1)
        promotions.record(inv, got.offers)
        if points:
            pts.record(customer, -points, "redeem", invoice=inv)
        _take_payments(inv, data.payments, user, branch.id, offline, at_checkout=True)
        if deposit > 0:
            dep_pay = Payment.objects.create(branch_id=inv.branch_id, invoice=inv, direction="in", method=Payment.Method.DEPOSIT,
                                             amount=deposit, reference=deposit_op.reference, business_date=inv.business_date, received_by=user)
            ledger.post_payment(dep_pay, inv, user, on=ledger.inv_date(inv))   # Dr CUSTOMER_DEPOSITS / Cr AR
            Appointment.objects.filter(id=appointment.id).update(deposit_status="applied")
            if deposit < deposit_op.amount:            # bill came to less than the deposit: the rest goes back
                rest = money(deposit_op.amount - deposit)
                deposits.refund_rest(deposit_op.id, inv.tenant_id, rest)   # outbox: runs after this commits
        if not is_credit and customer is not None:
            pts.earn(customer, inv)
        if not is_credit and customer is not None:
            from apps.loyalty.services import engine as rewards
            rewards.earn_for_invoice(inv, user=user)   # new Rewards module; no-op/isolated when off or unconfigured
        if appointment is not None:
            Appointment.objects.filter(id=appointment.id).update(status=Appointment.Status.INVOICED, updated_at=timezone.now())
        audit("pos.invoice.issued", tenant_id=inv.tenant_id, actor=user, obj=inv,
              data={"number": inv.number, "total": str(total), "paid": str(paying), "credit": is_credit, "tip": str(tip),
                    "coupon": coupon.code if coupon else "", "points": points,
                    **({"offers": [{"id": o["promotion"].id, "amount": str(o["amount"])} for o in got.offers]} if got.offers else {})})
        from apps.notifications import auto
        auto.invoice_issued(inv)
    return inv


def collect(inv: Invoice, payments: list[PaymentIn], *, user, branch_id=None, recover=False, rounding_checked=False) -> list[Payment]:
    """branch_id: where the money is taken, when it is not the invoice's own branch. recover: it may also pay what was written off.
    rounding_checked: the cash was rounded once over several invoices (receivables.pay_account)."""
    from apps.loyalty.services import points as pts
    with transaction.atomic():
        inv = Invoice.objects.select_for_update().get(id=inv.id)
        state = invoice_state(inv)
        paying = money(sum((p.settled for p in payments), ZERO))
        if paying <= 0:
            raise DomainError(code="payment_empty")
        if paying > state["balance"] + (state["written_off"] if recover else ZERO):
            raise DomainError(code="overpayment", details={"balance": str(state["balance"])})
        if not rounding_checked:
            rounding.check(payments, closes=paying in {state["balance"], money(state["balance"] + state["written_off"])})
        created = _take_payments(inv, payments, user, branch_id or inv.branch_id)
        bad_debts.recovered(inv, created, state["balance"], user=user)
        if inv.customer_id and fully_paid(inv):
            pts.earn(inv.customer.current, inv)  # credit invoices earn points once fully paid
            from apps.loyalty.services import engine as rewards
            rewards.earn_for_invoice(inv, user=user)
        audit("pos.invoice.collected", tenant_id=inv.tenant_id, actor=user, obj=inv, data={"amount": str(paying)})
    return created


def credit_note(inv: Invoice, *, lines: list[tuple], reason: str, refund: PaymentIn | None, user, approved_by=None) -> CreditNote:
    """Return part or all of an invoice. lines: (invoice_line_id, amount[, restock_qty[, serials]]).
    Products may go back to stock at their original cost; commissions and earned points are reversed in proportion;
    a sold package can be returned only while unused."""
    from apps.inventory.services import stock, tracked
    from apps.loyalty.models import CustomerPackage
    from apps.loyalty.services import points as pts, promotions
    from apps.staff.services import commissions
    if not reason.strip():
        raise DomainError(code="reason_required")
    with transaction.atomic():
        inv = Invoice.objects.select_for_update().get(id=inv.id)
        offers = promotions.lock_for_return(inv)
        inv_lines = {ln.id: ln for ln in inv.lines.all()}
        total, planned = ZERO, []
        if len({x[0] for x in lines}) != len(lines):      # every check below reads what is saved, so a line may come once
            raise DomainError(code="return_line_twice")
        for item in lines:
            line_id, amount = item[0], money(item[1])
            restock = Decimal(str(item[2])) if len(item) > 2 and item[2] else Decimal("0")
            ln = inv_lines.get(line_id) or _raise("invoice_line_unknown")
            already = ln.credit_lines.aggregate(s=Sum("amount"))["s"] or ZERO
            if amount <= 0 or amount > ln.line_total - already:
                raise DomainError(code="return_exceeds_line", details={"line": line_id, "max": str(ln.line_total - already)})
            if restock and (ln.kind != "product" or restock > ln.qty - (ln.credit_lines.aggregate(s=Sum("restock_qty"))["s"] or 0)):
                raise DomainError(code="restock_invalid", details={"line": line_id})
            if ln.kind == "package":
                pkg = CustomerPackage.objects.select_for_update().get(sold_on_line=ln)
                if pkg.sessions_left != pkg.sessions_total or amount != ln.line_total:
                    raise DomainError(code="package_already_used", message="A package can be returned in full only before any use")
            if ln.kind == "giftcard" and amount != ln.line_total:
                raise DomainError(code="gift_card_used")
            planned.append((ln, amount, restock, item[3] if len(item) > 3 else None))
            total += amount
        if not planned:
            raise DomainError(code="return_empty")
        today = business_date()
        seq = next_number(inv.tenant_id, f"credit_note:{inv.legal_entity_id}:{today.year}")
        cn = CreditNote.objects.create(invoice=inv, number=f"CN-{today.year}-{seq:06d}", reason=reason.strip(),
                                       total=money(total), business_date=today, issued_by=user, approved_by=approved_by, cash_session=_shift_of(inv.branch_id))
        cn_lines, came_back = [], ZERO
        stock.lock_levels(_goods_of(ln for ln, _, restock, _ in planned if restock), (inv.branch_id, None))
        for ln, amount, restock, serials in planned:
            before = ln.credit_lines.aggregate(s=Sum("restock_qty"))["s"] or ZERO
            paid_back = ln.credit_lines.aggregate(s=Sum("amount"))["s"] or ZERO
            cn_lines.append(CreditNoteLine.objects.create(credit_note=cn, invoice_line=ln, amount=amount, tax=sales_tax.of_return(ln, paid_back, amount), restock_qty=restock))
            back = ([(x["product_id"], Decimal(x["qty"]) / ln.qty, Decimal(x["unit_cost"]), x) for x in ln.components] if ln.components
                    else [(ln.product_id, ln.unit_factor, ln.unit_cost, {"batches": ln.batches, "serials": ln.serials})]
                    if ln.kind == "product" and ln.product.stocked else [])
            for product_id, per_unit, unit, track in back if restock else ():
                qty = (restock * per_unit).quantize(Decimal("0.001"), ROUND_HALF_UP)
                came_back += stock.take_back(invoice=inv, product_id=product_id, qty=qty, unit_cost=unit, source=("pos.credit_note", cn.id), user=user, reason=reason,
                              batches=tracked.batches_back(track.get("batches"), before * per_unit, qty),
                              serials=tracked.serials_back(track.get("serials"), ln, qty, serials)).value
            if ln.kind == "package":
                CustomerPackage.objects.filter(sold_on_line=ln).update(voided=True, sessions_left=0)
            if ln.kind == "giftcard":
                gift_cards.give_back(ln, user)
        ledger.post_credit_note(cn, inv, cn_lines, user, came_back)
        state = invoice_state(inv)
        if state["balance"] < 0 and state["written_off"] > 0:      # the return first undoes what the customer never paid; only the rest is theirs
            bad_debts.put_back(inv, min(-state["balance"], state["written_off"]), "returned", user=user, credit_note=cn)
        commissions.reverse(cn, cn_lines, user)
        credited = inv.credit_notes.aggregate(s=Sum("total"))["s"] or ZERO
        promotions.reverse_for_return(inv, cn, credited, offers)
        if inv.coupon_id and credited >= inv.total and resolve.has(inv.tenant_id, "promotions"):    # all of it came back: the coupon can be used again
            from apps.loyalty.models import Coupon
            Coupon.objects.filter(id=inv.coupon_id, used_count__gt=0).update(used_count=F("used_count") - 1)
        if inv.customer_id:
            pts.reverse_for_return(inv, cn, credited)
            from apps.loyalty.services import engine as rewards
            rewards.reverse_for_return(inv, cn, user=user)
        if refund is not None and money(refund.amount) > 0:
            owed_back = owed_to_customer(inv)
            amount = money(refund.amount)
            if amount > owed_back:
                raise DomainError(code="refund_exceeds_paid", details={"max": str(max(owed_back, ZERO))})
            if refund.method not in {"cash", "store", "gift"}:   # the salon's rule: money is given back in cash only (from the open drawer)
                raise DomainError(code="refund_cash_only")
            _give_back(inv, cn, refund.method, amount, user=user, branch_id=inv.branch_id, reference=refund.reference.strip())
        audit("pos.credit_note.issued", tenant_id=inv.tenant_id, actor=user, obj=cn, reason=reason,
              data={"invoice": inv.number, "total": str(cn.total), "refund": str(refund.amount) if refund else "0"})
    return cn


def owed_to_customer(inv: Invoice) -> Decimal:
    """What returns left with the salon and nobody has given back yet. Money already on its way back online is not free to give again."""
    from apps.payments.models import OnlineRefund
    on_its_way = OnlineRefund.objects.filter(online_payment__invoice=inv, status__in=["requested", "pending"]).aggregate(s=Sum("amount"))["s"] or ZERO
    return money(-invoice_state(inv)["balance"] - on_its_way)


def give_back(inv: Invoice, *, method: str, amount, user) -> CreditNote:
    """Give the customer what an earlier return left owed, for example a refund nobody wrote down. Cash leaves the drawer that is open now."""
    amount = money(amount)
    if amount <= 0:
        raise DomainError(code="payment_empty")
    with transaction.atomic():
        inv = Invoice.objects.select_for_update().get(id=inv.id)
        cn, owed = inv.credit_notes.order_by("-id").first(), owed_to_customer(inv)
        if cn is None or amount > owed:
            raise DomainError(code="refund_more_than_owed", details={"owed": str(max(owed, ZERO))})
        _give_back(inv, cn, method, amount, user=user, branch_id=inv.branch_id)
        audit("pos.credit_note.refunded", tenant_id=inv.tenant_id, actor=user, obj=cn,
              data={"invoice": inv.number, "method": method, "refund": str(amount)})
    return cn


def _goods_of(lines) -> set[int]:
    return {pid for ln in lines for pid in ([x["product_id"] for x in ln.components] or ([ln.product_id] if ln.product_id else []))}


def _give_back(inv, cn, method, amount, *, user, branch_id, reference="") -> None:
    """Money back for a return. What a gift card paid goes back to that card, never out of the drawer: at most what was paid
    in other ways goes back in cash or as store credit, and the rest returns to the card by itself."""
    sums = {d: inv.payments.filter(direction=d).exclude(method="gift").aggregate(s=Sum(rounding.SETTLED))["s"] or ZERO for d in ("in", "out")}
    cards = gift_cards.paid_with(inv) if inv.payments.filter(method="gift").exists() else []
    other = amount if not cards else ZERO if method == "gift" else min(amount, max(money(sums["in"] - sums["out"]), ZERO))
    if method == "gift" and not cards:
        raise DomainError(code="refund_no_gift_card")

    def out(how, value, ref, session=None, due=None):
        pay = Payment.objects.create(branch_id=branch_id, invoice=inv, credit_note=cn, direction="out", method=how, amount=value, reference=ref,
                                     rounding=ZERO if due is None else money(value - due),
                                     cash_session=session, business_date=business_date(), received_by=user)
        ledger.post_payment(pay, inv, user)
        return pay
    if other > 0 and method == "store":
        store_credit.check(inv.customer and inv.customer.current, inv.legal_entity_id, ZERO)
        store_credit.record(inv.customer.current, other, out("store", other, reference or cn.number), user)
    elif other > 0:
        out("cash", rounding.cash_back(inv, other), reference, open_session_for(branch_id) or _raise("no_open_session"), due=other)
    rest = money(amount - other)
    for card, left in cards:
        part = min(left, rest)
        if part > 0:
            gift_cards.refund(card, out("gift", part, f"****{card.last4}"), user)
            rest = money(rest - part)
    if rest > 0:
        raise DomainError(code="refund_exceeds_paid", details={"max": str(money(amount - rest))})


def _shift_of(branch_id):
    try:
        return open_session_for(branch_id)
    except DomainError:      # several drawers open and none chosen (a return without cash from the office)
        return None


def exchange(inv: Invoice, *, returns: list[tuple], data: CheckoutIn, reason: str, leftover: str, user, membership, approved_by=None) -> Invoice:
    """Goods back and other goods out, all or nothing. What was paid for the returned goods pays for the new ones; what is
    left goes back in cash or to the customer's store credit. A return and an invoice are both issued.
    What a gift card paid for goes back to the card and pays from it again, so the new invoice knows it: it can never turn into cash."""
    if data.branch.legal_entity_id != inv.legal_entity_id:
        raise DomainError(code="exchange_other_entity")
    if open_session_for(data.branch.id) is None:
        raise DomainError(code="no_open_session")
    with transaction.atomic():
        _lock_exchange(inv, returns, data)
        cn = credit_note(inv, lines=returns, reason=reason, refund=None, user=user, approved_by=approved_by)
        owed = max(owed_to_customer(inv), ZERO)
        new_total = money(quote(data)["total"])
        used = min(owed, new_total)
        rest = money(owed - used)

        for card, left in gift_cards.paid_with(inv) if inv.payments.filter(method="gift").exists() else ():
            part = min(left, used)
            if part > 0:
                back = Payment.objects.create(branch_id=data.branch.id, invoice=inv, credit_note=cn, direction="out", method="gift", amount=part,
                                              reference=f"****{card.last4}", business_date=business_date(), received_by=user)
                ledger.post_payment(back, inv, user)
                data.payments = [*data.payments, PaymentIn("gift", part, exchange=True, card=gift_cards.refund(card, back, user))]
                used = money(used - part)
        if used > 0:
            pay = Payment.objects.create(branch_id=data.branch.id, invoice=inv, credit_note=cn, direction="out", method="store", amount=used,
                                         reference=cn.number, business_date=business_date(), received_by=user)
            ledger.post_payment(pay, inv, user)
            data.payments = [*data.payments, PaymentIn("store", used, cn.number, exchange=True)]
        if rest > 0:
            _give_back(inv, cn, "store" if leftover == "store" else "cash", rest, user=user, branch_id=data.branch.id)
        new = checkout(data, user=user, membership=membership)
        audit("pos.exchange", tenant_id=inv.tenant_id, actor=user, obj=new, reason=reason,
              data={"from": inv.number, "credit_note": cn.number, "to": new.number, "used": str(min(owed, new_total)), "rest": str(rest), "rest_as": leftover if rest else ""})
    return new


def _lock_exchange(inv, returns, data) -> None:
    """An exchange posts the return and then sells. What the sale will lock is locked here first, in the order a sale uses."""
    from apps.inventory.models import Product
    from apps.inventory.services import stock
    from apps.loyalty.services import promotions
    inv = Invoice.objects.select_for_update().get(id=inv.id)
    promotions.lock_for_return(inv)
    year = business_date().year
    lock_number(inv.tenant_id, f"credit_note:{inv.legal_entity_id}:{year}")
    lock_number(inv.tenant_id, f"invoice:{inv.legal_entity_id}:{year}")
    sold = [ln.product_id for ln in data.lines if ln.product_id]
    parts = Product.objects.filter(id__in=sold, type=Product.Type.BUNDLE).values_list("components__component_id", flat=True)
    stock.lock_levels({*_goods_of(inv.lines.filter(id__in=[r[0] for r in returns])), *sold, *(x for x in parts if x)}, (inv.branch_id, None), (data.branch.id, None))


def _raise(code):
    raise DomainError(code=code)


def quote(data: CheckoutIn, need_stock=True) -> dict:
    """The exact totals checkout would charge (coupons, points, package sessions), without writing anything."""
    customer = _customer(data.customer_id)
    with transaction.atomic():
        promised = quotations.apply(data, business_date()) if data.quotation_id else None
        customer = customer or (promised.customer if promised else None)
        planned = _plan_lines(data, data.branch, business_date(), customer, need_stock=need_stock)
        got = _apply_promotions(planned, data, customer, business_date())
        for p in planned:
            p["low"] = promised is None and (_too_cheap(p) or p.get("changed", False))
            p["disc"] = money(p["disc"] + p.get("promo", ZERO))
        for p in planned:
            p["total"] = money(p["gross"] - p["disc"])
        taxed = _add_tax(planned, data.branch, accounting_date())
        subtotal = money(sum((p["gross"] for p in planned), ZERO))
        discount = money(sum((p["disc"] for p in planned), ZERO))
        transaction.set_rollback(True)  # quote only: release the coupon/package row locks, write nothing
    from apps.payments.services import deposits
    appt = Appointment.objects.filter(id=data.appointment_id).first() if data.appointment_id else None
    dep = deposits.paid_deposit(appt)
    return {"tax_total": str(sum((p["tax"]["tax"] for p in planned), ZERO)) if taxed else None, "subtotal": str(subtotal), "discount_total": str(discount), "total": str(money(subtotal - discount)),
            "deposit": str(min(dep.amount, money(subtotal - discount))) if dep else "0.000",
            "coupon_discount": str(got.coupon_disc), "points": got.points, "points_discount": str(got.points_disc),
            "offers": [{"id": o["promotion"].id, "name_ar": o["promotion"].name_ar, "name_en": o["promotion"].name_en, "amount": str(o["amount"])} for o in got.offers],
            "age_check": max((p.get("min_age", 0) for p in planned), default=0),
            "lines": [{"total": str(money(p["gross"] - p["disc"])), "unit_price": str(p["price"]), "qty": qty_text(p["ln"].qty),
                       "rule": p.get("rule", {}), "offers": p.get("offers", []), "needs_approval": p["low"]} for p in planned]}
