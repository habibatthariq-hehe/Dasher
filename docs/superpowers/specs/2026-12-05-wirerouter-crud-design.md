# WireRouter WireGuard-native CRUD (Approach A) — Design

**Status:** Approved approach (Option A); basic slice. Built on Dasher WireRouter read-only snapshot.

## Intent / why

WireRouter today is read-only (`GET /api/v1/wirerouter/*` backed by `wirerouter.snapshot`). Users testing the webapp find no create/delete/manage/modify/save. The goal is a **real, basic CRUD** for WireGuard that **actually changes WireGuard**, persisted safely, and synced into the frontend.

## Goals

- Real WireGuard-native CRUD, basic slice: **interfaces + peers**.
- **Create / Read / Update / Delete + Save** in frontend, role-gated **Administrator + Operator**.
- **Native WireGuard config files remain authoritative** (`/etc/wireguard/<iface>.conf`); runtime applied; persisted.
- **Safe change workflow** consistent with project: validate → backup → atomic write → apply (`wg syncconf` / `ip link`) → verify → **rollback on failure** → audit.
- **`wirerouter.*` audit rows** written so **Configuration History** + `/wirerouter/audit` populate.
- **Secrets never leaked**: WireGuard private keys generated/stored agent-side, **never returned**; peer preshared keys stored, **never returned**; `private_key_status` only; no secrets in audit/logs.

## Non-goals (this slice)

Full Tunnel/split tunnel/kill-switch; Private DNS; Multi-Core/failover control; route editing; `tunnels`/`routes` CRUD (tunnels derive from interfaces; routes are kernel); core registration; config diff UI; commit-confirm UI; peer keypair generation output (no remote private key provisioning); WireGuard peer private key storage for peers (peers supply their own `public_key`).

## Constraints

- Project: unprivileged backend + **root agent**, allowlisted ops, no arbitrary shell, `SO_PEERCRED`, atomic writes, backup+rollback, audit; `SQLite` not source of truth; `Python>=3.11`, FastAPI, Pydantic v2; ruff; tests `pytest`/`unittest`.
- WireGuard: interface name ≤15, safe charset, no `all`/`default`; keys base64 44; `listen_port` 1–65535; `persistent_keepalive` 0–65535; addresses CIDR (`ipaddress`); `allowed_ips` CIDR list; endpoint `host:port`.
- Agent packaging `ProtectSystem=strict` requires adding **`/etc/wireguard`** to `ReadWritePaths`.
- **`wg-quick` + `wg` + `ip`** available; agent `RestrictAddressFamilies=AF_UNIX AF_NETLINK`.
- Keep existing read-only endpoints intact; additive changes only. antislop + existing `frontend/DESIGN.md` for UI.

## Approaches considered

- **A. WireGuard-native CRUD (chosen).** Agent ops write real config + apply safely. Native config source of truth; audit/history. Matches project safety + WireRouter design. Trade-off: larger; root agent; connectivity risk mitigated by validate+backup+`wg syncconf`+rollback.
- **B. DB-only managed inventory.** Rejected: conflicts with native-config-authoritative; not real routing; user asked real CRUD + save change.
- **C. Reuse generic config transaction engine.** Rejected for basic slice: more work; can layer later on the WireGuard config handling added here.

## Basic slice details

### Agent operations (allowlisted; `backend/app/agent/ipc/protocol.py`, dispatch `handlers.py`)

