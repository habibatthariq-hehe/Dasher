# Running Dasher Manager on Debian 12 / 13 or Ubuntu Server LTS

Step-by-step guide to install, verify, and run Dasher Manager on a fresh Debian 12 (Bookworm), Debian 13 (Trixie), Ubuntu Server 22.04 LTS (Jammy), Ubuntu Server 24.04 LTS (Noble), or Ubuntu Server 26.04 LTS machine.

> **Ubuntu notes:** Ubuntu Server uses the same `.deb` package and the same `apt`, `systemd`, `adduser` and `python3-venv` tooling as Debian, so every command in this guide applies unchanged. Ubuntu 22.04 ships Python 3.10; install `python3.11` there if you build the frontend/backend from source (the packaged `.deb` bundles its own venv). `ufw` is enabled by default on Ubuntu Server: allow your management port (e.g. `sudo ufw allow 8000/tcp` for the backend, or `443` for the HTTPS proxy) before connecting, and let Dasher's host-firewall rules coexist with `ufw` or manage the firewall in one place.

> **Fedora / Rocky Linux:** use the RPM guide instead: [RUNNING_ON_FEDORA_ROCKY.md](RUNNING_ON_FEDORA_ROCKY.md). The agent detects the distribution family from `/etc/os-release` and applies the matching defaults automatically (BIND at `/etc/named.conf` with zones in `/var/named`, `dhcpd` unit names for ISC DHCP, SELinux `restorecon` on BIND writes). `DASHER_DISTRO_FAMILY=debian|rhel` overrides detection; see the env table in section 13.

> **Safety:** Use a disposable VM for evaluation. The DHCP/DNS adapters write to real config files when you apply changes. This guide points the agent at temporary config copies so nothing on the host is modified.

---

## 1. System prerequisites

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nodejs npm git make curl
# For WireRouter routing features (the .deb declares these as dependencies):
sudo apt install -y wireguard-tools iproute2 nftables procps
```

Check versions:

```bash
python3 --version   # 3.11+ required (Debian 12 = 3.11, Debian 13 = 3.13)
node --version      # 20+ recommended
npm --version       # 10+ recommended
```

Debian 12 ships Node 18, which usually works but is older than recommended. To install Node 20:

```bash
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
node --version
```

---

## 2. Get the code and install dependencies

```bash
git clone <your-repo-url> Dasher
cd Dasher

python3 -m venv .venv
source .venv/bin/activate
make install
```

`make install` installs the backend + dev Python requirements (FastAPI, SQLAlchemy, Alembic, argon2-cffi, ruff, httpx) and runs `npm ci` for the frontend.

---

## 3. Initialize the database

```bash
make migrate
```

This runs `alembic upgrade head` and creates `Dasher.db` in the repo root (tables: users, sessions, service_instances, configuration_backups, operations, audit_logs, settings).

---

## 4. Verify the installation

```bash
make test           # 335 tests: unit + integration + security + packaging
make lint           # ruff check backend tests
make build          # frontend type-check + production build
```

All three must pass. Tests use temporary directories and an isolated agent — they never touch host DHCP or DNS configuration.

---

## 5. Prepare isolated service config copies (so the host stays safe)

Create a sandbox directory and copy/sample the default configs into it:

```bash
mkdir -p /tmp/dasher-lab/zones

cat > /tmp/dasher-lab/kea4.conf <<'EOF'
{ "Dhcp4": { "subnet4": [] } }
EOF

cat > /tmp/dasher-lab/kea6.conf <<'EOF'
{ "Dhcp6": { "subnet6": [] } }
EOF

cat > /tmp/dasher-lab/isc.conf <<'EOF'
# empty legacy config
EOF

