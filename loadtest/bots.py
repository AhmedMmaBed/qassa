"""People, as programs. Each bot signs in the way its role does, keeps its own cookies, looks at the screens that role looks at and does the
role's work through the public HTTP API, with pauses for the things a person does between two clicks. What a page asks for in the background
(the 20-second connection check, held carts, today's bookings, the offline copy of the catalogue) is asked for here too."""
import asyncio
import base64
import hashlib
import hmac
import json
import random
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal as D
from zoneinfo import ZoneInfo

import aiohttp
import pyotp

BASE, DOMAIN, KUWAIT = "http://127.0.0.1", "loadtest.invalid", ZoneInfo("Asia/Kuwait")
FILS = D("0.001")
IDS = re.compile(r"/\d+(?=/|$)")
# refusals a person meets on an ordinary day; any other one is listed in the report as a surprise
EXPECTED = {"slot_taken", "staff_unavailable", "customer_phone_exists", "stock_insufficient", "variance_self_approval", "session_not_open"}


class Stopped(Exception):
    pass


class Refused(Exception):
    """The server said no (a 4xx). The step is dropped, as a person would shrug and go on."""


class Broken(Exception):
    """No usable answer after the retries."""


class Desk:
    """The run: its clock, its pace, its phase, and what was measured."""
    def __init__(self, folder, secrets, pace=1.0, timeout=60):
        self.secrets, self.pace, self.phase, self.timeout = secrets, pace, "start", timeout
        self.closing = asyncio.Event()      # end of the day: finish what is in hand, count the drawer, leave
        self.dead = asyncio.Event()         # stop now
        self.rows = open(folder / "requests.csv", "w", buffering=1 << 20)
        self.rows.write("t,phase,company,role,action,status,code,ms\n")
        self.sales = open(folder / "sales.jsonl", "w", buffering=1)
        self.bugs = open(folder / "bots.log", "w", buffering=1)
        self.http, self.t0 = None, time.time()
        self.window = []                     # (action, ms, ok) since the last look, for the stop rule
        self.people = self.leaks = 0
        self.world = []

    async def __aenter__(self):
        self.http = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0, keepalive_timeout=30), cookie_jar=aiohttp.DummyCookieJar(),
                                          timeout=aiohttp.ClientTimeout(total=self.timeout))
        return self

    async def __aexit__(self, *a):
        await self.http.close()
        for f in (self.rows, self.sales, self.bugs):
            f.close()

    def record(self, bot, action, status, code, ms):
        self.rows.write(f"{time.time() - self.t0:.2f},{self.phase},{bot.co['n']},{bot.role},{action},{status},{code},{ms:.1f}\n")
        self.window.append((action, ms, status < 500 and status not in (0, 429)))

    def sale(self, **row):
        self.sales.write(json.dumps(row) + "\n")


