"""Runs the bots against the isolated copy and writes down what happened. Usage (through `loadtest/run.sh`): run.py SCENARIO [options]

prepare   the owners print the managers' cards and register every till's device, through the API; kept with the seeded data
day       a whole day in small: everyone opens together, normal trade, lines drop and come back, month-end reports during sales, everyone closes together
rise      more and more companies, then the same companies faster and faster, until the stop rule says enough
steady    normal trade for as long as asked, to look for leaks"""
import argparse
import asyncio
import json
import os
import random
import sys
import time
from pathlib import Path

import bots

LT = Path(os.environ.get("LT_DIR", "/tmp/lt/run"))


def load():
    if not (LT / "world.json").exists():
        sys.exit("seed the copy first")
    secrets = dict(x.split("=", 1) for x in (LT / "secrets").read_text().split())
    return json.loads((LT / "world.json").read_text()), secrets


def isolated():
    """The bots only ever talk to this namespace: loopback, and nothing else exists."""
    names = [x.split(":")[0].strip() for x in Path("/proc/net/dev").read_text().splitlines()[2:]]
    routes = Path("/proc/net/route").read_text().splitlines()[1:]
    if names != ["lo"] or routes:
        sys.exit(f"refused: this is not the isolated namespace (interfaces {names}, {len(routes)} routes)")


async def prepare(desk, world):
    gate = asyncio.Semaphore(4)

    async def one(co):
        async with gate:
            owner = bots.Owner(desk, co, next(p for p in co["people"] if p["role"] == "owner"))
            await owner.sign_in()
            for card in await owner.get("manager-cards"):
                who = next((p for p in co["people"] if p["membership"] == (card.get("membership_id") or card["id"])), None)
                if who and not who["totp"]:
                    who["card"] = (await owner.post(f"manager-cards/{who['membership']}/print", key=False))["code"]
            # the owner switches on what the company pays for and a shop of this size would use
            paid = {f["code"]: f["usable"] for f in (await owner.get("features/settings"))["features"]}
            for code in ("registers", "held_sales", "exchanges", "purchase_orders", "warehouses", "stock_transfers", "stocktaking", "retail_reports", "insights", "management_app"):
                if code in paid and not paid[code] and co["kind"] == "shop":
                    await owner.call("PATCH", "features/settings", {"feature": code, "enabled": True})
            co["features"] = (await owner.get("features"))["features"]
            co["devices"] = {}
            for b in co["branches"]:
                for till in co["tills"][str(b)] or [None]:
                    owner.till = till
                    try:
                        co["devices"][f"{b}:{till or 0}"] = await owner.post("pos/devices", {"branch_id": b, "name": f"LT {till or b}"}, key=False)
                    except bots.Refused as e:
                        print(co["slug"], "device refused:", e)
            owner.stop_background()
    await asyncio.gather(*(one(c) for c in world))
    (LT / "world.json").write_text(json.dumps(world))
    print(f"{sum(len(c['devices']) for c in world)} devices, {sum('card' in p for c in world for p in c['people'])} cards")


class Stage:
    def __init__(self, desk, out):
        self.desk, self.out, self.log = desk, out, []

    async def hold(self, name, seconds, stop=None):
        """One stretch of the run with its own name in every measurement. `stop` looks every 5 seconds and may end it."""
        d = self.desk
        d.phase, d.window, began = name, [], time.time()
        lag, why = 0.0, None
        while time.time() - began < seconds:
            t = time.perf_counter()
            await asyncio.sleep(1)
            lag = max(lag, time.perf_counter() - t - 1)
            if stop and (why := stop(d, time.time() - began)):
                break
        span = time.time() - began
        sales = [m for a, m, ok in d.window if a in ("POST pos/checkout",) and ok]
        everything = [m for a, m, ok in d.window if not a.startswith("poll")]
        row = {"phase": name, "from": round(began - d.t0, 1), "seconds": round(span, 1), "people": d.people, "pace": d.pace, "requests_s": round(len(d.window) / span, 1), "sales_s": round(len(sales) / span, 2),
               "checkout_p50": q(sales, .5), "checkout_p95": q(sales, .95), "all_p50": q(everything, .5), "all_p95": q(everything, .95), "all_p99": q(everything, .99),
               "failed": sum(not ok for *_, ok in d.window), "generator_lag_ms": round(lag * 1000), "stopped": why}
        self.log.append(row)
        (self.out / "stages.json").write_text(json.dumps(self.log, indent=1))
        print(json.dumps(row), flush=True)
        return why


def q(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p * len(xs)))])