Read still `wirerouter.snapshot`. New (admin/operator gated at API; agent allowlist):
- `wirerouter.interface.create` `{name, listen_port=51820, address?, mtu?}` → `{interface_id, name, public_key, private_key_status:"present", listen_port, address, created:true}`. Private key generated (`wg genkey`), stored in `/etc/wireguard/<name>.conf`, **not returned**. Interface created (`ip link add ... type wireguard`), config written, applied, address/MTU set, link up; rollback on failure.
- `wirerouter.interface.update` `{interface_id, listen_port?, address?, mtu?}` → `{interface_id, updated:true, ...}`. Safe apply + rollback. (Name is identity; rename out of scope.)
- `wirerouter.interface.delete` `{interface_id}` → `{interface_id, deleted:true}`. Link down/remove + config file removed; backup restored on apply failure.
- `wirerouter.peer.create` `{interface_id, public_key, preshared_key?, endpoint?, allowed_ips=[], persistent_keepalive?, name?}` → `{peer_id, public_key, interface_id, created:true,...}`. `peer_id == public_key`. **No peer private key output.** `wg syncconf` applied; rollback. `name` is a **Dasher-only comment** (`# name=`) in config, not a WireGuard field; not returned by `wg show`.
- `wirerouter.peer.update` `{interface_id, peer_id, endpoint?, allowed_ips?, persistent_keepalive?, preshared_key?, name?}` → `{peer_id, updated:true,...}`. `public_key` immutable (change key = delete+create). Safe apply + rollback.
- `wirerouter.peer.delete` `{interface_id, peer_id}` → `{peer_id, deleted:true}`. Safe apply + rollback.

### Agent modules

- `backend/app/agent/operations/wireguard_config.py`: minimal WireGuard INI parse/render **preserving unknown lines**; section/peer lookup; `add/update/remove` peer; `set_interface`; `write_config_atomic` (temp + `os.replace`, preserve mode/owner); backup/restore.
- `backend/app/agent/operations/wirerouter_crud.py`: validation; `_genkey`/`_pubkey`; `_run` safe env; `_apply_syncconf` (`wg-quick strip` + `wg syncconf`); `_backup`/`_restore`; `_verify`; interface/peer create/update/delete. `wireguard_dir` (`DASHER_WIREGUARD_DIR`, default `/etc/wireguard`).
- Reuse `wireguard.snapshot` for read-back verification + API responses.

### REST (`backend/app/api/v1/wirerouter.py`, `prefix=/wirerouter`; `/api/v1`)

`require_roles("Administrator","Operator")`; `record_audit`; **no `_snapshot` dependency for mutations**; **Mutation error contract:** 422 invalid (`invalid_parameters`+Pydantic); 404 unknown interface/peer (agent `not_found`); 409 duplicate peer public_key / existing interface name (agent `conflict`); 502 all other `AgentError`→audit `error:<code>`. Mutations use `_agent_mutation` (not `_agent_call`); read-only `_snapshot` unchanged. `CSRF` applies (mutating + cookie). No `response_model` leaking keys.
- `POST /wirerouter/interfaces`
- `GET /wirerouter/interfaces/{interface_id}` (existing)
- `PATCH /wirerouter/interfaces/{interface_id}` (also `PUT`)
- `DELETE /wirerouter/interfaces/{interface_id}`
- `POST /wirerouter/interfaces/{interface_id}/peers` (and `POST /wirerouter/peers` with `interface_id`)
- `PATCH /wirerouter/peers/{peer_id}` (also `PUT`); requires `interface_id` query/body
- `DELETE /wirerouter/peers/{peer_id}`; requires `interface_id`

Audit actions: `wirerouter.interface.create|update|delete`, `wirerouter.peer.create|update|delete` (+`error:<code>` result on failure). `resource=f"{core_id}:interface:{name}"` / `f"{core_id}:peer:{peer_id}"`. `wirerouter.*` filter picks up history. `diff_summary` best-effort. `secrets_redacted=true`. Private keys/preshared never in audit.

### Schemas (`backend/app/schemas/wirerouter.py`)

`WireRouterInterfaceCreate`, `WireRouterInterfaceUpdate`, `WireRouterPeerCreate`, `WireRouterPeerUpdate` + field validators (name, key, CIDR, ports, keepalive, endpoint). Export in `schemas/__init__.py`. No private-key/preshared-key echo fields in responses; preshared-key input only. `SettingsUpdate` already rejects secret keys; not used here.

