"""KlickPay (D-017): salon documents and platform review, credentials and webhook secret, invoice payment link,
signed webhook -> server-side status check -> receipt and ledger, and the platform's commission report."""
import hashlib
import hmac
import json
import time
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.core.services.infra import process_outbox
from apps.identity.models import User
from apps.payments.models import GatewayAccount, KycDocumentType, OnlinePayment, OnlineRefund
from apps.payments.services import klickpay
from apps.pos.models import Payment
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_phase3_operations import balance, checkout, open_drawer, salon  # noqa: F401

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


class FakeKlickPay:
    def __init__(self):
        self.calls, self.status = [], {"status": "created"}

    def __call__(self, method, url, headers, body=None):
        self.calls.append((url.rsplit("/v3", 1)[-1], headers, body))
        if url.endswith("/auth/token"):
            return 200, {"data": {"access_token": "tok"}}
        if url.endswith("/payments/general-link"):
            return 200, {"success": True, "data": {"payment_id": "QI123ABC", "payment_url": "https://pstaging.maakpay.com/checkout.php?invoice_id=QI123ABC"}}
        if url.endswith("/payments/status"):
            return 200, {"success": True, "data": {"payment_id": "QI123ABC", **self.status}}
        return 404, {}


@pytest.fixture
def kp(monkeypatch):
    fake = FakeKlickPay()
    monkeypatch.setattr(klickpay, "_http", fake)
    return fake


def subscribe(s):
    """The company bought online payments."""
    from apps.features.services import manage
    manage.grant(s["t"], "online_payments", source="addon", actor=s["owner"])


def ops():
    return client_for(User.objects.create_user("ops@k.test", "Ops-Pass-2026!!", is_platform_staff=True))


def pdf(name="doc.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 test", content_type="application/pdf")


def test_documents_review_and_activation(salon, kp):
    s = salon
    subscribe(s)
    owner = client_for(s["owner"], s["t"])
    a = owner.get("/api/v1/payments/account").json()
    assert a["status"] == "not_started" and len(a["checklist"]) == KycDocumentType.objects.filter(stage="kyc").count() >= 4
    required = [i["type"]["id"] for i in a["checklist"] if i["type"]["required"]]
    owner.post("/api/v1/payments/kyc", {"doc_type": required[0], "file": pdf()}, format="multipart")
    assert owner.post("/api/v1/payments/kyc/submit").json()["error"]["code"] == "kyc_missing_documents"
    assert owner.post("/api/v1/payments/kyc", {"doc_type": required[1], "file": SimpleUploadedFile("x.exe", b"MZ")},
                      format="multipart").json()["error"]["code"] == "kyc_file_type"
    for t in required[1:]:
        assert owner.post("/api/v1/payments/kyc", {"doc_type": t, "file": pdf()}, format="multipart").status_code == 201
    assert owner.post("/api/v1/payments/kyc/submit").json()["status"] == "under_review"
    assert owner.post("/api/v1/payments/kyc", {"doc_type": required[0], "file": pdf()}, format="multipart").json()["error"]["code"] == "kyc_locked"
    # platform rejects one document with a note -> the salon sees which one and why
    p = ops()
    detail = p.get(f"/api/v1/platform/payments/accounts/{s['t'].id}").json()
    first = detail["checklist"][0]["doc"]["id"]
    assert p.get(f"/api/v1/platform/payments/kyc/{first}/file").status_code == 200
    assert p.post(f"/api/v1/platform/payments/kyc/{first}/review", {"accept": False}, format="json").json()["error"]["code"] == "kyc_note_required"
    r = p.post(f"/api/v1/platform/payments/kyc/{first}/review", {"accept": False, "note": "الرخصة منتهية"}, format="json").json()
    assert r["account_status"] == "needs_changes"
    mine = owner.get("/api/v1/payments/account").json()
    assert mine["status"] == "needs_changes" and mine["checklist"][0]["doc"]["note"] == "الرخصة منتهية"
    owner.post("/api/v1/payments/kyc", {"doc_type": required[0], "file": pdf("new.pdf")}, format="multipart")
    assert owner.post("/api/v1/payments/kyc/submit").json()["status"] == "under_review"
    # activation needs credentials and a webhook secret; the secret is shown once
    assert p.patch(f"/api/v1/platform/payments/accounts/{s['t'].id}", {"status": "active"}, format="json").json()["error"]["code"] == "gateway_incomplete"
    r = p.patch(f"/api/v1/platform/payments/accounts/{s['t'].id}", {"client_id": "cid", "client_secret": "csecret", "new_webhook_secret": True,
                                                                 "commission_percent": "1.50", "commission_fixed": "0.050"}, format="json").json()
    assert r["webhook_secret"] and "/api/v1/payments/klickpay/webhook/" in r["webhook_url"] and "client_secret" not in r
    again = p.get(f"/api/v1/platform/payments/accounts/{s['t'].id}").json()
    assert "webhook_secret" not in again and again["has_secret"]
    assert p.patch(f"/api/v1/platform/payments/accounts/{s['t'].id}", {"status": "active"}, format="json").json()["status"] == "active"
    assert client_for(s["owner"], s["t"]).get("/api/v1/platform/payments/accounts").status_code == 403


def _activate(s):
    subscribe(s)
    p = ops()
    r = p.patch(f"/api/v1/platform/payments/accounts/{s['t'].id}", {"client_id": "cid", "client_secret": "csecret", "new_webhook_secret": True,
                                                                 "commission_percent": "2.00", "commission_fixed": "0.100", "status": "active"},
                format="json").json()
    return p, r["webhook_url"].rsplit("/", 1)[1], r["webhook_secret"]


def _signed(secret, body, ts=None):
    raw = json.dumps(body).encode()
    ts = str(ts or int(time.time()))
    return raw, {"HTTP_X_KLICKPAY_SIGNATURE": hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(),
                 "HTTP_X_KLICKPAY_TIMESTAMP": ts, "HTTP_X_KLICKPAY_EVENT": body["event_type"]}


def _credit_invoice(s):
    c = client_for(s["manager"], s["t"])
    cust = c.post("/api/v1/customers", {"full_name": "أم يوسف", "phone": "55551111"}, format="json").json()
    open_drawer(s)
    return checkout(s, s["manager"], [{"service_id": s["wash"].id}], customer_id=cust["id"], key="c2").json()


