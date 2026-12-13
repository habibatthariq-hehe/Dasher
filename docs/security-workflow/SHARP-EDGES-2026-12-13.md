# Sharp Edges Analysis: Dasher Manager (2026-12-13)

Question asked by this analysis: where does the easy or mistaken path lead
to insecurity, so that a developer or operator must read carefully or
remember special rules to stay safe? Implementation bugs are out of scope
here (see `CODE-REVIEW-2026-12-13.md`); this report covers misuse
resistance of the configuration, auth, and CLI/API surfaces.

Adversaries considered, per the sharp-edges method: the Scoundrel (controls
config values), the Lazy Developer/Operator (copy-pastes examples, skips
docs), and the Confused Developer (swaps or mistypes security values).
Misuses below were reproduced by executing the actual code where marked
"verified by execution"; the rest are traced to the exact line.

## Positive patterns already in place (pit of success working)

- Backup retention rejects `--keep < 1` loudly
  (`scripts/dasher_admin.py:647-648`) instead of deleting everything.
- CLI role arguments use `choices=ROLES`
  (`scripts/dasher_admin.py:930,943`); the register endpoint validates the
  role against an explicit set (`backend/app/api/v1/router.py:203-204`).
- API token scopes are validated against a closed set
  (`backend/app/schemas/auth.py:60-66`) and creation is Administrator-only.
- Agent parameters are a frozenset allowlist of 62 operations
  (`backend/app/agent/ipc/protocol.py:13`); unknown operations fail loudly
  instead of dispatching to a default handler.
- Config keys are allowlisted and must be absolute paths; typos produce
  `unknown configuration key` (`backend/app/agent/operations/transaction.py:70-77`).
- Trusted-proxy parsing raises on invalid networks at startup
  (`backend/app/core/proxy.py:17-24`) rather than ignoring them.
- Frontend API calls go through one client that attaches the CSRF header
  from the cookie, so callers cannot forget it on the easy path.

The findings below are where this consistency breaks down.

## Findings

### SE1 (High): malformed agent JSON config silently falls back to production paths

`backend/app/agent/core/config.py:18-37`: `_json_env` and
`_json_list_env` return the defaults on any parse error, with no warning.

Verified by execution:

```text
$ DASHER_AGENT_CONFIGS='{"kea": "/tmp/test-kea.conf"'  (invalid JSON: missing brace)
malformed JSON -> kea path: /etc/kea/kea-dhcp4.conf
```

Misuse sketch (Lazy Operator): the documented way to test against temp
configs is `DASHER_AGENT_CONFIGS` pointing at temp files. One typo and the
agent silently targets the real `/etc/kea/kea-dhcp4.conf`,
`/etc/dhcp/dhcpd.conf`, `/etc/bind/named.conf`. The first apply then edits
production service config when the operator believed they were sandboxed.
The same silent fallback applies to `DASHER_AGENT_UNITS`, so a typo'd unit
list silently becomes the default restart set.

Fix direction: fail loudly at agent startup on malformed JSON env (the
agent already refuses to start on other errors), or at minimum log a
prominent warning naming the variable and the fallback taken. Silent
fallback to production paths is the dangerous direction; fallback should
never widen the blast radius.

### SE2 (Medium): boolean env vars parse typos as "off", silently

`backend/app/core/config.py:14-15`:

```python
cookie_secure = os.getenv("DASHER_COOKIE_SECURE", "false").lower() == "true"
require_https = os.getenv("DASHER_REQUIRE_HTTPS", "false").lower() == "true"
```

Verified by execution: `DASHER_COOKIE_SECURE=yes` and
`DASHER_REQUIRE_HTTPS=1` both parse to `False`. Only the exact string
`true` (any case) enables the protection. An operator who sets `=yes`,
`=1`, or `=enabled` while following a generic hardening habit gets no
error, no warning, and an HTTP-only deployment whose session cookie lacks
the Secure attribute, while believing both protections are on.

Fix direction: parse booleans strictly (`true/false/1/0/yes/no`) and raise
at startup on anything else. The same pattern exists at
`backend/app/main.py:31,73` for docs/metrics; there a typo happens to fail
in the safe direction (feature off), but the inconsistency across one
config file is itself a trap.

### SE3 (Medium): rate-limiter and session zero/negative values have silent or crashing semantics

