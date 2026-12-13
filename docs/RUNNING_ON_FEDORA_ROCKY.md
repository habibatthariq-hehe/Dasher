# Running Dasher Manager on Fedora or Rocky Linux

Step-by-step notes for Fedora (41 and later) and Rocky Linux 9/10. The
packaged form is a native `.rpm` built from the same payload and systemd
units as the Debian package; the runtime differences (BIND paths, ISC DHCP
unit names, SELinux) are handled by the agent automatically.

> **Safety:** Use a disposable VM for evaluation, exactly as on Debian.
> The DHCP/DNS adapters write to real config files when you apply changes.

> **Verification status:** the RPM build and `dnf` install are verified in
> Fedora 42 and Rocky 9 containers (service account, venv, database
> migrations, `dasher-admin`, enabled units). Boot persistence and live
> DHCP/DNS applies on real Fedora/Rocky VMs are still pending; the Debian
> and Ubuntu packages remain the VM-verified path today. Tracked in
> `docs/next-work.md`.

---

## 1. What differs from Debian/Ubuntu

| Area | Debian / Ubuntu | Fedora / Rocky Linux |
|---|---|---|
| Package | `.deb`, `apt` | `.rpm`, `dnf` |
| systemd units | `/lib/systemd/system` | `/usr/lib/systemd/system` |
| BIND config | `/etc/bind/named.conf` | `/etc/named.conf` |
| Managed zone dir | `/etc/bind/zones` | `/var/named` |
| ISC DHCP units | `isc-dhcp-server[.service]`, `isc-dhcp-server6.service` | `dhcpd.service`, `dhcpd6.service` |
| Kea units and config | `kea-dhcp4.service`, `/etc/kea/kea-dhcp4.conf` | same |
| BIND unit | `named.service` | `named.service` |
| Runtime tools | `iproute2`, `procps`, `adduser` | `iproute`, `procps-ng`, `shadow-utils` (`useradd`) |
| Firewall | `ufw` on Ubuntu | `firewalld` |
| MAC policy | none by default | SELinux enforcing |

The agent detects the family from `/etc/os-release` (`ID` / `ID_LIKE`) and
picks the matching defaults. `DASHER_DISTRO_FAMILY=debian|rhel` overrides
detection, and `DASHER_AGENT_CONFIGS` / `DASHER_AGENT_ZONE_DIR` /
`DASHER_AGENT_UNITS` still take precedence over every default.

Optional managed services use RHEL package names: `kea-dhcp4` (Kea),
`bind` (BIND9), `dhcp-server` (legacy ISC DHCP), `openssh-clients` and
`socat` for multi-server setups. On Rocky Linux some optional packages
(Kea, certbot) come from EPEL: `sudo dnf install epel-release` first.

Python note: Rocky/RHEL 9 ships Python 3.9 as `python3`, which is too old.
Install `python3.11` there (`sudo dnf install python3.11`); the RPM
declares that dependency on RHEL 9 and its install script selects
`python3.11` automatically when `python3` is older than 3.11. Fedora and
Rocky 10 ship a current `python3` directly.

---

## 2. Build the RPM

```bash
sudo dnf install -y rpm-build git make nodejs npm python3 python3-pip
git clone <your-repo-url> Dasher
cd Dasher
make rpm        # frontend build, then scripts/build_rpm.py + rpmbuild
```

The package is written to `dist-rpm/rpmbuild/RPMS/x86_64/`. Without
`rpmbuild` the script still stages the complete tree under
`dist-rpm/tree` for inspection, and `make rpm-verify` runs the packaging
and distro-detection tests.

## 3. Install and verify

```bash
sudo dnf install ./dist-rpm/rpmbuild/RPMS/x86_64/dasher-manager-0.2.0-1.*.x86_64.rpm
systemctl status dasher-backend dasher-agent
curl http://127.0.0.1:8000/health
```

`dnf install` resolves the declared dependencies (`iproute`, `procps-ng`,
`nftables`, `wireguard-tools`, `policycoreutils`, Python). The install
scriptlets create the `dasher` system account with `useradd`, create the
application venv and install the pinned backend requirements into it
(which needs network access or a local wheel index, same caveat as the
`.deb`), run the Alembic migrations, relabel Dasher trees for SELinux, and
enable/start the backend, agent, watchdog and backup timers and the host
firewall unit. On removal, `%preun` stops the services and `%postun`
disables them; on upgrade, the new `%post` restarts them (mirroring the
`.deb` maintainer scripts). Data under `/var/lib/dasher-manager` is
preserved on removal.

Firewall: `firewalld` is active by default. Allow the management port
before connecting:

```bash
sudo firewall-cmd --permanent --add-port=8000/tcp
sudo firewall-cmd --reload
```

Dasher's host firewall manages its own nftables table (`dasher_host`);
let both coexist or manage the firewall in one place, as with `ufw` on
Ubuntu.

## 4. SELinux notes

Fedora and Rocky run SELinux in enforcing mode. Dasher is designed for
that, not around disabling it:

- The agent runs as root in the default service domain and rewrites
  `/etc/named.conf`, `/etc/kea/*`, `/etc/dhcp/*` and zone files under
  `/var/named`; after each BIND write it runs `restorecon` on the file so
  `named.service` can read it under the distro policy.
- The RPM `%post` runs `restorecon -R` on `/var/lib/dasher-manager`,
  `/var/log/dasher-manager` and `/etc/dasher-manager`.
- The agent unit lists the optional RHEL paths (`-/etc/named`,
  `-/var/named`) in `ReadWritePaths` alongside the Debian ones.

If a denial ever appears, fix the label instead of disabling SELinux:
check `ausearch -m avc -ts recent`, then `restorecon -Rv <path>`.

## 5. Running from source (no package)

```bash
sudo dnf install -y python3 python3-pip nodejs npm git make curl
python3 -m venv .venv
# Rocky 9 only, use the newer interpreter (system python3 is 3.9):
#   sudo dnf install -y python3.11 python3.11-pip
#   python3.11 -m venv .venv
source .venv/bin/activate
make install
make migrate
make run-backend   # terminal 1
make run-frontend  # terminal 2
sudo make run-agent  # terminal 3, packaged socket and defaults apply
```

The agent picks RHEL defaults automatically: BIND at `/etc/named.conf`
with zones in `/var/named`, and `dhcpd` unit names for ISC DHCP. Point
`DASHER_AGENT_CONFIGS` at sandbox copies for a first test, exactly as in
the Debian guide (section 5 of `RUNNING_ON_DEBIAN.md`).

## 6. Troubleshooting

| Symptom | Check |
|---|---|
| `named` cannot read a zone after apply | SELinux label: `ls -Z /var/named`, then `sudo restorecon -Rv /var/named` and check `ausearch -m avc -ts recent`. |
| UI unreachable on port 8000 | `firewall-cmd --list-ports`; add `8000/tcp` as above. |
| Kea not found on Rocky 9 | Install EPEL (`sudo dnf install epel-release`), then `sudo dnf install kea-dhcp4`. |
| `python3 --version` prints 3.9 on Rocky 9 | Use `python3.11` (the RPM handles this itself). |
| Agent log shows permission denied writing config | The unit's `ReadWritePaths` must cover the path (`/etc/named`, `/var/named` on RHEL; `/etc/bind` on Debian). |