def test_pay_link_then_signed_webhook_records_the_receipt(salon, kp):
    s = salon
    p, token, secret = _activate(s)
    inv = _credit_invoice(s)
    m = client_for(s["manager"], s["t"])
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {"send": False}, format="json")
    assert r.status_code == 200 and r.json()["payment_url"].startswith("https://") and r.json()["amount"] == "15.000"
    sent = kp.calls[-1][2]
    assert sent["transction_amount"] == 15.0 and sent["success_page"].endswith("/pay/" + r.json()["reference"]) and sent["source"] == "web_app"
    assert m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["reference"] == r.json()["reference"]  # reused
    hook = f"/api/v1/payments/klickpay/webhook/{token}"
    body = {"invoice_id": "QI123ABC", "payment_id": "617010000149659", "event_type": "payment.success", "amount": "15.000", "result": "CAPTURED"}
    raw, h = _signed("wrong", body)
    assert APIClient().post(hook, raw, content_type="application/json", **h).status_code == 401
    raw, h = _signed(secret, body, ts=int(time.time()) - 3600)
    assert APIClient().post(hook, raw, content_type="application/json", **h).status_code == 401        # stale
    # the webhook alone records nothing: KlickPay still says "created"
    raw, h = _signed(secret, body)
    assert APIClient().post(hook, raw, content_type="application/json", **h).json()["result"] == "ok"
    process_outbox()
    with tenant_context(s["t"].id):
        assert OnlinePayment.objects.get().status == "created" and not Payment.objects.filter(method="online").exists()
    # paid at KlickPay -> the check writes the receipt once; a re-delivery is ignored
    kp.status = {"status": "paid", "result": "CAPTURED", "amount": "15.000", "payment_method": "KNET"}
    raw, h = _signed(secret, body)
    assert APIClient().post(hook, raw, content_type="application/json", **h).json()["result"] == "duplicate"   # same event again
    process_outbox()
    raw, h = _signed(secret, body)
    APIClient().post(hook, raw, content_type="application/json", **h)
    process_outbox()
    with tenant_context(s["t"].id):
        op = OnlinePayment.objects.get()
        assert op.status == "paid" and op.method == "KNET" and Payment.objects.filter(method="online").count() == 1
    assert balance(s, "GATEWAY_CLEARING") == D("15.000") and balance(s, "AR_CUSTOMERS") == 0
    assert m.get(f"/api/v1/pos/invoices/{inv['id']}").json()["state"]["balance"] == "0.000"
    shown = APIClient().get(f"/api/v1/public/pay/{op.reference}").json()
    assert shown["status"] == "paid" and shown["retail"] is False
    type(s["t"]).objects.filter(pk=s["t"].pk).update(default_business_type="retail")     # a shop's page has another look
    assert APIClient().get(f"/api/v1/public/pay/{op.reference}").json()["retail"] is True
    rep = p.get("/api/v1/platform/payments/report").json()
    row = next(x for x in rep["rows"] if x["tenant_id"] == s["t"].id)
    assert row["paid_count"] == 1 and row["paid_amount"] == "15.000" and row["commission"] == "0.400"   # 2% + 0.100


def test_amount_mismatch_goes_to_review_and_till_cannot_fake_online(salon, kp):
    s = salon
    _activate(s)
    inv = _credit_invoice(s)
    m = client_for(s["manager"], s["t"])
    ref = m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["reference"]
    kp.status = {"status": "paid", "result": "CAPTURED", "amount": "1.000"}
    APIClient().get(f"/api/v1/public/pay/{ref}")
    process_outbox()
    with tenant_context(s["t"].id):
        assert OnlinePayment.objects.get().status == "review" and not Payment.objects.filter(method="online").exists()
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/payments", {"payments": [{"method": "online", "amount": "15.000", "reference": "x"}]},
               format="json", HTTP_IDEMPOTENCY_KEY="p1")
    assert r.status_code in (400, 422) and r.json()["error"]["code"] in ("invalid", "payment_method_unknown")


