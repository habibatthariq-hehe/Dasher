# WireRouter WireGuard-native CRUD Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add real, safe WireGuard-native basic CRUD for **interfaces + peers** (create/read/update/delete + save), backed by the root agent writing `/etc/wireguard/<iface>.conf` + applying safely, and synced into the frontend with Administrator+Operator access.

**Architecture:** Unprivileged FastAPI backend adds mutating `/api/v1/wirerouter/*` routes (RBAC + audit + CSRF via existing middleware), translating to new **allowlisted agent ops** `wirerouter.interface.*` / `wirerouter.peer.*`. The root agent validates, backs up, writes WireGuard config atomically (preserving unknown keys), applies with `wg-quick strip` + `wg syncconf` / `ip link`, verifies, and **rolls back on failure**. Native WireGuard config stays authoritative; **no private keys or preshared keys are returned**; `wirerouter.*` audit rows are written for Configuration History. Existing read-only `wirerouter.snapshot` and 13 GETs remain unchanged. Frontend adds CRUD forms + API calls; antislop + existing `frontend/DESIGN.md`.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 (audit only), `wireguard-tools` (`wg`, `wg-quick`), `iproute2` (`ip`), SQLite; React + TypeScript + TanStack Query + Vitest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-05-wirerouter-crud-design.md`

## Global Constraints

- Keep existing read-only endpoints + `wirerouter.snapshot` intact; **additive** changes only. No new deps. No arbitrary shell; agent `_run` safe env `PATH`/`LC_ALL`, no shell. `SO_PEERCRED` + allowlist unchanged.
- **No secrets out**: generated WireGuard private key stored in `/etc/wireguard/<iface>.conf`, **never returned**; peer **preshared key** stored, **never returned**; `private_key_status` only; no secrets in audit/logs. Peers supply their own `public_key`; **no peer keypair output**.
- **Safe change**: validate → backup → atomic temp+rename write (preserve mode/owner; preserve unknown config keys/sections) → apply → verify → **rollback restore backup + re-apply on failure**; no partial persisted CRUD on `AgentError`. Native config source of truth; DB only for audit.
- **RBAC**: mutations `require_roles("Administrator","Operator")`; reads unchanged; CSRF via existing middleware for cookie mutations. **Audit**: `record_audit(action="wirerouter.interface.*|wirerouter.peer.*", resource="<core>:interface:<name>|<core>:peer:<key>", result="success|error:<code>")`; `AUDIT_PREFIX="wirerouter."`.
- **Validation**: interface name `^[A-Za-z0-9_=+.-]{1,15}$`, not `all`/`default`, no `/`, no `..`; WireGuard key base64-44 `[A-Za-z0-9+/]{43}=`; CIDR via `ipaddress`; `listen_port` 1-65535; `persistent_keepalive` 0-65535; `endpoint` `host:port`; `allowed_ips` CIDR list. `peer_id == public_key`. Rename/key-change out of scope.
- **Agent**: `wireguard_dir` `DASHER_WIREGUARD_DIR` default `/etc/wireguard`; `wg-quick strip` + `wg syncconf`; `ip link add/del`, `ip address`, `ip link set`; `wg genkey`/`wg pubkey`. Packaging `ReadWritePaths` += `/etc/wireguard`. **Mutation error contract:** 422 invalid (`invalid_parameters`+Pydantic); 404 unknown (`not_found`); 409 duplicate (`conflict`); 502 all other `AgentError`→audit `error:<code>`. Mutations use `_agent_mutation`. Python `>=3.11`, ruff `E,F,I`, line-length 180. No em dashes in code/docs/tests. antislop + `frontend/DESIGN.md` for UI; honest empty/loading/error/success; confirm destructive; accessible labels; no fabricated data.
- **TDD**; `pytest`; frontend Vitest. No `TBD`. No transcript code in plan.

## Review Focus

1. **Duplicate peer `public_key`** on `wirerouter.peer.create` → 409, no config change, no `wg syncconf`. Test.
2. **Unknown `interface_id`/`peer_id`** → 404, no change. Test.
3. **Invalid input** → 422, no file written, no apply: bad interface name, bad key, bad CIDR/address, port `0`/`65536`/negative, keepalive out of range, malformed `endpoint`, name `all`/`default`. Test.
4. **Apply failure + rollback**: `wg syncconf` (or `ip link`) fails → backup restored + re-applied, 502, audit `error`, no partial persisted change. Test with mocked `_run`.
5. **Secret non-leakage**: result + serialized + audit contain no private key / no preshared key; `private_key_status` only; `wg show all private key` not surfaced. Test.
6. **Preserve unknown WireGuard config**: unknown keys/sections + `Address`/`DNS`/`SaveConfig` survive edit round-trip; `wg-quick strip` valid output. Test.
7. **RBAC/CSRF**: Viewer→403, unauthenticated→401, CSRF-missing→403 (cookie mutation), `read`-scope token→403 on mutation. Test.
8. **Robustness**: `wg`/`wg-quick`/`ip` missing → `AgentError`, 502, no file written; concurrent same-name/peer create safe (atomic + duplicate check); no partial config. Test.
9. **`allowed_ips` empty** peer allowed; `endpoint` optional; `preshared_key` optional. Test. **`public_key` immutable** (update key→422; key change = delete+create). Test.
10. **Reboot-persistence**: written `/etc/wireguard/<iface>.conf` valid for `wg-quick up`. Test via `wg-quick strip`. **Atomic write** temp+rename + mode/owner preserved. Test.

---

### Task 1: WireGuard config model, parser, renderer, atomic writer, backup

**Files:**
- Create: `backend/app/agent/operations/wireguard_config.py`
- Test: `tests/unit/test_wireguard_config.py`

**Interfaces:**
- Consumes: stdlib only.
- Produces: `parse_wg(text: str) -> WgConfig`; `WgConfig.render() -> str`; `WgConfig.sections`; `WgConfig.find_peer(public_key) -> WgPeer | None`; `WgConfig.add_peer(WgPeer)`; `WgConfig.update_peer(public_key, **fields)`; `WgConfig.remove_peer(public_key) -> bool`; `WgConfig.set_interface(**fields)`; `WgPeer` (public_key, preshared_key, endpoint, allowed_ips, persistent_keepalive, name, extra); `write_atomic(path, content, mode, uid, gid)`; `backup(path) -> Path`; `restore(backup, path)`. **Unknown keys/sections preserved.** `# name=` comment round-tripped.

