"""The paper of a supplier's invoice, and one line for it wherever the supplier's account is read."""
import io
import os
import time
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.accounting.models import FiscalPeriod
from apps.accounting.services.closing import checklist
from apps.core.dates import accounting_date, business_date
from apps.features.models import Feature, TenantFeature
from apps.inventory.models import PurchaseInvoiceFile, SupplierPayment
from apps.inventory.services import papers, payables, purchasing, supplier_accounts
from apps.tenancy.context import tenant_context
from tests.conftest import add_member
from tests.test_features import code
from tests.test_purchase_invoice import URL, approve, count, paper, people, sent, shop  # noqa: F401
from tests.test_retail_procurement import books_ok, supplier
from tests.test_retail_products import API, balance, product
from tests.test_retail_products import shop as base_shop  # noqa: F401
from tests.test_retail_stock import client_for, grn, second_branch


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def picture(color="white", size=(60, 40), kind="JPEG", **kw):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, kind, **kw)
    return out.getvalue()


def put(c, inv, data, name="paper.jpg"):
    return c.post(f"{URL}/{inv['id']}/files", {"file": SimpleUploadedFile(name, data)}, format="multipart")


def draft(c, branch, p, ref="INV-1", sup=None, **kw):
    r = c.post(URL, paper(branch, sup or supplier(), [(p, 10, "5")], ref=ref, **kw))
    assert r.status_code == 201, r.content
    return r.json()


def test_a_picture_is_kept_without_what_is_hidden_in_it(shop, people, media):
    t, owner, branch = shop
    buyer, _, boss = people
    inv = draft(buyer, branch, product(owner))
    exif = Image.Exif()
    exif[0x0110] = "SECRET-PHONE"
    raw = picture(exif=exif)
    assert b"SECRET-PHONE" in raw
    r = put(buyer, inv, raw, "../../فاتورة.jpg")
    assert r.status_code == 201, r.content
    f = r.json()["files"][0]
    assert f["name"] == "فاتورة.jpg" and f["kind"] == "jpg"
    row = PurchaseInvoiceFile.objects.get()
    assert row.file.name.startswith(f"purchases/{t.id}/") and "paper" not in row.file.name and b"SECRET-PHONE" not in Path(row.file.path).read_bytes()
    got = boss.get(f"{URL}/{inv['id']}/files/{f['id']}")
    assert got.status_code == 200 and got["Content-Disposition"].startswith("attachment") and "no-store" in got["Cache-Control"] and got["X-Content-Type-Options"] == "nosniff"
    assert b"".join(got.streaming_content)[:3] == b"\xff\xd8\xff"
    pdf = put(buyer, inv, b"%PDF-1.7\n...", "a.pdf").json()["files"][1]
    assert pdf["kind"] == "pdf" and boss.get(f"{URL}/{inv['id']}/files/{pdf['id']}")["Content-Type"] == "application/pdf"


def test_what_is_refused(shop, people, monkeypatch):
    _, owner, branch = shop
    buyer = people[0]
    inv = draft(buyer, branch, product(owner))
    assert code(buyer.post(f"{URL}/{inv['id']}/files", {}, format="multipart")) == "invoice_file_type"
    assert code(put(buyer, inv, b"<html><script>1</script>", "a.pdf")) == "invoice_file_type"            # by what is in it, not by its name
    assert code(put(buyer, inv, picture(kind="GIF"), "a.jpg")) == "invoice_file_type"
    assert code(put(buyer, inv, b"\xff\xd8\xff" + b"0" * 50)) == "image_invalid"
    monkeypatch.setattr(papers, "MAX_BYTES", 100)
    assert code(put(buyer, inv, picture())) == "invoice_file_too_big"
    monkeypatch.undo()
    monkeypatch.setattr(papers, "MOST", 1)
    assert put(buyer, inv, picture("red")).status_code == 201
    assert code(put(buyer, inv, picture("blue"))) == "invoice_files_many"


