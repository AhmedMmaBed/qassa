"""A made-up grocery with every retail feature on, and one shop on each smaller shop plan, with goods and opening stock (docs/retail).
Development and staging only, after seed_dev. Same password as the other made-up companies (SEED_PASSWORD on staging)."""
import os
from decimal import Decimal as D

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.features import catalogue
from apps.features.services import manage, resolve
from apps.identity.models import User
from apps.inventory.models import Product
from apps.platform.models import Plan, Subscription
from apps.platform.services import shop_plans
from apps.platform.services.onboarding import BranchSpec, OnboardingSpec, onboard_tenant
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Membership, MembershipBranch, Role

OWNER = "owner@baqala.dev"
# plan, owner, name, activity: exactly what the plan gives, to see the difference between plans
BY_PLAN = [("shop-basic", "owner@basic-shop.dev", "محل الباقة الأساسية", "Basic Plan Shop", "grocery"),
           ("shop-pro", "owner@pro-shop.dev", "محل الباقة الاحترافية", "Pro Plan Shop", "supermarket")]
# the made-up companies of this command and of seed_dev, never another address
DOMAINS = ("baqala.dev", "basic-shop.dev", "pro-shop.dev", "mykids.dev", "gentle.dev", "lamsa.dev", "qassa.dev")
STAFF = [("cashier", "cashier@baqala.dev", True), ("inventory_officer", "store@baqala.dev", True), ("accountant", "accountant@baqala.dev", False)]
# name, barcode (200… = in-store numbers, never a real product), price, cost, quantity, unit
GOODS = [("حليب تجريبي 1 لتر", "Test milk 1 L", "200000000001", "0.450", "0.310", "60", "pc"),
         ("خبز تجريبي", "Test bread", "200000000002", "0.150", "0.090", "40", "pc"),
         ("عصير تجريبي", "Test juice", "200000000003", "0.250", "0.160", "80", "pc"),
         ("أرز تجريبي 5 كيلو", "Test rice 5 kg", "200000000004", "2.750", "2.050", "25", "pc"),
         ("تفاح تجريبي بالوزن", "Test apples by weight", "200000000005", "0.850", "0.520", "30", "kg")]


def ean13(first12: str) -> str:
    return first12 + str(-sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(first12)) % 10)


class Command(BaseCommand):
    help = "Create a made-up grocery with the retail features on (development and staging)."

    def handle(self, *args, **opts):
        if settings.ENVIRONMENT not in {"development", "test", "staging"}:
            self.stderr.write("seed_shop is disabled in production")
            return
        password = os.environ.get("SEED_PASSWORD") or ("Dev-Only-Pass-2026" if settings.ENVIRONMENT != "staging" else "")
        if len(password) < 12:
            raise CommandError("staging requires SEED_PASSWORD (12+ characters)")
        shop_plans.add(show=True)
        with transaction.atomic():
            if User.objects.filter(email=OWNER).exists():
                # a copy seeded before shops had plans of their own
                Subscription.objects.filter(tenant__memberships__user__email=OWNER, plan__business=Plan.Business.SALON).update(plan=Plan.objects.get(code="shop-chains"))
            else:
                self.create(password)
            # copies seeded before the scale button looked at the type of the product
            Product.unscoped.filter(tenant__memberships__user__email__endswith=".dev", name_en="Test apples by weight", type="standard").update(type="weighted")
            for plan, email, ar, en, activity in BY_PLAN:
                if not User.objects.filter(email=email).exists():
                    self.on_plan(plan, email, ar, en, activity, password)
            if settings.ENVIRONMENT == "staging":
                self.follow_password(password)
        self.stdout.write(self.style.SUCCESS("Test shops are ready"))

    def follow_password(self, password):
        """SEED_PASSWORD was changed on a copy that is already seeded: its made-up accounts take the new one."""
        for u in User.objects.filter(email__regex=r"@(" + "|".join(d.replace(".", r"\.") for d in DOMAINS) + ")$"):
            if not u.check_password(password):
                u.set_password(password)
                u.save(update_fields=["password"])

    def on_plan(self, plan, email, ar, en, activity, password):
        t = onboard_tenant(OnboardingSpec(tenant_name=ar, owner_email=email, owner_name="Owner", legal_name_ar=ar, legal_name_en=en, business_type="retail",
                                          activity=activity, owner_password=password, plan_code=plan, branches=[BranchSpec("الرئيسي", "MAIN", "retail", "Main")]))
        with tenant_context(t.id):
            self.goods(User.objects.get(email=email), Branch.objects.get(code="MAIN"))

    def create(self, password):
        t = onboard_tenant(OnboardingSpec(tenant_name="بقالة التجربة", owner_email=OWNER, owner_name="Owner", legal_name_ar="بقالة التجربة", legal_name_en="Test Grocery",
                                          business_type="retail", activity="grocery", owner_password=password, plan_code="shop-chains",
                                          branches=[BranchSpec("الرئيسي", "MAIN", "retail", "Main"), BranchSpec("الفرع الثاني", "B2", "retail", "Second")]))
        with tenant_context(t.id):
            usable = resolve.resolve(t.id).usable
            for code, *_, flags in catalogue.FEATURES:      # not regulated or unfinished ones, nor salon ones the activity left off
                if not set(flags) & {"r", "n", "b"} and code not in usable:
                    manage.grant(t, code, source="addon", actor=None, note="test company")
            owner, main = User.objects.get(email=OWNER), Branch.objects.get(code="MAIN")
            for key, email, one_branch in STAFF:
                u = User.objects.create_user(email, password, full_name=key)
                m = Membership.objects.create(user=u, tenant=t, role=Role.objects.get(key=key), all_branches=not one_branch)
                if one_branch:
                    MembershipBranch.objects.create(tenant=t, membership=m, branch=main)
            self.goods(owner, main)

    def goods(self, owner, branch):
        from apps.inventory.models import Supplier, Unit
        from apps.inventory.services import products, purchasing
        from apps.inventory.services.units import ensure_units
        ensure_units(["pc", "kg"])
        lines, supplier = [], Supplier.objects.create(name="مورد تجريبي")
        for ar, en, code, price, cost, qty, unit in GOODS:
            p = products.save(None, {"name_ar": ar, "name_en": en, "sale_price": D(price), "base_unit": Unit.objects.get(code=unit), "default_supplier": supplier, "type": "weighted" if unit == "kg" else "standard", "barcodes": [{"code": ean13(code)}]}, user=owner)
            lines.append(purchasing.ReceiptLineIn(product_id=p.id, qty=D(qty), unit_cost=D(cost)))
        purchasing.receive_goods(branch=branch, supplier_id=supplier.id, lines=lines, user=owner, notes="test stock")
