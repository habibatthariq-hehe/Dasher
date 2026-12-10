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
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROLES = ("Administrator", "Operator", "Viewer")


def _bootstrap_paths() -> None:
    # Packaged installs carry dependencies in the application venv, while the
    # shebang may resolve to the system python3 (which lacks sqlalchemy etc).
    # Re-exec once with the venv interpreter when the installed layout exists.
    venv_python = Path("/usr/lib/dasher-manager/venv/bin/python")
    if venv_python.is_file() and not os.getenv("_DASHER_ADMIN_VENV"):
        try:
            same = venv_python.resolve() == Path(sys.executable).resolve()
        except OSError:
            same = False
        if not same:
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
    from backend.app.security import create_user, hash_password, normalize_username, record_audit, revoke_all_sessions

    return {
        "SessionLocal": SessionLocal,
        "init_database": init_database,
        "User": User,
        "create_user": create_user,
        "hash_password": hash_password,
        "normalize_username": normalize_username,
        "record_audit": record_audit,
        "revoke_all_sessions": revoke_all_sessions,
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
    backend["record_audit"](db, "auth.admin_reset_password", user.username, "success", None, user.id)
    print(f"Password reset for user '{user.username}'. Existing sessions were revoked.")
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


def _bind_dropin_path() -> Path:
    base = os.getenv("DASHER_SYSTEMD_DIR") or "/etc/systemd/system"
    return Path(base) / "dasher-backend.service.d" / "bind.conf"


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

    bind = sub.add_parser("bind-address", help="show or change the backend listen address (terminal recovery)")
    bind_sub = bind.add_subparsers(dest="bind_action")
    bind_sub.add_parser("show", help="show the effective listen address")
    bind_set = bind_sub.add_parser("set", help="set the listen address host (IP, 0.0.0.0, or 127.0.0.1)")
    bind_set.add_argument("host")
    bind_set.add_argument("--no-restart", action="store_true")
    bind_reset = bind_sub.add_parser("reset", help="remove the drop-in and return to the package default 0.0.0.0")
    bind_reset.add_argument("--no-restart", action="store_true")
    bind.set_defaults(func=_cmd_bind_address)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "bind-address":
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
