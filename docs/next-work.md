# Dasher Manager — Next Work

Recommended tasks after the 0.2.0 release, ordered by priority.

## Top 3

1. **Off-host backup + restore rehearsal**
   - Destination support in `dasher-admin backup` (restic/S3/rsync over SSH)
   - systemd timer with retention policy
   - One automated restore test

2. **Debt round before new features**
   - SQLite foreign keys
   - `datetime.utcnow()` deprecations
   - Recharts 651 KB chunk (lazy-load charts)
   - Kea comment preservation (aligns with the "preserve unmanaged config" principle)

3. **Turnkey HTTPS**
   - `dasher-admin tls` helper (self-signed for LAN, or ACME via certbot)
   - Proper certificate docs instead of "figure it out from the nginx/Caddy examples"

## Soon (cheap, broad value)

- **arm64 + Ubuntu LTS support** (CI matrix + packaging testing)
- **Playwright smoke suite in CI** to gate PRs
- **Release hygiene**: git tags + GitHub releases, delete stale `0.1.0` `.deb`, delete merged `wirerouter-crud` branch, rotate VM test credentials (`vmtest`, shared sudo password, metrics token)
- **Coverage threshold** in CI so the 335-test baseline can't erode

## Bigger bets (ordered by product value)

1. **Multi-server management** — v1 implemented: server inventory (SQLite), SSH transport to remote agents with pinned host keys, per-request server routing, server switcher and Servers page. Remaining: periodic per-server health pings and circuit-breaker UI. Failover, topology view and plugin SDK follow from it
2. **WireRouter multi-core failover** (after the multi-server foundation)
3. **OIDC/LDAP + TOTP 2FA** for auth
4. **Notification system** (email/webhook on failed applies, health alerts) + shipped Grafana dashboard for `/metrics`
5. **BIND9 split-horizon views**

## Deliberately skipped for now

- Plugin SDK and topology visualization (need multi-server first)
- Provider firewall/VPN guidance (docs, not code)
