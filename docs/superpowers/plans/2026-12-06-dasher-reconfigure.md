**STATUS: CANCELED.** `dpkg-reconfigure` approach dropped by user. Replaced by simpler network-bind feature: `DASHER_BIND_HOST`/`DASHER_BIND_PORT`, default `0.0.0.0`, reachable on local IP/VPN, not only localhost. See `docs/progress.md`. Not executed.

# Dasher webapp dpkg-reconfigure + local-IP/VPN access Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add real Debian `debconf` `dpkg-reconfigure dasher-manager`, a re-runnable `dasher-manager-setup`, and configurable network bind so Dasher is reachable on a local IP / VPN, not only localhost.

**Architecture:** `packaging/debian/templates` + `packaging/debian/config` (debconf; noninteractive safe); `postinst` `configure` reads answers, writes `/etc/dasher-manager/dasher.env`, syncs `config.yaml`, restarts; `dasher-backend.service` `EnvironmentFile` + `--host`/`--port`; `/usr/bin/dasher-manager-setup`. No firewall/VPN/TLS/RBAC/agent-networking. Read-only `dasher-agent` unchanged.

**Tech Stack:** POSIX `sh`, Debian `debconf`, `debhelper-compat=13`, `systemd`, existing `dasher-backend.service`, existing `DASHER_*`, `conffiles`, `test_packaging`. No new deps.

**Spec:** `docs/superpowers/specs/2026-12-06-dasher-reconfigure-design.md`

## Global Constraints

- Debian 12/13; `set -e`; `systemctl`; `debhelper-compat (= 13)`. **`Depends` += `debconf`.** `control`/`conffiles`/`postrm`. `dasher-manager` conffiles `/etc/dasher-manager/config.yaml`.
- **debconf**: `templates`, `config`; `db_input`/`db_go`; `db_get`; `db_set`; **no secrets** in `templates`; `DEBIAN_FRONTEND=noninteractive`; `db_input` tolerate `30`. No `whiptail`.
- **`dpkg-reconfigure dasher-manager`**; `dasher-manager-setup`. `config` invoked on install + reconfigure; re-runnable; preserve current `dasher.env`/`config.yaml`.
- **dasher.env**: `/etc/dasher-manager/dasher.env`, `0640 root:dasher`, `EnvironmentFile=-`. Keys `DASHER_BIND_HOST`,`DASHER_BIND_PORT`,`DASHER_PUBLIC_URL`,`DASHER_REQUIRE_HTTPS`,`DASHER_COOKIE_SECURE`,`DASHER_SESSION_HOURS`,`DASHER_DB_PATH`,`DASHER_AGENT_SOCKET`,`DASHER_FRONTEND_DIR`.
- `dasher-backend.service`: `--host "${DASHER_BIND_HOST:-127.0.0.1}" --port "${DASHER_BIND_PORT:-8000}"`. `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`. `ProtectSystem=strict`.
- `config.yaml` `backend.host`/`port`, `security.*` synced. 
- **bind** `localhost`→`127.0.0.1`; `lan`→`0.0.0.0`; `vpn`→specific VPN IP (ask `bind_address`); `custom`. Default `localhost`. **No firewall**; warn. **`require_https`+`cookie_secure`**. **No default credentials**; `/auth/bootstrap`. Agent **not** networked.
- `postinst` `configure` noninteractive-safe; keep `set -e`; `systemctl restart`; don't fail hard. Keep existing `dasher` user + migrations. 
- No em dash in added text. `make test`, `make test-unit`, `make deb-verify`, `make lint`, `make deb`. TDD.

## Review Focus

1. `dpkg-reconfigure` re-run preserves + re-asks; `dasher.env` not wiped. 2. `noninteractive` safe. 3. `lan`/`vpn`/`custom` bind + `0.0.0.0` + HTTPS hint + firewall note; `localhost` default. 4. `--host` uses `DASHER_BIND_HOST`. 5. no secrets. 6. `dasher-manager-setup`. 7. `config.yaml` conffile. 8. `dpkg-reconfigure` + `make deb-verify`. 9. service startup. 10. no default-admin claims.

