# Qassa POS — Performance & Reliability Acceptance (Phase 9)

**Status: BLOCKED.** No staging instance and no k6/Locust in the audit environment, so load testing was
**not executed**. A ready-to-run k6 script is provided at `docs/security/perf/k6-staging.js`; capacity
figures must come from measured evidence on staging, not assumptions.

## What is already known (not a substitute for load testing)
- Concurrency correctness under contention is proven by the PostgreSQL thread tests (refunds, points,
  coupon, package, stock oversell, subscription limits) — these confirm **no lost updates or
  double-spend** under parallelism, but they do not measure latency/throughput.
- Security controls that could affect performance are row locks held only briefly inside
  `transaction.atomic()` (the external gateway call is made **outside** the lock in refunds), and the
  internal-only db/redis network (no added hops). No obvious deadlock source was introduced.

## Executable plan (owner, on staging)
1. Establish a baseline at low VUs (script `smoke` scenario) before ramping.
2. Ramp with the `ramp` scenario; extend with authenticated POS/catalog/report/invoice flows using a
   staging session (see the script's comments). Add bursts for offline-sync and webhook endpoints.
3. Measure: RPS; P50/P95/P99 latency; error rate; CPU/memory; PostgreSQL connections and **lock waits**;
   Redis memory; worker queue depth; container restarts.
4. Thresholds to start from (tune to the host): P95 < 800 ms, P99 < 1.5 s, error rate < 1 %.
5. Increase load gradually; **stop** if staging becomes unstable. Define supported concurrent-cashier
   capacity from the measured knee, not from guesses.
6. Confirm security controls (locks, rate limits) do not cause deadlocks or unacceptable regressions under load.

Do not run load tests against production. Record measured numbers here before flipping Phase 9 to PASS.
