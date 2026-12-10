import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace as _replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts" / "dasher_admin.py"


class DasherAdminCliTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temporary.name) / "cli-test.db"
        self.env = {**os.environ, "DASHER_DB_PATH": str(self.db_path)}

    def tearDown(self):
        self.temporary.cleanup()

    def run_cli(self, *args, input_text=None):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=ROOT,
            env=self.env,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_create_list_and_duplicate(self):
        created = self.run_cli("create-user", "alice", "--role", "Operator", "--password", "Operator1234")
        self.assertEqual(created.returncode, 0, created.stderr)
        self.assertIn("alice", created.stdout)
        self.assertIn("Operator", created.stdout)

        listed = self.run_cli("list-users")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("alice\tOperator\ttrue", listed.stdout)

        duplicate = self.run_cli("create-user", "alice", "--role", "Viewer", "--password", "Operator1234")
        self.assertNotEqual(duplicate.returncode, 0)
        self.assertIn("already exists", duplicate.stderr)

    def test_interactive_password_prompt(self):
        created = self.run_cli(
            "create-user", "bob", "--role", "Viewer",
            input_text="Interactive123\nInteractive123\n",
        )
        self.assertEqual(created.returncode, 0, created.stderr)

    def test_password_mismatch_rejected(self):
        created = self.run_cli(
            "create-user", "carol",
            input_text="Interactive123\nDifferent1234\n",
        )
        self.assertNotEqual(created.returncode, 0)
        listed = self.run_cli("list-users")
        self.assertNotIn("carol", listed.stdout)

    def test_weak_password_and_unknown_user_rejected(self):
        weak = self.run_cli("create-user", "dave", "--password", "short1")
        self.assertNotEqual(weak.returncode, 0)
        self.assertIn("12 characters", weak.stderr)

        missing = self.run_cli("reset-password", "ghost", "--password", "Whatever1234")
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("not found", missing.stderr)

    def test_set_role(self):
        self.assertEqual(
            self.run_cli("create-user", "erin", "--password", "Operator1234").returncode, 0
        )
        changed = self.run_cli("set-role", "erin", "Administrator")
        self.assertEqual(changed.returncode, 0, changed.stderr)
        listed = self.run_cli("list-users")
        self.assertIn("erin\tAdministrator\ttrue", listed.stdout)

    def test_reset_password_revokes_sessions_and_new_password_logs_in(self):
        from fastapi.testclient import TestClient

        import backend.app.core.config as core_config
        from backend.app.core.database import init_database, reset_engine
        from backend.app.main import app

        created = self.run_cli("create-user", "frank", "--role", "Operator", "--password", "OldPass12345")
        self.assertEqual(created.returncode, 0, created.stderr)

        os.environ["DASHER_DB_PATH"] = str(self.db_path)
        core_config.settings = _replace(core_config.settings, db_path=str(self.db_path))
        reset_engine()
        init_database()
        client = TestClient(app)

        def login_with(password):
            headers = {}
            csrf = client.cookies.get("dasher_csrf")
            if csrf:
                headers["X-CSRF-Token"] = csrf
            return client.post("/api/v1/auth/login", json={"username": "frank", "password": password}, headers=headers)

        login = login_with("OldPass12345")
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(client.get("/api/v1/auth/me").status_code, 200)

        reset = self.run_cli("reset-password", "frank", "--password", "NewPass12345")
        self.assertEqual(reset.returncode, 0, reset.stderr)

        self.assertEqual(client.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(login_with("OldPass12345").status_code, 401)
        self.assertEqual(login_with("NewPass12345").status_code, 200)


class BindAddressCliTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.systemd_dir = Path(self.temporary.name) / "systemd"
        self.dropin = self.systemd_dir / "dasher-backend.service.d" / "bind.conf"
        self.env = {
            **os.environ,
            "DASHER_SYSTEMD_DIR": str(self.systemd_dir),
            "DASHER_DB_PATH": str(Path(self.temporary.name) / "bind-cli.db"),
        }

    def tearDown(self):
        self.temporary.cleanup()

    def run_cli(self, *args, env=None):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=ROOT,
            env=env or self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_show_default_then_set_then_reset(self):
        show = self.run_cli("bind-address")
        self.assertEqual(show.returncode, 0, show.stderr)
        self.assertIn("0.0.0.0", show.stdout)

        bad = self.run_cli("bind-address", "set", "not-an-ip", "--no-restart")
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse(self.dropin.exists())

        set_result = self.run_cli("bind-address", "set", "127.0.0.1", "--no-restart")
        self.assertEqual(set_result.returncode, 0, set_result.stderr)
        self.assertEqual(self.dropin.read_text(), "[Service]\nEnvironment=DASHER_BIND_HOST=127.0.0.1\n")

        shown = self.run_cli("bind-address", "show")
        self.assertIn("127.0.0.1", shown.stdout)

        reset = self.run_cli("bind-address", "reset", "--no-restart")
        self.assertEqual(reset.returncode, 0, reset.stderr)
        self.assertFalse(self.dropin.exists())

    def test_set_with_restart_invokes_systemctl(self):
        fake_bin = Path(self.temporary.name) / "bin"
        fake_bin.mkdir()
        log = Path(self.temporary.name) / "systemctl.log"
        script = fake_bin / "systemctl"
        script.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
        script.chmod(0o755)
        env = {**self.env, "PATH": f"{fake_bin}:{os.environ['PATH']}"}
        result = self.run_cli("bind-address", "set", "127.0.0.1", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = log.read_text()
        self.assertIn("daemon-reload", calls)
        self.assertIn("restart dasher-backend.service", calls)


    def test_set_nonlocal_rejected_and_local_set_audited(self):
        import sqlite3

        rejected = self.run_cli("bind-address", "set", "203.0.113.9", "--no-restart")
        self.assertNotEqual(rejected.returncode, 0)
        self.assertFalse(self.dropin.exists())

        accepted = self.run_cli("bind-address", "set", "127.0.0.1", "--no-restart")
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        db_path = Path(self.temporary.name) / "bind-cli.db"
        conn = sqlite3.connect(db_path)
        try:
            rows = conn.execute("SELECT action, resource, result FROM audit_logs WHERE action = 'system.bind.cli_set'").fetchall()
        finally:
            conn.close()
        self.assertEqual(rows, [("system.bind.cli_set", "127.0.0.1", "success")])


class BackupCliTest(unittest.TestCase):
    def setUp(self):
        import sqlite3

        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "Dasher.db"
        self.wg_dir = self.root / "wireguard"
        self.wg_dir.mkdir()
        self.systemd_dir = self.root / "systemd"
        self.sysctl_conf = self.root / "sysctl.conf"
        conn = sqlite3.connect(self.db_path)
        conn.execute("CREATE TABLE marker (value TEXT)")
        conn.execute("INSERT INTO marker VALUES ('keep-me')")
        conn.execute("CREATE TABLE users (id TEXT PRIMARY KEY, username TEXT)")
        conn.commit()
        conn.close()
        (self.wg_dir / "wg0.conf").write_text("[Interface]\nPrivateKey = SECRETKEY\nListenPort = 51820\n")
        (self.wg_dir / "wg0.dasher.json").write_text('{"routing_enabled": true}\n')
        self.dropin = self.systemd_dir / "dasher-backend.service.d" / "bind.conf"
        self.dropin.parent.mkdir(parents=True)
        self.dropin.write_text("[Service]\nEnvironment=DASHER_BIND_HOST=127.0.0.1\n")
        self.sysctl_conf.write_text("net.ipv4.ip_forward = 1\n")
        self.env = {
            **os.environ,
            "DASHER_DB_PATH": str(self.db_path),
            "DASHER_WIREGUARD_DIR": str(self.wg_dir),
            "DASHER_SYSTEMD_DIR": str(self.systemd_dir),
            "DASHER_SYSCTL_CONF": str(self.sysctl_conf),
        }
        self.archive = self.root / "backup.tar.gz"

    def tearDown(self):
        self.temporary.cleanup()

    def run_cli(self, *args, input_text=None):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=ROOT, env=self.env, input=input_text,
            capture_output=True, text=True, timeout=60,
        )

    def test_backup_then_restore_roundtrip(self):
        import tarfile

        result = self.run_cli("backup", str(self.archive))
        self.assertEqual(result.returncode, 0, result.stderr)
        with tarfile.open(self.archive) as tf:
            names = tf.getnames()
        self.assertIn("manifest.json", names)
        self.assertIn("Dasher.db", names)
        self.assertIn("wireguard/wg0.conf", names)
        self.assertIn("systemd/dasher-backend.service.d/bind.conf", names)

        (self.wg_dir / "wg0.conf").unlink()
        self.dropin.write_text("changed")
        self.sysctl_conf.unlink()

        restored = self.run_cli("restore", str(self.archive), "--yes", "--no-restart")
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertIn("SECRETKEY", (self.wg_dir / "wg0.conf").read_text())
        self.assertEqual(self.dropin.read_text(), "[Service]\nEnvironment=DASHER_BIND_HOST=127.0.0.1\n")
        self.assertEqual(self.sysctl_conf.read_text(), "net.ipv4.ip_forward = 1\n")

        import sqlite3

        conn = sqlite3.connect(self.db_path)
        try:
            rows = conn.execute("SELECT value FROM marker").fetchall()
        finally:
            conn.close()
        self.assertEqual(rows, [("keep-me",)])

    def test_restore_rejects_traversal_without_touching_files(self):
        import tarfile

        evil = self.root / "evil.tar.gz"
        payload = self.root / "payload.txt"
        payload.write_text("evil")
        with tarfile.open(evil, "w:gz") as tf:
            tf.add(payload, arcname="../evil.txt")
            tf.add(self.wg_dir / "wg0.conf", arcname="wireguard/wg0.conf")
        before = (self.wg_dir / "wg0.conf").read_text()
        result = self.run_cli("restore", str(evil), "--yes", "--no-restart")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root.parent / "evil.txt").exists())
        self.assertEqual((self.wg_dir / "wg0.conf").read_text(), before)

    def test_backup_archive_is_private(self):
        result = self.run_cli("backup", str(self.archive))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.archive.stat().st_mode & 0o777, 0o600)

    def test_restore_corrupt_db_rejected_and_live_db_intact(self):
        import sqlite3
        import tarfile

        corrupt = self.root / "corrupt.tar.gz"
        payload = self.root / "notadb.txt"
        payload.write_text("this is not a database")
        with tarfile.open(corrupt, "w:gz") as tf:
            tf.add(payload, arcname="Dasher.db")
        result = self.run_cli("restore", str(corrupt), "--yes", "--no-restart")
        self.assertNotEqual(result.returncode, 0)
        conn = sqlite3.connect(self.db_path)
        try:
            rows = conn.execute("SELECT value FROM marker").fetchall()
        finally:
            conn.close()
        self.assertEqual(rows, [("keep-me",)])

    def test_backup_includes_firewall_and_retained_and_restore_normalizes_modes(self):
        import tarfile

        fw_dir = Path(self.temporary.name) / "dasher-manager"
        fw_dir.mkdir(exist_ok=True)
        fw_file = fw_dir / "host-firewall.nft"
        fw_file.write_text("table inet dasher_host {}\n")
        retained = Path(self.temporary.name) / "agent-backups" / "wireguard"
        retained.mkdir(parents=True)
        (retained / "20260101-wg0-deadbeef.bak").write_text("[Interface]\nPrivateKey = X\n")
        (retained / "20260101-wg0-deadbeef.json").write_text('{"id": "20260101-wg0-deadbeef"}')
        self.env["DASHER_HOST_FIREWALL_NFT"] = str(fw_file)
        self.env["DASHER_AGENT_BACKUPS"] = str(Path(self.temporary.name) / "agent-backups")

        result = self.run_cli("backup", str(self.archive))
        self.assertEqual(result.returncode, 0, result.stderr)
        with tarfile.open(self.archive) as tf:
            names = tf.getnames()
        self.assertIn("dasher-manager/host-firewall.nft", names)
        self.assertIn("rollback-backups/20260101-wg0-deadbeef.bak", names)

        # Craft mode-0666 wg config and restore it: live file must end up 0600.
        crafted = self.root / "crafted.tar.gz"
        payload = self.root / "wg0.conf"
        payload.write_text("[Interface]\nPrivateKey = SECRET\n")
        info = tarfile.TarInfo("wireguard/wg0.conf")
        info.size = payload.stat().st_size
        info.mode = 0o666
        db_bytes = self.db_path.read_bytes()
        db_info = tarfile.TarInfo("Dasher.db")
        db_info.size = len(db_bytes)
        db_info.mode = 0o644
        manifest = self.root / "manifest.json"
        manifest.write_text('{"entries": []}')
        man_info = tarfile.TarInfo("manifest.json")
        man_info.size = manifest.stat().st_size
        man_info.mode = 0o644
        with tarfile.open(crafted, "w:gz") as tf:
            tf.addfile(db_info, __import__("io").BytesIO(db_bytes))
            tf.addfile(info, payload.open("rb"))
            tf.addfile(man_info, manifest.open("rb"))
        restored = self.run_cli("restore", str(crafted), "--yes", "--no-restart")
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertEqual((self.wg_dir / "wg0.conf").stat().st_mode & 0o777, 0o600)

    def test_restore_prompt_abort(self):
        self.assertEqual(self.run_cli("backup", str(self.archive)).returncode, 0)
        (self.wg_dir / "wg0.conf").write_text("changed")
        result = self.run_cli("restore", str(self.archive), "--no-restart", input_text="n\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.wg_dir / "wg0.conf").read_text(), "changed")


if __name__ == "__main__":
    unittest.main()
