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


if __name__ == "__main__":
    unittest.main()
