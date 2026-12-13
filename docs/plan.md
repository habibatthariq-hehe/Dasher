# Dasher Manager — Build Plan

## 1. Project Overview
- **Name:** Dasher Manager
- **Type:** Open-source Linux server administration platform (web-based)
- **Status:** v1.0 implemented (M1–M12 complete); original design baseline
- **Target OS:** Debian 12 (Bookworm) / 13 (Trixie), Ubuntu Server LTS, Fedora 41+, Rocky Linux 9/10, x86_64
- **Distribution:** Native `.deb` (Debian/Ubuntu) and `.rpm` (Fedora/Rocky Linux) packages + systemd units
- **Primary Goal:** Centralize Linux server infra management via a web UI while keeping native service behavior intact.

## 2. High-Level Architecture
```
Administrator (browser)
  → React + TS Frontend (HTTPS, no OS commands)
    → FastAPI Backend (unprivileged "Dasher user")
      → SQLite DB (Dasher.db)
      → Service adapters (Kea DHCP, ISC DHCP, BIND9 DNS, systemd)
      → Unix Domain Socket: /run/Dasher-manager/agent.sock
        → Dasher Agent (root, restricted IPC + operation allowlist)
```
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, Recharts.
- **Backend:** FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite.
- **Dasher Agent:** Privileged root service via Unix Domain Socket, restricted IPC, allowlisted operations only.
- **Service adapters** detect/configure/validate/apply/rollback DHCP, BIND9, systemd.

## 3. Technology Stack
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, Recharts
- **Backend:** Python 3, FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite
- **IPC:** Unix Domain Socket `/run/Dasher-manager/agent.sock`
- **Database:** SQLite (`Dasher.db`)
- **Packaging:** Debian native package, systemd units

## 4. Source Directory Structure
```
Dasher-manager/
├── frontend/
│   └── src/ (components, layouts, pages, hooks, services, types, utils, App.tsx, main.tsx, package.json)
├── backend/
│   └── app/
│       ├── api/v1/
│       ├── core/
│       ├── models/
│       ├── schemas/
│       ├── services/
│       ├── repositories/
│       ├── security/
│       └── main.py
├── agent/
│   ├── core/
│   ├── ipc/
│   ├── operations/
│   ├── adapters/
│   │   ├── dhcp/kea.py
│   │   ├── adapters/isc.py
│   │   ├── dns/bind9.py
│   │   └── systemd/
│   ├── validators/
│   └── main.py
├── shared/
│   ├── contracts/
│   └── schemas/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   └── fixtures/
├── packaging/
│   ├── debian/
│   ├── systemd/
│   └── config/
├── docs/
│   ├── PROJECT_SPEC.md
│   └── TECHNICAL_DESIGN.md
├── scripts/
├── README.md
├── LICENSE
└── .gitignore
```

## 5. File & Directory Layout
```
/usr/lib/Dasher-manager/
├── backend/
├── agent/
├── frontend/
/etc/Dasher-manager/
└── /var/lib/Dasher-manager/
    ├── Dasher.db
    ├── backups/
    └── operations/
/var/log/Dasher-manager/
    ├── application.log
    └── agent.log
/run/Dasher-manager/
    ├── agent.sock
    └── backend.pid
```

## 6. Service Adapters (docs/TECHNICAL_DESIGN.md §4)
Conceptual `ServiceAdapter` contract with methods: `detect`, `get_status`, `get_config`, `validate(candidate)`, `apply(candidate)`, `rollback(backup_id)`. Each adapter must expose supported features, installed version, config locations, service identifiers, validation capabilities, reload/restart, error info.

| Adapter | Role | Notes |
|---|---|---|
| Kea DHCP | Primary (new deployments) | MVP features: detection, subnet/pool mgmt, reservations, leases, validation, backup, rollback |
| ISC DHCP | Legacy compatibility (EOL) | Must show persistent warning & migration to Kea |
| BIND9 DNS | DNS zone management | Forward, reverse, A/AAAA, CNAME, MX, TXT, NS, PTR |
| systemd | Service units | `Dasher-backend.service`, `Dasher-agent.service` |

