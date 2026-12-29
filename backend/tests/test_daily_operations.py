"""KUW1 app, daily operations: a login tied to a staff member, and what that person sees of their own work and nobody else's."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.booking.services.appointments import ItemSpec, create_appointment
from apps.core.dates import business_date
from apps.features.models import Feature, FeatureGrant, TenantFeature
from apps.features.workspaces import offered
from apps.staff.models import CommissionEntry, StaffBranch, StaffMember, StaffSkill
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership
from apps.tenancy.permissions_catalog import ALL, ROLE_TEMPLATES
from tests.conftest import add_member, client_for
from tests.test_auto_messages import salon  # noqa: F401
from tests.test_whatsapp import gw  # noqa: F401

API = "/api/v1/"


@pytest.fixture
def work(salon):  # noqa: F811
    """Mona, with a login that may do nothing, one visit today and a commission; and Nora beside her."""
    t = salon["t"]
    with tenant_context(t.id):
        for code in ("management_app", "appointments"):
            f = Feature.objects.get(code=code)
            FeatureGrant.objects.create(tenant=t, feature=f, source="addon", starts_at=timezone.now())
            TenantFeature.objects.update_or_create(tenant=t, feature=f, defaults={"enabled": True})
        nora = StaffMember.objects.create(full_name_ar="نورة")
        StaffBranch.objects.create(staff=nora, branch=salon["b"])
        StaffSkill.objects.create(staff=nora, service=salon["cut"])
        now = timezone.now().replace(second=0, microsecond=0) + timedelta(minutes=5)
        visits = [create_appointment(branch=salon["b"], starts_at=now, items=[ItemSpec(salon["cut"].id, p.id)], customer_id=c, walk_in_name=w, notes="Private remark")
                  for p, c, w in ((salon["mona"], salon["cust"].id, ""), (nora, None, "Nora only"))]
        CommissionEntry.objects.create(staff=salon["mona"], kind="payout", amount="-1.500", reference="MONA")
        CommissionEntry.objects.create(staff=nora, kind="payout", amount="-7.777", reference="NORA")
    user = add_member(t, "mona@staff.test", "service_provider", salon["b"])
    owner = Membership.objects.get(tenant=t, role__key="owner").user
    return {**salon, "nora": nora, "user": user, "owner": owner, "day": visits[0].business_date}


def link(w, staff, user):
    return client_for(w["owner"], w["t"]).put(API + f"staff/{staff.id}/login", {"user_id": user and user.id}, format="json")


def test_a_login_belongs_to_one_person_of_this_company(work, company_b):
    w, c = work, client_for(work["owner"], work["t"])
    assert link(w, w["mona"], w["user"]).json()["user_id"] == w["user"].id
    assert link(w, w["nora"], w["user"]).json()["error"]["code"] == "staff_login_taken"
    assert w["user"].id not in [x["user_id"] for x in c.get(API + f"staff/{w['nora'].id}/login").json()["choices"]]
    other = add_member(company_b[0], "far@other.test", "cashier")
    assert link(w, w["nora"], other).json()["error"]["code"] == "user_unknown"
    assert link(w, w["mona"], None).json()["user_id"] is None
    assert AuditLog.objects.filter(action="staff.login").count() == 2
    # not for someone who does not manage users, and never another company's staff
    assert client_for(w["user"], w["t"]).get(API + f"staff/{w['mona'].id}/login").status_code == 403
    stranger = Membership.objects.get(tenant=company_b[0], role__key="owner").user
    assert client_for(stranger, company_b[0]).put(API + f"staff/{w['mona'].id}/login", {"user_id": None}, format="json").status_code == 404


def test_my_work_is_mine_alone(work, company_b):
    w, path = work, API + f"staff/me?date={work['day']}"
    c = client_for(w["user"], w["t"])
    assert c.get(path).status_code == 404                                   # not tied to anyone yet
    link(w, w["mona"], w["user"])
    r = c.get(path + f"&staff_id={w['nora'].id}")                            # an id in the address changes nothing
    d = r.json()
    assert r.status_code == 200, d
    assert [(a["who"], a["service_name_en"]) for a in d["appointments"]] == [("سارة علي", "Cut")]
    assert "Private remark" not in str(d)  # notes hold numbers and remarks meant for the desk
    assert "Nora only" not in r.content.decode() and "96555551111" not in r.content.decode()
    assert d["commission"] is None                                          # the company has not allowed it
    Membership.objects.filter(user=w["user"], tenant=w["t"]).update(extra_permissions=["commission.view.own"])
    d = c.get(path).json()["commission"]
    assert (d["balance"], [x["reference"] for x in d["recent"]]) == ("-1.500", ["MONA"])
    assert c.get(API + "commissions").status_code == 403                    # everyone's stays closed
    # the same login in another company is nobody there
    add_member(company_b[0], "mona@staff.test", "service_provider")
    assert client_for(w["user"], company_b[0]).get(path).status_code in (403, 404)


def test_my_work_checks_its_dates_and_its_switches(work):
    w = work
    link(w, w["mona"], w["user"])
    c = client_for(w["user"], w["t"])
    assert c.get(API + "staff/me?date=soon").json()["error"]["code"] == "bad_dates"
    assert c.get(API + f"staff/me?date={business_date() + timedelta(days=40)}").json()["error"]["code"] == "date_out_of_range"
    TenantFeature.objects.filter(tenant=w["t"], feature__code="appointments").update(enabled=False)
    assert c.get(API + "staff/me").json()["appointments"] is None
    TenantFeature.objects.filter(tenant=w["t"], feature__code="management_app").update(enabled=False)
    assert c.get(API + "staff/me").status_code == 403
    StaffMember.unscoped.filter(id=w["mona"].id).update(is_active=False)
    TenantFeature.objects.filter(tenant=w["t"], feature__code="management_app").update(enabled=True)
    assert c.get(API + "staff/me").status_code == 404


def test_the_employee_workspace_needs_the_link(work):
    w, path = work, API + f"workspaces?branch_id={work['b'].id}"
    c = client_for(w["user"], w["t"])
    assert "employee" not in [x["code"] for x in c.get(path).json()["workspaces"]]
    link(w, w["mona"], w["user"])
    assert [x["items"] for x in c.get(path).json()["workspaces"] if x["code"] == "employee"] == [["my_work"]]


def test_screens_of_the_day_to_day_follow_permission_and_feature():
    on = {"management_app", "appointments", "purchasing"}

    def items(perms, branch=frozenset(on)):
        return {i for w in offered(set(perms), company=on, branch=set(branch)) for i in w["items"]}
    assert {"reports", "invoices", "appointments", "customers", "team", "ratings"} <= items(ALL)
    assert "appointments" not in items(ALL, on - {"appointments"})           # this branch takes no appointments
    assert items({"booking.view"}) == {"appointments"} and items({"customers.view"}) >= {"customers"}
    assert "team" not in items(ROLE_TEMPLATES["cashier"]["permissions"]) and "reports" not in items(ROLE_TEMPLATES["cashier"]["permissions"])
    assert items(set()) == set()


def test_schedules_stay_inside_the_branches_someone_manages(work):
    """The list already left out other branches' people; their schedule and card now follow the same rule."""
    w = work
    with tenant_context(w["t"].id):
        from apps.tenancy.models import Branch
        other = Branch.objects.exclude(id=w["b"].id).first()
        far = StaffMember.objects.create(full_name_ar="بعيدة")
        StaffBranch.objects.create(staff=far, branch=other)
    m = add_member(w["t"], "bm@staff.test", "branch_manager", w["b"])
    Membership.objects.filter(user=m, tenant=w["t"]).update(extra_permissions=["staff.manage"])
    c = client_for(m, w["t"])
    off = {"starts_at": "2027-01-05T09:00:00Z", "ends_at": "2027-01-05T10:00:00Z"}
    assert c.get(API + f"staff/{w['mona'].id}/schedule").status_code == 200
    made = c.post(API + f"staff/{w['mona'].id}/time-off", off, format="json")
    assert made.status_code == 201
    for r in (c.get(API + f"staff/{far.id}/schedule"), c.put(API + f"staff/{far.id}/schedule", {"hours": []}, format="json"),
              c.post(API + f"staff/{far.id}/time-off", off, format="json"), c.patch(API + f"staff/{far.id}", {"phone": ""}, format="json")):
        assert r.status_code == 404
    hers = client_for(w["owner"], w["t"]).post(API + f"staff/{far.id}/time-off", off, format="json").json()["time_off"][0]["id"]
    assert c.delete(API + f"staff/{far.id}/time-off/{hers}").status_code == 404
    assert c.delete(API + f"staff/{w['mona'].id}/time-off/{made.json()['time_off'][0]['id']}").status_code == 204


