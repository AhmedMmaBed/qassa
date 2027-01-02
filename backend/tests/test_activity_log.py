"""The company's whole log: what each person sees of it, the filters, and its pages."""
from datetime import timedelta

import pytest
from django.apps import apps
from django.core.exceptions import FieldDoesNotExist
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.audit.services import company, history
from apps.audit.services.log import record
from apps.identity.models import User
from apps.tenancy.models import Branch, Membership
from apps.tenancy.permissions_catalog import PERMISSIONS
from tests.conftest import add_member, client_for
from tests.test_features import make_shop
from tests.test_manager_card import till  # noqa: F401 -- fixture
from tests.test_retail_products import shop  # noqa: F401 -- fixture

URL = "/api/v1/history"


def log(user, t, **q):
    r = client_for(user, t).get(URL, q)
    assert r.status_code == 200, r.content
    return r.json()


def actions(user, t, **q):
    return [x["action"] for x in log(user, t, **q)["rows"]]


def reader(t, email, role="auditor", branch=None, **change):
    u = add_member(t, email, role, branch)
    Membership.objects.filter(user=u, tenant=t).update(**change)
    return u


def far_branch(till):  # noqa: F811
    b = till.branch
    return Branch.objects.create(legal_entity=b.legal_entity, name_ar="فرع آخر", code="FAR", business_type=b.business_type)


def test_who_may_read(till):  # noqa: F811
    for path in (URL, f"{URL}/choices"):
        assert APIClient().get(path, HTTP_X_TENANT=str(till.t.id)).status_code in (401, 403)
        assert till.c.get(path).status_code == 403              # a cashier
        owner = client_for(till.owner, till.t)
        assert owner.get(path).status_code == 200
        for method in (owner.post, owner.put, owner.patch, owner.delete):
            assert method(path).status_code in (403, 405)


def test_another_company(till):  # noqa: F811
    t = make_shop("other@shop.test")
    stranger = User.objects.get(memberships__tenant=t, memberships__role__key="owner")
    record("expense.recorded", tenant_id=till.t.id, actor=till.owner)
    # a row of theirs that carries the number of our invoice says nothing about it
    record("pos.invoice.collected", tenant_id=t.id, actor=stranger, object_type="Invoice", object_id=till.inv.id, data={"amount": "1.000"})
    assert "expense.recorded" in actions(till.owner, till.t)
    theirs = log(stranger, t)["rows"]
    assert "expense.recorded" not in [x["action"] for x in theirs]
    assert next(x for x in theirs if x["action"] == "pos.invoice.collected")["record"] == ""
    assert client_for(stranger, till.t).get(URL).status_code == 403
    assert client_for(stranger, t).get(URL, {"branch_id": till.branch.id}).status_code == 422       # unknown there
    assert client_for(stranger, t).get(URL, {"who": till.owner.id}).status_code == 400


def test_each_area_asks_for_its_screen(till):  # noqa: F811
    for a in ("expense.recorded", "staff.pay_changed", "roles.changed", "org.salon_settings", "customer.merged"):
        record(a, tenant_id=till.t.id, actor=till.owner, data={"before": "350.000", "phone": "99990000"})
    assert {"expense.recorded", "staff.pay_changed", "roles.changed", "org.salon_settings", "customer.merged"} <= set(actions(till.owner, till.t))
    u = reader(till.t, "sales@shop.test", denied_permissions=["accounting.view"])
    seen = set(actions(u, till.t))
    assert "pos.invoice.issued" in seen
    assert not {"expense.recorded", "staff.pay_changed", "roles.changed", "org.salon_settings", "customer.merged", "journal.posted"} & seen
    c = client_for(u, till.t)
    assert c.get(f"{URL}/choices").json()["areas"] == ["sales", "buying", "staff"]
    assert c.get(URL, {"area": "books"}).status_code == 400
    raw = client_for(till.owner, till.t).get(URL).content.decode()
    assert "350.000" not in raw and "99990000" not in raw


def test_branches(till):  # noqa: F811
    far = far_branch(till)
    record("expense.recorded", tenant_id=till.t.id, actor=till.owner)                    # no branch known
    record("org.till_settings", tenant_id=till.t.id, actor=till.owner, obj=far)
    record("pos.approved", tenant_id=till.t.id, actor=till.owner, data={"branch": far.id})
    here = reader(till.t, "here@shop.test", "operations_manager", till.branch)
    there = reader(till.t, "there@shop.test", "operations_manager", far)
    assert "pos.invoice.issued" in actions(here, till.t)
    assert not {"expense.recorded", "org.till_settings", "pos.approved"} & set(actions(here, till.t))
    assert actions(there, till.t) == ["pos.approved", "org.till_settings"]
    assert client_for(here, till.t).get(URL, {"branch_id": far.id}).status_code == 403
    assert "expense.recorded" in actions(till.owner, till.t)
    assert actions(till.owner, till.t, branch_id=far.id) == ["pos.approved", "org.till_settings"]
    names = [p["id"] for p in client_for(there, till.t).get(f"{URL}/choices").json()["people"]]
    assert there.id in names and here.id not in names and till.owner.id in names
    assert client_for(there, till.t).get(URL, {"who": here.id}).status_code == 400


