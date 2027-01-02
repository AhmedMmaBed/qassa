"""Reports as data: each one is a function that returns columns, rows and totals. One endpoint shows, sorts, pages and exports them all.
A report never writes. Money and quantities stay Decimal until the last step."""
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property

from django.db.models import Q

from apps.core.money import money, qty_text

ZERO = Decimal("0")
SALES, STOCK, FINANCE, BUYING = "sales", "stock", "finance", "buying"
COST = "report.view.cost_profit"
BUY = ("inventory.order", "inventory.order.approve", COST)


@dataclass(frozen=True)
class Col:
    key: str
    type: str      # text | name (Arabic, English) | date | time | int | qty | money | percent
    ar: str
    en: str
    cost: bool = False      # only for members who may see cost and profit


@dataclass
class Ctx:
    d_from: date
    d_to: date
    branch_ids: list[int] | None = None           # None = every branch
    places: set[int] | None = None                # stock places the member is limited to (0 = shop floor)
    place: int | None = None                      # the one asked for
    product_id: int | None = None
    category_id: int | None = None
    brand_id: int | None = None
    supplier_id: int | None = None
    days: int = 30                                # how far ahead expiry looks
    cost: bool = False

    @property
    def length(self) -> int:
        return (self.d_to - self.d_from).days + 1

    def before(self, how: str) -> "Ctx":
        """The period to compare with: as many days just before it, or the same days a year earlier."""
        if how == "year":
            return replace(self, d_from=_year_ago(self.d_from), d_to=_year_ago(self.d_to))
        return replace(self, d_from=self.d_from - timedelta(days=self.length), d_to=self.d_from - timedelta(days=1))

    @cached_property
    def categories(self) -> list[int] | None:
        """The category asked for and everything under it."""
        if self.category_id is None:
            return None
        from apps.inventory.models import ProductCategory
        children = {}
        for pk, parent in ProductCategory.objects.values_list("id", "parent_id"):
            children.setdefault(parent, []).append(pk)
        out, todo = [], [self.category_id]
        while todo:
            c = todo.pop()
            if c not in out:
                out.append(c)
                todo += children.get(c, [])
        return out

    def goods(self, prefix: str = "product") -> Q:
        """The product, category and brand asked for. A product with variants stands for all of them."""
        q, p = Q(), f"{prefix}__" if prefix else ""
        if self.product_id:
            q &= Q(**{f"{p}id": self.product_id}) | Q(**{f"{p}parent_id": self.product_id})
        if self.categories is not None:
            q &= Q(**{f"{p}category_id__in": self.categories})
        if self.brand_id:
            q &= Q(**{f"{p}brand_id": self.brand_id})
        return q

    @property
    def any_goods(self) -> bool:
        return bool(self.product_id or self.category_id or self.brand_id)

    def branch(self, name: str = "branch") -> Q:
        return Q() if self.branch_ids is None else Q(**{f"{name}__in": self.branch_ids})

    def at(self, prefix: str = "") -> Q:
        """Branch and place of a stock row."""
        q, w = self.branch(f"{prefix}branch"), f"{prefix}warehouse"
        for allowed in (self.places, None if self.place is None else {self.place}):
            if allowed is not None:
                q &= Q(**{f"{w}__in": allowed - {0}}) | (Q(**{f"{w}__isnull": True}) if 0 in allowed else Q(pk__in=[]))
        return q


def _year_ago(d: date) -> date:
    return d.replace(year=d.year - 1, day=28) if (d.month, d.day) == (2, 29) else d.replace(year=d.year - 1)


class Pages:
    """Rows read from the database a page at a time, newest first: movements and serial numbers can be very many."""
    def __init__(self, qs, row):
        self.qs, self.row = qs, row

    def __len__(self):
        return self.qs.count()

    def __getitem__(self, s):
        return [self.row(x) for x in self.qs[s]]


@dataclass
class Table:
    cols: list[Col]
    rows: "list[dict] | Pages"
    totals: dict = field(default_factory=dict)      # one value per column, and figures with a label of their own in `facts`
    facts: list[tuple[Col, object]] = field(default_factory=list)


@dataclass(frozen=True)
class Report:
    code: str
    group: str
    ar: str
    en: str
    fn: object
    perms: tuple[str, ...]          # any one of them
    filters: tuple[str, ...] = ()   # period, compare, branch, place, product, category, brand, supplier, days
    feature: str = ""               # a feature it reads, besides retail_reports
    whole_company: bool = False     # only for members of every branch
    note_ar: str = ""
    note_en: str = ""
    fifo_note: tuple[str, str] | None = None      # read instead of the note when a company of the tenant costs first in, first out


REPORTS: dict[str, Report] = {}


def report(code, group, ar, en, *, perms, filters=(), feature="", whole_company=False, note=("", ""), fifo_note=None):
    def add(fn):
        assert code not in REPORTS
        REPORTS[code] = Report(code, group, ar, en, fn, perms if isinstance(perms, tuple) else (perms,), tuple(filters), feature, whole_company, *note, fifo_note)
        return fn
    return add


def among(ids, field: str = "id") -> Q:
    """Narrow a query to these ids. Past a few thousand, sending them all costs more than reading the rows: the caller keeps only the ids it knows."""
    return Q(**{f"{field}__in": ids}) if len(ids) <= 3000 else Q()


def percent(part, whole) -> Decimal | None:
    return None if not whole else (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.1"))


def change(now, then) -> Decimal | None:
    """Growth against a positive figure; from nothing or less, a percentage would say nothing."""
    return percent(Decimal(now) - Decimal(then), then) if then and then > 0 else None


def total(rows, *keys) -> dict:
    return {k: sum((r[k] or ZERO for r in rows), ZERO) for k in keys}


def name(ar, en="") -> tuple[str, str]:
    return ar or en or "", en or ar or ""


def plain(col: Col, v):
    """A value for JSON: exact text for money and quantities."""
    if v is None:
        return None
    if col.type == "money":
        return str(money(v))
    if col.type == "qty":
        return qty_text(v)
    if col.type == "percent":
        return str(v)
    if col.type == "int":
        return int(v)
    if col.type == "name":
        return list(v)
    return v.isoformat() if hasattr(v, "isoformat") else v


def sort_key(col: Col, lang: int):
    def key(r):
        v = r.get(col.key)
        if col.type == "name" and v is not None:
            v = v[lang]
        if col.type in ("text", "name"):
            return (v or "").casefold()
        return v
    return key


def ordered(rows, col: Col, down: bool, lang: int):
    """Rows without a value stay last whichever way the others go."""
    have, none = [r for r in rows if r.get(col.key) is not None], [r for r in rows if r.get(col.key) is None]
    return sorted(have, key=sort_key(col, lang), reverse=down) + none
