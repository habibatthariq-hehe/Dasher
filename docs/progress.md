# Dasher Manager — Build Progress & Memory Log

**Project:** Dasher Manager (open-source Linux server administration platform)  
**Repo:** `/home/yusuf/Projects/Dasher`  
**Git branch:** `master`  
**Last updated:** 2026-12-13. **Fedora and Rocky Linux support implemented** (native RPM packaging sharing the `.deb` payload and systemd units, agent distro detection from `/etc/os-release` with RHEL defaults for BIND paths/zones and ISC `dhcpd` units, SELinux `restorecon` handling, conditional `python3.11` on Rocky/RHEL 9; RPM built and `dnf`-installed in Fedora 42 and Rocky 9 containers, real-VM boot/live applies still pending per `docs/next-work.md`; commit `67a1d91`). WireRouter **single-VPS routing profile implemented and VM-verified** (boot persistence, forwarding/NAT, managed routes, full/split client profiles, Private DNS + BIND9 forwarders; spec `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md`), **backend listen-address control** (webapp presets + agent apply-now + reboot persistence + `dasher-admin bind-address` recovery; spec `docs/superpowers/specs/2026-12-09-backend-bind-address-design.md`), **`dasher-admin` terminal user CLI**, DHCP suggested-pool fix, agent `RuntimeDirectory` reboot fix, and `react-router-dom` 7.18.7 security upgrade, plus trusted-proxy handling, `dasher-admin` backup/restore, watchdog alerting, QR client onboarding, durable WireGuard rollback, minimal host-firewall management, and live traffic/Kea/BIND9/browser/purge proofs in both VM directions. `make test` **481 OK**; `ruff` clean; `make test-frontend` **49**; `make build`; `make deb-verify` **17**; `make rpm-verify` **36**. Installed and reboot-verified on Debian 12 and 13 VMs; Fedora/Rocky RPM container installs verified (see the 2026-12-13 section at the end of this log). This log below is chronological; counts in older sections are as-was at their dates.

## Session summary

Every milestone (M1–M12) was inspected, debugged, fixed and verified in the original session, plus three extra pieces of work: full UI-to-API wiring, an adoption-token DNS deletion workflow, and a Debian run guide. The follow-up session added structured unified-diff previews, Vitest frontend security tests, and real-service validation of the Debian package on a VM.

### Commit history from this session

| Commit | Description |
|---|---|
| `6a1ad25` | Move docs to docs/, add FRONTEND-DESIGN.md and WireRouter-Design.md, remaining project changes |
| `cea0607` | Frontend: antislop design system + WireRouter module (29 files, +2625/−221) |
| `9243ee6` | WireRouter backend: WireGuard agent snapshot + `/api/v1/wirerouter/*` read-only endpoints + UI tests |
| `ac9e1ba` | Docs sync after WireRouter frontend + antislop work |
| `4af3d76` | M1–M11 with full stack integration (141 files, +11,188/−829) |
| `1f6bfa4` | Step-by-step Debian run guide (`docs/RUNNING_ON_DEBIAN.md`) |
| `bcb38bd` | M12 Debian packaging (23 files, +480/−11) |
| `04dc33c` | Docs refresh after M12 completion (test count 83 → 94, status tables) |
| `d1ab934` | CI fix: `stage()` works without a prior frontend build |

### Milestone status

| Milestone | Status |
|---|---|
| M1 Repository and dev environment | Done |
| M2 Backend foundation | Done |
| M3 Frontend foundation | Done |
| M4 Authentication & RBAC | Done |
| M5 Dasher Agent and IPC | Done |
| M6 System monitoring | Done |
| M7 Kea DHCP adapter (DHCPv4 + DHCPv6) | Done |
| M8 ISC legacy adapter (DHCPv4 + read-only DHCPv6) | Done |
| M9 BIND9 adapter (zones, records, deletion workflow) | Done |
| M10 Transaction engine (state machine, rollback, persistence) | Done |
| M11 Integration and security tests (94 tests) | Done |
| M12 Debian packaging | Done |
| UI-to-API wiring (DHCP/DNS/Operations pages) | Done |
| DNS zone/record deletion with adoption-token workflow | Done |
| Debian run/verification guide | Done |
| P1 structured unified-diff previews (DHCP/DNS/Operations) | Done |
| P1 Vitest frontend security tests (CSRF/XSS) | Done |
| `.deb` install/upgrade verification on Debian 13 VM | Done (preview-only against real Kea/ISC/BIND9) |
| `.deb` remove/purge lifecycle on Debian 13 VM | Done (data preserved by default, explicit purge removes it) |
| Scoped API tokens and secret-storage guards | Done |
| Version-aware validators, post-apply health, Kea v6 prefix delegation | Done |
| Multi-file transactions, dry-run flag, crash recovery | Done |
| Pagination, JSON audit export, Prometheus metrics, chart code-splitting | Done |
| WireRouter frontend module (core routers, interfaces, tunnels, peers, routing, topology, full tunnel, private DNS, failover, config history) | Done (frontend) |
| WireRouter backend read-only slice (`wirerouter.snapshot` agent op + 13 `GET /wirerouter/*`; private keys never exposed; `wirerouter.*` audit prefix reserved) | Done (`9243ee6`) |
| WireRouter **WireGuard-native basic CRUD** (Approach A: interfaces + peers; real persisted + applied safely; backup + atomic write + `wg syncconf` + verify + **rollback**; Admin+Operator; no private/preshared secrets; `wirerouter.*` audit/history; synced frontend Create/Edit/Delete/Save; `POST`/`PATCH`/`PUT`/`DELETE /api/v1/wirerouter/interfaces|peers`; agent `wirerouter.interface.*`/`wirerouter.peer.*`; `/etc/wireguard` writable; **422/404/409/502**) | **Implemented** (branch `wirerouter-crud`; `make test` 195 OK, `ruff` clean, `make test-frontend` 28, `make build`, `make deb-verify`; `docs/superpowers/specs/2026-12-05-wirerouter-crud-design.md`, `docs/superpowers/plans/2026-12-05-wirerouter-crud.md`) |
| Login History page (Administrator + Operator) | Done |
| System Health dashboard card | Done |
| Antislop design system applied to all frontend pages | Done |
| DHCP suggested-pool fix + agent `RuntimeDirectory` reboot fix | Done |
| `dasher-admin` terminal CLI (users + bind recovery) | Done |
| WireRouter single-VPS routing profile (forwarding/NAT/routes/profiles/Private DNS) | Done, VM-verified incl. reboot |
| Backend listen-address control (webapp + agent + drop-in persistence) | Done, VM-verified incl. reboot |
| `react-router-dom` 7.18.7 security upgrade (Dependabot advisories resolved) | Done |

