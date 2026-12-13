#!/usr/bin/env python3
"""Terminal user administration for Dasher Manager.

Run on the server (usually with sudo) to create users or reset a forgotten
password without needing to sign in to the web UI:

    sudo dasher-admin list-users
    sudo dasher-admin create-user alice --role Operator
    sudo dasher-admin reset-password alice
    sudo dasher-admin set-role alice Administrator
    sudo dasher-admin bind-address            # show listen address
    sudo dasher-admin bind-address reset      # recover to 0.0.0.0 if the web UI is unreachable

In a source checkout, run it as:

    python scripts/dasher_admin.py <command> ...

The database path comes from DASHER_DB_PATH. When that variable is unset and
the installed layout (/usr/lib/dasher-manager) is present, the CLI defaults
to /var/lib/dasher-manager/Dasher.db, matching the packaged services.
"""

import argparse
import getpass
import ipaddress
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROLES = ("Administrator", "Operator", "Viewer")


def _bootstrap_paths() -> None:
    # Packaged installs carry dependencies in the application venv, while the
    # shebang may resolve to the system python3 (which lacks sqlalchemy etc).
    # Re-exec once with the venv interpreter when the installed layout exists.
    venv_python = Path("/usr/lib/dasher-manager/venv/bin/python")
    if venv_python.is_file() and not os.getenv("_DASHER_ADMIN_VENV"):
        # Compare prefixes, not resolved executables: the venv python is a
        # symlink to the system python, so resolve() would wrongly match
        # while sys.path still lacks the venv site-packages.
        if Path(sys.prefix).resolve() != venv_python.parent.parent.resolve():
            env = {**os.environ, "_DASHER_ADMIN_VENV": "1"}
            os.execve(venv_python, [str(venv_python), str(Path(__file__).resolve()), *sys.argv[1:]], env)

    candidates = (
        Path("/usr/lib/dasher-manager"),
        Path(__file__).resolve().parents[1],
        Path.cwd(),
    )
    for candidate in candidates:
        if (candidate / "backend" / "app").is_dir() and str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
            break
    if not os.getenv("DASHER_DB_PATH") and (Path("/usr/lib/dasher-manager/backend").is_dir()):
        os.environ["DASHER_DB_PATH"] = "/var/lib/dasher-manager/Dasher.db"


_bootstrap_paths()


def _backend():
    from pydantic import TypeAdapter

    from backend.app.core.database import SessionLocal, init_database
    from backend.app.models import User
    from backend.app.schemas.auth import Password, Username
    from backend.app.security import (
        create_user,
        hash_password,
        normalize_username,
        record_audit,
        revoke_all_api_tokens,
        revoke_all_sessions,
    )

    return {
        "SessionLocal": SessionLocal,
        "init_database": init_database,
        "User": User,
        "create_user": create_user,
        "hash_password": hash_password,
        "normalize_username": normalize_username,
        "record_audit": record_audit,
        "revoke_all_sessions": revoke_all_sessions,
        "revoke_all_api_tokens": revoke_all_api_tokens,
        "username_adapter": TypeAdapter(Username),
        "password_adapter": TypeAdapter(Password),
    }


def _prompt_password(backend, supplied: str | None) -> str:
    if supplied:
        print(
            "warning: a password passed on the command line can be visible in "
            "shell history and process lists; prefer the interactive prompt.",
            file=sys.stderr,
        )
        password = supplied
    else:
        password = getpass.getpass("New password: ")
        if getpass.getpass("Confirm new password: ") != password:
            raise ValueError("passwords do not match")
    from pydantic import ValidationError

    try:
        backend["password_adapter"].validate_python(password)
    except ValidationError as exc:
        raise ValueError(exc.errors()[0]["msg"]) from exc
    return password


def _find_user(backend, db, username: str):
    normalized = backend["username_adapter"].validate_python(username)
    return db.query(backend["User"]).filter(backend["User"].username == normalized).first()


def _cmd_create_user(backend, db, args) -> int:
    if _find_user(backend, db, args.username) is not None:
        print(f"error: user '{args.username}' already exists", file=sys.stderr)
        return 2
    password = _prompt_password(backend, args.password)
    user = backend["create_user"](db, args.username, password, args.role)
    backend["record_audit"](db, "auth.admin_create_user", user.username, "success", None, user.id)
    print(f"Created user '{user.username}' with role {user.role}.")
    return 0


def _cmd_reset_password(backend, db, args) -> int:
    user = _find_user(backend, db, args.username)
    if user is None:
        print(f"error: user '{args.username}' not found; run 'dasher-admin list-users' first", file=sys.stderr)
        return 2
    password = _prompt_password(backend, args.password)
    user.password_hash = backend["hash_password"](password)
    db.commit()
    backend["revoke_all_sessions"](db, user.id)
    backend["revoke_all_api_tokens"](db, user.id)
    backend["record_audit"](db, "auth.admin_reset_password", user.username, "success", None, user.id)
    print(f"Password reset for user '{user.username}'. Existing sessions and API tokens were revoked.")
    return 0