Adapter contract (abstract class `ServiceAdapter`): `detect`, `get_status`, `get_config`, `validate(candidate)`, `apply(candidate)`, `rollback(backup_id)`. Each adapter must also provide:
- Supported features.
- Installed version.
- Configuration locations.
- Service identifiers.
- Validation capabilities.
- Reload or restart capabilities.
- Error information.

## 5. DHCP Architecture
- Backend Detection: detect Kea vs ISC.
- Kea MVP features: DHCPv4 server detection, subnet, pool, reservations, leases, DNS, validation, backup, rollback.
- ISC DHCP: legacy, EOL, must show persistent warning, migration guidance.
- Kea and ISC must not compete for same interface/DHCP service without explicit validated config.

## 6. DNS Architecture — BIND9
- Zone management: forward, reverse, metadata, serial number.
- Record management: A, AAAA, CNAME, MX, TXT, NS, PTR.
- Validation, zone creation, records, apply, reload.
- Safety rules: validate names/records, prevent duplicates, safe increment, preserve unsupported directives.

## 7. WireRouter Architecture (WireGuard)
- Core routers: inventory with state (online/offline), role (primary/secondary/member), endpoint type (public IPv4, NAT VPS, IPv6, private), provider, location, capabilities.
- Interfaces: WireGuard interface list with listen port, address, MTU, peer count, public key status (never expose private key), RX/TX counters.
- Tunnels: tunnel state (active/inactive/pending), local interface, remote endpoint, peers, RX/TX, last handshake.
- Peers: public key, endpoint, allowed IPs, persistent keepalive, state (connected/disconnected), RX/TX, routes.
- Routing: route table with destination, gateway, interface, core, metric, state (active/inactive/backup), primary flag.
- Topology: hub & spoke, full mesh, custom; nodes and links with connection health; zoom and pan; accessible table alternative.
- Full Tunnel: disabled / split tunnel / full tunnel modes; IPv4/IPv6 settings; gateway selection; Active-Standby HA; kill-switch policy; client DNS policy; client profile export.
- Private DNS: DNS server list, primary/secondary, internal zones, DNS records, forwarders, split-horizon, client DNS policy, DNS diagnostics, health monitoring. Recommended default: Hybrid DNS.
- Multi-Core & Failover: core membership, primary/secondary roles, core health, inter-core connectivity, failover policy, route preference, recovery policy, failover event history.
- Configuration History & Audit Log: revision list, configuration diff, operator, timestamp, apply result, rollback action, audit events. Secrets always redacted.
- Critical configuration workflow: Edit → Validate → Preview → Backup → Apply → Verify → Confirm or Rollback. Reusable UI components for validation results, preview, diff, apply progress, verification results, commit-confirm countdown, rollback confirmation.
- Backend API: read-only snapshot plus WireGuard-native CRUD (interfaces + peers) and the **single-VPS routing profile implemented and VM-verified**: boot persistence (`wg-quick@`), start/stop, opt-in forwarding/NAT with server-side forward isolation, managed routes, full/split tunnel client profiles (one-time download), Private DNS settings with BIND9 forwarders (Admin+Operator; safe apply + backup + rollback; server private keys never leave the agent; `wirerouter.*` audit/history; `POST`/`PATCH`/`PUT`/`DELETE /wirerouter/interfaces|peers`, `POST /wirerouter/client-profiles`, `GET/PATCH /wirerouter/settings`): `docs/superpowers/specs/2026-12-05-wirerouter-crud-design.md`, `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md`, `docs/superpowers/plans/2026-12-09-wirerouter-vps-profile.md`. Multi-core failover remains status-only (single-server architecture).

