"""Fills an empty isolated copy with the invented companies of world.py. Run through `loadtest/stack.sh app python ../loadtest/seed.py`.

It refuses to run anywhere else: see guard(). It lives outside backend/, so it is never part of the image a server runs."""
import argparse
import json
import multiprocessing as mp
import os
import random
import sys
import time
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "backend"), str(HERE)]
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "qassa.settings")
import world  # noqa: E402

WORDS = ["حليب", "خبز", "عصير", "أرز", "سكر", "شاي", "قهوة", "زيت", "معجون", "شامبو", "دفتر", "قلم", "لعبة", "كوب", "صابون", "بسكويت", "ماء", "جبن", "عسل", "تمر"]
SERVICES = ["قص", "سشوار", "صبغة", "تنظيف بشرة", "حلاقة", "مانيكير", "مساج", "ضفائر", "تسريحة", "ماسك"]
NAMES = ["نورة", "ريم", "دانة", "أحمد", "خالد", "يوسف", "منى", "سارة", "هدى", "علي"]


def guard():
    """Only an isolated copy made by stack.sh, never a running site."""
    from django.conf import settings
    from apps.tenancy.models import Tenant
    db = settings.DATABASES["default"]
    why = [text for ok, text in [
        (os.environ.get("LOADTEST_ISOLATED") == "yes", "LOADTEST_ISOLATED is not set"),
        (settings.ENVIRONMENT in {"development", "test", "staging"}, f"environment is {settings.ENVIRONMENT}"),
        (db["NAME"].startswith("loadtest"), "the database is not called loadtest…"),
        (db["HOST"] in {"127.0.0.1", "localhost"}, "the database is on another machine"),
        (settings.TENANT_BASE_DOMAIN.endswith(".invalid"), f"companies would live under {settings.TENANT_BASE_DOMAIN}"),
        (not Tenant.objects.exclude(slug__startswith=world.PREFIX).exists(), "it holds companies that are not ours"),
    ] if not ok]
    if why:
        sys.exit("seed refused: " + "; ".join(why))


def people(c, t, hashes):
    """The company's accounts by role; every password is the same random one of this copy."""
    from apps.identity.models import User
    from apps.tenancy.models import Branch, Membership, MembershipBranch, Role
    from django_otp.plugins.otp_totp.models import TOTPDevice
    roles = {r.key: r for r in Role.objects.all()}
    branches = list(Branch.objects.order_by("id"))
    out = []

    def add(role, email, branch=None, pin=False, limit=0, mfa=False):
        u = User.objects.create(email=email, password=hashes["password"], full_name=email.split("@")[0], mfa_required=mfa)
        m = Membership.objects.create(user=u, tenant=t, role=roles[role], all_branches=branch is None, discount_limit_percent=limit,
                                      pin_hash=hashes["pin"] if pin else "")
        if branch:
            MembershipBranch.objects.create(tenant=t, membership=m, branch=branch)
        key = TOTPDevice.objects.create(user=u, name="authenticator", confirmed=True).key if mfa else ""
        out.append({"role": role, "email": email, "membership": m.id, "branch": branch.id if branch else None, "pin": pin, "totp": key})
        return u, m
    accountant = add("accountant", c.email("accountant"), mfa=True)
    if c.branches >= 2:
        add("inventory_officer", c.email("store"))
    if c.branches >= 4:
        add("finance_manager", c.email("finance"), mfa=True)
    for i, b in enumerate(branches, start=1):
        if c.branches >= 2:
            add("branch_manager", c.email("manager", i), b, limit=100)
        for k in range(1, c.tills[i - 1] + 1):
            add("cashier", c.email("cashier", i, k), b, pin=(i + k + c.n) % 5 != 0, limit=10)
    return branches, out, accountant


def goods(c, rnd, owner, branches):
    from apps.inventory.models import Supplier, Unit
    from apps.inventory.services import products, purchasing
    from apps.inventory.services.units import ensure_units
    ensure_units(["pc"])
    pc = Unit.objects.get(code="pc")
    suppliers = [Supplier.objects.create(name=f"مورد اختبار {i}") for i in range(1, 9)]
    items = []
    for i in range(1, c.products + 1):
        price = D(rnd.choice([150, 250, 350, 450, 500, 750, 950, 1250, 1750, 2500, 3950, 5500, 9900])) / 1000
        data = {"name_ar": f"{rnd.choice(WORDS)} تجريبي {i}", "name_en": f"Test item {i}", "sale_price": price, "default_supplier": rnd.choice(suppliers)}
        if c.kind == "shop":
            data |= {"base_unit": pc, "barcodes": [{"code": world.barcode(c.n, i)}]}
        p = products.save(None, data, user=owner)
        items.append((p, world.barcode(c.n, i) if c.kind == "shop" else "", price, (price * D("0.62")).quantize(D("0.001"))))
    for b in branches:
        for at in range(0, len(items), 200):
            grn = purchasing.receive_goods(branch=b, supplier_id=rnd.choice(suppliers).id, user=owner, notes="opening stock",
                                           lines=[purchasing.ReceiptLineIn(product_id=p.id, qty=D(rnd.randint(300, 900)), unit_cost=cost) for p, _, _, cost in items[at:at + 200]])
            purchasing.record_bill(receipt=grn, supplier_ref=f"LT-{grn.id}", amount=grn.total, user=owner)
    return items, suppliers