cat > /tmp/dasher-lab/named.conf <<'EOF'
// empty named config
EOF
```

---

## 6. Run the three components (three terminals)

All commands assume `cd ~/Dasher` first.

### Terminal 1 — Backend API

```bash
source .venv/bin/activate
export DASHER_DB_PATH=$PWD/Dasher.db
make run-backend
```

Backend binds **`0.0.0.0:8000`** (`DASHER_BIND_HOST`/`DASHER_BIND_PORT`); reachable on **localhost, the machine's local IP, and VPN**. `http://127.0.0.1:8000` still works. **Not only localhost.** Firewall/VPN source restriction is separate. Health check:

```bash
curl http://127.0.0.1:8000/health
# {"status":"ok"}
```

API docs: http://127.0.0.1:8000/docs

### Terminal 2 — Frontend

```bash
make run-frontend
```

UI: `http://localhost:5173` + local IP/VPN; Vite `host`; proxies `/api`. Packaged UI `http://127.0.0.1:8000` + `http://<machine-ip>:8000`.

### Terminal 3 — Privileged agent

For a local test you can run the agent as your own user by matching the backend UID/GID:

```bash
source .venv/bin/activate
export DASHER_AGENT_SOCKET=/tmp/dasher-lab/agent.sock
export DASHER_AGENT_STAGING=/tmp/dasher-lab/staging
export DASHER_AGENT_BACKUPS=/tmp/dasher-lab/backups
export DASHER_AGENT_LOG=/tmp/dasher-lab/agent.log
export DASHER_AGENT_ZONE_DIR=/tmp/dasher-lab/zones
export DASHER_BACKEND_UID=$(id -u)
export DASHER_BACKEND_GID=$(id -g)
export DASHER_AGENT_CONFIGS='{"kea":"/tmp/dasher-lab/kea4.conf","kea6":"/tmp/dasher-lab/kea6.conf","isc":"/tmp/dasher-lab/isc.conf","bind9":"/tmp/dasher-lab/named.conf"}'
python -m backend.app.agent.main
```

The agent listens only on the Unix socket `/tmp/dasher-lab/agent.sock`.

For a real deployment, create the service accounts and run the agent as root:

```bash
sudo useradd -r -s /usr/sbin/nologin dasher 2>/dev/null || true
sudo mkdir -p /run/Dasher-manager /var/lib/Dasher-manager/backups /var/lib/Dasher-manager/operations /var/log/Dasher-manager
sudo chown -R dasher:dasher /var/lib/Dasher-manager /run/Dasher-manager
sudo make run-agent
```

Then point the backend at the default socket (`/run/Dasher-manager/agent.sock`) — no extra env vars needed.

---

## 7. First login

1. Open `http://localhost:5173`, or `http://<machine-ip>:5173` (Vite) / `http://<machine-ip>:8000` (packaged) on LAN/VPN.
2. On first launch you'll see **Initial setup** — create the first administrator account.
   - Username: e.g. `admin`
   - Password: at least 12 characters, containing letters **and** digits (e.g. `AdminPass123`).
3. You'll land on the **Dashboard** with live CPU/memory/disk/network/uptime charts.

Roles: Administrator (full), Operator (service changes), Viewer (read-only). Create more users via **API** `POST /api/v1/auth/users` as admin (no user-management UI yet).

---

## 8. Walkthrough: make a safe DHCP change

1. Go to **DHCP** in the sidebar. Pick **DHCPv4** or **DHCPv6**.
2. In "Add subnet", enter a CIDR, e.g. `10.99.0.0/24` (or `2001:db8:99::/64` for v6).
   - The app auto-calculates network, netmask, usable host count, gateway, and a suggested pool.
3. Optionally set a pool and router/DNS server.
4. Click **Preview change** — review the generated config. No active file is changed yet.
5. Click **Apply configuration**. The agent stages the candidate, validates it, backs up the original, writes the file, and records an operation.
6. Confirm the subnet appears in "Managed subnets" and a new entry appears under **Operations** with state `SUCCEEDED`.
7. (Optional) In **Operations**, select the operation and use "Roll back using this backup" to restore the original config.

Check the sandbox file directly:

```bash
cat /tmp/dasher-lab/kea4.conf
```

---

## 9. Walkthrough: DNS record change