### Frontend (`frontend/src`)

- `services/api.ts`: `createWireRouterInterface`, `updateWireRouterInterface`, `deleteWireRouterInterface`, `createWireRouterPeer`, `updateWireRouterPeer`, `deleteWireRouterPeer` (mutating → CSRF header already added by `request`). Invalidate `wirerouter-interfaces`, `wirerouter-tunnels`, `wirerouter-peers`, `wirerouter-routes`, `wirerouter-dashboard`, `wirerouter-config-history`, `wirerouter-audit`.
- `types/index.ts`: `WireRouterInterfaceCreate/Update`, `WireRouterPeerCreate/Update`.
- `pages/WireRouterInterfaces.tsx`: **Create interface**, **Edit**, **Delete** + **Save**; fields name/listen_port/address/mtu; never show private key; show public key + `private_key_status`.
- `pages/WireRouterTunnels.tsx`: **Add peer**, **Edit peer**, **Remove peer** + **Save**; fields public_key/preshared/endpoint/allowed_ips/keepalive/name; **never show preshared key**; interface selector. Confirm destructive delete.
- Role-gate Administrator/Operator; honest empty/loading/error/success; antislop + `frontend/DESIGN.md`.
- `WireRouterConfigHistory` now populated from `wirerouter.*` audit; no change needed.
- Full Tunnel / Private DNS / Failover remain honest non-goals.

### Packaging

`packaging/systemd/dasher-agent.service` `ReadWritePaths` += `/etc/wireguard` (and `-` optional). 

### Docs

Update `README.md`, `docs/plan.md`, `docs/progress.md`, `docs/REMAINING_WORK_PLAN.md`, `frontend/WireRouter-Design.md`, `docs/RUNNING_AND_TESTING.md`: WireRouter read-only → basic real CRUD (interfaces+peers); still no full-tunnel/private-DNS/failover; secrets not exposed.

## Review focus (uncovered inputs to test)

1. **Duplicate peer `public_key`** on create → 409, no config change, no apply.
2. **Unknown `interface_id` / `peer_id`** → 404, no change.
3. **Invalid inputs**: bad interface name (`/`,`..`,space,too long,`all`,`default`), bad key (not base64-44), bad CIDR/address, `listen_port` 0/65536/negative, `persistent_keepalive` out of range, empty `allowed_ips` (peer with none → still valid in WireGuard? default `[]`; test), malformed `endpoint` → 422.
4. **Apply failure / rollback**: `wg syncconf` fails (or `ip link` fails) → config file restored from backup, runtime restored, 502, audit `error`, no partial CRUD persisted. **Tested with mocked agent `_run`.**
5. **Secret non-leakage**: responses + serialized result + audit contain **no private key**, **no preshared key**; `private_key_status` only. **`wg show all` `private key` never surfaced.**
6. **Atomicity**: concurrent create same name/peer → one wins; no corrupted config. (test atomic write + duplicate check.)
7. **RBAC**: Viewer → 403 on mutations; unauthenticated → 401; CSRF missing → 403 for cookie mutations; `read`-scope API token cannot mutate.
8. **Preserve unknown WireGuard config**: unknown keys/sections survive edit round-trip; `SaveConfig`/`Address`/`DNS` preserved.
9. **Reboot persistence**: generated `/etc/wireguard/<iface>.conf` valid for `wg-quick up`. (validate via `wg-quick strip`.)
10. **`wg-quick`/`wg` missing** → `AgentError`, 502, no file written; graceful.

## What's left to builder

Exact `wireguard_config` parser preservation strategy, `_apply` ordering details, frontend component structure; must satisfy tests above. TDD. No secrets. Keep read-only `wirerouter.snapshot` unchanged.

## Antislop

UI work: repo `frontend/DESIGN.md` + `.opencode/skills/antislop`; honest states; no fabricated data; accessible labels; confirm destructive. (Mode to confirm at execution.)
