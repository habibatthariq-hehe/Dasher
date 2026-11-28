# Dasher Manager — Project Plan & Roadmap

**Document status:** living plan — updated after milestones M1–M12 were implemented and verified.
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

**Verification baseline:** `make test` (105 passing), `make test-frontend` (8 Vitest tests), `make lint` (clean), `make build` (frontend builds), `make deb` (package tree staging), `make deb-verify` (6 packaging tests), Alembic upgrade/downgrade verified. The `.deb` was also installed on a Debian 13 VM and preview-tested against real Kea, ISC and BIND9 services.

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

**Status:** install and same-version reinstall verified on Debian 13 with Kea/ISC/BIND9 installed; preview operations validated with native parsers. Remove/purge and Debian 12 remain to be verified.

## 4. Further improvements (post-MVP backlog)

These are enhancements beyond the current MVP commitment, ordered by suggested priority.

### P1 — Complete the operator workflow
- **Real diff preview — implemented.** DHCP and BIND9 preview endpoints return a structured `diff` (typed lines, line numbers, added/removed counts, truncation flag) next to the full `preview`. The DHCP, DNS and Operations pages render it with `DiffBlock`, with a toggle back to the full candidate. Staged operation records retain the diff for later inspection.

### P1 — Security hardening
- **XSS/CSRF frontend tests — implemented.** Vitest + Testing Library (`make test-frontend`) verify that mutating requests send the `X-CSRF-Token` header from the cookie, that read-only requests do not, and that API data containing HTML is rendered as inert text.
- **HttpOnly-cookie-only mode.** Remove the opt-in Bearer token path once the UI is fully cookie-based; keep bearer only for automation with explicit scoping.
- **Secret storage audit.** Ensure settings can never persist plaintext secrets; add schema-level guards and tests.

### P2 — Service adapter depth
- **Kea DHCPv6 prefix delegation** and advanced options beyond basic subnet/pool management.
- **ISC DHCPv6 controlled editing** (currently read-only by spec).
- **BIND9 zone deletion and record deletion** — currently return 501 pending an explicit adoption workflow; design that workflow.
- **Native validator fallback.** Detect Kea/BIND versions and adapt validation commands; add parser-based fallback when native binaries are absent.
- **Service health verification** after apply (query service state / resolve a test record) instead of only reloading.

### P2 — Transaction engine
- **Multi-file transaction plans** for changes spanning several files (e.g., zone file + `named.conf`), with ordered recovery.
- **Dry-run mode** that guarantees no persistent changes outside the staging workspace (already true in practice; make it an explicit API flag).
- **Crash recovery scan** at agent startup to find transactions left in `APPLYING`/`VERIFYING` and move them to `RECOVERY_REQUIRED`.

### P2 — Reliability & observability
- **Pagination and filtering** on leases, audit logs, and operations for large datasets.
- **Structured JSON audit events** shipped to syslog/journald, with log rotation.
- **Prometheus endpoint** (optional future extension in the spec) exposing monitoring metrics.

### P3 — Platform extensions (from the spec's future list)
- nftables firewall manager, NAT/port forwarding, WireGuard manager, VLAN management.
- Multi-server agent architecture, network topology visualization, notification system, plugin SDK.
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
