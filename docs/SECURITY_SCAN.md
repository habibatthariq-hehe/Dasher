# Security scan: known issues

Static analysis and dependency audit of the Dasher Manager codebase, triaged. Nothing here is an
unexplained finding: each entry is either an accepted design decision with its reason, or a
follow-up. Re-run the commands below after significant changes.

**Scope:** `backend/app` and `scripts` (9,010 lines), runtime and dev Python requirements,
frontend production dependencies.

## Tools and results

Latest re-run (2026-12-11, after the constant-time token fix): bandit exits 0 against
`bandit-baseline.json` (0 High, the same 11 Medium, 58 Low); pip-audit (runtime and dev) and
npm audit report no known vulnerabilities.

| Tool | Command | Result |
|---|---|---|
| bandit 1.9.4 | `python -m bandit -r backend/app scripts -q` | 0 High, 11 Medium, 58 Low |
| pip-audit | `python -m pip_audit --requirement backend/requirements.txt` | No known vulnerabilities |
| pip-audit (dev) | `python -m pip_audit --requirement backend/requirements-dev.txt` | No known vulnerabilities |
| npm audit | `cd frontend && npm audit --omit=dev` | 0 vulnerabilities |

## Medium findings and triage

### B103: set_bad_file_permissions (1)

- `backend/app/agent/ipc/server.py:41`: the agent socket is `0660`, owned by root with the backend group.
- **Accepted:** the backend must write to the socket. Access is additionally enforced per request by
  `SO_PEERCRED` identity checks in the agent server, so group permission alone does not authorize an
  operation. The containing directory is `0750`.

### B104: hardcoded_bind_all_interfaces (9)

- `backend/app/agent/operations/system_bind.py:26,102,144`
- `backend/app/api/v1/router.py:399`
- `backend/app/main.py:118`
- `backend/app/schemas/auth.py:89`
- `backend/app/services/monitoring.py:210`
- `scripts/dasher_admin.py:210,291`

- **Accepted:** `0.0.0.0` is the packaged default listen address, a deliberate choice so a fresh
  install is reachable on the LAN. Operators restrict it to loopback or a specific interface through
  Administration > Backend Listen Address or `dasher-admin bind-address`. For non-LAN exposure the
  docs require a loopback bind behind an HTTPS reverse proxy (`dasher-admin tls guide`).
- Most occurrences are address comparisons or parsing, not literal bind calls; bandit flags the
  string constant.

### B310: urlopen without scheme audit (1)

- `backend/app/agent/operations/watchdog.py:135`: the optional alert webhook POST.
- **Accepted:** the URL is operator-configured (`DASHER_ALERT_WEBHOOK_URL`), the scheme is checked to
  be `http`/`https` before use, the call has a 5 second timeout, and failures are caught and logged.
  It never fetches content on behalf of a request.

## Low findings

The 58 Low findings are the usual `B603`/`B607` (subprocess with argument arrays, resolved executables)
and `B110`/`B112` (broad `except` around best-effort cleanup) patterns. Subprocess calls pass fixed
executables with argument arrays and timeouts, never a shell (`shell=True` appears nowhere), which is a
documented project principle. Broad excepts are used only for non-fatal cleanup paths.

## Manual review notes (secure workflow step 5)

- No `eval`, `exec`, `pickle`, insecure `yaml.load`, weak hashes (`md5`/`sha1`), or disabled TLS
  verification in the backend.
- Token, CSRF and checksum comparisons use `hmac.compare_digest` / `secrets.compare_digest`.
- Token generation uses `secrets.token_urlsafe`; passwords use Argon2id with a PBKDF2 fallback.
- No secrets are committed to the repository.

## Follow-ups

- [x] Add bandit to CI with this document as the baseline, so a new Medium/High fails the job.
  CI runs `bandit -r backend/app scripts -ll -b bandit-baseline.json`; the baseline holds the 11
  triaged findings above, and a new Medium/High finding fails the job.
- [ ] Rotate the live VM test credentials (`vmtest` accounts, shared sudo password, metrics token).
  Done 2026-12-11: no `vmtest` accounts exist on the VMs; the shared sudo password was rotated on
  Debian 12/13 and Ubuntu 26.04. The metrics token rotates with the backend environment if enabled.
- [x] Re-run the scan after the next feature round and update this file (and the baseline if the
  triage changes). Re-run 2026-12-11 after the constant-time token fix: no new findings.
