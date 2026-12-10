# VPS Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the three top VPS-deployment gaps: trusted-proxy handling, backup/restore with a 0.2.0 release bump, and watchdog alerting proven with real client traffic between the two VMs.

**Architecture:** Step 1 adds a small proxy helper module used by the HTTPS middleware, audit IP recording, and login rate limiting. Step 2 adds backup/restore subcommands to the existing `dasher-admin` CLI (direct filesystem/SQLite work, no agent involvement) and bumps the version in the four places that carry it. Step 3 adds an agent watchdog module run by a systemd timer that reuses snapshot logic and emits JSONL alerts plus an optional webhook POST.

**Tech Stack:** Python/FastAPI backend, root agent, systemd units, React frontend (unchanged in this plan except version), Debian packaging.

**Spec:** docs/superpowers/specs/2026-12-10-vps-hardening-design.md

## Global Constraints

- Forwarded headers are honored only from peers inside `DASHER_TRUSTED_PROXY` networks; empty means never trust.
- Backup archives contain WireGuard private keys: restore validates member paths, files are written with their archived modes, and docs warn to protect the archive. No secrets in audit/log output beyond action names.
- Watchdog failures (webhook down, missing binaries) must never crash the check; findings are log lines, exit code stays 0 unless the module itself cannot run.
- TDD per task; full gates (`make test`, `make lint`, `make test-frontend`, `make build`, `make deb-verify`) green before deploy.

## Review Focus

- **Header spoofing:** untrusted peer sends `X-Forwarded-Proto: https` and `X-Forwarded-For: 1.2.3.4`; expected: HTTPS requirement still blocks, audit/rate-limit IP is the real peer.
- **Trusted chain walk:** proxy appends client IP; expected: real client IP wins over earlier spoofed entries.
- **Restore safety:** a crafted archive with `../` members or absolute paths must be rejected before any file is written or service stopped.
- **Backup consistency:** the archived DB must open and contain the users present at backup time (sqlite backup API, not a raw file copy under write load).
- **Watchdog false positives:** a freshly created interface with never-connected peers must not alert; a peer whose handshake aged out must.

---

### Task 1: Trusted-proxy helpers + middleware/audit/rate-limit wiring

**Files:**
- Create: `backend/app/core/proxy.py`, `tests/unit/test_proxy.py`
- Modify: `backend/app/core/config.py` (`trusted_proxies` field parsed from `DASHER_TRUSTED_PROXY`), `backend/app/main.py` (HTTPS middleware via `effective_scheme`), `backend/app/security/__init__.py` (`record_audit` IP via helper), `backend/app/api/v1/router.py` (`_client_ip` via helper)
- Test: `tests/unit/test_proxy.py`, extend `tests/unit/test_system_bind_api.py` style middleware test only if TestClient peer control works (else unit-test helpers + one middleware test via `TestClient(app, client=(...))` if supported)

**Interfaces:**
- Produces: `parse_trusted_proxies(value: str | None) -> tuple` of `ipaddress` networks (invalid entries raise `ValueError` at parse time in settings), `is_trusted_proxy(peer: str | None, nets) -> bool`, `effective_client_ip(headers, peer, nets) -> str`, `effective_scheme(headers, peer, nets, url_scheme) -> str`.

