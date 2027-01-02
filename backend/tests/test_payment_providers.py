"""More than one payment company (D-028): keys, choosing, UPayments' answers and signed notices, refunds sent later."""
import time
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.core.models import OutboxEvent
from apps.core.services.infra import process_outbox
from apps.payments.models import GatewayAccount, OnlinePayment, OnlineRefund
from apps.payments.services import gateways, links, refunds, transport, upayments
from apps.tenancy.context import tenant_context
from tests.conftest import client_for
from tests.test_klickpay import _activate, _credit_invoice, kp, media, ops, subscribe  # noqa: F401
from tests.test_phase3_operations import balance, salon  # noqa: F401

pytestmark = pytest.mark.django_db
KEYS = {"client_id": "M-1", "client_secret": "api-key", "webhook_secret": "hmac-key"}
API = "/api/v1/"


class FakeUPayments:
    def __init__(self):
        self.calls, self.now, self.refunded, self.code = [], {"result": "NOT CAPTURED", "isTerminalStatus": False}, False, 200

    def __call__(self, method, url, headers, data=None):
        import json
        path = url.split("/api/v1/", 1)[1]
        body = json.loads(data) if data else None
        self.calls.append((method, path, headers, body, data))
        if self.code != 200:
            return self.code, {"status": False, "message": "no"}
        if path == "charge":
            self.ref = body["reference"]["id"]
            return 200, {"status": True, "data": {"link": "https://sandbox.upayments.com/?session_id=SES1"}}
        if path.startswith("get-payment-status"):
            return 200, {"status": True, "data": {"transaction": {"order_id": "UP-ORDER", "merchant_requested_order_id": self.ref, "currency_type": "KWD", "payment_type": "knet", **self.now}}}
        if path == "create-refund":
            return 200, {"status": True, "data": {"orderId": "UP-ORDER", "refundOrderId": "R-1"}}
        return 200, {"status": True, "data": {"is_refunded": self.refunded}}

    def paid(self, amount="15.000", **more):
        self.now = {"result": "CAPTURED", "isTerminalStatus": True, "total_price": amount, **more}


@pytest.fixture
def up(monkeypatch):
    fake = FakeUPayments()
    monkeypatch.setattr(transport, "send", fake)
    return fake


def open_upayments(s):
    subscribe(s)
    o = client_for(s["owner"], s["t"])
    r = o.post(API + "payments/providers/upayments/keys", KEYS, format="json")
    assert r.status_code == 200, r.content
    r = ops().patch(API + f"platform/payments/accounts/{s['t'].id}?provider=upayments", {"status": "active"}, format="json")
    assert r.status_code == 200, r.content
    return o


def link(s):
    inv = _credit_invoice(s)
    r = client_for(s["manager"], s["t"]).post(API + f"pos/invoices/{inv['id']}/pay-link", {}, format="json")
    assert r.status_code in (200, 201), r.content
    return inv, OnlinePayment.unscoped.get(reference=r.json()["reference"])


def check(s, op):
    with tenant_context(s["t"].id):
        return links.confirm(OnlinePayment.objects.get(id=op.id))


def test_keys_are_entered_once_reviewed_and_never_shown(salon, up):
    s = salon
    subscribe(s)
    o, path = client_for(s["owner"], s["t"]), API + "payments/providers/upayments/keys"
    assert APIClient().post(path, KEYS, format="json").status_code in (401, 403)
    assert client_for(s["manager"], s["t"]).post(path, KEYS, format="json").status_code == 403
    assert o.post(path, {"client_id": "x"}, format="json").status_code == 400
    for other in ("klickpay", "tap", "nobody"):         # documents, not connected, unknown
        assert o.post(API + f"payments/providers/{other}/keys", KEYS, format="json").json()["error"]["code"] == "gateway_unknown"
    r = o.post(path, KEYS, format="json")
    mine = next(p for p in r.json()["providers"] if p["code"] == "upayments")
    assert (mine["status"], mine["chosen"]) == ("under_review", False) and "api-key" not in r.content.decode() and "hmac-key" not in r.content.decode()
    acc = GatewayAccount.unscoped.get(tenant_id=s["t"].id, provider="upayments")
    assert "api-key" not in acc.client_secret_enc and "hmac-key" not in acc.webhook_secret_enc
    assert o.post(API + "payments/providers/upayments/choose").json()["error"]["code"] == "gateway_not_active"     # the platform opens it, not the owner
    platform = API + f"platform/payments/accounts/{s['t'].id}?provider=upayments"
    staff = ops()
    r = staff.patch(platform, {"status": "active", "environment": "production"}, format="json")
    assert r.json()["error"]["code"] == "gateway_not_configured"        # real money only once its real address is set
    assert staff.patch(platform, {"status": "active"}, format="json").status_code == 200
    assert o.post(path, {**KEYS, "client_id": "other"}, format="json").json()["error"]["code"] == "kyc_locked"