- [ ] **Step 1: Write failing tests** for parse/render round-trip, unknown-key preservation, peer add/update/remove, `find_peer`, atomic write + mode preservation, backup/restore. Include `[Interface]` `PrivateKey`/`ListenPort`/`Address` + `[Peer]` `PublicKey`/`AllowedIPs`/`Endpoint`/`PersistentKeepalive`/`PresharedKey` + unknown `Foo=bar`.
- [ ] **Step 2: Run, expect FAIL** `pytest tests/unit/test_wireguard_config.py -q`
- [ ] **Step 3: Implement `wireguard_config.py`.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(wirerouter): wireguard config parse/render + atomic write`.

### Task 2: Validation + key generation + safe apply

**Files:**
- Create: `backend/app/agent/operations/wirerouter_crud.py` (validation + `_genkey` + `_apply_syncconf` + `_backup/_restore` + `_verify`; CRUD added in Tasks 3-4)
- Test: `tests/unit/test_wirerouter_crud.py`

**Interfaces:**
- Consumes: `wireguard_config`, `..core.config.AgentSettings`, `_run`-style safe subprocess (reuse `wireguard._run`, `COMMAND_ENV`).
- Produces: `validate_interface_name`, `validate_key`, `validate_optional_key`, `validate_cidr`, `validate_allowed_ips`, `validate_port`, `validate_keepalive`, `validate_endpoint`; `genkey() -> (private, public)`; `_apply_syncconf(iface, conf_path)`, `_verify(iface)`, `_backup`, `_restore`. `wireguard_dir(settings)`. Errors `ValueError`.

- [ ] **Step 1: Failing tests** for validators (valid/invalid cases incl Review Focus 3, 9), keygen shape (44-char base64; `pubkey(genkey)` stable; **private != public**; no logging), `_apply_syncconf` invoking `wg-quick strip` + `wg syncconf` with safe env (mock `_run`), rollback ordering on apply failure. `_run` None when `wg`/`wg-quick` missing.
- [ ] **Step 2: Run FAIL.**
- [ ] **Step 3: Implement validation + keygen + safe apply + rollback in `wirerouter_crud.py`.**
- [ ] **Step 4: Run PASS.**
- [ ] **Step 5: Commit** `feat(wirerouter): validation, keygen, safe apply + rollback`.

### Task 3: Agent interface CRUD ops

**Files:**
- Modify: `backend/app/agent/operations/wirerouter_crud.py`
- Test: `tests/unit/test_wirerouter_crud.py`

**Interfaces:**
- Produces: `interface_create(settings, params) -> dict`, `interface_update(settings, params) -> dict`, `interface_delete(settings, params) -> dict`. Exact keys per spec. **No private key in result.** Validate → backup → atomic write → apply → verify → rollback. `ip link add/del`, `ip address`, `ip link set up`. Use `wireguard.snapshot` for verification + `private_key_status`. `wireguard_dir`. `interface_id == name`.

- [ ] **Step 1: Failing tests** (mock `_run`, temp `wireguard_dir`): create generates + stores private key, returns public key only, file `[Interface]` correct, applies; duplicate name→error, no apply; invalid name→error; update listen_port/address/mtu applies + preserves private key + unknown keys; delete removes file + link; **rollback on `wg syncconf` failure restores file**; **no private key/preshared in result**; `wg` missing→error, no file written.
- [ ] **Step 2: Run FAIL.**
- [ ] **Step 3: Implement `interface_create/update/delete`.**
- [ ] **Step 4: Run PASS.**
- [ ] **Step 5: Commit** `feat(wirerouter): agent interface CRUD + safe rollback`.

### Task 4: Agent peer CRUD ops

**Files:**
- Modify: `backend/app/agent/operations/wirerouter_crud.py`
- Test: `tests/unit/test_wirerouter_crud.py`

**Interfaces:**
- Produces: `peer_create(settings, params)`, `peer_update(settings, params)`, `peer_delete(settings, params)`. `interface_id`, `peer_id==public_key`. `public_key` required + validated; **no generated peer key output**; `preshared_key` optional stored not returned; `endpoint`,`allowed_ips`,`persistent_keepalive`,`name`. No-op unknown iface→error. `wg syncconf`. rollback.

- [ ] **Step 1: Failing tests**: add peer writes `[Peer]`, applies, returns peer_id; **duplicate public_key→409-style error, no apply**; update endpoint/allowed_ips/keepalive/preshared; `public_key` in update→error; remove peer; unknown peer→error; unknown iface→error; **rollback on apply failure**; **preshared key never returned**; `# name=` preserved; empty `allowed_ips` ok; preserve unknown keys. 
- [ ] **Step 2: Run FAIL.**
- [ ] **Step 3: Implement `peer_create/update/delete`.**
- [ ] **Step 4: Run PASS.**
- [ ] **Step 5: Commit** `feat(wirerouter): agent peer CRUD + rollback`.

