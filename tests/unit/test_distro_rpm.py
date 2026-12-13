import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.agent.core.config import AgentSettings
from backend.app.core import distro
from scripts.build_rpm import ROOT, stage_rpm

FEDORA_OS_RELEASE = """\
NAME="Fedora Linux"
VERSION="42 (Workstation Edition)"
ID=fedora
VERSION_ID=42
PRETTY_NAME="Fedora Linux 42 (Workstation Edition)"
"""

ROCKY_OS_RELEASE = """\
NAME="Rocky Linux"
VERSION="9.5 (Blue Onyx)"
ID="rocky"
ID_LIKE="rhel centos fedora"
VERSION_ID="9.5"
PRETTY_NAME="Rocky Linux 9.5 (Blue Onyx)"
"""

DEBIAN_OS_RELEASE = """\
PRETTY_NAME="Debian GNU/Linux 13 (trixie)"
ID=debian
VERSION_ID="13"
"""

UBUNTU_OS_RELEASE = """\
PRETTY_NAME="Ubuntu 24.04.2 LTS"
ID=ubuntu
ID_LIKE=debian
VERSION_ID="24.04"
"""


def _detect(text: str) -> distro.DistroInfo:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "os-release"
        path.write_text(text)
        return distro.detect_distro(path)


class DistroDetectionTest(unittest.TestCase):
    def test_fedora_is_rhel_family(self):
        info = _detect(FEDORA_OS_RELEASE)
        self.assertEqual(info.family, "rhel")
        self.assertEqual(info.id, "fedora")

    def test_rocky_is_rhel_family_via_id_like(self):
        info = _detect(ROCKY_OS_RELEASE)
        self.assertEqual(info.family, "rhel")
        self.assertEqual(info.id, "rocky")
        self.assertEqual(info.version_id, "9.5")

    def test_debian_and_ubuntu_are_debian_family(self):
        self.assertEqual(_detect(DEBIAN_OS_RELEASE).family, "debian")
        self.assertEqual(_detect(UBUNTU_OS_RELEASE).family, "debian")

    def test_missing_os_release_is_unknown(self):
        info = distro.detect_distro("/nonexistent/os-release")
        self.assertEqual(info.family, "unknown")

    def test_rhel_defaults(self):
        configs = distro.default_config_paths("rhel")
        self.assertEqual(configs["bind9"], "/etc/named.conf")
        self.assertEqual(configs["kea"], "/etc/kea/kea-dhcp4.conf")
        self.assertEqual(configs["isc"], "/etc/dhcp/dhcpd.conf")
        self.assertEqual(distro.default_zone_dir("rhel"), "/var/named")
        units = distro.default_service_units("rhel")
        self.assertIn("dhcpd.service", units)
        self.assertIn("dhcpd6.service", units)
        self.assertIn("named.service", units)
        self.assertNotIn("isc-dhcp-server.service", units)

    def test_debian_defaults_unchanged(self):
        configs = distro.default_config_paths("debian")
        self.assertEqual(configs["bind9"], "/etc/bind/named.conf")
        self.assertEqual(distro.default_zone_dir("debian"), "/etc/bind/zones")
        units = distro.default_service_units("debian")
        self.assertIn("isc-dhcp-server.service", units)
        self.assertIn("isc-dhcp-server6.service", units)

    def test_unit_names_per_family(self):
        self.assertEqual(distro.isc_service_unit(4, "rhel"), "dhcpd.service")
        self.assertEqual(distro.isc_service_unit(6, "rhel"), "dhcpd6.service")
        self.assertEqual(distro.isc_service_unit(4, "debian"), "isc-dhcp-server.service")
        self.assertEqual(distro.isc_service_unit(6, "debian"), "isc-dhcp-server6.service")
        self.assertEqual(distro.kea_service_unit(4), "kea-dhcp4.service")
        self.assertEqual(distro.bind_service_unit("rhel"), "named.service")
        self.assertEqual(distro.bind_service_unit("debian"), "named.service")

    def test_package_install_command_per_family(self):
        self.assertEqual(distro.package_install_command("openssl", "rhel"), "dnf install openssl")
        self.assertEqual(distro.package_install_command("openssl", "debian"), "apt install openssl")


class AgentSettingsDistroTest(unittest.TestCase):
    def test_rhel_family_defaults(self):
        settings = AgentSettings(distro_family="rhel")
        self.assertEqual(settings.config_paths["bind9"], "/etc/named.conf")
        self.assertEqual(settings.zone_dir, "/var/named")
        self.assertIn("dhcpd.service", settings.service_units)
        self.assertNotIn("isc-dhcp-server.service", settings.service_units)

    def test_debian_family_defaults(self):
        settings = AgentSettings(distro_family="debian")
        self.assertEqual(settings.config_paths["bind9"], "/etc/bind/named.conf")
        self.assertEqual(settings.zone_dir, "/etc/bind/zones")
        self.assertIn("isc-dhcp-server.service", settings.service_units)

    def test_explicit_paths_honoured_on_rhel(self):
        custom = {"bind9": "/tmp/custom-named.conf"}
        settings = AgentSettings(distro_family="rhel", config_paths=custom, zone_dir="/tmp/zones")
        self.assertEqual(settings.config_paths, custom)
        self.assertEqual(settings.zone_dir, "/tmp/zones")

    def test_env_override_selects_family(self):
        with patch.dict(os.environ, {"DASHER_DISTRO_FAMILY": "rhel"}):
            self.assertEqual(AgentSettings().distro_family, "rhel")
        with patch.dict(os.environ, {"DASHER_DISTRO_FAMILY": "bogus"}):
            with self.assertRaises(ValueError):
                AgentSettings()

    def test_invalid_family_rejected(self):
        with self.assertRaises(ValueError):
            AgentSettings(distro_family="arch")


