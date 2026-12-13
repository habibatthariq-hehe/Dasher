# Dasher Manager Security Analysis (2026-12-13)

Consolidated report from the security skills run against this repository
on 2026-12-13. This file is the index and synthesis. Each section points
to the detailed per-skill report in this directory, where the full
evidence, reproductions, and file:line references live.

Fix status (implemented later the same day): must-fix items 1-3 and
harden-later items 4-10 below are fixed in code with regression tests
(408 backend tests passing, 49 frontend tests passing, ruff clean,
coverage 80%, bandit gate exit 0). Item 11 is audit-prioritization
information, not a flaw. Item 12 (documentation drift) is corrected in
`docs/SECURITY_SCAN.md`. Residual by-design items: the packaged bind
still defaults to all interfaces for first-run reachability (now with a
startup warning, docs off by default in the packaged service, and
metrics token-gated or loopback-only), and API token scopes remain
method-level with an explicit full-access warning in the token UI. The
per-skill reports retain the original finding text as the record of what
was found.

## How to read this report

- **Must fix**: act on these first. Each entry gives severity, code path,
  an exploit or misuse sketch, and the suggested fix. Detail: section
  references to the per-skill reports.
- **Harden later**: real weaknesses or footguns with lower exposure today.
- **Verified clean**: areas traced to their sinks and found sound, so
  reviewers do not re-litigate them.
- **Not applicable, verified**: chain-specific skills whose target
  platform does not exist in this repo, with the searches that prove it.

## Skills used and where the detail lives

| Skill | What it contributed | Report file |
|---|---|---|
| `secure-workflow-guide` | 5-step workflow adapted to Python/TS: bandit/pip-audit/npm audit equivalents of Slither, special-feature checks, 3 security diagrams, 10 documented security properties, manual-review sweep | `REPORT-2026-12-13.md` plus `inheritance-graph`, `function-summary`, and `vars-and-auth` diagrams (DOT + PNG) |
| `secure-code-review` | Trust-boundary orientation, untrusted-data tracing to sinks, auth/access-control audit, secrets/crypto, race/state. Produced findings F1-F7 | `CODE-REVIEW-2026-12-13.md` |
| `sharp-edges` | Misuse-resistance analysis of config, auth, and CLI surfaces across all four phases, with executed probes. Produced findings SE1-SE9 | `SHARP-EDGES-2026-12-13.md` |
| `trailmark-structural` | Full Trailmark graph (0.10.0): summary, blast radius, taint, privilege boundaries, attack surface, complexity hotspots, proxy and type-reference data | `TRAILMARK-STRUCTURAL-2026-12-13.md` |
| `trailmark-variant-neighborhood` | Expanded code-review finding F1 into ranked graph-derived review candidates (shared sink `revoke_all_sessions`) with a variant-analysis handoff | `VARIANT-NEIGHBORHOOD-2026-12-13.md` |
| `substrate-vulnerability-scanner` | Platform identification run; all 7 FRAME patterns verified `n/a` (no Rust, no Cargo, no pallets) | `SUBSTRATE-SCAN-2026-12-13.md` |
| `ton-vulnerability-scanner` | Platform identification run; all 3 FunC patterns verified `n/a` (no `.fc`/`.func`/`.tact` files or TON markers) | `TON-SCAN-2026-12-13.md` |
| Pre-existing baseline | `docs/SECURITY_SCAN.md` (bandit triage, updated 2026-12-11) remains the CI gate baseline; this report refreshes its counts | `docs/SECURITY_SCAN.md` |

Not run, stated plainly: Semgrep and CodeQL skills were not executed in
this session (not installed in the environment); the Python equivalents
run instead were bandit with the triaged baseline, pip-audit, and npm
audit, plus targeted code tracing. Fuzzing harnesses (libFuzzer/Atheris
class tools) do not exist in this repo yet; adding one for the config
parsers is a recommendation below, not a completed check.

## Verification evidence (fresh runs, 2026-12-13)

| Check | Result |
|---|---|
| `make test` (375 backend tests: unit, integration, security, packaging) | Pass, run this session |
| bandit gate: `.venv/bin/python -m bandit -r backend/app scripts -ll -b bandit-baseline.json` | Exit 0 |
| bandit full counts | 0 High, 11 Medium (all triaged in baseline), 63 Low |
| pip-audit, `backend/requirements.txt` | No known vulnerabilities |
| pip-audit, `backend/requirements-dev.txt` | No known vulnerabilities |
| npm audit (`--omit=dev`, in `frontend/`) | 0 vulnerabilities |
| Trailmark structural | Languages python/javascript/typescript/bash; 18,411 nodes including `dist-deb` duplicates (7,810), 43,778 call edges, 313 entrypoints, 816 tainted nodes, 138 privilege-boundary nodes |

