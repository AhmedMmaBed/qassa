"""Industries, activities, feature flags and limits: what a company can use, decided on the server."""
from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.errors import DomainError
from apps.features import catalogue
from apps.features.models import Activity, BranchFeature, BranchProfile, Feature, FeatureGrant, TenantFeature
from apps.features.services import manage
from apps.features.services.resolve import FeatureDisabled, anywhere, has, require, resolve
from apps.identity.models import User
from apps.platform.models import Plan
from apps.platform.services.onboarding import BranchSpec, OnboardingSpec, onboard_tenant
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity
from tests.conftest import add_member, client_for, ensure_catalogue, ensure_plans

def code(r):
    return r.json()["error"]["code"]


RETAIL = {"product_sales", "product_catalogue", "retail_pos"}


@pytest.fixture
def staff(db):
    return User.objects.create_user("platform@qassa.test", "Plat-Pass-2026!", is_platform_staff=True)


def plan_with(codes, code="shop", **kw):
    ensure_plans()
    ensure_catalogue()
    plan = Plan.objects.create(code=code, name_ar="متجر", name_en="Shop", monthly_price="19.000", max_branches=3, max_staff=5, sort=9)
    manage.set_plan(plan, codes=set(codes), limits=kw.get("limits"), actor=None)
    return plan


def closure(codes):
    """The codes and everything they need."""
    needs = {f[0]: f[4] for f in catalogue.FEATURES}
    out, todo = set(), list(codes)
    while todo:
        c = todo.pop()
        if c not in out:
            out.add(c)
            todo += needs[c]
    return out


def make_shop(email="owner@shop.test", activity="grocery", codes=None, **kw):
    ensure_catalogue()
    codes = codes if codes is not None else {f[0] for f in catalogue.FEATURES if "r" not in f[5]}
    if not Plan.objects.filter(code="shop").exists():
        plan_with(codes, limits=kw.pop("limits", None))
    kw.pop("limits", None)
    t = onboard_tenant(OnboardingSpec(tenant_name=kw.pop("name", "Shop"), owner_email=email, owner_name="Owner", legal_name_ar="متجر", legal_name_en="Shop",
                                      business_type="retail", owner_password="Owner-Pass-2026!", plan_code="shop", activity=activity,
                                      branches=kw.pop("branches", [BranchSpec("الرئيسي", "MAIN", "retail")]), **kw))
    return t


# ---------- the catalogue ----------
def test_catalogue_is_consistent(db):
    ensure_catalogue()
    codes = {f[0] for f in catalogue.FEATURES}
    assert len(codes) == len(catalogue.FEATURES)
    for f in Feature.objects.all():
        assert set(f.requires) <= codes, f.code
        manage.check_no_cycle(f.code, f.requires)
    acts = Activity.objects.all()
    assert acts.filter(business_type="retail").count() >= 30
    for a in acts:
        assert set(a.features) <= codes, a.code
        manage.check_dependencies(set(a.features))      # an activity never switches on something without what it needs


def test_sync_never_overwrites_a_console_edit(db):
    ensure_catalogue()
    Feature.objects.filter(code="barcode").update(name_en="Scanner", is_active=False)
    n = Feature.objects.count()
    ensure_catalogue()
    f = Feature.objects.get(code="barcode")
    assert (f.name_en, f.is_active, Feature.objects.count()) == ("Scanner", False, n)


# ---------- existing salons ----------
def test_existing_salon_keeps_everything_and_gets_nothing_new(company_a):
    t, _, _ = company_a
    baseline = set(Feature.objects.filter(baseline=True).values_list("code", flat=True))
    assert anywhere(t.id) == baseline           # no profile, no plan features: exactly what it had
    assert resolve(t.id).pos_mode == "salon"
    c = client_for(User.objects.get(email="owner@mykids.test"), t)
    r = c.get("/api/v1/features").json()
    assert set(r["features"]) == baseline and r["activity"] is None
    assert set(c.get("/api/v1/auth/me").json()["memberships"][0]["features"]) == baseline


