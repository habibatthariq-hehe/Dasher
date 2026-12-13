# Dasher Manager - Next Work

Recommended tasks after the 0.2.0 release, ordered by priority. Items are marked
when they are done; see the linked docs for the verification notes.

## Top 3 (all done)

1. **Off-host backup + restore rehearsal** - done.
   - `dasher-admin backup --copy-to` (local directory or rsync/scp target), `--keep` retention, and `backup-verify` (archive safety, manifest, database integrity)
   - `dasher-backup.service` + `dasher-backup.timer` with retention, enabled by postinst
2. **Debt round before new features** - done.
   - SQLite foreign keys (migration `0004`, PRAGMA per connection)
   - `datetime.utcnow()` deprecations
   - Recharts removed (chart chunk gone, Dashboard renders a lightweight per-core list)
   - Kea comment preservation on config rewrites
3. **Turnkey HTTPS** - done.
   - `dasher-admin tls` (guide, self-signed, acme, status, reset)
   - Certificate docs in `RUNNING_ON_DEBIAN.md` section 11

## Soon (cheap, broad value)

- **arm64 support** - still open. Both package builders are hardcoded to amd64/x86_64 (`scripts/build_deb.py`, `scripts/build_rpm.py`) and the bundled venv must be built natively on arm64; needs arm64 hardware or a QEMU VM to verify.
- **Ubuntu LTS support** - done. Declared for 22.04/24.04/26.04 and VM-verified on Ubuntu 26.04 LTS.
- **Fedora/Rocky Linux support** - implemented (native RPM, distro-aware agent defaults, SELinux handling). Remaining: boot persistence and live DHCP/DNS/WireGuard applies verified on real Fedora and Rocky VMs; so far the RPM build and `dnf` install are verified in Fedora 42 and Rocky 9 containers (service account, venv, migrations, enabled units).
- **Playwright smoke suite in CI** - done (`frontend/e2e`, its own CI job).
- **Release hygiene** - done. `v0.2.0` tag exists, stale `0.1.0` `.deb` deleted, merged `wirerouter-crud` branch deleted (local and origin), VM sudo password rotated.
- **Coverage threshold** - done. 78% gate in CI (baseline 80%), `make coverage` locally.

## Bigger bets (ordered by product value)

1. **Multi-server management** - v1 done and VM-verified: server inventory (SQLite), SSH transport to remote agents with pinned host keys, per-request server routing, circuit breaker, periodic health pings, server switcher and Servers page. Next: WireRouter multi-core failover, topology view, plugin SDK.
2. **WireRouter multi-core failover** - next. The multi-server foundation it needed now exists.
3. **OIDC/LDAP + TOTP 2FA** for auth
4. **Notification system** (email/webhook on failed applies, health alerts) + shipped Grafana dashboard for `/metrics`
5. **BIND9 split-horizon views**

## Deliberately skipped for now

- Plugin SDK and topology visualization (multi-server base landed; revisit after failover)
- Provider firewall/VPN guidance (docs, not code)