class Bot:
    role = "?"

    def __init__(self, desk, co, person, branch=None, till=None, seed=0):
        self.desk, self.co, self.me, self.branch, self.till = desk, co, person, branch, till
        self.rnd = random.Random(f"{co['n']}:{person['email']}:{till}:{self.role}:{seed}")
        self.cookies, self.device, self.background = {}, None, []
        b = co["branches"].index(branch) if branch else 0
        self.ip = f"100.{64 + co['n'] // 250}.{co['n'] % 250}.{10 + b}"          # each branch has its own internet line
        self.host = f"{co['slug']}.{DOMAIN}"

    def has(self, feature):
        """The app hides what the company's plan does not have; so do the bots."""
        return feature in self.co["features"]

    # ---------- the browser
    async def call(self, method, path, body=None, *, action=None, key=False, headers=None, tries=4):
        """One click. A write carries one key through all its retries, as the app does, so a lost answer never becomes a second sale."""
        action = action or f"{method} {IDS.sub('/#', path.split('?')[0])}"
        h = {"Host": self.host, "X-Forwarded-Proto": "https", "X-Forwarded-For": self.ip, "Accept": "application/json", "X-Tenant": str(self.co["id"]),
             "User-Agent": "kuw1-loadtest", "Accept-Encoding": "gzip"}
        if self.cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if self.till:
            h["X-Register"] = str(self.till)
        if method != "GET":
            h |= {"Origin": f"https://{self.host}", "Referer": f"https://{self.host}/dashboard/pos", "X-CSRFToken": self.cookies.get("csrftoken", "")}
        if key:
            h["Idempotency-Key"] = key if isinstance(key, str) else str(uuid.uuid4())
        h |= headers or {}
        for n in range(tries):
            if self.desk.dead.is_set():
                raise Stopped
            began, status, data = time.perf_counter(), 0, None
            try:
                async with self.desk.http.request(method, f"{BASE}/api/v1/{path}", json=body, headers=h) as r:
                    raw, status = await r.read(), r.status
                    for k, c in r.cookies.items():
                        if c.value and c["max-age"] != "0":
                            self.cookies[k] = c.value
                        else:
                            self.cookies.pop(k, None)
                    if "json" in r.headers.get("Content-Type", ""):
                        data = json.loads(raw) if raw else {}
                    code = (data.get("error") or {}).get("code", "") if status >= 400 and isinstance(data, dict) and isinstance(data.get("error"), dict) else ""
            except asyncio.TimeoutError:
                code = "timeout"
            except (aiohttp.ClientError, OSError) as e:
                code = type(e).__name__
            self.desk.record(self, action, status, code, (time.perf_counter() - began) * 1000)
            if 200 <= status < 300:
                return data
            if 400 <= status < 500 and status != 429 and code != "idempotency_in_progress":
                if code not in EXPECTED and self.role != "snoop":
                    self.desk.bugs.write(f"{self.desk.phase} {self.me['email']} {action} {status} {code} {json.dumps(data, ensure_ascii=False)[:300]} <- {json.dumps(body, ensure_ascii=False)[:300]}\n")
                raise Refused(code or str(status))
            if method == "GET" and n >= 1:
                break
            await asyncio.sleep(min(2 ** n, 8) + self.rnd.random())
        raise Broken(f"{action} {status} {code}")

    async def get(self, path, **kw):
        return await self.call("GET", path, **kw)

    async def post(self, path, body=None, **kw):
        kw.setdefault("key", True)
        return await self.call("POST", path, body or {}, **kw)

    # ---------- the person
    async def think(self, seconds, spread=.5):
        """A pause, shorter when the run is asked to go faster. Ends early when the day is over."""
        t = seconds * self.rnd.uniform(1 - spread, 1 + spread) / self.desk.pace
        end = time.monotonic() + t
        while (left := end - time.monotonic()) > 0:
            if self.desk.dead.is_set():
                raise Stopped
            try:
                await asyncio.wait_for(self.desk.closing.wait(), min(left, 5)) if not self.desk.closing.is_set() else await asyncio.sleep(min(left, 1))
            except asyncio.TimeoutError:
                continue
            if self.desk.closing.is_set():
                return
        return

    async def wait(self, mean):
        """Until the next customer: they do not come evenly."""
        await self.think(min(self.rnd.expovariate(1 / mean), mean * 4), 0)

    def every(self, seconds, path, action=None):
        """What an open page keeps asking for by itself. Its rhythm is the page's, whatever the pace."""
        async def loop():
            await asyncio.sleep(self.rnd.random() * seconds)
            while not self.desk.dead.is_set():
                try:
                    await self.get(path, action=action or f"poll {IDS.sub('/#', path.split('?')[0])}")
                except (Refused, Broken):
                    pass
                await asyncio.sleep(seconds)
        self.background.append(asyncio.create_task(loop()))

    async def sign_in(self):
        await self.get("auth/csrf")
        if self.device and self.me["pin"]:
            tag = {"X-Device": f"{self.device['id']}.{self.device['secret']}"}
            await self.get("pos/devices/staff", headers=tag)
            await self.think(3)
            await self.post("auth/pin/login", {"membership_id": self.me["membership"], "pin": self.desk.secrets["LT_PIN"]}, headers=tag, key=False)
        else:
            r = await self.post("auth/login", {"email": self.me["email"], "password": self.desk.secrets["LT_PASSWORD"]}, key=False)
            if r.get("mfa") == "verify":
                await self.think(6)
                key = pyotp.TOTP(base64.b32encode(bytes.fromhex(self.me["totp"])).decode()).now()
                await self.post("auth/mfa/verify", {"token": key, "method": "totp"}, key=False)
        self.every(20, "version")

    async def shift(self):
        """The whole working day; subclasses say what it is made of."""

    async def run(self, delay=0):
        self.desk.people += 1
        try:
            await asyncio.sleep(delay)
            while not self.desk.closing.is_set():
                try:
                    await self.shift()
                    break
                except (Refused, Broken) as e:          # could not start (sign-in, opening): tried again after a while, like anyone
                    self.desk.bugs.write(f"{self.desk.phase} {self.me['email']} starts again: {e}\n")
                    self.stop_background()
                    self.cookies = {}
                    await asyncio.sleep(10)
        except Stopped:
            pass
        except Exception as e:                          # a fault in the bot itself must be seen, not hidden among the server's
            import traceback
            self.desk.bugs.write(f"BOT FAULT {self.me['email']} {self.role} {type(e).__name__}: {e}\n{traceback.format_exc()}\n")
        finally:
            self.stop_background()
            self.desk.people -= 1

    def stop_background(self):
        for t in self.background:
            t.cancel()
        self.background = []

    async def step(self, coro):
        """One piece of work. A refusal or a dead server ends the piece, not the person."""
        try:
            return await coro
        except (Refused, Broken):
            return None

    async def mix(self, choices, gap):
        """Work through the day: (weight, function) pairs, one at a time, `gap` seconds apart on average."""
        fns, weights = [f for _, f in choices], [w for w, _ in choices]
        while not self.desk.closing.is_set():
            await self.wait(gap)
            if self.desk.closing.is_set():
                break
            await self.step(self.rnd.choices(fns, weights)[0]())

    def today(self):
        return datetime.now(KUWAIT).date()

    def business_day(self):
        """A sale after midnight still belongs to the evening before: the shop's day turns at four in the morning."""
        return (datetime.now(KUWAIT) - timedelta(hours=4)).date()


def fils(x) -> D:
    return D(x).quantize(FILS, ROUND_HALF_UP)