def test_what_we_send_is_signed_and_a_final_answer_settles_the_invoice(salon, up):
    s = salon
    open_upayments(s)
    inv, op = link(s)
    method, path, h, body, raw = up.calls[0]
    assert h["X-Signature"] == upayments._sign("hmac-key", h["X-Timestamp"], "POST", "charge", raw) and h["Authorization"] == "Bearer api-key"
    assert body["order"]["amount"] == 15.0 and body["notificationUrl"].endswith(links.hook_url(op.account).rsplit("/", 1)[1])
    assert check(s, op).status == "created"            # NOT CAPTURED and not final: still open
    up.now = {"result": "CAPTURED", "isTerminalStatus": False, "total_price": "15.000"}
    assert check(s, op).status == "created"
    up.paid()
    assert check(s, op).status == "paid" and check(s, op).status == "paid"
    with tenant_context(s["t"].id):
        assert OnlinePayment.objects.get(id=op.id).gateway_order == "UP-ORDER"
        from apps.pos.models import Payment
        assert list(Payment.objects.filter(invoice_id=inv["id"], method="online").values_list("amount", flat=True)) == [Decimal("15.000")]


@pytest.mark.parametrize("answer", [{"total_price": "14.000"}, {"currency_type": "USD"}, {"merchant_requested_order_id": "someone-else"},
                                    {"total_price": "abc"}, {"result": "PARTIAL_CAPTURE"}])
def test_paid_but_not_what_we_asked_goes_to_a_person(salon, up, answer):
    s = salon
    open_upayments(s)
    _, op = link(s)
    up.paid(**{"total_price": "15.000", **answer}) if "total_price" not in answer else up.paid(answer["total_price"])
    assert check(s, op).status == "review"


def test_notice_must_be_signed_fresh_and_ours(salon, up):
    s = salon
    open_upayments(s)
    _, op = link(s)
    up.paid()
    url = links.hook_url(op.account)
    path, raw = url[url.index("/api/"):], f"result=CAPTURED&requested_order_id={op.reference}&track_id=T1&isTerminalStatus=1".encode()

    def send(key="hmac-key", at=None, where=path, body=raw):
        at = str(int(at or time.time()))
        return APIClient().post(where, body, content_type="text/plain", HTTP_X_TIMESTAMP=at, HTTP_X_SIGNATURE=upayments._sign(key, at, "POST", url, raw))
    assert send(key="wrong").status_code == 401
    assert send(at=time.time() - 300).status_code == 401
    assert send(body=raw + b"&x=1").status_code == 401
    assert send(where=path + "x").status_code == 404
    assert APIClient().post(path, raw, content_type="text/plain").status_code == 401
    assert OnlinePayment.unscoped.get(id=op.id).status == "created"
    assert send().status_code == 200 and send().status_code == 200
    process_outbox()
    assert OnlinePayment.unscoped.get(id=op.id).status == "paid"


def test_a_damaged_signature_or_time_is_refused_not_an_error():
    url = "https://merchant.example.com/webhooks/upayments"
    assert upayments._sign("test_secret_123", "1", "POST", url, b"a") != upayments._sign("test_secret_123", "1", "POST", url, b"b")
    assert not upayments.verify(b"a", "é", "1", "k", url) and not upayments.verify(b"a", "x", "²", "k", url) and not upayments.verify(b"a", "x", "", "k", url)


