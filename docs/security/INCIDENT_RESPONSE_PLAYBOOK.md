# Qassa POS — Incident Response Playbook

A lightweight playbook sized for a small SaaS team. Adapt roles to your team.

## Roles
- **Incident lead** (owner or delegate): decisions, comms.
- **Technical responder:** investigation, containment, fix.
- **Comms:** affected salons / authorities if required.

## Severity
- **SEV1:** confirmed cross-tenant data exposure, payment fraud, auth bypass, data loss.
- **SEV2:** single-tenant compromise, sensitive-document exposure, partial outage.
- **SEV3:** limited-impact bug, suspicious activity under investigation.

## General flow
1. **Detect & record** — open a timestamped incident note; assign severity; preserve evidence (audit log, app logs, webhook logs). Do not alter data.
2. **Contain** — see scenario playbooks below.
3. **Eradicate** — patch the root cause on a branch; add a regression test (as this audit did).
4. **Recover** — deploy; verify via `/api/v1/version`, smoke tests, and the relevant security tests.
5. **Review** — blameless post-mortem; update `RESIDUAL_RISK_REGISTER.md` and tests.

## Scenario playbooks

### Leaked/compromised secret (Coolify token, gateway secret, SECRET_KEY)
- Rotate the secret immediately in Coolify; redeploy.
- `SECRET_KEY` rotation invalidates sessions and all Django-signed tokens (customer tokens, reset/invite/officer-KYC links) — expect re-logins; communicate.
- Rotate the KlickPay webhook secret (`new_webhook_secret`) and client secret.
- Revoke the old value; verify 401 with the old credential.

### Suspected cross-tenant exposure
- Identify the endpoint/tenant from the audit log; if needed set the tenant `READ_ONLY`/`SUSPENDED`.
- Reproduce in staging; patch + add an isolation regression test; deploy.
- Notify affected salons per obligations.

### Compromised POS device / stolen device secret
- Set `PosDevice.is_active = False` (server then refuses the device, blocks PIN sign-in and offline sync).
- Review `pos.offline_sale` / `auth.pin_*` audit events for abuse; reconcile invoices.
- Re-register the device with a fresh secret.

### Payment fraud / webhook abuse
- Watch for signature-failure (401) spikes; confirm HMAC secret integrity.
- Re-confirm payment status server-side against KlickPay; never trust client state.
- Freeze refunds for the account if manipulation suspected (permission/role).

### Account takeover
- Force password reset; terminate sessions (rotate `SECRET_KEY` for mass logout if needed); ensure MFA for privileged roles.
- Review `auth.login`/`auth.pin_failed` audit events.

## Useful signals (audit actions)
`auth.login`, `auth.pin_failed`, `platform.kyc_viewed`, `payments.kyc_opened_by_officer`, `payments.refund_requested`, invoice-cancellation, inventory/finance adjustments, data exports, support impersonation. Wire alerts on anomalous rates (see hardening checklist).