# ---------- the till
class Till(Bot):
    """What every cashier does, in a shop or at a salon's desk: opens the shift, takes money, gives it back, counts the drawer."""
    session = seq = None

    async def open(self):
        q = f"branch_id={self.branch}"
        await asyncio.gather(*(self.step(self.get(p)) for p in (f"pos/sessions?{q}", *([f"pos/registers?{q}"] if self.has("registers") else []), "pos/payment-methods", "salon-settings", "alerts/unread")))
        held = await self.get(f"pos/drawer?{q}")
        try:
            s = await self.post("pos/sessions", {"branch_id": self.branch, "opening_float": held["held"], "float_source": ""}, key=False)
        except Refused as e:
            if str(e) != "session_already_open":
                raise
            s = next(x for x in await self.get(f"pos/sessions?{q}") if x["status"] == "open" and (not self.till or x["register"] == self.till))
        self.session = s["id"]
        if self.device:
            self.every(600, f"pos/offline/bundle?{q}")
            await self.step(self.get(f"pos/offline/bundle?{q}"))

    def pay(self, total, cash_only=False):
        total, r = fils(total), self.rnd.random()
        ref = f"LT{self.rnd.randrange(10**8):08d}"
        if total == 0:
            return []
        if cash_only or r < .4:
            return [{"method": "cash", "amount": str(total), "reference": ""}]
        if r < .9 or total < 1:
            return [{"method": "knet", "amount": str(total), "reference": ref}]
        half = fils(total / 2)
        return [{"method": "cash", "amount": str(half), "reference": ""}, {"method": "knet", "amount": str(total - half), "reference": ref}]

    async def charge(self, cart, quote, **extra):
        mark = f"lt:{uuid.uuid4().hex[:16]}"
        body = cart | {"payments": self.pay(quote["total"]), "expected_total": quote["total"], "note": mark} | extra
        said = dict(how="till", mark=mark, tenant=self.co["id"], total=quote["total"])
        try:
            inv = await self.post("pos/checkout", body, action="POST pos/checkout")
        except (Broken, Stopped):
            self.desk.sale(**said, id=None, ok=False)
            raise
        self.desk.sale(**said, id=inv["id"], ok=True)
        await asyncio.gather(*(self.step(self.get(p)) for p in self.after_sale()))        # what the page asks for again after a sale
        return inv

    def after_sale(self):
        return [f"pos/sessions?branch_id={self.branch}"]

    async def give_back(self):
        """A customer returns one line of an invoice of today, with the manager's card."""
        found = await self.get(f"pos/invoices?branch_id={self.branch}&date={self.business_day()}")
        rows = found if isinstance(found, list) else found.get("results", [])
        await self.think(10)
        for row in self.rnd.sample(rows, min(3, len(rows))):
            inv = await self.get(f"pos/invoices/{row['id']}")
            if inv["credit_notes"] or D(inv["discount_total"]) or inv["is_credit"] or not inv["lines"] or not inv["payments"]:
                continue
            ln = self.rnd.choice(inv["lines"])
            await self.think(15)
            await self.post(f"pos/invoices/{inv['id']}/credit-notes", {
                "lines": [{"invoice_line_id": ln["id"], "amount": ln["line_total"], "restock_qty": str(ln["qty"]) if ln["product_id"] else "0"}], "reason": "اختبار: مرتجع",
                "refund": {"method": "cash", "amount": ln["line_total"], "reference": ""}}, headers=self.card())
            return

    def card(self):
        """The manager's card, scanned at the till. Its number was printed by the owner before the day began."""
        mine = [m["card"] for m in self.co["people"] if m.get("card") and m["branch"] in (self.branch, None)]
        return {"X-Manager-Card": self.rnd.choice(mine)} if mine else {}

    async def new_customer(self):
        n = self.rnd.randrange(5000, 9999)
        return await self.post("customers", {"full_name": f"عميل جديد {n}", "phone": f"9650{self.co['n']:03d}{n:04d}", "add_self": True}, key=False)

    async def customer(self):
        """Looks a customer up by the end of their number, as at a real desk; adds them when they are new."""
        if self.rnd.random() < .06:
            got = await self.step(self.new_customer())
            if got:
                return got["id"]
        i = self.rnd.randrange(len(self.co["customers"]))
        for digits in (f"{(i + 1):04d}"[:2], f"0{self.co['n']:03d}{(i + 1):04d}"):
            found = await self.get(f"customers?q={digits}")
            await self.think(1.5)
        cid = found[0]["id"] if found else self.co["customers"][i]
        await self.step(self.get(f"customers/{cid}/wallet"))
        return cid

    async def close(self):
        if not self.session:
            return
        r = await self.step(self.get(f"pos/sessions/{self.session}/report"))
        held = await self.get(f"pos/drawer?branch_id={self.branch}")
        await asyncio.sleep(self.rnd.uniform(2, 20) / self.desk.pace)
        # most drawers agree; a few are short by a coin, which a manager must then accept
        counted = D(held["held"]) - (D("0.250") if self.rnd.random() < .08 and D(held["held"]) > 1 else 0)
        done = await self.post(f"pos/sessions/{self.session}/close", {"counted_cash": str(counted), "notes": ""}, key=False)
        if done["variance_status"] == "pending":
            self.co.setdefault("variances", []).append((self.branch, self.session))
        await self.step(self.get(f"pos/sessions/{self.session}/report"))
        self.session = None
        return r

    # ---------- without internet
    async def offline_sales(self, count, gap):
        """The line drops: the till sells from its own copy, signs each receipt, and says nothing until the line is back."""
        out = []
        for _ in range(count):
            items = self.rnd.sample(self.co["products"], min(len(self.co["products"]), self.rnd.choice([1, 2, 3, 4])))
            lines, total = [], D(0)
            for pid, _, price, _ in items:
                qty = self.rnd.choice([1, 1, 1, 2])
                lines.append({"product_id": pid, "qty": str(qty), "unit_price": price, "discount": "0"})
                total += D(price) * qty
            self.seq = (self.seq or 0) + 1
            total = fils(total)
            payload = {"uuid": str(uuid.uuid4()), "seq": self.seq, "created_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "lines": lines, "total": str(total),
                       "payments": self.pay(total), "customer_id": None, "beneficiary_id": None, "coupon_code": "", "redeem_points": 0, "tip": "0", "tip_staff_id": None}
            text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            out.append({"payload": payload, "signature": hmac.new(self.device["secret"].encode(), text.encode(), hashlib.sha256).hexdigest()})
            if gap:
                await self.think(gap)
        return out

    async def send_queue(self, queue):
        """The line is back: fifty receipts at a time, in order, sent again when no answer came."""
        for at in range(0, len(queue), 50):
            part = queue[at:at + 50]
            said = [dict(how="offline", uuid=x["payload"]["uuid"], tenant=self.co["id"], total=x["payload"]["total"]) for x in part]
            left = {x["payload"]["uuid"]: x for x in part}
            for go in range(60):
                try:
                    r = await self.call("POST", "pos/offline/sync", {"device_id": self.device["id"], "sales": list(left.values())}, action=f"POST pos/offline/sync x{len(part)}", tries=1)
                except (Broken, Refused):
                    await asyncio.sleep(30 if go else self.rnd.uniform(1, 30))          # each till's own clock: every 30 s, not all in the same second
                    continue
                for x in r["results"]:
                    left.pop(x["uuid"], None)
                    if x.get("rejected"):
                        self.desk.bugs.write(f"{self.desk.phase} {self.me['email']} offline receipt rejected {x}\n")
                if not left:
                    break
                if not r["results"]:
                    await asyncio.sleep(30 if go else self.rnd.uniform(1, 30))          # not our turn: the till asks again on its own clock
            for s in said:
                self.desk.sale(**s, ok=s["uuid"] not in left)

    async def line_drops(self):
        if not self.device or self.co["kind"] != "shop":
            return
        await self.send_queue(await self.offline_sales(self.rnd.randint(4, 12), 40))