# ---------- resolution ----------
def test_plan_and_activity_and_switch(db):
    t = make_shop(codes=closure({"retail_pos", "barcode", "variants"}), activity="grocery")
    res = resolve(t.id)
    assert RETAIL | {"barcode"} <= res.usable
    assert res.why["variants"] == "off"                    # in the plan, not a grocery's default
    assert res.why["batches"] == "not_in_plan"
    assert "appointments" not in res.usable                # a shop does not take appointments unless it wants to
    manage.set_tenant_feature(t, "variants", enabled=True, actor=None)
    assert has(t.id, "variants")


def test_dependency_switches_dependents_off(db):
    t = make_shop()
    assert has(t.id, "held_sales")
    manage.set_tenant_feature(t, "product_catalogue", blocked=True, actor=None)
    res = resolve(t.id)
    assert res.why["product_catalogue"] == "blocked"
    assert res.why["retail_pos"].startswith("needs:") and res.why["held_sales"].startswith("needs:")


def test_plan_must_contain_what_a_feature_needs(db):
    with pytest.raises(DomainError) as e:
        plan_with({"held_sales"})
    assert e.value.code == "feature_dependency"


def test_cycles_refused(db, staff):
    ensure_catalogue()
    f = Feature.objects.get(code="product_catalogue")
    r = client_for(staff).patch(f"/api/v1/platform/features/{f.id}", {"requires": ["retail_pos"]}, format="json")
    assert r.status_code in (400, 409, 422) and code(r) == "feature_cycle"


def test_trial_grant_ends_by_itself(db):
    t = make_shop(codes=closure({"retail_pos"}))
    assert not has(t.id, "barcode")
    g = manage.grant(t, "barcode", source="trial", expires_at=timezone.now() + timedelta(days=7), actor=None)
    assert has(t.id, "barcode")
    with pytest.raises(DomainError) as e:
        manage.grant(t, "barcode", source="addon", actor=None)
    assert e.value.code == "grant_exists"
    FeatureGrant.objects.filter(id=g.id).update(starts_at=timezone.now() - timedelta(days=9), expires_at=timezone.now() - timedelta(days=2))
    assert resolve(t.id).why["barcode"] == "not_in_plan"
    manage.grant(t, "barcode", source="addon", monthly_price="3.000", actor=None)      # after a trial, the paid add-on
    assert has(t.id, "barcode") and FeatureGrant.objects.filter(tenant=t).count() == 2
    with pytest.raises(DomainError):
        manage.grant(t, "variants", source="trial", actor=None)


def test_regulated_feature_needs_approval(db):
    ensure_catalogue()
    regulated = Feature.objects.filter(regulated=True).first()
    assert regulated is not None and not regulated.is_active      # not built yet: off for everyone, whatever is approved
    Feature.objects.filter(id=regulated.id).update(is_active=True)
    t = make_shop(codes=closure({"retail_pos", regulated.code}))
    manage.set_tenant_feature(t, regulated.code, enabled=True, actor=None)
    assert resolve(t.id).why[regulated.code] == "needs_approval"
    manage.set_tenant_feature(t, regulated.code, approved=True, actor=None)
    assert has(t.id, regulated.code)


def test_branch_narrows_and_can_differ(db):
    t = make_shop(activity="grocery", branches=[BranchSpec("بقالة", "GRO", "retail"), BranchSpec("ملابس", "CLO", "retail", activity="clothing")])
    with tenant_context(t.id):
        gro, clo = Branch.objects.get(code="GRO"), Branch.objects.get(code="CLO")
        assert not has(t.id, "variants", gro.id) and has(t.id, "variants", clo.id)
        assert "variants" in anywhere(t.id)
        manage.set_branch(gro, actor=None, features={"barcode": False})
        assert not has(t.id, "barcode", gro.id) and has(t.id, "barcode", clo.id)
        manage.set_tenant_feature(t, "variants", enabled=False, actor=None)     # the company says no: no branch can
        manage.set_branch(clo, actor=None, features={"variants": True})
        assert not has(t.id, "variants", clo.id)
        with pytest.raises(FeatureDisabled):
            require(t.id, "variants", branch_id=clo.id)


