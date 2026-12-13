# Dasher Agent

Privileged, narrowly scoped service that performs approved operations over a Unix Domain Socket.
It must run as `root`; the unprivileged backend connects as the configured `dasher` user.

## Running

```bash
sudo DASHER_BACKEND_UID=$(id -u dasher) \
     DASHER_BACKEND_GID=$(id -g dasher) \
     python -m backend.app.agent.main
```

Or use `make run-agent` from the repository root.

## Protocol

One JSON request per connection, terminated by a newline:

```json
{"operation":"system.ping","request_id":"uuid","parameters":{}}
```

The response is a single JSON object with `request_id`, `status`, `result`, and optional `code`/`error`.

## Security controls

- Operation allowlist (`backend/app/agent/ipc/protocol.py`).
- `SO_PEERCRED` caller UID/GID verification; socket mode `0660`.
- 64 KiB request limit and 10 s socket timeout by default.
- Staged candidates and backups are confined to configured directories; path traversal and symlinks are rejected.
- Every request is appended to the agent audit log with peer PID/UID/GID and outcome.

## Allowed operations

`system.ping`, `system.status`, `config.list`, `config.stage`, `config.validate`, `config.apply`,
`config.rollback`, `dhcp.kea.detect`, `dhcp.kea.status`, `dhcp.isc.detect`, `dhcp.isc.status`,
`dns.bind9.detect`, `dns.bind9.status`, `systemd.status`, `systemd.restart`.

Configuration paths and allowed systemd units come from `DASHER_AGENT_CONFIGS` and `DASHER_AGENT_UNITS`. Without overrides they default per distribution family detected from `/etc/os-release` (Debian: `/etc/bind/named.conf`, zones in `/etc/bind/zones`, `isc-dhcp-server*` units; RHEL family such as Fedora/Rocky: `/etc/named.conf`, zones in `/var/named`, `dhcpd*` units), forceable with `DASHER_DISTRO_FAMILY=debian|rhel`. On SELinux hosts (Fedora/Rocky) BIND writes are relabeled with `restorecon` so `named.service` can read them.