`backend/app/security/__init__.py:273-288` (`RateLimiter`), fed by
unvalidated env ints at `backend/app/core/config.py:17-18`. Verified by
execution:

```text
window=0 (DASHER_LOGIN_WINDOW=0), after 10 recorded attempts: retry_after == 0
max_attempts=0 (DASHER_LOGIN_RATE_LIMIT=0), no attempts: IndexError
```

- `window_seconds=0` silently disables login throttling entirely: every
  attempt prunes as expired, so `retry_after` always returns 0. A
  Scoundrel with env influence, or an operator typo (`0` meaning "unset"
  in many people's heads), removes brute-force protection with no signal.
- `max_attempts=0` crashes with `IndexError` on the first login check
  (`attempts[0]` on an empty list), turning a config typo into a
  login-endpoint outage.
- `session_hours=0` (or negative) makes every issued session born expired:
  fail-closed, but a confusing lockout with no diagnostic pointing at the
  setting.

Fix direction: validate ranges where env ints are read (window >= 1,
max_attempts >= 1, session_hours >= 1) and fail startup loudly otherwise.
This is the OTP-lifetime pattern from the sharp-edges catalog: zero must
never mean "disable" by accident.

### SE4 (Medium): agent numeric env vars fail inconsistently: silent fallback in one place, crash in another

`backend/app/agent/core/config.py:8-15` (`_int_env` returns the default on
`ValueError`, and treats `""` as unset), used for socket size, backend
UID/GID, bind port, and watchdog age; while `socket_timeout` at `:97`
parses with bare `float(...)` and crashes the agent at import on a typo.

Verified by execution:

```text
$ DASHER_BACKEND_UID=notanumber  -> backend_uid silently = current uid (1000 here)
$ DASHER_AGENT_TIMEOUT=abc       -> ValueError at import, agent will not start
$ DASHER_AGENT_MAX_BYTES=0       -> or-default rescues it to 65536
```

Confused-operator impact: the same typo class produces three different
behaviours. The UID case is the worst: on a host where the `dasher` user
exists, a typo silently substitutes that user's UID (recoverable), but if
resolution ever lands on the agent's own UID (root in production, the
`os.getuid()` fallback at `:54`), peer checks become "root processes only"
and the backend is locked out with no message naming the cause. Negative
values are worse still: `max_request_bytes=-5` is truthy, survives the
`or` rescue, and rejects every request (fail-closed but unexplained).

Fix direction: one policy for all numeric env: parse strictly, range-check
(UID/GID >= 0 and != 0 unless explicitly the dev socket harness,
sizes/timeouts > 0), and refuse to start with the variable name in the
error. Consistency is the safety property here.

### SE5 (Low to Medium, latent): internal `create_user` accepts any role string

`backend/app/security/__init__.py:72` takes `role: str = "Viewer"` with no
validation. Verified by execution against an in-memory database:

```text
create_user(..., role="SuperUser")     -> stored "SuperUser", is_active=True
create_user(..., role="administrator") -> stored "administrator"
```

Roles are plain strings end to end (`User.role` column,
`require_roles("Administrator")` literals), and checks are exact-case, so
`administrator` silently yields an account with no administrator rights
(fail-closed, but a confused-admin trap: the account "was created as
admin" yet can do nothing, inviting workarounds like sharing the real
admin account). Today both exposed paths validate (CLI `choices=ROLES`,
register endpoint set check), so this is latent: the footgun is waiting
for the next caller of the internal helper. Fix direction: validate inside
`create_user` against the same role set (or a `Literal`/Enum type), so the
primitive enforces what callers currently must remember to enforce.

### SE6 (Low): empty metrics token silently opens the endpoint

`backend/app/main.py:76-79`: the gate is `if expected and not compare(...)`,
so `DASHER_METRICS_TOKEN=` (set but empty) behaves exactly like unset:
metrics served unauthenticated. An operator who exports an empty variable
from a template or `.env` file believes the endpoint is token-gated. This
is the empty-string edge case from the catalog: empty must be an error,
not a silent "no auth". Related default-on posture for docs/metrics is
already tracked as F4 in `CODE-REVIEW-2026-12-13.md`; this finding is the
empty-value semantics specifically. Fix: if the variable is present, it
must be non-empty (startup error otherwise), or require the token whenever
metrics are enabled on a non-loopback bind.