def test_declined_payment_counts_as_failed(salon, kp):
    s = salon
    p, _, _ = _activate(s)
    inv = _credit_invoice(s)
    ref = client_for(s["manager"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["reference"]
    kp.status = {"status": "declined", "result": "NOT CAPTURED"}
    APIClient().get(f"/api/v1/public/pay/{ref}")
    process_outbox()
    row = next(x for x in p.get("/api/v1/platform/payments/report").json()["rows"] if x["tenant_id"] == s["t"].id)
    assert row["failed_count"] == 1 and row["paid_count"] == 0 and row["commission"] == "0.000"


def test_link_needs_an_active_account(salon, kp):
    s = salon
    subscribe(s)
    inv = _credit_invoice(s)
    r = client_for(s["manager"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json")
    assert r.json()["error"]["code"] == "gateway_not_active"


def _unsubscribe(s):
    from apps.features.services import manage
    manage.end_grant(s["t"], "online_payments", actor=s["owner"], reason="ended")


def test_only_a_subscribed_company_opens_it(salon, kp):
    s = salon
    o, m, inv = client_for(s["owner"], s["t"]), client_for(s["manager"], s["t"]), _credit_invoice(s)
    asks = [("get", "payments/account"), ("patch", "payments/account"), ("post", "payments/kyc"), ("post", "payments/kyc/submit"),
            ("get", "payments/contract"), ("get", "payments/kyc/1/file"), ("post", f"pos/invoices/{inv['id']}/pay-link")]
    for method, path in asks:
        r = getattr(o, method)("/api/v1/" + path)
        assert r.status_code == 403 and r.json()["error"]["code"] == "feature_disabled", path
    subscribe(s)
    assert o.get("/api/v1/payments/account").json()["status"] == "not_started"
    assert m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["error"]["code"] == "gateway_not_active"


def test_money_already_on_its_way_arrives_after_the_subscription_ends(salon, kp):
    s = salon
    p, token, secret = _activate(s)
    inv, m = _credit_invoice(s), client_for(s["manager"], s["t"])
    ref = m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["reference"]
    _unsubscribe(s)
    assert m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["error"]["code"] == "feature_disabled"
    kp.status = {"status": "paid", "result": "CAPTURED", "amount": "15.000", "payment_method": "KNET"}
    raw, h = _signed(secret, {"event_type": "payment.success", "payment_id": "QI123ABC"})
    assert APIClient().post(f"/api/v1/payments/klickpay/webhook/{token}", raw, content_type="application/json", **h).status_code == 200
    process_outbox()
    row = m.get("/api/v1/payments/online").json()[0]
    assert (row["reference"], row["status"], row["refundable"]) == (ref, "paid", "15.000")


def test_a_company_that_had_it_keeps_it(salon):
    import importlib
    from django.apps import apps
    from apps.features.services.resolve import has
    s, mig = salon, importlib.import_module("apps.features.migrations.0015_online_payments")
    with tenant_context(s["t"].id):
        acc = GatewayAccount.objects.create()
        mig.seed(apps, None)
        assert not has(s["t"].id, "online_payments")      # opened the page once, nothing more
        GatewayAccount.objects.filter(id=acc.id).update(status="active")
        mig.seed(apps, None)
        mig.seed(apps, None)
        assert has(s["t"].id, "online_payments")


# ---------- refunds ----------
class RefundingKlickPay(FakeKlickPay):
    def __init__(self):
        super().__init__()
        self.refund_code = "REFUND_SUCCESS"

    def __call__(self, method, url, headers, body=None):
        if "/refunds/" in url:
            self.calls.append((url.rsplit("/v3", 1)[-1], headers, body))
            if self.refund_code == "REFUND_SUCCESS":
                return 200, {"success": True, "code": "REFUND_SUCCESS", "data": {"refund_reference": "RF1", "refund_status": "success"}}
            if self.refund_code == "INSUFFICIENT_BALANCE":
                return 422, {"success": False, "code": "INSUFFICIENT_BALANCE", "details": {"refund_reference": "RF2", "shortfall_amount": "3.153"}}
            return 422, {"success": False, "code": "REFUND_FAILED", "details": {"refund_reference": "RF3", "gateway": {"message": "Gateway error"}}}
        return super().__call__(method, url, headers, body)


@pytest.fixture
def kpr(monkeypatch):
    fake = RefundingKlickPay()
    monkeypatch.setattr(klickpay, "_http", fake)
    return fake


def _paid_online_invoice(s, kp):
    p, token, secret = _activate(s)
    inv = _credit_invoice(s)
    m = client_for(s["manager"], s["t"])
    ref = m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["reference"]
    kp.status = {"status": "paid", "result": "CAPTURED", "amount": "15.000", "payment_method": "KNET"}
    APIClient().get(f"/api/v1/public/pay/{ref}")
    process_outbox()
    return p, token, secret, inv, m


def test_online_refund_after_a_return(salon, kpr):
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    # nothing owed yet: no refund without a return first
    assert m.post(f"/api/v1/pos/invoices/{inv['id']}/online-refund", {"amount": "5.000", "reason": "x"}, format="json").json()["error"]["code"] == "refund_more_than_owed"
    m.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "5.000"}],
                                                               "reason": "خدمة ناقصة"}, format="json", HTTP_IDEMPOTENCY_KEY="cn1")
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/online-refund", {"amount": "5.000", "reason": "خدمة ناقصة"}, format="json").json()
    assert r["refunds"][0]["status"] == "success" and kpr.calls[-1][0] == "/refunds/partial" and kpr.calls[-1][2]["refund_amount"] == "5.000"
    assert balance(s, "GATEWAY_CLEARING") == D("10.000")
    assert m.get(f"/api/v1/pos/invoices/{inv['id']}").json()["state"]["balance"] == "0.000"
    assert client_for(s["cashier"], s["t"]).post(f"/api/v1/pos/invoices/{inv['id']}/online-refund", {"amount": "1", "reason": "x"},
                                                 format="json").status_code == 403
    row = next(x for x in p.get("/api/v1/platform/payments/report").json()["rows"] if x["tenant_id"] == s["t"].id)
    assert row["refunded_amount"] == "5.000"


def test_refund_waits_for_wallet_then_webhook_completes_it(salon, kpr):
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    m.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "15.000"}],
                                                               "reason": "إلغاء"}, format="json", HTTP_IDEMPOTENCY_KEY="cn2")
    kpr.refund_code = "INSUFFICIENT_BALANCE"
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/online-refund", {"amount": "15.000", "reason": "إلغاء"}, format="json").json()
    assert r["refunds"][0]["status"] == "pending" and kpr.calls[-1][0] == "/refunds/full"
    assert balance(s, "GATEWAY_CLEARING") == D("15.000")                      # nothing posted while it waits
    assert m.post(f"/api/v1/pos/invoices/{inv['id']}/online-refund", {"amount": "1.000", "reason": "x"},
                  format="json").json()["error"]["code"] == "refund_more_than_owed"   # no double refund while pending
    assert m.post(f"/api/v1/pos/invoices/{inv['id']}/refunds", {"method": "cash", "amount": "1.000"}, format="json",
                  HTTP_IDEMPOTENCY_KEY="cash1").json()["error"]["code"] == "refund_more_than_owed"   # nor from the drawer
    body = {"invoice_id": "QI123ABC", "payment_id": "QI123ABC", "refund_reference": "RF2", "event_type": "refund.success", "refund_status": "success"}
    raw, h = _signed(secret, body)
    APIClient().post(f"/api/v1/payments/klickpay/webhook/{token}", raw, content_type="application/json", **h)
    assert balance(s, "GATEWAY_CLEARING") == 0
    assert m.get(f"/api/v1/pos/invoices/{inv['id']}").json()["state"]["balance"] == "0.000"


def _losing_answers(monkeypatch, kpr, lost, before_sending=False):
    """KlickPay does as told, but its first `lost` answers never reach us (or: it cannot be reached at all)."""
    sent = []

    def http(method, url, headers, body=None):
        if before_sending and url.endswith("/auth/token") and lost > 0:
            raise klickpay.GatewayUnavailable(message="no connection")
        if "/refunds/" in url:
            sent.append(body)
            if not before_sending and len(sent) <= lost:
                raise klickpay.GatewayUnavailable(message="timed out")
        return kpr(method, url, headers, body)
    monkeypatch.setattr(klickpay, "_http", http)
    return sent


def _returned(s, inv, m, amount="5.000"):
    m.post(f"/api/v1/pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": amount}],
                                                               "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="cn-lost")