### Task 5: Agent allowlist + dispatch

**Files:**
- Modify: `backend/app/agent/ipc/protocol.py` (`ALLOWED_OPERATIONS`)
- Modify: `backend/app/agent/operations/handlers.py` (`dispatch`)
- Test: `tests/unit/test_wirerouter_crud.py`, `tests/unit/test_agent_ipc.py`

**Interfaces:**
- Consumes: `wirerouter_crud.interface_*`/`peer_*`.
- Produces: allowlisted ops `wirerouter.interface.create|update|delete`, `wirerouter.peer.create|update|delete`; `handlers.dispatch` routes. `wirerouter.snapshot` unchanged. Invalid params→`invalid_parameters`. **Unknown `interface_id`/`peer_id`→`not_found`; duplicate name/`public_key`→`conflict`.** `test_agent_ipc` regression.

- [ ] **Step 1: Failing test** ops allowed + dispatched (mock CRUD fns); non-allowlisted→error; `wirerouter.snapshot` still works. Run FAIL.
- [ ] **Step 2:** add ops + routing. Run PASS. Commit `feat(wirerouter): allowlist + dispatch CRUD ops`.

### Task 6: Pydantic schemas

**Files:**
- Create: `backend/app/schemas/wirerouter.py`
- Modify: `backend/app/schemas/__init__.py`
- Test: `tests/unit/test_wirerouter_schemas.py`

