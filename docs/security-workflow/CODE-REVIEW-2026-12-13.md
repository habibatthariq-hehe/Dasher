# Secure Code Review: Dasher Manager (2026-12-13)

Method: trust-boundary orientation first, then untrusted-data tracing to
sinks (SQL, command execution, HTML rendering, file paths,
deserialization, redirects, dynamic code), then auth/access control,
secrets and crypto, and race/state. This complements
`REPORT-2026-12-13.md` (the 5-step workflow run the same day): that
report covers tool scans and documented properties, this one traces
specific code paths. Severity uses must-fix versus harden-later.

Summary: no critical findings. Two medium findings need fixes, the rest
are hardening items. All sink classes that were traced (SQL, commands,
HTML, paths, deserialization) verified clean; details at the end.

## Must fix

### F1 (Medium): password change and CLI reset do not revoke API tokens

Code paths:

- `backend/app/api/v1/router.py:210-226` (`change_password`): sets the new
  hash, calls `revoke_all_sessions`, clears cookies. API tokens are not
  touched.
- `scripts/dasher_admin.py:128-139` (`_cmd_reset_password`): same pattern,
  revokes sessions only, and prints "Existing sessions were revoked."
- Tokens stay valid independently of password state:
  `backend/app/security/__init__.py:195-210` authenticates a bearer token
  by hash, expiry, and scope only. Token lifetime can be up to 365 days
  (`backend/app/schemas/auth.py:58`) and scopes can include `admin` or
  `write` (`schemas/auth.py:63`).

Exploit sketch: an attacker who obtains a victim's scoped API token (deep
copy territory: a leaked automation token, a token created during a
session hijack) keeps full API access at the victim's role after the
victim changes their password in the UI, and also after the terminal
recovery path `dasher-admin reset-password` is used following a suspected
compromise. The operator reasonably expects a password reset to lock the
account down; today it does not fully.

Suggested fix: revoke all of the user's API tokens (`revoked = True` for
every `ApiToken` row of the user) inside both `change_password` and the
CLI reset, with an audit record. Add regression tests: create a token,
change password (and separately CLI-reset), assert the token gets 401.
Consider the same for `logout-all` as an explicit option, but keep plain
logout session-only.

### F2 (Medium): first-admin bootstrap has a check-then-create race

Code path: `backend/app/api/v1/router.py:100-113` (`bootstrap`):

```python
_rate_limit(request, "bootstrap", payload.username)   # key is ip+username
if db.query(User).count() > 0:
    raise 409 "Administrator already initialized"
admin = create_user(db, payload.username, payload.password, "Administrator")
```

The "no users yet" test and the insert are separate steps with no lock,
transaction guard, or uniqueness constraint enforcing a single bootstrap.
The rate-limit key includes the username, so parallel requests with
different usernames do not throttle each other. A fresh packaged install
binds `0.0.0.0` by default (`backend/app/main.py:132`), so the bootstrap
window is LAN-reachable until the first admin is created.

Exploit sketch: during the victim's first-run setup, an attacker on the
LAN fires concurrent bootstrap POSTs with different usernames. If two
requests both observe `count() == 0` before either commits, both become
Administrator. The attacker's account survives the victim finishing
setup; removing it needs CLI or DB access.

Caveat: SQLite write serialization narrows the window, and this was not
proven with a concurrent test in this review. Treat as must-fix on
design grounds and prove reachability when fixing: wrap the count check
and insert in one `BEGIN IMMEDIATE` transaction (or a bootstrap lock
row), and add a concurrent-bootstrap regression test asserting exactly
one admin is created.

## Harden later

### F3 (Low to Medium): DNS adoption token is publicly derivable

- `backend/app/agent/operations/bind9_zone.py:160-164`:
  `adoption_token = sha256(f"dasher:bind9:{action}:{target}")[:16]`.
  The formula is in the public source and takes no secret input, so
  anyone can compute the token for any zone or record offline.