def test_person_area_and_days(till):  # noqa: F811
    record("expense.recorded", tenant_id=till.t.id, actor=till.owner)
    u = reader(till.t, "one@shop.test")
    record("expense.cancelled", tenant_id=till.t.id, actor=u)
    assert actions(till.owner, till.t, who=u.id) == ["expense.cancelled"]
    assert {"expense.recorded", "expense.cancelled"} <= set(actions(till.owner, till.t, area="books"))
    assert "expense.recorded" not in actions(till.owner, till.t, area="sales")
    day = timezone.localdate()
    assert "expense.recorded" in actions(till.owner, till.t, start=day, end=day)
    assert actions(till.owner, till.t, start=day + timedelta(days=1)) == []
    assert actions(till.owner, till.t, end=day - timedelta(days=1)) == []
    c = client_for(till.owner, till.t)
    for bad in ({"start": day, "end": day - timedelta(days=1)}, {"who": "me"}, {"area": "x"}, {"before": 0}, {"start": "x"}):
        assert c.get(URL, bad).status_code == 400, bad


def test_the_platform_and_what_is_not_named(till):  # noqa: F811
    staff = User.objects.create_user("team@platform.test", "Staff-Pass-2026!", is_platform_staff=True, full_name="Platform Person")
    record("tenant.feature", tenant_id=till.t.id, actor=staff)
    record("platform.settings", tenant_id=till.t.id, actor=staff)
    record("expense.recorded", tenant_id=till.t.id, actor=till.owner, acting_as_support=True)
    record("brand.new_thing", tenant_id=till.t.id, actor=till.owner, data={"secret": "s3"}, reason="why-so")
    rows = log(till.owner, till.t, who="support")["rows"]
    assert [x["action"] for x in rows] == ["expense.recorded", "tenant.feature"]
    assert all(x["who"] == {"kind": "support", "name": ""} for x in rows)
    raw = client_for(till.owner, till.t).get(URL).content.decode()
    for x in ("Platform Person", "platform.settings", "brand.new", "s3", "why-so"):
        assert x not in raw
    assert actions(till.owner, till.t, area="other") == ["other"]
    assert "other" not in actions(reader(till.t, "aud@shop.test"), till.t)


def test_automatic_entries_are_left_out(till):  # noqa: F811
    assert AuditLog.objects.filter(tenant_id=till.t.id, action="journal.posted").exists()      # of the invoice
    assert "journal.posted" not in actions(till.owner, till.t)
    record("journal.posted", tenant_id=till.t.id, actor=till.owner, data={"source": ["", "", ""]})
    assert actions(till.owner, till.t).count("journal.posted") == 1


def test_pages(till, monkeypatch):  # noqa: F811
    monkeypatch.setattr(company, "SIZE", 3)
    monkeypatch.setattr(company, "CHUNK", 4)
    for _ in range(8):
        record("expense.recorded", tenant_id=till.t.id, actor=till.owner)
    def walk(user, **q):
        seen, before, pages = [], None, 0
        while True:
            got = log(user, till.t, **q, **({"before": before} if before else {}))
            seen += [x["id"] for x in got["rows"]]
            before, pages = got["next"], pages + 1
            assert pages < 50
            if before is None:
                return seen
    every = walk(till.owner)
    assert every == sorted(set(every), reverse=True) and len(every) > 8
    assert len(walk(till.owner, area="books")) == 8
    # nothing fits in the newest part: an empty page still says where to go on from
    monkeypatch.setattr(company, "CHUNKS", 1)
    first = log(till.owner, till.t, branch_id=till.branch.id)
    assert first["rows"] == [] and first["next"]
    assert set(walk(till.owner, branch_id=till.branch.id)) <= set(every)


def test_the_queries_do_not_grow_with_the_rows(till, django_assert_max_num_queries):  # noqa: F811
    for _ in range(40):
        record("pos.invoice.collected", tenant_id=till.t.id, actor=till.owner, obj=till.inv)
    c = client_for(till.owner, till.t)
    with django_assert_max_num_queries(40):
        assert len(c.get(URL).json()["rows"]) >= 40


def test_every_action_has_one_area_and_every_record_is_read_rightly(db):
    listed = [a for groups in company.AREAS.values() for g in groups for a in g.actions]
    assert len(listed) == len(set(listed))
    assert set(listed) == {a for a in history.ACTIONS if not a.startswith("record.")}
    assert {p for groups in company.AREAS.values() for g in groups for p in g.permissions} <= set(PERMISSIONS)
    for kind, rec in company.RECORDS.items():
        model = apps.get_model(rec.model)
        assert model.__name__ == kind
        try:
            model._meta.get_field("tenant")
        except FieldDoesNotExist:
            pytest.fail(kind)
        str(model._base_manager.values_list("pk", *rec.branches, *([rec.label] if rec.label else [])).query)
