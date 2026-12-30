"""Turns a run's folder into a page of figures: summary.py RUN_FOLDER > summary.md. Only what was measured; what it means is written by a person."""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

run = Path(sys.argv[1])
stages = json.loads((run / "stages.json").read_text())
rows = [(float(r["t"]), r["phase"], r["role"], re.sub(r" x\d+$", "", r["action"]), int(r["status"]), r["code"], float(r["ms"]), r["action"]) for r in csv.DictReader(open(run / "requests.csv"))]
watch = [json.loads(x) for x in open(run / "monitor.jsonl")]


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else 0


def table(head, body):
    print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for r in body:
        print("| " + " | ".join(str(x) for x in r) + " |")
    print()


def ms(x):
    return f"{x:,.0f}"


first = watch[0]["t"] if watch else 0
print(f"# {run.name}\n\n```\n{(run / 'about.txt').read_text().strip()}\n```\n")
print("## Stage by stage\n\nSales are completed checkouts at the tills (receipts sent by offline tills are counted apart). Times in ms.\n")
body = []
for s in stages:
    here = [r for r in rows if s["from"] <= r[0] < s["from"] + s["seconds"]]
    seen = [w for w in watch if s["from"] <= w["t"] - first < s["from"] + s["seconds"]]
    sale = [r[6] for r in here if r[3] == "POST pos/checkout" and r[4] < 300 and r[4]]
    scan = [r[6] for r in here if r[3] in ("GET retail/scan", "POST pos/quote")]
    front = [r[6] for r in here if not r[3].startswith("poll")]
    bad = sum(r[4] in (0, 429) or r[4] >= 500 for r in here)
    n = max(len(seen), 1)

    def used(w):        # everything the machine did, less the bots' own core
        return sum(w.get("cpu_kinds", {}).get(k, 0) for k in ("user", "system", "softirq", "steal")) - w["cores"][-1] / 100

    app = sum(w["parts"].get("gunicorn", {}).get("cpu", 0) for w in seen) / n
    whole = sum(map(used, seen)) / n
    body.append([s["phase"], s["people"], f"{len(here) / s['seconds']:.0f}", f"{len(sale) / s['seconds']:.2f}", ms(q(scan, .5)) + " / " + ms(q(scan, .95)), ms(q(sale, .5)) + " / " + ms(q(sale, .95)) + " / " + ms(q(sale, .99)),
                 ms(q(front, .5)) + " / " + ms(q(front, .95)) + " / " + ms(q(front, .99)), bad, f"{app:.2f}", f"{whole - app:.2f}" if whole > 0 else "-", f"{whole:.2f}" if whole > 0 else "-",
                 f"{sum(w['cores'][-1] for w in seen) / n:.0f}%", s["generator_lag_ms"], s["stopped"] or ""])
table(["stage", "people", "requests/s", "sales/s", "scan+price p50/p95", "checkout p50/p95/p99", "everything p50/p95/p99", "failed", "cores: app", "cores: database and the rest", "cores: all", "bots' core", "bots' lag ms", "stopped"], body)

print("## The machine\n")
if watch:
    def top(f):
        return max(f(w) for w in watch)
    parts = ("gunicorn", "postgres", "worker", "redis", "nginx")
    table(["", "at the start", "most", "at the end"], [[f"memory {p}, MB", watch[min(3, len(watch) - 1)]["parts"].get(p, {}).get("mb", "-"), top(lambda w: w["parts"].get(p, {}).get("mb", 0)), watch[-1]["parts"].get(p, {}).get("mb", "-")] for p in parts]
          + [["database size, MB", watch[0]["db_mb"], "", watch[-1]["db_mb"]], ["database connections", "", top(lambda w: sum(w["db_states"].values())), ""], ["waiting for a lock", "", top(lambda w: w["lock_waiting"]), ""],
             ["longest lock wait seen, s", "", top(lambda w: w["lock_longest_s"]), ""], ["deadlocks", "", "", watch[-1]["deadlocks"] - watch[0]["deadlocks"]], ["messages due in the outbox", watch[0]["outbox_due"], top(lambda w: w["outbox_due"]), watch[-1]["outbox_due"]],
             ["worker's queue", "", top(lambda w: w["celery_queue"]), watch[-1]["celery_queue"]], ["written to disk, MB", "", "", watch[-1]["disk_write_mb"]], ["app processes seen (recycled after ~1000 requests)", "", "", watch[-1]["gunicorn_pids_seen"]]])

print("## Each action\n")
by = defaultdict(list)
for r in rows:
    by[r[3]].append(r)
table(["action", "count", "p50", "p95", "p99", "longest", "not 2xx"], [[a, len(v), *(ms(q([x[6] for x in v], p)) for p in (.5, .95, .99)), ms(max(x[6] for x in v)), sum(not 200 <= x[4] < 300 for x in v) or ""]
                                                                       for a, v in sorted(by.items(), key=lambda kv: -sum(x[6] for x in kv[1])) if not a.startswith("snoop")][:60])
sync = defaultdict(list)
for r in rows:
    if "offline/sync" in r[7]:
        sync[int(r[7].rsplit("x", 1)[1])].append(r[6])
if sync:
    n, t = sum(k * len(v) for k, v in sync.items()), sum(sum(v) for v in sync.values())
    print(f"Offline receipts: {n} in {sum(map(len, sync.values()))} parcels, {t / n:.0f} ms of answer time for each receipt.\n")

print("## Answers that were not 2xx\n")
table(["role", "action", "status", "code", "count"], [[*k, n] for k, n in Counter((r[2], r[3], r[4], r[5]) for r in rows if not 200 <= r[4] < 300 and r[2] != "snoop").most_common(40)])
snoop = Counter((r[3], r[4], r[5]) for r in rows if r[3].startswith("snoop"))
if snoop:
    print("## Trying other companies' doors\n")
    table(["door", "status", "code", "count"], [[*k, n] for k, n in snoop.most_common()])

try:
    slow = json.loads((run / "slow_queries.json").read_text()) or []
except (OSError, ValueError):
    slow = []
if slow:
    print("## Where the database spent its time\n")
    table(["calls", "total s", "mean ms", "max ms", "query"], [[f"{x['calls']:,}", f"{x['total_ms'] / 1000:.1f}", x["mean_ms"], f"{x['max_ms']:,.0f}", "`" + x["query"][:140].replace("|", "¦").replace("`", "") + "`"] for x in slow[:15]])
if (run / "check.json").exists():
    c = json.loads((run / "check.json").read_text())
    print(f"## The books\n\n{c['companies']} companies, {c['invoices']:,} invoices, {len(c['companies_with_problems'])} companies with problems.\n\n```\n{json.dumps(c.get('bots'), ensure_ascii=False, indent=1)[:3000]}\n```")
