# WireRouter VPS Profile Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make WireRouter fully functional on a single VPS: boot-persistent WireGuard interfaces with start/stop, opt-in forwarding/NAT/kill-switch applied by the agent, managed routes, tunnel modes with one-time client profile download, and Private DNS settings plus BIND9 forwarders.

**Architecture:** The agent keeps the existing proven interface apply path (`ip link` + `wg syncconf` + address/MTU restore, backup/rollback in `wirerouter_crud.py`) and gains a datapath generator module that renders one global nft ruleset file, sysctl drop-in content, and marked `PostUp`/`PreDown` hook lines from validated intent. The same commands are executed at apply time as fixed argv (`sysctl -w`, `nft -f`, `ip route`) and rendered into hooks for `wg-quick` at boot. The backend adds schemas/endpoints for routing fields, start/stop, settings, and client profiles; the frontend turns the Full Tunnel, Private DNS, and Routing pages from read-only placeholders into working forms over those endpoints. Execution method for this run: Native (owner said "start building Option A"; same method as the previous WireRouter CRUD plan).

**Tech Stack:** Python 3.11/3.13 FastAPI backend, root agent over Unix socket, WireGuard (`wg`, `wg-quick`), iproute2, nftables, sysctl, BIND9 adapter, React + TypeScript frontend.

**Spec:** docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md (including the Builder-check decisions section, which is normative for mechanisms).

## Global Constraints

- No arbitrary shell and no user-supplied command fragments anywhere; agent executes fixed argv only (generated `PostUp` text is executed solely by `wg-quick` at boot).
- Server private keys and preshared keys never leave the agent. Client private keys leave exactly once inside a created client profile response and are never persisted, audited, or logged by the backend.
- All mutations: Administrator or Operator role, CSRF, `wirerouter.*` audit actions, secret-free audit/history output.
- Error contract unchanged: 422 invalid, 404 not found, 409 conflict, 502 agent failure.
- Existing validators (`validate_interface_name`, `validate_key`, `validate_cidr`, `validate_address`, `validate_allowed_ips`, `validate_port`, `validate_endpoint`, `validate_keepalive`, `validate_mtu`) are reused; `validate_address` is extended to comma-separated dual-stack lists.
- No em dash characters in new user-facing copy or commit messages.
- Every task: write failing tests first, run them red, implement, run green, commit. `make test`, `make lint`, `make test-frontend`, `make build` all pass before the branch is considered done.

## Review Focus

- **Stopped-interface mutation:** an operator edits peers/routes on a stopped interface; expected: config updates, no kernel apply attempted, no 502.
- **Hook ownership:** an interface already has operator-written `PostUp`; expected: unmarked lines survive routing enable/disable byte-for-byte, only `# dasher-wg` marked lines are replaced.
- **Multi-interface datapath:** two routing interfaces exist, one is deleted; expected: global ruleset regenerated without it, the survivor keeps forwarding/NAT, forwarding sysctls stay enabled.
- **Client secret handling:** profile creation response is the only place a client private key appears; expected: audit rows, logs, and config history contain the public key only, and a second fetch of the same profile is impossible.
- **Boot hook failure:** a generated `PostUp` line failing at boot must not silently half-configure; expected: the `nft delete table` pre-clean is failure-tolerant (`|| true` in generated text), the load itself is validated with `nft -c` before being written.

---

### Task 1: Datapath generator (agent, pure rendering)

**Files:**
- Create: `backend/app/agent/operations/wirerouter_datapath.py`
- Test: `tests/unit/test_wirerouter_datapath.py`

**Interfaces:**
- Produces: `render_nft_ruleset(interfaces: list[dict], egress: str | None) -> str` where each interface dict has `name`, `address` (string, may be dual-stack comma list), `client_subnets: list[str]`, `routing_enabled: bool`, `nat6: bool`; `render_sysctl_dropin(forward_v4: bool, forward_v6: bool) -> str`; `managed_hook_lines(...)` returning `(post_up_lines, pre_down_lines)` argv tuples; `MARKER = "# dasher-wg"`; `strip_managed_hooks(text: str) -> str` and `apply_managed_hooks(text, post_up, pre_down) -> str` operating on raw config text at line level; `client_subnets_for(config_dict)`.
- Consumes: existing validators from `wirerouter_crud.py`.