def _cmd_list_users(backend, db, args) -> int:
    users = db.query(backend["User"]).order_by(backend["User"].username).all()
    if not users:
        print("No users yet. Create the first administrator with:")
        print("  sudo dasher-admin create-user <username> --role Administrator")
        return 0
    print("USERNAME\tROLE\tACTIVE")
    for user in users:
        print(f"{user.username}\t{user.role}\t{str(bool(user.is_active)).lower()}")
    return 0


def _cmd_set_role(backend, db, args) -> int:
    user = _find_user(backend, db, args.username)
    if user is None:
        print(f"error: user '{args.username}' not found; run 'dasher-admin list-users' first", file=sys.stderr)
        return 2
    user.role = args.role
    db.commit()
    backend["record_audit"](db, "auth.admin_set_role", user.username, f"role:{args.role}", None, user.id)
    print(f"User '{user.username}' role set to {args.role}.")
    return 0


def _cmd_deactivate_user(backend, db, args) -> int:
    user = _find_user(backend, db, args.username)
    if user is None:
        print(f"error: user '{args.username}' not found; run 'dasher-admin list-users' first", file=sys.stderr)
        return 2
    user.is_active = False
    db.commit()
    backend["revoke_all_sessions"](db, user.id)
    backend["revoke_all_api_tokens"](db, user.id)
    backend["record_audit"](db, "auth.admin_deactivate_user", user.username, "success", None, user.id)
    print(f"User '{user.username}' deactivated. Existing sessions and API tokens were revoked.")
    return 0


def _bind_dropin_path() -> Path:
    base = os.getenv("DASHER_SYSTEMD_DIR") or "/etc/systemd/system"
    return Path(base) / "dasher-backend.service.d" / "bind.conf"


def _tls_dir() -> Path:
    return Path(os.getenv("DASHER_TLS_DIR") or "/etc/dasher-manager/tls")


def _https_dropin_path() -> Path:
    base = os.getenv("DASHER_SYSTEMD_DIR") or "/etc/systemd/system"
    return Path(base) / "dasher-backend.service.d" / "https.conf"


def _nginx_snippet_path() -> Path:
    return Path(os.getenv("DASHER_NGINX_TLS_CONF") or "/etc/nginx/snippets/dasher-tls.conf")


def _local_ip_addresses() -> set[str]:
    import json as _json

    ip_exe = shutil.which("ip")
    if ip_exe is None:
        return set()
    try:
        result = subprocess.run([ip_exe, "-j", "addr", "show"], capture_output=True, text=True, timeout=5, check=False)
        rows = _json.loads(result.stdout or "[]") if result.returncode == 0 else []
    except (OSError, ValueError):
        return set()
    addresses: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        for info in row.get("addr_info") or []:
            if isinstance(info, dict) and info.get("local"):
                try:
                    addresses.add(str(ipaddress.ip_address(info["local"])))
                except ValueError:
                    continue
    return addresses


def _validate_bind_host(value: str) -> str:
    text = value.strip()
    if text in ("0.0.0.0", "::"):
        return text
    try:
        canonical = str(ipaddress.ip_address(text))
    except ValueError as exc:
        raise ValueError(f"invalid listen address: {value!r}") from exc
    if canonical in ("127.0.0.1", "::1"):
        return canonical
    if canonical not in _local_ip_addresses():
        raise ValueError(f"listen address {canonical} is not assigned to this host")
    return canonical


def _audit_bind(action: str, host: str) -> None:
    try:
        backend = _backend()
        backend["init_database"]()
        db = backend["SessionLocal"]()
        try:
            backend["record_audit"](db, action, host, "success", None, None)
        finally:
            db.close()
    except Exception as exc:
        print(f"warning: could not record bind audit entry ({exc})", file=sys.stderr)


def _restart_backend() -> bool:
    systemctl = shutil.which("systemctl")
    if systemctl is None:
        print("warning: systemctl not found; restart dasher-backend manually", file=sys.stderr)
        return False
    ok = True
    for args in (["daemon-reload"], ["restart", "dasher-backend.service"]):
        result = subprocess.run([systemctl, *args], capture_output=True, text=True, timeout=30, check=False)
        if result.returncode != 0:
            print(f"warning: systemctl {' '.join(args)} failed (rc={result.returncode})", file=sys.stderr)
            ok = False
    return ok


def _cmd_bind_address(backend, db, args) -> int:
    action = getattr(args, "bind_action", None) or "show"
    path = _bind_dropin_path()
    if action == "show":
        host = None
        source = None
        dropin_dir = path.parent
        candidates = sorted(dropin_dir.glob("*.conf")) if dropin_dir.is_dir() else []
        for candidate in candidates:
            try:
                lines = candidate.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in lines:
                if "DASHER_BIND_HOST=" in line:
                    host = line.split("DASHER_BIND_HOST=", 1)[1].strip().strip('"')
                    source = candidate
        if host is not None:
            print(f"Listen address: {host} (from {source})")
        else:
            print("Listen address: 0.0.0.0 (package default, no drop-in sets DASHER_BIND_HOST)")
        print("Exposing this beyond a trusted LAN? Run 'sudo dasher-admin tls guide' for HTTPS setup.")
        return 0
    if action == "set":
        host = _validate_bind_host(args.host)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(f"[Service]\nEnvironment=DASHER_BIND_HOST={host}\n", encoding="utf-8")
        tmp.chmod(0o644)
        tmp.replace(path)
        _audit_bind("system.bind.cli_set", host)
        if args.no_restart:
            print(f"Listen address set to {host} in {path} (restart skipped).")
            return 0
        if not _restart_backend():
            print("warning: drop-in written but restart failed; run: sudo systemctl daemon-reload && sudo systemctl restart dasher-backend", file=sys.stderr)
            return 2
        print(f"Listen address set to {host} and backend restarted.")
        return 0
    if action == "reset":
        path.unlink(missing_ok=True)
        _audit_bind("system.bind.cli_reset", "0.0.0.0")
        if args.no_restart:
            print("Listen address drop-in removed (restart skipped); package default 0.0.0.0 applies on next start.")
            return 0
        if not _restart_backend():
            print("warning: drop-in removed but restart failed; run: sudo systemctl daemon-reload && sudo systemctl restart dasher-backend", file=sys.stderr)
            return 2
        print("Listen address reset to package default 0.0.0.0 and backend restarted.")
        return 0
    print(f"error: unknown bind-address action '{action}'", file=sys.stderr)
    return 2