**Interfaces:**
- Produces: `WireRouterInterfaceCreate`, `WireRouterInterfaceUpdate`, `WireRouterPeerCreate`, `WireRouterPeerUpdate`; exported. Validators (name/key/CIDR/port/keepalive/endpoint). **No private-key/preshared-key output fields.** `interface_id`/`peer_id` via path. `public_key` required on peer create; immutable on update.

- [ ] **Step 1: Failing tests** valid/invalid payloads + no-secret-output. Run FAIL.
- [ ] **Step 2:** implement + export. Run PASS. Commit `feat(wirerouter): CRUD schemas`.

### Task 7: REST mutations + RBAC + audit + error mapping

**Files:**
- Modify: `backend/app/api/v1/wirerouter.py`
- Test: `tests/unit/test_wirerouter_crud.py` (API), reuse `test_wirerouter.py` regression

**Interfaces:**
- Consumes: schemas (Task 6), `_agent_call`-style agent call + `record_audit`, `require_roles("Administrator","Operator")`, `get_db`, `Request`.
- Produces endpoints (all `/api/v1/wirerouter`): `POST /interfaces`, `PATCH|PUT /interfaces/{interface_id}`, `DELETE /interfaces/{interface_id}`, `POST /interfaces/{interface_id}/peers`, `POST /peers`, `PATCH|PUT /peers/{peer_id}`, `DELETE /peers/{peer_id}` (peer `interface_id` query/body). Returns agent result (no secrets); `audit action="wirerouter.interface.*|wirerouter.peer.*"`; 422 invalid; 404 `not_found`; 409 `conflict`; 502 other `AgentError`→`error:<code>`; `_agent_mutation`; CSRF via middleware. **No `_snapshot` for mutations.** No `record_audit` for reads. `core_id=socket.gethostname()`.

- [ ] **Step 1: Failing API tests** with `TestClient`, patched `call_agent`: create/update/delete interface + peer; **Viewer→403; unauth→401; CSRF missing→403**; **`wirerouter.*` audit written; no secrets in response or audit**; 502 on `AgentError`; 404/409 mapping; **config/history + `/audit` include new `wirerouter.*`**; read-only `GET`s regression.
- [ ] **Step 2: Run FAIL.**
- [ ] **Step 3:** implement endpoints + audit + role + error mapping. Run PASS. Commit `feat(wirerouter): CRUD REST + RBAC + audit`.

### Task 8: Frontend types + API client

**Files:**
- Modify: `frontend/src/types/index.ts`, `frontend/src/services/api.ts`
- Test: `frontend/src/services/api.test.ts`

**Interfaces:**
- Consumes: backend Task 7.
- Produces: `WireRouterInterfaceCreate/Update`, `WireRouterPeerCreate/Update`; `createWireRouterInterface`, `updateWireRouterInterface`, `deleteWireRouterInterface`, `createWireRouterPeer`, `updateWireRouterPeer`, `deleteWireRouterPeer`. `request` adds CSRF for mutating; no secrets sent/received. Query invalidation set.

- [ ] **Step 1: Failing Vitest** for new calls (method/url/body, CSRF, invalidation, no private key fields). Run FAIL. 
- [ ] **Step 2:** implement. Run PASS. Commit `feat(wirerouter): frontend types + CRUD api`.

### Task 9: WireRouterInterfaces CRUD UI

**Files:**
- Modify: `frontend/src/pages/WireRouterInterfaces.tsx`
- Test: `frontend/src/pages/WireRouterInterfaces.test.tsx`