### SE7 (Low): two write paths to the settings store, one unvalidated

WireRouter settings have a typed endpoint
(`backend/app/api/v1/wirerouter.py:377-398`, `WireRouterSettingsUpdate`)
that validates values before storing them under `wirerouter.*` keys. The
generic settings endpoint (`backend/app/api/v1/router.py:1079-1094`)
accepts any key except secret-shaped ones
(`backend/app/schemas/auth.py:138-145`) with a `dict` value, and arbitrary
keys that nothing reads are stored successfully with a 200 response.
Misuse: an operator (or a future developer adding a settings consumer)
writes `wirerouter.dns_forwarders` through the generic path with a
malformed dict value, bypassing the typed validation, and the bad value
is later read raw by `_wr_settings` (`wirerouter.py:362-366`). Separately,
storing a key nothing consumes returns success, masking the no-op.
Severity is limited by Administrator-only access on both paths. Fix
direction: reserve the `wirerouter.` prefix in the generic validator, or
route all writes through key-specific schemas; consider rejecting unknown
keys once a registry exists.

### SE8 (Low): no supported way to deactivate or delete a user

There is no deactivate/delete-user operation in the API or CLI
(search-verified: `is_active` is only ever set `True` at creation,
`backend/app/security/__init__.py:77`; CLI offers create, reset-password,
list, set-role). The lifecycle path for a compromised or departed user's
account is password reset with a random password, which revokes sessions
but leaves the account, and (per F1 in the code review) its API tokens,
in place. Account-lifecycle actions should not require direct DB edits;
a `dasher-admin deactivate-user` (setting `is_active=False`, which
`get_current_user` already enforces at `security/__init__.py:206,221`)
closes the gap with machinery that already exists.

### SE9 (Info): stringly-typed security values that are currently safe traps

Recorded so future changes do not regress them:

- Roles and scopes are plain strings, but every creation path validates
  against closed sets today (see Positive patterns). Any new role or scope
  must be added to all validators, or it will be unusable or silently
  powerless (SE5).
- The `verify_password` PBKDF2 branch trusts the iteration count stored in
  the hash string (`security/__init__.py:57-63`). Exploiting this needs
  DB write access, at which point stronger attacks exist, so this is
  informational only.
- `--copy-to` accepts any string as an rsync/scp target argv element
  (`scripts/dasher_admin.py:558-565`). A target starting with `-` could be
  parsed as a tool option, but the caller is a root operator running their
  own CLI, so this is self-inflicted only. Rejecting a leading `-` would
  still be cheap hygiene.

## Checklist status

- [x] Zero/empty/null probed: limiter window/max (SE3, executed), metrics
      token empty (SE6), session hours zero (SE3), agent size zero
      (rescued by `or`, SE4), negative values (SE4)
- [x] Defaults verified: bind `0.0.0.0`, docs on, metrics on, cookie
      Secure off, HTTPS not required (SE2, SE6; exposure tracked as B104/F4)
- [x] Algorithm/mode selection: no caller-selectable crypto algorithms;
      password hashing algorithm is chosen internally from the stored hash
      prefix, with the SE9 note
- [x] Type confusion: roles/scopes/adoption tokens are stringly typed
      (SE5, SE9); token-vs-session concepts are separated by storage and
      lookup path, not by type
- [x] All three adversaries considered per finding
- [x] Error paths: silent fallbacks (SE1, SE2, SE4, SE6) vs loud failures
      (proxy parsing, config keys, `--keep`) catalogued above
- [x] Constructor/config validation: env parsing is the constructor
      surface here; validation gaps are SE1-SE4

## Suggested order

1. SE1 + SE4 together: one strict env-parsing policy for the agent
   (fail loudly, name the variable, range-check), with startup tests using
   malformed values. This closes the only High.
2. SE2 + SE3 + SE6: strict boolean parsing and range checks for backend
   env (`Settings`), plus the empty-metrics-token startup error. Small,
   contained, same files.
3. SE5: role validation inside `create_user` (defense in depth for future
   callers), one-line class of change plus a test.
4. SE7, SE8: settings-path reservation and a deactivate-user CLI command,
   as backlog items in `docs/next-work.md` style.
