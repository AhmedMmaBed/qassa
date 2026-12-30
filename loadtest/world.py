"""The invented world: 150 companies, 1 to 10 branches each, the same every time (fixed seed). Plain data only, shared by the
seeder and the bots. Every name, address, phone number and barcode here is made up and cannot belong to anyone:
- company addresses start with "lt-" and the accounts end with @loadtest.invalid (a domain that can never exist, RFC 2606);
- phone numbers are 965 0xxx xxxx: no Kuwaiti number starts with 0;
- barcodes start with 2, the range kept for a shop's own use."""
import random
from dataclasses import dataclass, field

SEED = 20261229
PREFIX, DOMAIN, MARK = "lt-", "loadtest.invalid", "شركة اختبار"
# how many companies have 1, 2, … 10 branches: many small, a few large
SIZES = {1: 70, 2: 32, 3: 18, 4: 10, 5: 7, 6: 5, 7: 3, 8: 2, 9: 1, 10: 2}
SHOPS = ["grocery", "minimarket", "convenience", "supermarket", "stationery", "cosmetics", "toys", "home_supplies"]
SALONS = [("kids_salon", "kids"), ("mens_salon", "men"), ("womens_salon", "women")]


@dataclass
class Company:
    n: int
    kind: str            # shop | salon
    activity: str
    btype: str
    plan: str
    branches: int
    tills: list = field(default_factory=list)      # tills in each branch
    products: int = 0
    services: int = 0
    customers: int = 0
    history: int = 0     # past sales in each branch

    @property
    def slug(self):
        return f"{PREFIX}{self.n:03d}"

    def email(self, role, branch=0, i=0):
        return f"{role}{f'-b{branch}' if branch else ''}{f'-{i}' if i else ''}@{self.slug}.{DOMAIN}"


def companies(count=150) -> list[Company]:
    rnd = random.Random(SEED)
    sizes = [b for b, n in SIZES.items() for _ in range(n)]
    rnd.shuffle(sizes)
    out = []
    for n, b in enumerate(sizes, start=1):
        r = random.Random(f"{SEED}:{n}")
        if n % 2:
            c = Company(n, "shop", r.choice(SHOPS), "retail", "shop-basic" if b == 1 else "shop-pro" if b <= 3 else "shop-chains", b)
            c.tills = [1 if b == 1 else r.choice([1, 1, 2, 2, 3]) for _ in range(b)]
            c.products = r.choice([150, 300, 300, 500]) if b == 1 else r.choice([500, 800, 1200]) if b <= 3 else r.choice([1500, 2500])
        else:
            act, bt = r.choice(SALONS)
            c = Company(n, "salon", act, bt, "basic" if b == 1 else "pro" if b <= 3 else "chains", b, [1] * b)
            c.products, c.services = r.choice([10, 20, 40]), r.choice([12, 18, 30])
        c.customers = r.choice([80, 150, 300]) * (1 if b == 1 else 2 if b <= 3 else 5)
        c.history = r.choice([60, 90, 120]) if b <= 3 else r.choice([120, 180])
        out.append(c)
    return out[:count]


def phone(company: int, i: int) -> str:
    """965 0CCC IIII, C the company and I the person."""
    return f"9650{company:03d}{i:04d}"


def ean13(first12: str) -> str:
    return first12 + str(-sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(first12)) % 10)


def barcode(company: int, i: int) -> str:
    return ean13(f"2{company:04d}{i:07d}")