## Changes made (by milestone)

### M1 — Repository and dev environment
- Removed the broken stale top-level `agent/` scaffold (circular self-import).
- Removed a tracked `.pyc`; hardened `.gitignore` (`__pycache__`, `*.py[cod]`, `*.db`, `node_modules/`, `dist/`, `dist-deb/`, etc.).
- Moved design docs into `docs/`: `PROJECT_SPEC.md`, `TECHNICAL_DESIGN.md`, `ARCHITECTURE.md`; added `docs/README.md`.
- Added root `README.md`, `LICENSE` (MIT), `Makefile`, `pyproject.toml` (ruff/pytest config), `backend/requirements-dev.txt`, `.editorconfig`, `.github/workflows/ci.yml`.
- Added `tests/` (unit/integration/security/fixtures), `shared/`, `packaging/` structures, and a runnable smoke test.

### M2 — Backend foundation
- Restructured backend into `core/`, `models/`, `schemas/`, `repositories/`, `security/`, `services/`, `api/v1/router.py`.
- Fixed all import/ORM/DB blockers: missing `JSON`, `DeclarativeBase`, `Session` shadowing, lazy engine init, `create_all`, undefined schemas.
- Added Alembic: `backend/alembic.ini`, `migrations/env.py`, `0001_initial.py`, later `0002_auth_audit.py` (audit IP/user-agent).
- All routes under `/api/v1/`; removed duplicate DHCP routes; localhost-only bind.
- Added `reset_engine()` so tests can switch DB paths (fixed a test-isolation bug in M11).

### M3 — Frontend foundation
- Complete Vite/TS/Tailwind scaffold: `index.html`, `tsconfig.json`, `vite.config.ts`, `tailwind.config.cjs`, `postcss.config.cjs`, `src/index.css`, correct `package.json` (`@tanstack/react-query`), `package-lock.json`.
- Replaced placeholder `App.tsx`/`main.tsx`/`PageLayout.tsx` with `createRoot`, QueryClientProvider, BrowserRouter, AuthProvider, ProtectedRoute, and Login/Bootstrap/Dashboard/System/Network/NotFound pages.
- Removed stray Python `__init__.py` files from `frontend/src/`.

### M4 — Authentication & RBAC
- Rate limiting (`RateLimiter`, 5 attempts / 900 s, 429 + `Retry-After`).
- Auth audit logging with IP/user-agent.
- First-admin bootstrap (`/auth/status`, `/auth/bootstrap`), password policy (≥12 chars, letters+digits), case-insensitive usernames.
- HttpOnly/SameSite session cookie + CSRF header enforcement middleware; optional HTTPS enforcement.
- Auth endpoints: login/logout/logout-all/me/users/change-password/sessions/session revoke.
- Argon2id via `argon2-cffi` (PBKDF2 fallback), expired-session purge, backend-enforced RBAC.

### M5 — Dasher Agent and IPC
- Real privileged agent over a Unix socket: `SO_PEERCRED` UID/GID checks, `0660` socket, 64 KiB request limit, timeout, structured errors, JSONL audit log.
- Strict Pydantic request model and operation allowlist.
- Transaction primitives (stage/validate/apply/rollback with atomic writes, backups, checksums, path checks), operation dispatcher, backend UDS client, standalone entrypoint (`python -m backend.app.agent.main`), `make run-agent`.
- Removed obsolete HTTP IPC modules.
- Tests: peer denial, allowlist, oversize requests, audit, full transaction.

### M6 — System monitoring
- `backend/app/services/monitoring.py`: real CPU/memory/disk/network/uptime/OS data from `/proc`, `/etc`, `ip`, `systemctl` (stdlib only, fixed-arg commands).
- `/system/*` and `/network/*` endpoints return live data; frontend pages consume them.

### M7 — Kea DHCP adapter (DHCPv4 + DHCPv6)
- `kea_config.py` helpers: subnet auto-calculation (network/netmask/broadcast/gateway/suggested pool), pools, options, reservations, lease parsing, preservation of unknown JSON sections.
- Real adapter: detection/status/config, native `kea-dhcp4`/`kea-dhcp6 -t` validation, separate `kea`/`kea6` config paths, backup/apply/rollback, fire-and-forget reload.
- API wiring: `/dhcp/subnets` CRUD, `/dhcp/subnets/calculate`, `/dhcp/preview`, `/dhcp/apply` with `candidate_id`, `/dhcp/leases`, `/dhcp/reservations`, `/dhcp/conflicts`, `/dhcp/status`.
- `docs/PROJECT_SPEC.md` updated to include Kea/ISC DHCPv6 (ISC v6 read-only in MVP).
- Re-inspection found and fixed: detached config references, IPv6 /64 enumeration hang (`islice`), blocking `systemctl reload` timeout, v6 status returning v4 paths, update deleting unmanaged fields, duplicate v6 option names, v6 list reading wrong config.

### M8 — ISC DHCP legacy adapter
- `isc_config.py`: text-preserving parser for `subnet`/`subnet6`/`range`/`range6`, auto calculation, mutation by appending/removing blocks verbatim.
- Agent operations for detect/status/config/subnets/calculate/validate/preview; v6 read-only; persistent EOL warning.
- API endpoints `/dhcp/isc/status`, `/subnets`, `/calculate`, `/preview`.
- Fixed native-validator check and preserved legacy comments/unsupported directives.

### M9 — BIND9 DNS adapter
- `bind9_zone.py`: zone parsing, A/AAAA/CNAME/MX/TXT/NS/PTR validation, duplicate/conflict detection, serial increments, reverse-zone derivation, directive/comment preservation.
- Agent operations for detect/status/checkconf/zones/zone/records/calculate/zone.preview/zone.apply.
- API endpoints for status/zones/records/calculate/validate/apply.
- Fixed record parser offsets, invalid fixture SOA, and staging that wrongly required `"zone"` in zone files.
- Adoption-token workflow: `adoption_token()`/`verify_adoption()`, `dns.bind9.adoption.token`, `dns.bind9.zone.delete`, token-verified record deletion, API token helpers and DELETE endpoints, UI confirmation card with token entry.
- DELETE endpoints previously returned 501; now fully implemented.