def enough(d, elapsed):
    """The stop rule: one request in fifty fails, or one checkout in twenty takes over five seconds, over the last stretch."""
    if elapsed < 40 or len(d.window) < 200:
        return None
    w = d.window[-3000:]
    bad = sum(not ok for *_, ok in w) / len(w)
    slow = q([m for a, m, _ in w if a == "POST pos/checkout"], .95) or 0
    if bad > .02:
        return f"{bad:.1%} of requests failed"
    if slow > 5000:
        return f"checkout p95 {slow} ms"
    return None


async def end_of_day(desk, tasks, patience):
    desk.phase = "night"
    desk.closing.set()
    _, left = await asyncio.wait(tasks, timeout=patience) if tasks else (None, None)
    desk.dead.set()
    if left:
        await asyncio.wait(left, timeout=70)
    return len(left or ())


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", choices=["prepare", "day", "rise", "steady"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--companies", type=int, default=150)
    ap.add_argument("--pace", type=float, default=1.0)
    ap.add_argument("--open", type=float, default=300, help="seconds in which everyone arrives in the morning")
    ap.add_argument("--minutes", type=float, default=8, help="normal trade (day, steady)")
    ap.add_argument("--stage", type=float, default=120, help="seconds of each step (rise)")
    ap.add_argument("--short", type=float, default=1, help="shrink the stretches of `day`, for trying the bots")
    ap.add_argument("--steps", default="", help="rise: companies:pace,… e.g. 25:1,50:1,150:1,150:2")
    a = ap.parse_args()
    isolated()
    world, secrets = load()
    world = world[:a.companies]
    a.out.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(7)
    async with bots.Desk(a.out, secrets, a.pace) as desk:
        if a.scenario == "prepare":
            return await prepare(desk, world)
        desk.world = world
        st, tasks = Stage(desk, a.out), []

        def arrive(companies, within):
            crews = [b for c in companies for b in bots.crew(desk, c)]
            tasks.extend(asyncio.create_task(b.run(rnd.random() * within)) for b in crews)
            return crews
        if a.scenario == "rise":
            here = 0
            steps = [(int(c), float(p)) for c, p in (x.split(":") for x in (a.steps or "25:1,50:1,75:1,100:1,125:1,150:1,150:1.5,150:2,150:3,150:4,150:6").split(","))]
            for n, pace in steps:
                desk.pace = pace
                if n > here:
                    arrive(world[here:n], 45)
                    await st.hold(f"arrive-{n}", 60)
                    await st.hold(f"settle-{n}", 45)          # those who came in are still being served; not the load being measured
                    here = n
                if await st.hold(f"{n}x{pace:g}", a.stage, enough):
                    break
            desk.pace = 1
            await st.hold("after", 60)
        else:
            crews = arrive(world, a.open)
            await st.hold("morning", a.open + 30)
            await st.hold("normal", a.minutes * 60)
            if a.scenario == "day":
                tills = [b for b in crews if isinstance(b, bots.ShopCashier) and b.device and b.session]
                gone = rnd.sample(tills, min(60, len(tills)))
                queues = [(b, await b.offline_sales(rnd.randint(15, 45), 0)) for b in gone]
                desk.phase = "reconnect"
                back = [asyncio.create_task(b.send_queue(sold)) for b, sold in queues]       # an area's line comes back: all at the same moment
                began = time.time()
                await st.hold("reconnect", 120 * a.short)
                done, late = await asyncio.wait(back, timeout=300)
                print(f"{sum(len(s) for _, s in queues)} offline receipts from {len(gone)} tills; {len(late)} tills still sending after {time.time() - began:.0f}s", flush=True)
                await st.hold("calm-1", 60 * a.short)
                desk.phase = "month-end"
                office = [asyncio.create_task(b.step(b.month_end())) for b in crews if isinstance(b, (bots.Accountant, bots.Owner)) and b.cookies.get("sessionid")]
                await st.hold("month-end", 180 * a.short)
                await asyncio.wait(office, timeout=240)
                await st.hold("calm-2", 60 * a.short)
        t = time.time()
        left = await end_of_day(desk, tasks, 240)
        print(f"closing took {time.time() - t:.0f}s, {left} people were still busy", flush=True)
        if a.scenario == "day":
            print(f"receipts still in a till's own memory at the end: {sum(len(q) for (_, q), b in zip(queues, back) if not b.done())} from {sum(not b.done() for b in back)} tills", flush=True)
        desk.rows.flush()
        tried = sum(1 for _ in open(a.out / "requests.csv") if ",snoop," in _)
        print(f"other companies' doors: {tried} requests, {desk.leaks} leaks", flush=True)
        (a.out / "stages.json").write_text(json.dumps(st.log, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