class ShopCashier(Till):
    role = "cashier"

    def after_sale(self):
        b = self.branch
        return [f"pos/sessions?branch_id={b}", f"retail/products?till=true&page_size=12&favorite=true&branch_id={b}", *([f"pos/held?branch_id={b}"] if self.has("held_sales") else [])]

    async def shift(self):
        await self.sign_in()
        await self.open()
        if self.has("held_sales"):
            self.every(30, f"pos/held?branch_id={self.branch}")
        await self.step(self.get(f"retail/products?till=true&page_size=60&branch_id={self.branch}"))
        await self.step(self.get("retail/categories"))
        await self.mix([(88, self.sell), (4, self.sell_and_hold if self.has("held_sales") else self.sell), (3, self.give_back), (2, self.swap if self.has("exchanges") else self.sell), (2, self.look), (1, self.line_drops)], 105)      # with ~45 s at the counter: a sale every 2.5 minutes
        await self.close()

    async def basket(self, n):
        """Each scan asks for the product, then the new cart is priced again."""
        lines, quote = [], None
        for pid, code, _, _ in self.rnd.sample(self.co["products"], n):
            if self.rnd.random() < .12:
                await self.step(self.get(f"retail/products?till=true&page_size=12&branch_id={self.branch}&q={pid % 97}", action="GET till search"))
                await self.think(3)
            r = await self.get(f"retail/scan?branch_id={self.branch}&code={code}")
            assert r["product"]["id"] == pid, "the scan answered another product"
            lines.append({"product_id": pid, "qty": str(self.rnd.choice([1, 1, 1, 1, 2, 3])), "discount": "0"})
            await asyncio.sleep(.15)
            quote = await self.post("pos/quote", self.cart(lines), key=False)
            await self.think(3)
        return lines, quote

    def cart(self, lines, customer=None):
        return {"branch_id": self.branch, "customer_id": customer, "coupon_code": "", "redeem_points": 0, "lines": lines}

    async def sell(self):
        lines, quote = await self.basket(min(self.rnd.choice([1, 2, 2, 3, 3, 4, 5, 6, 8, 12]), len(self.co["products"])))
        cust = await self.customer() if self.rnd.random() < .12 else None
        if self.rnd.random() < .05:
            lines[0]["discount"] = str(fils(D(quote["lines"][0]["total"]) * D("0.05")))
            cust = cust or None
        if cust or lines[0]["discount"] != "0":
            quote = await self.post("pos/quote", self.cart(lines, cust), key=False)
        await self.think(20)       # bagging, and the customer finds the money
        await self.charge(self.cart(lines, cust), quote)

    async def sell_and_hold(self):
        """The customer forgot something: the cart is put aside, another is served, then the first comes back."""
        lines, quote = await self.basket(3)
        held = await self.post(f"pos/held?branch_id={self.branch}", {"cart": {"lines": lines, "customer": None, "note": ""}, "total": quote["total"]})
        await self.sell()
        await self.post(f"pos/held/{held['id']}/resume")
        quote = await self.post("pos/quote", self.cart(lines), key=False)
        await self.charge(self.cart(lines), quote)

    async def swap(self):
        """An exchange: one piece of a fresh sale goes back, another leaves."""
        lines, quote = await self.basket(2)
        inv = await self.charge(self.cart(lines), quote)
        await self.think(20)
        inv = await self.get(f"pos/invoices/{inv['id']}")
        old = inv["lines"][0]
        new = [{"product_id": self.rnd.choice(self.co["products"])[0], "qty": "1", "discount": "0"}]
        q = await self.post("pos/quote", self.cart(new), key=False)
        due = max(D(q["total"]) - D(old["line_total"]), D(0))
        mark = f"lt:{uuid.uuid4().hex[:16]}"
        said = dict(how="till", mark=mark, tenant=self.co["id"], total=q["total"])
        try:
            r = await self.post(f"pos/invoices/{inv['id']}/exchange", {"returns": [{"invoice_line_id": old["id"], "amount": old["line_total"], "restock_qty": str(old["qty"])}], "reason": "اختبار: تبديل",
                                "cart": self.cart(new) | {"payments": self.pay(due), "expected_total": q["total"], "note": mark}, "leftover": "cash"}, headers=self.card())
        except (Broken, Stopped):
            self.desk.sale(**said, id=None, ok=False)
            raise
        self.desk.sale(**said, id=r["id"], ok=True)

    async def look(self):
        await self.get(f"pos/invoices?branch_id={self.branch}&date={self.business_day()}")
        await self.get(f"pos/sessions/{self.session}/report")