## 7. Configuration Transaction Engine
```
CREATED → VALIDATING → PREVIEW_READY → BACKUP_CREATED → APPLYING → VERIFYING
        → SUCCEEDED
        → ROLLING_BACK → ROLLED_BACK → RECOVERY_REQUIRED
```
- Backup before modify; temp files; preserve ownership/permissions; apply controlled; verify health; restore backup on failure; record final state.
- Dry-run: generate candidate, validate, preview, avoid modifying active config, avoid restart/reload, avoid creating persistent changes outside temp workspace.

## 8. Dasher Agent Design
- **Process Separation:**
  - Backend: user `dasher`, group `dasher`, unprivileged.
  - Agent: user `root`, group `root`, restricted privileges, explicit operation policy.
- **IPC:** Unix Domain Socket `/run/Dasher-manager/agent.sock`.
- Requirements: socket perms restricted to backend identity; strict message schema; operation allowlist; request validation; timeouts; structured error responses; no arbitrary executable paths or shell fragments.
- Example request: `{"operation": "dns.validate", "request_id": "uuid", "parameters": {...}}`.

## 9. REST API Design
API prefix: `/api/v1/`
- Auth: POST `/auth/login`, POST `/auth/logout`, GET `/auth/me`.
- Dashboard: `/system/overview`, `/system/resources`, `/system/uptime`, `/system/services`.
- Network: `/network/interfaces`, `/network/routes`, `/network/resolvers`.
- DHCP: `/dhcp/backend`, `/dhcp/status`, subnets, leases, reservations, validate, apply.
- DNS: `/dns/zones`, `/dns/records/{id}`, validate, apply.
- Operations: `/operations`, `/operations/{id}/rollback`.
- Security: Pydantic validation, authorization, idempotency, unique op IDs, pagination, no sensitive data, no arbitrary filesystem paths.

## 10. Database (SQLite)
Tables:
- `users` (id UUID, username, password_hash, role, is_active, created_at)
- `sessions` (id UUID, user_id, token_hash, expires_at, created_at)
- `service_instances` (id, service_type, implementation, version, detected, status, last_detected_at)
- `configuration_backups` (id, service_instance_id, operation_id, backup_location, checksum, created_at)
- `operations` (id, user_id, operation_type, service_type, status, started_at, completed_at, error_summary)
- `audit_logs` (id, user_id, action, resource, result, created_at)
- `settings` (key, value JSON, updated_at) — no plaintext secrets

## 11. Frontend Design
Main navigation:
- Dashboard, System (overview, services, logs), Network (interfaces, routes, resolver), DHCP (overview, subnets, pools, reservations, leases), DNS (overview, zones, records), Operations (pending, history, backups), Administration (users, settings, audit logs).
- WireRouter (Administrator + Operator): Overview/Dashboard, Core Routers, Interfaces, Tunnels & Peers, Routing, Topology, Full Tunnel, Private DNS, Multi-Core & Failover, Configuration History.
- Login History (Administrator + Operator): authentication session list with revocation.
- Principles: responsive, consistent nav, clear status indicators, confirmation for destructive ops, visible validation errors, config diff preview, accessible forms, read-only vs modifying distinction.

## 12. Security Architecture
- **Authentication:** Argon2id, secure server-side sessions, HttpOnly cookies, Secure cookie flag (HTTPS), SameSite, CSRF, login rate limiting, session revocation.
- **Authorization:** Backend-enforced RBAC.
- **Network Exposure:** Backend binds localhost; agent socket local only; admin requires HTTPS; no public exposure.
- **Filesystem Security:** Root-owned config remains root-owned; agent controls approved modifications; backup dir not user-accessible; symlink/path traversal checks; file permissions/ownership preserved; config writes via controlled temp files.
- **Audit Security:** Audit logs record privileged ops; avoid storing passwords/keys; protect against unauthorized modification; record rollback attempts/outcomes.

