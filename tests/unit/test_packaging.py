import tempfile
import unittest
from pathlib import Path

from scripts.build_deb import ROOT, stage


class PackagingTest(unittest.TestCase):
    def test_debian_metadata_present(self):
        debian = ROOT / "packaging" / "debian"
        for name in ("control", "rules", "changelog", "conffiles", "dasher-manager.install",
                     "dasher-manager.postinst", "dasher-manager.prerm", "dasher-manager.postrm"):
            self.assertTrue((debian / name).is_file(), f"missing {name}")
        control = (debian / "control").read_text()
        self.assertIn("Package: dasher-manager", control)
        self.assertIn("python3-venv", control)
        for dep in ("procps", "iproute2", "nftables", "wireguard-tools"):
            self.assertIn(dep, control)

    def test_ubuntu_lts_support_documented(self):
        changelog = (ROOT / "packaging" / "debian" / "changelog").read_text()
        self.assertIn("Ubuntu Server LTS", changelog)
        readme = (ROOT / "README.md").read_text()
        self.assertIn("Ubuntu Server", readme)
        guide = (ROOT / "docs" / "RUNNING_ON_DEBIAN.md").read_text()
        self.assertIn("Ubuntu Server 22.04", guide)
        self.assertIn("Ubuntu Server 24.04", guide)
        self.assertIn("Ubuntu Server 26.04", guide)

    def test_postinst_enables_backup_timer(self):
        postinst = (ROOT / "packaging" / "debian" / "dasher-manager.postinst").read_text()
        self.assertIn("dasher-backup.timer", postinst)

    def test_maintainer_scripts_lifecycle(self):
        debian = ROOT / "packaging" / "debian"
        postinst = (debian / "dasher-manager.postinst").read_text()
        prerm = (debian / "dasher-manager.prerm").read_text()
        postrm = (debian / "dasher-manager.postrm").read_text()
        self.assertIn("adduser --system", postinst)
        self.assertIn("$venv_dir/bin/python -m alembic upgrade head", postinst)
        self.assertIn("DASHER_DB_PATH=", postinst)
        self.assertIn("systemctl stop", prerm)
        self.assertIn("purge", postrm)
        self.assertIn("# preserve /var/lib/dasher-manager", postrm)
        self.assertIn("DASHER_PURGE_DATA", postrm)

    def test_remove_preserves_data_and_purge_is_explicit(self):
        postrm = (ROOT / "packaging" / "debian" / "dasher-manager.postrm").read_text()
        purge_body = postrm.split("purge)", 1)[1].split(";;", 1)[0]
        remove_body = postrm.split("remove|upgrade|failed-upgrade|abort-install|abort-upgrade|disappear)", 1)[1].split(";;", 1)[0]
        self.assertIn("rm -rf /etc/dasher-manager", purge_body)
        self.assertIn("rm -rf /var/lib/dasher-manager", purge_body)
        self.assertIn("DASHER_PURGE_DATA", purge_body)
        self.assertEqual(remove_body.strip(), "")

    def test_systemd_units_present(self):
        units = ROOT / "packaging" / "systemd"
        backend = (units / "dasher-backend.service").read_text()
        agent = (units / "dasher-agent.service").read_text()
        self.assertIn("User=dasher", backend)
        self.assertIn("User=root", agent)
        self.assertIn("ProtectSystem=strict", agent)
        self.assertIn("Environment=DASHER_AGENT_SOCKET", agent)
        self.assertIn("/usr/lib/dasher-manager/venv/bin/python", backend)
        self.assertIn("/usr/lib/dasher-manager/venv/bin/python", agent)

    def test_optional_readwrite_paths_tolerate_missing_dirs(self):
        agent = (ROOT / "packaging" / "systemd" / "dasher-agent.service").read_text()
        paths = next(line for line in agent.splitlines() if line.startswith("ReadWritePaths="))
        for directory in ("/etc/kea", "/etc/dhcp", "/etc/bind", "/run/dasher-manager"):
            self.assertIn(f"-{directory}", paths)

    def test_agent_unit_allows_datapath_writes(self):
        # The agent must write sysctls to apply forwarding at runtime; kernel
        # tunables protection would make /proc/sys read-only in its namespace.
        agent = (ROOT / "packaging" / "systemd" / "dasher-agent.service").read_text()
        self.assertNotIn("ProtectKernelTunables=true", agent)
        self.assertIn("-/etc/sysctl.d", agent)
        self.assertIn("-/etc/systemd/system", agent)
        self.assertIn("Environment=DASHER_BIND_PORT=8000", agent)
        read_write = next(line for line in agent.splitlines() if line.startswith("ReadWritePaths="))
        self.assertIn("-/etc/dasher-manager", read_write)
        # The agent health-checks the backend over TCP after a bind restart.
        self.assertIn("AF_INET AF_INET6", agent)

    def test_agent_runtime_directory_recreated_on_boot(self):
        # /run is tmpfs: postinst-created /run/dasher-manager vanishes on reboot,
        # which made namespace setup fail with 226/NAMESPACE. RuntimeDirectory
        # lets systemd recreate it at every start.
        agent = (ROOT / "packaging" / "systemd" / "dasher-agent.service").read_text()
        self.assertIn("RuntimeDirectory=dasher-manager", agent)

    def test_host_firewall_boot_unit_present(self):
        unit = (ROOT / "packaging" / "systemd" / "dasher-host-firewall.service").read_text()
        self.assertIn("nft -f /etc/dasher-manager/host-firewall.nft", unit)
        postinst = (ROOT / "packaging" / "debian" / "dasher-manager.postinst").read_text()
        self.assertIn("dasher-host-firewall.service", postinst)

    def test_watchdog_service_module_path(self):
        svc = (ROOT / "packaging" / "systemd" / "dasher-watchdog.service").read_text()
        self.assertIn("-m backend.app.agent.operations.watchdog", svc)

    def test_backup_timer_present_and_wired_to_cli(self):
        units = ROOT / "packaging" / "systemd"
        svc = (units / "dasher-backup.service").read_text()
        timer = (units / "dasher-backup.timer").read_text()
        self.assertIn("/usr/bin/dasher-admin backup", svc)
        self.assertIn("--keep 7", svc)
        self.assertIn("EnvironmentFile=-/etc/dasher-manager/backup.env", svc)
        self.assertIn("Unit=dasher-backup.service", timer)
        self.assertIn("Persistent=true", timer)

    def test_proxy_examples_present(self):
        nginx = (ROOT / "packaging" / "proxy" / "nginx-dasher.conf").read_text()
        self.assertIn("proxy_pass http://127.0.0.1:8000;", nginx)
        self.assertIn("proxy_set_header X-Forwarded-Proto $scheme;", nginx)
        self.assertIn("proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;", nginx)
        caddy = (ROOT / "packaging" / "proxy" / "Caddyfile").read_text()
        self.assertIn("reverse_proxy 127.0.0.1:8000", caddy)

    def test_staged_tree_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = stage(Path(tmp) / "package")
            for path in (
                "DEBIAN/control", "DEBIAN/postinst", "DEBIAN/prerm", "DEBIAN/postrm",
                "usr/lib/dasher-manager/backend/app/main.py",
                "usr/lib/dasher-manager/backend/alembic.ini",
                "usr/lib/dasher-manager/backend/migrations/versions/0001_initial.py",
                "lib/systemd/system/dasher-backend.service",
                "lib/systemd/system/dasher-agent.service",
                "lib/systemd/system/dasher-watchdog.service",
                "lib/systemd/system/dasher-watchdog.timer",
                "lib/systemd/system/dasher-backup.service",
                "lib/systemd/system/dasher-backup.timer",
                "usr/bin/dasher-admin",
                "etc/dasher-manager/config.yaml",
                "var/lib/dasher-manager/backups",
                "var/lib/dasher-manager/operations",
                "var/log/dasher-manager",
                "run/dasher-manager",
            ):
                self.assertTrue((root / path).exists(), f"missing staged path: {path}")
            cli = root / "usr/bin/dasher-admin"
            self.assertTrue(cli.stat().st_mode & 0o111, "dasher-admin must be executable")
            self.assertTrue(
                cli.read_text().startswith("#!/usr/lib/dasher-manager/venv/bin/python"),
                "packaged dasher-admin must use the application venv interpreter",
            )

    def test_conffile_declared(self):
        debian = ROOT / "packaging" / "debian"
        self.assertIn("/etc/dasher-manager/config.yaml", (debian / "conffiles").read_text())


if __name__ == "__main__":
    unittest.main()

class BindAddressTest(unittest.TestCase):
    def test_backend_not_only_localhost(self):
        svc = (ROOT / "packaging" / "systemd" / "dasher-backend.service").read_text()
        self.assertNotIn("--host 127.0.0.1", svc)
        self.assertIn("DASHER_BIND_HOST", svc)
        self.assertNotIn("DASHER_BIND_HOST=127.0.0.1", svc)

class SystemdExecStartTest(unittest.TestCase):
    def test_systemd_no_shell_default_expansion(self):
        svc = (ROOT / "packaging" / "systemd" / "dasher-backend.service").read_text()
        # systemd does NOT support shell `${VAR:-default}` in ExecStart
        self.assertNotIn("${DASHER_BIND_HOST:-", svc)
        self.assertNotIn("${DASHER_BIND_PORT:-", svc)
        self.assertIn("--host ${DASHER_BIND_HOST}", svc)
        self.assertIn("--port ${DASHER_BIND_PORT}", svc)
        self.assertIn("Environment=DASHER_BIND_HOST=0.0.0.0", svc)
        self.assertIn("Environment=DASHER_BIND_PORT=8000", svc)