- [ ] Write failing tests: parse valid/invalid lists; untrusted peer ignores both headers; trusted peer honors proto; XFF chain walk picks first untrusted from the right; all-trusted chain falls back to leftmost; missing/invalid peer strings never trusted.
- [ ] Run tests. Expected: FAIL.
- [ ] Implement helpers; wire middleware (replace direct header read), `record_audit` ip, router `_client_ip`.
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(proxy): honor forwarded headers only from trusted proxies`.

### Task 2: Proxy examples + docs wiring

**Files:**
- Create: `packaging/proxy/nginx-dasher.conf`, `packaging/proxy/Caddyfile`
- Modify: `docs/RUNNING_ON_DEBIAN.md` (reverse-proxy subsection under listen-address section: loopback bind + proxy + trusted proxy env + disable docs/metrics note), `tests/unit/test_packaging.py` (assert example files exist and contain the loopback upstream + forwarded-proto overwrite)

- [ ] Write failing packaging test (files exist with key lines).
- [ ] Run. Expected: FAIL.
- [ ] Add example configs and docs.
- [ ] Run. Expected: PASS.
- [ ] Commit: `docs(proxy): packaged nginx/Caddy examples and trusted-proxy guide`.

### Task 3: `dasher-admin backup` / `restore`

**Files:**
- Modify: `scripts/dasher_admin.py` (subcommands `backup <file>`, `restore <file> [--yes]`; archive contents: `Dasher.db` via sqlite3 backup API into staging temp, `wireguard/` tree from `DASHER_WIREGUARD_DIR`, bind drop-in from `DASHER_SYSTEMD_DIR`, `99-dasher-wirerouter.conf` if present, `dasher-wg.nft` if present, `manifest.json`; restore validates members, stops services via fixed-argv systemctl, restores with modes, starts services; `--no-restart` test flag skips systemctl calls)
- Test: `tests/unit/test_dasher_admin_cli.py` (extend with BackupCliTest)

**Interfaces:**
- Produces: archive layout `manifest.json`, `Dasher.db`, `wireguard/**`, `systemd/dasher-backend.service.d/bind.conf` (when present), `etc/sysctl.d/99-dasher-wirerouter.conf` (when present), `wireguard/dasher-wg.nft` (inside wireguard tree when present).

- [ ] Write failing tests: backup creates readable tar with manifest + DB containing a created user; restore after deleting the wg config and drop-in recreates both byte-identical; crafted tar with `../evil` member rejected with nothing written outside staging and services untouched (no-restart flag path still validates first); restore without `--yes` and stdin EOF aborts.
- [ ] Run tests. Expected: FAIL.
- [ ] Implement.
- [ ] Run tests. Expected: PASS.
- [ ] Commit: `feat(cli): dasher-admin backup and restore`.

### Task 4: Version bump 0.2.0 + changelog

**Files:**
- Modify: `pyproject.toml`, `scripts/build_deb.py`, `frontend/package.json` + `frontend/package-lock.json` (via `npm version 0.2.0 --no-git-tag-version`), `packaging/debian/changelog` (new top entry listing WireRouter VPS profile, bind control, CLI, hardening fixes)

- [ ] Bump versions; verify `grep -rn "0.1.0"` only remains in historical changelog entries.
- [ ] Run `make test-frontend` + packaging tests. Expected: PASS.
- [ ] Commit: `chore(release): bump version to 0.2.0`.

### Task 5: Watchdog module + systemd timer

**Files:**
- Create: `backend/app/agent/watchdog.py`, `packaging/systemd/dasher-watchdog.service`, `packaging/systemd/dasher-watchdog.timer`
- Modify: `packaging/debian/dasher-manager.postinst` (enable timer), `scripts/build_deb.py` only if staging needs the new units (it copies the whole systemd dir, so no change expected; add packaging test asserting staged watchdog units exist)
- Test: `tests/unit/test_watchdog.py`

**Interfaces:**
- Produces: `run_check(settings, *, now=None, webhook_url=None, log_path=None) -> dict` returning `{checked_at, findings: [{check, severity, message, ...}], webhook]: "sent"|"skipped"|"failed"}` and `main()` entry `python -m backend.app.agent.watchdog` appending one JSON line per finding (or a single `{"status":"ok"}` line) to the watchdog log.

- [ ] Write failing tests with mocked snapshot/services: down interface alerts; never-connected peer does not alert; stale handshake alerts past threshold; missing kea binary is not an alert (only installed-but-inactive services alert); webhook POST attempted with findings JSON and failure tolerated.
- [ ] Run tests. Expected: FAIL.
- [ ] Implement module + units; postinst enables timer.
- [ ] Run tests + packaging staging test. Expected: PASS.
- [ ] Commit: `feat(watchdog): periodic tunnel and service health checks with webhook alerts`.

### Task 6: Full gates, VM deployment, traffic proof, review, push

- [ ] Full gates green (`make test`, `make lint`, `make test-frontend`, `make build`, `make deb-verify`).
- [ ] Build `0.2.0` `.deb` on Debian 13 VM, install on both VMs (force reinstall same-version trap avoided by version bump; apt resolves new Depends).
- [ ] Trusted-proxy proof: backend drop-in `DASHER_TRUSTED_PROXY=127.0.0.1` + require-https on `.153`; spoofed header from dev host does not satisfy HTTPS (403), local proxy-style header from loopback does; audit log shows real IPs.
- [ ] Backup/restore drill on `.153`: backup, delete a test WireGuard config, restore, verify config returns.
- [ ] Watchdog proof: start timer, run service once, log line present; force a down-interface condition and re-run to see an alert line.
- [ ] Third-host traffic proof: on `.52` create routing wg0 + client profile via API; on `.53` install the client config with `wg-quick up`; from `.53` ping the tunnel gateway and `1.1.1.1` (full tunnel) successfully; then tear down (delete interface on `.52`, `wg-quick down` on `.53`).
- [ ] Docs (`progress.md`, `REMAINING_WORK_PLAN.md`, README counts if changed), whole-branch review subagent, fix pass, tag `v0.2.0`, push branch + tag.