def _refund_hook(token, secret, event="refund.success", ref="RF1"):
    raw, h = _signed(secret, {"invoice_id": "QI123ABC", "payment_id": "QI123ABC", "refund_reference": ref, "event_type": event})
    assert APIClient().post(f"/api/v1/payments/klickpay/webhook/{token}", raw, content_type="application/json", **h).status_code == 200


def _old(s, **kw):
    """Past the time in which the answer may still come."""
    from datetime import timedelta
    from django.utils import timezone
    with tenant_context(s["t"].id):
        OnlineRefund.objects.filter(**kw).update(created_at=timezone.now() - timedelta(minutes=5))
        return OnlineRefund.objects.get(**kw)


def _decide(s, r, key, who="owner", **body):
    return client_for(s[who], s["t"]).post(f"/api/v1/payments/refunds/{r.id}/decide", body, format="json", HTTP_IDEMPOTENCY_KEY=key)


def test_lost_refund_answer_is_settled_by_its_webhook(salon, kpr, monkeypatch):
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    _returned(s, inv, m)
    sent = _losing_answers(monkeypatch, kpr, 1)
    url = f"/api/v1/pos/invoices/{inv['id']}/online-refund"
    r = m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    assert r.status_code == 200 and r.json()["refunds"][0]["status"] == "requested"
    assert m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k2").json()["error"]["code"] == "refund_more_than_owed"
    for _ in range(2):
        _refund_hook(token, secret)
    assert len(sent) == 1 and balance(s, "GATEWAY_CLEARING") == D("10.000")
    assert m.get(f"/api/v1/pos/invoices/{inv['id']}").json()["state"]["balance"] == "0.000"


