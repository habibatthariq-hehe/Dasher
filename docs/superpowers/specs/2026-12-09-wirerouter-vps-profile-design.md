# WireRouter VPS Profile: Real Single-Server WireGuard Routing

**Status:** Proposed, awaiting human approval.
**Date:** 2026-12-09
**Scope decision:** Option A (single-VPS router profile), chosen by the project owner over full multi-core failover (Option B) and config-generation only (Option C).

## 1. Intent and why

Dasher must be deployable on a VPS with a public IP as the management plane for a real WireGuard router: tunnel modes that actually route client traffic, forwarding and NAT applied by the agent, a kill-switch, client DNS policy, client profile export, real route management, and Private DNS backed by the existing BIND9 adapter. Today WireRouter is a read-only snapshot plus basic interface/peer CRUD; the Full Tunnel and Private DNS pages honestly report that their endpoints are not implemented.

Success means: on a fresh Debian 12/13 VPS with `wireguard-tools`, `iproute2`, and `nftables` installed, an operator can create an interface and a client through Dasher, download the client config, connect a client, and have client traffic forwarded and NATed out of the VPS, with all of it surviving a reboot, and every change reversible through the existing backup/rollback machinery.

## 2. Current state (evidence)

- Agent allowlist contains exactly six WireRouter mutation operations: `wirerouter.interface.create|update|delete` and `wirerouter.peer.create|update|delete` (`backend/app/agent/ipc/protocol.py`, `backend/app/agent/operations/handlers.py:103`). Apply is `wg syncconf` with backup, verify, and rollback (`backend/app/agent/operations/wirerouter_crud.py`).
- The WireGuard config renderer already preserves `PostUp`, `PreDown`, `DNS`, `Table`, and `FwMark` as known interface keys (`backend/app/agent/operations/wireguard_config.py:13-14`), and peer fields include `AllowedIPs`, `Endpoint`, and `PersistentKeepalive`.
- Read endpoints for status, dashboard, cores, interfaces, tunnels, peers, routes, topology, failover, and config history exist (`backend/app/api/v1/wirerouter.py`), all derived from a single `wirerouter.snapshot` agent operation. Routes in the snapshot come from live `ip route` output.
- The agent service unit runs as root with `ProtectKernelTunables=true`, `RestrictAddressFamilies=AF_UNIX AF_NETLINK`, and `ReadWritePaths` covering the config directories plus `/etc/wireguard` (`packaging/systemd/dasher-agent.service`). Kernel tunables are therefore read-only inside the agent namespace; `sysctl -w` from the agent process will not work.
- `wg syncconf` applies interface and peer settings to the kernel but does **not** execute `PostUp`/`PreDown`. Those only run under `wg-quick`, for example via the `wg-quick@<interface>.service` template at boot.
- Kernel interfaces created with `syncconf` do not survive a reboot unless `wg-quick@<interface>` is enabled. Current CRUD does not manage that enablement.

## 3. Goals

### G1. Boot persistence and interface lifecycle (phase 1, simple but crucial)

- Creating an interface through Dasher also enables `wg-quick@<interface>.service` by creating the standard `multi-user.target.wants` symlink, unless the caller opts out (`boot_persistent: false`). Deleting the interface removes the symlink. The agent unit gains `-​/etc/systemd/system` in `ReadWritePaths` for exactly this.
- Runtime apply keeps the current proven path (`ip link` plus `wg syncconf` plus address/MTU restore in `wirerouter_crud.py`); it is not switched to `wg-quick up/down` cycles. At boot, `wg-quick@` creates the interface from the same config file and executes the rendered `PostUp` lines. Documented edge: manually starting `wg-quick@<iface>` while Dasher already raised the interface will fail with "already exists"; operators use the Dasher start/stop toggle instead.
- New agent operations `wirerouter.interface.start` and `wirerouter.interface.stop` run fixed-argv `ip link set dev <validated-name> up|down`. Stopping also flushes that interface's Dasher NAT table rules via the G2 machinery; starting re-applies routes and datapath state.
- Rollback of a failed apply restores the backup config and re-applies it with the existing syncconf restore path, unchanged.

### G2. Forwarding, NAT, and kill-switch (phase 1)

One generator in the agent turns validated intent into two equivalent forms: a list of fixed argv commands (executed by the agent at apply time, no shell) and the corresponding `PostUp`/`PreDown` lines rendered into the interface config (executed by `wg-quick` at boot):

