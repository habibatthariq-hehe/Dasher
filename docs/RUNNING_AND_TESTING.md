# Running and Testing Dasher Manager

This guide covers how to install dependencies, run the backend, frontend, and agent locally, and execute the full test and lint suites.

## Prerequisites

- **Python 3.11+** (3.11 and 3.13 are the supported targets)
- **Node.js 20+** and **npm 10+**
- **Optional native services** (only needed when testing against real host daemons): `kea-dhcp4`, `kea-dhcp6`, `isc-dhcp-server` (`dhcpd`), and `bind9` (`named`, `named-checkzone`). Automated tests use temporary files and do not require these services.

## 1. Installation & Database Setup

Create a virtual environment (if `.venv` does not already exist), install backend and frontend dependencies, and run database migrations:

```bash
python3 -m venv .venv
source .venv/bin/activate
make install
make migrate
```

- `make install` installs `backend/requirements.txt` and `backend/requirements-dev.txt`, and runs `npm ci` inside `frontend/`.
- `make migrate` runs `alembic upgrade head` inside `backend/` and initializes `Dasher.db`.

## 2. Running the Project

Dasher Manager has three components:

| Component | Command | Default Address / Socket |
|---|---|---|
| **Backend API** | `make run-backend` | `http://127.0.0.1:8000` + local IP/VPN; bind `DASHER_BIND_HOST` (default `0.0.0.0`) `DASHER_BIND_PORT` |
| **Frontend (Vite dev server)** | `make run-frontend` | `http://localhost:5173` + local IP/VPN (`--host`); proxies `/api` to `:8000` |
| **Privileged Agent** | `make run-agent` | `/run/Dasher-manager/agent.sock` |

### Option A: Isolated Local Development (Recommended, No Root Required)

To run all three components as your current user without touching system `/etc/kea`, `/etc/dhcp`, or `/etc/bind` files, use an isolated directory under `/tmp/dasher-lab`:

1. **Prepare isolated config files:**

```bash
mkdir -p /tmp/dasher-lab/zones /tmp/dasher-lab/staging /tmp/dasher-lab/backups
printf '{ "Dhcp4": { "subnet4": [] } }\n' > /tmp/dasher-lab/kea4.conf
printf '{ "Dhcp6": { "subnet6": [] } }\n' > /tmp/dasher-lab/kea6.conf
printf '# empty legacy config\n' > /tmp/dasher-lab/isc.conf
printf '// empty named config\n' > /tmp/dasher-lab/named.conf
```

2. **Terminal 1 — Start the agent:**

```bash
export DASHER_AGENT_SOCKET=/tmp/dasher-lab/agent.sock
export DASHER_AGENT_STAGING=/tmp/dasher-lab/staging
export DASHER_AGENT_BACKUPS=/tmp/dasher-lab/backups
export DASHER_AGENT_LOG=/tmp/dasher-lab/agent.log
export DASHER_AGENT_ZONE_DIR=/tmp/dasher-lab/zones
export DASHER_BACKEND_UID=$(id -u)
export DASHER_BACKEND_GID=$(id -g)
export DASHER_AGENT_CONFIGS='{"kea":"/tmp/dasher-lab/kea4.conf","kea6":"/tmp/dasher-lab/kea6.conf","isc":"/tmp/dasher-lab/isc.conf","bind9":"/tmp/dasher-lab/named.conf"}'
make run-agent
```

3. **Terminal 2 — Start the backend:**

```bash
export DASHER_DB_PATH="$PWD/Dasher.db"
export DASHER_AGENT_SOCKET=/tmp/dasher-lab/agent.sock
make run-backend
```

4. **Terminal 3 — Start the frontend:**

```bash
make run-frontend
```

### Option B: Running the Agent as Root (Host Services)

When managing real host services via `/run/Dasher-manager/agent.sock`, run the agent with root privileges:

```bash
make run-backend
make run-frontend
sudo make run-agent
```

### Useful Endpoints

- **Web UI (dev):** `http://localhost:5173` + local IP/VPN; `http://127.0.0.1:5173`. **Packaged:** `http://<machine-ip>:8000`.
- **API Docs (Swagger):** `http://127.0.0.1:8000/docs`; `DASHER_ENABLE_DOCS`.
- **Health Check:** `http://127.0.0.1:8000/health` (returns `{"status":"ok"}`)
- **Prometheus Metrics:** `http://127.0.0.1:8000/metrics`; `DASHER_ENABLE_METRICS`, `DASHER_METRICS_TOKEN`.

### Key Environment Variables

- `DASHER_DB_PATH` — Path to SQLite database (default: `Dasher.db`).
- `DASHER_AGENT_SOCKET` — Unix domain socket path shared by backend and agent (default: `/run/Dasher-manager/agent.sock`).
- `DASHER_AGENT_CONFIGS` — JSON map of service config keys (`kea`, `kea6`, `isc`, `isc6`, `bind9`) to file paths.
- `DASHER_AGENT_ZONE_DIR` — Directory for BIND9 zone files (default: `/etc/bind/zones`).
- `DASHER_BACKEND_UID` / `DASHER_BACKEND_GID` — Allowed peer credentials (`SO_PEERCRED`) for the agent socket.
- `DASHER_COOKIE_SECURE` / `DASHER_REQUIRE_HTTPS` — Set to `true` in HTTPS deployments (default: `false`).
- `DASHER_FRONTEND_DIR` — Override directory for serving built static frontend assets from the backend.

### Initial Admin Setup

On first launch (`GET /api/v1/auth/status` returns `{"bootstrap_required": true}`), opening `http://127.0.0.1:5173` displays the initial administrator setup form. Passwords must be at least 12 characters and include both letters and digits.

You can also bootstrap via the API:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/bootstrap \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"AdminPass123"}'
```

## 3. Testing & Quality Checks

All automated tests run in isolated temporary directories and never modify host DHCP or DNS files.

### Backend Tests

```bash
make test              # Run all backend tests (unit + integration + security)
make test-unit         # Run unit tests only (tests/unit/)
make test-integration  # Run integration tests only (tests/integration/)
make test-security     # Run security & auth tests only (tests/security/)
make deb-verify        # Run packaging tests (tests.unit.test_packaging)
```

To run a single test file or test case directly:

```bash
.venv/bin/python -m unittest tests/unit/test_smoke.py -v
```

### Frontend Tests & Type Checking

```bash
make test-frontend               # Run Vitest suite (frontend/src/**/*.test.ts(x))
cd frontend && npm run typecheck # Run TypeScript type check (tsc --noEmit)
cd frontend && npm run test:watch # Run Vitest in watch mode
```

### Linting & Production Build

```bash
make lint   # Run ruff check on backend/ and tests/
make build  # Type-check and build frontend production bundle (frontend/dist/)
make deb    # Build frontend and create .deb package in dist-deb/
make rpm    # Build frontend and create the Fedora/Rocky .rpm in dist-rpm/
make rpm-verify  # Distro detection + RPM packaging tests (36)
```