Architecture in one paragraph: an unprivileged FastAPI backend
(`dasher` user) serves the React UI and REST API, talks to SQLite, and
reaches privileged operations only through a root agent on a Unix socket
with `SO_PEERCRED` peer checks and a 62-operation allowlist. The same
allowlist applies to remote servers over pinned SSH. Native service
configs (Kea, ISC DHCP, BIND9, WireGuard) remain authoritative; the
agent is their only writer, via preview, validate, backup, apply,
verify, rollback transactions.

## Must fix

### 1. API tokens survive password change and CLI password reset (Medium)

Severity: Medium. Detail: `CODE-REVIEW-2026-12-13.md` F1, expanded by
`VARIANT-NEIGHBORHOOD-2026-12-13.md`.

- Code paths: `change_password` (`backend/app/api/v1/router.py:210-226`)
  and CLI `_cmd_reset_password` (`scripts/dasher_admin.py:128-139`) revoke
  sessions only. Bearer tokens authenticate independently of password
  state (`backend/app/security/__init__.py:195-210`), live up to 365 days
  (`backend/app/schemas/auth.py:58`), and can carry `write`/`admin` scopes
  (`schemas/auth.py:63`).
- Exploit sketch: a stolen scoped API token keeps full API access at the
  victim's role after the victim changes their password, and after the
  terminal recovery reset that an operator reasonably expects to lock the
  account down.
- Variant neighborhood (graph-derived, from `revoke_all_sessions`): the
  CLI reset is the semantic twin (reached via the dynamic `_backend`
  binding, `dasher_admin.py:69-86`); `logout_all` (`router.py:167`) is the
  other direct caller and needs an intent decision; `revoke_session_endpoint`
  and `logout` are expected negatives; `revoke_api_token_endpoint`
  (`router.py:279`) already handles tokens correctly and is the pattern to
  follow.
- Suggested fix: add a per-user bulk ApiToken revocation next to
  `revoke_all_sessions`, call it from both password-change paths, audit
  it, and add regression tests (token created, password changed or
  CLI-reset, token then receives 401).

### 2. Malformed agent JSON config silently falls back to production paths (High, sharp edge)

Severity: High by misuse potential (operator-facing). Detail:
`SHARP-EDGES-2026-12-13.md` SE1, verified by execution.

- Code path: `_json_env` / `_json_list_env`
  (`backend/app/agent/core/config.py:18-37`) return defaults on any parse
  error with no warning. Verified: `DASHER_AGENT_CONFIGS` with invalid
  JSON silently resolves Kea to `/etc/kea/kea-dhcp4.conf` instead of the
  operator's intended temp override.
- Misuse sketch: an operator testing with temp configs makes one JSON
  typo; the root agent silently targets live `/etc/kea`, `/etc/dhcp`, and
  `/etc/bind` configs, and the first apply edits production services.
- Suggested fix: fail loudly at agent startup on malformed JSON env,
  naming the variable. Silent fallback must never widen the blast radius
  from sandbox paths to production paths. Apply the same policy to
  `DASHER_AGENT_UNITS`.

### 3. First-admin bootstrap is a check-then-create race (Medium)

Severity: Medium (narrow window, fresh-install only; not yet proven with
a concurrent test). Detail: `CODE-REVIEW-2026-12-13.md` F2.

- Code path: `bootstrap` (`backend/app/api/v1/router.py:100-113`) checks
  `User.count() > 0` and then inserts, with no lock and a rate-limit key
  that includes the username, so parallel usernames do not throttle each
  other. Fresh installs bind `0.0.0.0` (`backend/app/main.py:132`).
- Exploit sketch: a LAN attacker racing the victim's first-run setup with
  concurrent bootstrap POSTs could land a second Administrator account
  that survives the victim finishing setup.
- Suggested fix: make count-plus-insert atomic (single `BEGIN IMMEDIATE`
  transaction or a bootstrap lock row), and add a concurrent-bootstrap
  regression test asserting exactly one admin is created. Prove or retire
  the race with that test.

## Harden later

### 4. Boolean env typos silently disable protections (Medium, sharp edge)

`DASHER_COOKIE_SECURE=yes` and `DASHER_REQUIRE_HTTPS=1` both parse to
`False`; only exact `true` (any case) enables them
(`backend/app/core/config.py:14-15`). Verified by execution. An operator
using generic `=yes`/`=1` hardening habits gets an HTTP deployment with
non-Secure session cookies and no warning. Fix: strict boolean parsing
(accept `true/false/1/0/yes/no`), startup error on anything else. Detail:
`SHARP-EDGES-2026-12-13.md` SE2.

