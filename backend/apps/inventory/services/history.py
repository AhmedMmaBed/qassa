"""Everything that happened to one product, newest first: sales and returns, purchases, corrections, transfers, stocktakes, and what
changed its cost (freight, a dearer bill, a write-down) or its price without a piece moving.
Read only. The stock moves are the source; a stocktake is told from its own line, so one that found no difference shows too,
and goods without stock (a service item, a bundle) are told from the invoices."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import CharField, F, Max, Q, Sum, Value

from apps.core.money import qty_text
from apps.inventory.models import (GoodsReceipt, PriceChange, Product, StockCountLine, StockLevel, StockMove, StockTransfer, StockValueChange,
                                   SupplierReturn)
from apps.inventory.services import layers, stock

ZERO = Decimal("0")
K = StockMove.Kind
SALES = (K.SALE, K.RETURN)
FIXES = (K.ADJUST, K.DAMAGE, K.EXPIRY, K.CONSUME)
OPENING = Q(source_type="inventory.opening")
GROUPS = ("all", "sales", "purchases", "adjustments", "transfers", "counts", "costs")
BACK = 20       # rows read before a page to find those of the same instant (the batches of one stocktake)


class History:
    """branches / places: what the reader may see (None = everything; place 0 = the shop floor)."""
    def __init__(self, product, *, branches=None, places=None, start=None, end=None):
        self.stocked = product.stocked or product.type == Product.Type.VARIABLE
        ids = list(Product.objects.filter(parent=product).values_list("id", flat=True)) if product.type == Product.Type.VARIABLE else [product.id]

        def scope(at, branch, place, goods):
            q = Q(**{f"{goods}__in": ids})
            if branch is None:                  # the company's own, like a price
                pass
            elif branches is not None:
                q &= Q(**{f"{branch}__in": branches})
            if places is not None and place:
                q &= Q(**{f"{place}__in": places - {0}}) | (Q(**{f"{place}__isnull": True}) if 0 in places else Q(pk__in=[]))
            elif places is not None and branch and 0 not in places:
                q &= Q(pk__in=[])               # sales leave from the shop floor
            when = Q()
            if start:
                when &= Q(**{f"{at}__gte": start})
            if end:
                when &= Q(**{f"{at}__lt": end})
            return q, when
        from apps.pos.models import CreditNoteLine, InvoiceLine
        q, when = scope("created_at", "branch_id", "warehouse", "product_id")
        self.every_move = StockMove.objects.filter(q).order_by()
        self.moves = self.every_move.filter(when)
        self.every_worth = StockValueChange.objects.filter(q).order_by()
        self.worth = self.every_worth.filter(when)
        self.levels = StockLevel.objects.filter(q)
        q, when = scope("changed_at", None, None, "product_id")
        self.priced = PriceChange.objects.filter(q, when).order_by()
        q, when = scope("count__closed_at", "count__branch_id", "count__warehouse", "product_id")
        self.counts = StockCountLine.objects.filter(q, when, count__status="approved", adjusted__isnull=False).order_by()
        q, when = scope("invoice__issued_at", "invoice__branch_id", None, "product_id")
        self.sold = InvoiceLine.objects.filter(q, when).order_by()
        q, when = scope("credit_note__issued_at", "credit_note__invoice__branch_id", None, "invoice_line__product_id")
        self.back = CreditNoteLine.objects.filter(q, when).order_by()

    def keys(self, group, cost=False, prices=False):
        """(source, id, when) of every row of a group the reader may see, newest first."""
        def rows(src, qs, at):
            return qs.annotate(src=Value(src, output_field=CharField()), at=F(at)).values_list("src", "id", "at")
        parts, not_count = [], ~Q(source_type="inventory.count")
        moves = {"all": not_count, "sales": Q(kind__in=SALES), "purchases": Q(kind__in=(K.RECEIPT, K.SUPPLIER)) & ~OPENING,
                 "adjustments": not_count & (Q(kind__in=FIXES) | OPENING), "transfers": Q(kind=K.TRANSFER)}
        if group in moves:
            parts.append(rows("move", self.moves.filter(moves[group]), "created_at"))
        if group in ("all", "counts"):
            parts.append(rows("count", self.counts, "count__closed_at"))
        if group in ("all", "sales"):
            if not self.stocked:
                parts.append(rows("sold", self.sold, "invoice__issued_at"))
                parts.append(rows("back", self.back, "credit_note__issued_at"))
            else:       # money given back while the goods did not return to the shelf: no stock move tells of it
                parts.append(rows("back", self.back.filter(restock_qty=0), "credit_note__issued_at"))
        if group in ("all", "costs"):
            parts.append(rows("worth", self.worth if cost else self.worth.filter(pk__in=[]), "created_at"))
            parts.append(rows("price", self.priced if prices else self.priced.filter(pk__in=[]), "changed_at"))
        return parts[0].union(*parts[1:], all=True).order_by("-at", "-src", "-id")

    def page(self, group, first, size, *, invoices, purchases, cost, prices):
        """rows of a page and the number of all. invoices / purchases / cost: whether the reader may see sales documents and
        prices, purchase documents, what goods cost, and changes of price."""
        keys = self.keys(group, cost, prices)
        skip = max(0, first - BACK)
        got = list(keys[skip:first + size])
        before, got = got[:first - skip], got[first - skip:]
        by = defaultdict(list)
        for src, pk, _ in before + got:
            by[src].append(pk)
        found = {("move", m.id): m for m in StockMove.objects.filter(id__in=by["move"]).select_related("product", "branch", "warehouse", "created_by")}
        found |= {("count", x.id): x for x in StockCountLine.objects.filter(id__in=by["count"])
                  .select_related("product", "batch", "count__branch", "count__warehouse", "count__closed_by")}
        found |= {("sold", x.id): x for x in self.sold.filter(id__in=by["sold"]).select_related("product", "invoice__branch", "invoice__issued_by")}
        found |= {("back", x.id): x for x in self.back.filter(id__in=by["back"])
                  .select_related("invoice_line__product", "invoice_line__invoice__branch", "credit_note__issued_by")}

        found |= {("worth", x.id): x for x in self.worth.filter(id__in=by["worth"]).select_related("product", "branch", "warehouse", "created_by")}
        found |= {("price", x.id): x for x in self.priced.filter(id__in=by["price"]).select_related("product", "changed_by")}

        def change(src, x):
            return x.qty if src == "move" else x.adjusted if src == "count" else ZERO
        left = value = None
        if group == "all" and self.stocked and got:      # what was there after each row: walk back from the newest one of the page
            left = self.every_move.filter(created_at__lte=got[0][2]).aggregate(s=Sum("qty"))["s"] or ZERO
            left -= sum((change(s, found[s, pk]) for s, pk, at in before if at == got[0][2]), ZERO)
        booked = defaultdict(list)          # what a stocktake's difference was worth
        if cost and by["count"]:
            for m in StockMove.objects.filter(source_type="inventory.count", source_id__in={str(found["count", x].count_id) for x in by["count"]}).order_by("id"):
                booked[m.source_id, m.product_id, m.qty].append(m.value)

        def worth(src, x):
            if src == "count":
                same = booked[str(x.count_id), x.product_id, x.adjusted]
                return same[0] if same else ZERO
            return x.value if src == "move" else x.amount if src == "worth" else ZERO
        if left is not None and cost:       # and what it was worth: value ÷ quantity is the average cost
            value = sum((qs.filter(created_at__lte=got[0][2]).aggregate(s=Sum(f))["s"] or ZERO for qs, f in ((self.every_move, "value"), (self.every_worth, "amount"))), ZERO)
            for s, pk, at in before:
                if at == got[0][2]:
                    value -= worth(s, found[s, pk])
                if s == "count":
                    _next(booked, found[s, pk])
        docs = _documents([found["move", pk] for s, pk, _ in got if s == "move"])
        out = []
        for src, pk, at in got:
            x = found[src, pk]
            row = {"id": f"{src}-{pk}", "at": at, "document": "", "invoice_id": None, "party": "", "reason": "", "amount": None,
                   "batch": "", "counted": None, "expected": None, "after": None if left is None else qty_text(left),
                   "avg_after": str((value / left).quantize(stock.COST_Q)) if value is not None and left > 0 else None, "field": "", "old": None, "new": None}
            if value is not None:
                value -= worth(src, x)
            if left is not None:
                left -= change(src, x)
            if src == "move":
                _move(row, x, docs, invoices, purchases, cost)
                goods, branch, place, who = x.product, x.branch, x.warehouse, x.created_by
            elif src == "count":
                c = x.count
                row |= {"type": "count", "qty": qty_text(x.adjusted), "document": c.number, "batch": x.batch.number if x.batch_id else "",
                        "counted": qty_text(x.counted) if x.counted is not None else None, "expected": qty_text(x.expected) if x.expected is not None else None}
                row["amount"] = _next(booked, x)
                goods, branch, place, who = x.product, c.branch, c.warehouse, c.closed_by
            elif src == "worth":
                row |= {"type": "cost_writeback" if x.kind == "writedown" and x.amount > 0 and not x.source else f"cost_{x.kind}", "qty": "0", "reason": x.reason, "amount": str(x.amount)}
                goods, branch, place, who = x.product, x.branch, x.warehouse, x.created_by
            elif src == "price":
                row |= {"type": "price", "qty": "0", "field": x.field, "old": str(x.old) if x.old is not None else None, "new": str(x.new) if x.new is not None else None}
                goods, branch, place, who = x.product, None, None, x.changed_by
            else:
                line = x if src == "sold" else x.invoice_line
                doc = line.invoice if src == "sold" else x.credit_note
                qty = -line.qty * line.unit_factor if src == "sold" else x.restock_qty * line.unit_factor
                row |= {"type": "sale" if src == "sold" else "return", "qty": qty_text(qty), "reason": "" if src == "sold" else doc.reason}
                if invoices:
                    row |= {"document": doc.number, "invoice_id": line.invoice_id, "amount": str(line.line_total if src == "sold" else -x.amount)}
                goods, branch, place, who = line.product, line.invoice.branch, None, doc.issued_by
            row |= {"product_id": goods.id, "name_ar": goods.name_ar, "name_en": goods.name_en, "branch_id": branch.id if branch else None,
                    "branch_name": branch.name_ar if branch else "", "branch_name_en": branch.name_en if branch else "", "place": place.name if place else "", "by": (who.full_name or who.email) if who else ""}
            out.append(row)
        return out, keys.count()

    def costs(self) -> dict | None:
        """What a piece costs now, over all the places the reader sees and in each of them. layers: first in, first out, what goes next, first."""
        if not self.stocked:
            return None
        every = list(self.levels.select_related("product", "branch", "warehouse").order_by("product_id", "branch_id", F("warehouse_id").asc(nulls_first=True)))
        rows, avg = [x for x in every if x.qty > 0], stock.average(every)
        coming = layers.shown([x.id for x in rows if x.layered])
        return {"average": str(avg) if avg is not None else None, "value": str(sum((x.value for x in rows), ZERO)),
                "places": [{"product_id": x.product_id, "name_ar": x.product.name_ar, "name_en": x.product.name_en, "branch_id": x.branch_id, "branch_name": x.branch.name_ar,
                            "branch_name_en": x.branch.name_en, "place": x.warehouse.name if x.warehouse_id else "", "qty": qty_text(x.qty), "average": str(x.avg_cost),
                            "value": str(x.value), "layers": coming[x.id] if x.layered else None} for x in rows]}

    def totals(self) -> dict:
        """The same period in a few numbers. Sold is after returns, bought is after what went back to the supplier."""
        m = self.moves.aggregate(
            sold=Sum("qty", filter=Q(kind__in=SALES)), last_sale=Max("created_at", filter=Q(kind=K.SALE)),
            bought=Sum("qty", filter=Q(kind__in=(K.RECEIPT, K.SUPPLIER)) & ~OPENING), last_purchase=Max("created_at", filter=Q(kind=K.RECEIPT) & ~OPENING),
            adjusted=Sum("qty", filter=Q(kind__in=FIXES) & ~Q(source_type="inventory.count")))
        c = self.counts.aggregate(diff=Sum("adjusted"), last=Max("count__closed_at"))
        sold, last_sale = -(m["sold"] or ZERO), m["last_sale"]
        if not self.stocked:
            s = self.sold.aggregate(q=Sum(F("qty") * F("unit_factor")), at=Max("invoice__issued_at"))
            b = self.back.aggregate(q=Sum(F("restock_qty") * F("invoice_line__unit_factor")))
            sold, last_sale = (s["q"] or ZERO) - (b["q"] or ZERO), s["at"]
        on_hand = self.every_move.aggregate(s=Sum("qty"))["s"] or ZERO
        return {"sold": qty_text(sold), "last_sale": last_sale, "bought": qty_text(m["bought"] or ZERO), "last_purchase": m["last_purchase"],
                "adjusted": qty_text(m["adjusted"] or ZERO), "count_difference": qty_text(c["diff"] or ZERO), "last_count": c["last"],
                "on_hand": qty_text(on_hand) if self.stocked else None}


def _next(booked, x):
    """The booked value of a stocktake line. Lines alike take one each."""
    rows = booked[str(x.count_id), x.product_id, x.adjusted]
    return str(rows.pop(0)) if rows else None


def _documents(moves) -> dict:
    """The papers behind these moves, read once for the page."""
    from apps.pos.models import CreditNote, CreditNoteLine, Invoice, InvoiceLine
    ids = defaultdict(set)
    for m in moves:
        if m.source_id.isdigit():
            ids[m.source_type].add(int(m.source_id))
    goods = {m.product_id for m in moves}
    lines, back = defaultdict(list), defaultdict(list)
    for x in InvoiceLine.objects.filter(invoice_id__in=ids["pos.invoice"], product_id__in=goods).order_by("id"):
        lines[x.invoice_id, x.product_id].append((x.qty * x.unit_factor, x.line_total))
    for x in CreditNoteLine.objects.filter(credit_note_id__in=ids["pos.credit_note"], invoice_line__product_id__in=goods).select_related("invoice_line").order_by("id"):
        back[x.credit_note_id, x.invoice_line.product_id].append((x.restock_qty * x.invoice_line.unit_factor, -x.amount))
    return {"pos.invoice": Invoice.objects.in_bulk(ids["pos.invoice"]), "pos.credit_note": CreditNote.objects.in_bulk(ids["pos.credit_note"]),
            "inventory.grn": GoodsReceipt.objects.select_related("supplier").in_bulk(ids["inventory.grn"]),
            "inventory.supplier_return": SupplierReturn.objects.select_related("receipt__supplier").in_bulk(ids["inventory.supplier_return"]),
            "inventory.transfer": StockTransfer.objects.in_bulk(ids["inventory.transfer"]), "lines": lines, "back": back}


def _paid(lines, qty):
    """The money of the line that moved this quantity. None when it left inside a bundle: the bundle has the price."""
    for i, (q, amount) in enumerate(lines):
        if q.quantize(Decimal("0.001")) == qty:
            return str(lines.pop(i)[1])
    return None


def _move(row, m, docs, invoices, purchases, cost):
    opening = m.source_type == "inventory.opening"
    row |= {"type": "opening" if opening else m.kind, "qty": qty_text(m.qty), "reason": m.reason}
    doc = docs.get(m.source_type, {}).get(int(m.source_id)) if m.source_id.isdigit() else None
    if m.source_type in ("pos.invoice", "pos.credit_note"):
        sale = m.source_type == "pos.invoice"
        if doc and invoices:
            row |= {"document": doc.number, "invoice_id": doc.id if sale else doc.invoice_id,
                    "amount": _paid(docs["lines" if sale else "back"][doc.id, m.product_id], abs(m.qty))}
        return
    if doc and m.source_type == "inventory.transfer":
        row["document"], row["reason"] = doc.number, "" if m.reason == doc.number else m.reason
    elif doc and purchases:
        row |= {"document": doc.number, "party": (doc.supplier if m.source_type == "inventory.grn" else doc.receipt.supplier).name}
    if cost:
        row["amount"] = str(m.value)