1. Go to **DNS**. With the empty `named.conf`, create a zone file manually:
   ```bash
   cat > /tmp/dasher-lab/zones/example.com.zone <<'EOF'
   $ORIGIN example.com.
   $TTL 3600
   @ IN SOA ns.example.com. hostmaster.example.com. (
     2026010101 ; serial
     604800 ; refresh
     86400 ; retry
     2419200 ; expire
     604800 ; negative cache ttl
   )
   @ 3600 IN NS ns.example.com.
   ns 3600 IN A 192.0.2.1
   EOF
   ```
2. Add a zone declaration to `/tmp/dasher-lab/named.conf`:
   ```
   zone "example.com" { type master; file "/tmp/dasher-lab/zones/example.com.zone"; };
   ```
3. Refresh the DNS page — `example.com` appears in the zone list.
4. Select the zone, choose record type `A`, name `www`, value `192.0.2.10`, click **Preview change**, then **Apply zone**. Serial is bumped automatically.
5. Delete a zone or record: click **Delete**, read the required adoption token shown in the confirmation card, enter it, and confirm. Deletion creates a backup first.

> Note: real `named` must be installed for native `named-checkzone` validation; otherwise the agent falls back to syntax-only checks.

---

## 10. Verify via API (no browser)

```bash
# health
curl http://127.0.0.1:8000/health

# login (cookies + CSRF)
curl -c /tmp/cookies -b /tmp/cookies -X POST \
  'http://127.0.0.1:8000/api/v1/auth/login' \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"AdminPass123"}'

# read CSRF cookie and call a mutating endpoint
CSRF=$(awk '/dasher_csrf/{print $7}' /tmp/cookies)
curl -c /tmp/cookies -b /tmp/cookies -X POST \
  'http://127.0.0.1:8000/api/v1/dhcp/preview' \
  -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' \
  -d '{"subnet":"10.88.0.0/24","family":4}'
```

---

## 11. Changing the backend listen address

The packaged backend binds `0.0.0.0:8000` by default (all interfaces). An Administrator can change this in the webapp under **Administration → Backend Listen Address**: all interfaces, loopback only (`127.0.0.1`, reachable from other machines only through a same-host reverse proxy on HTTPS or an SSH tunnel), or one specific local interface address (for example a LAN or VPN/tunnel IP). Saving validates that the address is assigned to this host, writes a systemd drop-in at `/etc/systemd/system/dasher-backend.service.d/bind.conf`, restarts the backend through the agent, and health-checks the new bind; on failure the previous drop-in is restored automatically. The drop-in persists across reboot and package upgrades.

Terminal equivalent and recovery, if the web UI becomes unreachable after a change:

```bash
sudo dasher-admin bind-address            # show effective listen address
sudo dasher-admin bind-address set <ip>   # write drop-in and restart backend
sudo dasher-admin bind-address reset      # remove drop-in, back to 0.0.0.0 default
```

### Reverse proxy with HTTPS (recommended for any non-LAN exposure)

Put nginx or Caddy in front of a loopback-only backend. Example configs are packaged at `packaging/proxy/nginx-dasher.conf` and `packaging/proxy/Caddyfile`.

The fastest path is the `dasher-admin tls` helper, which writes the backend drop-in and (for self-signed) the certificate and an nginx snippet:

```bash
sudo dasher-admin tls status                       # show current drop-in, certificate and snippet
sudo dasher-admin tls self-signed 192.168.1.10      # cert + HTTPS-only backend behind loopback
sudo dasher-admin tls acme dasher.example.com       # prepare for certbot, then follow the printed steps
sudo dasher-admin tls reset                        # remove the HTTPS drop-in and nginx snippet
```

`self-signed` generates `/etc/dasher-manager/tls/dasher.crt` + `dasher.key` (825 days, SAN set to the host you pass, key mode 0600), writes `/etc/systemd/system/dasher-backend.service.d/https.conf`, and writes `/etc/nginx/snippets/dasher-tls.conf` for inclusion in a `server { listen 443 ssl; ... }` block. Browsers warn until clients trust the certificate; for a publicly trusted certificate use `acme` with certbot.