def test_refund_webhook_is_not_guessed_between_two(salon, kpr, monkeypatch):
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    _returned(s, inv, m)
    _losing_answers(monkeypatch, kpr, 2)
    for key in ("k1", "k2"):
        assert m.post(f"/api/v1/pos/invoices/{inv['id']}/online-refund", {"amount": "2.500", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY=key).status_code == 200
    _refund_hook(token, secret)
    with tenant_context(s["t"].id):
        assert [r.status for r in OnlineRefund.objects.all()] == ["requested", "requested"]
    assert balance(s, "GATEWAY_CLEARING") == D("15.000")


def test_refund_that_never_left_can_be_sent_again(salon, kpr, monkeypatch):
    from django.core.cache import cache
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    _returned(s, inv, m)
    cache.clear()
    sent = _losing_answers(monkeypatch, kpr, 1, before_sending=True)
    url = f"/api/v1/pos/invoices/{inv['id']}/online-refund"
    assert m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k1").status_code == 424
    assert sent == []
    monkeypatch.setattr(klickpay, "_http", kpr)
    assert m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k2").json()["refunds"][0]["status"] == "success"


def test_someone_decides_a_refund_without_an_answer(salon, kpr, monkeypatch):
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    _returned(s, inv, m)
    _losing_answers(monkeypatch, kpr, 2)
    url = f"/api/v1/pos/invoices/{inv['id']}/online-refund"
    m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    with tenant_context(s["t"].id):
        r = OnlineRefund.objects.get()
    assert _decide(s, r, "d0", action="done", reference="RF1").json()["error"]["code"] == "refund_in_progress"   # the answer may still come
    r = _old(s, id=r.id)
    assert _decide(s, r, "d1", who="cashier", action="done", reference="RF1").status_code == 403
    assert _decide(s, r, "d2", action="done").status_code == 400 and _decide(s, r, "d3", action="not_done").status_code == 400
    assert _decide(s, r, "d4", action="again").json()["error"]["code"] == "refund_not_waiting"
    assert _decide(s, r, "d5", action="not_done", note="مش موجود في اللوحة").json()["status"] == "failed"
    assert balance(s, "GATEWAY_CLEARING") == D("15.000")
    # the money is free again: a second refund, and this one did go through
    m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k2")
    r = _old(s, status="requested")
    assert _decide(s, r, "d6", action="done", reference="RF9").json()["status"] == "success"
    assert _decide(s, r, "d6", action="done", reference="RF9").json()["status"] == "success"          # the same click again
    assert _decide(s, r, "d7", action="done", reference="RF8").json()["error"]["code"] == "refund_not_waiting"
    _refund_hook(token, secret, ref="RF9")
    assert balance(s, "GATEWAY_CLEARING") == D("10.000")


def test_refund_decision_is_closed_to_other_companies(salon, kpr, monkeypatch, company_b):
    from tests.conftest import add_member
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    _returned(s, inv, m)
    _losing_answers(monkeypatch, kpr, 1)
    m.post(f"/api/v1/pos/invoices/{inv['id']}/online-refund", {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    r = _old(s)
    b_co = company_b[0]
    stranger = add_member(b_co, "boss@b.test", "owner")
    with tenant_context(s["t"].id):
        from apps.tenancy.models import Branch
        inside = OnlinePayment.objects.get().invoice.branch_id
        elsewhere = Branch.objects.exclude(id=inside).first()
    neighbour = add_member(s["t"], "boss@other-branch.test", "owner", branch=elsewhere)
    body = {"action": "done", "reference": "RF1"}
    assert client_for(stranger, b_co).post(f"/api/v1/payments/refunds/{r.id}/decide", body, format="json", HTTP_IDEMPOTENCY_KEY="x").status_code == 404
    assert client_for(neighbour, s["t"]).post(f"/api/v1/payments/refunds/{r.id}/decide", body, format="json", HTTP_IDEMPOTENCY_KEY="y").status_code == 403
    assert APIClient().post(f"/api/v1/payments/refunds/{r.id}/decide", body, format="json").status_code in (401, 403)
    with tenant_context(s["t"].id):
        assert OnlineRefund.objects.get().status == "requested"
    assert _decide(s, r, "own", **body).json()["status"] == "success"


# ---------- booking deposits ----------
def _app_booking(s, kp, hours=48, set_policy=True):
    from datetime import timedelta
    from django.utils import timezone
    from apps.catalog.services.pricing import set_price
    from apps.customers.models import Beneficiary, Customer
    from apps.customers.services import otp
    from apps.platform.models import TenantDomain
    from apps.staff.models import StaffBranch, StaffSkill, WorkingHours
    p, token, secret = _activate(s)
    owner = client_for(s["owner"], s["t"])
    if set_policy:
        assert owner.patch("/api/v1/payments/account", {"deposit_mode": "percent", "deposit_value": "50", "deposit_refund_hours": 24},
                           format="json").json()["deposit"]["mode"] == "percent"
    host = TenantDomain.objects.filter(tenant=s["t"]).first().host
    with tenant_context(s["t"].id):
        c = Customer.objects.create(full_name="سارة", phone="96555552222")
        kid = Beneficiary.objects.create(customer=c, full_name="ليلى", relation="child")
        tok = otp.issue_token(s["t"], c)
        from apps.tenancy.models import Branch
        Branch.objects.filter(id=s["b"]["HAW"].id).update(opens_at="00:00", closes_at="23:59")
        for st in s["staff"]:
            for d in range(7):
                WorkingHours.objects.get_or_create(staff=st, branch=s["b"]["HAW"], weekday=d, defaults={"starts_at": "00:00", "ends_at": "23:59"})
    app = APIClient(HTTP_HOST=host, HTTP_AUTHORIZATION=f"Customer {tok}")
    day = (timezone.localtime() + timedelta(hours=hours)).date()
    slots = app.get("/api/v1/app/slots", {"branch_id": s["b"]["HAW"].id, "service_id": s["wash"].id, "date": str(day)}).json()["slots"]
    assert slots, "no free slots"
    r = app.post("/api/v1/app/bookings", {"branch_id": s["b"]["HAW"].id, "service_id": s["wash"].id, "beneficiary_id": kid.id,
                                          "starts_at": slots[-1]["starts_at"]}, format="json", HTTP_IDEMPOTENCY_KEY=f"b{hours}")
    assert r.status_code == 201, r.content
    return p, app, r.json(), c


def test_deposit_paid_then_applied_at_checkout(salon, kpr):
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    assert b["deposit"]["amount"] == "7.500" and b["deposit"]["status"] == "pending" and b["pay_url"].startswith("https://")
    with tenant_context(s["t"].id):
        op = OnlinePayment.objects.get(purpose="deposit")
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500", "payment_method": "KNET"}
    APIClient().get(f"/api/v1/public/pay/{op.reference}")
    process_outbox()
    assert app.get("/api/v1/app/bookings").json()[0]["deposit"]["status"] == "paid"
    assert balance(s, "CUSTOMER_DEPOSITS") == D("-7.500") and balance(s, "GATEWAY_CLEARING") == D("7.500")
    from apps.booking.models import Appointment
    with tenant_context(s["t"].id):
        Appointment.objects.filter(id=b["id"]).update(status="completed")
    from tests.test_phase3_operations import open_drawer
    open_drawer(s)
    r = checkout(s, s["cashier"], [{"service_id": s["wash"].id}], [{"method": "cash", "amount": "7.500"}], customer_id=c.id,
                 appointment_id=b["id"], key="dep1")
    assert r.status_code == 201, r.content
    assert r.json()["state"]["balance"] == "0.000" and {x["method"] for x in r.json()["payments"]} == {"cash", "deposit"}
    assert balance(s, "CUSTOMER_DEPOSITS") == 0


def test_deposit_cancel_in_time_refunds_late_keeps(salon, kpr):
    s = salon
    p, app, b, c = _app_booking(s, kpr, hours=48)
    with tenant_context(s["t"].id):
        op = OnlinePayment.objects.get(purpose="deposit")
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    APIClient().get(f"/api/v1/public/pay/{op.reference}")
    process_outbox()
    assert app.post(f"/api/v1/app/bookings/{b['id']}/cancel").status_code == 200
    process_outbox()
    assert app.get("/api/v1/app/bookings").json()[0]["deposit"]["status"] == "refunded"
    assert balance(s, "CUSTOMER_DEPOSITS") == 0 and balance(s, "GATEWAY_CLEARING") == 0
    # a later booking, then a no-show: the salon keeps the deposit
    from apps.booking.models import Appointment
    from apps.booking.services.appointments import set_status
    with tenant_context(s["t"].id):
        a = Appointment.objects.get(id=b["id"])
        a2 = Appointment.objects.create(branch=a.branch, customer=a.customer, beneficiary=a.beneficiary, starts_at=a.starts_at,
                                        ends_at=a.ends_at, business_date=a.business_date, source="online", deposit_amount="7.500", deposit_status="paid")
        OnlinePayment.objects.create(reference="DX-1", purpose="deposit", appointment=a2, amount="7.500", status="paid", gateway_id="QIX")
        from apps.accounting.services.posting import Line, accounting_date, post_entry
        post_entry(legal_entity_id=a.branch.legal_entity_id, entry_date=accounting_date(), kind="auto", branch_id=a.branch_id,
                   lines=[Line("GATEWAY_CLEARING", debit=D("7.500")), Line("CUSTOMER_DEPOSITS", credit=D("7.500"))])
        set_status(a2, "no_show", reason="ما جاش")
        assert Appointment.objects.get(id=a2.id).deposit_status == "forfeited"
    assert balance(s, "CUSTOMER_DEPOSITS") == 0 and balance(s, "OTHER_INCOME") == D("-7.500")


def test_unpaid_deposit_releases_the_slot(salon, kpr):
    from apps.booking.models import Appointment
    from apps.core.models import OutboxEvent
    from django.utils import timezone
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    OutboxEvent.objects.filter(topic="deposit.expire").update(available_at=timezone.now())
    process_outbox()
    with tenant_context(s["t"].id):
        a = Appointment.objects.get(id=b["id"])
        assert a.status == "cancelled" and a.deposit_status == "expired"
        assert OnlinePayment.objects.get(purpose="deposit").status == "voided"


def _hook(token, secret, event="payment.success"):
    raw, h = _signed(secret, {"invoice_id": "QI123ABC", "payment_id": "QI123ABC", "event_type": event})
    assert APIClient().post(f"/api/v1/payments/klickpay/webhook/{token}", raw, content_type="application/json", **h).status_code == 200


def _hold_ends():
    from apps.core.models import OutboxEvent
    from django.utils import timezone
    OutboxEvent.objects.filter(topic="deposit.expire").update(available_at=timezone.now())
    process_outbox()


def _deposit(s, b):
    from apps.booking.models import Appointment
    with tenant_context(s["t"].id):
        return OnlinePayment.objects.get(purpose="deposit"), Appointment.objects.get(id=b["id"])


def _hook_of(s):
    from apps.core.secrets import decrypt
    with tenant_context(s["t"].id):
        acc = GatewayAccount.objects.get()
        return acc.webhook_token, decrypt(acc.webhook_secret_enc)


def test_deposit_paid_after_the_hold_goes_back_once(salon, kpr):
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    _hold_ends()
    assert _deposit(s, b)[0].status == "voided"
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    for _ in range(3):   # KlickPay repeats its webhook
        _hook(*_hook_of(s))
        process_outbox()
        process_outbox()
    op, a = _deposit(s, b)
    assert op.status == "paid" and a.status == "cancelled" and a.deposit_status == "refunded"
    with tenant_context(s["t"].id):
        assert [(r.amount, r.status) for r in op.refunds.all()] == [(D("7.500"), "success")]
    assert balance(s, "CUSTOMER_DEPOSITS") == 0 and balance(s, "GATEWAY_CLEARING") == 0


def test_no_answer_when_the_hold_ends_is_not_unpaid(salon, kpr, monkeypatch):
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}   # paid, but KlickPay is down when we ask
    real = klickpay.payment_status

    def down(*a, **k):
        raise klickpay.GatewayUnavailable()
    monkeypatch.setattr(klickpay, "payment_status", down)
    _hold_ends()
    op, a = _deposit(s, b)
    assert op.status == "created" and a.status == "booked" and a.deposit_status == "pending"
    monkeypatch.setattr(klickpay, "payment_status", real)
    _hold_ends()
    op, a = _deposit(s, b)
    assert op.status == "paid" and a.status == "booked" and a.deposit_status == "paid"
    assert balance(s, "CUSTOMER_DEPOSITS") == D("-7.500")


def test_slot_is_released_when_klickpay_stays_down_and_the_money_still_goes_back(salon, kpr, monkeypatch):
    from apps.core.models import OutboxEvent
    from apps.core.services.infra import MAX_ATTEMPTS
    from django.utils import timezone
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    real = klickpay.payment_status

    def down(*a, **k):
        raise klickpay.GatewayUnavailable()
    monkeypatch.setattr(klickpay, "payment_status", down)
    for n in range(MAX_ATTEMPTS):
        assert _deposit(s, b)[1].status == "booked", n
        _hold_ends()
    op, a = _deposit(s, b)
    assert op.status == "voided" and a.status == "cancelled"
    monkeypatch.setattr(klickpay, "payment_status", real)
    OutboxEvent.objects.filter(topic="klickpay.confirm").update(available_at=timezone.now())   # no webhook: our own later check
    process_outbox()
    process_outbox()
    op, a = _deposit(s, b)
    assert op.status == "paid" and a.deposit_status == "refunded" and balance(s, "GATEWAY_CLEARING") == 0


@pytest.mark.parametrize("ended,goes_back", [("no_show", True), ("invoiced", True), ("arrived", False)])
def test_late_deposit_goes_back_only_when_the_visit_can_no_longer_use_it(salon, kpr, ended, goes_back):
    from apps.booking.models import Appointment
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    with tenant_context(s["t"].id):
        Appointment.objects.filter(id=b["id"]).update(status=ended)
    _hold_ends()
    assert _deposit(s, b)[0].status == "voided"
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    _hook(*_hook_of(s))
    process_outbox()
    process_outbox()
    op, a = _deposit(s, b)
    assert op.status == "paid" and a.status == ended and a.deposit_status == ("refunded" if goes_back else "paid")
    assert balance(s, "CUSTOMER_DEPOSITS") == (0 if goes_back else D("-7.500"))


def test_failed_deposit_can_be_paid_again_and_releases_the_slot_if_not(salon, kpr):
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    kpr.status = {"status": "failed", "result": "NOT CAPTURED"}
    _hook(*_hook_of(s), event="payment.failed")
    process_outbox()
    op, a = _deposit(s, b)
    assert op.status == "failed" and a.status == "booked"      # there is time to try another card
    _hold_ends()
    op, a = _deposit(s, b)
    assert op.status == "voided" and a.status == "cancelled" and a.deposit_status == "expired"


@pytest.mark.parametrize("first", ["failed", "declined"])
def test_invoice_paid_on_a_second_try(salon, kpr, first):
    s = salon
    p, token, secret = _activate(s)
    inv = _credit_invoice(s)
    m = client_for(s["manager"], s["t"])
    ref = m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json").json()["reference"]
    kpr.status = {"status": first, "result": "NOT CAPTURED"}
    _hook(token, secret, event="payment.failed")
    process_outbox()
    with tenant_context(s["t"].id):
        assert OnlinePayment.objects.get(reference=ref).status == first
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "15.000"}
    for _ in range(2):
        _hook(token, secret)
        process_outbox()
    with tenant_context(s["t"].id):
        op = OnlinePayment.objects.get(reference=ref)
        assert op.status == "paid" and op.detail == "" and Payment.objects.filter(method="online").count() == 1
    assert m.get(f"/api/v1/pos/invoices/{inv['id']}").json()["state"]["balance"] == "0.000"
    assert balance(s, "GATEWAY_CLEARING") == D("15.000")


def test_old_failed_link_paid_after_the_invoice_was_settled_waits_for_review(salon, kpr):
    s = salon
    p, token, secret = _activate(s)
    inv = _credit_invoice(s)
    m = client_for(s["manager"], s["t"])
    m.post(f"/api/v1/pos/invoices/{inv['id']}/pay-link", {}, format="json")
    kpr.status = {"status": "failed", "result": "NOT CAPTURED"}
    _hook(token, secret, event="payment.failed")
    process_outbox()
    r = m.post(f"/api/v1/pos/invoices/{inv['id']}/payments", {"payments": [{"method": "cash", "amount": "15.000"}]}, format="json", HTTP_IDEMPOTENCY_KEY="pc")
    assert r.status_code == 201, r.content
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "15.000"}
    _hook(token, secret)
    process_outbox()
    with tenant_context(s["t"].id):
        assert OnlinePayment.objects.get().status == "review" and not Payment.objects.filter(method="online").exists()


