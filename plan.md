# Dasher Manager — Build Plan

## 1. Project Overview
- **Name:** Dasher Manager
- **Type:** Open-source Linux server administration platform (web-based)
- **Status:** Draft v1.0, pre-development
- **Target OS:** Debian 12 (Bookworm) / 13 (Trixie), x86_64
- **Distribution:** Native `.deb` package + systemd units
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

## 6. Service Adapters (TECHNICAL_DESIGN.md §4)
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
| Milestone | Technical Deliverable |
|---|---|
| M1 | Repository and development environment |
| M2 | Backend foundation |
| M3 | Frontend foundation |
| M4 | Authentication and RBAC |
| M5 | Dasher Agent and IPC |
| M6 | System monitoring |
| M7 | Kea adapter |
| M8 | ISC legacy adapter |
| M9 | BIND9 adapter |
| M10 | Transaction engine |
| M11 | Integration and security tests |
| M12 | Debian packaging |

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

**End of Build Plan** — generated from ARCHITECTURE.md (v1.0), TECHNICAL_DESIGN.md (v1.0), PROJECT_SPEC.md (v1.0).