- [ ] Write failing tests: ruleset contains masquerade per routing interface subnet and forward accept only for client subnets; non-routing interfaces contribute nothing; egress `None` omits masquerade; sysctl drop-in exact content for v4-only, v6-only, both, neither; hook strip/apply round-trip preserves unmarked operator lines byte-for-byte and re-apply is idempotent.
- [ ] Run: `.venv/bin/python -m unittest tests.unit.test_wirerouter_datapath -v` Expected: FAIL (module missing).
- [ ] Implement `wirerouter_datapath.py` with the signatures above. Hook text lines end with ` # dasher-wg`. The nft pre-clean line is `nft delete table inet dasher_wg 2>/dev/null || true # dasher-wg` (only inside generated hook text).
- [ ] Run the test file again. Expected: PASS.
- [ ] Commit: `feat(wirerouter): add datapath generator for forwarding, NAT and hooks`.

### Task 2: Agent datapath application + dual-stack addresses

**Files:**
- Modify: `backend/app/agent/operations/wirerouter_crud.py` (extend `validate_address` to comma lists; add `_datapath_apply(settings, changed_interface=None)` and `_datapath_remove_hooks(...)` helpers using `wireguard._run` fixed argv: `sysctl -w ...`, `nft -c -f <tmp>`, `nft -f <persisted>`, `ip route replace|del ...`; write `<wireguard_dir>/dasher-wg.nft` and `/etc/sysctl.d/99-dasher-wirerouter.conf` via existing atomic write helpers; honor `DASHER_SYSCTL_CONF` test override on settings via `getattr(settings, "sysctl_conf", "/etc/sysctl.d/99-dasher-wirerouter.conf")`)
- Modify: `backend/app/agent/operations/handlers.py`, `backend/app/agent/ipc/protocol.py` (allowlist additions in Task 4 share this edit; do the protocol additions for all new ops here)
- Test: `tests/unit/test_wirerouter_datapath.py` (extend), `tests/unit/test_wireguard_config.py` (address list parsing if needed)

**Interfaces:**
- Produces: `_collect_managed_interfaces(wireguard_dir) -> list[dict]` scanning `*.conf` files through the existing parser; `_apply_datapath(settings)` regenerating global ruleset/sysctl/routes for all routing-enabled interfaces and executing fixed argv; `_remove_managed_hooks(conf)` used on routing disable/delete.
- Consumes: Task 1 generator.

- [ ] Write failing tests with mocked `wireguard._run`: enabling routing on one interface writes sysctl drop-in, validates then loads nft ruleset, sets forwarding via sysctl argv; deleting the last routing interface removes hooks and writes no-forwarding drop-in; dual-stack `validate_address("10.8.0.1/24, fd00::1/64")` passes, garbage element fails; when `nft -c` validation fails, the previously persisted ruleset file and live table are left untouched and the error propagates for rollback.
- [ ] Run targeted tests. Expected: FAIL.
- [ ] Implement. Route application: for each routing interface with `routes`, run `ip route replace <cidr> dev <name>` at apply; removal runs `ip route del <cidr> dev <name>` tolerating failure.
- [ ] Run targeted tests + `tests.unit.test_wirerouter_crud`. Expected: PASS (existing CRUD behavior unchanged when routing disabled).
- [ ] Commit: `feat(wirerouter): apply forwarding, NAT and routes from agent datapath`.

### Task 3: Interface lifecycle: boot persistence, start/stop, routing fields, stopped-state mutations

