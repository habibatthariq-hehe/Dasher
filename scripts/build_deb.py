#!/usr/bin/env python3
"""Build a Debian binary package for Dasher Manager.

Uses dpkg-deb when available (the normal path on Debian). On non-Debian hosts it
still assembles and validates the complete package tree under dist-deb/ without
invoking dpkg-deb, so the layout can be inspected and tested.
"""

import argparse
import os
import shutil
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "dasher-manager"
VERSION = "0.2.0"
ARCH = "amd64"
CONTROL = f"""Package: {PACKAGE}
Version: {VERSION}
Section: net
Priority: optional
Architecture: {ARCH}
Maintainer: Dasher Manager Contributors <maintainers@dasher-manager.invalid>
Depends: python3, python3-venv, python3-pip, adduser, procps, iproute2, nftables, wireguard-tools
Description: web-based Linux server administration platform
 Dasher Manager provides a centralized web interface for monitoring a Linux
 server and managing DHCP (Kea and legacy ISC) and BIND9 DNS configuration.
 Privileged operations are delegated to a restricted root agent over a local
 Unix socket. Native service configuration remains authoritative and all
 changes are validated, backed up, audited and recoverable.
"""


def copy_tree(source: Path, destination: Path) -> None:
    if not source.exists():
        raise FileNotFoundError(source)
    shutil.copytree(source, destination, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".gitkeep"))


def optional_tree(source: Path, destination: Path, label: str) -> None:
    """Copy a generated directory when present; skip it otherwise.

    Frontend assets are produced by `make build` before `make deb`, but a fresh
    checkout (or unit-test job) has no dist/ directory. Staging must still work
    so the layout can be validated independently of build order.
    """
    if source.is_dir():
        copy_tree(source, destination)
    else:
        print(f"note: {label} not present at {source}; skipping (run `make build` first for a complete package)")


def stage_payload(root: Path, systemd_dest: str = "lib/systemd/system") -> Path:
    """Stage the installed payload under ``root`` (shared by .deb and .rpm)."""
    mappings = [
        (ROOT / "backend" / "app", root / "usr/lib/dasher-manager/backend/app", False),
        (ROOT / "backend" / "alembic.ini", root / "usr/lib/dasher-manager/backend/alembic.ini", False),
        (ROOT / "backend" / "requirements.txt", root / "usr/lib/dasher-manager/backend/requirements.txt", False),
        (ROOT / "backend" / "migrations", root / "usr/lib/dasher-manager/backend/migrations", False),
        (ROOT / "scripts" / "dasher_admin.py", root / "usr/bin/dasher-admin", False),
        (ROOT / "frontend" / "dist", root / "usr/lib/dasher-manager/frontend", True),
        (ROOT / "packaging" / "systemd", root / systemd_dest, False),
        (ROOT / "packaging" / "config", root / "etc/dasher-manager", False),
    ]
    for source, destination, optional in mappings:
        if source.is_dir():
            copy_tree(source, destination)
        elif optional:
            optional_tree(source, destination, source.relative_to(ROOT).as_posix())
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

    cli = root / "usr/bin/dasher-admin"
    if cli.exists():
        cli.chmod(0o755)
        # Dependencies live in the application venv on installed systems, so
        # the packaged CLI must not run under the system python3.
        lines = cli.read_text(encoding="utf-8").splitlines(keepends=True)
        if lines and lines[0].startswith("#!"):
            lines[0] = "#!/usr/lib/dasher-manager/venv/bin/python\n"
            cli.write_text("".join(lines), encoding="utf-8")

    for directory in (
        "var/lib/dasher-manager/backups", "var/lib/dasher-manager/operations",
        "var/lib/dasher-manager/transactions", "var/log/dasher-manager",
        "run/dasher-manager",
    ):
        (root / directory).mkdir(parents=True, exist_ok=True)
    return root


def stage(root: Path) -> Path:
    if root.exists():
        shutil.rmtree(root)
    debian = root / "DEBIAN"
    debian.mkdir(parents=True)
    (debian / "control").write_text(CONTROL, encoding="utf-8")
    (debian / "conffiles").write_text("/etc/dasher-manager/config.yaml\n", encoding="utf-8")

    for name in ("postinst", "prerm", "postrm"):
        source = ROOT / "packaging" / "debian" / f"{PACKAGE}.{name}"
        target = debian / name
        shutil.copy2(source, target)
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    return stage_payload(root)


def build(output: Path, root: Path) -> None:
    stage(root)
    dpkg_deb = shutil.which("dpkg-deb")
    output.mkdir(parents=True, exist_ok=True)
    if dpkg_deb:
        target = output / f"{PACKAGE}_{VERSION}_{ARCH}.deb"
        # Staged files belong to the build user; installed files must be root-owned.
        subprocess.run([dpkg_deb, "--root-owner-group", "--build", str(root), str(target)], check=True)
        print(f"Built {target}")
    else:
        print(f"dpkg-deb not available; staged package tree at {root}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "dist-deb"), help="output directory")
    parser.add_argument("--install-root", default=None, help="stage package tree at this root (for make install-deb)")
    args = parser.parse_args()
    if args.install_root:
        path = stage(Path(args.install_root))
        print(f"Staged package tree at {path}")
    else:
        build(Path(args.out), ROOT / "dist-deb" / "tree")


if __name__ == "__main__":
    main()
