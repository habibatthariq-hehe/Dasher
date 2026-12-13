# Trailmark Variant Neighborhood

Seed source: F1 in `CODE-REVIEW-2026-12-13.md` (password change does not
revoke API tokens), bound and expanded with Trailmark 0.10.0
(`uv run --with trailmark`, `QueryEngine` with native `callers_of`,
`callees_of`, `entrypoint_paths_to`, `type_references`, and subgraph
membership). All candidates below are review targets, not confirmed
findings. Graph similarity and semantic similarity are labelled
separately.

## Seed

- Finding: F1, password change and CLI password reset revoke sessions but
  not scoped API tokens, so a stolen token survives the account-recovery
  action.
- Bound node: `backend.app.security:revoke_all_sessions`
  (`backend/app/security/__init__.py:104-109`), the shared session-revocation
  sink. Seed instance: `backend.app.api.v1.router:change_password`
  (`backend/app/api/v1/router.py:211-226`), one of only two direct source
  callers (`entrypoint_paths_to(seed)` returns exactly `change_password`
  and `logout_all`).
- Root cause: credential-lifecycle code was written against the Session
  table only. Session revocation is centralized in `revoke_all_sessions`;
  the ApiToken lifecycle has its own single-token revoke helper, but no
  password-lifecycle caller ever invokes any ApiToken revocation. The
  missing step is a whole-table (per-user) token revocation at password
  change/reset time.

## Candidate Summary

| Rank | Candidate | Reason | Reachability | Confidence |
|---|---|---|---|---|
| High | `scripts.dasher_admin:_cmd_reset_password` (`scripts/dasher_admin.py:128-139`) | Same sink, same file cluster as seed path: CLI password reset calls `revoke_all_sessions` and never touches ApiToken. Semantic twin of the seed. | Trusted-internal CLI; high_blast_radius subgraph only | Medium: graph edge is indirect via the `_backend` dynamic binding dict (`dasher_admin.py:69-86`), not a direct call edge |
| High | `backend.app.api.v1.router:logout_all` (`router.py:167-176`) | Distance 1 shared sink: second direct caller of `revoke_all_sessions`. Same missing ApiToken step; applicability depends on intent (logout versus compromise response). | Untrusted external entrypoint; entrypoint_reachable, tainted, high_blast_radius | High binding, Medium semantic applicability |
| Medium | `backend.app.api.v1.router:revoke_session_endpoint` (`router.py:296-312`) | Distance 2, same critical type (SessionModel): deletes one session row by owner-filtered query. Review whether single-session revoke should ever cascade; expected negative, tokens are independent credentials. | Untrusted external; tainted, high_blast_radius | High |
| Low | `backend/app/services/main.py` (`login`, `logout`, `authenticate`) | Shares token-state sinks (`issue_session`, `revoke_session`, `hash_token`) but the router is never mounted (dead code, see Interface siblings). | Graph marks it untrusted_external entrypoint; actually unreachable in the deployed app | High binding, Low reachability |
| Low | `scripts.dasher_admin:_cmd_set_role` (`scripts/dasher_admin.py:154-163`) | Same file/module and same critical type (User) as the seed twin: role change with no session/token revocation. Mitigated because role is re-read from DB on every request in `get_current_user`. | No subgraph membership found (not reachable/tainted in graph) | Medium |
| Low | `backend.app.api.v1.router:login`, `router:bootstrap` (via `issue_session` callers of `hash_token`) | Same token-state sink family: issuing a fresh session coexists with old API tokens. Expected by design; listed for completeness. | Untrusted external; tainted | High |

Negative controls (semantically correct handling, kept to calibrate
follow-up searches): `router:revoke_api_token_endpoint`
(`router.py:279-292`) already revokes tokens correctly through
`revoke_api_token` (`security/__init__.py:186-192`), and `router:logout`
(`router.py:152-163`) revokes exactly one session, which matches its
intent.

## Graph Neighborhoods

### Shared Callers

Direct callers of the seed sink (`callers_of(revoke_all_sessions)`,
dist-deb/test copies excluded): `change_password` (seed instance) and
`logout_all`. Both are untrusted-external entrypoints and members of the
tainted and high_blast_radius subgraphs. `_cmd_reset_password` does not
appear as a direct graph caller: the CLI reaches the backend through a
dynamically built function table in `_backend`
(`scripts/dasher_admin.py:69-86`), and the edge list shows `_backend` as
the caller instead. This is a dynamic-dispatch blind spot in the graph,
recorded here because the candidate is nevertheless the strongest semantic
match.

### Shared Callees / Sinks

Callees of the seed are all unresolved proxies (`db.query(SessionModel)
.filter(user_id).all()`, `db.delete`, `db.commit`), too generic to expand
further without a candidate flood (thousands of `db.query` callers). The
useful shared-state sink is one level out: `hash_token` callers are
`get_current_user`, `issue_session`, `issue_api_token`, and
`revoke_session`. That set defines the token-state neighborhood used for
the Medium and Low rows above. `get_current_user` (the token consumer,
`security/__init__.py:195-223`) is in high_blast_radius and is the reason
any lifecycle gap matters: it authenticates bearer tokens without
reference to password state.