**Files:**
- Modify: `backend/app/agent/operations/wirerouter_crud.py` (interface create/update accept `routing_enabled`, `nat6`, `boot_persistent`, `routes`; render managed hooks on those paths; `_enable_boot_persistence(name)`/`_disable_boot_persistence(name)` symlink helpers under `<wireguard_dir>/../../systemd/system/multi-user.target.wants` resolved from settings with test override `getattr(settings, "systemd_wants_dir", ...)`; `interface_start`/`interface_stop` with idempotent `ip link set up/down` plus datapath re-apply on start; mutation helpers branch on kernel presence via `wg show <name>` rc: stopped means config-only write plus read-back verify, no syncconf)
- Modify: `backend/app/agent/operations/wireguard_config.py` only if hook rendering needs parser support for multi-line `PostUp` values (prefer raw-text hook injection in `wirerouter_crud.py` to avoid parser changes)
- Modify: `packaging/systemd/dasher-agent.service` (remove `ProtectKernelTunables=true`; add `-​/etc/sysctl.d` and `-​/etc/systemd/system` to `ReadWritePaths`)
- Test: `tests/unit/test_wirerouter_crud.py` (extend), `tests/unit/test_packaging.py` (unit assertions)

**Interfaces:**
- Produces: `interface_start(settings, params)`, `interface_stop(settings, params)` returning `{interface_id, state: "up"|"down", started|stopped: True}`; create/update responses gain `routing_enabled`, `boot_persistent`, `routes`, `egress` fields.
- Consumes: Tasks 1-2.

- [ ] Write failing tests: create with `routing_enabled=true, boot_persistent=true` creates symlink and marked hooks in the written config; update toggling routing off strips marked hooks and regenerates datapath; start/stop on stopped/running interface both succeed; peer create on stopped interface writes config without calling syncconf; packaging asserts no `ProtectKernelTunables=true` and the new ReadWritePaths entries.
- [ ] Run targeted tests. Expected: FAIL.
- [ ] Implement, reusing `_iface_lock`, backup/restore, and `_verify` patterns. Rollback on datapath failure restores backup config and re-applies original via existing restore helpers.
- [ ] Run targeted tests. Expected: PASS.
- [ ] Commit: `feat(wirerouter): boot persistence, start/stop and routing fields for interfaces`.

### Task 4: Snapshot union with on-disk configs + managed-route marking + egress

**Files:**
- Modify: `backend/app/agent/operations/wireguard.py` (`snapshot()` unions parsed `/etc/wireguard/*.conf` with live `wg show` data: disk-only interfaces appear with `state: "down"`, peers keep parsed fields including `name`; routes gain `managed: bool` by matching rendered managed `PostUp` route lines; add top-level `egress_ip` from `ip route get 1.1.1.1` src parsing, `None` when unavailable)
- Test: `tests/unit/test_wirerouter.py` (extend)

**Interfaces:**
- Produces: snapshot dict additions compatible with existing frontend types (new optional fields only).
- Consumes: `wireguard_config.parse` existing parser, `wirerouter_datapath` marker constant.

- [ ] Write failing tests: temp wireguard dir with one stopped config and a mocked live `wg show` for another interface yields both interfaces, disk-only marked down, peer name preserved; a route present in managed PostUp text is flagged managed, a system route is not; egress_ip parsed from mocked `ip route get` output.
- [ ] Run test. Expected: FAIL.
- [ ] Implement union merge (live data wins for counters/handshake; disk fills missing interfaces/peers).
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(wirerouter): snapshot unions on-disk configs and marks managed routes`.

### Task 5: Backend schemas and API endpoints (routing fields, start/stop, settings, client profiles)

**Files:**
- Modify: `backend/app/schemas/wirerouter.py` (add `routing_enabled: bool = False`, `nat6: bool = False`, `boot_persistent: bool = True`, `routes: list[str]` to interface create/update with CIDR validation; new `WireRouterSettingsUpdate`, `ClientProfileCreate` schemas with mode enum `disabled|split|full`, networks/exclusions CIDR validation)
- Modify: `backend/app/api/v1/wirerouter.py` (pass new fields through `_agent_mutation`; `POST /wirerouter/interfaces/{id}/start|stop`; `GET/PATCH /wirerouter/settings` backed by the settings table with `wirerouter.` keys, audited, Admin+Operator; `POST /wirerouter/client-profiles` resolving endpoint precedence override > settings > snapshot `egress_ip` and DNS precedence override > settings, calling agent op, returning profile text once with `Cache-Control: no-store`)
- Test: `tests/unit/test_wirerouter_schemas.py`, `tests/unit/test_wirerouter_crud.py` API class (extend)

**Interfaces:**
- Produces: `POST /wirerouter/client-profiles` request `{interface_id, name, mode, split_networks?, exclusions?, behind_nat?, endpoint?, dns_primary?, dns_secondary?, mtu?}` response `{peer_public_key, tunnel_addresses, client_config, mode}`; `GET /wirerouter/settings` response `{endpoint, dns_primary, dns_secondary, dns_forwarders}`.
- Consumes: Task 6 agent op contract `wirerouter.client_profile.create` params `{interface_id, name, mode, split_networks, exclusions, endpoint, dns_servers, mtu, persistent_keepalive}` returning `{peer_public_key, tunnel_addresses, client_config}`.

- [ ] Write failing tests: schema rejects bad CIDR in routes/mode networks; start/stop endpoints call agent with right ops and audit; settings PATCH persists and GET returns values, Viewer role gets 403 (extend existing role test patterns); client-profile endpoint sends resolved endpoint/DNS and response contains server-assigned public key, audit row contains no private key material (assert the issued fake private key string appears nowhere in audit rows).
- [ ] Run tests. Expected: FAIL.
- [ ] Implement schemas/endpoints; settings helpers `_get_wr_setting/_set_wr_setting` using the existing `Setting` model (check `backend/app/models` for the exact model and the existing `/settings` handlers in `backend/app/api/v1/router.py` to mirror).
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(wirerouter): API for routing fields, start/stop, settings and client profiles`.

