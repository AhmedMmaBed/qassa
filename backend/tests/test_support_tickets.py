"""Tickets from the help button: who may open and see them, what goes along, and who is told."""
import pytest
from rest_framework.test import APIClient

from apps.core.models import OutboxEvent
from apps.core.services.infra import process_outbox
from apps.identity.models import User
from apps.platform.models import PlatformSettings, SupportTicket
from apps.tenancy.models import Membership

from .conftest import add_member, client_for

URL = "/api/v1/support/tickets"
BODY = {"subject": "الدفع لا يعمل", "body": "أضغط ادفع ويظهر خطأ"}
DETAILS = {"page": "/pos", "version": "0.3.0-dev.4+ab12cd3", "device": "Chrome · Android · 1100x690",
           "checks": [{"id": "shift", "level": "bad"}, {"id": "server", "level": "ok"}],
           "errors": [{"at": "2027-01-01T11:14:00Z", "method": "POST", "path": "/pos/invoices/:x", "status": 409, "code": "no_open_session"}]}


@pytest.fixture
def sent(monkeypatch):
    out = []
    from apps.notifications import whatsapp

    def send(phone, text, *, kind):      # the same arguments as the real one, so a wrong call fails here too
        out.append((phone, text))
    monkeypatch.setattr(whatsapp, "send_platform_text", send)
    PlatformSettings.get()
    PlatformSettings.objects.update(support_numbers=["96550000001", "96550000002"])
    return out


@pytest.fixture
def staff(db):
    return client_for(User.objects.create_user("ops@qassa.test", "Ops-Pass-2026!!", is_platform_staff=True))


def _owner(t):
    return User.objects.get(memberships__tenant=t, memberships__role__key="owner")