def test_the_same_paper_twice_and_after_a_cancelled_draft(shop, people):
    _, owner, branch = shop
    buyer = people[0]
    a, sup = product(owner), supplier()
    first, second = draft(buyer, branch, a, sup=sup), draft(buyer, branch, a, ref="INV-2", sup=sup)
    assert put(buyer, first, picture()).status_code == 201
    r = put(buyer, second, picture())
    assert code(r) == "invoice_file_used" and r.json()["error"]["details"]["number"] == first["number"]
    assert buyer.post(f"{URL}/{first['id']}/cancel", {"reason": "twice"}).status_code == 200
    assert code(put(buyer, first, picture("red"))) == "purchase_wrong_status"
    assert put(buyer, second, picture()).status_code == 201
    old = PurchaseInvoiceFile.objects.get(invoice_id=first["id"])
    assert old.forget_on == business_date() + timedelta(days=90) and papers.forget_old() == 0
    path = Path(old.file.path)
    PurchaseInvoiceFile.objects.filter(id=old.id).update(forget_on=business_date())
    assert papers.forget_old() == 1 and not path.exists() and PurchaseInvoiceFile.objects.get().invoice_id == second["id"]


def test_files_no_row_names_are_swept_after_a_week(shop, people, media):
    t, owner, branch = shop
    inv = draft(people[0], branch, product(owner))
    put(people[0], inv, picture())
    kept = Path(PurchaseInvoiceFile.objects.get().file.path)
    lost, fresh = kept.with_name("lost.jpg"), kept.with_name("fresh.jpg")
    lost.write_bytes(b"x"), fresh.write_bytes(b"x")
    for p in (kept, lost):
        os.utime(p, (time.time() - 8 * 86400,) * 2)
    papers.forget_old()
    assert kept.exists() and fresh.exists() and not lost.exists()


def test_removed_only_from_a_draft_without_goods(shop, people):
    _, owner, branch = shop
    buyer, counter, boss = people
    inv = draft(buyer, branch, product(owner))
    f = put(buyer, inv, picture()).json()["files"][0]
    path, one = Path(PurchaseInvoiceFile.objects.get().file.path), f"{URL}/{inv['id']}/files/{f['id']}"
    buyer.post(f"{URL}/{inv['id']}/send", {})
    assert code(buyer.delete(one)) == "invoice_file_fixed" and path.exists()
    count(counter, inv, 10)
    boss.post(f"{URL}/{inv['id']}/send-back", {"reason": "price"})
    assert code(buyer.delete(one)) == "invoice_file_fixed"
    assert put(boss, inv, picture("red")).status_code == 201              # the approver may add one
    other = draft(buyer, branch, product(owner), ref="INV-2")
    g = put(buyer, other, picture("blue")).json()["files"][0]
    path = Path(PurchaseInvoiceFile.objects.get(id=g["id"]).file.path)
    assert buyer.delete(f"{URL}/{inv['id']}/files/{g['id']}").status_code == 404          # a file of another invoice
    assert path.exists() and buyer.delete(f"{URL}/{other['id']}/files/{g['id']}").json()["files"] == []


def test_who_sees_the_paper(shop, people, company_b):
    """It says how many came, so the one who counts sees it only afterwards."""
    from rest_framework.test import APIClient

    from apps.identity.models import User
    t, owner, branch = shop
    buyer, counter, boss = people
    with tenant_context(t.id):
        inv = sent(buyer, paper(branch, supplier(), [(product(owner), 10, "5")]))
        f = put(buyer, inv, picture()).json()["files"][0]
        one = f"{URL}/{inv['id']}/files/{f['id']}"
        assert "files" not in counter.get(f"{URL}/{inv['id']}").json() and counter.get(one).status_code == 403
        assert put(counter, inv, picture("red")).status_code == 403 and counter.delete(one).status_code == 403
        assert boss.get(one).status_code == 200
        count(counter, inv, 10)
        assert counter.get(one).status_code == 200
        far = client_for(add_member(t, "far@x.test", "branch_manager", branch=second_branch(t)), t)
        hair = client_for(add_member(t, "hair@x.test", "service_provider"), t)
    tb = company_b[0]
    with tenant_context(tb.id):
        TenantFeature.objects.update_or_create(tenant=tb, feature=Feature.objects.get(code="purchase_orders"), defaults={"enabled": True})
        other = client_for(User.objects.get(email="owner@gentle.test"), tb)
    for c in (far, hair, other, APIClient()):
        for r in (c.get(one), put(c, inv, picture("red")), c.delete(one)):
            assert r.status_code in (401, 403, 404)
    with tenant_context(t.id):
        assert PurchaseInvoiceFile.objects.count() == 1