### M10 — Transaction engine
- Full state machine: `CREATED → VALIDATING → PREVIEW_READY → BACKUP_CREATED → APPLYING → VERIFYING → SUCCEEDED | ROLLING_BACK → ROLLED_BACK | RECOVERY_REQUIRED`.
- Persisted operation records with history; stage→apply→rollback linked by IDs.
- Auto-rollback on verification failure, candidate checksum tamper detection, ownership/permission-aware restore, parent-directory fsync, cross-thread/process locking.
- Agent operations `operations.list`/`operations.get`; API `/operations` history/detail/rollback.

### M11 — Integration & security tests
- 5 reusable fixtures (Kea v4/v6, ISC v4/v6, BIND9 zone) and an `IsolatedAgent` helper.
- 12 integration tests: adapters, backup/restore, agent IPC, migrations, failure paths.
- 14 security tests: rate limiting, session expiry, RBAC, CSRF, HTTPS enforcement, command injection, path traversal, symlink.
- Split Makefile targets (`test-unit`, `test-integration`, `test-security`) and expanded CI.
- Fixed DB engine caching test isolation issue.

### M12 — Debian packaging
- `packaging/debian/`: control, rules, changelog, compat, source format, install mapping, conffiles, maintainer scripts.
- `postinst`: creates `dasher` user/group, directories, runs Alembic migrations, enables/starts services.
- `prerm` stops services; `postrm` purges config but preserves DB/backups by default (`DASHER_PURGE_DATA=1` overrides).
- Hardened `dasher-backend.service` (unprivileged, localhost) and `dasher-agent.service` (root, restricted paths).
- Default `/etc/dasher-manager/config.yaml` conffile.
- `scripts/build_deb.py`, `make deb`, `make deb-verify`; 5 packaging tests; build artifacts gitignored.
- Fixed CI failure: `stage()` now tolerates a missing `frontend/dist` (fresh checkout); `make deb` still builds frontend first.

### Extra — UI-to-API wiring & docs
- DHCP page: v4/v6 toggle, auto subnet calculation, preview/apply, ISC status/EOL, conflict banner, lease table.
- DNS page: zone list, record add/delete, reverse-zone helper, preview/apply, deletion confirmation with adoption token.
- Operations page: transaction history, state badges, history timeline, rollback.
- API client/types extended for all of the above; navigation wired.
- `docs/RUNNING_ON_DEBIAN.md`: full 13-section Debian guide.
- `README.md`, `plan.md`, `REMAINING_WORK_PLAN.md` kept in sync (test counts, milestone status, technical debt, future roadmap).

### Post-MVP — structured diffs and frontend tests

- Added `backend/app/agent/operations/diff.py`: typed unified-diff lines with old/new line numbers, added/removed counts and a 500-line truncation guard.
- Kea, ISC and BIND9 preview responses now return `diff` alongside the existing full `preview`; staged operation metadata persists the diff so `/operations/{id}` can show it later.
- New `DiffBlock` UI component renders added/removed/context lines with colour coding; DHCP, DNS and Operations pages offer a "Show full candidate" toggle.
- Added Vitest + Testing Library (`frontend/vitest.config.ts`, `src/test/setup.ts`, `api.test.ts`, `Ui.test.tsx`) covering CSRF header handling and inert rendering of HTML in API data; exposed as `make test-frontend`.
- Upgraded frontend tooling to Vite 6.4.6 / Vitest 4.1.12 to clear critical dev-dependency advisories; `npm ci` stays reproducible.

### Post-MVP — Debian package validation on a VM

- Built the staged package tree locally (`make deb`), copied it to the disposable VM and built/installed the `.deb` there with `dpkg-deb --build --root-owner-group`.
- Installed on Debian 13 (`192.168.122.53`) via Ansible: package present, both services active, DB migrated to `0002_auth_audit`, agent socket `root:dasher` `0660`, `/health` OK.
- Preview-only checks against real Kea 2.6.3 (v4/v6), ISC 4.4.3-P1 (v4/v6) and BIND9 9.20.30 passed with native validators; no live DHCP/DNS configuration was applied.

### Post-MVP — hardening and platform work

- Fixed `/dhcp/validate` to call the agent instead of importing agent code into FastAPI; Kea native validation now falls back to the system temp dir when the config dir is unwritable.
- Fixed `AgentServer.serve_forever` shutdown race, `named-checkzone` temp-file leak, `PUT /dns/records/{identifier}` zone wiring, and `config.apply.staged` reloading Kea for non-Kea configs.
- Makefile now defaults to `.venv/bin/python` when present.
- Replaced the opt-in Bearer session path with scoped automation tokens (`/auth/tokens`), HTTP-only cookie sessions for the UI, and schema-level rejection of secret-looking settings keys.
- Added Kea version-aware syntax checks, service health results after apply, and DHCPv6 prefix delegation (`pd-pools`).
- Added multi-file transaction plans (`config.apply.plan`), an explicit `dry_run` apply flag, and startup recovery of interrupted operations.
- Added pagination to operations, leases and audit logs, a JSON rotating audit-file export, a Prometheus `/metrics` endpoint, and lazy-loaded chart bundles.
- Completed the DHCP web UI: reservations, subnet edit/delete, ISC v4 preview/apply, DNS/domain options, DHCPv6 prefix delegation, dry-run apply and lease pagination. Added `/dhcp/isc/apply` and CIDR-safe subnet routes.
- Added the Administration UI: users, sessions, scoped API tokens, password change, paginated audit logs and non-secret settings. Added `GET /auth/users` and `GET /settings` to support it.
- Verified the built `.deb` on a Debian 13 VM: install, services active, health OK, remove, default purge (data preserved), and `DASHER_PURGE_DATA=1` purge (data removed).

## Post-MVP — Frontend: Antislop design system + WireRouter module

