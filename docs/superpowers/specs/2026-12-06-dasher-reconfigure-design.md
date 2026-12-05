**STATUS: CANCELED.** `dpkg-reconfigure` approach dropped by user. Replaced by simpler network-bind feature: `DASHER_BIND_HOST`/`DASHER_BIND_PORT`, default `0.0.0.0`, reachable on local IP/VPN, not only localhost. See `docs/progress.md`. Not executed.

# Dasher webapp `dpkg-reconfigure` setup + local-IP/VPN access (Approach A)

**Status:** Approved (Option A + proposed recommendation). Builds on existing `.deb` `dasher-manager`.

## Intent / why

- `dpkg-reconfigure dasher-manager` should re-open setup for an installed Dasher webapp, like other Debian packages; a re-runnable utility to configure it.
- Webapp reachable on a **local IP / VPN**, not only `127.0.0.1`.

## Goals

- Real **Debian `debconf`** + **`dpkg-reconfigure dasher-manager`**; install-time `postinst` + reconfigure share one `config` script.
- Re-runnable **`/usr/bin/dasher-manager-setup`** wrapper -> `dpkg-reconfigure dasher-manager`.
- Bind configurable **not only localhost**: `localhost` (default) | `lan`/`0.0.0.0` | `vpn`/specific IP | `custom`. `DASHER_BIND_HOST`, `DASHER_BIND_PORT`. LAN/VPN restrict source via firewall + **HTTPS recommended**; `require_https` + `cookie_secure`.
- Persist `/etc/dasher-manager/dasher.env` (`DASHER_*`, `0640 root:dasher`); `dasher-backend.service` `EnvironmentFile=`; `--host`/`--port`. Keep `config.yaml` conffile + wire `backend.host/port` + `security.*`.
- No new secrets in `templates`; no default credentials; noninteractive safe.

## Non-goals (not in scope)

Firewall rules; VPN setup itself; reverse-proxy/TLS provisioning; RBAC/`bootstrap`/admin password; agent networking (agent stays local Unix socket + `SO_PEERCRED`); `wg-quick`. See clarification. Honest docs.

## Constraints

- Debian 12/13; `debhelper-compat=13`; `set -e`; `systemctl`; existing `postinst`/`postrm`; `conffiles`. `Depends += debconf`.
- `control` `Depends: debconf`. `templates` `Type: select|string|boolean|note`, `Default`, `Description`, `_Description` no secrets. `config` uses `db_input`/`db_go`, `db_get`, `db_set`, `db_fset`. `DEBIAN_FRONTEND=noninteractive` safe; `db_input` failure tolerated.
- No new runtime dep; reuse `dasher-backend.service`. `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`. `ProtectSystem=strict`. `/etc/dasher-manager` `ReadOnlyPaths`. `EnvironmentFile=-/etc/dasher-manager/dasher.env`.
- `DASHER_BIND_HOST`, `DASHER_BIND_PORT`, `DASHER_PUBLIC_URL`, `DASHER_REQUIRE_HTTPS`, `DASHER_COOKIE_SECURE`, `DASHER_SESSION_HOURS`, `DASHER_DB_PATH`, `DASHER_AGENT_SOCKET`, `DASHER_FRONTEND_DIR`. Defaults `127.0.0.1`,`8000`,`http://<bind>:<port>`,`false`,`false`,`1`,`/var/lib/dasher-manager/Dasher.db`,`/run/dasher-manager/agent.sock`,`/usr/lib/dasher-manager/frontend`. 
- `config.yaml` `backend.host`/`port` + `security.*` synced. No fabricated claims; no em dash in added text. TDD `tests/unit/test_packaging` + packaging inspection.

## Approaches considered

- **A. Debian `debconf` + `dpkg-reconfigure` (chosen).** Real `config` + `templates` + `postinst`, `dasher.env`, restart; `dasher-manager-setup` wrapper. Matches Debian + project. 
- **B. standalone `dasher-manager-setup`.** Rejected; not `dpkg-reconfigure`. 
- **C. conffile-only.** Rejected. 

## Basic slice

`dpkg-reconfigure dasher-manager` asks; re-runnable; defaults from current `dasher.env`/`config.yaml`; writes `dasher.env` + syncs `config.yaml`; restarts services; prints login URL + `sudo dpkg-reconfigure dasher-manager`; prints **no default credentials** + `/auth/bootstrap`. 

## Review focus

1. Reconfigure preserves existing answers + `dasher.env`, doesn't wipe. 2. `noninteractive` doesn't fail. 3. `lan`/`vpn`/`custom` sets bind + warns firewall + HTTPS; `cookie_secure` + `require_https`. 4. `DASHER_BIND_HOST` applied; `--host` replaced. 5. no secrets in `templates`. 6. `dasher-manager-setup` works. 7. `config.yaml` conffile preserved. 8. `dpkg-reconfigure` after install + `make deb-verify`. 9. no service start failure. 10. no default admin claims.

## What's left to builder

exact `templates` wording; `config` default sourcing; `postinst` integration; `EnvironmentFile`; `test_packaging`. 