def test_salon_and_shop_in_one_company(db):
    t = make_shop(activity="kids_salon", branches=[BranchSpec("صالون", "SAL", "kids"), BranchSpec("متجر", "SHP", "retail", activity="toys")])
    with tenant_context(t.id):
        sal, shp = Branch.objects.get(code="SAL"), Branch.objects.get(code="SHP")
        assert (sal.business_type, shp.business_type) == ("kids", "retail")
        assert has(t.id, "appointments", sal.id) and not has(t.id, "retail_pos", sal.id)
        assert has(t.id, "retail_pos", shp.id) and not has(t.id, "appointments", shp.id)
        assert resolve(t.id, sal.id).pos_mode == "salon" and resolve(t.id, shp.id).pos_mode != "salon"


# ---------- enforcement ----------
def test_disabled_feature_refused_by_the_api(db):
    t = make_shop()
    c = client_for(User.objects.get(email="owner@shop.test"), t)
    with tenant_context(t.id):
        b = Branch.objects.get()
    r = c.get(f"/api/v1/booking/appointments?branch_id={b.id}")
    assert r.status_code == 403 and code(r) == "feature_disabled"


def test_branch_level_refusal_through_the_api(db):
    t = make_shop(activity="kids_salon", branches=[BranchSpec("صالون", "SAL", "kids"), BranchSpec("متجر", "SHP", "retail", activity="toys")])
    c = client_for(User.objects.get(email="owner@shop.test"), t)
    with tenant_context(t.id):
        ids = dict(Branch.objects.values_list("code", "id"))
    assert c.get(f"/api/v1/booking/appointments?branch_id={ids['SAL']}").status_code == 200
    assert c.get(f"/api/v1/booking/appointments?branch_id={ids['SHP']}").status_code == 403


def test_owner_switches_only_what_is_paid_for(db):
    t = make_shop(codes=closure({"retail_pos", "variants"}))
    c = client_for(User.objects.get(email="owner@shop.test"), t)
    r = c.patch("/api/v1/features/settings", {"feature": "variants", "enabled": True}, format="json")
    assert r.status_code == 200 and has(t.id, "variants")
    assert "usage" in r.json() and all(f["entitled"] for f in r.json()["features"])
    r = c.patch("/api/v1/features/settings", {"feature": "barcode", "enabled": True}, format="json")
    assert code(r) == "feature_not_available" and not TenantFeature.objects.filter(tenant=t, feature__code="barcode").exists()
    cashier = add_member(t, "cash@shop.test", "cashier")
    assert client_for(cashier, t).patch("/api/v1/features/settings", {"feature": "variants", "enabled": False}, format="json").status_code == 403


def test_owner_cannot_unblock_or_approve(db):
    t = make_shop()
    manage.set_tenant_feature(t, "barcode", blocked=True, actor=None)
    c = client_for(User.objects.get(email="owner@shop.test"), t)
    c.patch("/api/v1/features/settings", {"feature": "barcode", "enabled": True, "blocked": False, "approved": True}, format="json")
    s = TenantFeature.objects.get(tenant=t, feature__code="barcode")
    assert s.blocked and not s.approved and not has(t.id, "barcode")


def test_platform_endpoints_are_for_platform_staff(company_a):
    t, _, _ = company_a
    owner = client_for(User.objects.get(email="owner@mykids.test"), t)
    plan = Plan.objects.first()
    for path in ("industries", "activities", "features", f"plans/{plan.id}/features", f"tenants/{t.id}/features"):
        assert owner.get(f"/api/v1/platform/{path}").status_code == 403, path
    assert owner.put(f"/api/v1/platform/plans/{plan.id}/features", {"features": []}, format="json").status_code == 403
    assert owner.post(f"/api/v1/platform/tenants/{t.id}/grants", {"feature": "barcode", "source": "addon"}, format="json").status_code == 403