class Reception(Till):
    """A salon's desk: today's bookings on the screen, people arriving, services sold with the person who did them."""
    role = "reception"

    async def shift(self):
        await self.sign_in()
        await self.open()
        self.every(30, f"booking/appointments?branch_id={self.branch}")
        await asyncio.gather(*(self.step(self.get(p)) for p in ("catalog/categories", "catalog/services", "loyalty/plans", f"inventory/products?branch_id={self.branch}", f"staff?branch_id={self.branch}")))
        self.mine = []
        await self.mix([(38, self.walk_in), (30, self.book), (24, self.serve_booking), (3, self.give_back), (5, self.look)], 200)
        await self.close()

    def work(self):
        return self.rnd.choice(self.co["services"]), self.rnd.choice(self.co["staff"][str(self.branch)])

    async def bill(self, lines, customer=None, appointment=None):
        cart = {"branch_id": self.branch, "customer_id": customer, "appointment_id": appointment, "coupon_code": "", "redeem_points": 0, "lines": lines}
        q = await self.post("pos/quote", {k: v for k, v in cart.items() if k != "appointment_id"}, key=False)
        await self.think(8)
        if self.rnd.random() < .25:
            lines.append({"product_id": self.rnd.choice(self.co["products"])[0], "qty": "1", "discount": "0"})
            q = await self.post("pos/quote", {k: v for k, v in cart.items() if k != "appointment_id"}, key=False)
        await self.think(20)
        return await self.charge(cart, q)

    async def walk_in(self):
        cust = await self.customer() if self.rnd.random() < .75 else None
        lines = []
        for _ in range(self.rnd.choice([1, 1, 2])):
            (sid, _), staff = self.work()
            lines.append({"service_id": sid, "qty": "1", "discount": "0", "staff_id": staff})
        await self.bill(lines, cust)

    async def book(self):
        cust = await self.customer()
        (sid, minutes), staff = self.work()
        await self.get(f"staff/{staff}/schedule")
        at = datetime.now(KUWAIT) + timedelta(days=self.rnd.choice([0, 0, 1, 1, 2, 3, 5]), minutes=self.rnd.randrange(30, 600, 15))
        await self.think(15)
        a = await self.post("booking/appointments", {"branch_id": self.branch, "starts_at": at.replace(second=0, microsecond=0).isoformat(), "items": [{"service_id": sid, "staff_id": staff}],
                                                     "customer_id": cust, "source": "reception", "notes": ""})
        await self.step(self.get(f"booking/appointments?branch_id={self.branch}&date={at.date()}"))
        self.mine.append((a["id"], sid, staff, cust))

    async def serve_booking(self):
        if not self.mine:
            return await self.book()
        aid, sid, staff, cust = self.mine.pop(0)
        if self.rnd.random() < .1:
            return await self.post(f"booking/appointments/{aid}/status", {"status": "cancelled", "reason": "اختبار"}, key=False)
        for s in ("arrived", "in_service"):
            await self.post(f"booking/appointments/{aid}/status", {"status": s}, key=False)
            await self.think(30)
        await self.bill([{"service_id": sid, "qty": "1", "discount": "0", "staff_id": staff}], cust, aid)

    async def look(self):
        await self.get(f"pos/invoices?branch_id={self.branch}&date={self.business_day()}")
        await self.get("customers?q=%D8%B9%D9%85%D9%8A%D9%84")
        await self.get(f"pos/sessions/{self.session}/report")