def test_a_refund_is_booked_only_once_it_went_out(salon, up):
    s = salon
    open_upayments(s)
    _, op = link(s)
    up.paid()
    op = check(s, op)
    with tenant_context(s["t"].id):
        r = refunds.request(op, Decimal("5.000"), reason="part", user=s["owner"])
        assert r.status == OnlineRefund.Status.PENDING_BALANCE and r.payment_id is None
        from apps.core.errors import DomainError
        with pytest.raises(DomainError) as e:
            refunds.request(op, Decimal("1.000"), reason="more", user=s["owner"])
        assert e.value.code == "refund_once_only"
    OutboxEvent.objects.filter(topic="refund.look").update(available_at="2020-01-01T00:00Z")
    process_outbox()
    assert OnlineRefund.unscoped.get(id=r.id).status == OnlineRefund.Status.PENDING_BALANCE
    assert OutboxEvent.objects.filter(topic="refund.look", available_at__gt="2020-01-02T00:00Z").count() == 1       # asks again later
    up.refunded = True
    OutboxEvent.objects.filter(topic="refund.look").update(available_at="2020-01-01T00:00Z")
    process_outbox()
    process_outbox()
    with tenant_context(s["t"].id):
        r = OnlineRefund.objects.get(id=r.id)
        assert r.status == OnlineRefund.Status.SUCCESS and r.payment.amount == Decimal("5.000")


def test_a_refused_refund_frees_the_amount(salon, up):
    s = salon
    open_upayments(s)
    _, op = link(s)
    up.paid()
    op = check(s, op)
    up.code = 400
    with tenant_context(s["t"].id):
        assert refunds.request(op, Decimal("5.000"), reason="x").status == OnlineRefund.Status.FAILED
        assert refunds.refundable(op) == Decimal("15.000")


def test_switching_company_leaves_old_links_where_they_were(salon, kp):
    s = salon
    _activate(s)
    inv, op = link(s)
    assert op.account.provider == "klickpay"
    with tenant_context(s["t"].id):
        GatewayAccount.objects.filter(provider="klickpay").update(deposit_mode="fixed", deposit_value=3)
        other = GatewayAccount.objects.create(provider="upayments", chosen=False, status="active")
    o = client_for(s["owner"], s["t"])
    assert client_for(s["manager"], s["t"]).post(API + "payments/providers/upayments/choose").status_code == 403
    r = o.post(API + "payments/providers/upayments/choose").json()
    assert [p["code"] for p in r["providers"] if p["chosen"]] == ["upayments"]
    other.refresh_from_db()
    assert (other.deposit_mode, other.deposit_value) == ("fixed", Decimal("3.000"))
    kp.status = {"status": "paid", "result": "CAPTURED", "amount": "15.000", "payment_method": "KNET"}
    assert check(s, op).status == "paid"               # asked at KlickPay, where it was made


def test_one_company_cannot_reach_anothers_account(salon, up, company_b):
    s = salon
    open_upayments(s)
    from django.db import IntegrityError, transaction
    acc = GatewayAccount.unscoped.get(tenant_id=s["t"].id, provider="upayments")
    with tenant_context(company_b[0].id), pytest.raises(IntegrityError), transaction.atomic():
        OnlinePayment.objects.create(reference="QX", amount=1, account=acc, gateway_id="x", payment_url="https://x")


def test_every_licensed_company_is_listed_and_unfinished_ones_are_closed():
    assert len(gateways.PROVIDERS) == 9 and {c for c, p in gateways.PROVIDERS.items() if p.gateway} == {"klickpay", "upayments"}


def test_keys_hold_no_line_breaks_and_errors_never_repeat_them(salon, monkeypatch):
    s = salon
    subscribe(s)
    o = client_for(s["owner"], s["t"])
    for field in KEYS:
        for bad in ("SECRET\nX: 1", "SECRET\r1", "SEC RET", "سر", "SECRET\x00"):
            assert o.post(API + "payments/providers/upayments/keys", {**KEYS, field: bad}, format="json").status_code == 400, (field, bad)
    staff = ops().patch(API + f"platform/payments/accounts/{s['t'].id}", {"client_secret": "A\nB"}, format="json")
    assert staff.status_code == 400
    from apps.core.errors import DomainError
    with pytest.raises(DomainError) as e:       # refused by Python before anything leaves
        transport.send("GET", "https://pay.invalid/x", {"Authorization": "Bearer SECRET\nX: 1"})
    assert "SECRET" not in str(e.value) and e.value.code == "gateway_unavailable"


