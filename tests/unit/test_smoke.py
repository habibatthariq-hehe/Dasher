import os
import tempfile
import unittest
import uuid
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

    def test_uuid_type_roundtrip(self):
        from backend.app.core.sqltypes import Uuid

        identifier = uuid.uuid4()
        column = Uuid()
        stored = column.process_bind_param(identifier, None)
        self.assertEqual(stored, identifier.hex)
        self.assertEqual(column.process_result_value(stored, None), identifier)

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

    def test_metrics_and_audit_logs(self):
        metrics = self.client.get("/metrics")
        self.assertEqual(metrics.status_code, 200)
        self.assertIn("dasher_cpu_percent", metrics.text)

        logs = self.client.get("/api/v1/audit/logs?limit=1&offset=0")
        self.assertEqual(logs.status_code, 200)
        self.assertEqual(logs.json()["limit"], 1)
        self.assertLessEqual(len(logs.json()["logs"]), 1)

    def test_monitoring_after_auth(self):
        response = self.client.get("/api/v1/system/monitor/memory")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.json()["total_bytes"], 0)

    def test_update_record_uses_zone_query_param(self):
        from unittest.mock import patch

        import backend.app.api.v1.router as router

        with patch.object(router, "_agent_call", return_value={"candidate_id": "c"}) as mocked:
            response = self.client.put(
                "/api/v1/dns/records/www?zone=example.com",
                json={"name": "ignored", "record_type": "A", "value": "192.0.2.30", "ttl": 300},
                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")},
            )
        self.assertEqual(response.status_code, 200)
        parameters = mocked.call_args.args[1]
        self.assertEqual(parameters["zone"], "example.com")
        self.assertEqual(parameters["name"], "www")
        self.assertEqual(parameters["action"], "update")


if __name__ == "__main__":
    unittest.main()