def test_platform_manages_plan_company_and_grants(company_a, staff):
    t, _, _ = company_a
    c = client_for(staff)
    plan = Plan.objects.get(code="pro")
    codes = sorted(closure({"retail_pos", "barcode"}))
    r = c.put(f"/api/v1/platform/plans/{plan.id}/features", {"features": codes, "limits": {"users": 4, "products": 100}}, format="json")
    assert r.status_code == 200 and r.json()["features"] == codes and r.json()["limits"]["users"] == 4
    assert not has(t.id, "barcode")          # now in the plan, still off: a salon does not change by itself
    r = c.patch(f"/api/v1/platform/tenants/{t.id}/features", {"feature": "barcode", "enabled": True, "limits": {"users": 9}, "reason": "asked"}, format="json")
    row = next(f for f in r.json()["features"] if f["code"] == "barcode")
    assert row["enabled"] is True and row["reason"].startswith("needs:")   # needs the catalogue first
    assert r.json()["usage"]["users"]["limit"] == 9 and r.json()["usage"]["branches"] == {"used": 3, "limit": 3}
    h = {"HTTP_IDEMPOTENCY_KEY": "grant-1"}
    until = (timezone.now() + timedelta(days=14)).isoformat()
    r = c.post(f"/api/v1/platform/tenants/{t.id}/grants", {"feature": "variants", "source": "trial", "expires_at": until}, format="json", **h)
    assert r.status_code == 201, r.content
    r2 = c.post(f"/api/v1/platform/tenants/{t.id}/grants", {"feature": "variants", "source": "trial", "expires_at": until}, format="json", **h)
    assert r2.json() == r.json() and FeatureGrant.objects.filter(tenant=t).count() == 1
    assert c.patch(f"/api/v1/platform/tenants/{t.id}/grants", {"feature": "variants", "reason": "done"}, format="json").status_code == 204
    assert not FeatureGrant.objects.filter(tenant=t, ended_at__isnull=True).exists()