def test_a_test_account_takes_nothing_on_the_live_site(salon, up, settings):
    s = salon
    subscribe(s)
    client_for(s["owner"], s["t"]).post(API + "payments/providers/upayments/keys", KEYS, format="json")
    settings.ENVIRONMENT = "production"
    settings.QASSA = {**settings.QASSA, "UPAYMENTS_URLS": {"staging": "https://a.test/api/v1", "production": "https://b.test/api/v1"}}
    staff, path = ops(), API + f"platform/payments/accounts/{s['t'].id}?provider=upayments"
    assert staff.patch(path, {"status": "active"}, format="json").json()["error"]["code"] == "gateway_sandbox_on_live"
    assert staff.patch(path, {"status": "active", "environment": "production"}, format="json").status_code == 200
    assert staff.patch(path, {"environment": "staging"}, format="json").json()["error"]["code"] == "gateway_sandbox_on_live"
    GatewayAccount.unscoped.update(environment="staging")        # one switched on before this rule
    inv = _credit_invoice(s)
    r = client_for(s["manager"], s["t"]).post(API + f"pos/invoices/{inv['id']}/pay-link", {}, format="json")
    assert r.json()["error"]["code"] == "gateway_sandbox_on_live" and not up.calls


def test_a_payment_that_had_its_refund_is_passed_over(salon, up, monkeypatch):
    s = salon
    open_upayments(s)
    inv, old = link(s)
    up.paid()
    old = check(s, old)
    with tenant_context(s["t"].id):
        new = OnlinePayment.objects.create(reference="Q-NEW", invoice_id=inv["id"], amount=10, account=old.account, gateway_id="SES2", gateway_order="UP-2",
                                           payment_url="https://x", status="paid")
        refunds.request(old, Decimal("5.000"), reason="first")
    monkeypatch.setattr("apps.pos.services.sales.owed_to_customer", lambda inv: Decimal("20.000"))
    m, path = client_for(s["manager"], s["t"]), API + f"pos/invoices/{inv['id']}/online-refund"
    body = {"amount": "12.000", "reason": "return"}
    for _ in range(2):          # the same request again answers the same
        r = m.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY="k1")
        assert r.status_code == 200, r.content
    with tenant_context(s["t"].id):
        assert [(x.online_payment_id, x.amount) for x in OnlineRefund.objects.order_by("id")] == [(old.id, Decimal("5.000")), (new.id, Decimal("10.000"))]
    sent = len(up.calls)
    assert m.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY="k2").json()["error"]["code"] == "refund_once_only" and len(up.calls) == sent


def refund_all(s, up, code=200):
    """A paid link, its invoice returned, and the money asked back while UPayments answers with `code`."""
    open_upayments(s)
    inv, op = link(s)
    up.paid()
    check(s, op)
    m = client_for(s["manager"], s["t"])
    r = m.post(API + f"pos/invoices/{inv['id']}/credit-notes", {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "amount": "15.000"}], "reason": "تجربة"}, format="json",
               HTTP_IDEMPOTENCY_KEY="ret")
    assert r.status_code in (200, 201), r.content
    up.code = code
    r = m.post(API + f"pos/invoices/{inv['id']}/online-refund", {"amount": "15.000", "reason": "تجربة"}, format="json", HTTP_IDEMPOTENCY_KEY="back")
    assert r.status_code == 200, r.content
    up.code = 200
    return OnlineRefund.unscoped.get(online_payment_id=op.id)


def decide(s, r, action="not_done", key="d", who="owner", **more):
    return client_for(s[who], s["t"]).post(API + f"payments/refunds/{r.id}/decide", {"action": action, "note": "راجعت اللوحة", **more}, format="json", HTTP_IDEMPOTENCY_KEY=key)


def test_no_answer_to_a_refund_keeps_it_reserved_and_asks(salon, up):
    s = salon
    r = refund_all(s, up, code=502)
    sent = [c for c in up.calls if c[1] == "create-refund"]
    assert r.status == "requested" and len(sent) == 1
    assert OutboxEvent.objects.filter(topic="refund.look", payload__refund_id=r.id).count() == 1
    up.refunded = True
    OutboxEvent.objects.filter(topic="refund.look").update(available_at=r.created_at)
    process_outbox()
    r.refresh_from_db()
    assert r.status == "success" and len([c for c in up.calls if c[1] == "create-refund"]) == 1     # never sent again by itself


