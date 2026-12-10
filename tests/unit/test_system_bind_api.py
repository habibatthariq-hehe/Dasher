import os
import tempfile
import unittest
from dataclasses import replace as _replace
from pathlib import Path
from unittest.mock import patch as _patch

from fastapi.testclient import TestClient

import backend.app.api.v1.router as router_module
import backend.app.core.config as core_config
from backend.app.core.database import init_database, reset_engine
from backend.app.main import app
from backend.app.services.agent_client import AgentError

BIND_DB = Path(tempfile.gettempdir()) / "dasher-system-bind-test.db"


class SystemBindApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        BIND_DB.unlink(missing_ok=True)
        os.environ["DASHER_DB_PATH"] = str(BIND_DB)
        os.environ.pop("DASHER_BIND_HOST", None)
        os.environ.pop("DASHER_BIND_PORT", None)
        core_config.settings = _replace(core_config.settings, db_path=str(BIND_DB))
        reset_engine()
        init_database()
        cls.client = TestClient(app)
        r = cls.client.post("/api/v1/auth/bootstrap", json={"username": "admin", "password": "AdminPass1234"})
        assert r.status_code == 200, r.text
        csrf = cls.client.cookies.get("dasher_csrf")
        for username, role in (("opbind", "Operator"), ("viewbind", "Viewer")):
            r = cls.client.post(
                f"/api/v1/auth/users?role={role}",
                json={"username": username, "password": "Operator1234"},
                headers={"X-CSRF-Token": csrf},
            )
            assert r.status_code == 201, r.text

    def _login(self, username, password="Operator1234"):
        client = TestClient(app)
        r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        return client

    def test_get_bind_shape_and_roles(self):
        r = self.client.get("/api/v1/system/bind")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["host"], "0.0.0.0")
        self.assertEqual(body["port"], 8000)
        self.assertIsInstance(body["addresses"], list)
        if body["addresses"]:
            self.assertIn("name", body["addresses"][0])

        operator = self._login("opbind")
        self.assertEqual(operator.get("/api/v1/system/bind").status_code, 200)
        viewer = self._login("viewbind")
        self.assertEqual(viewer.get("/api/v1/system/bind").status_code, 403)

    def test_put_bind_calls_agent_and_operator_forbidden(self):
        with _patch.object(router_module, "call_agent", return_value={"host": "127.0.0.1", "port": 8000, "restarting": True}) as m:
            r = self.client.put("/api/v1/system/bind", json={"host": "127.0.0.1"},
                                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["restarting"])
        self.assertEqual(m.call_args.args[0], "system.bind.set")
        self.assertEqual(m.call_args.args[1], {"host": "127.0.0.1"})

        operator = self._login("opbind")
        with _patch.object(router_module, "call_agent", return_value={"restarting": True}):
            r = operator.put("/api/v1/system/bind", json={"host": "127.0.0.1"},
                             headers={"X-CSRF-Token": operator.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 403)

    def test_put_bind_invalid_literal_and_agent_rejection(self):
        with _patch.object(router_module, "call_agent", return_value={"restarting": True}) as m:
            r = self.client.put("/api/v1/system/bind", json={"host": "127.0.0.1; rm -rf /"},
                                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 422)
        m.assert_not_called()

        with _patch.object(router_module, "call_agent", side_effect=AgentError("invalid_parameters", "not local")):
            r = self.client.put("/api/v1/system/bind", json={"host": "198.51.100.5"},
                                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 422, r.text)


    def test_put_bind_timeout_maps_502_and_success_audits_scheduled(self):
        from backend.app.core.database import SessionLocal
        from backend.app.models import AuditLog

        with _patch.object(router_module, "call_agent", side_effect=TimeoutError("timed out")):
            r = self.client.put("/api/v1/system/bind", json={"host": "127.0.0.1"},
                                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 502, r.text)

        with _patch.object(router_module, "call_agent", return_value={"host": "127.0.0.1", "port": 8000, "restarting": True}):
            r = self.client.put("/api/v1/system/bind", json={"host": "127.0.0.1"},
                                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 200, r.text)
        db = SessionLocal()
        try:
            rows = db.query(AuditLog).filter(AuditLog.action == "system.bind.update").order_by(AuditLog.created_at.desc()).all()
            self.assertTrue(rows)
            self.assertEqual(rows[0].result, "scheduled")
        finally:
            db.close()

    def test_put_bind_conflict_maps_409(self):
        with _patch.object(router_module, "call_agent", side_effect=AgentError("conflict", "change in progress")):
            r = self.client.put("/api/v1/system/bind", json={"host": "127.0.0.1"},
                                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 409, r.text)


    def test_firewall_get_and_put(self):
        rules = [{"direction": "input", "action": "drop", "protocol": "tcp", "port": 23, "source": None}]
        with _patch.object(router_module, "call_agent", return_value={"rules": rules, "path": "/x/host-firewall.nft"}) as m:
            r = self.client.get("/api/v1/system/firewall")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(m.call_args.args[0], "system.firewall.list")

        with _patch.object(router_module, "call_agent", return_value={"rules": rules, "applied": True}) as m:
            r = self.client.put("/api/v1/system/firewall", json={"rules": rules},
                                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(m.call_args.args[0], "system.firewall.set")
        self.assertEqual(m.call_args.args[1], {"rules": rules})

        operator = self._login("opbind")
        with _patch.object(router_module, "call_agent", return_value={"applied": True}):
            r = operator.put("/api/v1/system/firewall", json={"rules": rules},
                             headers={"X-CSRF-Token": operator.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 403)

        r = self.client.put("/api/v1/system/firewall", json={"rules": [
            {"direction": "input", "action": "accept", "protocol": "tcp", "port": None, "source": None},
        ]}, headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")})
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
