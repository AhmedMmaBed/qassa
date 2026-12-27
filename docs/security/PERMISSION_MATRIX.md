# Qassa POS — Permission / RBAC Matrix

Source of truth: `backend/apps/tenancy/permissions_catalog.py` and per-view `required_permissions` in `TenantAPIView` subclasses. Backend authorization is authoritative; the frontend only hides UI.

## Roles
| Role | Key | Notes |
|---|---|---|
| Platform accountant | `User.is_platform_accountant` | one page of the console; time-boxed access to a company's books: reads everything, writes only `BOOKS_WRITES` (`apps/tenancy/api/base.py`) |
| Platform staff | `User.is_platform_staff` | platform console; **read-only** time-boxed support into tenants |
| Owner | `owner` | all permissions, never restricted |
| Operations manager | `operations_manager` | all except sensitive accounting |
| Branch manager | `branch_manager` | branch-scoped |
| Cashier/reception | `cashier` | POS sell, limited |
| Service provider | `service_provider` | |
| Inventory officer | `inventory_officer` | |
| Accountant | `accountant` | MFA required |
| Finance manager | `finance_manager` | MFA required |
| Auditor | `auditor` | read |
| Custom | `custom-xxxxxxxx` | owner/`users.manage` defined |
| Customer | — | customer app, OTP token, own records only |
| Device | — | `X-Device` HMAC, PIN sign-in only |
| Anonymous | — | public endpoints only |

## Enforcement (verified)
- Every tenant view declares `required_permissions` per HTTP method; `TenantAPIView.initial` denies with 403 if the membership lacks it. A coverage sweep showed the count of `TenantAPIView` subclasses equals the count of `required_permissions` declarations in each API module (1:1) — no tenant view silently lacks a permission gate (the one exception, `SetPinView`, performs its own checks for setting *your own* PIN).
- **MFA required** for `owner`, `finance_manager`, `accountant` (`settings.QASSA["MFA_REQUIRED_ROLES"]`); such users cannot use a PIN.
- **Branch scope** enforced by `branch_for()` (`PermissionDenied` for a branch outside membership).
- **Writes blocked** for suspended/read-only tenants and for platform support access, before view code runs. The platform accountant's access may write the accounts only.
- **Role/permission editing** restricted to `users.manage`/owner; owner can never be restricted (`permissions_control` tests).

## Horizontal vs vertical authorization
- **Vertical** (role can't exceed its permissions): per-method `required_permissions`.
- **Horizontal** (can't reach peers' objects): tenant-scoped querysets + `get_object_or_404` on scoped managers → 404 for other tenants/branches (verified in `test_security_cross_tenant_idor.py`).

## Platform support impersonation
- Explicitly granted, time-limited (1 hour), audited ("view as support"), **read-only** (writes refused), and attributable to the real admin via the audit actor. See `SECURITY_AUDIT_REPORT.md` §4.

## Platform accountant (`apps/platform/api/books.py`)
- Appointed by platform staff, with an email that has no account yet (or that of a former accountant, who gets a new password); two-step sign-in is mandatory.
- Platform staff never enter the books, and an accountant never belongs to a company: companies cannot invite a platform account or get a link for one (`accounts.refuse_platform`).
- One company at a time, 2 hours, written reason. Every audit row written during it is marked `acting_as_support` and shows the accountant as actor.
- Writes need one of `accounting.journal.post`, `accounting.journal.reverse`, `accounting.period.close`, `accounting.setup`. Posted entries stay protected by the triggers: reversal or cancellation only.
- Removing the appointment ends the access in use at once.

## Recommendations
- Consider extending mandatory MFA to **any user who can issue refunds or manage payment credentials** (currently role-based; add permission-based MFA trigger).
- Add a periodic automated test asserting each role’s allowed/denied matrix per endpoint (partially covered; expand in `tests/`).