def test_lost_deposit_refund_is_never_sent_twice(salon, kpr, monkeypatch):
    from apps.core.models import OutboxEvent
    from django.utils import timezone
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    _hook(*_hook_of(s))
    process_outbox()
    sent = _losing_answers(monkeypatch, kpr, 5)
    assert app.post(f"/api/v1/app/bookings/{b['id']}/cancel").status_code == 200
    for _ in range(4):
        OutboxEvent.objects.filter(status="pending").update(available_at=timezone.now())
        process_outbox()
    assert len(sent) == 1 and _deposit(s, b)[1].deposit_status == "refunding"
    _refund_hook(*_hook_of(s))
    assert _deposit(s, b)[1].deposit_status == "refunded" and balance(s, "CUSTOMER_DEPOSITS") == 0


def test_refund_that_went_through_is_not_sent_again_when_recording_fails(salon, kpr, monkeypatch):
    from apps.core.models import OutboxEvent
    from apps.payments.services import refunds
    from django.utils import timezone
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    _hook(*_hook_of(s))
    process_outbox()
    sent, record = _losing_answers(monkeypatch, kpr, 0), refunds.apply_success

    def broken(r):
        raise RuntimeError("books are closed")
    monkeypatch.setattr(refunds, "apply_success", broken)
    assert app.post(f"/api/v1/app/bookings/{b['id']}/cancel").status_code == 200
    for _ in range(3):
        OutboxEvent.objects.filter(status="pending").update(available_at=timezone.now())
        process_outbox()
    assert len(sent) == 1
    monkeypatch.setattr(refunds, "apply_success", record)
    r = _old(s)
    assert (r.status, r.refund_reference) == ("requested", "RF1")
    assert _decide(s, r, "r1", action="done", reference="RF1").json()["status"] == "success"
    assert _deposit(s, b)[1].deposit_status == "refunded" and balance(s, "CUSTOMER_DEPOSITS") == 0


