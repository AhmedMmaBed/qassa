"""Cash moved between drawer, safe, petty cash, bank and owner, and the cash a shift opens with. Expected figures are written by hand."""
import threading
from decimal import Decimal

import pytest
from django.db import connection, transaction

from apps.accounting.models import CashTransfer, JournalEntry
from apps.accounting.services.integrity import check_books
from apps.accounting.services.posting import Line, post_entry
from apps.core.dates import accounting_date
from apps.pos.models import CashSession
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Membership, MembershipBranch, SalonSettings
from tests.conftest import add_member, client_for
from tests.test_phase3_operations import balance, checkout, salon  # noqa: F401
from tests.test_phase4 import owner

pytestmark = pytest.mark.django_db
D = Decimal
KEYS = iter(range(10**6))


def who(s, name):
    return client_for(s[name], s["t"])


def opened(s, amount, source=None, user="cashier", **extra):
    body = {"branch_id": s["b"]["HAW"].id, "opening_float": amount, **extra}
    if source is not None:
        body["float_source"] = source
    return who(s, user).post("/api/v1/pos/sessions", body, format="json")


def close(s, sid, counted, user="cashier"):
    return who(s, user).post(f"/api/v1/pos/sessions/{sid}/close", {"counted_cash": counted}, format="json")


def move(s, frm, to, amount, user="owner", branch="HAW", key=None, **extra):
    haw = s["b"][branch].id
    side = lambda k: haw if k in ("drawer", "petty", "safe") else None   # noqa: E731
    body = {"legal_entity_id": s["entity"].id, "from_kind": frm.replace("main", "safe"), "from_branch_id": side(frm), "to_kind": to.replace("main", "safe"),
            "to_branch_id": side(to), "amount": amount, **extra}
    return who(s, user).post("/api/v1/accounting/transfers", body, format="json", HTTP_IDEMPOTENCY_KEY=key or f"t{next(KEYS)}")


def act(s, tid, action, user="owner", **body):
    return who(s, user).post(f"/api/v1/accounting/transfers/{tid}/{action}", body, format="json", HTTP_IDEMPOTENCY_KEY=f"t{next(KEYS)}")


def code(r):
    return r.json()["error"]["code"]


def now(s):
    return who(s, "cashier").get("/api/v1/pos/sessions", {"branch_id": s["b"]["HAW"].id}).json()[0]


def books(s):
    with tenant_context(s["t"].id):
        return check_books(s["entity"])


def sell(s, amount="15.000"):
    r = checkout(s, s["cashier"], [{"service_id": s["wash" if amount == "15.000" else "cut"].id}], [{"method": "cash", "amount": amount}], key=f"c{next(KEYS)}")
    assert r.status_code == 201, r.content


def test_drawer_cash_banked_during_the_shift_is_not_a_shortage(salon):  # noqa: F811
    s = salon
    sid = opened(s, "0").json()["id"]
    sell(s), sell(s)
    before = balance(s, "SERVICE_REVENUE")
    r = move(s, "drawer", "bank", "20", confirmed_on=str(accounting_date()), reference="SLIP-1")
    assert r.status_code == 201 and r.json()["status"] == "done", r.content
    assert (balance(s, "BANK"), balance(s, "CASH_DRAWER"), balance(s, "CASH_IN_TRANSIT")) == (D("20"), D("10"), D("0"))
    assert balance(s, "SERVICE_REVENUE") == before and now(s)["expected_now"] == "10.000"
    c = close(s, sid, "10").json()
    assert (c["expected_cash"], c["variance"], c["variance_status"]) == ("10.000", "0.000", "none")
    rep = who(s, "cashier").get(f"/api/v1/pos/sessions/{sid}/report").json()
    assert rep["drawer"]["received"] == "30.000" and rep["drawer"]["moved_out"] == "-20.000" and rep["payments"][0]["net"] == "30.000"
    assert books(s) == []


