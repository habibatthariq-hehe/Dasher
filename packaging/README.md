# Debian packaging (M12)

Native `.deb` packaging for Dasher Manager.

## Layout

```
debian/control                     package metadata and dependencies
debian/rules                       debhelper build rules (runs tests, builds frontend)
debian/changelog                   package changelog
debian/compat, debian/source/format
debian/dasher-manager.install      installed file mapping
debian/conffiles                   /etc/dasher-manager/config.yaml preserved on upgrade
debian/dasher-manager.postinst     service accounts, dirs, DB migrations, enable services
debian/dasher-manager.prerm        stop services before remove/upgrade
debian/dasher-manager.postrm       purge (preserves DB/backups by default)
systemd/dasher-backend.service     unprivileged backend, `0.0.0.0` (`DASHER_BIND_HOST`/`DASHER_BIND_PORT`, LAN/VPN; not only localhost)
systemd/dasher-agent.service       hardened root agent, restricted paths
config/config.yaml                 default configuration (conffile)
```

## Installed paths

| Path | Contents |
|---|---|
| `/usr/lib/dasher-manager/backend` | Python application, Alembic migrations |
| `/usr/lib/dasher-manager/frontend` | Compiled frontend assets |
| `/etc/dasher-manager/config.yaml` | Default configuration (conffile) |
| `/var/lib/dasher-manager` | Database, backups, operations, transactions (preserved on upgrade/remove) |
| `/var/log/dasher-manager` | Logs |
| `/run/dasher-manager` | Agent socket |

## Building

On Debian 12/13 (with `debhelper`, `dh-python`, Node/npm):

```bash
make deb
```

This runs the frontend build, then `scripts/build_deb.py`, which stages the full
package tree and calls `dpkg-deb --build` when available. The resulting package
is written to `dist-deb/dasher-manager_0.1.0_amd64.deb`.

On non-Debian hosts `dpkg-deb` may be absent; the script still stages and
validates the complete package tree under `dist-deb/tree` for inspection, and
`make deb-verify` runs the packaging tests.

## Lifecycle behaviour

- **Install:** creates the `dasher` system user/group, directories with correct
  ownership, creates `/usr/lib/dasher-manager/venv` and installs the pinned
  backend requirements there, runs Alembic migrations from that venv
  (`DASHER_DB_PATH=/var/lib/dasher-manager/Dasher.db`), then enables and starts
  both services. The venv avoids depending on distro-pinned Pydantic/SQLAlchemy
  versions (Debian 12 ships older releases).
  The agent unit tolerates absent optional config directories (`/etc/kea`,
  `/etc/dhcp`, `/etc/bind`) so it starts on hosts without those services installed.
  The agent keeps `NoNewPrivileges` disabled and allows `AF_NETLINK` because Kea's
  native syntax check must drop to its service user and detect interfaces.
- **Upgrade:** `conffiles` keeps `/etc/dasher-manager/config.yaml`; the database,
  backups and transaction records under `/var/lib/dasher-manager` are never
  overwritten; migrations run again safely.
- **Remove:** services are stopped; application files removed; data preserved.
- **Purge:** removes `/etc`, logs and runtime files. `/var/lib/dasher-manager`
  (DB, backups, transactions) is preserved by default; set `DASHER_PURGE_DATA=1`
  during purge to delete it explicitly.

## Verify a built package

```bash
dpkg-deb -I dist-deb/dasher-manager_0.1.0_amd64.deb     # metadata
dpkg-deb -c dist-deb/dasher-manager_0.1.0_amd64.deb     # contents
sudo apt install ./dist-deb/dasher-manager_0.1.0_amd64.deb
systemctl status dasher-backend dasher-agent
curl http://127.0.0.1:8000/health   # also reachable on the machine IP + VPN; bound 0.0.0.0 (DASHER_BIND_HOST/DASHER_BIND_PORT)
```

Test install/upgrade/remove/purge in a disposable Debian VM; never on a host
with existing DHCP/DNS configuration you care about.