def menu(c, rnd, branches):
    from apps.catalog.models import Service, ServiceCategory, ServicePrice
    from apps.catalog.services.pricing import set_price
    from apps.staff.models import StaffBranch, StaffMember, StaffSkill
    services, staff = [], {}
    cats = [ServiceCategory.objects.create(name_ar=f"قسم {i}", name_en=f"Section {i}", business_type=c.btype, sort=i) for i in (1, 2, 3)]
    for i in range(1, c.services + 1):
        s = Service.objects.create(category=rnd.choice(cats), name_ar=f"{rnd.choice(SERVICES)} {i}", name_en=f"Service {i}", duration_minutes=rnd.choice([15, 20, 30, 45, 60]))
        set_price(s, price=D(rnd.choice([3, 4, 5, 6, 8, 12, 20])))
        services.append(s)
    ServicePrice.objects.update(valid_from=date(2026, 1, 1))      # the past sales need a price on their own day
    for b in branches:
        staff[b.id] = []
        for k in range(rnd.randint(3, 6)):
            m = StaffMember.objects.create(full_name_ar=f"{rnd.choice(NAMES)} {b.code}-{k + 1}", commission_percent=rnd.choice([0, 5, 10, 15]))
            StaffBranch.objects.create(staff=m, branch=b)
            StaffSkill.objects.bulk_create([StaffSkill(tenant_id=m.tenant_id, staff=m, service=s) for s in services])
            staff[b.id].append(m)
    return services, staff


def history(c, rnd, t, branches, items, services, staff, customers, days):
    """Past sales through the same service the till uses, spread over the last weeks; then every drawer is counted and closed."""
    from django.utils import timezone
    from apps.catalog.models import ServicePrice
    from apps.pos.models import CashSession, Register
    from apps.pos.services import sales
    from apps.tenancy.models import Membership
    now, made = timezone.now(), 0
    prices = {x.service_id: x.price for x in ServicePrice.objects.all()}
    for bi, b in enumerate(branches):
        tills = list(Register.objects.filter(branch=b)) or [None]
        cashier = Membership.objects.select_related("user", "role").filter(branches=b, role__key="cashier").first()
        shifts = [CashSession.objects.create(branch=b, register=r, opening_float=0, opened_by=cashier.user) for r in tills]
        CashSession.objects.filter(id__in=[s.id for s in shifts]).update(opened_at=now - timedelta(days=days + 1))
        moments = sorted(now - timedelta(minutes=rnd.randint(200, days * 1440)) for _ in range(c.history * len(tills)))
        for k, at in enumerate(moments):
            till, lines, total = tills[k % len(tills)], [], D(0)
            if c.kind == "salon":
                for s in rnd.sample(services, rnd.choice([1, 1, 2])):
                    lines.append(sales.LineIn(service_id=s.id, staff_id=rnd.choice(staff[b.id]).id))
                    total += prices[s.id]
            for p, _, price, _ in rnd.sample(items, min(len(items), rnd.choice([1, 2, 3, 4, 6]) if c.kind == "shop" else rnd.choice([0, 0, 0, 1]))):
                lines.append(sales.LineIn(product_id=p.id, qty=D(rnd.choice([1, 1, 1, 2]))))
                total += price * lines[-1].qty
            data = sales.CheckoutIn(branch=b, lines=lines, customer_id=rnd.choice(customers) if rnd.random() < (.8 if c.kind == "salon" else .15) else None)
            method = rnd.choice(["cash", "knet", "knet"])
            data.payments = [sales.PaymentIn(method, total, "" if method == "cash" else f"LT{k:06d}")]
            sales.checkout(data, user=cashier.user, membership=cashier, offline=sales.OfflineCtx(at=at, ref=f"LT-H-{b.id}-{k}", register_id=till.id if till else None))
            made += 1
        boss = Membership.objects.select_related("user").get(tenant=t, role__key="owner")
        for s in shifts:
            sales.close_session(s, sales.expected_cash(s), boss.user, notes="seed")
    return made