_OS_RELEASE = Path("/etc/os-release")
_RHEL_DISTRO_IDS = frozenset({"fedora", "rhel", "centos", "rocky", "almalinux", "ol"})


def _install_command(package: str) -> str:
    """Distro-aware install hint: dnf on Fedora/Rocky/RHEL, apt elsewhere."""
    try:
        fields = {}
        for line in _OS_RELEASE.read_text(encoding="utf-8", errors="replace").splitlines():
            key, separator, value = line.partition("=")
            if separator:
                fields[key.strip()] = value.strip().strip('"')
    except OSError:
        fields = {}
    ids = {fields.get("ID", "").lower()} | {item.lower() for item in fields.get("ID_LIKE", "").split()}
    if ids & _RHEL_DISTRO_IDS or ids & {"rhel", "fedora", "centos"}:
        return f"dnf install {package}"
    return f"apt install {package}"


def _openssl() -> str:
    openssl = shutil.which("openssl")
    if openssl is None:
        raise ValueError(f"openssl is required to generate a certificate; install it with: {_install_command('openssl')}")
    return openssl


def _generate_self_signed(host: str, directory: Path) -> tuple[Path, Path]:
    openssl = _openssl()
    directory.mkdir(parents=True, exist_ok=True)
    cert = directory / "dasher.crt"
    key = directory / "dasher.key"
    san = f"IP:{host}" if _is_ip(host) else f"DNS:{host}"
    result = subprocess.run(
        [
            openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key), "-out", str(cert),
            "-days", "825", "-subj", f"/CN={host}",
            "-addext", f"subjectAltName={san}",
        ],
        capture_output=True, text=True, timeout=120, check=False,
    )
    if result.returncode != 0:
        raise ValueError(f"openssl failed: {(result.stderr or result.stdout).strip()[-400:]}")
    key.chmod(0o600)
    cert.chmod(0o644)
    return cert, key


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def _write_https_dropin() -> Path:
    path = _https_dropin_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        "[Service]\n"
        "Environment=DASHER_BIND_HOST=127.0.0.1\n"
        "Environment=DASHER_REQUIRE_HTTPS=true\n"
        "Environment=DASHER_COOKIE_SECURE=true\n"
        "Environment=DASHER_TRUSTED_PROXY=127.0.0.1,::1\n",
        encoding="utf-8",
    )
    tmp.chmod(0o644)
    tmp.replace(path)
    return path


def _write_nginx_snippet(cert: Path, key: Path) -> Path:
    path = _nginx_snippet_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Dasher Manager TLS settings, written by dasher-admin tls.\n"
        "# Include inside a server { listen 443 ssl; ... } block:\n"
        "#   include snippets/dasher-tls.conf;\n"
        f"ssl_certificate     {cert};\n"
        f"ssl_certificate_key {key};\n"
        "ssl_protocols       TLSv1.2 TLSv1.3;\n"
        "ssl_prefer_server_ciphers off;\n",
        encoding="utf-8",
    )
    path.chmod(0o644)
    return path


def _read_dropin_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("Environment=") and "=" in line:
            key, _, value = line[len("Environment="):].partition("=")
            values[key.strip()] = value.strip().strip('"')
    return values


