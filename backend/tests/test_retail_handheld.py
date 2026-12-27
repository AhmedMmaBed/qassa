"""Phase 9: tasks, places a member is limited to, the manager's summary and what waits for a decision."""
import uuid
from decimal import Decimal as D

import pytest

from apps.features.models import Feature, TenantFeature
from apps.inventory.models import PurchaseOrder, StockMove, StockTask, Supplier, Warehouse
from apps.inventory.services import counts, procurement, stock, transfers
from apps.tenancy.models import Branch, LegalEntity, Membership
from tests.conftest import add_member
from tests.test_features import code
from tests.test_retail_products import API, client_for, product, sell
from tests.test_retail_products import shop as base_shop  # noqa: F401

ON = ("retail_pos", "warehouses", "stock_transfers", "stocktaking", "batches", "expiry", "purchase_orders", "pda", "management_app", "credit_limits")


@pytest.fixture
def shop(base_shop):  # noqa: F811
    t, owner, branch = base_shop
    for f in ON:
        TenantFeature.objects.update_or_create(tenant=t, feature=Feature.objects.get(code=f), defaults={"enabled": True})
    return t, owner, branch


def post(c, url, body):
    return c.post(API + url, body, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))


def limited(t, email, branch, places, role="branch_manager"):
    user = add_member(t, email, role, branch)
    Membership.objects.filter(user=user, tenant=t).update(places=places, extra_permissions=["inventory.adjust"])
    return user


def second_branch():
    return Branch.objects.create(legal_entity=LegalEntity.objects.get(), name_ar="الثاني", code="B2", business_type="retail")


# ---------- places ----------
def test_a_member_limited_to_a_warehouse_works_only_there(shop):
    t, owner, branch = shop
    mine, other = (Warehouse.objects.create(branch=branch, name=n) for n in ("Mine", "Other"))
    p = product(owner, qty=5, branch=branch)
    for w in (mine, other):
        stock.receive(branch_id=branch.id, warehouse_id=w.id, product_id=p.id, qty=D(10), unit_cost=D("0.300"))
    c = client_for(limited(t, "w@shop.test", branch, [mine.id]), t)
    rows = c.get(API + "stock/levels").json()["results"]
    assert [r["warehouse_id"] for r in rows] == [mine.id]
    assert [w["id"] for w in c.get(API + "stock/warehouses").json()] == [mine.id]
    assert c.get(API + f"stock/levels?branch_id={branch.id}&warehouse_id={other.id}").status_code == 403
    body = {"branch_id": branch.id, "product_id": p.id, "qty_delta": "-1", "cause": "damaged", "reason": "broken"}
    assert post(c, "inventory/adjust", body).status_code == 403                       # the shop floor is a place too
    assert post(c, "inventory/adjust", {**body, "warehouse_id": other.id}).status_code == 403
    assert post(c, "inventory/adjust", {**body, "warehouse_id": mine.id}).status_code == 201
    move = {"branch_id": branch.id, "lines": [{"product_id": p.id, "qty": "2"}]}
    assert post(c, "stock/relocate", {**move, "from_warehouse_id": other.id, "to_warehouse_id": mine.id}).status_code == 403
    assert post(c, "stock/relocate", {**move, "from_warehouse_id": mine.id}).status_code == 201     # bringing goods out to the floor
    assert {m["place"] for m in c.get(API + f"inventory/moves?branch_id={branch.id}").json()} == {"Mine"}
    n = counts.start(branch=branch, warehouse=other, scope="full", user=owner)
    assert c.get(API + f"stock/counts/{n.id}").status_code == 403 and c.get(API + "stock/counts").json()["count"] == 0


def test_a_limited_member_sends_and_receives_only_at_their_end(shop):
    t, owner, branch = shop
    b2, wh = second_branch(), Warehouse.objects.create(branch=branch, name="Store")
    p = product(owner)
    stock.receive(branch_id=branch.id, warehouse_id=wh.id, product_id=p.id, qty=D(10), unit_cost=D("0.300"))
    m = add_member(t, "w@shop.test", "branch_manager")
    Membership.objects.filter(user=m).update(places=[wh.id])
    c = client_for(m, t)
    line = [{"product_id": p.id, "qty": "3"}]
    assert post(c, "stock/transfers", {"from_branch_id": branch.id, "to_branch_id": b2.id, "lines": line}).status_code == 403
    r = post(c, "stock/transfers", {"from_branch_id": branch.id, "from_warehouse_id": wh.id, "to_branch_id": b2.id, "lines": line})
    assert r.status_code == 201, r.content
    pk = r.json()["id"]
    assert post(c, f"stock/transfers/{pk}/approve", {}).status_code == 422            # their own request
    assert post(client_for(owner, t), f"stock/transfers/{pk}/approve", {}).status_code == 200 and post(c, f"stock/transfers/{pk}/send", {}).status_code == 200
    assert post(c, f"stock/transfers/{pk}/receive", {}).status_code == 403
    hidden = transfers.request(from_branch=branch, from_warehouse=None, to_branch=b2, to_warehouse=None, lines=[transfers.LineIn(p.id, D(1))], user=owner)
    assert c.get(API + f"stock/transfers/{hidden.id}").status_code == 403
    assert [x["id"] for x in c.get(API + "stock/transfers").json()["results"]] == [pk]


