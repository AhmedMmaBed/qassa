"""A branch with records stays in its legal entity: they are in that entity's books."""
import threading
import time
import uuid

import pytest
from django.db import IntegrityError, connection, transaction
from rest_framework.test import APIClient

from apps.accounting.models import CashTransfer
from apps.accounting.services.integrity import check_books
from apps.core.dates import accounting_date, business_date
from apps.identity.models import User
from apps.inventory.services import stock
from apps.pos.services import sales
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, LegalEntity
from tests.conftest import add_member
from tests.test_features import code, make_shop
from tests.test_retail_products import API, client_for, product, shop  # noqa: F401 -- fixture


def second():
    return LegalEntity.objects.create(name_ar="شركة ثانية")


def move(c, branch, entity, **kw):
    return c.patch(f"{API}org/branches/{branch.id}", {"legal_entity": entity.id, **kw}, format="json")


def entity_of(branch):
    return Branch.objects.get(id=branch.id).legal_entity_id


def bought(c, branch, p):
    r = c.post(API + "inventory/purchases", {"branch_id": branch.id, "supplier_name": "Acme", "lines": [{"product_id": p.id, "qty": "10", "unit_cost": "1"}]},
               format="json", HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
    assert r.status_code == 201, r.content


def test_a_new_branch_can_move_and_one_with_stock_cannot(shop):  # noqa: F811
    t, owner, branch = shop
    c, first, other = client_for(owner, t), branch.legal_entity, second()
    assert move(c, branch, other).status_code == 200 and entity_of(branch) == other.id      # nothing recorded yet
    assert move(c, branch, first).status_code == 200
    bought(c, branch, product(owner))
    r = move(c, branch, other, name_en="Changed")
    assert r.status_code == 422 and code(r) == "branch_company_fixed"
    branch.refresh_from_db()
    assert (branch.legal_entity_id, branch.name_en) == (first.id, "")       # nothing of the request was saved
    assert check_books(first) == []
    assert move(c, branch, first, name_en="Shop").status_code == 200 and Branch.objects.get(id=branch.id).name_en == "Shop"      # the screen sends the same company


@pytest.mark.parametrize("what", ["shift", "stock without an entry"])
def test_what_else_ties_a_branch(shop, what):  # noqa: F811
    t, owner, branch = shop
    p, other = product(owner), second()
    if what == "shift":
        sales.open_session(branch, "0", owner)
    else:
        stock.receive(branch_id=branch.id, product_id=p.id, qty=1, unit_cost=0)
    assert code(move(client_for(owner, t), branch, other)) == "branch_company_fixed"
    with pytest.raises(IntegrityError, match="books of its legal entity"), transaction.atomic():      # not only in the screen's way in
        Branch.objects.filter(id=branch.id).update(legal_entity=other)
    assert entity_of(branch) == branch.legal_entity_id


def test_who_may_move_a_branch(shop):  # noqa: F811
    t, owner, branch = shop
    other, mine = second(), branch.legal_entity_id
    assert move(client_for(add_member(t, "c@shop.test", "cashier", branch), t), branch, other).status_code == 403
    assert APIClient().patch(f"{API}org/branches/{branch.id}", {"legal_entity": other.id}, format="json", HTTP_X_TENANT=t.slug).status_code in (401, 403)
    far = make_shop(name="Other", email="o@other.test")
    with tenant_context(far.id):
        theirs = Branch.objects.get().legal_entity
    with tenant_context(t.id):
        assert move(client_for(User.objects.get(email="o@other.test"), far), branch, other).status_code == 404
        assert move(client_for(owner, t), branch, theirs).status_code == 400      # another company's entity
        assert entity_of(branch) == mine
        assert move(client_for(owner, t), branch, other).status_code == 200


def test_a_code_in_use_is_said_plainly(shop):  # noqa: F811
    t, owner, branch = shop
    b = Branch.objects.create(legal_entity=branch.legal_entity, name_ar="ب", code="B2", business_type=branch.business_type)
    r = client_for(owner, t).patch(f"{API}org/branches/{b.id}", {"code": branch.code}, format="json")
    assert r.status_code == 422 and code(r) == "branch_code_exists"


@pytest.mark.django_db(transaction=True)
def test_moving_waits_for_the_first_document(shop):  # noqa: F811
    """The first stock is being recorded, not yet committed, while the branch is moved: the move sees it and is refused."""
    t, owner, branch = shop
    p, other, out, begun = product(owner), second(), [], threading.Event()

    def mover():
        try:
            begun.wait(10)
            with tenant_context(t.id), transaction.atomic():
                Branch.objects.filter(id=branch.id).update(legal_entity=other)
            out.append("moved")
        except IntegrityError:
            out.append("refused")
        finally:
            connection.close()
    th = threading.Thread(target=mover)
    th.start()
    with transaction.atomic():
        stock.receive(branch_id=branch.id, product_id=p.id, qty=1, unit_cost=1)
        begun.set()
        time.sleep(1)
        assert out == []        # waiting
    th.join(20)
    assert out == ["refused"] and entity_of(branch) == branch.legal_entity_id


def test_a_transfer_waiting_for_approval_ties_both_its_branches(shop):  # noqa: F811
    """It is recorded in the first company's books on the day it is approved, though nothing is posted yet."""
    t, owner, branch = shop
    other, new = second(), Branch.objects.create(legal_entity=branch.legal_entity, name_ar="ب", code="B2", business_type=branch.business_type)
    CashTransfer.objects.create(legal_entity=branch.legal_entity, from_kind="bank", to_kind="safe", to_branch=new, amount=5,
                                moved_on=accounting_date(), business_date=business_date(), created_by=owner, status="pending")
    assert code(move(client_for(owner, t), new, other)) == "branch_company_fixed"
    assert entity_of(new) == branch.legal_entity_id