def _cmd_tls(backend, db, args) -> int:
    action = getattr(args, "tls_action", None) or "status"
    https_dropin = _https_dropin_path()
    if action == "guide":
        print("TLS / HTTPS setup guide for Dasher Manager")
        print()
        print("1. Decide how clients reach the server:")
        print("   - Trusted LAN only?  Plain HTTP on :8000 may be acceptable.")
        print("   - Anything else (WAN, VPN, untrusted LAN)?  Put HTTPS in front.")
        print()
        print("2. Pick the certificate path:")
        print("   - Lab or internal network, no public DNS name:")
        print("       sudo dasher-admin tls self-signed <ip-or-hostname>")
        print("     Generates a certificate (browsers warn until clients trust it).")
        print("   - Public domain name:")
        print("       sudo dasher-admin tls acme <domain>")
        print("     Then follow the printed certbot steps.")
        print()
        print("3. Both paths switch the backend to loopback + HTTPS-only")
        print("   (DASHER_REQUIRE_HTTPS, DASHER_COOKIE_SECURE, DASHER_TRUSTED_PROXY).")
        print("   Serve it through nginx (or Caddy) on port 443; example configs are")
        print("   in packaging/proxy/ and the TLS snippet is /etc/nginx/snippets/dasher-tls.conf.")
        print()
        print("4. Verify, then check state any time:")
        print("   curl -k https://<host>/        # serves Dasher")
        print("   sudo dasher-admin tls status")
        print()
        print("5. Undo with: sudo dasher-admin tls reset")
        print()
        print("Full documentation: docs/RUNNING_ON_DEBIAN.md, section 11.")
        return 0
    if action == "status":
        env = _read_dropin_env(https_dropin)
        cert = _tls_dir() / "dasher.crt"
        print(f"TLS drop-in: {https_dropin} ({'present' if https_dropin.is_file() else 'absent'})")
        if env:
            for key in ("DASHER_BIND_HOST", "DASHER_REQUIRE_HTTPS", "DASHER_COOKIE_SECURE", "DASHER_TRUSTED_PROXY"):
                if key in env:
                    print(f"  {key}={env[key]}")
        if cert.is_file():
            cert_host = _cert_subject(cert)
            print(f"Certificate: {cert} (CN/SAN host: {cert_host})")
        else:
            print(f"Certificate: none at {cert}")
        print(f"nginx snippet: {_nginx_snippet_path()} ({'present' if _nginx_snippet_path().is_file() else 'absent'})")
        return 0
    if action == "self-signed":
        host = args.host
        if not host:
            raise ValueError("a host (IP or domain clients use) is required, e.g. dasher-admin tls self-signed 192.168.1.10")
        cert, key = _generate_self_signed(host, _tls_dir())
        dropin = _write_https_dropin()
        snippet = _write_nginx_snippet(cert, key)
        _audit_bind("system.tls.cli_self_signed", host)
        print(f"Self-signed certificate for {host} written to {cert.parent} (valid 825 days).")
        print(f"Backend HTTPS drop-in: {dropin}")
        print(f"nginx TLS snippet: {snippet}")
        print("Browsers will warn until the certificate is trusted; install it on client machines or use acme.")
        if args.no_restart:
            print("Restart skipped; run: sudo systemctl daemon-reload && sudo systemctl restart dasher-backend")
            return 0
        if not _restart_backend():
            print("warning: files written but backend restart failed; restart manually", file=sys.stderr)
            return 2
        print("Backend restarted with HTTPS settings. Serve it through nginx on port 443.")
        return 0
    if action == "acme":
        domain = args.domain
        if not domain:
            raise ValueError("a domain is required, e.g. dasher-admin tls acme dasher.example.com")
        _write_https_dropin()
        _audit_bind("system.tls.cli_acme", domain)
        print(f"HTTPS backend drop-in written for {domain}.")
        print("Next steps for a publicly trusted certificate:")
        print(f"  1. sudo {_install_command('certbot')}")
        print(f"  2. sudo certbot certonly --nginx -d {domain}")
        print(f"  3. Include the packaged nginx config (packaging/proxy/nginx-dasher.conf), set the")
        print(f"     certificate paths to /etc/letsencrypt/live/{domain}/, then: sudo nginx -t && sudo systemctl reload nginx")
        print("  4. Restart the backend: sudo systemctl daemon-reload && sudo systemctl restart dasher-backend")
        return 0
    if action == "reset":
        https_dropin.unlink(missing_ok=True)
        _nginx_snippet_path().unlink(missing_ok=True)
        print("TLS drop-in and nginx snippet removed; the backend returns to the bind-address defaults.")
        if not args.no_restart and _restart_backend():
            print("Backend restarted.")
        return 0
    print(f"error: unknown tls action '{action}'", file=sys.stderr)
    return 2


def _cert_subject(cert: Path) -> str:
    openssl = shutil.which("openssl")
    if openssl is None:
        return "unknown (openssl not installed)"
    result = subprocess.run(
        [openssl, "x509", "-in", str(cert), "-noout", "-subject", "-ext", "subjectAltName"],
        capture_output=True, text=True, timeout=10, check=False,
    )
    text = (result.stdout or "").strip().replace("\n", " ")
    return text or "unreadable"


def _ssh_key_path() -> Path:
    return Path(os.getenv("DASHER_SSH_KEY") or "/var/lib/dasher-manager/ssh/id_ed25519")