### Task 6: Agent client profile creation

**Files:**
- Modify: `backend/app/agent/operations/wirerouter_crud.py` (add `client_profile_create(settings, params)`: lock interface, load config, allocate next free IPv4 host `/32` and IPv6 `/128` from interface address networks skipping used peer `AllowedIPs` and the interface address, genkey, add peer with `name`, rendered comment via existing peer name support, `PersistentKeepalive` from param, backup/write/syncconf-or-config-only per kernel presence, build client config text from mode presets; register in `handlers.py` dispatch and protocol allowlist)
- Test: `tests/unit/test_wirerouter_crud.py` (extend)

**Interfaces:**
- Produces: the Task 5 contract above. Mode presets: `full` -> `0.0.0.0/0` (+ `::/0` if v6 present) preceded by exclusion CIDRs; `split` -> validated `split_networks` (default interface networks); `disabled` -> AgentError validation.
- Consumes: `genkey`, `validate_*`, `WgPeer` with `name`, Task 3 stopped-state rules.

- [ ] Write failing tests with mocked `_run`/`genkey`: allocation skips `.1` interface and existing peer `.2` giving `.3`; full mode client AllowedIPs exact; split mode exact; returned client_config contains generated private key and server peer in config contains only the public key; duplicate peer on retry after partial failure returns 409 or cleans up (assert config unchanged after injected syncconf failure via existing rollback pattern).
- [ ] Run tests. Expected: FAIL.
- [ ] Implement.
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(wirerouter): agent client profile creation with tunnel modes`.

### Task 7: Private DNS forwarders via BIND9 (phase 3)

**Files:**
- Modify: `backend/app/agent/operations/bind9.py` and `bind9_zone.py` as needed (new op `dns.bind9.forwarders.set`: manage a marked block `# dasher-forwarders-begin`/`# dasher-forwarders-end` inside the options file resolved as `named.conf.options` beside the configured `bind9` path when present, else inside the configured file; validate IPs, refuse a forwarder equal to any configured server address param; use existing backup/stage/validate via `named-checkconf` fallback/`config.apply.staged` machinery, reload `named.service` through existing reload helper)
- Modify: `backend/app/agent/operations/handlers.py`, `backend/app/agent/ipc/protocol.py`, `backend/app/api/v1/wirerouter.py` (`PATCH /wirerouter/settings` with `dns_forwarders` triggers the agent op after settings save; validation error mapping preserved)
- Test: `tests/unit/test_bind9.py` (extend), API mocks in `tests/unit/test_wirerouter_crud.py`