- **Antislop design system:** Applied `antislop` (during mode) across all frontend pages. Created `frontend/DESIGN.md` with palette (slate/indigo/emerald/rose), typography rules, dials (ENERGY 1 / RHYTHM 2 / MOTION 1), and component standards. Removed all em dash characters (R-02), guarded non-null assertions to prevent runtime crashes, added `aria-label` to icon-only buttons (R-39). Added `CustomTooltip` to replace the white-background Recharts default on the Dashboard CPU chart.
- **System Health card:** New card on the Dashboard showing overall health (Healthy/Degraded/Unhealthy based on CPU/memory/disk thresholds) with DNS, routing, and inter-core status badges.
- **Login History page:** New `/sessions` page showing authentication sessions with created/expires timestamps, Active/Expired status, and revocation (Administrator revokes; Operator views). Accessible to Administrator and Operator roles.
- **WireRouter module:** 10 new frontend pages under `/wirerouter/*`:
  - Dashboard (Overview) — core counts, tunnel/peer stats, health indicators, alerts
  - Core Routers — core inventory with state, role, endpoint type
  - Interfaces — table with state, listen port, address, MTU, peer count, RX/TX
  - Tunnels & Peers — tunnel status, peer details with public key, endpoint, allowed IPs
  - Routing — route table with destination, gateway, metric, state, primary flag
  - Topology — SVG graph view with accessible table alternative, zoom controls
  - Full Tunnel — mode selection (disabled/split/full), Active-Standby HA
  - Private DNS — hybrid/split horizon DNS configuration
  - Multi-Core & Failover — failover state, primary/secondary, event history
  - Configuration History — revision list with operator, timestamp, apply result
- **WireRouter types & API client:** Typed TypeScript types + `api.ts` calls for `/wirerouter/*`. Read-only backend slice implemented (`9243ee6`); API no longer "stubs throwing `ApiError`".
- **Navigation:** Integrated WireRouter section into sidebar navigation with Administrator/Operator role-based access.
- **Backend API for WireRouter:** Read-only slice implemented (`GET /wirerouter/*`, `wirerouter.snapshot`). **Basic WireGuard-native CRUD implemented:** `POST`/`PATCH`/`PUT`/`DELETE /wirerouter/interfaces|peers`; Admin+Operator; safe apply + rollback; `wirerouter.*` audit; no secrets; **422/404/409/502**. No full-tunnel/private-DNS/failover/route/core CRUD.

## Post-MVP — WireRouter backend read-only slice + basic CRUD planning

- **Read-only WireRouter backend (`9243ee6`):** `backend/app/agent/operations/wireguard.py` `snapshot()` reads live `wg show all` + `ip -j addr show` + `ip -j route show` + `/proc` + `/etc/resolv.conf`; **no private key material leaves the agent** (`private_key_status` only); allowlisted `wirerouter.snapshot`. `backend/app/api/v1/wirerouter.py` adds 13 read-only `GET /api/v1/wirerouter/*`. 7 `tests/unit/test_wirerouter.py`. `AUDIT_PREFIX="wirerouter."` reserved; history empty until CRUD writes `wirerouter.*`.
- **Current-state correction:** read-only WireRouter backend IS implemented; earlier docs claiming `/wirerouter/*` "not yet implemented"/"stubs throw `ApiError`" are stale. **Basic CRUD implemented** (see later sections). `docs/plan.md`, `README`, `REMAINING_WORK_PLAN`, this file corrected accordingly. Verified `make test` 216 OK; `ruff` clean. Historical note (not current): read endpoints require Administrator+Operator (`_ADMIN_OP`); `/audit` Administrator; unauthenticated 401; Viewer 403; topology peer-node `state` uses `connected`/`disconnected` not in frontend union; `route.state` never `backup`; `apply_result` never `pending`; `dns_health` never `healthy`; `failover` always `unknown`; `wirerouter.*` audit now written for CRUD (read-only GETs still not audited); `services/main.py` `bearer` **fixed**; `monitoring.is_default` **fixed**; `datetime.utcnow` **fixed**; `asyncio.to_thread` **added**; `/run/Dasher-manager` vs packaged `/run/dasher-manager`.
- **Basic CRUD planned (Approach A; not implemented):** user asked for real CRUD; confirmed no CRUD exists. **Option A chosen.** Basic slice **interfaces + peers**, **WireGuard-native**, real persisted + applied safely. **Spec:** `docs/superpowers/specs/2026-12-05-wirerouter-crud-design.md`. **Plan:** `docs/superpowers/plans/2026-12-05-wirerouter-crud.md` (11 TDD tasks; Review Focus 10; Global Constraints). **Builder-check** subagent run; **mutation error contract resolved (authoritative):** 422 invalid (`invalid_parameters`+Pydantic); 404 unknown (`not_found`); 409 duplicate name/`public_key` (`conflict`); 502 other `AgentError`; `_agent_mutation`; `record_audit error:<code>`. **Design:** allowlisted `wirerouter.interface.create|update|delete` + `wirerouter.peer.create|update|delete`; `wireguard_config.py` + `wirerouter_crud.py`; `/etc/wireguard/<iface>.conf` source of truth; validate→backup→atomic→`wg-quick strip`+`wg syncconf`/`ip link`→verify→**rollback**; `wg genkey`/`wg pubkey`; **no private/preshared key output**; `wirerouter.*` history; **Administrator+Operator**; CSRF; packaging `ReadWritePaths`+=`/etc/wireguard`; frontend `WireRouterInterfaces` + `WireRouterTunnels` CRUD. **Implemented** (branch `wirerouter-crud`, Native `executing-plans` + `test-driven-development`; tasks 1-11; `make test` 203 OK, `ruff` clean, `make test-frontend` 28, `make build`, `make deb-verify`; RED→GREEN per task; no secrets; **merged `master` `4e02809`, pushed `origin/wirerouter-crud`**). Non-goals retained (no full-tunnel/private-DNS/failover/route/core CRUD). **Antislop** noted. Execution method (Subagent-driven vs Native; `executing-plans`/`subagent-driven-development` + `test-driven-development`) pending user choice.

## Post-MVP — WireRouter CRUD: final review fix + deferred minors + run + merge

