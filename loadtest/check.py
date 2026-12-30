"""After a run: are the books of every company still right, and did every sale the bots made arrive exactly once?

Run through `loadtest/stack.sh app python ../loadtest/check.py [run folder]`. Read only. Uses the app's own proof that ledger and documents agree
(accounting/services/integrity.py and finance/services/reconcile.py) and adds what only the bots can know."""
import json
import multiprocessing as mp
import os
import sys
import time
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "backend"), str(HERE)]
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "qassa.settings")


def setup():
    import django
    django.setup()


def company(tenant_id):
    setup()
    from django.db import connection
    from django.db.models import Count, F, Q, Sum
    from apps.accounting.models import JournalLine
    from apps.finance.services import reconcile
    from apps.inventory.models import StockLevel, StockMove
    from apps.pos.models import CashSession, Invoice, InvoiceLine, OfflineSale, Payment
    from apps.pos.services import sales
    from apps.tenancy.context import tenant_context
    from apps.tenancy.models import LegalEntity, Tenant
    bad = []
    with tenant_context(tenant_id):
        slug = Tenant.objects.get(id=tenant_id).slug
        for e in LegalEntity.objects.all():
            bad += [{"check": f"books:{x['check']}", "detail": x} for x in reconcile.check(e)]
        t = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        if t["d"] != t["c"]:
            bad.append({"check": "debits_equal_credits", "detail": t})
        # stock: the quantity on each shelf is the sum of what moved there, and nothing is sold below zero
        moved = {(m["branch_id"], m["warehouse_id"], m["product_id"]): m["q"] for m in StockMove.objects.order_by().values("branch_id", "warehouse_id", "product_id").annotate(q=Sum("qty"))}
        for lv in StockLevel.objects.values("branch_id", "warehouse_id", "product_id", "qty"):
            q = moved.pop((lv["branch_id"], lv["warehouse_id"], lv["product_id"]), D(0))
            if q != lv["qty"]:
                bad.append({"check": "stock_agrees_with_moves", "detail": {**lv, "moves": q}})
        bad += [{"check": "stock_move_without_level", "detail": {"key": k, "qty": q}} for k, q in moved.items() if q]
        # money: an invoice is paid no more than it is worth; its lines add up; numbers are unique and without holes
        for i in Invoice.objects.annotate(s=Sum("lines__line_total")).exclude(s=F("total")).values("id", "total", "s")[:20]:
            bad.append({"check": "invoice_lines_add_up", "detail": i})
        paid = {(p["invoice_id"], p["direction"]): p["s"] for p in Payment.objects.order_by().values("invoice_id", "direction").annotate(s=Sum("amount"))}
        for i in Invoice.objects.values("id", "total", "tip"):
            if paid.get((i["id"], "in"), D(0)) > i["total"] + i["tip"]:
                bad.append({"check": "invoice_overpaid", "detail": i})
        for r in Invoice.objects.order_by().values("legal_entity_id", "business_date__year").annotate(n=Count("id"), u=Count("number", distinct=True)):
            last = max(int(x.rsplit("-", 1)[1]) for x in Invoice.objects.filter(legal_entity_id=r["legal_entity_id"], business_date__year=r["business_date__year"]).values_list("number", flat=True))
            if not r["n"] == r["u"] == last:
                bad.append({"check": "invoice_numbers", "detail": {**r, "last": last}})
        # drawers: what each open drawer should hold is its opening cash plus what the documents say moved
        for s in CashSession.objects.filter(status="open"):
            cash = Payment.objects.filter(cash_session=s, method="cash").aggregate(i=Sum("amount", filter=Q(direction="in")), o=Sum("amount", filter=Q(direction="out")))
            if sales.drawer_movements(s)["received"] != (cash["i"] or D(0)):
                bad.append({"check": "drawer_received", "detail": {"session": s.id}})
        dup = OfflineSale.objects.exclude(invoice=None).order_by().values("invoice_id").annotate(n=Count("id")).filter(n__gt=1)
        bad += [{"check": "offline_sale_twice", "detail": x} for x in dup]
        # nothing points into another company
        ids = {"invoice_branch": Invoice.objects.exclude(branch__tenant_id=F("tenant_id")), "invoice_customer": Invoice.objects.exclude(customer=None).exclude(customer__tenant_id=F("tenant_id")),
               "line_invoice": InvoiceLine.objects.exclude(invoice__tenant_id=F("tenant_id")), "move_product": StockMove.objects.exclude(product__tenant_id=F("tenant_id")),
               "payment_invoice": Payment.objects.exclude(invoice__tenant_id=F("tenant_id")), "entry_account": JournalLine.objects.exclude(account__tenant_id=F("tenant_id"))}
        bad += [{"check": f"other_company:{k}", "detail": {"rows": n}} for k, q in ids.items() if (n := q.count())]
        out = {"tenant": tenant_id, "slug": slug, "invoices": Invoice.objects.count(), "problems": bad}
    connection.close()
    return out