- Forwarding: `sysctl -w net.ipv4.ip_forward=1` (and `net.ipv6.conf.all.forwarding=1` when the interface has an IPv6 address), plus a managed drop-in `/etc/sysctl.d/99-dasher-wirerouter.conf` written by the agent so forwarding is also correct independent of interface state. Turning forwarding off happens only when the last Dasher-managed interface is deleted or stops it; the agent computes this from the configs it manages.
- NAT: an `nftables` inet table owned by Dasher (`dasher_wg`) with a forward chain (policy drop; established/related accepted; WireGuard ingress to egress accepted for managed client subnets) and a postrouting masquerade rule for managed client subnets leaving the egress interface. The egress interface is resolved at apply time from the default route. `nft -c -f` validates the rendered file before anything is loaded; loading uses fixed argv `nft -f <tmpfile>`. `PreDown` (and Dasher-side delete/stop) flushes the table.
- Kill-switch, server side: because the forward chain policy is drop and the only accept path for client subnets is via the WireGuard interface rules loaded while the tunnel is up, client traffic can never be forwarded out the physical interface directly when the tunnel is down. The UI labels this honestly as server-side forward isolation; it does not claim to configure kill-switch behavior on client devices.

No agent process ever executes a shell string from config. `PostUp` lines in the config file are agent-generated from validated parts and are executed only by `wg-quick` itself at boot, which is the standard WireGuard mechanism.

### G3. Managed routes (phase 1)

- Interface create/update gains an optional `routes` field: a list of destination CIDRs. The generator renders `ip route replace <cidr> dev <interface>` into `PostUp` and the matching `ip route del` into `PreDown`, and at Dasher apply time runs the same fixed-argv `ip route` commands.
- Snapshot route enrichment: routes that match managed `PostUp` lines are marked managed and editable through the Routing page; other system routes stay read-only and are labeled as such.
- Deleting the interface removes its managed routes through the normal down path.

### G4. Tunnel modes and client profiles (phase 2)

Modes are a **client-side** routing decision and must not be confused with the server peer's `AllowedIPs` (cryptokey routing back to the client):