- **Independent whole-branch review** `ac9e1ba..6124474`: no Critical/Important left after ONE fix pass (C1 empty `allowed_ips` omit; C2 safe `interface_delete` no `wg-quick down` + verify + restore + 502; I1 per-iface lock; I2 `wg-quick strip`→502; I3 `extra=forbid` + `public_key` 422; I4 injection; I5 mode+owner; I6 rollback; I7 kernel `Address`/`MTU`; I9 `finally`; +8 tests). 
- **Deferred minors fixed**: `validate_key` **base64 32-byte**; `validate_address` **CIDR required**; `_verify` **non-empty read-back**; `_read_listen_port`→`None`; **`ResourceWarning`** engine `atexit.dispose`; frontend **no fake `wg0`**, **clear preshared**, **`Number.isFinite`**, **name**; `_read_listen_port`. **Not fixable here**: not run hardened systemd end-to-end; `sr-only`; em-dash-in-added-docs partial. 
- **Verified `make test` 203 OK**, `ruff`, `make test-frontend` 28, `make build`, `make deb-verify` 7. 
- **Ran project**: `make migrate`; agent `/tmp/dasher-agent.sock`; backend `127.0.0.1:8000`; frontend `localhost:5173`; `/health`+`/api/v1/health` 200; **WireRouter GET + CRUD frontend exercised**; login 200. **Agent ran as current user; real WireRouter CRUD needs root + `CAP_NET_ADMIN` + `/etc/wireguard` writable + `AF_NETLINK`** (`sudo` needs password); DHCP Kea/ISC 502 (services absent); background daemon stopped. 
- **No default credentials.** No seeded admin; `POST /auth/bootstrap` first admin; `bootstrap_required`. Passwords Argon2id, ≥12+letter+digit; `docs` examples `AdminPass123` are not defaults. **Local reset:** `admin` on `Dasher.db` `password_hash`=`hash_password`, login `admin`/`AdminPass123`, **200**; suggest `POST /auth/change-password`. 
- **Git**: branch `wirerouter-crud` pushed `origin/wirerouter-crud`; **merged `master` `4e02809`**; tests after merge 203 OK; **master not pushed**; feature branch not deleted; pre-existing `.gitignore`/`Makefile`/`.commandcode` untouched. GitHub Dependabot 2 moderate on default branch. 

## Bugs found and fixed (highlights)

- M2: Alembic created no tables; invalid `Depends()` signatures; circular adapter imports.
- M4: UUID string passed to SQLAlchemy `Uuid` column; CSRF on relogin; test ordering.
- M5: wrong relative imports; `validate_content` missing `settings`; runtime `systemctl reload` blocking 10 s.
- M7: detached config references; IPv6 /64 hang; v6 status paths; update deleting unmanaged fields; duplicate v6 options.
- M8: missing `value` parameter requirement on delete previews; legacy text preservation.
- M9: record parser offsets; incomplete SOA fixture; staging wrongly validating zone files as named.conf.
- M10: apply creating a new operation record instead of resuming staged one.
- M11: DB engine cached path preventing test isolation; missing `frontend/dist` broke packaging staging in CI.
- M12: `stage()` assumed a prior frontend build — fixed for fresh checkouts.
- Post-MVP: Kea configs from Debian contain `//`/`/* */` comments, trailing commas and require subnet `id` — `kea_config.py` now normalises Kea-style JSON and assigns deterministic IDs.
- Post-MVP: `kea-dhcp4 -t` needed a real file run as the `_kea` user, not `-c /dev/stdin` as root — validator rewritten with a temporary config in the Kea config directory.
- Post-MVP: agent systemd unit failed with `226/NAMESPACE` when `/etc/bind` was absent, blocked the user switch via `NoNewPrivileges`, and blocked Kea interface detection via `RestrictAddressFamilies=AF_UNIX` — optional paths now use `-` prefixes, `NoNewPrivileges` removed, `AF_NETLINK` allowed.
- Post-MVP: `postinst` called a non-existent `alembic` binary with the wrong DB path — now `python3 -m alembic` with `DASHER_DB_PATH=/var/lib/dasher-manager/Dasher.db`.

## Verification baseline (final)

```bash
make test         # 335 tests pass (unit + integration + security + packaging)
make test-unit    # passes even without frontend/dist
make test-frontend # 36 Vitest tests (CSRF headers, safe rendering, WireRouter/bind UI)
make lint         # ruff clean
make build        # frontend type-check + Vite build
make deb          # stages complete package tree (dpkg-deb builds .deb on Debian)
make deb-verify   # 14 packaging tests
make migrate      # Alembic upgrade/downgrade verified
```

Additional E2E checks: real backend + agent over UDS (bootstrap → auth → DHCP preview/apply → DNS zones → operations); Vite proxy serving the UI and all new API endpoints; zone deletion with/without adoption token via HTTP. On the Debian 13 VM, preview-only checks ran against installed Kea/ISC/BIND9 with native validators; the `.deb` install and same-version reinstall were verified, and services stayed active.

## Run / deploy

```bash
make install
make migrate
make run-backend          # 127.0.0.1:8000
make run-frontend         # http://127.0.0.1:5173
sudo make run-agent       # root, /run/Dasher-manager/agent.sock
make deb                  # build Debian package
```

See `docs/RUNNING_ON_DEBIAN.md` for the complete walkthrough.

## Known notes / remaining work

- All milestones M1–M12 and the post-MVP P1/P2 items are implemented; changes committed as `cea0607` and `6a1ad25`.
- WireRouter frontend module is complete; read-only backend `/wirerouter/*` implemented (`9243ee6`). `GET /wirerouter/*` + `config/history` require Administrator+Operator; **CRUD mutations require Administrator/Operator + CSRF**; `/audit` Administrator; safe apply + rollback; no secrets; `wirerouter.*` history. No full-tunnel/private-DNS/failover/route/core CRUD.
- Debian 12 and 13 are both verified with the current package: install, services, health, API smoke tests, remove, default purge and explicit data purge all pass on each. The package provisions Python dependencies in a bundled venv and serves the compiled UI at port 8000.
- Non-blocking: Vite warns about a ~651 KB JS chunk (Recharts); `datetime.utcnow()` deprecation warnings; Kea config rewrites drop comments (values are preserved), making the first structured diff large.
- The VM sudo password was passed on the command line for Ansible; rotate it if the VM is anyone else's.
- See `REMAINING_WORK_PLAN.md` for the post-MVP improvement backlog (WireRouter basic CRUD plan, diff previews, further adapter depth, observability, platform extensions).

## Post-MVP — Network bind: local IP + VPN (dpkg-reconfigure canceled)