@pytest.mark.parametrize("code", [200, 502])
def test_a_person_frees_it_only_when_the_company_says_it_did_not_go(salon, up, code):
    from datetime import timedelta
    s = salon
    r = refund_all(s, up, code=code)
    o = client_for(s["owner"], s["t"])
    shown = lambda: o.get(API + "payments/online").json()[0]["refunds"][0]["decide"]      # noqa: E731
    assert shown() is (code == 502)
    assert decide(s, r, key="early").json()["error"]["code"] == "refund_in_progress"      # they send refunds every few hours: not yet is not no
    OnlineRefund.unscoped.filter(id=r.id).update(created_at=r.created_at - timedelta(days=2))
    assert shown() is True
    assert decide(s, r, key="m", who="manager").status_code == 403
    up.code = 502
    assert decide(s, r, key="down").json()["error"]["code"] == "gateway_unavailable"      # cannot ask: nothing is decided
    up.code = 200
    assert decide(s, r, key="no").json()["status"] == "failed"
    with tenant_context(s["t"].id):
        assert refunds.refundable(OnlinePayment.objects.get(id=r.online_payment_id)) == Decimal("15.000")


def test_the_companys_word_wins_over_not_done(salon, up):
    from datetime import timedelta
    from apps.pos.models import Payment
    s = salon
    r = refund_all(s, up)
    OnlineRefund.unscoped.filter(id=r.id).update(created_at=r.created_at - timedelta(days=2))
    up.refunded = True
    assert decide(s, r).json()["status"] == "success"
    assert decide(s, r, key="again").json()["error"]["code"] == "refund_not_waiting"
    with tenant_context(s["t"].id):
        assert Payment.objects.filter(direction="out", method="online").count() == 1


@pytest.mark.parametrize("meanwhile", ["nothing", "cash", "online"])
def test_a_refund_sent_after_it_was_recorded_as_not_done(salon, up, meanwhile):
    """It is asked about all the same: the books follow the money, once, and a person is told when it went back twice."""
    from datetime import timedelta
    from apps.pos.models import Payment
    s = salon
    r = refund_all(s, up)
    OutboxEvent.objects.filter(topic="refund.look").delete()      # as after the three weeks
    OnlineRefund.unscoped.filter(id=r.id).update(created_at=r.created_at - timedelta(days=30))
    assert decide(s, r).json()["status"] == "failed"
    assert OutboxEvent.objects.filter(topic="refund.look", payload__refund_id=r.id).count() == 1
    with tenant_context(s["t"].id):
        url = API + f"pos/invoices/{OnlinePayment.objects.get(id=r.online_payment_id).invoice_id}"
    m = client_for(s["manager"], s["t"])
    if meanwhile == "cash":
        assert m.post(f"{url}/refunds", {"method": "cash", "amount": "15.000"}, format="json", HTTP_IDEMPOTENCY_KEY="c").status_code in (200, 201)
    if meanwhile == "online":
        assert m.post(f"{url}/online-refund", {"amount": "15.000", "reason": "x"}, format="json", HTTP_IDEMPOTENCY_KEY="o").status_code == 200
    up.refunded = True
    for _ in range(3):
        OutboxEvent.objects.filter(topic="refund.look").update(available_at="2020-01-01T00:00Z")
        process_outbox()
    rows = list(OnlineRefund.unscoped.order_by("id").values_list("status", "detail"))
    if meanwhile == "online":      # they refund a payment once: it is the one under way
        assert [x[0] for x in rows] == ["failed", "success"]
    else:
        assert rows == [("success", "paid_twice" if meanwhile == "cash" else "")]
    with tenant_context(s["t"].id):
        assert Payment.objects.filter(direction="out", method="online").count() == 1
    assert m.get(url).json()["state"]["balance"] == ("15.000" if meanwhile == "cash" else "0.000")


def test_a_test_link_paid_after_the_site_went_live_waits_for_a_person(salon, up, settings):
    from apps.pos.models import Payment
    s = salon
    open_upayments(s)
    inv, op = link(s)
    up.paid()
    settings.ENVIRONMENT = "production"
    assert check(s, op).status == "review"
    with tenant_context(s["t"].id):
        assert not Payment.objects.filter(invoice_id=inv["id"], method="online").exists()