---

### Task 1: `DASHER_BIND_HOST`/`DASHER_BIND_PORT` + service `EnvironmentFile`

**Files:** Modify `packaging/systemd/dasher-backend.service`; Test `tests/unit/test_packaging.py`.

**Interfaces:** `--host "${DASHER_BIND_HOST:-127.0.0.1}" --port "${DASHER_BIND_PORT:-8000}"`; `EnvironmentFile=-/etc/dasher-manager/dasher.env`. Keep `AF_*`. 

- [ ] Step1 test service contains EnvironmentFile + DASHER_BIND_HOST + no hardcoded only `--host 127.0.0.1`. FAIL. Step2 edit. Step3 PASS. Step4 commit.

### Task 2: `packaging/debian/templates`

**Files:** Create `packaging/debian/templates`. 

**Interfaces:** `dasher-manager/bind` select localhost,lan,vpn,custom; `dasher-manager/bind_address` string; `dasher-manager/port` string 8000; `dasher-manager/public_url` string; `dasher-manager/require_https` boolean false; `dasher-manager/cookie_secure` boolean false; `dasher-manager/session_hours` string 1; `dasher-manager/db_path` string; `dasher-manager/agent_socket` string; `dasher-manager/frontend_dir` string; `dasher-manager/summary` note. No secrets. 

- [ ] tests `templates` contains names + no `password`. FAIL→impl→PASS→commit.

### Task 3: `packaging/debian/config`

**Files:** Create `packaging/debian/config`; Test `tests/unit/test_packaging.py`. 

**Interfaces:** `#!/bin/sh set -e`. Source current `dasher.env`/`config.yaml`. `db_input`... `db_go`. `DEBIAN_FRONTEND=noninteractive`. Re-runnable. 

- [ ] shellcheck-ish + test no secret + `dpkg-reconfigure`. FAIL→impl→PASS→commit.

### Task 4: `postinst` writes `dasher.env` + syncs `config.yaml`

**Files:** Modify `packaging/debian/dasher-manager.postinst`. 

**Interfaces:** `db_get`; compute `DASHER_BIND_HOST` (localhost→127.0.0.1; lan→0.0.0.0; vpn→bind_address; custom→bind_address); `DASHER_PUBLIC_URL`; write `dasher.env` `install -m0640 -o root -g dasher`; sync `config.yaml`. `systemctl restart`. Noninteractive. 

- [ ] test `postinst` `dasher.env` + `DASHER_BIND_HOST`. FAIL→impl→PASS→commit.

### Task 5: `dasher-manager-setup` + `dasher-manager.install` + `control`

**Files:** Create `packaging/dasher-manager-setup`; Modify `packaging/debian/dasher-manager.install`, `control`. 

**Interfaces:** `/usr/bin/dasher-manager-setup` `dpkg-reconfigure dasher-manager`; `Depends: debconf`. 

- [ ] test wrapper + Depends. FAIL→impl→PASS→commit.

### Task 6: `config.yaml` docs + packaging + progress + verify

**Files:** Modify `packaging/config/config.yaml`, `packaging/README.md`, `packaging/debian/control`, `docs/RUNNING_ON_DEBIAN.md`, `docs/RUNNING_AND_TESTING.md`, `docs/progress.md`, `README.md`. 

**Interfaces:** `backend.host/port`; `DASHER_BIND_HOST`; `dpkg-reconfigure`; **not only localhost**; no default creds; not-in-scope. 

- [ ] `make test`, `make test-unit`, `make deb-verify`, `make lint`, `make deb`. commit.

## Self-review

Coverage tasks 1-6. No TBD. Consistent `DASHER_*`. `localhost` default. No secrets. Packaging test. Honest. 

**Plan complete and saved to `docs/superpowers/plans/2026-12-06-dasher-reconfigure.md`.** Review. Choose execution: Subagent-driven or Native (`executing-plans`). Recommend Native. 

(Execution not started; `dpkg-reconfigure` cannot run in this container.)