The equivalent backend environment, if you configure it by hand instead:

```ini
[Service]
Environment=DASHER_BIND_HOST=127.0.0.1
Environment=DASHER_REQUIRE_HTTPS=true
Environment=DASHER_COOKIE_SECURE=true
Environment=DASHER_TRUSTED_PROXY=127.0.0.1
Environment=DASHER_ENABLE_DOCS=false
Environment=DASHER_ENABLE_METRICS=false
```

Set those via a backend drop-in (`sudo systemctl edit dasher-backend`), daemon-reload and restart. `DASHER_TRUSTED_PROXY` lists the proxy IPs/CIDRs whose `X-Forwarded-Proto`/`X-Forwarded-For` headers are honored (used for the HTTPS requirement, login rate limiting, and audit client IPs); it is empty (trust nothing) by default, so a directly reachable backend cannot be spoofed with forwarded headers when bound to loopback. Verify: `curl -k https://<host>/` serves Dasher, `http://` redirects to HTTPS, and `http://<host>:8000` is unreachable from another machine.

### Managing multiple servers

One Dasher console can manage several servers. Each server still runs its own backend + agent; the console reaches a remote server's **local agent** over SSH, so the remote agent keeps its own allowlist and peer checks and nothing extra listens on the network there.

On the console host:

```bash
sudo apt install -y openssh-client socat     # Debian/Ubuntu; RHEL family package is openssh-clients. socat is needed on the *remote* server too
sudo dasher-admin ssh-key-init               # create the backend SSH key
sudo dasher-admin ssh-key-show              # print the public key
ssh-copy-id -i /var/lib/dasher-manager/ssh/id_ed25519.pub <user>@<server>
```