def test_one_line_for_an_invoice_with_goods_and_delivery(shop, people):
    """Two bills and a payment over both are one invoice and one payment in the account, the statement and the ageing."""
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup = product(owner), supplier()
    inv = sent(buyer, paper(branch, sup, [(a, 10, "5")], delivery="3"))
    count(counter, inv, 8)
    approve(boss, inv["id"])
    d_from = accounting_date() - timedelta(days=1)
    acc = boss.get(API + f"purchasing/accounts/{sup.id}?from={d_from}&to={accounting_date()}").json()
    assert [(r["kind"], r["number"], r["amount"]) for r in acc["rows"]] == [("goods", inv["number"], "43.000")]
    assert acc["totals"]["goods"] == "40.000" and acc["totals"]["cost"] == "3.000" and acc["closing"] == "43.000"
    assert [(c["number"], c["qty"], c["value"]) for c in acc["claims"]] == [(inv["number"], "2", "10.000")]
    age = purchasing.payables()["suppliers"][0]
    assert age["total"] == "43.000" and [(b["number"], b["amount"], b["balance"]) for b in age["bills"]] == [(inv["number"], "43.000", "43.000")]
    # the ageing's line is paid as a whole, through the address every screen already uses
    r = boss.post(API + f"inventory/bills/{age['bills'][0]['bill_id']}/payments", {"amount": "42", "reference": "T1"})
    assert r.status_code == 201, r.content
    assert SupplierPayment.objects.count() == 2 and SupplierPayment.objects.filter(part_of__isnull=False).count() == 1
    acc = boss.get(API + f"purchasing/accounts/{sup.id}?from={d_from}&to={accounting_date()}").json()
    assert [(r["kind"], r["amount"]) for r in acc["rows"]] == [("goods", "43.000"), ("payment", "-42.000")] and acc["totals"]["payment"] == "42.000"
    old = payables.statement(supplier_accounts.Papers(None, sup), d_from, accounting_date())
    assert [(x["kind"], x["amount"]) for x in old["rows"]] == [("bill", "43.000"), ("payment", "-42.000")] and old["closing"] == "1.000"
    assert purchasing.payables()["suppliers"][0]["bills"][0]["balance"] == "1.000"
    boss.post(f"{URL}/{inv['id']}/pay", {"amount": "1", "reference": "T2"})
    c = supplier_accounts.clearance(sup, branch.legal_entity)
    assert c["why"] == "claim" and c["claimed"] == "10.000" and c["balance"] == "0.000" == str(-balance("AP_SUPPLIERS"))        # paid in full, and two pieces never came
    boss.post(f"{URL}/{inv['id']}/drop-claim", {"line_id": inv["lines"][0]["id"], "reason": "credit note"})
    assert supplier_accounts.clearance(sup, branch.legal_entity)["clear"]
    books_ok(t)


def test_goods_returned_before_the_invoice_are_told_apart(shop, people):
    from tests.test_purchase_invoice import send_goods_back
    _, owner, branch = shop
    buyer, counter, boss = people
    a, sup = product(owner), supplier()
    inv = sent(buyer, paper(branch, sup, [(a, 10, "5")]))
    got = count(counter, inv, 10)
    send_goods_back(got["receipts"][0]["id"], owner, 2)
    approve(boss, inv["id"])
    acc = supplier_accounts.account(sup, accounting_date(), accounting_date())
    assert acc["closing"] == "40.000" and [x["value"] for x in acc["returned_early"]] == ["10.000"] and acc["totals"]["return"] == "0.000"