### 5. Rate-limiter zero values disable throttling or crash login (Medium, sharp edge)

Verified by execution (`backend/app/security/__init__.py:273-288`):
`DASHER_LOGIN_WINDOW=0` silently disables login throttling (`retry_after`
always 0); `DASHER_LOGIN_RATE_LIMIT=0` raises `IndexError` on the first
login check; `DASHER_SESSION_HOURS=0` issues born-expired sessions.
Fix: range-validate these env ints at startup (window >= 1,
max_attempts >= 1, session_hours >= 1) and fail loudly. Detail: SE3.

### 6. Inconsistent numeric env failure in the agent (Medium, sharp edge)

A typo in `DASHER_BACKEND_UID` silently falls back to the current UID
(verified), while the same typo in `DASHER_AGENT_TIMEOUT` crashes the
agent at import, and a negative `DASHER_AGENT_MAX_BYTES` survives the
`or`-default rescue and rejects every request unexplained
(`backend/app/agent/core/config.py:8-15,97`). Fix: one policy for all
numeric env: strict parse, range-check (UID/GID non-negative and not 0
outside the dev harness, sizes and timeouts positive), refuse to start
with the variable named. Detail: SE4.

### 7. Unauthenticated docs and metrics defaults on a LAN bind (Low)

OpenAPI docs are on unless disabled (`backend/app/main.py:31-38`);
`/metrics` is on by default with a token gate only when
`DASHER_METRICS_TOKEN` is set (`main.py:71-79`), and an empty token value
silently disables that gate (SE6). Fix: ship packaged defaults with docs
off, and require a non-empty metrics token (or default metrics off) on
non-loopback binds; treat set-but-empty token values as startup errors.
Detail: `CODE-REVIEW-2026-12-13.md` F4, `SHARP-EDGES-2026-12-13.md` SE6.

### 8. DNS adoption token is publicly derivable (Low to Medium assurance gap)

`adoption_token = sha256("dasher:bind9:{action}:{target}")[:16]`
(`backend/app/agent/operations/bind9_zone.py:160-164`) takes no secret
input, and the fetch endpoints allow any authenticated user including
Viewer (`router.py:843-846`, `:908-917`). No privilege escalation: delete
endpoints enforce Administrator / Administrator+Operator
(`router.py:857,930`). The risk is false assurance: the token is
confirmation friction, not authorization. Fix options: HMAC from an
agent-held secret bound to user, expiry, and single use; at minimum
restrict fetch to the delete roles and document it as friction.
Detail: F3.

### 9. Latent internal-API footguns (Low)

- `create_user` accepts any role string (verified: `SuperUser` and
  lowercase `administrator` stored verbatim,
  `backend/app/security/__init__.py:72`). CLI and register endpoint
  validate today; the helper does not. Validate inside the helper (SE5).
- Generic `/settings` writes arbitrary keys (secret-shaped keys rejected)
  including unvalidated `wirerouter.*` values that bypass the typed
  WireRouter settings endpoint (`router.py:1079-1094` versus
  `wirerouter.py:377-398`), and returns success for keys nothing reads
  (SE7). Fix: reserve the `wirerouter.` prefix in the generic validator.
- No supported deactivate/delete-user path exists in API or CLI, though
  `is_active` enforcement already exists (SE8). Add a
  `dasher-admin deactivate-user` command.

### 10. Login timing, limiter growth, coarse token scopes (Low)

Missing-user logins skip password verification, leaking account existence
by timing despite the generic error message (`router.py:133-137`); the
in-memory limiter never evicts stale keys (`security/__init__.py:277`);
API token scopes are method-level only, so a write-scoped Administrator
token is effectively full account access (creation is Administrator-only,
which bounds this). Fixes: dummy verify for missing users, periodic
limiter pruning, document token privilege clearly. Detail: F5, F6.

### 11. Complexity and graph blind spots for future audit targeting (Info)

Trailmark source-only hotspots (complexity >= 10, 69 functions) concentrate
in the expected risk areas: `_cmd_restore` (60,
`scripts/dasher_admin.py:732-921`), `snapshot` (49,
`backend/app/agent/operations/wireguard.py:310-601`), the agent
`dispatch` switch (43), `mutate_config` (39), and WireRouter rollback
internals (39). These deserve continued test coverage in that order.
Graph limitations to know: dynamic dispatch (CLI `_backend` table, agent
operation table) hides some edges; 7,859 proxy nodes are unresolved by
design; five TSX files have partial graphs from Trailmark grammar
diagnostics; `dist-deb/` duplicates must be excluded for clean counts.
Detail: `TRAILMARK-STRUCTURAL-2026-12-13.md`.

