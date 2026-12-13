%{!?_unitdir: %global _unitdir %{_prefix}/lib/systemd/system}
# Interpreted package with no compiled code: no debugsource subpackage.
%global debug_package %{nil}
# dasher-admin runs under the application venv interpreter created in
# %post (/usr/lib/dasher-manager/venv/bin/python); do not turn that
# shebang into an unsatisfiable auto-require.
%global __requires_exclude_from ^/usr/bin/dasher-admin$

Name:           dasher-manager
Version:        0.2.0
Release:        1%{?dist}
Summary:        Web-based Linux server administration platform
License:        MIT
URL:            https://github.com/dasher-manager/dasher-manager
Source0:        dasher-manager-%{version}.tar.gz
BuildArch:      x86_64

# The frontend is pre-built by `make build` (npm) before rpmbuild runs,
# exactly like the Debian package flow; there is nothing to compile here.
BuildRequires:  python3

Requires:       systemd
Requires:       shadow-utils
Requires:       procps-ng
Requires:       iproute
Requires:       nftables
Requires:       wireguard-tools
Requires:       policycoreutils
%if 0%{?rhel} == 9
# Rocky Linux 9 / RHEL 9 ship Python 3.9 as python3; Dasher needs >= 3.11.
Requires:       python3.11
Requires:       python3.11-pip
%else
Requires:       python3 >= 3.11
Requires:       python3-pip
%endif
Recommends:     kea-dhcp4
Recommends:     bind
Suggests:       dhcp-server

%description
Dasher Manager provides a centralized web interface for monitoring a Linux
server and managing DHCP (Kea and legacy ISC) and BIND9 DNS configuration.

Privileged operations are delegated to a restricted root agent over a local
Unix socket. Native service configuration remains authoritative and all
changes are validated, backed up, audited and recoverable.

%prep
%setup -q

%build
# Nothing to build: Python sources are installed as-is and the frontend
# assets in frontend/dist were produced by `make build` before packaging.

%install
# Application payload under /usr/lib/dasher-manager, matching the paths the
# systemd units expect on every supported distribution. Do not use
# %%{_libdir} here: it is lib64 on Fedora/Rocky and the units say /usr/lib.
install -d -m 0755 %{buildroot}%{_prefix}/lib/dasher-manager/backend
cp -a backend/app backend/migrations %{buildroot}%{_prefix}/lib/dasher-manager/backend/
install -m 0644 backend/alembic.ini backend/requirements.txt %{buildroot}%{_prefix}/lib/dasher-manager/backend/

install -d -m 0755 %{buildroot}%{_prefix}/lib/dasher-manager/frontend
if [ -d frontend/dist ]; then
  cp -a frontend/dist/. %{buildroot}%{_prefix}/lib/dasher-manager/frontend/
else
  echo "warning: frontend/dist not present; run 'make build' first for a complete package" >&2
fi

install -d -m 0755 %{buildroot}%{_bindir}
install -m 0755 scripts/dasher_admin.py %{buildroot}%{_bindir}/dasher-admin
# Dependencies live in the application venv on installed systems, so the
# packaged CLI must run under the venv interpreter, not the system python3.
sed -i "1s|.*|#!/usr/lib/dasher-manager/venv/bin/python|" %{buildroot}%{_bindir}/dasher-admin

install -d -m 0755 %{buildroot}%{_unitdir}
install -m 0644 packaging/systemd/dasher-*.service packaging/systemd/dasher-*.timer %{buildroot}%{_unitdir}/

install -d -m 0755 %{buildroot}/etc/dasher-manager
install -m 0644 packaging/config/config.yaml %{buildroot}/etc/dasher-manager/config.yaml

install -d -m 0750 %{buildroot}/var/lib/dasher-manager/backups
install -d -m 0750 %{buildroot}/var/lib/dasher-manager/operations
install -d -m 0750 %{buildroot}/var/lib/dasher-manager/transactions
install -d -m 0750 %{buildroot}/var/log/dasher-manager

find %{buildroot}%{_prefix}/lib/dasher-manager -name __pycache__ -type d -prune -exec rm -rf {} +

%pre
getent group dasher >/dev/null 2>&1 || groupadd --system dasher
getent passwd dasher >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin -g dasher dasher
exit 0