def test_deposit_refund_that_never_left_is_kept_for_someone_to_send(salon, kpr, monkeypatch):
    from apps.core.models import OutboxEvent
    from apps.core.services.infra import MAX_ATTEMPTS
    from django.core.cache import cache
    from django.utils import timezone
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    _hook(*_hook_of(s))
    process_outbox()
    cache.clear()
    sent = _losing_answers(monkeypatch, kpr, 1, before_sending=True)
    assert app.post(f"/api/v1/app/bookings/{b['id']}/cancel").status_code == 200
    for _ in range(MAX_ATTEMPTS):
        with tenant_context(s["t"].id):
            assert not OnlineRefund.objects.exists()
        OutboxEvent.objects.filter(status="pending").update(available_at=timezone.now())
        process_outbox()
    with tenant_context(s["t"].id):
        r = OnlineRefund.objects.get()
    assert r.status == "failed" and sent == []
    monkeypatch.setattr(klickpay, "_http", kpr)
    assert _decide(s, r, "a1", action="again").json()["status"] == "success" and kpr.calls[-1][0] == "/refunds/full"
    assert _decide(s, r, "a2", action="again").json()["error"]["code"] == "refund_too_much"
    assert _deposit(s, b)[1].deposit_status == "refunded" and balance(s, "CUSTOMER_DEPOSITS") == 0


def _failed_refund(s, kpr, ref="OLD1"):
    """The one refund so far, which KlickPay said had failed."""
    with tenant_context(s["t"].id):
        assert OnlineRefund.objects.get().status == "failed"
        OnlineRefund.objects.update(refund_reference=ref)
    kpr.refund_code = "REFUND_SUCCESS"


def _refund_rows(s):
    with tenant_context(s["t"].id):
        return [(r.refund_reference, r.status, r.detail) for r in OnlineRefund.objects.order_by("id")]


