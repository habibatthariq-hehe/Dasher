import os
import tempfile
import unittest
from pathlib import Path

DB_PATH = Path(tempfile.gettempdir()) / "dasher-unittest.db"
DB_PATH.unlink(missing_ok=True)
os.environ["DASHER_DB_PATH"] = str(DB_PATH)

from dataclasses import replace

from fastapi.testclient import TestClient

import backend.app.core.config as core_config
from backend.app.core.database import init_database, reset_engine
from backend.app.main import app


class BackendSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        DB_PATH.unlink(missing_ok=True)
        os.environ["DASHER_DB_PATH"] = str(DB_PATH)
        core_config.settings = replace(core_config.settings, db_path=str(DB_PATH))
        reset_engine()
        init_database()
        cls.client = TestClient(app)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_authentication_required(self):
        self.assertEqual(self.client.get("/api/v1/system/overview").status_code, 401)

    def test_bootstrap_login_and_csrf(self):
        status = self.client.get("/api/v1/auth/status").json()
        self.assertTrue(status["bootstrap_required"])

        response = self.client.post(
            "/api/v1/auth/bootstrap",
            json={"username": "admin", "password": "SmokePass123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("dasher_session=", response.headers.get("set-cookie", ""))

        self.assertEqual(self.client.get("/api/v1/auth/me").json()["username"], "admin")
        self.assertEqual(
            self.client.post("/api/v1/dhcp/subnets", json={"subnet": "10.0.0.0/24"}).status_code,
            403,
        )
        csrf = self.client.cookies.get("dasher_csrf")
        self.assertIsNotNone(csrf)
        response = self.client.patch(
            "/api/v1/settings",
            json={"key": "theme", "value": {"mode": "dark"}},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 200)

    def test_monitoring_after_auth(self):
        response = self.client.get("/api/v1/system/monitor/memory")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.json()["total_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