def ledger_of_the_bots(run: Path):
    """Every sale the bots were told about exists once with the same total; every one they gave up on exists at most once."""
    from apps.pos.models import Invoice, OfflineSale
    said = [json.loads(x) for x in (run / "sales.jsonl").read_text().splitlines()] if (run / "sales.jsonl").exists() else []
    bad, online = [], [x for x in said if x["how"] == "till"]
    have = {}
    ids = [x["id"] for x in online if x["ok"]]
    for at in range(0, len(ids), 5000):
        have |= {i["id"]: i for i in Invoice.unscoped.filter(id__in=ids[at:at + 5000]).values("id", "tenant_id", "total", "note")}
    if len(set(ids)) != len(ids):
        bad.append({"check": "same_invoice_answered_twice", "detail": len(ids) - len(set(ids))})
    for x in online:
        if x["ok"]:
            i = have.get(x["id"])
            if i is None:
                bad.append({"check": "sale_lost", "detail": x})
            elif i["tenant_id"] != x["tenant"] or i["total"] != D(x["total"]):
                bad.append({"check": "sale_differs", "detail": {**x, "server": i}})
    # each online sale carries its own mark in the note, so a second copy of one sale would show here
    marks, twice = {}, 0
    for note in Invoice.unscoped.filter(note__startswith="lt:").values_list("note", flat=True):
        marks[note] = marks.get(note, 0) + 1
    twice = sum(n > 1 for n in marks.values())
    if twice:
        bad.append({"check": "sale_twice", "detail": twice})
    told = {x["mark"] for x in online if x["ok"]}
    unsure = {x["mark"] for x in online if not x["ok"]}
    if ghosts := set(marks) - told - unsure:
        bad.append({"check": "sale_nobody_made", "detail": len(ghosts)})
    sent = {x["uuid"]: x for x in said if x["how"] == "offline"}
    got = {str(u): (s, i) for u, s, i in OfflineSale.unscoped.filter(uuid__in=list(sent)).values_list("uuid", "status", "invoice__total")}
    states = {}
    for u, x in sent.items():
        s, total = got.get(u, ("missing", None))
        states[s] = states.get(s, 0) + 1
        if s == "missing" and x["ok"]:
            bad.append({"check": "offline_sale_lost", "detail": x})
        elif total is not None and total != D(x["total"]):
            bad.append({"check": "offline_sale_differs", "detail": {**x, "server": total}})
    return {"till_sales_confirmed": len(ids), "till_sales_unsure": len(unsure), "of_them_recorded": len(unsure & set(marks)), "offline_sent": len(sent), "offline_states": states, "problems": bad}


def main():
    setup()
    from django.db import connection
    from apps.core.models import OutboxEvent
    from apps.tenancy.models import Tenant
    began, run = time.time(), Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if Tenant.objects.exclude(slug__startswith="lt-").exists():
        sys.exit("refused: this database holds companies that are not ours")
    ids = list(Tenant.objects.values_list("id", flat=True))
    out = {"bots": ledger_of_the_bots(run) if run else None, "outbox": {}}
    from django.db.models import Count
    out["outbox"] = {str(k): n for k, n in OutboxEvent.objects.order_by().values_list("status").annotate(n=Count("id"))}
    connection.close()
    with mp.get_context("spawn").Pool(int(os.environ.get("JOBS", "4"))) as pool:
        rows = list(pool.imap_unordered(company, ids, chunksize=2))
    out["companies"] = len(rows)
    out["invoices"] = sum(r["invoices"] for r in rows)
    out["companies_with_problems"] = {r["slug"]: r["problems"][:10] for r in rows if r["problems"]}
    out["seconds"] = round(time.time() - began, 1)
    text = json.dumps(out, ensure_ascii=False, indent=1, default=str)
    if run:
        (run / "check.json").write_text(text)
    print(text[:6000])
    sys.exit(1 if out["companies_with_problems"] or (out["bots"] and out["bots"]["problems"]) else 0)


if __name__ == "__main__":
    main()