### Entrypoint Path Neighbors

`entrypoint_paths_to(seed)` returned exactly two paths, both length 2:
`logout_all -> revoke_all_sessions` and `change_password ->
revoke_all_sessions`. Same-caller expansion (other callees of each caller)
surfaces only the expected family (`hash_password`, `verify_password`,
`clear_auth_cookies`, `record_audit` for `change_password`), confirming
no third credential-lifecycle callee hides in either caller.

### Interface Or Implementation Siblings

None in the inheritance sense: the seed family has no interface or adapter
siblings. The structural sibling is the parallel Session/ApiToken pair of
helpers in one module (`revoke_session`/`revoke_all_sessions` versus
`revoke_api_token`, plus `issue_session`/`issue_api_token`). The asymmetry
is the pattern: sessions have a bulk revoke used by lifecycle code;
tokens have only a per-token revoke used by the management endpoint.
`backend/app/services/main.py` is a second, legacy implementation of the
auth surface (`login` returns a session token in the response body,
`logout` revokes it, `authenticate` duplicates the login check with no
rate limiting). It is never mounted (`backend/app/main.py:39` includes
only the v1 router), so it is unreachable today; if it were mounted, the
same missing-token-lifecycle question would apply with weaker surrounding
controls. Recommended handling is removal of the dead router, not variant
patching.

### Type / State Neighbors

`type_references(seed)` returned only `ORMSession` and `int`, which is not
useful expansion. The productive state dimension is shared tables:
candidates touching `SessionModel` or `ApiToken` rows. By that measure the
neighborhood is small and fully enumerated above (session list/revoke
endpoints, token create/list/revoke endpoints, `get_current_user`).

## Variant-Analysis Handoff

- Root cause: password-lifecycle handlers revoke Session rows through the
  shared helper but never revoke the user's ApiToken rows, and no bulk
  token-revoke helper exists to call.
- Keep specific: a function that (a) writes a new password hash and
  (b) calls `revoke_all_sessions`, checked for an ApiToken revocation in
  the same function body. True positive: `change_password`
  (`router.py:211`). Same shape via dynamic dispatch:
  `_cmd_reset_password` (`dasher_admin.py:128`).
- Abstract: any credential-lifecycle handler (password change/reset,
  logout-all, role change, future deactivate) that mutates account
  security state without an ApiToken lifecycle decision. The abstract
  form needs intent review, because single-session logout (negative
  example) is correct as-is.
- Suggested searches:
  - Semgrep/AST: callers of `revoke_all_sessions` whose body contains no
    `ApiToken` reference and no `revoke_api_token` call. Expected hits:
    `change_password`, `logout_all`, plus the dynamic CLI binding.
  - CodeQL-style path shape: source = password-hash assignment
    (`user.password_hash = ...`), sink = session deletion, missing
    intermediate = ApiToken update. Ask for SARIF only if machine-readable
    output is wanted downstream.
  - Text search for future lifecycle handlers: `password_hash` assignments
    across `backend/app` and `scripts` (currently exactly the seed and the
    CLI twin).
- Suggested CodeQL/Semgrep direction: start with the specific AST
  co-occurrence rule (positive: `change_password`; negative:
  `revoke_api_token_endpoint`, `logout`), then widen to the abstract
  lifecycle form only with manual review of intent.
- Fix shape implied by the neighborhood (not applied here): add a
  per-user bulk token revoke next to `revoke_all_sessions` in
  `backend/app/security/__init__.py`, call it from both password-change
  paths, and add regression tests beside the existing auth security tests.

## Exclusions And Limitations

- Excluded: all `dist-deb/` duplicate nodes (generated packaging copies,
  7,810 of 18,411 graph nodes), test callers (`tests.*` callers of
  `create_user`/`hash_password` in setUpClass), and proxy callers of
  generic sinks (`db.query`, `db.delete`) which would flood the candidate
  set past the 50-candidate bound.
- Dynamic dispatch limitation: the CLI `_backend` function table hides the
  direct `_cmd_reset_password -> revoke_all_sessions` edge from
  `callers_of`; the candidate was recovered from the raw edge list plus
  code reading. Confidence for that row is therefore Medium.
- The agent operation dispatch table has the same dynamic shape in the
  agent codebase. If a future seed lives there (for example the adoption
  token verifier, `bind9_zone.py:160-175`, whose callers are the BIND9
  delete/preview handlers), expect caller edges to under-report and
  supplement with text search.
- Five TSX files have partial graphs (Trailmark grammar diagnostics, see
  `TRAILMARK-STRUCTURAL-2026-12-13.md`); irrelevant to this Python seed
  but noted for any frontend seed.