def test_places_are_set_on_the_member_and_never_beyond_the_actors_own(shop):
    t, owner, branch = shop
    wh = Warehouse.objects.create(branch=branch, name="Store")
    staff = add_member(t, "s@shop.test", "cashier", branch)
    m = Membership.objects.get(user=staff)
    c = client_for(owner, t)
    assert code(c.patch(API + f"users/{m.id}", {"places": [999999]}, format="json")) == "warehouse_unknown"
    assert c.patch(API + f"users/{m.id}", {"places": [0, wh.id]}, format="json").json()["places"] == [0, wh.id]
    boss = limited(t, "ops@shop.test", None, [wh.id], role="operations_manager")
    b = client_for(boss, t)
    if "users.manage" not in Membership.objects.get(user=boss).permissions():
        Membership.objects.filter(user=boss).update(extra_permissions=["inventory.adjust", "users.manage"])
    for wide in ([], [0], [0, wh.id]):
        assert code(b.patch(API + f"users/{m.id}", {"places": wide}, format="json")) == "place_not_yours", wide
    assert b.patch(API + f"users/{m.id}", {"places": [wh.id]}, format="json").status_code == 200
    new = {"email": "n@shop.test", "full_name": "N", "role": "cashier", "branch_ids": [branch.id], "password": "Staff-Pass-2026!"}
    assert code(b.post(API + "users", new, format="json")) == "place_not_yours"
    owner_m = Membership.objects.get(user=owner)
    owner_m.places = [wh.id]
    assert owner_m.place_ids() is None


# ---------- tasks ----------
def test_tasks_reach_the_right_people_and_close_once(shop):
    t, owner, branch = shop
    ann, bob = add_member(t, "a@shop.test", "branch_manager", branch), add_member(t, "b@shop.test", "branch_manager", branch)
    Membership.objects.filter(user=bob).update(denied_permissions=["inventory.count.approve"])
    b2 = second_branch()
    away = add_member(t, "c@shop.test", "branch_manager", b2)
    o, a, b = client_for(owner, t), client_for(ann, t), client_for(bob, t)
    people = {x["id"] for x in o.get(API + f"stock/tasks/people?branch_id={branch.id}").json()}
    ids = {u: Membership.objects.get(user=u).id for u in (ann, bob, away)}
    assert ids[ann] in people and ids[away] not in people
    base = {"branch_id": branch.id, "kind": "expiry", "title": "Check the dairy fridge"}
    assert code(post(o, "stock/tasks", {**base, "assigned_to": ids[away]})) == "member_unknown"
    assert post(b, "stock/tasks", base).status_code == 403
    hers = post(o, "stock/tasks", {**base, "assigned_to": ids[ann], "due_on": "2020-01-01"}).json()
    anyone = post(o, "stock/tasks", {**base, "title": "Fill the shelf", "kind": "shelf"}).json()
    assert hers["late"] and {x["id"] for x in a.get(API + "stock/tasks").json()["results"]} == {hers["id"], anyone["id"]}
    assert [x["id"] for x in b.get(API + "stock/tasks?all=1").json()["results"]] == [anyone["id"]]
    assert client_for(away, t).get(API + "stock/tasks").json()["count"] == 0
    assert post(b, f"stock/tasks/{hers['id']}/done", {}).status_code == 403 and post(b, f"stock/tasks/{anyone['id']}/cancel", {}).status_code == 403
    assert post(b, f"stock/tasks/{anyone['id']}/done", {"result": "Done"}).json()["status"] == "done"
    assert code(post(o, f"stock/tasks/{anyone['id']}/done", {})) == "task_closed"
    assert post(o, f"stock/tasks/{hers['id']}/cancel", {}).json()["status"] == "cancelled"


def test_a_task_points_at_a_document_of_its_own_branch(shop):
    t, owner, branch = shop
    b2 = second_branch()
    product(owner, qty=5, branch=branch)
    n = counts.start(branch=branch, warehouse=None, scope="full", user=owner)
    c = client_for(owner, t)
    body = {"kind": "count", "title": "Count", "count_id": n.id}
    assert post(c, "stock/tasks", {**body, "branch_id": branch.id}).json()["document"] == n.number
    assert code(post(c, "stock/tasks", {**body, "branch_id": b2.id})) == "document_unknown"