%post
data_dir=/var/lib/dasher-manager
source_dir=/usr/lib/dasher-manager

getent group dasher >/dev/null 2>&1 || groupadd --system dasher
getent passwd dasher >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin -g dasher dasher

install -d -o dasher -g dasher -m 0750 "$data_dir" \
  "$data_dir/backups" "$data_dir/operations" "$data_dir/transactions"
install -d -o dasher -g dasher -m 0750 /var/log/dasher-manager
install -d -o dasher -g dasher -m 0750 /run/dasher-manager

# Rocky/RHEL 9: system python3 is 3.9, so prefer python3.11 when python3 is
# too old. Everywhere else the system python3 already satisfies >= 3.11.
python_bin=python3
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  if command -v python3.11 >/dev/null 2>&1; then
    python_bin=python3.11
  fi
fi

venv_dir=$source_dir/venv
if [ -f "$source_dir/backend/requirements.txt" ]; then
  "$python_bin" -m venv "$venv_dir" || echo "dasher-manager: virtualenv creation failed" >&2
  if [ -x "$venv_dir/bin/pip" ]; then
    "$venv_dir/bin/pip" install --no-cache-dir -r "$source_dir/backend/requirements.txt" || \
      echo "dasher-manager: dependency installation failed; inspect logs" >&2
  else
    "$python_bin" -m pip install --no-cache-dir -r "$source_dir/backend/requirements.txt" || \
      echo "dasher-manager: dependency installation failed; inspect logs" >&2
  fi
fi

if [ -f "$source_dir/backend/alembic.ini" ]; then
  su -s /bin/sh dasher -c "cd $source_dir/backend && DASHER_DB_PATH=$data_dir/Dasher.db $venv_dir/bin/python -m alembic upgrade head" || \
    echo "dasher-manager: migration failed; inspect logs" >&2
fi

# Fedora/Rocky run SELinux enforcing: relabel Dasher-owned trees so the
# unprivileged backend service can read them under the distro policy.
if command -v restorecon >/dev/null 2>&1; then
  restorecon -R /var/lib/dasher-manager /var/log/dasher-manager /etc/dasher-manager >/dev/null 2>&1 || :
fi

systemctl daemon-reload >/dev/null 2>&1 || :
systemctl enable dasher-backend.service dasher-agent.service dasher-watchdog.timer dasher-backup.timer dasher-host-firewall.service >/dev/null 2>&1 || :
systemctl restart dasher-backend.service dasher-agent.service dasher-watchdog.timer dasher-backup.timer dasher-host-firewall.service >/dev/null 2>&1 || :
exit 0

%preun
if [ $1 -eq 0 ]; then
  systemctl stop dasher-backend.service dasher-agent.service >/dev/null 2>&1 || :
fi
exit 0

%postun
systemctl daemon-reload >/dev/null 2>&1 || :
if [ $1 -eq 0 ]; then
  systemctl disable dasher-backend.service dasher-agent.service >/dev/null 2>&1 || :
fi
exit 0

%files
%{_bindir}/dasher-admin
%{_unitdir}/dasher-backend.service
%{_unitdir}/dasher-agent.service
%{_unitdir}/dasher-watchdog.service
%{_unitdir}/dasher-watchdog.timer
%{_unitdir}/dasher-backup.service
%{_unitdir}/dasher-backup.timer
%{_unitdir}/dasher-host-firewall.service
%{_prefix}/lib/dasher-manager/backend
%{_prefix}/lib/dasher-manager/frontend
%config(noreplace) /etc/dasher-manager/config.yaml
%dir /var/lib/dasher-manager
%dir /var/lib/dasher-manager/backups
%dir /var/lib/dasher-manager/operations
%dir /var/lib/dasher-manager/transactions
%dir /var/log/dasher-manager

%changelog
* Thu Dec 10 2026 Dasher Manager Contributors <maintainers@dasher-manager.invalid> - 0.2.0-1
- Fedora and Rocky Linux support via a native RPM package (same payload
  and systemd units as the .deb): dnf dependency names (iproute,
  procps-ng, shadow-utils), ISC dhcpd units, /etc/named.conf BIND paths,
  SELinux restorecon handling, and python3.11 on RHEL/Rocky 9.