### 12. Documentation drift (Info)

`docs/SECURITY_SCAN.md` records 58 Low bandit findings (2026-12-11);
current full count is 63. The CI gate still passes (it blocks only new
Medium/High beyond baseline). Refresh the count at the next security
pass.

## Verified clean

Traced to sink and found sound in the code review; listed so future
reviewers do not re-litigate settled areas:

- **Trust boundary**: peer-credential checks on UID and GID
  (`backend/app/agent/ipc/server.py:80-83`), `0660` socket, 62-operation
  allowlist enforced at parse time (`protocol.py:13,84-89`), strict JSON
  framing with size and timeout limits. Remote servers reuse the same
  allowlist over SSH with pinned host keys re-verified at pin time
  (`remote_agent.py` `pin_host_key`), closing the probe-to-confirm TOCTOU.
- **Command execution**: no `shell=True` anywhere; argv-array execution
  throughout; `shlex.join` hook rendering
  (`wirerouter_datapath.py:132-136`); validated interface names, egress,
  routes, SSH host/user/socket fields, so option injection is blocked.
- **SQL and data access**: SQLAlchemy parameterized queries; owner-filtered
  session/token queries; role checks at the resource layer on every
  privileged endpoint including Servers CRUD and audit logs.
- **File paths**: UUID-only transaction identifiers, resolved-path
  containment, allowlisted absolute config keys, symlink-target rejection
  (`transaction.py:70-100,315-316`); CLI restore validates every tar member
  by containment before extraction (`dasher_admin.py:780-794`).
- **HTML/frontend**: no `dangerouslySetInnerHTML`; React escaping;
  `localStorage` holds only the selected server id, never tokens;
  HttpOnly SameSite=Strict session cookie.
- **Secrets and crypto**: Argon2id passwords (PBKDF2-HMAC-SHA256 fallback
  at 600,000 iterations), SHA-256 hashed tokens at rest, constant-time
  comparisons throughout, no `random` module, WireGuard private keys
  never leave the agent, settings storage rejects secret-shaped keys.
- **Transaction safety**: preview/validate/backup/apply/verify/rollback
  with checksums, per-config locking, crash recovery
  (`transaction.py:27-37`).
- **No smart-contract surface**: Substrate and TON scans both verified
  `n/a` by exhaustive file-extension and marker searches (zero Rust or
  FunC files, no Cargo/TON manifests). There is no on-chain code to audit
  in this repository.

## Recommended fix order

1. **Finding 1** (token revocation on password change/reset) plus tests.
   Small, contained, closes a real account-recovery gap.
2. **Finding 2** (strict agent env parsing) together with **finding 6**
   (one numeric-env policy). Same files; removes the only High sharp
   edge.
3. **Finding 3** (atomic bootstrap) with a concurrent-request test that
   proves or retires the race.
4. **Findings 4, 5, 7** (backend env validation, limiter ranges, packaged
   docs/metrics defaults). Small config-surface changes, bundle with the
   next packaging touch.
5. **Findings 8-10** as backlog hardening in `docs/next-work.md` style,
   including the deactivate-user command and adoption-token redesign.
6. Ongoing: keep hotspot functions (`_cmd_restore`, `snapshot`,
   WireRouter rollback) at the front of the queue for new tests; add
   Hypothesis round-trip property tests for the Kea/ISC/BIND9/WireGuard
   config parsers, the largest testing gap identified.

## References

- `REPORT-2026-12-13.md`: secure workflow (tools, diagrams, properties).
- `CODE-REVIEW-2026-12-13.md`: findings F1-F7 with code paths.
- `SHARP-EDGES-2026-12-13.md`: findings SE1-SE9 with executed probes.
- `TRAILMARK-STRUCTURAL-2026-12-13.md`: graph summary, preanalysis,
  hotspots, limitations.
- `VARIANT-NEIGHBORHOOD-2026-12-13.md`: F1 expansion and handoff queries.
- `SUBSTRATE-SCAN-2026-12-13.md`, `TON-SCAN-2026-12-13.md`: verified
  not-applicable platform scans with coverage tables.
- `docs/SECURITY_SCAN.md`: standing bandit triage and CI gate baseline.
- Diagrams: `inheritance-graph`, `function-summary`, `vars-and-auth`
  (DOT sources beside PNG renders in this directory).
