# Dasher Manager

A web-based administration platform for Linux network services. Dasher Manager gives administrators one interface to inspect a server, manage DHCP and DNS configuration safely, and keep an audit trail — without replacing the native services themselves.

- **Target platform:** Debian 12 (Bookworm) / 13 (Trixie) and Ubuntu Server 22.04 / 24.04 / 26.04 LTS, x86_64
- **Distribution:** native `.deb` package
- **Architecture:** single server, unprivileged FastAPI backend + restricted root agent
- **License:** MIT

## What it does

| Area | Capabilities |
|---|---|
| **Dashboard** | Hostname/OS/kernel, live CPU, memory, disk, network and uptime, recent activity |
| **System & Network** | Service status (systemd), interfaces, routes, resolvers, resource charts, host firewall rules (agent-managed nftables table) |
| **DHCP** | Kea DHCPv4 **and** DHCPv6 subnets/pools/options/reservations, prefix delegation, subnet edit/delete, dry-run previews and paginated leases; ISC DHCP legacy v4 preview/apply (v6 read-only) with EOL warning |
| **DNS** | BIND9 forward/reverse zones and A/AAAA/CNAME/MX/TXT/NS/PTR records with serial management |
| **WireRouter** | Single-server WireGuard router profile: interfaces and peers CRUD plus **start/stop, boot persistence (`wg-quick@`), opt-in forwarding/NAT with server-side forward isolation, managed routes, full/split tunnel client profiles (one-time download with QR code, Admin + Operator), durable rollback from retained config backups, and Private DNS settings with BIND9 forwarders**, all applied through the root agent with validate/backup/apply/verify/rollback and no server private keys in API output. Snapshot unions live kernel state with on-disk `/etc/wireguard` configs so stopped interfaces stay visible and editable. Multi-core failover remains status-only (single-server architecture). Requires `wireguard-tools`, `iproute2`, `nftables`, and `procps` on the host (package `Depends`). See `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md` |
| **Safety** | Preview → validate → backup → apply → verify → rollback, with a persisted transaction state machine |
| **Security** | Argon2id passwords, cookie sessions + CSRF, rate limiting, RBAC, HTTPS option, full audit log |
| **Agent** | Root service behind a Unix socket with `SO_PEERCRED` checks, operation allowlist, size/time limits |

Native service configuration files remain authoritative. The database is **not** a source of truth for DHCP/DNS config, and adapters preserve settings they do not manage. UI sessions are HttpOnly cookies; scoped API tokens are available for automation via `/api/v1/auth/tokens`.

## Architecture at a glance

```
Browser (HTTPS)
    → React + TypeScript frontend (no OS command access)
        → FastAPI backend (unprivileged `dasher` user), /api/v1 REST
            → SQLite database (users, sessions, audit, operations)
            → Unix socket /run/Dasher-manager/agent.sock
                → Dasher Agent (root, allowlisted operations, peer-credential checks)
                    → Kea / ISC DHCP, BIND9, systemd adapters
```

The backend never runs as root and has no arbitrary shell API. Every privileged operation goes through the agent's narrow, audited interface.

## Repository layout

```
backend/          FastAPI app: api/v1, core, models, schemas, security, services, agent/
frontend/         React + TypeScript + Vite + Tailwind + TanStack Query + Recharts
tests/            unit/, integration/, security/, fixtures/
docs/             PROJECT_SPEC.md, TECHNICAL_DESIGN.md, ARCHITECTURE.md
migrations/       Alembic schema migrations (under backend/)
packaging/        Debian, systemd, config assets (M12)
scripts/          automation utilities
shared/           cross-component contracts
Makefile          developer commands
```

## Getting started

### Prerequisites

