# Dasher Manager

A web-based administration platform for Linux network services. Dasher Manager gives administrators one interface to inspect a server, manage DHCP and DNS configuration safely, and keep an audit trail, without replacing the native services themselves.

- **Target platform:** Debian 12 (Bookworm) / 13 (Trixie), Ubuntu Server 22.04 / 24.04 / 26.04 LTS, Fedora 41+, and Rocky Linux 9 / 10, x86_64
- **Distribution:** native `.deb` package (Debian/Ubuntu) and `.rpm` package (Fedora/Rocky Linux)
- **Architecture:** unprivileged FastAPI backend + restricted root agent per host; one console can manage several servers
- **License:** MIT

## How this project is built

Dasher Manager is developed with **AI coding agents** under human direction. An agent writes the code, tests and documentation; a human sets the requirements, reviews every change, and decides what ships. Each change is verified the same way a human-written one would be: the full test suite, lint, a security scan, a production build, and where the change touches packaging or privileged operations, a real install on Debian and Ubuntu virtual machines (Fedora and Rocky Linux packaging is verified with container installs; see the status notes below).

This is stated plainly because it matters to anyone evaluating or extending the project:

- Treat the code with normal scrutiny. Read the diff, run the tests, and check the security-sensitive paths (agent allowlist, privilege boundary, auth) yourself.
- The safety model is enforced by the architecture, not by trust in the author: unprivileged backend, allowlisted agent, peer-credential checks, preview/validate/backup/apply/verify/rollback.
- Verification is recorded, not assumed. See [SECURITY_SCAN.md](docs/SECURITY_SCAN.md) for the latest static analysis and dependency audit, and the VM verification notes in the docs below.

## What it does

| Area | Capabilities |
|---|---|
| **Dashboard** | Hostname/OS/kernel, live CPU, memory, disk, network and uptime, service health, recent activity |
| **System & Network** | Service status (systemd), per-core CPU, interfaces, routes, resolvers, filesystems, host firewall rules (agent-managed nftables table) |
| **DHCP** | Kea DHCPv4 **and** DHCPv6 subnets/pools/options/reservations, prefix delegation, subnet edit/delete, dry-run previews and paginated leases; ISC DHCP legacy v4 preview/apply (v6 read-only) with EOL warning |
| **DNS** | BIND9 forward/reverse zones and A/AAAA/CNAME/MX/TXT/NS/PTR records with serial management; create, edit and delete zones (delete behind an adoption token) |
| **WireRouter** | Single-server WireGuard router profile: interfaces and peers CRUD plus **start/stop, boot persistence (`wg-quick@`), opt-in forwarding/NAT with server-side forward isolation, managed routes, full/split tunnel client profiles (one-time download with QR code, Admin + Operator), durable rollback from retained config backups, and Private DNS settings with BIND9 forwarders**, all applied through the root agent with validate/backup/apply/verify/rollback and no server private keys in API output. Snapshot unions live kernel state with on-disk `/etc/wireguard` configs so stopped interfaces stay visible and editable. Multi-core failover remains status-only. Requires `wireguard-tools`, `iproute2`, `nftables`, and `procps` on the host (package `Depends`). See `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md` |
| **Multi-server** | Server inventory, SSH transport to each remote server's local agent with pinned host keys, per-server circuit breaker and periodic health pings, and a server switcher. Actions route to the selected server and are audited per server. The remote agent keeps its own allowlist and peer checks; nothing extra listens on the network there |
| **Backups** | `dasher-admin backup` with off-host copy (local directory or rsync/scp), retention and `backup-verify` restore rehearsal; packaged `dasher-backup.timer` for nightly runs |
| **HTTPS** | `dasher-admin tls` (guide, self-signed, ACME/certbot prep, status, reset) plus packaged nginx/Caddy examples and trusted-proxy handling |
| **Safety** | Preview → validate → backup → apply → verify → rollback, with a persisted transaction state machine |
| **Security** | Argon2id passwords, cookie sessions + CSRF, rate limiting, RBAC, audit log, constant-time token comparison, optional HTTPS enforcement |
| **Agent** | Root service behind a Unix socket with `SO_PEERCRED` checks, operation allowlist, size/time limits |

Native service configuration files remain authoritative. The database is **not** a source of truth for DHCP/DNS config, and adapters preserve settings they do not manage (including Kea config comments). UI sessions are HttpOnly cookies; scoped API tokens are available for automation via `/api/v1/auth/tokens`.

## Architecture at a glance

```
Browser (HTTPS)
    → React + TypeScript frontend (no OS command access)
        → FastAPI backend (unprivileged `dasher` user), /api/v1 REST
            → SQLite database (users, sessions, audit, operations, servers)
            → Local agent: Unix socket /run/dasher-manager/agent.sock
            → Remote servers: SSH → socat → that server's local agent socket
                → Dasher Agent (root, allowlisted operations, peer-credential checks)
                    → Kea / ISC DHCP, BIND9, systemd adapters
```