def _cmd_ssh_key(backend, db, args) -> int:
    key = _ssh_key_path()
    action = getattr(args, "key_action", None) or "show"
    if action == "init":
        if key.exists():
            print(f"SSH key already exists at {key}; use 'ssh-key-show' to print the public key.")
            return 0
        ssh_keygen = shutil.which("ssh-keygen")
        if ssh_keygen is None:
            raise ValueError("ssh-keygen is required (install openssh-client)")
        key.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [ssh_keygen, "-t", "ed25519", "-N", "", "-C", "dasher-manager", "-f", str(key)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if result.returncode != 0:
            raise ValueError(f"ssh-keygen failed: {(result.stderr or result.stdout).strip()}")
        key.chmod(0o600)
        print(f"Created SSH key at {key}.")
    public = key.with_suffix(key.suffix + ".pub")
    if not public.is_file():
        print(f"error: no public key at {public}; run 'dasher-admin ssh-key-init' first", file=sys.stderr)
        return 2
    print(public.read_text(encoding="utf-8").strip())
    print()
    print("Copy that line into the target server's authorized_keys for the SSH user, e.g.:")
    print("  ssh-copy-id -i %s <user>@<host>" % public)
    return 0


def _backup_db_path() -> Path:
    return Path(os.getenv("DASHER_DB_PATH") or "Dasher.db")


def _backup_wg_dir() -> Path:
    return Path(os.getenv("DASHER_WIREGUARD_DIR") or "/etc/wireguard")


def _backup_systemd_dir() -> Path:
    return Path(os.getenv("DASHER_SYSTEMD_DIR") or "/etc/systemd/system")


def _backup_sysctl_path() -> Path:
    return Path(os.getenv("DASHER_SYSCTL_CONF") or "/etc/sysctl.d/99-dasher-wirerouter.conf")


def _systemctl_call(args: list[str]) -> bool:
    systemctl = shutil.which("systemctl")
    if systemctl is None:
        print("warning: systemctl not found", file=sys.stderr)
        return False
    result = subprocess.run([systemctl, *args], capture_output=True, text=True, timeout=30, check=False)
    if result.returncode != 0:
        print(f"warning: systemctl {' '.join(args)} failed (rc={result.returncode})", file=sys.stderr)
        return False
    return True


def _offhost_copy(source: Path, target: str) -> None:
    if target.startswith("-"):
        raise ValueError("--copy-to target must not start with '-'")
    remote = ":" in target or target.startswith(("ssh://", "rsync://"))
    if not remote:
        destination = Path(target).expanduser()
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination / source.name)
        return
    rsync = shutil.which("rsync")
    if rsync is not None:
        subprocess.run([rsync, "-e", "ssh -o BatchMode=yes", "-a", str(source), target], check=True, timeout=600)
        return
    scp = shutil.which("scp")
    if scp is None:
        raise OSError("off-host copy needs rsync or scp on this host")
    subprocess.run([scp, "-q", "-o", "BatchMode=yes", str(source), target], check=True, timeout=600)


