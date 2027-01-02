"""What a visitor wants, priced from the shop's own data. The cart lives in the visitor's cookie as product numbers and quantities; nothing in it is believed."""
import re
from dataclasses import dataclass
from decimal import Decimal

from apps.core.dates import business_date
from apps.core.errors import DomainError
from apps.core.money import money, qty_text
from apps.inventory.models import Product, StockLevel
from apps.pos.services import sales
from apps.storefront.services import visit

ZERO = Decimal("0")
MOST_LINES, COOKIE = 40, "cart"
QTY = re.compile(r"\d{1,5}(\.\d{1,3})?")


def quantity(text) -> Decimal:
    """0 for anything that is not one."""
    text = str(text or "").strip()
    return Decimal(text) if QTY.fullmatch(text) else ZERO


def read(text: str) -> dict[int, Decimal]:
    out = {}
    for part in (text or "")[:2000].split("_")[:MOST_LINES]:
        pid, _, qty = part.partition("-")
        if re.fullmatch(r"[1-9]\d{0,14}", pid) and quantity(qty) > 0:
            out[int(pid)] = quantity(qty)
    return out


def write(wanted: dict[int, Decimal]) -> str:
    return "_".join(f"{pid}-{qty_text(qty)}" for pid, qty in list(wanted.items())[:MOST_LINES] if qty > 0)


@dataclass
class Row:
    product_id: int
    qty: Decimal
    product: Product | None = None
    price: Decimal = ZERO
    total: Decimal = ZERO
    needs: tuple = ()        # (product, how many) taken from the shelf; a set is its parts
    problem: str = ""        # gone, ask, qty, min or stock
    least: Decimal = ZERO    # with min: how many it takes, all sizes of the model together


def plan(branch, pid: int, qty: Decimal, customer=None) -> dict:
    """This quantity as the till would price it, and what it takes from the shelf."""
    one = sales.CheckoutIn(branch=branch, lines=[sales.LineIn(product_id=pid, qty=qty)])
    [x] = sales._plan_lines(one, branch, business_date(), customer, need_stock=False)
    return {"price": x["price"], "total": x["gross"], "needs": tuple((p, n) for p, n in x["needs"] if p.stocked)}


def _untold(shop, p: Product, customer) -> bool:
    """Its price is not for this visitor: a price request is the way (visit.Goods._price says the same on the shop's pages)."""
    x = visit.listing(p)
    return p.open_price or bool(x and x.on_request) or shop.hide_prices and customer is None


def price(shop, wanted: dict[int, Decimal], customer=None) -> list[Row]:
    """The till's own prices for these quantities, and what cannot be had. The caller holds the stock's locks when it is about to promise.
    customer: known by a trade link, and so given their own prices."""
    may, rows, together = visit.orderable(wanted), [], {}
    for pid, qty in wanted.items():
        row = Row(pid, qty, may.get(pid))
        rows.append(row)
        if row.product is None:
            row.problem = "gone"
            continue
        if _untold(shop, row.product, customer):
            row.problem = "ask"
            continue
        model = row.product.parent_id or row.product.id
        together[model] = together.get(model, ZERO) + qty
        try:
            x = plan(shop.branch, pid, qty, customer)
        except DomainError as exc:
            row.problem = "qty" if exc.code == "qty_invalid" else "gone"
            continue
        row.price, row.total, row.needs = x["price"], x["total"], x["needs"]
        if row.total <= 0:
            row.problem = "gone"
    for row in rows:
        x = visit.listing(row.product) if row.product and not row.problem else None
        if x and x.min_qty and together[row.product.parent_id or row.product.id] < x.min_qty:
            row.problem, row.least = "min", x.min_qty
    # one shelf for the whole cart: a set and one of its parts may want the same pieces
    shelf = {lv.product_id: lv.available for lv in StockLevel.objects.filter(branch=shop.branch, warehouse=None, product_id__in={p.id for r in rows for p, _ in r.needs})}
    for row in rows:
        if row.problem:
            continue
        want = {}
        for p, n in row.needs:
            want[p.id] = want.get(p.id, ZERO) + n
        if any(shelf.get(i, ZERO) - shop.keep_back < n for i, n in want.items()):
            row.problem = "stock"
            continue
        for i, n in want.items():
            shelf[i] -= n
    return rows


def total(rows) -> Decimal:
    return money(sum((r.total for r in rows if not r.problem), ZERO))