**Interfaces:**
- Consumes: existing BIND9 staging/validation helpers; settings contract from Task 5 (`dns_forwarders: list[str]`).
- Produces: managed forwarder block rendering is idempotent and preserves all content outside the markers; the Private DNS status can report forwarders-applied by reading the marked block back in the same op response (`forwarders_applied: list[str]`).

- [ ] Write failing tests: setting forwarders renders/removes the marked block idempotently on a fixture options file, preserves surrounding lines byte-for-byte, rejects self-forwarder and invalid IPs, API PATCH with forwarders calls the agent op after saving settings.
- [ ] Run tests. Expected: FAIL.
- [ ] Implement; if the existing BIND9 staging model cannot express this cleanly within the task, stop and note the blocker in the commit/PR description rather than inventing a parallel write path.
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(wirerouter): manage BIND9 forwarders for private DNS`.

### Task 8: Frontend real controls

**Files:**
- Modify: `frontend/src/types/index.ts` (routing fields on interface types, managed flag on routes, settings and client-profile types), `frontend/src/services/api.ts` (start/stop, settings GET/PATCH, client-profile POST, interface create/update payload fields)
- Modify: `frontend/src/pages/WireRouterInterfaces.tsx` (start/stop buttons, boot-persistent and routing toggles in create/edit forms), `frontend/src/pages/WireRouterRouting.tsx` (managed route add/delete form), `frontend/src/pages/WireRouterFullTunnel.tsx` (datapath status card, endpoint display, client profile form with mode/NAT/MTU presets and one-time download/copy), `frontend/src/pages/WireRouterPrivateDNS.tsx` (settings form: endpoint, client DNS, forwarders; status text)
- Test: `frontend/src/pages/WireRouterInterfaces.test.tsx`, `frontend/src/pages/WireRouterTunnels.test.tsx` (extend patterns), new `frontend/src/pages/WireRouterFullTunnel.test.tsx` if the harness supports it cleanly

**Interfaces:**
- Consumes: Task 5 endpoint contracts exactly as written there.
- Produces: working pages; no page claims a capability the backend does not have (Failover/Cores copy adjusted only to state single-core honestly, no fake controls).

- [ ] Write failing frontend tests for: profile form submits mode `full` with keepalive preset payload; routing form submits a managed route; settings form submits forwarders separately from client DNS. (If a page has no existing test harness pattern, add the smallest render-and-submit test that follows `WireRouterInterfaces.test.tsx`.)
- [ ] Run `make test-frontend`. Expected: FAIL.
- [ ] Implement types/api/pages with existing `Card`, `Button`, `inputClass`, and `EmptyState` patterns; no em dash in new copy.
- [ ] Run `make test-frontend` and `make build`. Expected: PASS.
- [ ] Commit: `feat(wirerouter): real controls for tunnel modes, routes, profiles and private DNS`.

### Task 9: Docs, package rebuild, VM end-to-end, push

**Files:**
- Modify: `README.md` (WireRouter row and usage), `docs/progress.md`, `docs/REMAINING_WORK_PLAN.md` (status of WireRouter and remaining VPS blockers section 8 of the spec)
- No code files (verification only)

- [ ] Run full gates: `make test`, `make lint`, `make test-frontend`, `make build`, `make deb-verify`. Expected: all pass (228+ backend tests).
- [ ] Stage package tree (`make deb` locally; `dpkg-deb` is absent on the dev host), build the `.deb` on the Debian 13 VM, fetch it to `dist-deb/`, install on both VMs via Ansible.
- [ ] VM end-to-end on Debian 13 (install `wireguard-tools`, `nftables`, `procps` if missing): create routing-enabled boot-persistent interface via API, create client profile (full mode), assert `net.ipv4.ip_forward=1`, `nft list table inet dasher_wg` non-empty, managed route present, client config parses with `wg-quick strip`; reboot VM and re-assert interface up, forwarding on, NAT table loaded; delete interface and assert symlink/hooks/sysctl drop-in cleaned up.
- [ ] Defer or delete: record the exact results, including any failure, in `docs/progress.md`. Fix forward-only (small, in-scope) or stop and report.
- [ ] Commit docs, push `master` to GitHub, and report the remaining VPS blockers from spec section 8.