def test_deposit_waits_in_transit_until_the_bank_slip(salon):  # noqa: F811
    s = salon
    opened(s, "0")
    sell(s)
    t = move(s, "drawer", "bank", "15").json()
    assert t["status"] == "in_transit" and (balance(s, "CASH_IN_TRANSIT"), balance(s, "BANK"), balance(s, "CASH_DRAWER")) == (D("15"), D("0"), D("0"))
    assert books(s) == []
    day = str(accounting_date())
    assert code(act(s, t["id"], "confirm", confirmed_on=day)) == "payment_reference_required"
    assert code(act(s, t["id"], "confirm", confirmed_on="2099-01-01", reference="X")) == "transfer_date_invalid"
    assert act(s, t["id"], "confirm", user="cashier", confirmed_on=day, reference="X").status_code == 403
    assert act(s, t["id"], "confirm", confirmed_on=day, reference="SLIP-9").json()["status"] == "done"
    assert (balance(s, "CASH_IN_TRANSIT"), balance(s, "BANK")) == (D("0"), D("15"))
    assert code(act(s, t["id"], "confirm", confirmed_on=day, reference="SLIP-9")) == "transfer_state"
    sell(s)   # the same slip again
    assert code(move(s, "drawer", "bank", "15", confirmed_on=day, reference="SLIP-9")) == "transfer_reference_used"
    assert balance(s, "BANK") == D("15") and now(s)["expected_now"] == "15.000" and books(s) == []


def test_a_cashier_asks_and_a_manager_approves(salon):  # noqa: F811
    s = salon
    sid = opened(s, "0").json()["id"]
    sell(s)
    t = move(s, "drawer", "safe", "10", user="cashier").json()
    assert t["status"] == "pending" and now(s)["expected_now"] == "15.000" and balance(s, "CASH_SAFE") == 0
    assert code(close(s, sid, "5")) == "transfer_waiting"
    assert act(s, t["id"], "approve", user="cashier").status_code == 403
    assert act(s, t["id"], "approve", user="manager").json()["status"] == "done"
    assert code(act(s, t["id"], "approve", user="manager")) == "transfer_state"
    assert (balance(s, "CASH_SAFE"), now(s)["expected_now"]) == (D("10"), "5.000")
    assert close(s, sid, "5").json()["variance"] == "0.000" and books(s) == []
    # a request can be dropped by the one who made it
    t = move(s, "drawer", "owner", "1", user="cashier").json()
    assert act(s, t["id"], "cancel", user="cashier", reason="غلط").json()["status"] == "cancelled" and books(s) == []


def test_the_limit_frees_small_moves_and_holds_large_ones(salon):  # noqa: F811
    s = salon
    assert owner(s).patch("/api/v1/salon-settings", {"transfer_limit": "8.000"}, format="json").json()["transfer_limit"] == "8.000"
    opened(s, "0")
    sell(s), sell(s)
    assert move(s, "drawer", "safe", "8", user="cashier").json()["status"] == "done"
    assert move(s, "drawer", "safe", "8.001", user="cashier").json()["status"] == "pending"
    mine = move(s, "drawer", "safe", "9", user="manager").json()   # above the limit a manager needs a second person too
    assert mine["status"] == "pending" and code(act(s, mine["id"], "approve", user="manager")) == "transfer_self_approval"
    assert act(s, mine["id"], "approve", user="owner").json()["status"] == "done"
    assert owner(s).patch("/api/v1/salon-settings", {"transfer_limit": None}, format="json").json()["transfer_limit"] is None
    # money of the whole company: a branch manager asks, and cannot approve
    move(s, "owner", "main", "50"), move(s, "main", "safe", "1")
    t = move(s, "main", "safe", "5", user="manager").json()
    assert t["status"] == "pending"
    boss = add_member(s["t"], "bm2@k.test", "branch_manager", branch=s["b"]["HAW"])
    assert code(client_for(boss, s["t"]).post(f"/api/v1/accounting/transfers/{t['id']}/approve", {}, format="json", HTTP_IDEMPOTENCY_KEY="z")) == "all_branches_required"
    assert act(s, t["id"], "approve").json()["status"] == "done"


def test_places_are_checked(salon, company_b):  # noqa: F811
    s = salon
    opened(s, "0")
    sell(s)
    assert code(move(s, "drawer", "safe", "15.001")) == "transfer_not_enough"
    assert code(move(s, "safe", "drawer", "1")) == "transfer_not_enough"
    assert code(move(s, "bank", "owner", "1")) == code(move(s, "drawer", "drawer", "1")) == "transfer_places_invalid"
    assert code(move(s, "drawer", "safe", "0")) == "amount_invalid"
    assert code(move(s, "drawer", "safe", "1", moved_on="2020-01-01")) == "transfer_date_invalid"
    assert move(s, "drawer", "safe", "1", user="cashier", branch="SAL").status_code == 403
    other = dict(s, b=company_b[2])
    assert move(other, "drawer", "safe", "1").status_code in (403, 404, 422)
    first = move(s, "drawer", "safe", "2", key="same").json()
    assert move(s, "drawer", "safe", "2", key="same").json() == first and balance(s, "CASH_SAFE") == D("2")