def test_closing_a_month_names_the_purchases_that_wait(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup, today = product(owner), supplier(), accounting_date()
    period = FiscalPeriod.objects.get(legal_entity=branch.legal_entity, start_date__lte=today, end_date__gte=today)

    def found():
        return {f["code"]: (f["level"], f["count"], f["amount"]) for f in checklist(period) if f["code"] in ("invoices_to_count", "invoices_to_approve", "goods_not_invoiced")}
    assert found() == {}
    draft(buyer, branch, a, ref="INV-0", sup=sup)
    assert found() == {}                                                      # a draft is nothing yet
    inv = sent(buyer, paper(branch, sup, [(a, 10, "5")]))
    assert found() == {"invoices_to_count": ("reason", 1, "50.000")}
    count(counter, inv, 9)
    grn(owner, branch, a, 2)
    found_now = found()
    assert found_now["invoices_to_approve"] == ("reason", 1, "45.000") and found_now["goods_not_invoiced"][:2] == ("info", 1) and len(found_now) == 2
    boss.post(f"{URL}/{inv['id']}/send-back", {"reason": "look again"})
    assert found()["invoices_to_approve"] == ("reason", 1, "45.000")            # sending it back is no way round the reason
    buyer.post(f"{URL}/{inv['id']}/send", {})
    count(counter, inv, 1)
    approve(boss, inv["id"])
    assert set(found()) == {"goods_not_invoiced"}


def test_nobody_is_cleared_while_an_invoice_waits_for_its_count(shop, people):
    t, owner, branch = shop
    buyer, counter, boss = people
    a, sup = product(owner), supplier()
    first = sent(buyer, paper(branch, sup, [(a, 2, "5")]))
    count(counter, first, 2)
    approve(boss, first["id"])
    boss.post(f"{URL}/{first['id']}/pay", {"amount": "10", "reference": "T1"})
    assert supplier_accounts.clearance(sup, branch.legal_entity)["clear"]
    second = sent(buyer, paper(branch, sup, [(a, 10, "5")], ref="INV-2"))
    c = supplier_accounts.clearance(sup, branch.legal_entity)
    assert (c["clear"], c["why"], c["uncounted"], c["balance"]) == (False, "counting", "50.000", "0.000")
    boss.post(f"{URL}/{second['id']}/send-back", {"reason": "wrong price"})           # a draft again, and the supplier's paper is still here
    assert supplier_accounts.clearance(sup, branch.legal_entity)["why"] == "counting"
    period = FiscalPeriod.objects.get(legal_entity=branch.legal_entity, start_date__lte=accounting_date(), end_date__gte=accounting_date())
    assert [f["amount"] for f in checklist(period) if f["code"] == "invoices_to_count"] == ["50.000"]
    draft(buyer, branch, a, ref="INV-3", sup=sup)                                      # one that was never sent is nothing yet
    assert supplier_accounts.clearance(sup, branch.legal_entity)["uncounted"] == "50.000"
    buyer.post(f"{URL}/{second['id']}/send", {})
    count(counter, second, 6)
    assert supplier_accounts.clearance(sup, branch.legal_entity)["why"] == "unbilled"
    approve(boss, second["id"])
    count(counter, second, 1)                                                    # three are still missing, also while the one waits for the accountant
    assert [x["value"] for x in supplier_accounts.Papers(None, sup).claims()] == ["15.000"]


def test_recorded_after_the_date_on_the_paper(shop, people):
    """The line keeps the supplier's date; what the books did not have yet on that day is said beside the balance."""
    t, owner, branch = shop
    buyer, counter, boss = people
    sup, today = supplier(), accounting_date()
    before = today - timedelta(days=3)
    inv = sent(buyer, paper(branch, sup, [(product(owner), 2, "5")], on=before))
    count(counter, inv, 2)
    approve(boss, inv["id"])
    then = supplier_accounts.account(sup, before, before)
    assert then["closing"] == "10.000" == then["recorded_later"]
    assert supplier_accounts.account(sup, before, today)["recorded_later"] == "0.000"
