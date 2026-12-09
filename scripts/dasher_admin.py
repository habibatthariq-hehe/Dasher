#!/usr/bin/env python3
"""Terminal user administration for Dasher Manager.

Run on the server (usually with sudo) to create users or reset a forgotten
password without needing to sign in to the web UI:

    sudo dasher-admin list-users
    sudo dasher-admin create-user alice --role Operator
    sudo dasher-admin reset-password alice
    sudo dasher-admin set-role alice Administrator

In a source checkout, run it as:

    python scripts/dasher_admin.py <command> ...

The database path comes from DASHER_DB_PATH. When that variable is unset and
the installed layout (/usr/lib/dasher-manager) is present, the CLI defaults
to /var/lib/dasher-manager/Dasher.db, matching the packaged services.
"""

import argparse
import getpass
import os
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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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
