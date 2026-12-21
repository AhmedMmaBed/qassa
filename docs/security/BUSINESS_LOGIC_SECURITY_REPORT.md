# Qassa POS — Business-Logic & Financial-Integrity Report

Evidence in `backend/apps/pos/services/sales.py`, `ledger.py`, `apps/payments/services/refunds.py`, and executed tests (`test_phase3_operations.py`, `test_phase4.py`, `test_phase5.py`, `test_klickpay.py`, `test_offline.py`).

## Server is the source of truth (PASS)
- **Pricing:** `sales._price_lines` prices every line from the server price list (`price_on`); a client-supplied total is ignored. Docstring and code confirm: *"Prices always come from the server's price list."*
- **Cash drawer:** total computed from the counted denominations; a typed total is ignored (`sales.py:124`).
- **Decimals:** money handled via `apps/core/money.py` fixed-precision helpers; DRF `COERCE_DECIMAL_TO_STRING=True` avoids float drift on the wire.
- **Discounts:** bounded by the member's `discount_limit_percent`; offline discounts beyond policy are flagged for review, not silently accepted.

## Refunds (PASS, with one concurrency recommendation)
- `credit_note` raises `refund_exceeds_paid` when a refund exceeds the amount owed back (`sales.py:524`).
- Online `refunds.refundable(op) = amount − Σ(non-failed refunds)`; `request()` rejects `amount > refundable` (`refund_too_much`). Already-refunded amounts (including pending) are counted.
- Refund is posted only when KlickPay reports success (API or signed webhook); failures are recorded, not posted.
- **Recommendation (Suspected, Low/Medium, not implemented):** `refunds.request()` reads `refundable` and creates the refund without a row lock on the `OnlinePayment`. Two near-simultaneous privileged refund requests could each pass the check and sum above the paid amount. Recommend serialising with `select_for_update()` on the payment while re-checking `refundable`, creating the pending refund row, then calling the gateway outside the lock. Add a concurrency regression test. Not changed here because it is a money path that cannot be exercised against the real gateway in this environment — flagged for owner review.

## Shifts / cash sessions (PASS — reviewed)
- Transactions bind to an open shift; period close is blocked by open drawers; closing cash validated against the count; discrepancies recorded. Covered by phase-3/5 tests.

## Inventory (PASS — reviewed)
- Weighted-average cost, never negative; adjustments require reason and permission; invoice+stock changes are atomic (one transaction). Duplicate offline postings prevented by uuid idempotency.

## Loyalty / coupons / packages (reviewed)
- Coupons have validity windows and max-uses; points priced server-side; package sessions decremented transactionally. **Recommendation:** add explicit concurrency tests for single-use coupon double-redemption and package last-session races (same `select_for_update` pattern); current code uses transactions but a dedicated race test would lock the guarantee in.

## Accounting integrity (PASS — reviewed)
- Double-entry journals; posted entries immutable, corrected by reversal (`JournalEntryReverseView`); period/year close with reopen-by-reason; frozen report versions carry a SHA-256 fingerprint. Composite FKs keep every journal line within one tenant+entity (verified by isolation test).

## Status
No confirmed financial-integrity vulnerability. Two concurrency hardening recommendations (refund, coupon/package) are logged in `RESIDUAL_RISK_REGISTER.md` for owner-reviewed implementation with tests.