@pytest.mark.parametrize("meanwhile", ["nothing", "online", "cash"])
def test_failed_invoice_refund_that_goes_through_after_all(salon, kpr, meanwhile):
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    _returned(s, inv, m)
    kpr.refund_code = "REFUND_FAILED"
    url = f"/api/v1/pos/invoices/{inv['id']}"
    m.post(f"{url}/online-refund", {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    _failed_refund(s, kpr)
    if meanwhile == "online":
        assert m.post(f"{url}/online-refund", {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k2").json()["refunds"][0]["status"] == "success"
    if meanwhile == "cash":
        assert m.post(f"{url}/refunds", {"method": "cash", "amount": "5.000"}, format="json", HTTP_IDEMPOTENCY_KEY="k2").status_code in (200, 201)
    for _ in range(2):
        _refund_hook(token, secret, ref="OLD1")
    twice = meanwhile != "nothing"
    assert _refund_rows(s)[0] == ("OLD1", "success", "paid_twice" if twice else "")
    # the money did leave KlickPay, so the books say so; what went out twice is owed by the customer
    assert balance(s, "GATEWAY_CLEARING") == (D("5.000") if meanwhile == "online" else D("10.000"))
    assert m.get(url).json()["state"]["balance"] == ("5.000" if twice else "0.000")
    shown = [r["detail"] for o in m.get("/api/v1/payments/online").json() for r in o["refunds"]]
    assert shown.count("paid_twice") == (1 if twice else 0)


@pytest.mark.parametrize("again", [False, True])
def test_failed_deposit_refund_that_goes_through_after_all(salon, kpr, again):
    s = salon
    p, app, b, c = _app_booking(s, kpr)
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    _hook(*_hook_of(s))
    process_outbox()
    kpr.refund_code = "REFUND_FAILED"
    assert app.post(f"/api/v1/app/bookings/{b['id']}/cancel").status_code == 200
    process_outbox()
    _failed_refund(s, kpr)
    if again:
        with tenant_context(s["t"].id):
            r = OnlineRefund.objects.get()
        assert _decide(s, r, "a1", action="again").json()["status"] == "success"
    _refund_hook(*_hook_of(s), ref="OLD1")
    assert _refund_rows(s)[0] == ("OLD1", "success", "paid_twice" if again else "")
    assert _deposit(s, b)[1].deposit_status == "refunded"


def test_refund_recorded_as_not_done_that_was_done(salon, kpr, monkeypatch):
    s = salon
    p, token, secret, inv, m = _paid_online_invoice(s, kpr)
    _returned(s, inv, m)
    _losing_answers(monkeypatch, kpr, 1)
    url = f"/api/v1/pos/invoices/{inv['id']}/online-refund"
    m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    assert _decide(s, _old(s), "d1", action="not_done", note="مش في اللوحة").json()["status"] == "failed"
    m.post(url, {"amount": "5.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="k2")
    _refund_hook(token, secret, event="refund.failed", ref="RF7")          # says nothing new, and names nobody
    assert _refund_rows(s)[0][:2] == ("", "failed")
    _refund_hook(token, secret, ref="RF7")
    assert _refund_rows(s) == [("RF7", "success", "paid_twice"), ("RF1", "success", "")]


def test_no_deposit_when_policy_off(salon, kpr):
    s = salon
    p, app, b, c = _app_booking(s, kpr, set_policy=False)
    assert b["deposit"] is None


def test_contract_cycle_and_officer_links(salon, kp):
    from apps.platform.models import PlatformSettings
    s = salon
    subscribe(s)
    owner = client_for(s["owner"], s["t"])
    a = owner.get("/api/v1/payments/account").json()
    assert all(i["type"]["stage"] == "kyc" for i in a["checklist"]) and a["contract"] is None   # no contract item yet
    for i in a["checklist"]:
        if i["type"]["required"]:
            owner.post("/api/v1/payments/kyc", {"doc_type": i["type"]["id"], "file": pdf()}, format="multipart")
    owner.post("/api/v1/payments/kyc/submit")
    p = ops()
    # the officer's number is set once in platform settings; documents go to them as 7-day links
    assert p.post(f"/api/v1/platform/payments/accounts/{s['t'].id}/send-officer").json()["error"]["code"] == "officer_phone_missing"
    p.patch("/api/v1/platform/settings", {"klickpay_officer_whatsapp": "55500099"}, format="json")
    assert PlatformSettings.get().klickpay_officer_whatsapp == "96555500099"
    r = p.post(f"/api/v1/platform/payments/accounts/{s['t'].id}/send-officer").json()
    assert r["documents"] == 4 and "/api/v1/public/kyc/" in r["text"]
    link = r["text"].split("/api/v1/public/kyc/")[1].split()[0]
    # GET renders a confirmation page only (preview-safe, consumes nothing); the file comes on POST.
    page = APIClient().get(f"/api/v1/public/kyc/{link}")
    assert page.status_code == 200 and page["Content-Type"].startswith("text/html")
    assert APIClient().post(f"/api/v1/public/kyc/{link}").status_code == 200
    assert APIClient().get(f"/api/v1/public/kyc/{link}x").status_code == 404
    # re-sending supersedes (revokes) the old link
    r2 = p.post(f"/api/v1/platform/payments/accounts/{s['t'].id}/send-officer").json()
    assert APIClient().post(f"/api/v1/public/kyc/{link}").status_code == 404
    link2 = r2["text"].split("/api/v1/public/kyc/")[1].split()[0]
    assert APIClient().post(f"/api/v1/public/kyc/{link2}").status_code == 200
    # KlickPay's contract: platform uploads it, the salon downloads, signs and uploads it back
    r = p.post(f"/api/v1/platform/payments/accounts/{s['t'].id}/contract", {"file": pdf("contract.pdf")}, format="multipart").json()
    assert r["status"] == "contract"
    a = owner.get("/api/v1/payments/account").json()
    signed = next(i for i in a["checklist"] if i["type"]["code"] == "signed_contract")
    assert a["contract"]["name"] == "contract.pdf" and signed["doc"] is None
    assert owner.get("/api/v1/payments/contract").status_code == 200
    up = owner.post("/api/v1/payments/kyc", {"doc_type": signed["type"]["id"], "file": pdf("signed.pdf")}, format="multipart").json()
    assert owner.get("/api/v1/payments/account").json()["status"] == "under_review"
    # a rejected signature sends the salon back to signing; activation waits for an accepted signed contract
    p.patch(f"/api/v1/platform/payments/accounts/{s['t'].id}", {"client_id": "c", "client_secret": "s", "new_webhook_secret": True}, format="json")
    assert p.patch(f"/api/v1/platform/payments/accounts/{s['t'].id}", {"status": "active"}, format="json").json()["error"]["code"] == "contract_not_signed"
    assert p.post(f"/api/v1/platform/payments/kyc/{up['id']}/review", {"accept": False, "note": "ناقص الختم"}, format="json").json()["account_status"] == "contract"
    up = owner.post("/api/v1/payments/kyc", {"doc_type": signed["type"]["id"], "file": pdf("signed2.pdf")}, format="multipart").json()
    p.post(f"/api/v1/platform/payments/kyc/{up['id']}/review", {"accept": True}, format="json")
    assert p.patch(f"/api/v1/platform/payments/accounts/{s['t'].id}", {"status": "active"}, format="json").json()["status"] == "active"


def test_booking_confirmation_waits_for_the_deposit(salon, kpr, monkeypatch):
    from apps.notifications import auto, whatsapp
    from apps.notifications.models import MessagingSettings
    sent = []
    monkeypatch.setattr(whatsapp, "send_text", lambda phone, text, **k: sent.append((k.get("kind"), text)) or "fake")
    s = salon
    with tenant_context(s["t"].id):
        MessagingSettings.objects.get_or_create(tenant_id=s["t"].id)
    p, app, b, c = _app_booking(s, kpr)
    process_outbox()
    assert not [k for k, _ in sent if k == "booking.confirmed"]                  # nothing while the deposit is unpaid
    with tenant_context(s["t"].id):
        op = OnlinePayment.objects.get(purpose="deposit")
    kpr.status = {"status": "paid", "result": "CAPTURED", "amount": "7.500"}
    APIClient().get(f"/api/v1/public/pay/{op.reference}")
    process_outbox()
    process_outbox()
    assert [k for k, _ in sent].count("booking.confirmed") == 1


def test_no_deposit_booking_is_confirmed_at_once(salon, kpr, monkeypatch):
    from apps.notifications import whatsapp
    sent = []
    monkeypatch.setattr(whatsapp, "send_text", lambda phone, text, **k: sent.append(k.get("kind")) or "fake")
    p, app, b, c = _app_booking(salon, kpr, set_policy=False)
    process_outbox()
    assert sent.count("booking.confirmed") == 1