def _prune_backups(directory: Path, keep: int) -> list[Path]:
    archives = sorted(
        (path for path in directory.glob("*.tar.gz") if path.is_file()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    removed = []
    for old in archives[keep:]:
        old.unlink()
        removed.append(old)
    return removed


def _inspect_archive(archive_path: Path) -> tuple[list[tarfile.TarInfo], dict]:
    with tarfile.open(archive_path) as archive:
        members = archive.getmembers()
        manifest_member = next((member for member in members if member.name == "manifest.json"), None)
        if manifest_member is None:
            raise tarfile.TarError("archive has no manifest.json")
        manifest_file = archive.extractfile(manifest_member)
        if manifest_file is None:
            raise tarfile.TarError("archive manifest is unreadable")
        manifest = json.loads(manifest_file.read().decode("utf-8"))
    return members, manifest


def _cmd_backup_verify(backend, db, args) -> int:
    archive_path = Path(args.file).expanduser()
    if not archive_path.is_file():
        print(f"error: archive not found at {archive_path}", file=sys.stderr)
        return 2
    try:
        members, manifest = _inspect_archive(archive_path)
    except (tarfile.TarError, OSError, ValueError) as exc:
        print(f"error: invalid archive: {exc}", file=sys.stderr)
        return 2
    names = {str(Path(member.name)) for member in members}
    if "Dasher.db" not in names:
        print("error: archive has no Dasher.db", file=sys.stderr)
        return 2
    listed = set(manifest.get("entries") or [])
    if not listed:
        print("error: manifest lists no entries", file=sys.stderr)
        return 2
    missing = sorted(listed - names - {"manifest.json"})
    if missing:
        print(f"error: manifest entries missing from archive: {', '.join(missing[:5])}", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory() as temporary:
            staging = Path(temporary)
            with tarfile.open(archive_path) as archive:
                db_member = next(member for member in archive.getmembers() if member.name == "Dasher.db")
                db_file = archive.extractfile(db_member)
                if db_file is None:
                    raise tarfile.TarError("Dasher.db is unreadable")
                with db_file, (staging / "Dasher.db").open("wb") as out:
                    shutil.copyfileobj(db_file, out)
            conn = sqlite3.connect(f"file:{staging / 'Dasher.db'}?mode=ro", uri=True)
            try:
                integrity = conn.execute("PRAGMA integrity_check").fetchone()
                users_table = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='users'"
                ).fetchone()
            finally:
                conn.close()
    except (tarfile.TarError, OSError, sqlite3.Error) as exc:
        print(f"error: could not verify archived database: {exc}", file=sys.stderr)
        return 2
    if not integrity or integrity[0] != "ok" or users_table is None:
        print("error: archived database failed integrity or schema validation", file=sys.stderr)
        return 2
    print(f"Backup verified: {archive_path} ({len(members)} files, database integrity ok, created {manifest.get('created_at')}).")
    return 0


def _cmd_backup(backend, db, args) -> int:
    destination = Path(args.file).expanduser()
    db_path = _backup_db_path()
    if args.keep is not None and args.keep < 1:
        print("error: --keep must be at least 1", file=sys.stderr)
        return 2
    if not db_path.is_file():
        print(f"error: database not found at {db_path}", file=sys.stderr)
        return 2
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as temporary:
            staging = Path(temporary) / "payload"
            staging.mkdir()
            source = sqlite3.connect(db_path)
            target = sqlite3.connect(staging / "Dasher.db")
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            wg_dir = _backup_wg_dir()
            if wg_dir.is_dir():
                shutil.copytree(wg_dir, staging / "wireguard", dirs_exist_ok=True)
            dropin = _backup_systemd_dir() / "dasher-backend.service.d" / "bind.conf"
            if dropin.is_file():
                dest = staging / "systemd" / "dasher-backend.service.d" / "bind.conf"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dropin, dest)
            sysctl_path = _backup_sysctl_path()
            if sysctl_path.is_file():
                dest = staging / "etc" / "sysctl.d" / "99-dasher-wirerouter.conf"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sysctl_path, dest)
            fw_path = Path(os.getenv("DASHER_HOST_FIREWALL_NFT") or "/etc/dasher-manager/host-firewall.nft")
            if fw_path.is_file():
                dest = staging / "dasher-manager" / "host-firewall.nft"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(fw_path, dest)
                fw_json = fw_path.with_suffix(".json")
                if fw_json.is_file():
                    shutil.copy2(fw_json, dest.with_suffix(".json"))
            retained_src = Path(os.getenv("DASHER_AGENT_BACKUPS") or "/var/lib/dasher-manager/backups") / "wireguard"
            if retained_src.is_dir():
                shutil.copytree(retained_src, staging / "rollback-backups", dirs_exist_ok=True)
            entries = sorted(
                str(path.relative_to(staging)) for path in staging.rglob("*") if path.is_file()
            )
            manifest = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by": "dasher-admin backup",
                "entries": entries,
            }
            (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            tmp_destination = destination.with_name(destination.name + f".tmp{os.getpid()}")
            try:
                with tarfile.open(tmp_destination, "w:gz") as archive:
                    for path in sorted(staging.rglob("*")):
                        if path.is_file():
                            archive.add(path, arcname=str(path.relative_to(staging)))
                tmp_destination.chmod(0o600)
                os.replace(tmp_destination, destination)
            except BaseException:
                tmp_destination.unlink(missing_ok=True)
                raise
    except (OSError, sqlite3.Error, tarfile.TarError, subprocess.SubprocessError) as exc:
        print(f"error: backup failed: {exc}", file=sys.stderr)
        return 2
    print(f"Backup written to {destination} ({destination.stat().st_size} bytes, {len(entries)} files).")
    if args.copy_to:
        try:
            _offhost_copy(destination, args.copy_to)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"error: local backup kept, but off-host copy failed: {exc}", file=sys.stderr)
            return 2
        print(f"Off-host copy sent to {args.copy_to}.")
    if args.keep is not None:
        try:
            removed = _prune_backups(destination.parent, args.keep)
        except OSError as exc:
            print(f"warning: could not prune old backups: {exc}", file=sys.stderr)
        else:
            if removed:
                print(f"Retention: kept {args.keep}, removed {len(removed)} old backup(s).")
    print("warning: the archive contains WireGuard private keys and the database; protect it like a secret.")
    return 0


