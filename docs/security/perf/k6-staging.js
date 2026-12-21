// Controlled load test for Qassa STAGING only (Phase 9). Never run against production.
// Usage:
//   k6 run -e BASE=https://staging.kuw1.com -e TENANT=1 docs/security/perf/k6-staging.js
// Ramps gently, exercises read-heavy POS/catalog paths and the public version endpoint, and fails the
// run if P95 latency or error rate cross the thresholds below. Extend with authenticated flows once you
// have a staging session cookie/token (see comments). Keep VUs modest until the host capacity is known.
import http from 'k6/http'
import { check, sleep } from 'k6'
import { Rate } from 'k6/metrics'

const errors = new Rate('qassa_errors')
const BASE = __ENV.BASE || 'http://localhost:8000'
const TENANT = __ENV.TENANT || '1'

export const options = {
  scenarios: {
    smoke:  { executor: 'constant-vus', vus: 5, duration: '1m', tags: { phase: 'smoke' } },
    ramp:   { executor: 'ramping-vus', startTime: '1m', startVUs: 5,
              stages: [{ duration: '2m', target: 50 }, { duration: '3m', target: 50 }, { duration: '1m', target: 0 }] },
  },
  thresholds: {
    http_req_duration: ['p(95)<800', 'p(99)<1500'],  // tune to measured baseline
    qassa_errors: ['rate<0.01'],
  },
}

export default function () {
  // Public, safe endpoints (no writes, no real integrations):
  const version = http.get(`${BASE}/api/v1/version`)
  check(version, { 'version 200': (r) => r.status === 200 }) || errors.add(1)

  // Public storefront read (staging tenant). Adjust slug/host to your staging salon:
  const salon = http.get(`${BASE}/api/v1/public/salon`, { headers: { 'X-Tenant': TENANT } })
  check(salon, { 'salon 2xx/4xx not 5xx': (r) => r.status < 500 }) || errors.add(1)

  // Authenticated POS/catalog load: supply a staging session cookie or token here, e.g.
  //   const authed = { headers: { 'X-Tenant': TENANT, Cookie: __ENV.SESSION } }
  //   http.get(`${BASE}/api/v1/catalog/services`, authed)
  //   http.get(`${BASE}/api/v1/pos/invoices?...`, authed)
  // Refund/subscription-limit concurrency is already covered by the backend PostgreSQL tests; use k6 here
  // only to confirm latency/locks hold under sustained read load, not to push real money flows.

  sleep(1)
}
