# VPS Hardening: Trusted Proxy, Backup/Restore, Watchdog Alerting

**Status:** Approved scope (owner: "do the recommended step"), implementing 2026-12-10.
Builds on the WireRouter VPS profile and backend listen-address control.

## Step 1: Trusted-proxy handling

- New setting `DASHER_TRUSTED_PROXY`: comma-separated IPs/CIDRs parsed at startup into networks. Empty (default) means forwarded headers are never trusted.
- Shared helpers in `backend/app/core/proxy.py`: `parse_trusted_proxies`, `is_trusted_proxy(peer, nets)`, `effective_client_ip(headers, peer, nets)` (walk `X-Forwarded-For` right-to-left skipping trusted hops; first untrusted address wins; fall back to peer), `effective_scheme(headers, peer, nets, url_scheme)`.
- `backend/app/main.py` HTTPS middleware uses `effective_scheme`: a spoofed `X-Forwarded-Proto` from an untrusted peer no longer satisfies `DASHER_REQUIRE_HTTPS`.
- `record_audit` (audit IP) and router `_client_ip` (login rate limiting) use `effective_client_ip`.
- Packaged examples: `packaging/proxy/nginx-dasher.conf` and `packaging/proxy/Caddyfile`; RUNNING_ON_DEBIAN gains a reverse-proxy section stating the loopback-bind requirement. Docs/metrics remain opt-out via existing env vars (documented in the proxy section).

## Step 2: Backup / restore and release version 0.2.0

- `dasher-admin backup <file>` (terminal, root): consistent SQLite backup via the `sqlite3` backup API, plus `/etc/wireguard` (`DASHER_WIREGUARD_DIR`), the backend bind drop-in, the sysctl drop-in, and the generated nft ruleset file, packed into a `.tar.gz` with a `manifest.json` (created-by version, timestamps, included paths). Paths are configurable via the same env overrides used elsewhere (`DASHER_DB_PATH`, `DASHER_WIREGUARD_DIR`, `DASHER_SYSTEMD_DIR`) for tests.
- `dasher-admin restore <file> [--yes]`: validates archive member paths (no absolute/traversal escapes), stops `dasher-backend` and `dasher-agent`, restores files preserving modes, restores the database, restarts both services. Without `--yes` it prompts for confirmation.
- Version bump `0.1.0 -> 0.2.0` in `pyproject.toml`, `scripts/build_deb.py`, `frontend/package.json` (+ lockfile via npm), and a new changelog entry in `packaging/debian/changelog`. Git tag `v0.2.0` after push.

## Step 3: Watchdog alerting + third-host traffic proof

- New agent module `backend/app/agent/watchdog.py` runnable as `python -m backend.app.agent.watchdog`: builds on the existing snapshot logic and checks: backend/agent health is implicit (the check itself running proves the venv/code), WireGuard interfaces that are down, peers with handshake older than `DASHER_WATCHDOG_HANDSHAKE_MAX_AGE` minutes (default 30, only for peers that ever connected), Kea/BIND9 service states via fixed-argv `systemctl is-active` when installed, and forwarding sysctls when routing is enabled. Findings are appended as JSON lines to `/var/log/dasher-manager/watchdog.log` and, when `DASHER_ALERT_WEBHOOK_URL` is set, POSTed as JSON to that webhook (stdlib only, failures logged, never fatal).
- Packaging: `dasher-watchdog.service` (oneshot, root, same venv) + `dasher-watchdog.timer` (every 5 minutes); postinst enables the timer. The agent unit sandbox lessons (AF_INET) apply if the watchdog needs sockets only for the webhook.
- VM proof: Debian 13 host creates a routing WireGuard interface and client profile; Debian 12 VM acts as the third-party client using the downloaded config (`wg-quick up`), then pings the tunnel gateway and an external IP through full-tunnel NAT; watchdog run on the server produces a clean log line and detects a forced stale-handshake/down-interface condition.

## Non-goals

SaaS alerting integrations beyond a generic webhook, encrypted backups (archive permissions + operator responsibility documented), multi-node HA, and any change to the bind-address mechanism itself.
