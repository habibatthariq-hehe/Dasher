# Trailmark Structural Analysis: Dasher Manager (2026-12-13)

Tool: trailmark 0.10.0 (CLI and `uv run --with trailmark` Python API).
Skill workflow: `trailmark-structural` (detect languages, build graph,
run `QueryEngine.preanalysis()` with all four passes, summarize attack
surface, hotspots, proxy nodes, and subgraphs). Version-gated fields were
probed with `hasattr()` before use, per the skill instructions.

Important caveat on scope: the canonical run analyzes the project root,
which includes the `dist-deb/` build tree (staged package copies of the
backend plus minified frontend bundles). Of 18,411 graph nodes, 7,810 are
`dist-deb` duplicates. Counts below are reported as returned by the
canonical run, with source-only figures called out where they were
recomputed by filtering `dist-deb`. Hotspot ranks in the canonical top-25
are dominated by minified React bundle functions; the source-only top 15
is listed instead.

## Summary

- Languages detected: Python, JavaScript, TypeScript, Bash
  (350 source files: 241 Python, 56 JavaScript, 52 TypeScript, 1 Bash;
  the JavaScript count is mostly `dist-deb` bundle copies).
- Nodes: 18,411 total (9,765 functions, 363 classes, 7,859 proxies).
- Call edges: 43,778.
- Entrypoints: 313 (306 untrusted_external, 7 trusted_internal).
- Parse diagnostics: 5 TypeScript TSX grammar `syntax_error` entries, one
  each in `frontend/src/components/ServerSwitcher.test.tsx`,
  `frontend/src/pages/Operations.tsx`,
  `frontend/src/pages/WireRouterFailover.tsx`,
  `frontend/src/pages/WireRouterRouting.tsx`, and
  `frontend/src/pages/WireRouterTunnels.tsx`. The frontend type-checks and
  builds with tsc/Vite, so these are Trailmark TSX grammar limitations on
  specific ranges, not source errors. Trust reduced completeness for those
  five files' graphs.

## Preanalysis (all four passes)

| Pass | Result |
|---|---|
| Blast radius | 2,901 high-blast nodes (threshold 10) out of 18,411 annotated; max radius 1,030 |
| Entrypoints | 313 total; 1,121 reachable nodes; 306 untrusted_external, 7 trusted_internal |
| Privilege boundaries | 138 boundary nodes |
| Taint propagation | 816 tainted nodes from 306 taint sources |

## Subgraphs

| Subgraph | Nodes | Edges |
|---|---|---|
| `entrypoint_reachable` | 1,121 | 3,063 |
| `entrypoints` | 313 | 0 |
| `entrypoints:trusted_internal` | 7 | 0 |
| `entrypoints:untrusted_external` | 306 | 0 |
| `high_blast_radius` | 2,901 | 5,704 |
| `privilege_boundary` | 138 | 339 |
| `tainted` | 816 | 2,207 |

Attack surface (first 25 returned): the 7 trusted CLI `main()` entrypoints
(agent, watchdog, `dasher-admin`, `build_deb`, plus `dist-deb` duplicates),
followed by untrusted external API routes (`auth_status`, `bootstrap`,
`login`, and the remaining FastAPI handlers), each marked
`kind: api`, `asset_value: high`, trust `untrusted_external`. This matches
the architecture: one HTTP API surface plus CLI entrypoints, with the
root agent reachable only through the backend and its allowlist. No
`attributes` key was present on attack-surface entries in this build.

Proxy nodes: 7,859 unresolved/proxy nodes in the graph (sample includes
stdlib and dynamic calls such as `pathlib.Path`, `os.getenv`,
`json.loads`, `pwd.getpwnam`). No `.trailmark/links.toml` exists in this
repo, so there are no declared `proxy.external:*` cross-language links;
the SSH agent transport and the backend-to-agent socket protocol are
exactly the kind of boundary such a links file could model explicitly in
future work.

Type references: the `type_references` method exists in this build.
Sampled first 25 nodes: 6 had references, all Python annotations
(for example `AgentSettings` on `append_audit`,
`backend/app/agent/core/audit.py:9`). Frontend components mostly carry no
type references in the graph.

## Complexity hotspots, source only (cyclomatic complexity >= 10)

69 source functions meet the threshold (336 including `dist-deb`
duplicates). Top 15 by complexity:

| Complexity | Location | Function |
|---|---|---|
| 60 | `scripts/dasher_admin.py:732-921` | `_cmd_restore` |
| 49 | `backend/app/agent/operations/wireguard.py:310-601` | `snapshot` |
| 43 | `backend/app/agent/operations/handlers.py:41-144` | `dispatch` |
| 39 | `backend/app/agent/operations/kea_config.py:416-492` | `mutate_config` |
| 39 | `backend/app/agent/operations/wirerouter_crud.py:310-405` | `_rollback_apply_inner` |
| 34 | `backend/app/agent/operations/bind9.py:336-445` | `dispatch_bind9` |
| 33 | `backend/app/agent/operations/watchdog.py:50-142` | `run_check` |
| 28 | `backend/app/agent/operations/bind9.py:225-315` | `_set_forwarders` |
| 27 | `backend/app/agent/operations/wirerouter_crud.py:769-865` | `_interface_update_inner` |
| 27 | `backend/app/agent/operations/wirerouter_crud.py:1230-1327` | `_client_profile_create_inner` |
| 24 | `backend/app/agent/operations/kea.py:216-286` | `dispatch_kea` |
| 24 | `backend/app/agent/operations/wireguard.py:55-130` | `_parse_wg_show` |
| 24 | `frontend/src/pages/Dhcp.tsx:11-575` | `DhcpPage` |
| 23 | `scripts/dasher_admin.py:644-729` | `_cmd_backup` |
| 22 | `backend/app/agent/operations/wirerouter_crud.py:1100-1155` | `_peer_update_inner` |

Reading: the hotspots concentrate exactly where prior reviews said the
risk lives: the agent dispatch layer, the WireRouter CRUD/rollback paths,
the Kea/BIND9 adapters, and the `dasher-admin` backup/restore CLI. The
three `dispatch*` functions are operation-switch tables (complexity from
branch count, inherent to the allowlist design). `_cmd_restore` (60) and
`snapshot` (49) are the two genuinely large sequential workflows worth
continued test coverage. The frontend large components (`DhcpPage`
24) reflect page-size, not security boundary logic.

## Notes and limitations

- Re-running against a tree without `dist-deb/` (or with a source policy
  excluding it) would roughly halve node counts and remove duplicate
  entrypoints. The canonical numbers above include it because the skill
  snippet analyzes the target directory as given.
- Taint and blast-radius passes are only as complete as call resolution:
  7,859 proxy nodes (stdlib, dynamic dispatch through the agent operation
  table, shell-outs to fixed executables) are unresolved by design, so
  taint chains that cross process boundaries (backend to agent over the
  socket, console to remote agent over SSH) are represented as entrypoint
  sets rather than continuous flows.
- Five TSX files have partial graphs due to grammar diagnostics (above).

Full JSON payload from the canonical run was generated during this
analysis (languages, summary, preanalysis, attack surface, hotspots,
proxy nodes, subgraphs, type reference samples). This digest is the
durable record in the repo.