def one(args):
    c, hashes, days = args
    import django
    django.setup()
    from django.db import connection, transaction
    from apps.customers.models import Customer
    from apps.identity.models import User
    from apps.pos.models import Register
    from apps.platform.services.onboarding import BranchSpec, OnboardingSpec, onboard_tenant
    from apps.tenancy.context import tenant_context
    from apps.tenancy.models import LegalEntity, SalonSettings
    began, rnd = time.time(), random.Random(f"{world.SEED}:{c.n}:data")
    with transaction.atomic():
        t = onboard_tenant(OnboardingSpec(tenant_name=f"{world.MARK} {c.n:03d}", owner_email=c.email("owner"), owner_name=f"owner {c.slug}", legal_name_ar=f"{world.MARK} {c.n:03d}",
                                          legal_name_en=f"Load test company {c.n:03d}", business_type=c.btype, activity=c.activity, plan_code=c.plan, subdomain=c.slug,
                                          branches=[BranchSpec(f"فرع {i}", f"B{i}", c.btype, f"Branch {i}") for i in range(1, c.branches + 1)]))
        with tenant_context(t.id):
            owner = User.objects.get(email=c.email("owner"))
            User.objects.filter(id=owner.id).update(password=hashes["password"])
            SalonSettings.objects.update_or_create(tenant=t, defaults={"till_card": True})
            branches, staff_accounts, _ = people(c, t, hashes)
            for i, b in enumerate(branches):
                if c.tills[i] > 1:
                    for k in range(c.tills[i]):
                        Register.objects.create(branch=b, name=f"كاشير {k + 1}")
            Customer.objects.bulk_create([Customer(tenant_id=t.id, full_name=f"عميل اختبار {i}", phone=world.phone(c.n, i), email=f"c{i}@{c.slug}.{world.DOMAIN}") for i in range(1, c.customers + 1)])
            customers = list(Customer.objects.order_by("id").values_list("id", flat=True))
            items, suppliers = goods(c, rnd, owner, branches)
            services, staff = menu(c, rnd, branches) if c.kind == "salon" else ([], {})
            tills = {b.id: list(Register.objects.filter(branch=b).values_list("id", flat=True)) for b in branches}
            entity = LegalEntity.objects.get()
            from apps.tenancy.models import Membership
            owner_m = Membership.objects.get(user=owner, tenant=t)
            out = {"n": c.n, "id": t.id, "slug": t.slug, "kind": c.kind, "plan": c.plan, "entity": entity.id, "branches": [b.id for b in branches], "tills": tills,
                   "people": [{"role": "owner", "email": c.email("owner"), "membership": owner_m.id, "branch": None, "pin": False, "totp": ""}, *staff_accounts],
                   "products": [[p.id, code, str(price), str(cost)] for p, code, price, cost in items], "suppliers": [s.id for s in suppliers],
                   "services": [[s.id, s.duration_minutes] for s in services], "staff": {k: [m.id for m in v] for k, v in staff.items()}, "customers": customers}
    with tenant_context(t.id):
        out["history"] = history(c, rnd, t, branches, items, services, staff, customers, days)
    connection.close()
    print(f"{t.slug} {c.kind:5} {c.plan:11} branches={c.branches:2} products={c.products:4} past sales={out['history']:5} {time.time() - began:5.1f}s", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--companies", type=int, default=150)
    ap.add_argument("--only", type=int, nargs="*", help="company numbers, to try the seeder quickly")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    import django
    django.setup()
    guard()
    from django.contrib.auth.hashers import make_password
    from django.db import connection
    from apps.platform.models import Plan, PlatformSettings
    from apps.platform.services import shop_plans
    from apps.tenancy.models import Tenant
    if Tenant.objects.exists():
        sys.exit("already seeded: start from an empty copy")
    shop_plans.add(show=True)
    PlatformSettings.get()          # made on first use: made here, so that the companies are not seeded one behind another
    Plan.objects.filter(code__in=["basic", "pro", "chains"]).update(is_active=True)
    hashes = {"password": make_password(os.environ["LOADTEST_PASSWORD"]), "pin": make_password(os.environ["LOADTEST_PIN"])}
    connection.close()
    todo = [c for c in world.companies(a.companies) if not a.only or c.n in a.only]
    todo.sort(key=lambda c: -c.branches * (c.history + c.products))
    with mp.get_context("spawn").Pool(a.jobs) as pool:
        done = sorted(pool.imap_unordered(one, [(c, hashes, a.days) for c in todo]), key=lambda x: x["n"])
    path = Path(os.environ["LT_DIR"]) / "world.json"
    path.write_text(json.dumps(done))
    path.chmod(0o600)
    print(f"{len(done)} companies, {sum(len(c['branches']) for c in done)} branches, {sum(len(c['people']) for c in done)} accounts, {sum(c['history'] for c in done)} past sales -> {path}")


if __name__ == "__main__":
    main()