# ---------- goods
class Goods(Bot):
    """Buying and stock, shared by the storekeeper, the branch manager and the owner of a one-branch company."""
    def some(self, lo, hi):
        ps = self.co["products"]
        return self.rnd.sample(ps, min(len(ps), self.rnd.randint(lo, hi)))

    def a_branch(self):
        return self.branch or self.rnd.choice(self.co["branches"])

    async def purchase(self):
        """Goods with their invoice in one step, half of them paid at once by transfer; the others are paid later or partly sent back."""
        b = self.a_branch()
        await self.get("inventory/suppliers")
        await self.think(20)
        items = self.some(3, 15)
        g = await self.post("inventory/purchases", {"branch_id": b, "supplier_id": self.rnd.choice(self.co["suppliers"]), "supplier_ref": f"LT-{uuid.uuid4().hex[:10]}", "pay": self.rnd.choice(["later", "transfer"]),
                                                    "reference": "LTPAY", "lines": [{"product_id": p[0], "qty": str(self.rnd.randint(6, 48)), "unit_cost": p[3]} for p in items]})
        await self.think(20)
        bill = g.get("bill")
        if bill and D(bill["balance"]) > 0 and self.rnd.random() < .6:
            await self.post(f"inventory/bills/{bill['id']}/payments", {"amount": str(fils(D(bill["balance"]) / self.rnd.choice([1, 1, 2]))), "method": "transfer", "reference": "LTPAY"})
        if self.has("purchase_orders") and self.rnd.random() < .25:
            r = await self.get(f"purchasing/receipts/{g['id']}")
            await self.post("purchasing/returns", {"receipt_id": g["id"], "reason": "اختبار: تالف", "lines": [{"line_id": r["lines"][0]["id"], "qty": "1"}]})

    async def order(self):
        """The long way: an order, someone's approval, then the goods arrive, a part first."""
        if not self.has("purchase_orders"):
            return await self.purchase()
        b = self.a_branch()
        await self.get(f"retail/reorder?branch_id={b}")
        await self.think(30)
        o = await self.post("purchasing/orders", {"branch_id": b, "supplier_id": self.rnd.choice(self.co["suppliers"]), "lines": [{"product_id": p[0], "qty": str(self.rnd.randint(6, 60)), "unit_cost": p[3]} for p in self.some(4, 20)]})
        o = await self.post(f"purchasing/orders/{o['id']}/submit")
        if o["status"] != "approved":
            self.co.setdefault("orders", []).append(o["id"])
            for _ in range(20):
                await self.think(30)
                o = await self.get(f"purchasing/orders/{o['id']}")
                if o["status"] == "approved" or self.desk.closing.is_set():
                    break
            if o["status"] != "approved":
                return
        for part in (D("0.5"), D(1)):
            lines = [{"line_id": x["id"], "qty": str((D(x["left"]) * part).quantize(D(1), ROUND_HALF_UP))} for x in o["lines"] if (D(x["left"]) * part).quantize(D(1), ROUND_HALF_UP) > 0]
            if not lines:
                break
            await self.think(20)
            o = await self.post(f"purchasing/orders/{o['id']}/receive", {"lines": lines, "supplier_ref": f"LT-{uuid.uuid4().hex[:10]}", "pay": "later"})

    async def count(self):
        """A count of a few shelves with a scanner, sent every few seconds, then approved by someone who may."""
        if not self.has("stocktaking"):
            return await self.shelves()
        b, items = self.a_branch(), self.some(10, 30)
        c = await self.post("stock/counts", {"branch_id": b, "scope": "products", "blind": True, "product_ids": [p[0] for p in items], "size": len(items)})
        for at in range(0, len(items), 8):
            levels = await self.get(f"stock/counts/{c['id']}") if at == 0 else None      # the screen itself
            del levels
            await self.think(8)
            await self.post(f"stock/counts/{c['id']}/entries", {"entries": [{"client_id": str(uuid.uuid4()), "product_id": p[0], "qty": str(self.rnd.randint(280, 900))} for p in items[at:at + 8]]}, key=False)
        await self.post(f"stock/counts/{c['id']}/submit")
        self.co.setdefault("counts", []).append((b, c["id"]))

    async def transfer(self):
        if not self.has("stock_transfers") or len(self.co["branches"]) < 2:
            return await self.purchase()
        a, b = self.rnd.sample(self.co["branches"], 2)
        t = await self.post("stock/transfers", {"from_branch_id": a, "to_branch_id": b, "note": "", "lines": [{"product_id": p[0], "qty": str(self.rnd.randint(1, 6))} for p in self.some(2, 8)]})
        self.co.setdefault("transfers", []).append((a, t["id"]))
        for step in ("send", "receive"):
            for _ in range(20):
                if t["status"] in (("approved",) if step == "send" else ("sent",)):
                    break
                await self.think(30)
                if self.desk.closing.is_set():
                    return
                t = await self.get(f"stock/transfers/{t['id']}")
            else:
                return
            await self.think(20)
            t = await self.post(f"stock/transfers/{t['id']}/{step}")

    async def shelves(self):
        b = self.a_branch()
        if self.has("product_catalogue"):
            await self.get(f"stock/levels?branch_id={b}")
            await self.get("stock/alerts")
        else:
            await self.get(f"inventory/products?branch_id={b}")
        await self.get(f"inventory/moves?branch_id={b}&product_id={self.rnd.choice(self.co['products'])[0]}")

    # ---------- what waits for a second person
    async def approvals(self, branch=None):
        co = self.co
        if self.has("management_app"):
            await self.get("manage/approvals")
        for box, path, may in (("transfers", "stock/transfers/{}/approve", branch), ("counts", "stock/counts/{}/approve", branch), ("variances", "pos/sessions/{}/approve", branch)):
            for x in [x for x in co.get(box, []) if may in (None, x[0])][:5]:
                co[box].remove(x)
                await self.step(self.post(path.format(x[1]), key=box != "variances"))
        if branch is None:
            for oid in co.get("orders", [])[:5]:
                co["orders"].remove(oid)
                await self.step(self.post(f"purchasing/orders/{oid}/approve"))


class Storekeeper(Goods):
    role = "store"

    async def shift(self):
        await self.sign_in()
        self.every(60, "alerts/unread")
        salon = self.co["kind"] == "salon"
        await self.mix([(3, self.purchase), (1, self.shelves)] if salon else [(4, self.purchase), (3, self.order), (2, self.count), (3, self.transfer), (3, self.shelves)], 240)