def _open(c, **more):
    r = c.post(URL, {**BODY, **more}, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def test_a_cashier_opens_a_ticket_with_details_and_sees_only_their_own(company_a, staff):
    t, _, br = company_a
    one, two = (client_for(add_member(t, f"{n}@k.test", "cashier", branch=br["HAW"]), t) for n in ("one", "two"))
    owner = client_for(_owner(t), t)
    mine = _open(one, branch_id=br["HAW"].id, details=DETAILS)
    assert mine["details"]["page"] == "/pos" and mine["details"]["errors"][0]["code"] == "no_open_session" and mine["branch_name_ar"] == "حولي"
    theirs = _open(owner)
    assert [x["id"] for x in one.get(URL).json()] == [mine["id"]]
    assert two.get(URL).json() == []
    assert {x["id"] for x in owner.get(URL).json()} == {mine["id"], theirs["id"]}
    assert owner.post(f"{URL}/{mine['id']}/reply", {"body": "من المالك"}, format="json").status_code == 200      # it can be opened, so the 404s below mean something
    for c, pk in ((two, mine["id"]), (one, theirs["id"])):
        assert c.post(f"{URL}/{pk}/reply", {"body": "x"}, format="json").status_code == 404
    assert one.get("/api/v1/platform/tickets").status_code == 403
    seen = next(x for x in staff.get("/api/v1/platform/tickets").json() if x["id"] == mine["id"])
    assert seen["details"]["checks"] == DETAILS["checks"] and seen["details"]["version"] == DETAILS["version"]


def test_signed_out_other_company_other_branch_and_former_staff(company_a, company_b):
    (ta, _, ba), (tb, _, bb) = company_a, company_b
    cashier = add_member(ta, "c@k.test", "cashier", branch=ba["HAW"])
    c = client_for(cashier, ta)
    t = _open(c)
    out = APIClient(HTTP_X_TENANT=str(ta.id))
    assert out.get(URL).status_code in (401, 403) and out.post(URL, BODY, format="json").status_code in (401, 403)
    assert client_for(cashier, tb).get(URL).status_code == 403
    other = client_for(_owner(tb), tb)
    assert other.get(URL).json() == [] and other.post(f"{URL}/{t['id']}/reply", {"status": "closed"}, format="json").status_code == 404
    for branch in (ba["SAL"], bb["HAW"]):      # not theirs, and another company's
        assert c.post(URL, {**BODY, "branch_id": branch.id}, format="json").status_code in (400, 403, 404, 409, 422)
    assert SupportTicket.objects.count() == 1 and SupportTicket.objects.get().status == "open"
    Membership.objects.filter(user=cashier).update(is_active=False)
    assert c.get(URL).status_code == 403


def test_the_platforms_read_only_visit_opens_nothing(company_a, staff):
    t = company_a[0]
    _open(client_for(_owner(t), t))
    assert staff.post(f"/api/v1/platform/tenants/{t.id}/support", {"reason": "مراجعة شكوى العميل"}, format="json").status_code == 201
    staff.credentials(HTTP_X_TENANT=str(t.id))
    assert staff.post(URL, BODY, format="json").status_code == 403


@pytest.mark.parametrize("bad", [
    {"page": "/customers/96555512345"}, {"page": "/pos?phone=5551"}, {"page": "javascript:alert"}, {"version": "<b>"}, {"device": "x" * 61},
    {"checks": [{"id": "عميل", "level": "bad"}]}, {"checks": [{"id": "shift", "level": "fine"}]}, {"checks": [{"id": "x", "level": "ok"}] * 21},
    {"errors": [{**DETAILS["errors"][0], "code": "Token abc"}]}, {"errors": [{**DETAILS["errors"][0], "path": "/pay/AbC123"}]}, {"errors": DETAILS["errors"] * 11}])
def test_details_take_codes_only(company_a, bad):
    c = client_for(_owner(company_a[0]), company_a[0])
    assert c.post(URL, {**BODY, "details": bad}, format="json").status_code == 400
    assert not SupportTicket.objects.exists()


def test_details_nobody_asked_for_and_fields_of_ours_are_dropped(company_a, company_b):
    t = _open(client_for(_owner(company_a[0]), company_a[0]), details={"page": "/home", "password": "x"}, tenant=company_b[0].id, status="closed")
    assert t["details"] == {"page": "/home"} and t["tenant"] == company_a[0].id and t["status"] == "open"


def test_the_team_is_told_once_and_again_when_an_answered_ticket_comes_back(company_a, staff, sent):
    t, _, br = company_a
    c = client_for(_owner(t), t)
    tk = _open(c, branch_id=br["HAW"].id, details=DETAILS)
    process_outbox()
    assert [p for p, _ in sent] == ["96550000001", "96550000002"]
    assert f"رقم {tk['id']}" in sent[0][1] and "My Kids" in sent[0][1] and "حولي" in sent[0][1] and BODY["body"] not in sent[0][1]
    c.post(f"{URL}/{tk['id']}/reply", {"body": "ومرة ثانية"}, format="json")      # not answered yet: they know already
    process_outbox()
    assert len(sent) == 2
    staff.post(f"/api/v1/platform/tickets/{tk['id']}/reply", {"body": "جرب الآن"}, format="json")
    c.post(f"{URL}/{tk['id']}/reply", {"body": "لم يعمل"}, format="json")
    process_outbox()
    assert len([1 for p, x in sent if p == "96550000001" and "رد من العميل" in x]) == 1


def test_a_number_taken_off_the_list_hears_nothing_and_an_empty_list_means_the_sales_number(company_a, sent):
    c = client_for(_owner(company_a[0]), company_a[0])
    _open(c)
    PlatformSettings.objects.update(support_numbers=["96550000002"])
    process_outbox()
    assert [p for p, _ in sent] == ["96550000002"]
    PlatformSettings.objects.update(support_numbers=[], sales_whatsapp="96550000009")
    _open(c)
    process_outbox()
    assert sent[-1][0] == "96550000009"


def test_one_company_cannot_flood_the_teams_phones(company_a, sent, monkeypatch):
    from apps.platform.services import tickets
    monkeypatch.setattr(tickets, "ALERTS_AN_HOUR", 2)
    c = client_for(_owner(company_a[0]), company_a[0])
    for _ in range(4):
        _open(c)
    process_outbox()
    assert len(sent) == 4 and SupportTicket.objects.count() == 4      # two tickets, two numbers


def test_writing_is_limited_for_each_person(company_a, monkeypatch):
    from apps.platform.api.console import EachPerson
    monkeypatch.setattr(EachPerson, "get_rate", lambda self: "2/hour")
    t, _, br = company_a
    c, other = client_for(_owner(t), t), client_for(add_member(t, "c@k.test", "cashier", branch=br["HAW"]), t)
    codes = [c.post(URL, BODY, format="json").status_code for _ in range(3)]
    assert codes == [201, 201, 429] and c.get(URL).status_code == 200
    assert other.post(URL, BODY, format="json").status_code == 201


@pytest.mark.parametrize("phone, leaves, hears", [("96551111111", False, "96551111111"), ("", False, "96552222222"), ("96551111111", True, "96552222222")])
def test_our_answer_reaches_whoever_asked_or_else_the_owner(company_a, staff, sent, phone, leaves, hears):
    t, _, br = company_a
    User.objects.filter(pk=_owner(t).pk).update(phone="96552222222")
    cashier = add_member(t, "c@k.test", "cashier", branch=br["HAW"])
    User.objects.filter(pk=cashier.pk).update(phone=phone)
    tk = _open(client_for(cashier, t))
    process_outbox()
    sent.clear()
    Membership.objects.filter(user=cashier).update(is_active=not leaves)
    assert staff.post(f"/api/v1/platform/tickets/{tk['id']}/reply", {"body": "افتح الوردية"}, format="json").json()["status"] == "pending"
    process_outbox()
    assert [p for p, _ in sent] == [hears] and "افتح الوردية" in sent[0][1]
    assert not OutboxEvent.objects.filter(topic__startswith="platform.ticket").exclude(status="done").exists()


def test_support_numbers_are_kept_by_the_platform_only(company_a, staff):
    r = staff.patch("/api/v1/platform/settings", {"support_numbers": ["55512345", "55512345", ""]}, format="json")
    assert r.json()["support_numbers"] == ["96555512345"]
    assert client_for(_owner(company_a[0])).get("/api/v1/platform/settings").status_code == 403


def test_the_list_by_status(company_a, staff):
    c = client_for(_owner(company_a[0]), company_a[0])
    a, _ = _open(c), _open(c)
    staff.post(f"/api/v1/platform/tickets/{a['id']}/reply", {"body": "رد"}, format="json")
    assert [x["id"] for x in c.get(URL + "?status=pending").json()] == [a["id"]]
    assert c.get(URL + "?status=lost").status_code == 400
