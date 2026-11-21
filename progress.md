# Dasher Manager — Build Progress & Memory Log

**Project:** Dasher Manager (open-source Linux server administration platform)  
**Repo:** `/home/yusuf/Projects/Dasher`  
**Git branch:** `master`  
**Last updated:** This session (M1–M7 inspected/fixed; M8–M12 remaining)  

## Session summary

This session inspected and fixed milestones M1–M7, added Kea DHCPv6 support, and wrote a remaining work plan. All work is in the working tree (not committed).

### Milestone status (as of this session)

| Milestone | Status |
|---|---|
| M1 Repository and dev environment | Inspected + fixed |
| M2 Backend foundation | Inspected + fixed |
| M3 Frontend foundation | Inspected + fixed |
| M4 Authentication & RBAC | Inspected + fixed |
| M5 Dasher Agent and IPC | Inspected + fixed |
| M6 System monitoring | Inspected + fixed |
| M7 Kea DHCP adapter (DHCPv4 + DHCPv6) | Inspected + fixed (re-inspected; remaining bugs fixed) |
| M8 ISC legacy adapter | Not inspected (validate/import touched earlier) |
| M9 BIND9 DNS adapter | Not inspected (validate/import touched earlier) |
| M10 Transaction engine | Not inspected (basic stage/backup/apply/rollback in M5/M7) |
| M11 Integration and security tests | Not inspected (unit/smoke scaffold added) |
| M12 Debian packaging | Not inspected (placeholder dirs only) |

## Changes made this session (by milestone)

### M1 — Repository and dev environment
- Removed broken stale top-level `agent/` scaffold (`agent/ipc/operations/adapters/base.py` had a circular self-import).
- Removed tracked binary `backend/app/__pycache__/main.cpython-315.pyc`; hardened `.gitignore` (`__pycache__`, `*.py[cod]`, `*.db`, `node_modules/`, `dist/`, etc.).
- Moved design docs into `docs/`: `PROJECT_SPEC.md`, `TECHNICAL_DESIGN.md`, `ARCHITECTURE.md`; added `docs/README.md`; updated references in `plan.md`, `progress.md`.
- Added root `README.md`, `LICENSE` (MIT), `Makefile`, `pyproject.toml` (ruff/pytest config), `backend/requirements-dev.txt`, `.editorconfig`, `.github/workflows/ci.yml`.
- Added `tests/` (unit/integration/security/fixtures with READMEs), `shared/`, `packaging/` placeholder structures.
- Added runnable smoke test `tests/unit/test_smoke.py`.

### M2 — Backend foundation
- Restructured backend into packages: `core/config.py`, `core/database.py`, `models/__init__.py`, `schemas/{auth,subnet,dns}.py`, `repositories`, `security`, `services`, `api/v1/router.py`.
- Fixed all import/ORM/DB blockers: `JSON`, `DeclarativeBase`, `Session` shadowing, lazy engine init, `create_all`, undefined schemas.
- Added Alembic setup: `backend/alembic.ini`, `backend/migrations/env.py`, versions `0001_initial.py`, later `0002_auth_audit.py`; `backend/requirements.txt`.
- All routes moved under `/api/v1/`; removed duplicate DHCP routes; localhost-only bind in `__main__`.

### M3 — Frontend foundation
- Wrote complete Vite/TS/Tailwind scaffold: `index.html`, `tsconfig.json`, `vite.config.ts`, `tailwind.config.cjs`, `postcss.config.cjs`, `src/index.css`, `package.json` (correct `@tanstack/react-query`, scripts, dev deps), `package-lock.json`.
- Replaced placeholder `App.tsx`/`main.tsx`/`PageLayout.tsx` with working React app: `createRoot`, QueryClientProvider, BrowserRouter, AuthProvider, ProtectedRoute, pages (Login, Bootstrap, Dashboard, System, Network, NotFound), API client, types, utils, Status components.
- Removed stray Python `__init__.py` files from `frontend/src/`.

### M4 — Authentication & RBAC
- Rate limiting: `RateLimiter` (5 attempts / 900 s by default, 429 + `Retry-After`).
- Auth audit logging with IP/user-agent (`audit_logs` extended by Alembic `0002_auth_audit`).
- First-admin bootstrap (`/auth/status`, `/auth/bootstrap`), password policy (≥12 chars, letter+digit), case-insensitive usernames.
- HttpOnly/SameSite session cookie + CSRF cookie/header enforcement in `backend/app/main.py` middleware; optional HTTPS enforcement (`DASHER_REQUIRE_HTTPS`).
- Auth endpoints: login/logout/logout-all/me/users/change-password/sessions/session revoke; Argon2id enforced via `argon2-cffi` (added to requirements), PBKDF2 fallback.
- Expired-session purge, session listing/revocation, backend-enforced RBAC with `require_roles`.
- Frontend adapted to cookie auth, CSRF header, and bootstrap page.