The backend never runs as root and has no arbitrary shell API. Every privileged operation goes through the agent's narrow, audited interface. The console reaches a remote server only through SSH to that server's local agent, so the same allowlist and peer checks apply unchanged.

## Repository layout

```
backend/          FastAPI app: api/v1, core, models, schemas, security, services, agent/
frontend/         React + TypeScript + Vite + Tailwind + TanStack Query
frontend/e2e/     Playwright smoke tests (run against a real backend)
tests/            unit/, integration/, security/, fixtures/
docs/             design, run guides, security scan, backlogs
migrations/       Alembic schema migrations (under backend/)
packaging/        Debian and RPM packaging, systemd units, config assets
scripts/          dasher-admin and packaging automation
shared/           cross-component contracts
Makefile          developer commands
```

## Getting started

### Prerequisites

- Python 3.11+ (3.11 / 3.13 are the supported Debian and Ubuntu targets; Rocky Linux 9 ships 3.9 as `python3`, so install `python3.11` there)
- Node.js 20+, npm 10+
- Optional: `kea-dhcp4`/`kea-dhcp6`, `dhcpd`, `named` + `named-checkzone` when testing against real services (tests use temp files and don't need them installed)
- For multi-server management: `openssh-client` (RHEL family: `openssh-clients`) on the console and `socat` on each managed server (both are documented in the run guides)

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

The agent listens on `/run/dasher-manager/agent.sock` (override with `DASHER_AGENT_SOCKET`). On first launch the UI shows the initial administrator setup page. When installed from the `.deb`, the backend also serves the compiled UI at `http://127.0.0.1:8000` + machine IP/VPN `http://<machine-ip>:8000` (bound `0.0.0.0`; `DASHER_BIND_HOST`/`DASHER_BIND_PORT`); the frontend dev server is only needed for local development.

Configuration is read from environment variables where useful, for example `DASHER_DB_PATH`, `DASHER_AGENT_CONFIGS` (JSON map of config keys to paths), `DASHER_AGENT_ZONE_DIR`, `DASHER_COOKIE_SECURE`, `DASHER_REQUIRE_HTTPS`. See `backend/app/core/config.py` and `backend/app/agent/core/config.py`.

## Using the application

1. **Sign in / bootstrap**: on first access the web UI prompts you to create the first administrator, then log in. Roles: Administrator, Operator, Viewer. With terminal access to the server you can also manage accounts directly (useful when a password is forgotten, since the login page prints this hint): `sudo dasher-admin create-user <username> --role Administrator`, `sudo dasher-admin reset-password <username>` (revokes that user's existing sessions), `sudo dasher-admin list-users`, `sudo dasher-admin set-role <username> <role>`. The same CLI manages the backend listen address (`sudo dasher-admin bind-address`, `... bind-address set <ip>`, `... bind-address reset`) as a terminal recovery path for the webapp setting below. In a source checkout, run `python scripts/dasher_admin.py <command>` (the DB path comes from `DASHER_DB_PATH`).
2. **Dashboard**: live resource charts and service state; the data comes from `/proc`, `/sys`, `iproute2` and systemd.
3. **DHCP**: view detected backend, list subnets, calculate a subnet (network, netmask, gateway, suggested pool), preview a change, then apply it. Reservations and leases are available. Both Kea families are supported.
4. **DNS**: list zones and records, preview a record change (serial is bumped automatically), then apply. Reverse zones can be derived from a network.
5. **Operations**: review recorded transaction states (including rollbacks); roll back by backup ID when needed.
6. **WireRouter**: create a WireGuard interface with routing enabled and Start on boot, set the server endpoint and client DNS under Full Tunnel, then create a client profile (full or split tunnel) and download its `.conf` once. Forwarding, NAT, managed routes, and BIND9 forwarders (Private DNS page) are applied by the agent and survive reboot via `wg-quick@` hooks. Multi-core failover stays status-only.
7. **Login History** (Administrator + Operator): authentication sessions with created/expires timestamps and revocation.
8. **Servers** (Administrator only): add other servers, probe and confirm their SSH host keys, test the connection, and see per-server health (reachable, probing, or unreachable with a failure count). Pick the active server in the sidebar switcher; every DHCP/DNS/WireRouter action then targets it and is audited as `server:<name>/<action>`. Set up the key once with `sudo dasher-admin ssh-key-init` then `sudo dasher-admin ssh-key-show` (see [RUNNING_ON_DEBIAN.md](docs/RUNNING_ON_DEBIAN.md#managing-multiple-servers)).
9. **Administration** (Administrator only): manage users, sessions and scoped API tokens, change your password, inspect paginated audit logs, edit non-secret settings, and change the backend listen address (all interfaces, loopback only or a specific interface IP; applies immediately through the agent and persists across reboot via a systemd drop-in). HTTPS setup is guided from a terminal: `sudo dasher-admin tls guide`.

A typical safe change flow is: `POST /api/v1/dhcp/preview` → review the diff/candidate → `POST /api/v1/dhcp/apply` with the returned `candidate_id`. The same pattern applies to DNS via `/dns/zones/{zone}/records` and `/dns/apply`.

## Quality checks

```bash
make test              # all 481 tests (unit + integration + security + packaging)
make test-unit
make test-integration
make test-security
make test-frontend     # Vitest: 49 tests (CSRF, safe rendering, UI behaviour)
make test-e2e          # Playwright smoke test against a real backend
make coverage          # backend coverage (CI fails below 78%, baseline 80%)
make lint              # ruff
make build             # frontend type-check + production build
make deb               # build the Debian package (dist-deb/)
make deb-verify        # packaging tests (17)
make rpm               # build the Fedora/Rocky RPM (dist-rpm/)
make rpm-verify        # distro + RPM packaging tests (36)
```

Tests run in temporary directories with an isolated agent; they never modify host DHCP/DNS configuration. CI runs the Python suites under coverage, a bandit security gate (with a triaged baseline, see [SECURITY_SCAN.md](docs/SECURITY_SCAN.md)), the frontend build and Vitest, the Playwright e2e job on Python 3.13 and Node 20, and a distro job that runs the distro/packaging tests inside Fedora 42 and Rocky 9 containers.

## Documentation & status

- [Running on Debian 12/13 or Ubuntu Server LTS (step-by-step)](docs/RUNNING_ON_DEBIAN.md)
- [Running on Fedora or Rocky Linux (RPM, SELinux, firewalld notes)](docs/RUNNING_ON_FEDORA_ROCKY.md)
- [Security scan and triage](docs/SECURITY_SCAN.md)
- [Next work backlog](docs/next-work.md)
- [Frontend design system](frontend/DESIGN.md): antislop design direction, palette, typography, component standards
- [Frontend design (MikroTik-inspired NOC)](docs/FRONTEND-DESIGN.md): layout model, color system, components, dashboard spec
- [WireRouter UI/UX specification](frontend/WireRouter-Design.md): WireGuard core routers, tunnels, peers, topology, routing, full tunnel, private DNS, multi-core failover
- [Project specification](docs/PROJECT_SPEC.md)
- [Technical design](docs/TECHNICAL_DESIGN.md)
- [Architecture diagram](docs/ARCHITECTURE.md)
- [Remaining work plan](docs/REMAINING_WORK_PLAN.md)
- [Progress log](docs/progress.md)

Milestones M1–M12 are implemented and verified. Current state:

- **Verified on real VMs:** Debian 12 and 13, and Ubuntu 26.04 LTS (install, upgrade, services, HTTP, `dasher-admin tls`); the WireRouter single-VPS routing profile (forwarding/NAT, boot persistence, managed routes, full/split client profiles, Private DNS forwarders); and one server registered in another console over SSH, with a real `system.ping` answered by the remote agent. Multi-server details in [RUNNING_ON_DEBIAN.md](docs/RUNNING_ON_DEBIAN.md#managing-multiple-servers).
- **Fedora/Rocky Linux:** the RPM builds and installs with `dnf` in Fedora 42 and Rocky 9 containers (service account, venv, database migrations and `dasher-admin` verified there). Boot plus live DHCP/DNS applies on real Fedora/Rocky VMs are still pending; see [RUNNING_ON_FEDORA_ROCKY.md](docs/RUNNING_ON_FEDORA_ROCKY.md) and [next-work.md](docs/next-work.md).
- **Automated:** 481 backend tests (444 unit including 17 packaging tests and 19 distro/RPM tests, 12 integration, 25 security), 49 frontend tests, a Playwright e2e smoke suite, a coverage gate, and a bandit security gate, all in CI.
- **Known limits:** multi-core failover is status-only; arm64 is not built or verified yet; OIDC/LDAP and 2FA are not implemented. See [docs/next-work.md](docs/next-work.md).

Build the package with `make deb` on Debian, or install with `apt install ./dasher-manager_0.2.0_amd64.deb` so dependencies resolve (see [packaging/README.md](packaging/README.md)). On Fedora or Rocky Linux, build with `make rpm` and install with `dnf install ./dist-rpm/rpmbuild/RPMS/x86_64/dasher-manager-0.2.0-1.*.x86_64.rpm`.