- **`dpkg-reconfigure` canceled.** Saved `docs/superpowers/specs/2026-12-06-dasher-reconfigure-design.md` + `docs/superpowers/plans/2026-12-06-dasher-reconfigure.md` marked **CANCELED**. 
- **Simpler feature:** app reachable on **local IP / VPN, not only localhost.** 
- `DASHER_BIND_HOST` (default **`0.0.0.0`** = all interfaces incl machine-assigned IP + VPN; set specific local/VPN IP to narrow) + `DASHER_BIND_PORT` (default `8000`). 
- `packaging/systemd/dasher-backend.service`: no `--host 127.0.0.1`; `--host ${DASHER_BIND_HOST:-0.0.0.0} --port ${DASHER_BIND_PORT:-8000}` + `Environment=`. 
- `make run-backend` uses `DASHER_BIND_HOST`/`DASHER_BIND_PORT`. `backend/app/main.py __main__` `DASHER_BIND_HOST`. 
- `frontend/vite.config.ts` `server.host: true`; `make run-frontend` Vite `--host`. 
- `packaging/config/config.yaml` `backend.host: 0.0.0.0`. 
- **Not in scope:** firewall, VPN setup, TLS proxy, `require_https`/`cookie_secure`, `bootstrap`, agent networking. `RestrictAddressFamilies`. `127.0.0.1` still works. 
- TDD `test_packaging::BindAddressTest`. `make test` 212 OK, `ruff`, `make test-frontend` 28, `make build`, `make deb-verify`. 


## Post-MVP - Next recommended step: read-RBAC + full asyncio.to_thread

- **#1 read-RBAC finalized.** `wirerouter._snapshot` + `config_history` require `_ADMIN_OP` (`require_roles("Administrator","Operator")`); `_snapshot` no longer `get_current_user`. `/wirerouter/audit` Admin. Unauthenticated 401. Viewer 403 reads. `test_wirerouter`. 
- **#1 sync-agent complete for app routes.** `router._agent_call` `async` + `await asyncio.to_thread(call_agent,...)`; all 22 `_agent_call` awaited; `wirerouter` `_snapshot` + `_agent_mutation` `asyncio.to_thread`. (Direct `call_agent` in `services`, `operations`, `wirerouter` history not DB; WireRouter `_agent_mutation` `asyncio.to_thread`.) 
- **Debug + test after building.** `make test` **215 OK**, `pytest` 215, `ruff`, `make test-frontend` **28**, `make build`, `make deb-verify`. 


## Post-MVP - Hardening pass + real Debian 13 systemd `.deb` WireGuard e2e + docs

**Verified `make test` 216 OK**, `ruff`, `make test-frontend` 28, `make build`, `make deb-verify`, `systemd-analyze`, **real e2e on Debian 13 VM**. 

### #1 known bugs
- `backend/app/services/main.py` `HTTPBearer`+`bearer`, imports. `monitoring.get_routes` `is_default` `fields[1]`. `TokenOut.token_type=cookie`. `datetime.utcnow`->`datetime.now(timezone.utc).replace(tzinfo=None)`. **asyncio.to_thread.** `ResourceWarning`. 

### read-RBAC
- `wirerouter._snapshot`+`config_history` `_ADMIN_OP` Admin+Operator; `/audit` Admin; 401/403. (Earlier stale "Viewer can read" corrected.) 

### sync-agent
- `router._agent_call` `async` + `await asyncio.to_thread(call_agent,...)`; 22 awaited; `wirerouter`. `_agent_call`. 

### #3 secure partial
- `DASHER_ENABLE_DOCS`, `DASHER_ENABLE_METRICS`, `DASHER_METRICS_TOKEN`. `DASHER_REQUIRE_HTTPS`+`DASHER_COOKIE_SECURE`. `0.0.0.0`. no default creds. `SO_PEERCRED`. CSRF. 

### network bind (not dpkg-reconfigure)
- `DASHER_BIND_HOST` default `0.0.0.0`, `DASHER_BIND_PORT` `8000`; `dasher-backend.service`; `make run-backend`; `main.py`; Vite `host`; `config.yaml`. **`dpkg-reconfigure` canceled**; canceled spec/plan. 

### real Debian 13 VM e2e (`192.168.122.52`, Ansible, `/home/yusuf/ansible/`, `ANSIBLE_BECOME_PASS`)
- `systemd-analyze`, `dpkg-deb`, `dpkg -i`, `apt`, `dasher-*`, `/etc/wireguard`, `wg`,`wg-quick`, `cap_net_admin`, `wg syncconf`, `ip link`, `/health`, `auth`, `bootstrap`, `login`, CSRF, WireRouter CRUD `wg0`, `wg show`, conf `0600`, delete. 
- **CRITICAL systemd bug found + fixed:** no shell `${VAR:-default}` in `ExecStart`; `--host ${DASHER_BIND_HOST} --port ${DASHER_BIND_PORT}` + `Environment`. `test_packaging::SystemdExecStartTest`. `make test` 216. 
- **Not claimed:** `make deb` on VM npm retry; upgrade/purge; backup; HTTPS; firewall/VPN; Kea/BIND9 configured; `DASHER_TRUSTED_PROXY`. 

### secrets
- no private/preshared output; `ANSIBLE_BECOME_PASS` transient not stored; **rotate**; `DASHER_METRICS_TOKEN`. 

### Remaining
- see `docs/REMAINING_WORK_PLAN.md`. 

## Post-MVP - WireRouter single-VPS routing profile (Option A) + dasher-admin CLI + dependency fix

Spec: `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md`. Plan: `docs/superpowers/plans/2026-12-09-wirerouter-vps-profile.md`.

### Also landed in this session (before the VPS profile)
- DHCP suggested-pool `await` precedence bug (4 sites in `backend/app/api/v1/router.py`) fixed with regression tests (`tests/unit/test_dhcp_no_pool.py`).
- Agent `226/NAMESPACE` restart loop after reboot fixed: `RuntimeDirectory=dasher-manager` plus optional `-/run/dasher-manager` in `dasher-agent.service`, with packaging regression tests. Proven by rebooting both VMs.
- Terminal CLI `scripts/dasher_admin.py` (installed as `/usr/bin/dasher-admin`): create-user, reset-password/change-password (revokes sessions, audited), list-users, set-role. Login page prints the reset hint; protected routes redirect straight to `/bootstrap` on first run. Installed CLI runs with the packaged venv interpreter.
- `react-router-dom` upgraded 6.30.6 to 7.18.7; `npm audit` clean (4 Dependabot advisories GHSA-x8j4-g9rr-8j87, GHSA-wrjc-x8rr-h8h6, GHSA-7m2v-44vx-v55w, GHSA-337j-9hxr-rhxg resolved).