class DasherAdminInstallHintTest(unittest.TestCase):
    def _load_module(self):
        path = ROOT / "scripts" / "dasher_admin.py"
        spec = importlib.util.spec_from_file_location("dasher_admin_under_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_install_command_matches_distro(self):
        module = self._load_module()
        with tempfile.TemporaryDirectory() as tmp:
            rocky = Path(tmp) / "os-release"
            rocky.write_text(ROCKY_OS_RELEASE)
            with patch.object(module, "_OS_RELEASE", rocky):
                self.assertEqual(module._install_command("certbot"), "dnf install certbot")
            debian = Path(tmp) / "os-release-debian"
            debian.write_text(UBUNTU_OS_RELEASE)
            with patch.object(module, "_OS_RELEASE", debian):
                self.assertEqual(module._install_command("certbot"), "apt install certbot")


class RpmPackagingTest(unittest.TestCase):
    def test_spec_uses_rhel_package_names_and_tools(self):
        spec = (ROOT / "packaging" / "rpm" / "dasher-manager.spec").read_text()
        self.assertRegex(spec, r"(?m)^Requires:\s+iproute\s*$")
        self.assertRegex(spec, r"(?m)^Requires:\s+procps-ng\s*$")
        self.assertRegex(spec, r"(?m)^Requires:\s+shadow-utils\s*$")
        self.assertRegex(spec, r"(?m)^Requires:\s+wireguard-tools\s*$")
        self.assertRegex(spec, r"(?m)^Requires:\s+nftables\s*$")
        self.assertNotRegex(spec, r"(?m)^Requires:.*\biproute2\b")
        self.assertIn("useradd --system", spec)
        self.assertNotIn("adduser", spec)
        self.assertIn("python3.11", spec)
        self.assertIn("Recommends:     bind", spec)
        self.assertIn("Suggests:       dhcp-server", spec)
        self.assertIn("restorecon", spec)

    def test_spec_scriptlets_cover_lifecycle(self):
        spec = (ROOT / "packaging" / "rpm" / "dasher-manager.spec").read_text()
        for marker in ("%pre\n", "%post\n", "%preun", "%postun"):
            self.assertIn(marker, spec)
        self.assertIn("dasher-backup.timer", spec)
        self.assertIn("dasher-host-firewall.service", spec)
        self.assertIn("%config(noreplace) /etc/dasher-manager/config.yaml", spec)

    def test_agent_unit_allows_rhel_bind_paths(self):
        agent = (ROOT / "packaging" / "systemd" / "dasher-agent.service").read_text()
        paths = next(line for line in agent.splitlines() if line.startswith("ReadWritePaths="))
        self.assertIn("-/etc/named", paths)
        self.assertIn("-/var/named", paths)

    def test_build_defines_absolute_paths_for_relative_out(self):
        # Regression: `make rpm` passes a relative --out; rpmbuild chdirs
        # into BUILD before %prep, so relative _topdir/_sourcedir defines
        # break the build ("cd: /dist-rpm/rpmbuild/BUILD: No such file").
        from scripts import build_rpm

        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(build_rpm, "stage_rpm", lambda root: root), patch.object(
                    build_rpm.shutil, "which", return_value="/usr/bin/rpmbuild"
                ), patch.object(build_rpm.subprocess, "run") as run:
                    build_rpm.build(Path("dist-rpm"), Path("dist-rpm/tree"))
            finally:
                os.chdir(cwd)
        argv = run.call_args[0][0]
        defines = [argv[index + 1] for index, arg in enumerate(argv) if arg == "--define"]
        self.assertEqual(len(defines), 3)
        for define in defines:
            value = define.split(" ", 1)[1]
            self.assertTrue(Path(value).is_absolute(), define)

    def test_makefile_rpm_targets(self):
        makefile = (ROOT / "Makefile").read_text()
        self.assertIn("scripts/build_rpm.py", makefile)
        self.assertIn("rpm-verify:", makefile)

    def test_staged_rpm_tree_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = stage_rpm(Path(tmp) / "package")
            for path in (
                "usr/lib/systemd/system/dasher-backend.service",
                "usr/lib/systemd/system/dasher-agent.service",
                "usr/lib/systemd/system/dasher-backup.timer",
                "usr/lib/dasher-manager/backend/app/main.py",
                "usr/lib/dasher-manager/backend/requirements.txt",
                "usr/bin/dasher-admin",
                "etc/dasher-manager/config.yaml",
                "var/lib/dasher-manager/backups",
                "var/log/dasher-manager",
            ):
                self.assertTrue((root / path).exists(), f"missing staged path: {path}")
            self.assertFalse((root / "lib/systemd/system").exists())
            cli = root / "usr/bin/dasher-admin"
            self.assertTrue(
                cli.read_text().startswith("#!/usr/lib/dasher-manager/venv/bin/python"),
                "packaged dasher-admin must use the application venv interpreter",
            )


if __name__ == "__main__":
    unittest.main()
