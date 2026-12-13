# Dasher Manager — Project Plan & Roadmap

**Document status:** living plan — updated after milestones M1–M12 were implemented and verified, and after the WireRouter frontend module was added.
**Reference specs:** [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md), [docs/TECHNICAL_DESIGN.md](docs/TECHNICAL_DESIGN.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [progress.md](progress.md).

## 1. Current state

Milestones M1–M12 are complete and verified:

| Milestone | Delivered |
|---|---|
| M1 | Repository/dev environment, Makefile, CI, tests scaffolding |
| M2 | FastAPI backend, ORM models, Alembic migrations, `/api/v1` |
| M3 | React + TypeScript UI: auth, dashboard, system and network pages |
| M4 | Argon2id auth, cookie sessions + CSRF, rate limiting, RBAC, audit |
| M5 | Root agent over Unix socket with peer credentials, allowlist, IPC client |
| M6 | Real system/network monitoring from `/proc`, `/sys`, `ip`, `systemctl` |
| M7 | Kea DHCPv4 + DHCPv6 adapters, API, auto subnet calculation, preview/apply |
| M8 | ISC DHCP legacy adapter (v4 + read-only v6), EOL warning, text preservation |
| M9 | BIND9 zones and records, serial management, native validators, preview/apply |
| M10 | Transaction state machine with persistence, auto-rollback, locking, fsync |
| M11 | 94 tests: unit, integration, security, failure paths, packaging, fixtures, CI targets |
| M12 | Debian package metadata, maintainer scripts, systemd units, `make deb`, packaging tests |

Additional work: UI-to-API wiring (DHCP/DNS/Operations pages) and an adoption-token deletion workflow.

**Frontend (post-MVP):** WireRouter module (10 pages under `/wirerouter/*`), Login History page (`/sessions`), System Health dashboard card, antislop design system applied across all pages, `frontend/DESIGN.md` created.

**Verification baseline:** `make test` (335 passing), `make test-frontend` (36 Vitest tests), `make lint` (clean), `make build` (frontend builds with split chart bundle), `make deb` (package tree staging; `.deb` built on Debian), `make deb-verify` (14 packaging tests), Alembic upgrade/downgrade verified. The `.deb` was installed and reboot-verified on Debian 12 and 13 VMs; WireRouter datapath and real client traffic were verified in both directions between the VMs (including reboot persistence), Kea subnet create/delete and BIND9 zone/record create/delete were applied live on Debian 13, a browser click-through (Playwright/Chromium) covered login, Interfaces, Full Tunnel QR profile creation, and Network pages, and purge -> reinstall -> restore was proven on Debian 12.

## 2. Guiding principles (unchanged)

1. Native service configuration remains authoritative; the DB is not a source of truth.
2. Adapters preserve unsupported/unmanaged configuration exactly.
3. Every change follows preview → validate → backup → apply → verify → rollback.
4. All privileged work goes through the allowlisted agent with peer-credential checks.
5. Backend-enforced RBAC and audit logging for every administrative operation.
6. No arbitrary shell execution; fixed executables, argument arrays, timeouts.

## 3. M12: Debian packaging (implemented)

**Goal:** a native `.deb` that installs cleanly on Debian 12/13 without touching existing DHCP/DNS config.

1. **Package metadata** — `DEBIAN/control`, maintainer scripts (`postinst`, `prerm`, `postrm`), service accounts, directories, permissions, DB initialization and migrations.
2. **Systemd units** — `dasher-backend.service` (unprivileged, localhost). `dasher-agent.service` (root, hardened, socket permissions).
3. **Installed layout** — `/usr/lib/Dasher-manager`, `/etc/Dasher-manager`, `/var/lib/Dasher-manager`, `/var/log/Dasher-manager`, `/run/Dasher-manager`.
4. **Lifecycle safety** — preserve settings, DB and backups on upgrade; run migrations; explicit purge path; never overwrite unmanaged service configs.
5. **Build & verify** — add `make deb`; install/upgrade/remove/purge tested in disposable Debian 12 and 13 VMs.

**Acceptance:** clean install, upgrade, remove and purge work on both supported Debian releases without modifying existing DHCP/DNS configuration.

**Status:** install, remove, default purge and `DASHER_PURGE_DATA=1` purge verified on both Debian 12 and 13; services, health, API smoke tests and packaged UI serving verified on both. The package installs Python dependencies in a bundled venv and serves the compiled UI at port 8000.

## 4. Further improvements (post-MVP backlog)

These are enhancements beyond the current MVP commitment, ordered by suggested priority.

### P1 — Complete the operator workflow
- **Real diff preview — implemented.** DHCP and BIND9 preview endpoints return a structured `diff` (typed lines, line numbers, added/removed counts, truncation flag) next to the full `preview`. The DHCP, DNS and Operations pages render it with `DiffBlock`, with a toggle back to the full candidate. Staged operation records retain the diff for later inspection.

### P1 — Security hardening
- **XSS/CSRF frontend tests — implemented.** Vitest + Testing Library (`make test-frontend`) verify that mutating requests send the `X-CSRF-Token` header from the cookie, that read-only requests do not, and that API data containing HTML is rendered as inert text.
- **HttpOnly-cookie-only mode — implemented.** Session tokens are cookie-only; scoped automation tokens are issued through `/auth/tokens` and rejected after revocation.
- **Secret storage audit — implemented.** Settings keys containing password/secret/token/key fragments are rejected by the schema.

### P2 — Service adapter depth
- **Kea DHCPv6 prefix delegation — implemented.** `pd-pools` can be provisioned for DHCPv6 subnets.
- **ISC DHCPv6 controlled editing** remains read-only by spec.
- **BIND9 zone/record deletion** is implemented behind the adoption-token workflow.
- **Version-aware native validation — implemented.** Kea and BIND validators report detected versions and adapt legacy command flags; syntax checks remain as fallback.
- **Service health verification — implemented.** Apply results include systemd health state for Kea and BIND9.

### P2 — Transaction engine
- **Multi-file transaction plans — implemented.** `config.apply.plan` applies ordered steps and rolls back earlier files on failure.
- **Dry-run mode — implemented.** `dry_run` on apply endpoints validates and previews without changing managed files.
- **Crash recovery scan — implemented.** Agent startup marks interrupted operations as `RECOVERY_REQUIRED` and audits the recovery.

### P2 — Reliability & observability
- **Pagination and filtering — implemented.** Leases, operations and audit logs accept `limit`/`offset`; audit logs filter by action.
- **Structured JSON audit events — implemented.** Optional `DASHER_AUDIT_FILE` export with rotation alongside the database audit trail.
- **Prometheus endpoint — implemented.** `/metrics` exposes CPU, load, memory, swap and disk gauges.

### P3 — Platform extensions (from the spec's future list)
- nftables firewall manager, NAT/port forwarding, VLAN management.
- Network topology visualization, notification system, plugin SDK.
- Multi-server agent architecture **implemented**: server inventory (SQLite), SSH transport to each remote agent with pinned host keys, per-request server routing, per-server circuit breaker and periodic health pings, server switcher and Servers page. VM-verified end-to-end (a real `system.ping` answered by a remote agent over SSH).
- WireRouter backend API — read-only slice **implemented** (`9243ee6`: `wirerouter.snapshot` + 13 `GET /wirerouter/*`; frontend no longer stubs). **Basic WireGuard-native CRUD** (Approach A: interfaces + peers, real persisted + applied safely, Admin+Operator read+write, no secrets, `wirerouter.*` history, safe rollback, 422/404/409/502) **implemented** (merged `master`, `4e02809`): `docs/superpowers/specs/2026-12-05-wirerouter-crud-design.md`, `docs/superpowers/plans/2026-12-05-wirerouter-crud.md`. Single-VPS routing profile **implemented and VM-verified** (2026-12-09): boot persistence, forwarding/NAT, managed routes, full/split client profiles, Private DNS + BIND9 forwarders (`docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md`). Multi-core failover remains future work (the multi-server foundation it needed is now implemented; inter-core probing and route preference switching remain).
- Each extension must preserve the agent boundary and adapter model established in v1.0.

## 5. Suggested execution order

```
M12 (packaging)
   → P1 operator UI + diff preview
   → P1 security tests + cookie-only mode
   → P2 adapter depth + transaction multi-file
   → P2 observability
   → P3 platform extensions
```

Rationale: ship a distributable package first, then close the gap between the mature API and the UI, then deepen adapters and reliability before adding new service families.

## 6. Definition of done for each future item

- Implemented behind the agent/RBAC model with audit logging.
- Covered by unit tests plus integration tests in isolated environments.
- `make test`, `make lint`, `make build`, `make deb` all pass.
- Documentation (README / design docs) updated alongside the change.
- No unmanaged service configuration overwritten.


## Current hardening status (post-MVP; `make test` 481, `ruff`, `make test-frontend` 49, `make test-e2e`, `make build`, `make deb-verify` 17, `make rpm-verify` 36, real Debian 12/13 and Ubuntu 26.04 LTS VM e2e including reboot persistence and browser click-through; Fedora 42 / Rocky 9 RPM build and container installs verified, VM boot/live applies pending; see `docs/next-work.md` for the current backlog)

### Implemented since last update
- `services/main.py` `bearer`. `monitoring.is_default`. `token_type=cookie`. `utcnow`. `ResourceWarning`. 
- **read-RBAC** WireRouter Admin+Operator. 
- **`asyncio.to_thread`** `_agent_call` + `wirerouter`. 
- **#3 partial**: `DASHER_ENABLE_DOCS`, `DASHER_ENABLE_METRICS`, `DASHER_METRICS_TOKEN`. 
- **bind** `DASHER_BIND_HOST=0.0.0.0`, `DASHER_BIND_PORT`. `dpkg-reconfigure` canceled. 
- **systemd `ExecStart` fix** no `${:-}`; `Environment`. 
- **real Debian 13 `.deb` + systemd + WireGuard e2e** on `192.168.122.52`. 
- **DHCP suggested-pool fix** (await precedence, 4 endpoints) + regression tests; **agent `RuntimeDirectory`** reboot fix.
- **`dasher-admin` CLI**: create/reset/list/set-role users (reset revokes sessions), login-page forgot-password hint, direct first-run bootstrap redirect.
- **Backend listen-address control**: Administration presets (all/loopback/specific interface), agent drop-in write + delayed restart + health-checked rollback, reboot persistence, `dasher-admin bind-address` terminal recovery. VM-proven including reboot.
- **Dependencies**: `react-router-dom` 7.18.7 (Dependabot advisories resolved, `npm audit` clean); `.deb` Depends now includes `procps`, `iproute2`, `nftables`, `wireguard-tools`.
- **Trusted-proxy handling**: forwarded headers honored only from `DASHER_TRUSTED_PROXY` networks (HTTPS middleware, audit IPs, login rate limiting), packaged nginx/Caddy examples, watchdog timer alerting with optional webhook.
- **Browser/QR/live proofs**: Playwright click-through, QR client onboarding, durable WireGuard rollback from retained backups, minimal host-firewall management, sync-agent remainder converted to `asyncio.to_thread`, and BIND9 initial-zone glue validation fix, all VM-verified in both directions.
- `docs/progress.md`. 
- **Fedora/Rocky Linux support**: native RPM packaging (same payload and systemd units as the `.deb`), agent distro detection from `/etc/os-release` (RHEL defaults: `/etc/named.conf`, `/var/named` zones, `dhcpd` ISC units), SELinux `restorecon` handling, conditional `python3.11` on Rocky/RHEL 9, distro container CI job (Fedora 42, Rocky 9). Container install-verified; real-VM boot/live-apply verification remains open in `docs/next-work.md`.

### Remaining
1. **Done** Off-host backup destination and scheduled backup rehearsal (backup/restore and purge -> reinstall -> restore proven on the Debian 12 VM; `dasher-admin backup --copy-to`/`--keep`/`backup-verify` plus the packaged `dasher-backup.timer`).
2. **Done** Per-environment HTTPS deployment using the packaged proxy examples and `DASHER_TRUSTED_PROXY` (code support implemented; `dasher-admin tls` guide/self-signed/acme; certificate issuance remains operator/domain-specific).
3. Cloud/provider firewall rules and VPN setup guidance per deployment (host firewall rules are now manageable in Dasher; provider security groups are outside the app).
4. Supervised first live apply on each new target host as operational practice (Kea/BIND9/WireGuard packet traffic proven on lab VMs in both directions, including browser click-through).
5. WireRouter multi-core failover (single-VPS profile implemented and VM-verified: boot persistence, forwarding/NAT, kill-switch forward isolation, managed routes, full/split client profiles with QR, durable rollback, Private DNS+BIND9 forwarders; spec `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md`). **Multi-server agents are now implemented** (server inventory, SSH transport with pinned host keys, per-server circuit breaker and health pings). Remaining: inter-core probing and route preference switching. Also deferred: BIND9 split-horizon views. **SQLite foreign-key migrations are done** (migration `0004`, `0005` for servers).
6. **Done** SQLite foreign keys + operations hardening (migration `0004`; operations FKs cascade, audit logs set null).
7. **Done** Secrets rotation: no `vmtest` accounts exist on the VMs; the shared sudo password was rotated on Debian 12/13 and Ubuntu 26.04 (2026-12-11). The metrics token rotates with the backend environment if enabled.