def test_petty_cash_pays_an_expense(salon):  # noqa: F811
    s = salon
    assert move(s, "bank", "petty", "10").json()["status"] == "done"
    with tenant_context(s["t"].id):
        from apps.accounting.services.posting import resolve_role
        acc = resolve_role(s["entity"].id, "OTHER_EXPENSES").id
    pay = lambda amount, key: owner(s).post(f"/api/v1/accounting/expenses?legal_entity_id={s['entity'].id}", {   # noqa: E731
        "branch_id": s["b"]["HAW"].id, "expense_date": str(accounting_date()), "account_id": acc, "description": "شاي", "amount": amount,
        "paid_from": "petty"}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert pay("4", "p1").status_code == 201 and code(pay("6.001", "p2")) == "transfer_not_enough"
    assert (balance(s, "PETTY_CASH"), balance(s, "OTHER_EXPENSES"), balance(s, "BANK")) == (D("6"), D("4"), D("-10")) and books(s) == []


def test_taking_back_a_move(salon):  # noqa: F811
    s = salon
    sid = opened(s, "0").json()["id"]
    sell(s)
    t = move(s, "drawer", "safe", "6").json()
    assert act(s, t["id"], "cancel", user="cashier", reason="غلط").status_code == 403
    assert code(act(s, t["id"], "cancel", reason="")) == "reason_required"
    assert act(s, t["id"], "cancel", reason="كتبته مرتين").json()["status"] == "cancelled"
    assert (balance(s, "CASH_SAFE"), balance(s, "CASH_DRAWER"), now(s)["expected_now"]) == (D("0"), D("15"), "15.000")
    kept = move(s, "drawer", "safe", "5").json()
    move(s, "safe", "owner", "5")
    assert code(act(s, kept["id"], "cancel", reason="غلط")) == "transfer_not_enough"   # it left the safe since
    close(s, sid, "10")
    assert code(act(s, kept["id"], "cancel", reason="غلط")) == "transfer_drawer_counted"
    loose = move(s, "drawer", "bank", "4").json()   # between two shifts
    assert opened(s, "6", "").status_code == 201
    assert code(act(s, loose["id"], "cancel", reason="غلط")) == "transfer_drawer_counted" and books(s) == []
    with tenant_context(s["t"].id):
        je = JournalEntry.objects.get(source_type="cash_transfer", source_id=str(kept["id"]))
    assert code(owner(s).post(f"/api/v1/accounting/journal-entries/{je.id}/reverse", {"date": str(accounting_date()), "reason": "قيد غلط"},
                              format="json", HTTP_IDEMPOTENCY_KEY="r")) == "je_reverse_source"


def test_the_opening_cash_is_the_last_count(salon):  # noqa: F811
    s = salon
    sid = opened(s, "0").json()["id"]
    sell(s), sell(s, "5.000")
    close(s, sid, "20")
    held = who(s, "cashier").get("/api/v1/pos/drawer", {"branch_id": s["b"]["HAW"].id}).json()
    assert held == {"held": "20.000"}
    r = opened(s, "14", "")
    assert code(r) == "float_mismatch" and r.json()["error"]["details"]["expected"] == "20.000"
    assert opened(s, "20", "").json()["opening_status"] == "none" and balance(s, "CASH_DRAWER") == D("20") and books(s) == []


@pytest.mark.parametrize("source,role,left", [("safe", "CASH_SAFE", "6"), ("owner", "OWNER_CURRENT", "6"), ("bank", "CASH_IN_TRANSIT", "6")])
def test_a_lower_opening_is_a_recorded_move(salon, source, role, left):  # noqa: F811
    s = salon
    sid = opened(s, "0").json()["id"]
    sell(s), sell(s, "5.000")
    close(s, sid, "20")
    r = opened(s, "14", source).json()
    assert (r["opening_variance"], r["opening_status"], r["expected_now"]) == ("-6.000", "pending", "14.000")
    assert balance(s, "CASH_DRAWER") == D("20") and books(s) == []   # nothing posted yet, and the check says why
    path = f"/api/v1/pos/sessions/{r['id']}/approve-opening"
    assert who(s, "cashier").post(path, {}, format="json").status_code == 403
    assert who(s, "manager").post(path, {}, format="json").json()["opening_status"] == "approved"
    assert (balance(s, role), balance(s, "CASH_DRAWER"), now(s)["expected_now"]) == (D(left), D("14"), "14.000")
    assert code(who(s, "manager").post(path, {}, format="json")) == "variance_not_pending"
    close(s, r["id"], "14")
    with tenant_context(s["t"].id):
        t = CashTransfer.objects.get(opening_session_id=r["id"])
    assert who(s, "cashier").get("/api/v1/pos/drawer", {"branch_id": s["b"]["HAW"].id}).json()["held"] == "14.000"
    assert code(act(s, t.id, "cancel", reason="غلط")) == "transfer_drawer_counted" and books(s) == []


def test_the_owner_funds_the_first_float(salon):  # noqa: F811
    s = salon
    r = opened(s, "20", "owner", user="owner").json()
    assert r["opening_status"] == "approved" and (balance(s, "CASH_DRAWER"), balance(s, "OWNER_CURRENT")) == (D("20"), D("-20"))
    assert balance(s, "OTHER_INCOME") == balance(s, "CASH_OVER_SHORT") == 0
    assert close(s, r["id"], "20", user="owner").json()["variance"] == "0.000" and books(s) == []


def test_cash_in_the_opening_balances_is_not_entered_twice(salon):  # noqa: F811
    s = salon
    with tenant_context(s["t"].id):
        post_entry(legal_entity_id=s["entity"].id, entry_date=accounting_date(), branch_id=s["b"]["HAW"].id, memo="opening",
                   lines=[Line("CASH_DRAWER", debit="50"), Line("OPENING_BALANCE", credit="50")])
    r = opened(s, "50", "").json()
    assert r["opening_status"] == "none" and balance(s, "CASH_DRAWER") == D("50") and books(s) == []


def test_the_upgrade_leaves_old_shifts_as_they_were(salon):  # noqa: F811
    """The version before this one writes a shift without the new columns; the next opening compares with its count."""
    s = salon
    with connection.cursor() as c:
        c.execute("INSERT INTO pos_cashsession (tenant_id, branch_id, status, opened_by_id, opened_at, opening_float, closed_by_id, closed_at, expected_cash,"
                  " counted_cash, denominations, variance, variance_status, notes) VALUES (%s, %s, 'closed', %s, now(), 20, %s, now(), 20, 20, '{}', 0, 'none', '')",
                  [s["t"].id, s["b"]["HAW"].id, s["cashier"].id, s["cashier"].id])
    assert opened(s, "20", "").json()["opening_status"] == "none"
    # its float was never in the books: shown, not corrected
    assert books(s) == [{"check": "CASH_DRAWER", "expected": "20.000", "actual": "0.000", "difference": "-20.000"}]


def test_an_older_till_still_opens_and_the_difference_waits(salon):  # noqa: F811
    s = salon
    sid = opened(s, "0").json()["id"]
    sell(s)
    close(s, sid, "15")
    r = opened(s, "13").json()   # sends no source at all
    assert (r["opening_status"], r["float_source"]) == ("pending", "unexplained") and books(s) == []
    close(s, r["id"], "13")
    from apps.accounting.models import FiscalPeriod
    from apps.accounting.services.closing import checklist
    with tenant_context(s["t"].id):
        day = accounting_date()
        found = {f["code"]: f["level"] for f in checklist(FiscalPeriod.objects.get(legal_entity=s["entity"], start_date__lte=day, end_date__gte=day))}
    assert found["open_drawers"] == "block"
    path = f"/api/v1/pos/sessions/{r['id']}/approve-opening"
    assert who(s, "manager").post(path, {}, format="json").json()["opening_status"] == "approved"   # nobody knows: a shortage
    assert (balance(s, "CASH_OVER_SHORT"), balance(s, "CASH_DRAWER")) == (D("2"), D("13")) and books(s) == []


def test_opening_cash_counted_by_denomination(salon):  # noqa: F811
    s = salon
    r = opened(s, "99", "owner", user="owner", denominations={"10.000": 1, "0.250": 2}).json()
    assert r["opening_float"] == "10.500" and r["opening_denominations"] == {"10.000": 1, "0.250": 2}
    assert balance(s, "OWNER_CURRENT") == D("-10.500")
    bad = opened(s, "5", "safe", user="owner")
    assert code(bad) == "session_already_open"


def test_opening_from_an_empty_safe_changes_nothing(salon):  # noqa: F811
    s = salon
    assert code(opened(s, "5", "safe", user="owner")) == "transfer_not_enough"
    with tenant_context(s["t"].id):
        assert not CashSession.objects.exists() and not CashTransfer.objects.exists()


def test_a_safe_belongs_to_its_branch(salon):  # noqa: F811
    s = salon
    move(s, "owner", "main", "30"), move(s, "main", "safe", "12"), move(s, "main", "safe", "5", branch="SAL")
    r = owner(s).get("/api/v1/accounting/treasury", {"legal_entity_id": s["entity"].id}).json()
    held = {(p["kind"], p["branch"]): p["amount"] for p in r["places"]}
    haw, sal = s["b"]["HAW"].id, s["b"]["SAL"].id
    assert (held["safe", None], held["safe", haw], held["safe", sal]) == ("13.000", "12.000", "5.000")
    seen = who(s, "cashier").get("/api/v1/accounting/treasury", {"legal_entity_id": s["entity"].id}).json()
    assert [p["kind"] for p in seen["places"]] == ["drawer"] and all(haw in (t["from_branch"], t["to_branch"]) for t in seen["transfers"])


def test_the_database_keeps_moves_as_recorded(salon):  # noqa: F811
    s = salon
    t = move(s, "owner", "safe", "5").json()
    for change in ("amount = 1", "status = 'pending'", "from_kind = 'bank'", "status = 'in_transit'"):
        with pytest.raises(Exception), transaction.atomic(), connection.cursor() as c:
            c.execute(f"UPDATE accounting_cashtransfer SET {change} WHERE id = %s", [t["id"]])
    with pytest.raises(Exception), transaction.atomic(), connection.cursor() as c:
        c.execute("DELETE FROM accounting_cashtransfer WHERE id = %s", [t["id"]])
    sid = opened(s, "3", "owner", user="owner").json()["id"]
    for change in ("opening_variance = 0", "opening_status = 'none'", "float_source = 'bank'"):
        with pytest.raises(Exception), transaction.atomic(), connection.cursor() as c:
            c.execute(f"UPDATE pos_cashsession SET {change} WHERE id = %s", [sid])


def test_a_drawer_changed_by_hand_shows_in_the_check(salon):  # noqa: F811
    s = salon
    opened(s, "0")
    sell(s)
    with tenant_context(s["t"].id):
        post_entry(legal_entity_id=s["entity"].id, entry_date=accounting_date(), lines=[Line("BANK", debit="4"), Line("CASH_DRAWER", credit="4")], memo="m")
    assert books(s) == [{"check": "CASH_DRAWER", "expected": "15.000", "actual": "11.000", "difference": "-4.000"}]


@pytest.mark.django_db(transaction=True)
def test_the_same_cash_is_moved_once(salon):  # noqa: F811
    s = salon
    opened(s, "0")
    sell(s)
    out, gate = [], threading.Barrier(6)

    def go(i):
        try:
            gate.wait()
            out.append(move(s, "drawer", "safe", "10", key=f"race{i}").status_code)
        finally:
            connection.close()
    ts = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert out.count(201) == 1 and balance(s, "CASH_SAFE") == D("10") and now(s)["expected_now"] == "5.000" and books(s) == []


def test_settings_default_to_no_limit(salon):  # noqa: F811
    s = salon
    with tenant_context(s["t"].id):
        assert SalonSettings.objects.get_or_create(tenant=s["t"])[0].transfer_limit is None


# ---------- who may do what ----------
def between(s, user, frm, frm_branch, to, to_branch, amount, **extra):
    ids = {k: s["b"][k].id for k in ("HAW", "SAL")}
    return who(s, user).post("/api/v1/accounting/transfers", {"legal_entity_id": s["entity"].id, "from_kind": frm, "from_branch_id": ids.get(frm_branch),
                             "to_kind": to, "to_branch_id": ids.get(to_branch), "amount": amount, **extra}, format="json", HTTP_IDEMPOTENCY_KEY=f"t{next(KEYS)}")


def test_only_the_branch_the_money_leaves_approves(salon):  # noqa: F811
    s = salon
    s["both"] = add_member(s["t"], "both@k.test", "cashier", branch=s["b"]["HAW"])
    with tenant_context(s["t"].id):
        MembershipBranch.objects.create(tenant=s["t"], membership=Membership.objects.get(user=s["both"]), branch=s["b"]["SAL"])
    s["sal"] = add_member(s["t"], "sal@k.test", "branch_manager", branch=s["b"]["SAL"])
    between(s, "owner", "owner", None, "safe", "SAL", "100")
    t = between(s, "both", "safe", "SAL", "safe", "HAW", "40").json()
    assert t["status"] == "pending" and code(act(s, t["id"], "approve", user="manager")) == "all_branches_required"
    assert act(s, t["id"], "approve", user="sal").json()["status"] == "done"
    for one in ("manager", "sal"):   # taking it back touches both places
        assert code(act(s, t["id"], "cancel", user=one, reason="غلط")) == "all_branches_required"
    assert act(s, t["id"], "cancel", reason="غلط").json()["status"] == "cancelled" and books(s) == []


def test_a_cashier_cannot_say_the_bank_received_it(salon):  # noqa: F811
    s = salon
    owner(s).patch("/api/v1/salon-settings", {"transfer_limit": "8.000"}, format="json")
    opened(s, "0")
    sell(s), sell(s)
    day = str(accounting_date())
    t = move(s, "drawer", "bank", "8", user="cashier", confirmed_on=day, reference="S-1").json()
    assert (t["status"], t["confirmed_on"], t["reference"], balance(s, "BANK")) == ("in_transit", None, "S-1", D("0"))
    assert act(s, t["id"], "confirm", user="manager", confirmed_on=day, reference="S-1").json()["status"] == "done"
    assert balance(s, "BANK") == D("8") and books(s) == []
    # a branch manager drops a deposit that has not arrived
    t = move(s, "drawer", "bank", "2", user="manager").json()
    assert act(s, t["id"], "cancel", user="manager", reason="غلط").json()["status"] == "cancelled" and books(s) == []


def test_a_request_approved_meanwhile_is_not_dropped_by_its_maker(salon, monkeypatch):  # noqa: F811
    from apps.accounting.services import treasury
    from apps.tenancy.context import set_context
    s = salon
    opened(s, "0"), move(s, "owner", "safe", "50")
    t = move(s, "safe", "drawer", "50", user="cashier").json()
    real = treasury.cancel

    def late(tr, **kw):
        monkeypatch.setattr(treasury, "cancel", real)
        assert act(s, t["id"], "approve", user="manager").json()["status"] == "done"
        set_context(s["t"].id)
        return real(tr, **kw)
    monkeypatch.setattr(treasury, "cancel", late)
    assert act(s, t["id"], "cancel", user="cashier", reason="غلط").status_code == 403
    assert now(s)["expected_now"] == "50.000" and balance(s, "CASH_SAFE") == D("0")


def test_a_large_or_company_move_is_not_undone_by_one_branch_manager(salon):  # noqa: F811
    s = salon
    move(s, "owner", "main", "50")
    company = move(s, "main", "safe", "20").json()
    assert code(act(s, company["id"], "cancel", user="manager", reason="غلط")) == "all_branches_required"
    large = move(s, "owner", "safe", "500").json()
    owner(s).patch("/api/v1/salon-settings", {"transfer_limit": "8.000"}, format="json")
    assert act(s, large["id"], "cancel", user="manager", reason="غلط").status_code == 403
    assert balance(s, "CASH_SAFE") == D("550") and act(s, large["id"], "cancel", reason="غلط").status_code == 200


def test_a_cashier_sees_the_drawers_moves_and_their_own_requests(salon):  # noqa: F811
    s = salon
    opened(s, "0")
    sell(s)
    move(s, "owner", "safe", "900"), move(s, "bank", "petty", "70")
    mine = [move(s, "drawer", "safe", "1", user="cashier").json()["id"], move(s, "safe", "petty", "1", user="cashier").json()["id"]]
    path, q = "/api/v1/accounting/treasury", {"legal_entity_id": s["entity"].id}
    assert sorted(t["id"] for t in who(s, "cashier").get(path, q).json()["transfers"]) == mine
    assert len(who(s, "manager").get(path, q).json()["transfers"]) == 4


def test_an_unknown_branch_is_refused(salon):  # noqa: F811
    s = salon
    body = {"legal_entity_id": s["entity"].id, "from_kind": "owner", "to_kind": "safe", "to_branch_id": 0, "amount": "1"}
    assert code(who(s, "owner").post("/api/v1/accounting/transfers", body, format="json", HTTP_IDEMPOTENCY_KEY="zero")) == "branch_unknown"