### VPS profile implemented
- Datapath generator (`wirerouter_datapath.py`): global `dasher_wg` nft ruleset (forward policy drop, masquerade per routing interface), sysctl drop-in rendering, marked `# dasher-wg` PostUp/PreDown lines preserving operator hooks.
- Agent: opt-in `routing_enabled`/`nat6`/`boot_persistent`/`routes` interface fields with `<name>.dasher.json` sidecar, `wg-quick@` boot symlink management, `interface.start|stop`, stopped-interface config-only peer mutations, global datapath apply (`sysctl -w`, validated `nft -f`, `ip route`) with failure preserving the previous ruleset. Agent unit: `ProtectKernelTunables` removed (documented trade-off, forwarding sysctls require it), `-​/etc/sysctl.d` and `-​/etc/systemd/system` added to ReadWritePaths.
- Snapshot unions on-disk `/etc/wireguard/*.conf` with live kernel state (stopped interfaces visible/editable, peer names from `# name=` comments, managed-route flags, `egress_ip`).
- Client profiles: `wirerouter.client_profile.create` allocates tunnel addresses (dual-stack comma addresses supported), full/split mode presets with exclusions, one-time client config response (client private key never persisted or audited; server keys never leave the agent).
- Private DNS: dedicated `GET/PATCH /wirerouter/settings` (endpoint, client DNS, forwarders separate from client DNS); `dns.bind9.forwarders.set` manages a marked block in BIND9 options with backup, checkconf validation and reload; forwarders pointing at local addresses are refused.
- Package `Depends` now includes `procps`, `iproute2`, `nftables`, `wireguard-tools`. Install with `apt install ./dasher-manager_0.1.0_amd64.deb` so dependencies resolve (`dpkg -i` alone leaves the package unpacked-not-configured when they are missing).
- Frontend: real Full Tunnel (endpoint/DNS settings, client profile create/download/copy), Private DNS (settings + forwarders), Routing (managed route add/delete), Interfaces (routing/boot toggles, start/stop) pages. Failover/Cores stay honest single-core status.

### VM verification (Debian 13 `.52` e2e, Debian 12 `.153` install/reboot)
- Fresh `.deb` built on Debian 13 VM and installed on both. API e2e on `.52`: settings+forwarders 200, routing interface create 201 with boot symlink, client profile full mode 201 (tunnel `10.8.0.2/32`, keepalive 25, endpoint/DNS applied), managed route in snapshot.
- Live datapath on `.52`: `net.ipv4.ip_forward=1`, `nftables` table `inet dasher_wg` loaded with masquerade out of the detected egress, managed route present, `wg-quick strip` parses the issued client config.
- Reboot `.52`: `wg-quick@wg0` active, forwarding/NAT/route restored by boot hooks (journal shows the generated PostUp lines), services healthy.
- Cleanup on `.52`: interface deleted via API, forwarders cleared; configs, symlink, nft table, route, sysctl forwarding, and BIND9 forwarder block all removed; services active.
- Not claimed: real client traffic through the tunnel from a third host (datapath state verified, packet forwarding not driven by an external client), multi-core failover (not implemented), HTTPS/public-IP exposure (see Remaining).

### Whole-branch review fix pass
- Independent review of `0b22825..bb6a20f` found 3 Critical (start duplicate-address, dual-stack argv token, stopped-routing route apply 502), 8 Important (datapath rollback, peer-subnet masquerade, rollback resurrection, global lock, routes-without-routing silence, BIND9 reload/settings window, start rollback, integration test gaps), and minors. All Critical/Important fixed RED-to-GREEN with new tests (dual-stack argv split, start flush-before-add, stopped routing update, two-interface datapath regeneration, operator-hook survival through update, allocation subnet overlap, exhaustion as 409 conflict); minors with user impact also fixed (tolerant IPv6 sysctl, IPv6 snapshot routes with `/32` managed normalization, `boot_persistent_applied` visibility, profile endpoint 502 propagation, frontend download/copy/save guards). Deferred minor: byte-for-byte config round-trip through the existing renderer (functional preservation holds).
- Final counts: `make test` 273 OK, `make lint` clean, `make test-frontend` 33 OK, `make build` OK, `make deb-verify` 11 OK. Rebuilt `.deb` installed on both VMs after the fix pass (see final report for hashes); the `.52` routing e2e (create, profile, datapath, reboot persistence, cleanup) passed on the pre-fix-pass build and the fix pass is covered by the new unit/API tests plus the redeployed build smoke checks.

### Remaining VPS blockers
- HTTPS termination plus trusted-proxy handling: `X-Forwarded-Proto` is trusted unconditionally today, so the backend port must only be reachable by the reverse proxy (bind backend to loopback behind a proxy) until trusted-proxy support lands.
- Host/cloud firewall rules for ports 8000 and the WireGuard listen port, off-host backup of `/etc/wireguard` and the database, unattended security updates, tunnel health alerting.
- Test admin accounts created on the VMs during verification (`vmtest`); rotate/remove them.

## Post-MVP - Backend listen address control (webapp + agent + CLI recovery)

Spec: `docs/superpowers/specs/2026-12-09-backend-bind-address-design.md`. Plan: `docs/superpowers/plans/2026-12-09-backend-bind-address.md`.

- Agent op `system.bind.set`: validates wildcard/loopback/locally-assigned IPs only, writes `/etc/systemd/system/dasher-backend.service.d/bind.conf`, daemon-reloads, restarts the backend on a 1s delayed timer (in-flight response completes first), then health-checks the new bind from the agent and restores the previous drop-in on failure. Persists across reboot and package upgrades.
- Backend API: `GET /api/v1/system/bind` (Administrator+Operator; effective env host/port plus enumerated interface addresses), `PUT /api/v1/system/bind` (Administrator only, audited `system.bind.update`, `invalid_parameters` maps to 422).
- Frontend: Administration → Backend Listen Address card (current effective bind, All/Loopback/Specific-interface presets, derived new URL, confirmation warning, terminal recovery hint).
- Terminal recovery: `dasher-admin bind-address [show|set <host>|reset]` writes/removes the same drop-in directly and restarts the backend, the failsafe if the web UI is ever unreachable after a change.
- Verification: `make test` 287 OK, `make lint` clean, `make test-frontend` 36 OK, `make build` OK, `make deb-verify` 11 OK. VM proof on Debian 12: loopback set via API (external port 8000 unreachable, loopback `/health` OK), still loopback-only after reboot (drop-in persisted), specific LAN-IP bind via `dasher-admin bind-address set`, and recovery to `0.0.0.0` via `dasher-admin bind-address reset`. VM-found fixes during verification: the agent health-check window was widened for cold backend starts, and `AF_INET`/`AF_INET6` were added to the agent unit `RestrictAddressFamilies` (without them the agent cannot TCP health-check the backend and always rolled the bind back). Same-version reinstalls need `dpkg -i` or `apt-get install --reinstall` (plain `apt install ./pkg.deb` skips an equal version).
- Whole-branch review fix pass: concurrent bind changes now conflict (409) instead of racing, restart results are verified and rollback health-checks the old bind, CLI set validates locality and audits best-effort, agent timeouts map to 502 with audit, and successful bind audits are labelled `scheduled` (the agent timer completes the outcome). Deferred minors: timer lost if the agent itself dies mid-change (drop-in persists; terminal recovery documented), health port divergence only under manual port drop-ins (packaged defaults agree), and config formatting normalization by the existing renderer.


