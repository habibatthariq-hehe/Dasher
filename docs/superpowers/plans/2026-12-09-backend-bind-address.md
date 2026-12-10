# Backend Listen Address Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an Administrator change the backend listen address from the webapp (all interfaces, loopback, or a specific local interface IP), applied immediately via the agent and persisted across reboot via a systemd drop-in, with health-checked rollback and a terminal recovery command.

**Architecture:** New agent operation `system.bind.set` validates the requested host against locally assigned addresses, writes `/etc/systemd/system/dasher-backend.service.d/bind.conf`, daemon-reloads, schedules a delayed `dasher-backend` restart, then health-checks and rolls the drop-in back on failure. The backend exposes GET/PUT `/api/v1/system/bind`; the Administration page gains a listen-address card; `dasher-admin bind-address` provides terminal show/set/reset as the lockout failsafe. Execution method: Native (owner instructed to build Option A directly).

**Tech Stack:** Python/FastAPI backend, root agent over Unix socket, systemd drop-ins, React/TypeScript frontend.

**Spec:** docs/superpowers/specs/2026-12-09-backend-bind-address-design.md

## Global Constraints

- No arbitrary shell; agent uses fixed argv (`systemctl daemon-reload|restart`) and re-renders validated IPs from `ipaddress` objects only.
- PUT is Administrator-only, audited `system.bind.update`; GET is Administrator+Operator.
- Only wildcard, loopback, or currently assigned local IPs are accepted; anything else is 422 and never writes a drop-in.
- Agent unit gains `Environment=DASHER_BIND_PORT=8000` so its health check knows the port; `DASHER_SYSTEMD_DIR` env / `systemd_system_dir` settings override exists for tests.
- No em dash in new copy. TDD per task; full gates green before deployment.

## Review Focus

- **Lockout:** choosing an address the host does not have must be rejected before any drop-in write; choosing loopback remotely must be recoverable from the terminal (`dasher-admin bind-address reset`).
- **Restart race:** the API response and audit must complete before the backend dies; the restart is delayed by the agent timer, and the health check plus rollback run in the agent after the restart.
- **Rollback correctness:** when the new bind fails its health check, the previous drop-in (or its absence) is restored and the backend restarted again on the old bind.
- **Persistence:** after reboot the drop-in still applies (proven on VM), and package upgrade does not remove it.
- **Injection:** host values reaching the drop-in file or systemctl argv are only ever re-rendered parsed IPs/wildcards.

---

### Task 1: Agent `system.bind.set` operation

**Files:**
- Create: `backend/app/agent/operations/system_bind.py`
- Modify: `backend/app/agent/ipc/protocol.py`, `backend/app/agent/operations/handlers.py`, `backend/app/agent/core/config.py` (`systemd_system_dir` field from `DASHER_SYSTEMD_DIR`, `bind_port` from `DASHER_BIND_PORT` default 8000), `packaging/systemd/dasher-agent.service` (add `Environment=DASHER_BIND_PORT=8000`)
- Test: `tests/unit/test_system_bind.py`, `tests/unit/test_packaging.py` (extend)

**Interfaces:**
- Produces: `set_bind(settings, params: dict, *, schedule_delay: float = 1.0) -> dict` returning `{host, restarting: True}`; helpers `_local_addresses()`, `_validate_host(value)`, `_dropin_path(settings)`, `_health_ok(host, port)`, `_restart_and_check(settings, host, port, previous_content)`.
- Consumes: existing `_systemd` helper patterns in `handlers.py` (implement `_systemctl(args)` locally in `system_bind.py` with `shutil.which` + fixed argv, mirroring `wireguard._run` style).

- [ ] Write failing tests: validation matrix (0.0.0.0, ::, 127.0.0.1, ::1, assigned local IP accepted; non-local and garbage rejected before any file write); drop-in content exact; daemon-reload called; restart scheduled with delay (patch `threading.Timer` or pass `schedule_delay=0.05` and observe); health failure restores previous drop-in content and restarts again (patch `_health_ok` sequence False then True, patch systemctl runner); health success leaves drop-in in place.
- [ ] Run tests. Expected: FAIL.
- [ ] Implement `system_bind.py`; register op in protocol allowlist and handlers dispatch.
- [ ] Run tests + packaging assertions. Expected: PASS.
- [ ] Commit: `feat(agent): system.bind.set with delayed restart and health-checked rollback`.

### Task 2: Backend API GET/PUT /system/bind