## 13. Systemd Services
Proposed units:
- `Dasher-backend.service` (unprivileged Dasher user, dedicated working dir, limited filesystem, no sudo).
- `Dasher-agent.service` (root, narrow IPC, explicit policy, systemd hardening where compatible).

Both must support predictable startup, shutdown, failure reporting.

## 14. Debian Package Design
- Package name: `Dasher-manager`
- Contains: application binaries, Python environment, compiled frontend assets, systemd service units, default application config, dedicated service accounts, install/upgrade/remove scripts.
- Install: create service accounts, create dirs, set ownership/permissions, init DB, install service definitions, initialize default config, provide initial admin setup.
- Upgrade: preserve admin settings, preserve DB and backups, run database migrations safely, avoid overwriting unmanaged service configs.
- Remove: stop app services, remove binaries on request, preserve admin data by default, provide separate explicit purge process.

## 15. Testing Strategy
- **Unit:** input validation, config parsing, service adapters, authorization, transaction engine, DB models.
- **Integration:** Kea config validation, ISC validation, BIND9 zone validation, systemd detection, agent communication, backup/restore.
- **Security:** unauthorized API access, privilege escalation, command injection, path traversal, symlink attacks, CSRF/XSS, invalid agent requests, session expiration.
- **Failure:** invalid candidate configs, service restart failure, missing binaries, permission errors, disk write failures, interrupted transactions, backup restoration failures.
- All integration tests in disposable VMs or isolated test environments rather than modifying production.

## 16. Development Milestones
| Milestone | Technical Deliverable | Status |
|---|---|---|
| M1 | Repository and development environment | Done |
| M2 | Backend foundation | Done |
| M3 | Frontend foundation | Done |
| M4 | Authentication and RBAC | Done |
| M5 | Dasher Agent and IPC | Done |
| M6 | System monitoring | Done |
| M7 | Kea adapter (DHCPv4 + DHCPv6, auto calculation) | Done |
| M8 | ISC legacy adapter (v4 + read-only v6) | Done |
| M9 | BIND9 adapter (zones, records, serials) | Done |
| M10 | Transaction engine (state machine, rollback, persistence) | Done |
| M11 | Integration and security tests (94 tests) | Done |
| M12 | Debian packaging | Done |

**Progress note:** M1–M12 are implemented and verified, plus post-MVP hardening, the WireRouter single-VPS routing profile, the `dasher-admin` terminal CLI, and webapp-controlled backend listen addressing. `make test` runs 287 tests (plus 36 Vitest frontend tests via `make test-frontend`), `make lint` is clean, `make build` and `make deb` succeed. See [progress.md](progress.md) for the full change log and [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md) for remaining work.

## 17. Architectural Constraints (repeated)
1. No direct root execution from FastAPI.
2. No arbitrary shell execution API.
3. Native service configuration remains authoritative.
4. Service adapters must preserve unsupported configuration.
5. Configuration validation is mandatory before application.
6. Backup is mandatory before modifying managed files.
7. Destructive operations require explicit authorization.
8. Frontend visibility does not replace backend authorization.
9. DHCP implementations must not create conflicting listeners.
10. All privileged operations must be auditable.

## 18. Future Architecture Extensions
- nftables firewall manager.
- NAT and port forwarding.
- WireGuard manager.
- VLAN management.
- Multi-server agent architecture.
- Network topology visualization.
- Prometheus integration.
- Notification system.
- Plugin SDK.

## 19. Non-blocking technical debt

These do not prevent release but should be addressed when convenient. None break tests, lint, or builds.

