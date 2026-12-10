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


def _cmd_backup(backend, db, args) -> int:
    destination = Path(args.file).expanduser()
    db_path = _backup_db_path()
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
    except (OSError, sqlite3.Error, tarfile.TarError) as exc:
        print(f"error: backup failed: {exc}", file=sys.stderr)
        return 2
    print(f"Backup written to {destination} ({destination.stat().st_size} bytes, {len(entries)} files).")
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

    bind = sub.add_parser("bind-address", help="show or change the backend listen address (terminal recovery)")
    bind_sub = bind.add_subparsers(dest="bind_action")
    bind_sub.add_parser("show", help="show the effective listen address")
    bind_set = bind_sub.add_parser("set", help="set the listen address host (IP, 0.0.0.0, or 127.0.0.1)")
    bind_set.add_argument("host")
    bind_set.add_argument("--no-restart", action="store_true")
    bind_reset = bind_sub.add_parser("reset", help="remove the drop-in and return to the package default 0.0.0.0")
    bind_reset.add_argument("--no-restart", action="store_true")
    bind.set_defaults(func=_cmd_bind_address)

    backup = sub.add_parser("backup", help="write a backup archive of the database and WireGuard configuration")
    backup.add_argument("file")
    backup.set_defaults(func=_cmd_backup)

    restore = sub.add_parser("restore", help="restore a backup archive (stops services unless --no-restart)")
    restore.add_argument("file")
    restore.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    restore.add_argument("--no-restart", action="store_true", help="do not stop/start services (testing)")
    restore.set_defaults(func=_cmd_restore)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in ("bind-address", "backup", "restore"):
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
