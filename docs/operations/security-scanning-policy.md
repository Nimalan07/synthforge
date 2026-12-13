# SYNTHFORGE Security Scanning Policy (Phase 4.6-C)

## 1. Scanner Matrix & Scope

| Scanner | Scope | Trigger | Blocking Threshold |
|---|---|---|---|
| **`pip-audit`** | `backend/requirements.txt` (UTF-16LE decoded) & `ml_engine` | Every PR, push to `main`, manual dispatch | Any known vulnerability (exit 1) |
| **`npm audit`** | `frontend/package-lock.json` (`--omit=dev` & full) | Every PR, push to `main`, manual dispatch | `HIGH` or `CRITICAL` (`--audit-level=high`) |
| **Gitleaks** (`zricethezav/gitleaks:v8.24.2`) | Full Git history (`fetch-depth: 0`) with `--redact` | Every PR, push to `main`, manual dispatch | Any unallowlisted secret finding (exit 1) |
| **Trivy** (`aquasec/trivy:0.60.0`) | Repository filesystem (`fs`) & Docker images (`image`) | Every PR, push to `main`, image build | `CRITICAL` blocks (`--exit-code 1`); `HIGH` reported for triage |

## 2. Non-Negotiable Policy Rules

- **No silent auto-upgrades:** Never run `npm audit fix` or unpinned `pip install --upgrade` automatically in CI. Evaluate compatibility (especially CPU PyTorch + Opacus 1.6.0) before updating pinned versions.
- **No `continue-on-error`:** Required security gates must fail the pipeline on policy violations.
- **No secret printing:** Gitleaks runs with `--redact`; scanner logs must never print secret values.
- **Narrow allowlisting only:** Never exclude `.env*` or entire directories broadly in `.gitleaks.toml`. Only specific clearly fake placeholder strings in test fixtures may be allowlisted.
- **Fork PR isolation:** Workflows run with `permissions: contents: read`, never use `pull_request_target`, and never expose deployment or registry secrets to pull requests.

## 3. Baseline Findings Recorded (Phase 4.6-C Audit)

- **`pip-audit` (`backend/requirements.txt`):** 0 vulnerabilities found.
- **`npm audit` (`frontend/package-lock.json`):** 0 vulnerabilities found (prod and dev).
- **Gitleaks (32 commits):** 0 real secrets found; 1 synthetic placeholder (`placeholder_prod_secret_key_at_least_32_chars_long` in `backend/tests/test_batch_43f_integrated_e2e.py`) narrowly allowlisted in `.gitleaks.toml`.
- **Trivy `fs` (`frontend/package-lock.json`):** 0 vulnerabilities found.
- **Trivy `image` scans (built local images):**
  - `synthforge-frontend:prod-test`: 1 `CRITICAL` (`CVE-2026-137199` in base `node:22-alpine` global `npm`/`cross-spawn@7.0.6`), 34 `HIGH`.
  - `synthforge-backup:prod-test`: 1 `CRITICAL` (`CVE-2025-68121` in base `postgres:17-alpine` Go `stdlib v1.24.6`), 39 `HIGH`.
  - `synthforge-mlflow:prod-test`: 0 `CRITICAL`, 61 `HIGH`.
  - `synthforge-backend:cpu-test`: 0 `CRITICAL`, 64 `HIGH` (`setuptools`, `urllib3`, `wheel`, `msgpack`, Debian `openssl`).
  - **Action required before Phase 4.6-D image publishing:** Refresh base images (`node:22-alpine`, `postgres:17-alpine`, `python:3.13-slim`), remove `npm`/`cross-spawn` from the final `frontend` runtime stage or upgrade base image, and upgrade `setuptools`/`urllib3`/`wheel` in `backend/Dockerfile` builder before enabling `--exit-code 1` image publishing gates.

## 4. Exception Approval Procedure

Any accepted vulnerability exception must be documented with:
1. **Vulnerability ID** (CVE / GHSA)
2. **Package / Image**
3. **Reason** (why no safe upgrade exists or why component is unreachable)
4. **Risk Assessment**
5. **Expiration Date** (maximum 90 days)
6. **Responsible Owner**