def test_new_plan_starts_hidden(staff):
    ensure_plans()
    body = {"code": "retail-pro", "name_ar": "تجزئة", "name_en": "Retail", "monthly_price": "25.000", "max_branches": 5, "max_staff": 20,
            "features_ar": [], "features_en": [], "is_active": True}
    r = client_for(staff).post("/api/v1/platform/plans", body, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["is_active"] is False


# ---------- limits ----------
def test_user_and_device_limits(db):
    t = make_shop(limits={"users": 2, "pos_devices": 1})
    c = client_for(User.objects.get(email="owner@shop.test"), t)
    invite = lambda e: c.post("/api/v1/users", {"email": e, "full_name": "x", "role": "cashier", "all_branches": True, "branch_ids": [],
                                                    "password": "Strong-Pass-2026!"}, format="json")
    assert invite("a@shop.test").status_code == 201
    r = invite("b@shop.test")
    assert code(r) == "plan_limit_users"
    assert not User.objects.filter(email="b@shop.test").exists()
    with tenant_context(t.id):
        b = Branch.objects.get()
        from apps.pos.services.offline import register_device
        owner = User.objects.get(email="owner@shop.test")
        register_device(branch=b, name="1", user=owner)
        with pytest.raises(DomainError) as e:
            register_device(branch=b, name="2", user=owner)
    assert e.value.code == "plan_limit_pos_devices"
    manage.set_tenant_limits(t, {"users": 5}, actor=None)       # agreed with this company
    assert invite("b@shop.test").status_code == 201


# ---------- onboarding ----------
def test_wizard_onboards_a_shop(db, staff):
    plan_with({f[0] for f in catalogue.FEATURES if "r" not in f[5]})
    body = {"tenant_name": "Fresh Mart", "owner_email": "own@fresh.test", "owner_name": "Own", "legal_name_ar": "فريش", "plan_code": "shop",
            "activity": "grocery", "base_currency": "KWD", "fiscal_year_start_month": 4,
            "payment_methods": [{"name_ar": "طلبات", "name_en": "Talabat", "needs_reference": True}],
            "branches": [{"name_ar": "الرئيسي", "code": "MAIN"}]}
    r = client_for(staff).post("/api/v1/platform/tenants", body, format="json", HTTP_IDEMPOTENCY_KEY="t1")
    assert r.status_code == 201, r.content
    from apps.accounting.models import FiscalYear
    from apps.catalog.models import Service
    from apps.inventory.models import Product
    from apps.pos.models import PaymentMethod
    from apps.tenancy.models import Tenant
    t = Tenant.objects.get(name="Fresh Mart")
    assert t.default_business_type == "retail" and has(t.id, "retail_pos")
    with tenant_context(t.id):
        assert LegalEntity.objects.get().fiscal_year_start_month == 4
        today = timezone.localdate()
        assert FiscalYear.objects.filter(start_date__lte=today, end_date__gte=today).count() == 1
        assert PaymentMethod.objects.get().name_en == "Talabat"
        assert not Service.objects.exists() and not Product.objects.exists()      # setup only, never sample data


def test_wizard_choice_of_features(db):
    ensure_catalogue()
    act_codes = set(Activity.objects.get(code="grocery").features)
    t = make_shop(features=sorted((act_codes - {"held_sales"}) | {"variants"}))
    assert not has(t.id, "held_sales") and has(t.id, "variants")
    with pytest.raises(DomainError) as e:
        make_shop(email="o2@shop.test", name="Shop two", features=["retail_pos", "nonsense"])
    assert e.value.code == "feature_unknown"


def test_wizard_refuses_a_feature_outside_the_plan(db):
    with pytest.raises(DomainError) as e:
        make_shop(codes=closure({"retail_pos"}), features=sorted(closure({"retail_pos", "barcode"})))
    assert e.value.code == "feature_not_available"
    from apps.tenancy.models import Tenant
    assert not Tenant.objects.filter(name="Shop").exists()        # nothing half made


def test_retail_branch_needs_retail(company_a):
    t, entity, _ = company_a
    c = client_for(User.objects.get(email="owner@mykids.test"), t)
    Plan.objects.filter(code="pro").update(max_branches=9)
    r = c.post("/api/v1/org/branches", {"legal_entity": entity.id, "name_ar": "متجر", "code": "SHOP", "business_type": "retail"}, format="json")
    assert r.status_code == 403 and code(r) == "feature_disabled"


# ---------- isolation ----------
def test_branch_rows_stay_in_their_company(company_a, company_b):
    (a, _, _), (b, _, bb) = company_a, company_b
    f = Feature.objects.get(code="barcode")
    with tenant_context(a.id):
        for make in (lambda: BranchFeature.objects.create(branch_id=bb["HAW"].id, feature=f, enabled=True),
                     lambda: BranchProfile.objects.create(branch_id=bb["HAW"].id, pos_mode="fast")):
            with pytest.raises(IntegrityError), transaction.atomic():
                make()
    c = client_for(User.objects.get(email="owner@mykids.test"), a)
    assert c.get(f"/api/v1/org/branches/{bb['HAW'].id}/features").status_code in (403, 404, 422)
    assert c.patch(f"/api/v1/org/branches/{bb['HAW'].id}/features", {"pos_mode": "fast"}, format="json").status_code in (403, 404, 422)
    assert c.get(f"/api/v1/features?branch_id={bb['HAW'].id}").status_code in (403, 404, 422)


def test_a_request_works_the_features_out_once_and_again_after_a_change(db):
    from apps.tenancy.context import start_memo
    t = make_shop()
    start_memo(True)
    try:
        first = resolve(t.id)
        assert resolve(t.id) is first and has(t.id, "barcode")
        manage.set_tenant_feature(t, "barcode", enabled=False, actor=None)
        assert not has(t.id, "barcode")
    finally:
        start_memo(False)
    assert resolve(t.id) is not resolve(t.id)