- Python 3.11+ (3.11 / 3.13 are the supported Debian and Ubuntu targets)
- Node.js 20+, npm 10+
- Optional: `kea-dhcp4`/`kea-dhcp6`, `dhcpd`, `named` + `named-checkzone` when testing against real services (tests use temp files and don't need them installed)

### Install and run

```bash
make install        # pip install backend requirements + npm ci
make migrate        # apply Alembic migrations (creates Dasher.db)
make run-backend    # http://127.0.0.1:8000 + local IP/VPN (DASHER_BIND_HOST=0.0.0.0, DASHER_BIND_PORT)
make run-frontend   # http://localhost:5173 + local IP/VPN (vite --host); proxies /api to backend
```

For privileged operations, start the agent separately **as root** (or run with a backend UID/GID that matches your test user):

```bash
sudo make run-agent
```

The agent listens on `/run/Dasher-manager/agent.sock` (override with `DASHER_AGENT_SOCKET`). On first launch the UI shows the initial administrator setup page. When installed from the `.deb`, the backend also serves the compiled UI at `http://127.0.0.1:8000` + machine IP/VPN `http://<machine-ip>:8000` (bound `0.0.0.0`; `DASHER_BIND_HOST`/`DASHER_BIND_PORT`); the frontend dev server is only needed for local development.

Configuration is read from environment variables where useful — for example `DASHER_DB_PATH`, `DASHER_AGENT_CONFIGS` (JSON map of config keys to paths), `DASHER_AGENT_ZONE_DIR`, `DASHER_COOKIE_SECURE`, `DASHER_REQUIRE_HTTPS`. See `backend/app/core/config.py` and `backend/app/agent/core/config.py`.

## Using the application

1. **Sign in / bootstrap** — on first access the web UI prompts you to create the first administrator, then log in. Roles: Administrator, Operator, Viewer. With terminal access to the server you can also manage accounts directly (useful when a password is forgotten, since the login page prints this hint): `sudo dasher-admin create-user <username> --role Administrator`, `sudo dasher-admin reset-password <username>` (revokes that user's existing sessions), `sudo dasher-admin list-users`, `sudo dasher-admin set-role <username> <role>`. The same CLI manages the backend listen address (`sudo dasher-admin bind-address`, `... bind-address set <ip>`, `... bind-address reset`) as a terminal recovery path for the webapp setting below. In a source checkout, run `python scripts/dasher_admin.py <command>` (the DB path comes from `DASHER_DB_PATH`).
2. **Dashboard** — live resource charts and service state; the data comes from `/proc`, `/sys`, `iproute2` and systemd.
3. **DHCP** — view detected backend, list subnets, calculate a subnet (network, netmask, gateway, suggested pool), preview a change, then apply it. Reservations and leases are available. Both Kea families are supported.
4. **DNS** — list zones and records, preview a record change (serial is bumped automatically), then apply. Reverse zones can be derived from a network.
5. **Operations** — review recorded transaction states (including rollbacks); roll back by backup ID when needed.
6. **WireRouter** — create a WireGuard interface with routing enabled and Start on boot, set the server endpoint and client DNS under Full Tunnel, then create a client profile (full or split tunnel) and download its `.conf` once. Forwarding, NAT, managed routes, and BIND9 forwarders (Private DNS page) are applied by the agent and survive reboot via `wg-quick@` hooks. Multi-core failover stays status-only.
7. **Login History** (Administrator + Operator) — authentication sessions with created/expires timestamps and revocation.
8. **Administration** (Administrator only) — manage users, sessions and scoped API tokens, change your password, inspect paginated audit logs, edit non-secret settings, and change the backend listen address (all interfaces, loopback only, or a specific interface IP; applies immediately through the agent and persists across reboot via a systemd drop-in).

A typical safe change flow is: `POST /api/v1/dhcp/preview` → review the diff/candidate → `POST /api/v1/dhcp/apply` with the returned `candidate_id`. The same pattern applies to DNS via `/dns/zones/{zone}/records` and `/dns/apply`.

## Quality checks

```bash
make test              # all 335 tests (unit + integration + security + packaging)
make test-unit
make test-integration
make test-security
make test-frontend     # Vitest: CSRF header and safe rendering (36)
make lint              # ruff
make build             # frontend type-check + production build
make deb               # build the Debian package (dist-deb/)
make deb-verify        # packaging tests
```

Tests run in temporary directories with an isolated agent; they never modify host DHCP/DNS configuration. CI runs the same checks on Python 3.11/3.13 and Node 20.

## Documentation & status

- [Running on Debian 12/13 or Ubuntu Server LTS (step-by-step)](docs/RUNNING_ON_DEBIAN.md)
- [Frontend design system](frontend/DESIGN.md) — antislop design direction, palette, typography, component standards
- [Frontend design (MikroTik-inspired NOC)](docs/FRONTEND-DESIGN.md) — layout model, color system, components, dashboard spec
- [WireRouter UI/UX specification](frontend/WireRouter-Design.md) — WireGuard core routers, tunnels, peers, topology, routing, full tunnel, private DNS, multi-core failover
- [Project specification](docs/PROJECT_SPEC.md)
- [Technical design](docs/TECHNICAL_DESIGN.md)
- [Architecture diagram](docs/ARCHITECTURE.md)
- [Remaining work plan](docs/REMAINING_WORK_PLAN.md)
- [Progress log](docs/progress.md)

Milestones M1–M12 are implemented and verified. The WireRouter single-VPS routing profile is implemented and VM-verified (forwarding/NAT, boot persistence, managed routes, full/split client profiles, Private DNS forwarders; see `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md` and `docs/superpowers/plans/2026-12-09-wirerouter-vps-profile.md`). Multi-core failover remains status-only. Build the package with `make deb` on Debian, or install with `apt install ./dasher-manager_0.2.0_amd64.deb` so package dependencies resolve (see [packaging/README.md](packaging/README.md)).
