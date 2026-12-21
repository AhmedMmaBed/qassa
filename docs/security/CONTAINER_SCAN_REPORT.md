# Qassa POS — Container & Dependency Scan Report (Phase 4)

**Image scan status: BLOCKED.** Trivy is not installed and there is no Docker daemon in the audit
environment, so production images were not built or scanned here. Per the rules, a clean container scan is
**not** claimed. Dependency-level scanning (which does not need a daemon) was executed and is clean.

## Executed here
| Scan | Tool | Result |
|---|---|---|
| Python dependencies | `pip-audit -r requirements.txt` | **No known vulnerabilities** (exit 0) |
| JS dependencies | `npm audit --audit-level=high` | **0 vulnerabilities** |
| Secret scan (full git history, earlier phase) | manual high-signal grep + diff review | clean; no secrets/env/keys committed |
| Base-image digests resolved | Docker Hub registry | python/node/nginx/postgres/redis pinned by sha256 |

## BLOCKED — run in CI (`container-scan` job) or on a Docker host
```
docker build -t qassa-backend:acc -f deploy/backend.Dockerfile .
docker build -t qassa-web:acc    -f deploy/web.Dockerfile .
trivy image --ignore-unfixed --severity HIGH,CRITICAL qassa-backend:acc
trivy image --ignore-unfixed --severity HIGH,CRITICAL qassa-web:acc
trivy config .                      # Dockerfiles + compose misconfig scan
trivy fs --scanners secret .        # embedded-secret scan of the build context
```
For every HIGH/CRITICAL finding, record: CVE/advisory, package, installed→fixed version, severity,
reachability in Qassa, remediation (patched base-image digest or package bump via Renovate), verification,
residual risk. The CI job is set to **fail on HIGH/CRITICAL** (`exit-code: 1`, `ignore-unfixed: true`).

## SBOM
- Committed SBOMs (`SBOM-python.json`, `SBOM-frontend.json`) are generated from the dependency manifests,
  **not** from the built images, so they omit OS-package layers. Regenerate from the built image in CI:
  `trivy image --format cyclonedx -o sbom-backend.cdx.json qassa-backend:acc` (and for web). Attach as a
  CI artifact. Until then, the SBOM is marked PARTIAL in the acceptance matrix (D4).

## Hardening already in place (reduces image attack surface — see R5)
- Multi-stage backend image: no compilers/dev headers in the final image.
- Digest-pinned bases; `.dockerignore` keeps `.git`, dev deps, mobile/pos_tablet/docs and bundles out of layers.
- Renovate configured to bump base-image digests and dependencies as fixes publish.