- Token fetch endpoints allow any authenticated user, including Viewer:
  `backend/app/api/v1/router.py:843-846` (zone) and `:908-917` (record),
  both `Depends(get_current_user)`.
- Deletion itself is correctly gated: zone delete is Administrator only
  (`router.py:857`), record delete is Administrator+Operator (`:930`).

Impact: no privilege escalation, because RBAC on the delete endpoints is
the real boundary and the token can be computed by anyone authorized to
delete anyway. The risk is false assurance: the token reads as an
authorization artifact ("adoption token workflow") but only functions as
confirmation friction against accidental deletions. Fix options, in order
of strength: derive the token from an agent-held secret with HMAC and
bind it to user, action, target, expiry, and single use server-side;
at minimum restrict the fetch endpoints to the same roles as the delete
endpoints and document the token as friction, not authorization.

### F4 (Low): docs and metrics are unauthenticated by default on a LAN bind

- `backend/app/main.py:31-38`: OpenAPI docs at `/docs`, `/redoc`, and
  `/openapi.json` are enabled unless `DASHER_ENABLE_DOCS=false`. FastAPI
  serves these without the app's auth dependencies.
- `backend/app/main.py:71-79`: `/metrics` is enabled by default
  (`DASHER_ENABLE_METRICS` defaults to `"true"`) and the token gate only
  applies when `DASHER_METRICS_TOKEN` is set. Unauthenticated callers get
  CPU, load, memory, swap, and disk gauges.

Impact is limited (API schema disclosure plus coarse host telemetry) and
interacts with the accepted B104 default bind. Suggested hardening:
ship the packaged service with docs disabled, and require a metrics token
(or default metrics off) when the bind address is non-loopback. The
constant-time token comparison itself is correct (`main.py:78`).

### F5 (Low): login flow has timing and limiter weaknesses

- `backend/app/api/v1/router.py:133-137`: when the user does not exist,
  no password verification runs, so "no such user" responds measurably
  faster than "wrong password" (Argon2id/PBKDF2 cost). The error message
  is correctly generic ("Invalid credentials"), but timing still leaks
  account existence. Rate limiting (5 per 900 s per ip+username,
  `router.py:78-86`, `security/__init__.py:273-288`) slows exploitation;
  it also means an attacker who can vary source IP is limited mainly by
  password strength (12+ chars with letter+digit,
  `backend/app/schemas/auth.py:20-25`), which is acceptable but worth
  knowing.
- The in-memory `RateLimiter._attempts` dict
  (`security/__init__.py:277`) is only pruned for the queried key, so
  unique ip+username pairs accumulate for the life of the process.
  Bounded growth risk on a long-running LAN-facing process. Fix: dummy
  verify for missing users, periodic prune of expired keys, and consider
  a per-username counter in addition to the per-ip+username one.

### F6 (Low): API token scopes are coarse (method-level only)

`backend/app/security/__init__.py:201-204` derives the needed scope from
the HTTP method (`read` versus `write`), and role checks then apply the
token owner's role. A `write`-scoped token belonging to an Administrator
can call every Administrator endpoint, including user and token
management. This appears to be a deliberate simplification, and creation
is Administrator-only (`router.py:258-267`), but operators should treat
any write/admin token as full account-equivalent. If finer scopes are
ever added, resource-scoped names (for example `dhcp:write`) would be the
natural unit. No code change recommended now.

### F7 (Info): CSRF middleware skips the check when a Bearer header is present

`backend/app/main.py:49-51`: mutating requests with both cookie and
`Authorization: Bearer` skip CSRF because `has_bearer` short-circuits the
check. This is safe today: no CORS middleware exists
(`CORSMiddleware` search is empty), so a cross-origin browser page cannot
set the Authorization header without a preflight that will fail, and
`get_current_user` authenticates the bearer token in preference to the
cookie and fails closed on an invalid token
(`security/__init__.py:195-210`). Recorded as a constraint for future
work: if CORS is ever enabled, this exemption must be revisited (bearer
requests must not authenticate via ambient cookie authority).