## Post-MVP - VPS hardening (trusted proxy, backup/restore, watchdog) + remaining live proofs/scope

### Trusted proxy, backup/restore, watchdog, 0.2.0
- Forwarded headers honored only from `DASHER_TRUSTED_PROXY` networks (HTTPS middleware, audit IPs, login rate limiting); packaged nginx/Caddy examples and run-guide proxy section. VM proof: spoofed headers from an untrusted host get 403, trusted loopback login records the forwarded client IP in audit.
- `dasher-admin backup`/`restore`: consistent SQLite backup, WireGuard tree, bind drop-in and sysctl sync semantics, private `0600` archives written via temp+rename, path-validated extraction, DB integrity/schema validation before services are stopped, verified service stop/restart with restart-on-failure, DB ownership restored to `dasher`. Version bumped to `0.2.0` everywhere (pyproject, package builder, frontend, uv.lock, changelog).
- Watchdog: `dasher-watchdog.timer` every 5 minutes checks down interfaces, stale handshakes (real snapshot `handshake_age`), installed-but-inactive Kea/BIND9, and forwarding state; JSONL log plus optional webhook. VM proof: forced down interface produced `interface_down` and `service_inactive` findings.

### Remaining live proofs completed (both VMs)
- Reversed-direction WireGuard traffic: Debian 12 server + Debian 13 client ping gateway and external IP through full-tunnel NAT (HTTP verified); teardown clean.
- Live Kea DHCPv4 subnet create/delete on Debian 13 against the real config and service; live BIND9 zone creation required a fix for initial-zone glue validation (scoped relaxation when the zone file does not yet exist), then zone/record create, `named-checkzone` validity, adoption-token zone delete, and pristine `/etc/bind` restore all passed.
- Browser click-through (Playwright/Chromium against the Debian 12 webapp): login, Interfaces shows `wg0`, Full Tunnel profile creation renders the QR code and client config, Network host-firewall card renders; only console error was the expected pre-login 401 probe.
- Purge lifecycle on Debian 12 current build: backup taken, `DASHER_PURGE_DATA=1` purge removed package/data/config/drop-ins, reinstall from the `.deb` plus `dasher-admin restore` brought back the original admin login. Found and fixed along the way: Python 3.11 tar extraction portability (manual validated extraction), purge leftover `__pycache__` directories, and the CLI venv re-exec prefix check.

### Scope items implemented
- QR code for client profile onboarding (frontend `qrcode`).
- Durable WireGuard rollback: successful interface/peer/profile/delete mutations retain config backups with metadata; list + rollback endpoints and Configuration History rollback UI (no secret contents exposed).
- Minimal host firewall: agent-managed `dasher_host` nftables table (additive rules, base policies accept), list/set API, Network page rules card.
- Sync-agent remainder: all direct `call_agent` calls in async handlers converted to `asyncio.to_thread`.
- Deferred honestly: multi-core failover/multi-server agents, BIND9 split-horizon views, and SQLite FK migrations (no declared FKs exist to enforce without a schema migration).

Final gates at this point: `make test` 335 OK, `make lint` clean, `make test-frontend` 36 OK, `make build` OK, `make deb-verify` 14 OK.

## Post-MVP - Fedora and Rocky Linux (RPM) support

**Implemented and committed (`67a1d91`), with documentation updated across the living docs** (`README.md`, both run guides, `docs/PROJECT_SPEC.md`, `docs/TECHNICAL_DESIGN.md`, `docs/plan.md`, `docs/next-work.md`, this log).

- **Distro detection** (`backend/app/core/distro.py`): family from `/etc/os-release` `ID`/`ID_LIKE`, overridable with `DASHER_DISTRO_FAMILY`. Debian-family defaults unchanged; RHEL-family defaults are BIND at `/etc/named.conf`, zones in `/var/named`, and ISC units `dhcpd.service`/`dhcpd6.service`. Kea paths/units and `named.service` are shared.
- **SELinux** (new on RHEL hosts): BIND file writes run `restorecon` when SELinux is mounted, the RPM `%post` relabels Dasher trees, and the agent unit gained `-/etc/named` and `-/var/named` `ReadWritePaths`.
- **RPM packaging** (`packaging/rpm/dasher-manager.spec`, `scripts/build_rpm.py`, `make rpm`/`rpm-verify`): same payload and systemd units as the `.deb` (units under `/usr/lib/systemd/system`), RHEL dependency names (`iproute`, `procps-ng`, `shadow-utils`, `bind`, `kea-dhcp4`), `useradd` scriptlets mirroring the Debian maintainer scripts, and conditional `python3.11`/`python3.11-pip` on Rocky/RHEL 9 where system `python3` is 3.9. `scripts/build_deb.py` staging was factored into a shared `stage_payload`; `.deb` output is unchanged.
- **Verification:** full suite `make test` 481 OK (444 unit incl. 17 packaging + 19 distro/RPM, 12 integration, 25 security), `ruff` clean, bandit gate clean, coverage 81%. RPM built on a Fedora host and in Fedora 42 / Rocky 9 containers (`make rpm-verify` 36 OK in both images); `dnf install` of the built RPM verified in both containers (account creation, venv + pinned deps, migrations, `dasher-admin`, enabled units). New CI `distro` job runs the distro/packaging tests in Fedora 42 and Rocky 9 containers.
- **Still open (honest limit):** boot persistence and live DHCP/DNS/WireGuard applies on real Fedora/Rocky VMs are not yet verified; tracked in `docs/next-work.md`. The Debian/Ubuntu packages remain the VM-verified path.