| Item | Impact | Suggested fix |
|---|---|---|
| ~~Vite bundle ~633 KB (Recharts)~~ | ~~Slow initial load on modest servers~~ | Implemented: Dashboard is lazy-loaded and Recharts is a separate chunk |
| Recharts 2.x deprecated upstream | No upstream bugfixes | Evaluate Recharts 3 migration or a lighter chart library |
| `datetime.utcnow()` deprecation warnings | Python 3.12+ warnings, future removal | Switch to timezone-aware `datetime.now(timezone.utc)` consistently in models, security, transaction metadata |
| ~~No frontend test runner~~ | ~~XSS/CSRF regressions in UI undetected~~ | Implemented: Vitest + Testing Library cover CSRF headers and safe rendering (`make test-frontend`) |
| ~~Bearer-token opt-in still present~~ | ~~Token could leak via XSS if misused~~ | Implemented: cookie-only sessions; scoped automation tokens via `/auth/tokens` |
| `ResourceWarning: unclosed database` in tests | Test noise, possible connection leak | Ensure all test DB sessions are explicitly closed in `tearDown` |
| Pytest declared but unused (`requirements-dev.txt`, `pyproject.toml`) | Confusing tooling | Either migrate tests to pytest or remove the unused config/dependency |
| CJS Vite config warning | Deprecation notice in builds | Rename `vite.config.ts` to `vite.config.mts` (ESM) |
| `backend/app/core/main.py` and `backend/app/schemas/subnet.py` legacy comments remain in some places | Minor cleanup | Remove/consolidate dead placeholders |

## 20. Future planning & feature improvement roadmap

Updated after M1–M12, UI-to-API wiring, and the DNS deletion workflow. Details also tracked in [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md).

### Phase A — Finish the deliverable
1. **M12 Debian packaging**: implemented; further work: verify install/upgrade/remove/purge in disposable Debian 12/13 VMs. **Fedora/Rocky RPM packaging**: implemented (same payload and units, distro-aware agent defaults); further work: VM boot and live-apply verification on Fedora/Rocky (container installs verified; see `docs/next-work.md`).
2. **Technical debt cleanup** — work through the §19 table, starting with bundle splitting and timezone-aware datetimes.

### Phase B — Improve the operator experience
3. **Structured diff previews — implemented** — preview endpoints return unified diffs; DHCP, DNS and Operations highlight exact changes with a full-candidate toggle.
4. **Adoption workflow for destructive DNS operations** — implemented zone/record deletion behind an explicit adoption-token confirmation workflow.
5. **Health verification after apply** — probe service state / resolve a test record after configuration changes instead of only reloading.
6. **Pagination and filtering** for leases, audit logs, and operations on large datasets.

### Phase C — Deepen service support
7. **Kea DHCPv6 prefix delegation** and advanced options beyond basic subnet/pool management.
8. **ISC DHCPv6 controlled editing** (currently read-only by spec).
9. **Version-aware native validation** — detect installed Kea/BIND versions and adapt validation commands; parser fallback when binaries are absent.
10. **Multi-file transactions** — ordered plans spanning several files (e.g. zone file + `named.conf`) with recovery; explicit dry-run flag; crash-recovery scan on agent startup.

### Phase D — Security & observability
11. **Frontend security tests — implemented** (Vitest + Testing Library) for XSS/CSRF handling.
12. **HttpOnly-cookie-only auth mode** with scoped API tokens for automation.
13. **Structured audit events** to journald/syslog with rotation.
14. **Optional Prometheus metrics endpoint** for the monitoring data already collected.

### Phase E — Platform extensions (from the project spec's future list)
15. nftables firewall manager, NAT/port forwarding, WireGuard manager, VLAN management.
16. Multi-server agent architecture, network topology visualization, notification system, plugin SDK.

Each future item must preserve the established boundaries: no direct root execution from FastAPI, no arbitrary shell API, native configuration authoritative, adapter-level preservation of unmanaged settings, backend-enforced RBAC, and full audit logging. Definition of done: unit + integration + security tests pass (`make test`), `make lint` and `make build` clean, docs updated.

**End of Build Plan** — v1.2, updated from docs/ARCHITECTURE.md, docs/TECHNICAL_DESIGN.md, docs/PROJECT_SPEC.md and the implemented state of milestones M1–M12, UI-to-API wiring, and the DNS deletion workflow.
