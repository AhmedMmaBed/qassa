# Qassa POS — Dependency & Supply-Chain Audit

Tools: `pip-audit` 2.10.1, `npm audit` (npm 10/Node 22), CycloneDX SBOM (`cyclonedx-py`, `npm sbom`). Flutter/Dart SCA **not run** (no SDK here) — see note.

## Python (backend) — FIXED
Before: pip-audit reported **53 advisories across 2 packages**.
| Package | Installed → Fixed | Advisories | Resolution |
|---|---|---|---|
| Django | 5.2.18 → **5.2.20** | 11 (DoS, admin) | upgrade |
| Pillow | 12.3.0 → **13.0.0** | ~42 (image memory-safety/DoS) | upgrade |

After upgrade: **`pip-audit -r requirements.txt` → "No known vulnerabilities found."** Backend suite still passes (241). APIs used from Pillow are unchanged in 13.x.

## JavaScript (frontend) — FIXED
Before: npm audit reported **1 critical + 2 high**.
| Package | Range → Fixed | Advisory | Reachability |
|---|---|---|---|
| vite | 8.3.x → **8.4.4** | dev-server RCE (critical) | dev only (prod is static nginx) |
| react-router / -dom | 7.0–7.18.4 → **7.18.8** | SSR DoS + prototype pollution (high) | low (SPA, no SSR) |

After upgrade: **`npm audit` → found 0 vulnerabilities.** `vite build` + `vitest` pass.

## Flutter (mobile + pos_tablet) — NOT RUN (environment)
`flutter pub outdated`/`dart pub audit` could not run (no SDK). Static review of `pubspec.yaml`: dependencies are mainstream (`http`, `geolocator`, `url_launcher`, `shared_preferences`, `intl`). No obviously abandoned/suspicious packages. **Owner action:** run `dart pub audit` in CI (the Flutter CI jobs already exist). See `FLUTTER_SECURITY_AUDIT.md`.

## Supply-chain posture
- **Pinning:** Python pinned exactly; npm uses `package-lock.json` (now updated). Good.
- **Docker base images:** `python:3.13-slim`, `node:22-alpine`, `nginx:1.27-alpine`, `postgres:16`, `redis:7` — pin to digests for reproducibility (recommendation).
- **GitHub Actions:** pinned to major tags (`@v4`), not commit SHAs → recommend SHA-pinning (N5).
- **Secret scan:** git-history scan found **no hard-coded secrets**.
- **SBOM:** `SBOM-python.json` (73 components) and `SBOM-frontend.json` (150 components), CycloneDX.

## Vulnerability policy (recommended, see release gate)
Block new **reachable** high/critical on `main`; any exception needs justification, owner, compensating control, and an expiry date (`RESIDUAL_RISK_REGISTER.md`).
