# Packaging (Debian `.deb` and Fedora/Rocky `.rpm`)

Native `.deb` packaging for Dasher Manager on Debian/Ubuntu, and native
`.rpm` packaging (same payload and systemd units) for Fedora and Rocky
Linux. See [RUNNING_ON_FEDORA_ROCKY.md](../docs/RUNNING_ON_FEDORA_ROCKY.md)
for the RHEL-family runtime differences (BIND paths, ISC unit names,
SELinux, firewalld).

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
rpm/dasher-manager.spec            Fedora/Rocky RPM (same payload, see RPM section below)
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
is written to `dist-deb/dasher-manager_0.2.0_amd64.deb`.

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
dpkg-deb -I dist-deb/dasher-manager_0.2.0_amd64.deb     # metadata
dpkg-deb -c dist-deb/dasher-manager_0.2.0_amd64.deb     # contents
sudo apt install ./dist-deb/dasher-manager_0.2.0_amd64.deb
systemctl status dasher-backend dasher-agent
curl http://127.0.0.1:8000/health   # also reachable on the machine IP + VPN; bound 0.0.0.0 (DASHER_BIND_HOST/DASHER_BIND_PORT)
```

## RPM packaging (Fedora / Rocky Linux)

```
rpm/dasher-manager.spec              RPM spec (payload mirrors the .deb layout)
```

Systemd units install to `/usr/lib/systemd/system` (the Fedora/Rocky
unitdir) instead of `/lib/systemd/system`; every other installed path is
identical to the `.deb`, so the same units and agent defaults apply. The
agent detects the RHEL family from `/etc/os-release` and then uses
`/etc/named.conf` with zones in `/var/named` and `dhcpd[.service]` unit
names for ISC DHCP.

Dependency names differ from Debian: `iproute` (not `iproute2`),
`procps-ng` (not `procps`), `shadow-utils` (provides `useradd`, not
`adduser`), `bind` (not `bind9`), `kea-dhcp4` (not `kea-dhcp4-server`),
and `dhcp-server` (not `isc-dhcp-server`). Rocky/RHEL 9 needs
`python3.11` and `python3.11-pip` (system `python3` is 3.9); the spec
declares them conditionally and `%post` selects `python3.11` when
`python3` is too old. The RPM build and `dnf` install are verified in
Fedora 42 and Rocky 9 containers; real-VM boot/live-apply verification is
still pending (see `docs/next-work.md`).

Build on Fedora/Rocky (with `rpm-build`, Node/npm):

```bash
make rpm        # frontend build, then scripts/build_rpm.py + rpmbuild
make rpm-verify # distro detection + packaging tests
sudo dnf install ./dist-rpm/rpmbuild/RPMS/x86_64/dasher-manager-0.2.0-1.*.x86_64.rpm
```

`scripts/build_rpm.py` shares payload staging with `scripts/build_deb.py`,
creates the source tarball the spec expects, and still stages the full
tree under `dist-rpm/tree` when `rpmbuild` is absent (the systemd units
then land in `usr/lib/systemd/system`).

Lifecycle mirrors the Debian maintainer scripts through RPM scriptlets:
`%pre`/`%post` create the `dasher` account with `groupadd`/`useradd`,
build the venv, run migrations, `restorecon` Dasher's trees for SELinux,
and enable/start all units including the timers; `%preun` stops the
services on removal; `%postun` reloads systemd and disables the units on
removal. `/var/lib/dasher-manager` data is preserved on removal, and
`/etc/dasher-manager/config.yaml` is `%config(noreplace)`.

Test install/upgrade/remove/purge in a disposable Debian, Fedora, or Rocky
VM; never on a host with existing DHCP/DNS configuration you care about.