def _cmd_restore(backend, db, args) -> int:
    archive_path = Path(args.file).expanduser()
    if not archive_path.is_file():
        print(f"error: archive not found at {archive_path}", file=sys.stderr)
        return 2
    try:
        with tarfile.open(archive_path) as archive:
            members = archive.getmembers()
    except tarfile.TarError as exc:
        print(f"error: invalid archive: {exc}", file=sys.stderr)
        return 2
    for member in members:
        name = member.name
        parts = Path(name).parts
        if (
            Path(name).is_absolute()
            or ".." in parts
            or member.issym()
            or member.islnk()
            or member.isdev()
            or member.isfifo()
            or (member.mode & 0o7000)
        ):
            print(f"error: unsafe archive member: {name!r}", file=sys.stderr)
            return 2
    names = {str(Path(m.name)) for m in members}
    if "Dasher.db" not in names:
        print("error: archive has no Dasher.db to restore", file=sys.stderr)
        return 2
    if "manifest.json" not in names:
        print("error: archive has no manifest.json; refusing to restore an unknown archive", file=sys.stderr)
        return 2
    if len(members) > 10000 or sum(m.size for m in members) > 512 * 1024 * 1024:
        print("error: archive exceeds size limits (10000 files / 512 MiB expanded)", file=sys.stderr)
        return 2
    if not args.yes:
        print(f"This will stop Dasher services and overwrite current configuration from {archive_path} ({len(members)} files).")
        try:
            answer = input("Restore this backup? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print("Restore aborted.")
            return 2
    stopped = False
    try:
        with tempfile.TemporaryDirectory() as temporary:
            staging = Path(temporary)
            with tarfile.open(archive_path) as archive:
                for member in archive.getmembers():
                    target = (staging / member.name).resolve()
                    if staging.resolve() not in target.parents and target != staging.resolve():
                        raise tarfile.TarError(f"unsafe archive member: {member.name!r}")
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif member.isfile():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        source_file = archive.extractfile(member)
                        if source_file is None:
                            raise tarfile.TarError(f"unreadable archive member: {member.name!r}")
                        with source_file, target.open("wb") as out:
                            shutil.copyfileobj(source_file, out)
                        target.chmod(member.mode & 0o777)
            staged_db = staging / "Dasher.db"
            try:
                conn = sqlite3.connect(f"file:{staged_db}?mode=ro", uri=True)
                try:
                    integrity = conn.execute("PRAGMA integrity_check").fetchone()
                    users_table = conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='users'"
                    ).fetchone()
                finally:
                    conn.close()
            except sqlite3.Error as exc:
                print(f"error: archived database is invalid: {exc}", file=sys.stderr)
                return 2
            if not integrity or integrity[0] != "ok" or users_table is None:
                print("error: archived database failed integrity or schema validation", file=sys.stderr)
                return 2
            if not args.no_restart:
                if not _systemctl_call(["stop", "dasher-backend.service", "dasher-agent.service"]):
                    print("error: could not stop Dasher services; restore aborted before writing files", file=sys.stderr)
                    return 2
                stopped = True
            db_path = _backup_db_path()
            db_path.parent.mkdir(parents=True, exist_ok=True)
            db_tmp = db_path.with_name(db_path.name + ".restore-tmp")
            db_tmp.unlink(missing_ok=True)
            source = sqlite3.connect(staging / "Dasher.db")
            target = sqlite3.connect(db_tmp)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            # The backend runs unprivileged as the dasher user; a root-owned
            # restored database would be read-only to it.
            try:
                import pwd

                dasher = pwd.getpwnam("dasher")
                os.chown(db_tmp, dasher.pw_uid, dasher.pw_gid)
            except (KeyError, OSError) as exc:
                print(f"warning: could not chown restored database to dasher user ({exc}); backend may not write to it", file=sys.stderr)
            try:
                db_tmp.chmod(0o640)
            except OSError:
                pass
            os.replace(db_tmp, db_path)
            staged_wg = staging / "wireguard"
            wg_dir = _backup_wg_dir()
            if staged_wg.is_dir():
                if wg_dir.exists():
                    shutil.rmtree(wg_dir)
                shutil.copytree(staged_wg, wg_dir, dirs_exist_ok=True)
                for path in sorted(wg_dir.rglob("*"), reverse=True):
                    try:
                        if path.is_dir():
                            path.chmod(0o700)
                        elif path.name == "dasher-wg.nft":
                            path.chmod(0o644)
                        else:
                            path.chmod(0o600)
                    except OSError:
                        pass
            else:
                print("warning: archive has no wireguard tree; keeping current WireGuard configuration", file=sys.stderr)
            staged_dropin = staging / "systemd" / "dasher-backend.service.d" / "bind.conf"
            current_dropin = _backup_systemd_dir() / "dasher-backend.service.d" / "bind.conf"
            if staged_dropin.is_file():
                current_dropin.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged_dropin, current_dropin)
                current_dropin.chmod(0o644)
            else:
                current_dropin.unlink(missing_ok=True)
            staged_sysctl = staging / "etc" / "sysctl.d" / "99-dasher-wirerouter.conf"
            sysctl_path = _backup_sysctl_path()
            if staged_sysctl.is_file():
                sysctl_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged_sysctl, sysctl_path)
                sysctl_path.chmod(0o644)
            else:
                sysctl_path.unlink(missing_ok=True)
            fw_path = Path(os.getenv("DASHER_HOST_FIREWALL_NFT") or "/etc/dasher-manager/host-firewall.nft")
            staged_fw = staging / "dasher-manager" / "host-firewall.nft"
            if staged_fw.is_file():
                fw_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged_fw, fw_path)
                fw_path.chmod(0o644)
                staged_fw_json = staged_fw.with_suffix(".json")
                if staged_fw_json.is_file():
                    shutil.copy2(staged_fw_json, fw_path.with_suffix(".json"))
                    fw_path.with_suffix(".json").chmod(0o644)
                nft_exe = shutil.which("nft")
                if nft_exe is not None:
                    subprocess.run([nft_exe, "delete", "table", "inet", "dasher_host"], capture_output=True, timeout=10, check=False)
                    loaded_fw = subprocess.run([nft_exe, "-f", str(fw_path)], capture_output=True, text=True, timeout=15, check=False)
                    if loaded_fw.returncode != 0:
                        print("warning: restored host firewall rules failed to load; check nftables", file=sys.stderr)
            else:
                fw_path.unlink(missing_ok=True)
                fw_path.with_suffix(".json").unlink(missing_ok=True)
            staged_retained = staging / "rollback-backups"
            retained_dir = Path(os.getenv("DASHER_AGENT_BACKUPS") or "/var/lib/dasher-manager/backups") / "wireguard"
            if staged_retained.is_dir():
                if retained_dir.exists():
                    shutil.rmtree(retained_dir)
                shutil.copytree(staged_retained, retained_dir, dirs_exist_ok=True)
                for path in sorted(retained_dir.rglob("*"), reverse=True):
                    try:
                        path.chmod(0o700 if path.is_dir() else 0o600)
                    except OSError:
                        pass
            else:
                print("warning: archive has no retained rollback backups; keeping current rollback store", file=sys.stderr)
            if not args.no_restart:
                reload_ok = _systemctl_call(["daemon-reload"])
                restart_ok = _systemctl_call(["restart", "dasher-backend.service", "dasher-agent.service"])
                if not (reload_ok and restart_ok):
                    print("warning: files restored but service restart failed; restart manually", file=sys.stderr)
                    return 2
    except (OSError, sqlite3.Error, tarfile.TarError, TypeError) as exc:
        print(f"error: restore failed: {exc}", file=sys.stderr)
        if stopped:
            print("attempting to restart Dasher services after failed restore...", file=sys.stderr)
            _systemctl_call(["daemon-reload"])
            _systemctl_call(["restart", "dasher-backend.service", "dasher-agent.service"])
        return 2
    print("Restore complete.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dasher-admin", description="Dasher Manager terminal user administration")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create-user", help="create a new user")
    create.add_argument("username")
    create.add_argument("--role", choices=ROLES, default="Viewer")
    create.add_argument("--password", default=None, help="set password non-interactively (discouraged in shell history)")
    create.set_defaults(func=_cmd_create_user)

    reset = sub.add_parser("reset-password", aliases=["change-password"], help="reset a user's password and revoke their sessions")
    reset.add_argument("username")
    reset.add_argument("--password", default=None, help="set password non-interactively (discouraged in shell history)")
    reset.set_defaults(func=_cmd_reset_password)

    sub.add_parser("list-users", help="list existing users and roles").set_defaults(func=_cmd_list_users)

    set_role = sub.add_parser("set-role", help="change a user's role")
    set_role.add_argument("username")
    set_role.add_argument("role", choices=ROLES)
    set_role.set_defaults(func=_cmd_set_role)

    deactivate = sub.add_parser("deactivate-user", help="deactivate a user and revoke their sessions and API tokens")
    deactivate.add_argument("username")
    deactivate.set_defaults(func=_cmd_deactivate_user)

    bind = sub.add_parser("bind-address", help="show or change the backend listen address (terminal recovery)")
    bind_sub = bind.add_subparsers(dest="bind_action")
    bind_sub.add_parser("show", help="show the effective listen address")
    bind_set = bind_sub.add_parser("set", help="set the listen address host (IP, 0.0.0.0, or 127.0.0.1)")
    bind_set.add_argument("host")
    bind_set.add_argument("--no-restart", action="store_true")
    bind_reset = bind_sub.add_parser("reset", help="remove the drop-in and return to the package default 0.0.0.0")
    bind_reset.add_argument("--no-restart", action="store_true")
    bind.set_defaults(func=_cmd_bind_address)

    tls = sub.add_parser("tls", help="set up HTTPS in front of the backend (guide, self-signed, ACME, status, reset)")
    tls_sub = tls.add_subparsers(dest="tls_action")
    tls_sub.add_parser("guide", help="step-by-step guidance for choosing and creating a certificate")
    tls_sub.add_parser("status", help="show the current TLS drop-in, certificate and nginx snippet")
    tls_self = tls_sub.add_parser("self-signed", help="generate a self-signed certificate and switch the backend to HTTPS-only behind loopback")
    tls_self.add_argument("host", nargs="?", default=None, help="IP or domain clients use to reach the server")
    tls_self.add_argument("--no-restart", action="store_true")
    tls_acme = tls_sub.add_parser("acme", help="prepare the backend for an ACME (certbot) certificate")
    tls_acme.add_argument("domain", nargs="?", default=None)
    tls_reset = tls_sub.add_parser("reset", help="remove the HTTPS drop-in and nginx snippet")
    tls_reset.add_argument("--no-restart", action="store_true")
    tls.set_defaults(func=_cmd_tls)

    ssh_key = sub.add_parser("ssh-key", help="manage the backend SSH key used to reach remote servers")
    ssh_key_sub = ssh_key.add_subparsers(dest="key_action")
    ssh_key_sub.add_parser("init", help="generate the SSH key if it does not exist")
    ssh_key_sub.add_parser("show", help="print the public key to copy to a server")
    ssh_key.set_defaults(func=_cmd_ssh_key)

    backup = sub.add_parser("backup", help="write a backup archive of the database and WireGuard configuration")
    backup.add_argument("file")
    backup.add_argument("--copy-to", default=None, help="also copy the archive off-host (local directory, or rsync/scp target like user@host:/path)")
    backup.add_argument("--keep", type=int, default=None, help="keep only the N newest backups in the destination directory")
    backup.set_defaults(func=_cmd_backup)

    verify = sub.add_parser("backup-verify", help="rehearse a restore: check archive safety, manifest, and database integrity")
    verify.add_argument("file")
    verify.set_defaults(func=_cmd_backup_verify)

    restore = sub.add_parser("restore", help="restore a backup archive (stops services unless --no-restart)")
    restore.add_argument("file")
    restore.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    restore.add_argument("--no-restart", action="store_true", help="do not stop/start services (testing)")
    restore.set_defaults(func=_cmd_restore)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in ("bind-address", "tls", "ssh-key", "backup", "backup-verify", "restore"):
        try:
            return args.func(None, None, args)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    backend = _backend()
    backend["init_database"]()
    db = backend["SessionLocal"]()
    try:
        return args.func(backend, db, args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