## Verified clean (traced to sink)

| Sink / area | Evidence |
|---|---|
| SQL | SQLAlchemy ORM parameterized queries throughout; no string-built SQL found. User-scoped queries filter by owner (session revoke/list `router.py:306`, token revoke `security/__init__.py:186-187`). |
| Command execution | No `shell=True` anywhere. Agent runs fixed argv arrays (`wg`, `ip`, `nft`, `systemctl`, validators). `PostUp` hook lines rendered with `shlex.join` (`wirerouter_datapath.py:132-136`); interface names validated `[A-Za-z0-9_=+.-]` with no `/` or spaces (`wirerouter_crud.py:37-47`); egress validated by regex (`wirerouter_datapath.py:39-44`); SSH destination fields validated (host labels, Unix username regex, absolute socket path, `backend/app/schemas/servers.py`) so SSH option injection is blocked, and the remote `socat` argument is `shlex.quote`d (`remote_agent.py`, `call_remote_agent`). |
| HTML rendering | No `dangerouslySetInnerHTML` in `frontend/src`; React escaping applies; `localStorage` holds only the selected server id (`frontend/src/hooks/useServer.tsx:16-32`), never tokens; session cookie is HttpOnly (`security/__init__.py:131-139`). |
| File paths | Transaction staging/backup IDs must be 32-char UUIDs (`transaction.py:47-54`), resolved-path containment (`:79-84`), config keys allowlisted with absolute paths (`:70-77`), symlink managed targets rejected (`:315-316`), backups mode `0700` dirs. CLI restore validates every tar member by resolved containment before extraction (`scripts/dasher_admin.py:780-794`) and checks DB integrity before touching live files (`:796-810`). Frontend catch-all uses the same resolved-parent pattern (`main.py:121-125`). |
| Deserialization | JSON plus Pydantic only; no pickle/marshal/yaml-load in `backend/app` or `scripts`. Agent frames parsed by a strict model with an operation allowlist (`protocol.py:79-110`); WireRouter schemas use `extra="forbid"` (`backend/app/schemas/wirerouter.py:73,144,173,196`). |
| Redirects | No redirect responses and no `window.location` assignment in the frontend; routing is client-side with server-side auth rechecked per request. |
| Authz coverage | Server-side role checks at the resource layer throughout `router.py` and `servers.py` (all server CRUD and host-key endpoints Administrator-only, `_ADMIN` at `servers.py:23`); audit logs Administrator-only (`router.py:1021`); settings Administrator-only with secret-shaped keys rejected (`router.py:1073,1083`, `schemas/auth.py:143`). SSH host-key pinning re-probes and compares fingerprints at pin time, mismatches get 409 (`remote_agent.py` `pin_host_key`, `servers.py:167-187`), closing the probe-to-confirm TOCTOU. |
| Secrets/crypto | No hardcoded credentials found; passwords Argon2id with PBKDF2 fallback (`security/__init__.py:21-45`); tokens hashed (SHA-256) at rest; comparisons constant-time; no `random` module; WireGuard private keys never leave the agent (no `private_key` field in API schemas). Session cookies: HttpOnly, SameSite=Strict, Secure flag configurable (`security/__init__.py:129-148`); password change revokes all sessions (`router.py:223`), subject only to F1. |
| Race/state (other) | Transaction lock per config key with file lock (`transaction.py:57-68`); candidate and backup checksums verified on apply/rollback (`:205,321-325,410-411`); concurrent bind changes conflict rather than race (per `docs/progress.md`). |

## Suggested order

1. F1 (token revocation on password change/reset) plus tests. Small,
   contained change in two files.
2. F2 (bootstrap atomicity) with a concurrent-request regression test.
3. F4 packaged-default hardening (docs off, metrics token) bundled with
   the next packaging touch.
4. F3, F5, F6 as backlog hardening, tracked with `docs/next-work.md`
   conventions.