### 4.1 Scoped Debian 13 (`trixie`) Unfixed OS Exceptions (Pending Explicit Security-Owner Approval)

> **Approval Status:** **Awaiting Explicit Security-Owner Approval** (NOT approved automatically). Findings remain visible in Trivy CI output (`--ignore-unfixed` is NOT used).
> **Proposed Expiry / Review Date:** `2027-01-13` (30-day review)
> **Responsible Owner:** Platform / Security Engineering
> **Affected Images:** `synthforge-backend` (`python:3.13-slim`, Debian 13.8) and `synthforge-mlflow` (`ghcr.io/mlflow/mlflow:v3.18.0`, Debian 13.8)
> **Reason No Safe Package-Level Remediation Exists:** Upstream Debian 13 (`trixie`) has not published patched `.deb` packages (`FixedVersion: None`), and `apt-get update && apt-get upgrade -y` is already executed during image builds. Removing these `Essential`/`Required` base packages or shared libraries would break the OS/CPython runtime.

| Package | Installed Version | Fixed Version | CVEs (47 total per image) | Runtime Necessity & Exploitability Assessment | Proposed Mitigation |
|---|---|---|---|---|---|
| `util-linux`, `bsdutils`, `login`, `mount`, `libblkid1`, `liblastlog2-2`, `libmount1`, `libsmartcols1`, `libuuid1` | `2.41.5-0+deb13u1` (`1:2.41.5-0+deb13u1` for `bsdutils`, `1:4.16.0-2+really2.41.5-0+deb13u1` for `login`) | None | `CVE-2026-76642`, `CVE-2026-78408`, `CVE-2026-78409`, `CVE-2026-78410` (36 findings) | Essential/required Debian base utilities and shared libraries (`libuuid1`, `libmount1`, `libblkid1`). Containers run as non-root (`uid=10001`) without mount capabilities or interactive login; non-root execution reduces impact but does not eliminate the underlying package CVEs. | `apt-get upgrade -y` at build, non-root `uid=10001`, network isolation, scheduled Trivy re-scans; upgrade immediately when Debian 13 patches land. |
| `libsqlite3-0` | `3.46.1-7+deb13u2` | None | `CVE-2026-119373`, `CVE-2026-119374`, `CVE-2026-119379` (3 findings) | Required by CPython stdlib `sqlite3`. Production backend and MLflow use PostgreSQL (`psycopg` / `psycopg2`), not untrusted SQLite databases. | `apt-get upgrade -y` at build, PostgreSQL backend store, non-root runtime, scheduled Trivy re-scans. |
| `libncursesw6`, `libtinfo6`, `ncurses-base`, `ncurses-bin` | `6.5+20250216-2` | None | `CVE-2025-69720` (4 findings) | Required Debian terminal libraries (`bash`/readline/CPython). No untrusted terminal input reaches API/worker/MLflow processes. | `apt-get upgrade -y` at build, non-root runtime, scheduled Trivy re-scans. |
| `libsystemd0`, `libudev1` | `257.13-1~deb13u1` | None | `CVE-2026-16742` (2 findings) | Required Debian base shared libraries (`systemd` daemon is not running inside containers). | `apt-get upgrade -y` at build, non-root runtime, scheduled Trivy re-scans. |
| `libacl1` | `2.3.2-2+b1` | None | `CVE-2026-54369` (1 finding) | Required coreutils/filesystem ACL shared library; non-root runtime. | `apt-get upgrade -y` at build, non-root runtime, scheduled Trivy re-scans. |
| `perl-base` | `5.40.1-6+deb13u1` | None | `CVE-2026-9538` (1 finding) | Debian `Essential` base package; not invoked by application or MLflow code. | `apt-get upgrade -y` at build, non-root runtime, scheduled Trivy re-scans. |

## 5. Secret Exposure Response

If Gitleaks detects a real secret:
1. Fail CI immediately without printing the secret value.
2. Rotate/revoke the exposed credential immediately (`JWT_SECRET_KEY`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `MLFLOW_TRACKING_PASSWORD`, `BACKUP_ENCRYPTION_KEY`, etc.).
3. Rewrite/purge history (`git filter-repo`) if committed to a shared branch, and re-verify with Gitleaks.