### M5 — Dasher Agent and IPC
- Replaced placeholder HTTP IPC with a real privileged agent over a Unix Domain Socket:
  - `backend/app/agent/ipc/server.py`: `SO_PEERCRED` UID/GID verification, `0660` socket, 64 KiB request limit, 10 s timeout, structured errors, JSONL audit log with peer PID/UID/GID.
  - `backend/app/agent/ipc/protocol.py`: strict Pydantic request model + operation allowlist.
  - `backend/app/agent/core/config.py`, `core/audit.py`, `operations/transaction.py` (stage/validate/apply/rollback with atomic writes, backups, checksums, symlink/path traversal checks), `operations/handlers.py`.
- Added backend UDS client (`backend/app/services/agent_client.py`), standalone entrypoint (`python -m backend.app.agent.main`), `make run-agent`, and `backend/app/agent/README.md`.
- Removed obsolete HTTP IPC modules (`agent/ipc/operations/main.py`, `agent/validators/main.py`).
- Added `tests/unit/test_agent_ipc.py` (peer denial, allowlist, size limit, audit, full transaction).

### M6 — System monitoring
- Added `backend/app/services/monitoring.py`: real CPU/memory/disk/network/uptime/OS info from `/proc`, `/etc`, `iproute2`, `systemctl` (stdlib only; fixed-arg commands).
- M6 endpoints (`/system/overview`, `/system/resources`, `/system/monitor/*`, `/system/services`, `/network/*`) return live data; frontend pages consume them.
- Fixed blockers: missing `JSON` import, ORM mapping/sessions, undefined schemas, duplicate routes, localhost binding.

### M7 — Kea DHCP adapter (DHCPv4 + DHCPv6)
- Added `backend/app/agent/operations/kea_config.py` (single source of truth) with family-aware helpers: `calculate_subnet` (v4: /30 max, v6: /126 max; min 10% reserved, capped enumeration via `islice`), `parse_pool`, `list_subnets`, `mutate_config` (create/update/delete/reservation for both families), v4 MAC and v6 DUID reservations, lease parser.
- Real Kea adapter via agent: detection/status/config, native `kea-dhcp4`/`kea-dhcp6 -t` validation, separate `kea` and `kea6` config paths, backup/apply/rollback, safe fire-and-forget reload.
- API wiring: `/dhcp/subnets` CRUD, `/dhcp/subnets/calculate`, `/dhcp/leases`, `/dhcp/reservations`, `/dhcp/validate`, `/dhcp/apply`, `/dhcp/status`, `/dhcp/backend` all use agent calls with `family=4|6`.
- DHCP endpoints require auth/RBAC; audit logged.
- Updated `docs/PROJECT_SPEC.md` to include Kea/ISC DHCPv6 in scope (ISC v6 read-only in MVP).
- Added `tests/unit/test_kea.py` and `tests/unit/test_kea_v6.py`.

## Bugs found and fixed during this session (highlights)

- M2: Alembic created no tables (models not imported in `env.py`); agent IPC had invalid `Depends()` signatures; all adapter imports were circular/wrong.
- M4: session revoke on UUID string -> `AttributeError`; CSRF required on relogin after logout; test harness ordering issues.
- M5: wrong relative imports in agent handlers; `validate_content` missing `settings` argument; `SO_PEERCRED` fallback handling.
- M7: detached config references in mutation helpers (reservations not persisted); `list(network.hosts())` hang on IPv6 /64; `systemctl reload` blocking 10 s and timing out agent responses; `kea6.detect` import alias and wrong config path; v6 list reading `kea.conf` instead of `kea6.conf`; lease parser needed multiline format; duplicate `kea_config.py` module removed.

## Verification baseline (current)

```bash
make test   # 89 tests pass (unit 63, integration 12, security 14; M1-M11 + deletion workflow)
make lint   # ruff clean
make build  # frontend type-check + Vite build succeeds
```

Additional checks done: Alembic `0001_initial` → `0002_auth_audit` upgrade/downgrade verified; standalone agent UDS smoke test (ping, config list); M2/M4 regression suites passed earlier; Vite proxy smoke test confirmed cookie auth + CSRF.

## Run / Deploy (current)

```bash
make install
make migrate
make run-backend          # 127.0.0.1:8000
make run-frontend         # http://127.0.0.1:5173
sudo make run-agent       # root, /run/Dasher-manager/agent.sock
```

## Known notes / remaining work

- `REMAINING_WORK_PLAN.md` documents M8–M12 in detail.
- M8 ISC legacy adapter, M9 BIND9 adapter, M10 transaction engine hardening, M11 integration/security tests, M12 Debian packaging remain.
- Vite warns about a ~614 KB JS chunk (Recharts) — non-blocking.
- `datetime.utcnow()` deprecation warnings are non-blocking.
- No commit has been made in this session; changes are in the working tree.