**Interfaces:** Consumes Task 8. 
- Produces Create/Edit/Delete + Save; fields name/listen_port/address/mtu; never show private key; show public_key + `private_key_status`; role-gate Admin+Operator; empty/loading/error/success; confirm delete; invalidation. antislop + `frontend/DESIGN.md`. **No fabricated data.**

- [ ] **Step 1: Failing Vitest** render + create + edit + delete + save + role + states + no-private-key. Run FAIL. 
- [ ] **Step 2:** implement. Run PASS. Commit `feat(wirerouter): interfaces CRUD UI`.

### Task 10: WireRouterTunnels peer CRUD UI

**Files:**
- Modify: `frontend/src/pages/WireRouterTunnels.tsx`
- Test: `frontend/src/pages/WireRouterTunnels.test.tsx`

**Interfaces:** Consumes Task 8. 
- Produces Add peer / Edit peer / Remove peer + Save; interface selector; public_key/preshared/endpoint/allowed_ips/keepalive/name; **never show preshared key**; role-gate; states; confirm remove; invalidation. 

- [ ] **Step 1: Failing Vitest** render + add + edit + remove + role + no-secret + states. Run FAIL. 
- [ ] **Step 2:** implement. Run PASS. Commit `feat(wirerouter): peer CRUD UI`.

### Task 11: Packaging + docs + full verification

**Files:**
- Modify: `packaging/systemd/dasher-agent.service` (`ReadWritePaths` += `-/etc/wireguard`)
- Modify: `README.md`, `docs/plan.md`, `docs/progress.md`, `docs/REMAINING_WORK_PLAN.md`, `frontend/WireRouter-Design.md`, `docs/RUNNING_AND_TESTING.md`, `docs/AGENTS.md`(if needed)
- Modify tests as needed.

**Interfaces:** docs only + unit `test_packaging`. 

- [ ] **Step 1:** add `/etc/wireguard` to `ReadWritePaths`. Update docs: read-only→basic real CRUD (interfaces+peers); still no full-tunnel/private-DNS/failover/route/core CRUD; **no secrets**; safe apply + rollback; `wirerouter.*` history; RBAC. 
- [ ] **Step 2: Full verify** `pytest`, `ruff check backend tests`, `make test-frontend`, `make build`, `make deb-verify`. Expect PASS. Re-run TDD self-review (writing-plans): spec coverage, no secrets, rollback tested, RBAC tested. 
- [ ] **Step 3: Commit** `feat(wirerouter): real WireGuard CRUD + packaging + docs`.

## Self-review (writing-plans)

1. **Spec coverage:** Approach A + slice interfaces+peers → T1-T11; agent ops → T3-T5; REST/RBAC/audit → T7; no-secret → T2-T10; safe apply/rollback → T2-T4; preserve unknown → T1; history `wirerouter.*` → T7; persistence → T1+T3; packaging `/etc/wireguard` → T11; docs → T11; honest non-goals retained. **No gaps.**
2. **Step scan:** each step one action + checkable; no `TBD`; signatures explicit; no transcript bodies.
3. **Type consistency:** `WireRouterInterfaceCreate/Update`, `WireRouterPeerCreate/Update`, `wireguard.interface_*`, `wireguard.peer_*`, `wirerouter.interface.create|update|delete`, `wirerouter.peer.create|update|delete`, `peer_id==public_key`, `interface_id==name`, `private_key_status`, `wirerouter.*`, `wireguard_dir`. Consistent across tasks.
4. **Review Focus:** 10 items each mapped to a test in owning task. 
5. **Proportion:** plan not transcript; bodies omitted; TDD.

## Execution handoff

**Plan complete and saved to `docs/superpowers/plans/2026-12-05-wirerouter-crud.md`.** Review it. Pick execution:

- **Subagent-driven** — fresh subagent per task + reviewer (most thorough; costlier).
- **Native** — implement task-by-task in this session via `executing-plans`, one final review (cheapest).

**Recommend Native**, because tasks share interfaces (`wireguard_config`, `wirerouter_crud`, schemas, `call_agent`, api.ts, pages) and are tightly ordered; the plan is explicit. Then invoke `test-driven-development`. No em dashes. No secrets. 

Which execution approach, and does the plan capture what you want?