**Files:**
- Modify: `backend/app/schemas/auth.py` or a small local schema in `backend/app/api/v1/router.py` (prefer `schemas/auth.py`: `BindUpdate{host: str}` validating via `ipaddress.ip_address` or wildcard literals)
- Modify: `backend/app/api/v1/router.py` (GET returns effective env host/port via `os.getenv` at call time plus `monitoring.get_interfaces()`; PUT Administrator-only calls agent op `system.bind.set` through the existing `_agent_call` helper and audits `system.bind.update`)
- Test: `tests/unit/test_system_bind_api.py` (new, TestClient pattern following `test_dhcp_no_pool.py`)

**Interfaces:**
- Produces: `GET /api/v1/system/bind -> {host, port, addresses}`; `PUT /api/v1/system/bind {host} -> {host, restarting: true}`.
- Consumes: Task 1 agent contract.

- [ ] Write failing tests: GET shape for Administrator and Operator, Viewer 403; PUT calls agent with `{host}` and returns restarting; PUT invalid literal 422 without agent call; PUT as Operator 403; agent `invalid_parameters` maps to 422.
- [ ] Run tests. Expected: FAIL.
- [ ] Implement.
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(api): system bind GET/PUT endpoints`.

### Task 3: `dasher-admin bind-address` terminal recovery

**Files:**
- Modify: `scripts/dasher_admin.py` (subcommand group `bind-address` with optional positional action `show|reset`, `set <host>` form via sub-subparsers or args handling; drop-in path from `DASHER_SYSTEMD_DIR` env default `/etc/systemd/system`; `--no-restart` flag; direct file write/remove plus fixed-argv systemctl daemon-reload/restart when restarting; IP literal validation only, no locality check in terminal context)
- Test: `tests/unit/test_dasher_admin_cli.py` (extend)

**Interfaces:**
- Produces: nested subparsers `dasher-admin bind-address [show]` (default when no action given), `dasher-admin bind-address set <host> [--no-restart]`, `dasher-admin bind-address reset [--no-restart]`; show prints effective drop-in host or package default note.

- [ ] Write failing tests in a temp systemd dir: set writes exact drop-in content, show reads it back, reset removes it, garbage host rejected rc=2, set with `--no-restart` does not invoke systemctl (assert via PATH-shadowed fake systemctl script in temp dir placed first on PATH only when restart enabled path is exercised with the fake recording calls).
- [ ] Run tests. Expected: FAIL.
- [ ] Implement.
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(cli): dasher-admin bind-address show/set/reset recovery`.

### Task 4: Administration page listen-address card

**Files:**
- Modify: `frontend/src/types/index.ts` (`BackendBind`, `BackendBindUpdate`), `frontend/src/services/api.ts` (`backendBind()`, `updateBackendBind(host)`), `frontend/src/pages/Administration.tsx` (card: current bind/port, preset radio All interfaces/Loopback/Specific interface with interface select from enumerated addresses, derived new URL, confirm dialog, save mutation with notice)
- Test: extend frontend tests only if a suitable harness exists for Administration (check `frontend/src/pages/*.test.tsx` patterns; otherwise rely on build + VM verification and note it)

**Interfaces:**
- Consumes: Task 2 contracts exactly.

- [ ] Write failing frontend test if harness fits: specific-interface selection submits that interface's primary IPv4; loopback preset submits `127.0.0.1`.
- [ ] Run `make test-frontend`. Expected: FAIL (new test).
- [ ] Implement.
- [ ] Run `make test-frontend` and `make build`. Expected: PASS.
- [ ] Commit: `feat(frontend): backend listen address control in Administration`.

### Task 5: Docs, package, VM verification, review, push

**Files:**
- Modify: `README.md`, `docs/RUNNING_ON_DEBIAN.md` (listen-address section incl. recovery), `docs/progress.md`

- [ ] Full gates: `make test`, `make lint`, `make test-frontend`, `make build`, `make deb-verify`.
- [ ] Rebuild `.deb` on Debian 13 VM, install on both VMs.
- [ ] VM proof on Debian 12: GET bind shows `0.0.0.0`; PUT loopback via API (connection drops as designed); external curl to VM IP:8000 fails, loopback health OK; reboot VM, still loopback-only; recover with `dasher-admin bind-address reset` over Ansible/SSH shell; external reachability restored on a wildcard bind; test setting a specific interface IP (the VM's LAN IP) the same way, then reset to `0.0.0.0`.
- [ ] Whole-branch review (fresh subagent), fix pass for Critical/Important with RED-to-GREEN tests.
- [ ] Commit docs, push `master`, report remaining VPS blockers.