class BranchManager(Goods):
    role = "manager"

    async def shift(self):
        await self.sign_in()
        self.every(60, "alerts/unread")
        await self.mix([(5, self.watch), (4, lambda: self.approvals(self.branch)), (1, self.purchase), (2, self.day)], 240)
        await asyncio.sleep(25 + self.rnd.random() * 10)          # the drawers are being counted; the differences wait for them
        await self.step(self.approvals(self.branch))
        await self.step(self.day())

    async def watch(self):
        await asyncio.gather(*([self.get(f"manage/summary?branch_id={self.branch}")] if self.has("management_app") else []), self.get(f"pos/sessions?branch_id={self.branch}"), self.get("alerts"))

    async def day(self):
        t = self.business_day()
        await self.get(f"reports/sales?branch_id={self.branch}&from={t}&to={t}")
        await self.get("commissions")


# ---------- the office
class Office(Bot):
    async def reports(self, codes, days=30):
        t = self.today()
        for c in codes:
            await self.step(self.get(f"reports/retail/{c}?from={t - timedelta(days=days)}&to={t}", action=f"GET reports/retail/{c}"))
            await self.think(10)


class Accountant(Office):
    role = "accountant"
    accounts = None

    async def shift(self):
        await self.sign_in()
        e = self.co["entity"]
        self.accounts = await self.get(f"accounting/accounts?legal_entity_id={e}")
        await self.mix([(5, self.expense), (4, self.entry), (3, self.read), (2, self.check), (1, self.knet), (1, self.month_end)], 240)

    def account(self, kind):
        rows = [a for a in self.accounts if a.get("type") == kind and a.get("is_active", True) and a.get("is_postable", True)]
        return self.rnd.choice(rows)

    async def expense(self):
        await self.get(f"accounting/expenses?legal_entity_id={self.co['entity']}")
        await self.think(20)
        await self.post(f"accounting/expenses?legal_entity_id={self.co['entity']}", {"branch_id": self.rnd.choice(self.co["branches"]), "expense_date": str(self.today()), "account_id": self.pick_expense(),
                        "description": "اختبار: مصروف", "amount": str(fils(self.rnd.uniform(2, 90))), "paid_from": self.rnd.choice(["bank", "accrued"]), "reference": f"LT{self.rnd.randrange(10**8)}"})

    def pick_expense(self):
        return next((a["id"] for a in self.rnd.sample(self.accounts, len(self.accounts)) if a["code"].startswith("6") and not a.get("is_group")), self.accounts[-1]["id"])

    async def entry(self):
        e = self.co["entity"]
        await self.get(f"accounting/journal-entries?legal_entity_id={e}")
        await self.think(30)
        a, b, amount = self.pick_expense(), self.pick_expense(), str(fils(self.rnd.uniform(1, 200)))
        if a == b:
            return
        await self.post("accounting/journal-entries", {"legal_entity_id": e, "entry_date": str(self.today()), "memo": "اختبار", "branch_id": None,
                        "lines": [{"account_id": a, "debit": amount, "credit": "0"}, {"account_id": b, "debit": "0", "credit": amount}]})

    async def read(self):
        e, t = self.co["entity"], self.today()
        await self.get(f"accounting/trial-balance?legal_entity_id={e}&from={t.replace(day=1)}&to={t}")
        await self.think(20)
        if self.has("retail_accounting"):
            await self.get(f"accounting/account-ledger?legal_entity_id={e}&account_id={self.rnd.choice(self.accounts)['id']}&from={t.replace(day=1)}&to={t}")
        await self.get(f"accounting/treasury?legal_entity_id={e}")
        await self.step(self.get("inventory/payables"))

    async def check(self):
        if not self.has("retail_accounting"):
            return await self.read()
        r = await self.get(f"accounting/books-check?legal_entity_id={self.co['entity']}")
        if json.dumps(r).count('"check"'):
            self.desk.bugs.write(f"{self.desk.phase} BOOKS {self.co['slug']} {json.dumps(r, ensure_ascii=False)[:500]}\n")

    async def knet(self):
        t = self.today()
        await self.get(f"accounting/settlements?legal_entity_id={self.co['entity']}")
        await self.post(f"accounting/settlements?legal_entity_id={self.co['entity']}", {"channel": "knet", "settled_on": str(t), "gross": "5.000", "fees": "0.100", "reference": f"LT{self.rnd.randrange(10**8)}"})

    async def month_end(self):
        """The heavy hour of the month: every statement, the ledger and the company's checks."""
        e, t = self.co["entity"], self.today()
        for p in (f"accounting/trial-balance?legal_entity_id={e}&from={t.replace(day=1)}&to={t}", f"accounting/income-statement?legal_entity_id={e}&from={t.replace(month=1, day=1)}&to={t}",
                  f"accounting/balance-sheet?legal_entity_id={e}&as_of={t}", *([] if not self.has("retail_accounting") else [f"accounting/cash-flow?legal_entity_id={e}&from={t.replace(month=1, day=1)}&to={t}",
                  f"accounting/books-check?legal_entity_id={e}", f"accounting/cost-check?legal_entity_id={e}"])):
            await self.step(self.get(p))
            await self.think(8)
        if self.has("retail_reports"):
            await self.reports(["stock_value", "stock_turnover", "sales_by_product", "profit_net", "supplier_balances"])