Then sign in as an Administrator, open **Servers**, add the server (host, SSH user, port), probe its host key, and confirm the fingerprint after comparing it on the server (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`). Use **Test** to check reachability, and pick the server in the **Active server** switcher in the sidebar; every DHCP/DNS/WireRouter action then targets that server and is audited as `server:<name>/<action>`.

### Backup and restore

```bash
sudo dasher-admin backup /var/backups/dasher-$(date +%F).tar.gz
sudo dasher-admin restore /var/backups/dasher-<date>.tar.gz --yes
```

Backups use the SQLite backup API for a consistent database and include `/etc/wireguard`, the backend bind drop-in, and the WireRouter sysctl drop-in. The archive is written private (`0600`) because it contains WireGuard private keys: store it only in protected locations. Restore validates the archived database before stopping any service, then stops the backend/agent, restores files, and restarts them. Rehearse a restore on a disposable VM before relying on it.

### Watchdog alerts

`dasher-watchdog.timer` runs the watchdog check every 5 minutes: down interfaces, stale handshakes (default threshold 30 minutes), installed-but-inactive Kea/BIND9 services, and disabled forwarding on routing interfaces. Findings are appended to `/var/log/dasher-manager/watchdog.log` and optionally POSTed to `DASHER_ALERT_WEBHOOK_URL`. Run once manually with `sudo systemctl start dasher-watchdog.service`.

## 12. Troubleshooting

| Symptom | Check |
|---|---|
| UI shows 502 on DHCP/DNS pages | Agent not running or socket path mismatch. Check `DASHER_AGENT_SOCKET` in both processes. |
| `permission denied` in agent log | Backend UID/GID mismatch: set `DASHER_BACKEND_UID`/`DASHER_BACKEND_GID` for the agent = UID of the backend process. |
| Login fails with "Invalid credentials" | Password must be ≥12 chars with letters+digits; check the admin was created. |
| 403 on a change | CSRF token missing — the frontend sends it automatically; for curl, send `X-CSRF-Token` from the `dasher_csrf` cookie. |
| 429 on login | Rate limit (5 attempts / 15 min per IP+user); wait or restart backend to clear. |
| `make build` fails | Node too old; install Node 20+. |
| Tests fail with DB errors | Remove `Dasher.db` and rerun `make migrate`. |

Logs:
- Backend: stdout of terminal 1.
- Agent audit: `/tmp/dasher-lab/agent.log` (JSONL) or configured `DASHER_AGENT_LOG`.

---

## 13. Environment variable reference

| Variable | Default | Purpose |
|---|---|---|
| `DASHER_DB_PATH` | `Dasher.db` | SQLite database location |
| `DASHER_AGENT_SOCKET` | `/run/Dasher-manager/agent.sock` | Agent Unix socket |
| `DASHER_BACKEND_UID` / `_GID` | `dasher` user/group | Allowed caller identity for agent |
| `DASHER_AGENT_CONFIGS` | built-in defaults | JSON map of config keys to file paths |
| `DASHER_AGENT_ZONE_DIR` | `/etc/bind/zones` (RHEL family: `/var/named`) | BIND9 zone file directory |
| `DASHER_DISTRO_FAMILY` | auto-detected from `/etc/os-release` | Force `debian` or `rhel` defaults (Fedora/Rocky use `/etc/named.conf`, `/var/named`, `dhcpd` units) |
| `DASHER_AGENT_STAGING` | `/var/lib/Dasher-manager/operations` | Staged candidates |
| `DASHER_AGENT_BACKUPS` | `/var/lib/Dasher-manager/backups` | Backups + transaction records |
| `DASHER_AGENT_LOG` | `/var/log/Dasher-manager/agent.log` | Agent audit log |
| `DASHER_COOKIE_SECURE` | false | Secure cookie flag (set true behind HTTPS) |
| `DASHER_REQUIRE_HTTPS` | false | Reject non-HTTPS requests |
| `DASHER_TRUSTED_PROXY` | (none) | Comma-separated proxy IPs/CIDRs whose forwarded headers are trusted |
| `DASHER_ENABLE_DOCS` | true | Serve `/docs` and `/openapi.json` (set false when publicly proxied) |
| `DASHER_ENABLE_METRICS` | true | Serve `/metrics` (set false or use `DASHER_METRICS_TOKEN` when publicly proxied) |
| `DASHER_WATCHDOG_HANDSHAKE_MINUTES` | 30 | Watchdog stale-handshake threshold in minutes |
| `DASHER_ALERT_WEBHOOK_URL` | (none) | Optional watchdog findings webhook (http/https POST) |
| `DASHER_WATCHDOG_LOG` | `/var/log/dasher-manager/watchdog.log` | Watchdog findings log |
| `DASHER_FRONTEND_DIR` | bundled `frontend/` (or `frontend/dist` in dev) | Directory with the compiled UI served by the backend |

---

## 14. What is not production-ready yet

- M12 Debian packaging is implemented and repeatedly installed/upgraded/reboot-verified on Debian 12/13 VMs; remove/purge lifecycle on the current build should be re-verified before production use. The Fedora/Rocky RPM (same payload and units) is built and `dnf`-installed in Fedora 42 and Rocky 9 containers; boot plus live DHCP/DNS applies on real Fedora/Rocky VMs are still pending (see [RUNNING_ON_FEDORA_ROCKY.md](RUNNING_ON_FEDORA_ROCKY.md) and `docs/next-work.md`).
- Backend binds `0.0.0.0:8000` (plain HTTP) by default. For any exposure beyond a trusted LAN/VPN, set the listen address to loopback or a VPN interface (Administration → Backend Listen Address, or `dasher-admin bind-address set <ip>`), put an HTTPS reverse proxy in front, and set `DASHER_TRUSTED_PROXY` to the proxy addresses so forwarded headers are honored only from them. The backend port must not be reachable directly from untrusted networks. See the reverse-proxy subsection in section 11.
- No multi-server support; single-server only. WireRouter multi-core failover is status-only.
- Run on a disposable machine until you've validated the adapter workflows you intend to use, and supervise the first live DHCP/DNS/WireGuard applies on a new target.