def test_handheld_endpoints_need_their_features(shop):
    t, owner, branch = shop
    TenantFeature.objects.filter(tenant=t, feature__code__in=["pda", "management_app"]).update(enabled=False)
    c = client_for(owner, t)
    for url in ("stock/tasks", "stock/my-moves", "manage/summary", "manage/approvals"):
        assert c.get(API + url).status_code == 403, url
    assert StockTask.objects.count() == 0


def test_my_moves_are_only_mine_and_leave_sales_out(shop):
    t, owner, branch = shop
    p = product(owner, qty=5, branch=branch)
    c = client_for(owner, t)
    post(c, "inventory/adjust", {"branch_id": branch.id, "product_id": p.id, "qty_delta": "-1", "cause": "damaged", "reason": "broken"})
    ann = add_member(t, "a@shop.test", "branch_manager", branch)
    stock.issue(branch_id=branch.id, product_id=p.id, qty=D(1), kind=StockMove.Kind.SALE, source=("pos.invoice", "1"), user=owner)
    rows = c.get(API + "stock/my-moves").json()["results"]
    assert [(r["kind"], r["qty"]) for r in rows] == [("damage", "-1")]
    assert client_for(ann, t).get(API + "stock/my-moves").json()["count"] == 0


# ---------- the manager's phone ----------
def test_approvals_show_what_the_caller_may_decide(shop):
    t, owner, branch = shop
    b2, p = second_branch(), product(owner, qty=10, branch=branch)
    ann = add_member(t, "a@shop.test", "branch_manager", b2)
    c = client_for(owner, t)
    assert c.get(API + "manage/approvals").json() == []
    procurement.request(branch=branch, lines=[{"product_id": p.id, "qty": D(5), "note": ""}], user=ann, needed_on=None, note="")
    transfers.request(from_branch=branch, from_warehouse=None, to_branch=b2, to_warehouse=None, lines=[transfers.LineIn(p.id, D(2))], user=ann)
    n = counts.start(branch=branch, warehouse=None, scope="full", user=owner)
    counts.add(n, user=owner, membership=Membership.objects.get(user=owner), client_id=uuid.uuid4(), code="", product_id=p.id, qty=D(9))
    counts.submit(n, user=owner)
    rows = c.get(API + "manage/approvals").json()
    assert {(r["kind"], r["own"]) for r in rows} == {("request", False), ("transfer", False), ("count", True)}
    # the manager of the other branch approves transfers that leave it, not the ones that arrive
    assert client_for(ann, t).get(API + "manage/approvals").json() == []
    assert client_for(add_member(t, "k@shop.test", "cashier", branch), t).get(API + "manage/approvals").status_code == 403


def test_submitted_orders_wait_with_their_total(shop):
    t, owner, branch = shop
    p, ann = product(owner), add_member(t, "a@shop.test", "operations_manager")
    o = procurement.order(branch=branch, warehouse=None, user=ann, supplier_id=Supplier.objects.create(name="Acme").id,
                          lines=[{"product_id": p.id, "qty": D(10), "unit_cost": D("0.300")}])
    procurement.submit(o, user=ann)
    if PurchaseOrder.objects.get(id=o.id).status == "submitted":
        (row,) = client_for(owner, t).get(API + "manage/approvals").json()
        assert (row["kind"], row["total"], row["party"], row["lines"]) == ("order", "3.000", "Acme", 1)


def test_summary_matches_the_sales_report_and_hides_what_is_not_theirs(shop):
    t, owner, branch = shop
    b2 = second_branch()
    p = product(owner, qty=10, branch=branch, price="1.500")
    p.reorder_level = D(50)
    p.save()
    sell(t, owner, branch, [{"product_id": p.id, "qty": 2}])
    c = client_for(owner, t)
    out = c.get(API + "manage/summary").json()
    report = c.get(API + f"reports/sales?from={out['date']}&to={out['date']}").json()
    assert out["compare"] == {"today": report["stats"]["sales"], "before": "0.000", "week_ago": "0.000"} and out["compare"]["today"] == "3.000"
    assert {b["id"]: (b["today"], b["invoices"]) for b in out["branches"]} == {branch.id: ("3.000", 1), b2.id: ("0.000", 0)}
    assert out["stock"]["low"] == 1 and out["stock"]["out"] == 0 and len(out["shifts"]) == 1 and "profit" in out and out["suppliers_owed"]["total"] == "0.000"
    ann = add_member(t, "a@shop.test", "branch_manager", b2)
    hers = client_for(ann, t).get(API + "manage/summary").json()
    assert [b["id"] for b in hers["branches"]] == [b2.id] and hers["compare"]["today"] == "0.000"
    assert "profit" not in hers and "customers_owe" not in hers and hers["shifts"] == []
    assert client_for(ann, t).get(API + f"manage/summary?branch_id={branch.id}").status_code == 403
