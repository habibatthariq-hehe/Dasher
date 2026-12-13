#!/usr/bin/env python3
"""Build an RPM package for Dasher Manager (Fedora / Rocky Linux).

Mirrors scripts/build_deb.py: the payload staging is shared, systemd units
go to /usr/lib/systemd/system (the Fedora/Rocky location) instead of
/lib/systemd/system, and a source tarball is handed to rpmbuild together
with packaging/rpm/dasher-manager.spec when rpmbuild is available. On hosts
without rpmbuild it still stages and validates the complete package tree
under dist-rpm/tree so the layout can be inspected and tested.
"""

import argparse
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_deb import PACKAGE, ROOT, VERSION, stage_payload  # noqa: E402

SPEC = ROOT / "packaging" / "rpm" / f"{PACKAGE}.spec"


def stage_rpm(root: Path) -> Path:
    if root.exists():
        shutil.rmtree(root)
    return stage_payload(root, systemd_dest="usr/lib/systemd/system")


def make_source_tarball(target: Path) -> Path:
    """Create the source tarball the spec's %setup expects."""
    def exclude(member: tarfile.TarInfo):
        parts = Path(member.name).parts
        if "__pycache__" in parts or member.name.endswith(".pyc"):
            return None
        return member

    target.parent.mkdir(parents=True, exist_ok=True)
    arc = f"{PACKAGE}-{VERSION}"
    with tarfile.open(target, "w:gz") as tar:
        for rel in ("backend", "scripts/dasher_admin.py", "packaging/systemd", "packaging/config", "packaging/rpm"):
            tar.add(ROOT / rel, arcname=f"{arc}/{rel}", recursive=True, filter=exclude)
        frontend_dist = ROOT / "frontend" / "dist"
        if frontend_dist.is_dir():
            tar.add(frontend_dist, arcname=f"{arc}/frontend/dist", recursive=True, filter=exclude)
        else:
            print(f"note: {frontend_dist} not present; skipping (run `make build` first for a complete package)")
    return target


def build(output: Path, root: Path) -> None:
    # rpmbuild changes directory into its BUILD tree before running %prep,
    # so relative --define values (the `make rpm` default `--out dist-rpm`)
    # would resolve against the wrong directory. Pass absolute paths.
    output = output.resolve()
    stage_rpm(root)
    output.mkdir(parents=True, exist_ok=True)
    rpmbuild = shutil.which("rpmbuild")
    if not rpmbuild:
        print(f"rpmbuild not available; staged package tree at {root}")
        return

    topdir = output / "rpmbuild"
    sources = topdir / "SOURCES"
    tarball = make_source_tarball(sources / f"{PACKAGE}-{VERSION}.tar.gz")
    subprocess.run(
        [
            rpmbuild, "-bb", str(SPEC),
            "--define", f"_topdir {topdir}",
            "--define", f"_sourcedir {sources}",
            "--define", f"_srcrpmdir {output}",
        ],
        check=True,
    )
    built = sorted((topdir / "RPMS").rglob(f"{PACKAGE}-{VERSION}-*.rpm")) if (topdir / "RPMS").is_dir() else []
    if built:
        for path in built:
            print(f"Built {path}")
    else:
        print(f"Built RPM under {topdir / 'RPMS'} (source tarball: {tarball})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "dist-rpm"), help="output directory")
    parser.add_argument("--install-root", default=None, help="stage package tree at this root (for make install-rpm)")
    args = parser.parse_args()
    if args.install_root:
        path = stage_rpm(Path(args.install_root))
        print(f"Staged package tree at {path}")
    else:
        out = Path(args.out)
        build(out, out / "tree")


if __name__ == "__main__":
    main()
