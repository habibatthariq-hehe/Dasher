# Backend Listen Address Setting (Webapp-Controlled Bind)

**Status:** Approved scope (Option A chosen by owner 2026-12-09), implementing.
**Goal:** From the Dasher webapp (Administration page), an Administrator can change where the backend listens: all interfaces (`0.0.0.0`), loopback only (`127.0.0.1`), or one specific local interface address (for example a LAN or VPN/tunnel IP). The change applies immediately (backend restart through the agent) and persists across reboot (systemd drop-in).

## Mechanism

- The packaged backend unit reads `DASHER_BIND_HOST` from the environment at startup (`packaging/systemd/dasher-backend.service`, default `0.0.0.0`). Persistence across reboot and package upgrades is therefore a systemd drop-in at `/etc/systemd/system/dasher-backend.service.d/bind.conf` containing `Environment=DASHER_BIND_HOST=<validated-ip>`. Removing the drop-in restores the package default.
- New agent operation `system.bind.set` (allowlisted, `handlers.py` dispatch, dedicated `system_bind.py` operations module):
  1. Validate the requested host: wildcard (`0.0.0.0`, `::`), loopback (`127.0.0.1`, `::1`), or an IP currently assigned to a local interface (enumerated agent-side via `ip -j addr show`). Anything else is `invalid_parameters`. The value is re-rendered from a parsed `ipaddress` object, never interpolated raw.
  2. Back up any existing drop-in content, then write the new drop-in atomically (mode 0644) under the systemd system dir (settings override `systemd_system_dir`, env `DASHER_SYSTEMD_DIR`, default `/etc/systemd/system`, already writable by the agent unit).
  3. Run `systemctl daemon-reload`, then schedule the backend restart on a short timer (default 1s) so the in-flight API response and audit write complete first.
  4. After restart, health-check `GET /health` against the new bind (loopback address when wildcard) with retries. On failure, restore the previous drop-in (or remove it), daemon-reload, restart again, and health-check the old bind. This rollback runs in the agent, which survives the backend restart.
- Backend API:
  - `GET /api/v1/system/bind` (Administrator + Operator): `{host, port, addresses: [{name, state, addresses: [{family, address, prefixlen}]}]}` where `host`/`port` are the effective environment values of the running backend and `addresses` reuses the existing monitoring interface enumeration.
  - `PUT /api/v1/system/bind` (Administrator only): body `{host}` (schema validates IP literal/wildcards), calls the agent op, audited as `system.bind.update` with the requested host as resource, returns `{host, restarting: true}` immediately (restart is delayed by the agent). Error mapping unchanged: 422 invalid, 502 agent failure.
- Frontend (Administration page, existing admin-only settings area): a "Backend Listen Address" card showing the current effective bind and port, preset choices (All interfaces, Loopback only, Specific interface with a dropdown of enumerated interfaces and their primary IPv4), reachable URLs derived from the choice, and a confirmation dialog naming the new URL and warning that the connection will drop and reconnect. Save is disabled until data loads.

## Simple but crucial companions

- **Lockout prevention:** only loopback/wildcard/currently-assigned local IPs are accepted; the UI cannot be used to type a non-local address.
- **Health-checked rollback** inside the agent (above): a bad bind self-heals without terminal access.
- **Terminal recovery:** `dasher-admin bind-address` shows the effective drop-in; `dasher-admin bind-address set <ip>` writes it directly from a root shell; `dasher-admin bind-address reset` removes the drop-in and restarts the backend back to the packaged default. This is the deliberate failsafe if the web UI is ever unreachable after a change. Supports `--no-restart` for scripting/testing.
- **Persistence:** the drop-in survives reboot and package upgrades (it lives outside the package payload); documented in README and the Debian run guide.

## Non-goals

Runtime rebind without restart, multiple listen addresses, changing the listen port from the UI (port stays `DASHER_BIND_PORT`, shown read-only), and any change to the agent socket (always local Unix socket).

## Testing

- Agent unit tests: validation matrix (wildcard, loopback, local, non-local, garbage), drop-in content, delayed restart scheduling, health-check failure restores previous drop-in and restarts again.
- API tests: GET shape and role gates (Operator read-only, Viewer 403), PUT calls agent with validated host, invalid literal 422, agent invalid_parameters maps to 422.
- CLI tests: bind-address show/set/reset against a temp systemd dir with `--no-restart`.
- Frontend tests: preset selection submits the expected host, specific-interface selection resolves to its primary IPv4, confirmation text present.
- VM end-to-end on Debian 12: set loopback via API (connection drops, external port 8000 unreachable, loopback health OK), reboot (still loopback-only), recover with `dasher-admin bind-address reset` (external reachability restored).