- Server peer `AllowedIPs` = the client's tunnel address(es), for example `10.8.0.2/32`. This stays managed by existing peer CRUD.
- Client profile `AllowedIPs` = what the client sends into the tunnel, by mode:
  - `disabled`: profile mode off; no client profile is offered.
  - `split`: operator-selected networks (validated CIDRs), defaulting to the interface subnet.
  - `full`: `0.0.0.0/0` and `::/0` when IPv6 is configured, with optional LAN exclusion CIDRs (for example the VPS's private management network) rendered as more-specific entries ahead of the defaults.
- New agent operation `wirerouter.client_profile.create` (params: interface, name, mode, split networks, exclusions, DNS override, endpoint override, MTU override): allocates the next free tunnel address inside the interface subnet (IPv4 first free host; IPv6 `/128` from the interface prefix), generates a keypair with the existing `genkey`, creates/updates the server peer (tunnel `/32` in `AllowedIPs`, `PersistentKeepalive=25` when the client is marked behind NAT), and returns a one-time client config text.
- The client private key leaves the agent exactly once, inside that returned config, over the authenticated Admin+Operator API. It is never persisted by the backend, never written to audit or history (audit records profile name, interface, and public key only), and cannot be re-downloaded. Reissue means deleting the peer and creating a new profile. This is a deliberate, documented exception to the existing no-secrets-in-output rule, and it is the only WireGuard secret Dasher ever returns.
- Client profile identity is stored as a `# dasher-client: <name>` comment above the peer section (WireGuard ignores comments; the existing renderer preserves unknown lines). The UI lists these peers by name, falling back to a shortened public key.
- Download UX is simple on purpose: one `Download .conf` button plus copy-to-clipboard. QR rendering is a stretch goal behind a future frontend dependency decision, not phase 2 core.

### G5. Private DNS (phases 2-3)

- Phase 2 (policy push): WireRouter DNS settings (primary, secondary, optional mode label with Hybrid as default) stored in the existing non-secret settings store, validated as IPs, and baked into every subsequently issued client profile as its `DNS`. Changing settings affects new profiles; existing clients keep their downloaded config until reissued, which the UI states plainly.
- Phase 3 (serving): the VPS runs the existing BIND9 adapter. The Private DNS page gains: forwarder configuration applied through the existing BIND9 transaction flow (not new direct file writes), a view over internal zones/records served by the existing DNS pages, and honest diagnostics (resolver reachability of the configured upstreams, and whether client profiles point at this server). Split-horizon via BIND9 views is explicitly out of the first increment; the Hybrid default is clients use the VPS resolver for internal names and upstreams for the rest, achieved by BIND9 forwarding, no unrestricted public resolver is exposed by configuration guidance in the UI (loopback/WireGuard-interface listen guidance text).

### G6. Frontend completion

- **Full Tunnel page**: per-interface card with mode controls at profile creation, forwarding/NAT status (from snapshot plus new fields), kill-switch state, endpoint display, and client profile creation/download. The current "not implemented" empty state is removed only for capabilities this design actually ships.
- **Routing page**: managed-route form (destination CIDR, interface) against the `routes` interface field, managed/system route labeling, delete for managed routes.
- **Private DNS page**: settings form (primary/secondary DNS, endpoint), status and diagnostics, links into the existing DNS pages for zones.
- **Failover and Cores pages**: remain honest single-core status. No fake controls; copy states Dasher manages one core (this server) and multi-core failover is not implemented.
- All mutations require Administrator or Operator plus CSRF through the existing API client, and destructive actions keep the existing confirmation pattern. No em dash characters in new copy (project antislop rule, DURING mode).

### G7. Simple but crucial extras (included, not optional)

- Boot persistence (G1) and start/stop toggle in the Interfaces UI.
- Client profile download (G4) with `PersistentKeepalive=25` preset for NATed clients (phone hotspots, home routers) as a checkbox defaulting on for new profiles.
- MTU preset guidance: interface MTU field already exists; the profile form defaults to the interface MTU and offers 1420 as a one-click cloud-VPS preset.
- Server endpoint shown in the Full Tunnel card (detected egress IP or manual override), because a wrong endpoint is the most common WireGuard client failure.
- Handshake recency surfaced from snapshot peer data so an operator can see whether a client ever connected.

## 4. Security constraints (unchanged rules, extended)

- No arbitrary shell, no user-supplied command fragments, fixed-argv execution only (the single `wg-quick` boot-hook exception in G2 is agent-generated content executed by `wg-quick` itself, never by the agent).
- Server private keys and preshared keys never leave the agent (existing rule, unchanged). Client private keys follow the G4 one-time rule.
- Every mutation is Administrator or Operator, CSRF-protected, audited with `wirerouter.*` actions, and secret-free in audit/history output.
- All new inputs (CIDRs, routes, addresses, names, endpoints, DNS IPs) go through the existing validators in `wireguard_config.py`/`wirerouter_crud.py` or schema validators in `schemas/wirerouter.py`; invalid input is 422, unknown interface/peer is 404, conflicts (duplicate tunnel address, duplicate public key) are 409, agent failures are 502, matching the existing CRUD contract.
- Backups are taken before any config change (existing `_write_preserve` machinery), including the sysctl drop-in when forwarding is toggled.

## 5. Approaches and trade-offs

- **Option A (chosen): single-VPS router profile.** Datapath rendered into `wg-quick` hooks plus equivalent agent-side fixed commands; boot persistence via `wg-quick@`; client profiles with one-time secrets; Private DNS via settings push then existing BIND9 flow. Trade-off: persistent-interface updates bounce carrier briefly, and forwarding at boot depends on `wg-quick` hook execution, both accepted and tested.
- **Option B (rejected for now): full multi-core.** Needs remote agents and inter-core health/failover machinery that does not exist in Dasher's single-server architecture. Deferred until a multi-server design exists; the UI must not pretend otherwise.
- **Option C (rejected): config generation only.** Would leave forwarding/NAT/routing as copy-paste snippets for the operator, failing the "real function on a VPS" requirement.

## 6. Phasing

1. **Phase 1, datapath:** boot persistence and start/stop, forwarding/NAT/kill-switch generation and application, managed routes, snapshot enrichment, Routing page CRUD, Full Tunnel page datapath status and toggles.
2. **Phase 2, profiles:** tunnel modes, client profile creation/download with address allocation, endpoint and DNS settings, Full Tunnel page completion, Private DNS settings form.
3. **Phase 3, Private DNS serving:** BIND9 forwarder application through the existing DNS transaction flow, diagnostics, internal-zone surfacing.

Each phase ends with the full test suite green and a VM end-to-end pass before the next begins.

## 7. Testing and verification

- Unit: hook rendering is idempotent and reversible (apply then remove returns the config to its prior bytes), address allocation skips used hosts, mode presets produce exact `AllowedIPs`, validators reject malformed routes/CIDRs/endpoints, profile creation never persists the client private key outside the single response.
- API: mocked-agent tests in the existing `test_wirerouter_crud.py` style for every new endpoint, including 401/403 role gates and 422/404/409/502 mapping.
- Frontend: Vitest coverage for the new forms (payload shape, mode presets, download wiring) following the existing component test patterns.
- VM end-to-end on Debian 13 (and install check on Debian 12): install `wireguard-tools` and `nftables`; create interface and client profile in the UI; confirm `net.ipv4.ip_forward=1`, the `dasher_wg` nft table loaded, client traffic NATed (verified by a client namespace or second VM pinging an external target); reboot and confirm interface, forwarding, and NAT are restored without touching the server; delete the interface and confirm hooks, symlink, sysctl drop-in, and rules are cleaned up; confirm rollback restores the previous config after a forced failure.

## 8. Known VPS blockers outside this design

Documented for the owner's follow-up list, intentionally not solved here: HTTPS termination and trusted-proxy handling for the management UI on a public IP (including the current unconditional `X-Forwarded-Proto` trust), host firewall rules for ports 8000 and the WireGuard listen port, off-host backup of `/etc/wireguard` and the database, unattended security updates, and monitoring/alerting for tunnel health. The post-implementation report will list these as the remaining deployment blockers.

## Builder-check decisions (2026-12-09, added after review)

Resolved before planning, recorded here so the plan argues from settled points:

1. **Datapath execution model:** `ProtectKernelTunables=true` is removed from `dasher-agent.service` (the unit gains `-​/etc/sysctl.d` and `-​/etc/systemd/system` in `ReadWritePaths`); all other hardening stays. The agent applies forwarding/NAT/routes with fixed-argv `sysctl`/`nft`/`ip` at apply time; the same commands are rendered as `PostUp`/`PreDown` lines for `wg-quick` at boot. The persisted nft ruleset lives at `<wireguard_dir>/dasher-wg.nft` (from `DASHER_WIREGUARD_DIR`), generated globally (see 4), so boot hooks reference a file that survives reboot.
2. **Snapshot union:** snapshot unions on-disk `/etc/wireguard/*.conf` configs with live kernel interfaces, so stopped interfaces remain visible, startable, editable, and deletable. Any `.conf` in the WireGuard directory is Dasher-manageable; ownership of hook lines follows decision 10 in the builder list (marker `# dasher-wg` suffix).
3. **Routing opt-in:** forwarding/NAT/kill-switch generation is opt-in per interface via `routing_enabled` (default false), plus `nat6` (default false) and `boot_persistent` (default true) fields on interface create/update. Legacy interfaces are unchanged until routing is enabled.
4. **Global nft model:** one generator renders the global `dasher_wg` ruleset from all routing-enabled interfaces (client subnets from interface address networks and peer `AllowedIPs`); egress is resolved at generation time from the default route. Any interface/peer/routing mutation regenerates and reloads the whole file; each interface `PostUp` reloads the same file idempotently (`nft delete table ... || true` rendered only inside the agent-generated hook text that `wg-quick` executes, never agent-executed shell).
5. **State transitions:** runtime apply stays `syncconf`-based (see G1 amendment). Mutations to a stopped interface update the config only and skip kernel apply, verifying by read-back parse. Start/stop are idempotent (`ip link set up/down` succeeds in either state). `boot_persistent` and `routing_enabled` are toggleable on update, including for pre-existing interfaces.
6. **Address model:** one `address` field, upgraded to accept a comma-separated dual-stack list (`10.8.0.1/24, fd00::1/64`), validated per element. Profile allocation assigns a `/32`, a `/128`, or both. IPv6 is forward-only unless `nat6` is enabled.
7. **Endpoint/DNS settings:** dedicated `GET/PATCH /wirerouter/settings` (Administrator + Operator, audited), stored in the existing settings table under `wirerouter.*` keys, separate from the Administrator-only global `/settings`. Precedence: per-profile override, then global settings, then detected egress IP (new snapshot field). Client DNS (`dns_primary`, `dns_secondary`) and BIND9 forwarders (`dns_forwarders`) are separate settings (see 9).
8. **Rollback:** transient failure rollback only, matching existing WireRouter CRUD. Durable rollback of successful changes is out of scope; successful changes are reversed by editing/deleting through the same APIs. The success criterion in section 1 is read with this meaning.
9. **Private DNS phase 3:** client DNS settings point clients at this server; BIND9 forwarders are a separate list applied by a new agent operation that manages a marked block in BIND9's options file through the existing backup/apply/reload machinery, refusing a forwarder equal to the server's own addresses.
10. **Hook ownership:** generated hook lines carry a `# dasher-wg` trailing comment marker. Rendering strips only marked lines, preserves unmarked operator hooks, and appends the managed block after them. Apply-then-remove with routing on returns the config to its previous bytes (covered by unit test).

## 9. Non-goals

Multi-core failover and active-active HA, multi-server management, Amnezia/obfuscation transports, kernel module packaging, and any change to how server private keys are handled.