class Owner(Office, Goods):
    role = "owner"

    async def shift(self):
        await self.sign_in()
        await self.home()
        self.every(60, f"reports/branches?from={self.business_day()}&to={self.business_day()}")
        self.every(60, "alerts/unread")
        alone = len(self.co["branches"]) == 1
        work = [(5, self.home), (3, self.long_reports), (4, self.approvals), (1, self.pay_staff)]
        await self.mix(work + ([(3, self.purchase), (1, self.count if self.co["kind"] == "shop" else self.shelves)] if alone else []), 200)
        await asyncio.sleep(30 + self.rnd.random() * 10)
        await self.step(self.approvals())
        await self.step(self.home())

    async def home(self):
        await asyncio.gather(*(self.step(self.get(p)) for p in ("alerts", f"reports/branches?from={self.business_day()}&to={self.business_day()}", *(["manage/summary"] if self.has("management_app") else []), *(["insights"] if self.has("insights") else []))))

    async def long_reports(self):
        t = self.business_day()
        await self.step(self.get(f"reports/sales?from={t - timedelta(days=30)}&to={t}"))
        if self.has("retail_reports"):
            await self.reports(self.rnd.sample(["sales_daily", "sales_by_product", "sales_by_cashier", "sales_by_payment", "stock_now", "stock_slow", "profit_net", "purchases_by_supplier", "sales_by_customer"], 2))

    async def month_end(self):
        await self.long_reports()
        await self.home()

    async def pay_staff(self):
        if self.co["kind"] == "shop":
            return await self.home()
        rows = await self.get("commissions")
        await self.think(20)
        owed = [r for r in rows if D(r["balance"]) > 1]
        if owed:
            r = self.rnd.choice(owed)
            branch = next(b for b in self.co["branches"] if r["staff_id"] in self.co["staff"][str(b)])
            await self.post(f"staff/{r['staff_id']}/payout", {"amount": str(fils(D(r["balance"]) / 2)), "reference": "LTPAY", "branch_id": branch, "method": "bank"})


class Visitor(Bot):
    """Someone at home with the salon's booking page open: reads the menu and looks for a free time. (Booking needs a WhatsApp code, which is off.)"""
    role = "visitor"

    async def shift(self):
        while not self.desk.closing.is_set():
            await self.wait(150)
            if self.desk.closing.is_set():
                break
            await self.step(self.look())

    async def look(self):
        self.ip = f"100.127.{self.rnd.randrange(250)}.{self.rnd.randrange(250)}"
        await self.get("app/catalog")
        await self.think(20)
        for _ in range(2):
            s = self.rnd.choice(self.co["services"])
            await self.get(f"app/slots?branch_id={self.rnd.choice(self.co['branches'])}&service_id={s[0]}&date={self.today() + timedelta(days=self.rnd.randint(1, 5))}")
            await self.think(10)


class Snoop(Bot):
    """An owner who tries other companies' doors all day long: their address, their number, their papers. Every door must stay shut, busy hour or not."""
    role = "snoop"

    async def shift(self):
        await self.sign_in()
        mine = await self.get("pos/invoices?branch_id=%d" % self.co["branches"][0])
        self.own = {x["id"] for x in (mine if isinstance(mine, list) else mine.get("results", []))}
        while not self.desk.closing.is_set():
            await self.think(20)
            other = self.rnd.choice([c for c in self.desk.world if c["id"] != self.co["id"]])
            for what, path, headers in (
                    ("invoice by number", f"pos/invoices/{self.rnd.randrange(1, 50000)}", {}),
                    ("their branch", f"pos/invoices?branch_id={other['branches'][0]}", {}),
                    ("their stock", f"stock/levels?branch_id={other['branches'][0]}", {}),
                    ("their books", f"accounting/trial-balance?legal_entity_id={other['entity']}&from={self.today()}&to={self.today()}", {}),
                    ("their customer", f"customers/{self.rnd.choice(other['customers'])}", {}),
                    ("their name on my request", f"pos/invoices?branch_id={other['branches'][0]}", {"X-Tenant": str(other["id"])}),
                    ("their address", f"pos/invoices?branch_id={other['branches'][0]}", {"Host": f"{other['slug']}.{DOMAIN}", "X-Tenant": str(other["id"])})):
                try:
                    r = await self.get(path, headers=headers, action=f"snoop {what}")
                except (Refused, Broken):
                    continue
                if what == "invoice by number" and any(p["id"] in self.co["branches"] for p in [{"id": r.get("branch_id", r.get("branch"))}]):
                    continue            # by chance one of our own
                self.desk.leaks += 1
                self.desk.bugs.write(f"LEAK {self.co['slug']} saw {what} {path} of {other['slug']}: {json.dumps(r, ensure_ascii=False)[:300]}\n")


def crew(desk, co) -> list[Bot]:
    """Everyone who works in one company."""
    out = [Snoop(desk, co, co["people"][0])] if co["n"] % 30 in (2, 13) else []
    for p in co["people"]:
        if p["role"] == "owner":
            out.append(Owner(desk, co, p))
        elif p["role"] == "accountant":
            out.append(Accountant(desk, co, p))
        elif p["role"] == "inventory_officer":
            out.append(Storekeeper(desk, co, p))
        elif p["role"] == "branch_manager":
            out.append(BranchManager(desk, co, p, p["branch"]))
    for b in co["branches"]:
        cashiers = [p for p in co["people"] if p["role"] == "cashier" and p["branch"] == b]
        tills = co["tills"][str(b)] or [None]
        for p, till in zip(cashiers, tills):
            bot = (ShopCashier if co["kind"] == "shop" else Reception)(desk, co, p, b, till)
            bot.device = co.get("devices", {}).get(f"{b}:{till or 0}")
            out.append(bot)
    if co["kind"] == "salon":
        out.append(Visitor(desk, co, {"email": f"visitor@{co['slug']}", "pin": False, "totp": ""}))
    return out
