"""Watches the isolated copy while the bots work: processor and memory of each part, database connections and waits, Redis, the worker's queues.
One line of JSON every few seconds. Usage: monitor.py RUN_FOLDER (stops when the folder gets a file called `stop`)."""
import json
import os
import sys
import time
from pathlib import Path

import psutil
import psycopg
import redis

run, every = Path(sys.argv[1]), 3
LT = Path(os.environ.get("LT_DIR", "/tmp/lt/run"))
PARTS = ("gunicorn", "worker", "redis", "nginx", "postgres")


def roots():
    out = {}
    for name in PARTS:
        f = LT / "pg" / "postmaster.pid" if name == "postgres" else LT / "pid" / name
        try:
            out[name] = psutil.Process(int(f.read_text().split()[0]))
        except (OSError, ValueError, psutil.Error):
            pass
    return out


def measure(parts, before):
    """Processor seconds and private memory of each part and its children since the last look."""
    out, now = {}, {}
    for name, root in parts.items():
        cpu, mem, pids = 0.0, 0, []
        try:
            family = [root, *root.children(recursive=True)]
        except psutil.Error:
            continue
        for p in family:
            try:
                t = p.cpu_times()
                # postgres shares its buffers between processes: counted once each by PSS, not many times over by RSS
                mem += p.memory_full_info().pss
                now[p.pid] = t.user + t.system
                cpu += now[p.pid] - before.get(p.pid, now[p.pid] if p.pid in before else 0 if before else now[p.pid])
                pids.append(p.pid)
            except psutil.Error:
                pass
        if name == "postgres":      # helpers that live for one query are gone before anyone looks; the parent has their time
            t = root.cpu_times()
            now["gone"] = t.children_user + t.children_system
            cpu += now["gone"] - before.get("gone", now["gone"])
            now["backends"] = {i: now[i] for i in pids}
            cpu -= sum(v for i, v in before.get("backends", {}).items() if i not in now)      # a connection that ended: its time is in the parent's now, and was counted while it lived
        out[name] = {"cpu": max(cpu, 0), "mb": round(mem / 2**20), "n": len(pids), "pids": pids if name == "gunicorn" else []}
    return out, now


def main():
    env = dict(line.split("=", 1) for line in (LT / "secrets").read_text().split())
    db = psycopg.connect(host="127.0.0.1", user="qassa", password=env["LT_PG"], dbname="loadtest", autocommit=True, application_name="loadtest-monitor")
    r = redis.Redis(host="127.0.0.1", db=1)
    parts, before, last = roots(), {}, time.time()
    _, before = measure(parts, {})
    psutil.cpu_percent(percpu=True)
    whole = psutil.cpu_times()
    disk0, seen, prev = psutil.disk_io_counters(), {}, None
    with open(run / "monitor.jsonl", "w", buffering=1) as f:
        while not (run / "stop").exists():
            time.sleep(every)
            got, before = measure(parts, before)
            now = time.time()
            span, last = now - last, now
            for v in got.values():
                v["cpu"] = round(v["cpu"] / span, 3)       # cores in use
            seen.update(dict.fromkeys(got.get("gunicorn", {}).pop("pids", [])))
            for v in got.values():
                v.pop("pids", None)
            states = dict(db.execute("select coalesce(state,'none'), count(*) from pg_stat_activity where datname='loadtest' and pid<>pg_backend_pid() group by 1").fetchall())
            waits = db.execute("select count(*), coalesce(max(extract(epoch from now()-query_start)),0)::float from pg_stat_activity where datname='loadtest' and wait_event_type='Lock'").fetchone()
            stat = db.execute("select xact_commit, xact_rollback, deadlocks, blks_read, blks_hit, temp_bytes, pg_database_size('loadtest') from pg_stat_database where datname='loadtest'").fetchone()
            outbox = db.execute("select count(*) from core_outboxevent where status='pending' and available_at<=now()").fetchone()[0]
            info, disk = r.info(), psutil.disk_io_counters()
            old, whole = whole, psutil.cpu_times()
            row = {"t": round(now, 1), "cores": psutil.cpu_percent(percpu=True), "free_mb": round(psutil.virtual_memory().available / 2**20), "parts": got, "db_states": states, "lock_waiting": waits[0],
                   "lock_longest_s": round(waits[1], 2), "deadlocks": stat[2], "commits": stat[0], "rollbacks": stat[1], "db_mb": round(stat[6] / 2**20), "read_blocks": stat[3], "hit_blocks": stat[4],
                   "redis_mb": round(info["used_memory"] / 2**20, 1), "redis_ops": info["instantaneous_ops_per_sec"], "celery_queue": r.llen("celery"), "outbox_due": outbox,
                   "disk_write_mb": round((disk.write_bytes - disk0.write_bytes) / 2**20), "gunicorn_pids_seen": len(seen)}
            # cores spent on what: programs, the kernel for them, network interrupts, waiting for the disk, and time the host gave to someone else
            row["cpu_kinds"] = {k: round((getattr(whole, k) - getattr(old, k)) / span, 2) for k in ("user", "system", "softirq", "iowait", "steal")}
            if prev:
                row["commits_s"] = round((row["commits"] - prev["commits"]) / span, 1)
            prev = row
            f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