def test_a_branch_manager_leaves_the_other_branches_of_a_shared_person_alone(work):
    w = work
    with tenant_context(w["t"].id):
        from apps.staff.models import WorkingHours
        from apps.tenancy.models import Branch
        other, third = list(Branch.objects.exclude(id=w["b"].id).order_by("id")[:2])
        StaffBranch.objects.create(staff=w["mona"], branch=other)
        WorkingHours.objects.filter(staff=w["mona"]).delete()
        WorkingHours.objects.create(staff=w["mona"], branch=other, weekday=1, starts_at="10:00", ends_at="14:00")
    m = add_member(w["t"], "bm2@staff.test", "branch_manager", w["b"])
    Membership.objects.filter(user=m, tenant=w["t"]).update(extra_permissions=["staff.manage"])
    c, card, plan = client_for(m, w["t"]), API + f"staff/{w['mona'].id}", API + f"staff/{w['mona'].id}/schedule"
    there = {"branch_id": other.id, "weekday": 1, "starts_at": "10:00", "ends_at": "14:00"}
    here = {"branch_id": w["b"].id, "weekday": 2, "starts_at": "09:00", "ends_at": "12:00"}
    for sent in ([here], [there, here]):  # with or without what the page was shown
        r = c.put(plan, {"hours": sent}, format="json")
        assert r.status_code == 200 and r.json()["hours"] == [there, here]
    assert c.put(plan, {"hours": [{**there, "ends_at": "15:00"}]}, format="json").status_code == 422
    assert c.get(plan).json()["hours"] == [there, here]  # refused as a whole
    assert c.patch(card, {"branch_ids": [w["b"].id]}, format="json").json()["branch_ids"] == sorted([w["b"].id, other.id])
    assert c.patch(card, {"branch_ids": [w["b"].id, third.id]}, format="json").status_code == 422
    new = {"full_name_ar": "جديدة", "service_ids": []}
    assert c.post(API + "staff", {**new, "branch_ids": [third.id]}, format="json").status_code == 422
    assert c.post(API + "staff", {**new, "branch_ids": [w["b"].id]}, format="json").status_code == 201
    boss = client_for(w["owner"], w["t"])
    assert boss.patch(card, {"branch_ids": [w["b"].id]}, format="json").json()["branch_ids"] == [w["b"].id]
