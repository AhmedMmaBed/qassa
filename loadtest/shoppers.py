"""People looking through the online shops, at a steady number of pages a second whatever the answers take (as visitors do), until the file FOLDER/stop appears.
Usage, through storefront.sh: shoppers.py PAGES_PER_SECOND FOLDER [seconds]. A few shops get most of the visits, a few pages most of the views."""
import asyncio
import json
import random
import re
import sys
import time
from pathlib import Path

import aiohttp
from run import isolated, load, q


async def main():
    isolated()
    rate, folder, seconds = float(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 86400
    shops = [c["slug"] for c in load()[0] if c["kind"] == "shop"]
    rnd, pages, took, bad, late, inflight = random.Random(3), {}, [], [], 0.0, set()

    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0), timeout=aiohttp.ClientTimeout(total=30), auto_decompress=False) as http:
        async def look(shop):
            known = pages.setdefault(shop, ["/"])
            path = known[min(int(rnd.expovariate(1 / 12)), len(known) - 1)]
            t = time.perf_counter()
            try:
                async with http.get(f"http://127.0.0.1:8080{path}", headers={"Host": f"{shop}.loadtest.invalid"}) as r:
                    text = (await r.read()).decode()
                    ok = r.status == 200
            except (aiohttp.ClientError, asyncio.TimeoutError):
                text, ok = "", False
            took.append(((time.perf_counter() - t) * 1000, time.time()))
            bad.extend([1] * (not ok))
            if len(known) < 60:
                known.extend(x for x in dict.fromkeys(re.findall(r'href="(/[pc]/\d+)"', text)) if x not in known)

        began, n = time.time(), 0
        while time.time() - began < seconds and not (folder / "stop").exists():
            n += 1
            wait = began + n / rate - time.time()
            if wait > 0:
                await asyncio.sleep(wait)
            else:
                late = max(late, -wait)
            shop = shops[min(int(rnd.expovariate(1 / 15)), len(shops) - 1)]
            inflight.add(t := asyncio.create_task(look(shop)))
            t.add_done_callback(inflight.discard)
        if inflight:
            await asyncio.wait(inflight, timeout=31)
    ms = [a for a, _ in took]
    out = {"asked_per_s": rate, "pages": len(ms), "per_s": round(len(ms) / (time.time() - began), 1), "p50": q(ms, .5), "p95": q(ms, .95), "p99": q(ms, .99), "failed": len(bad), "sender_late_ms": round(late * 1000)}
    (folder / "shoppers.json").write_text(json.dumps(out))
    print(json.dumps(out), flush=True)


asyncio.run(main())
