import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

DB_PATH = Path(tempfile.gettempdir()) / "dasher-servers-test.db"
DB_PATH.unlink(missing_ok=True)
os.environ["DASHER_DB_PATH"] = str(DB_PATH)

from fastapi.testclient import TestClient

import backend.app.core.config as core_config
from backend.app.core.database import SessionLocal, init_database, reset_engine
from backend.app.main import app
from backend.app.models import Server
from backend.app.security import create_user


class ServersApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        DB_PATH.unlink(missing_ok=True)
        os.environ["DASHER_DB_PATH"] = str(DB_PATH)
        core_config.settings = replace(core_config.settings, db_path=str(DB_PATH))
        reset_engine()
        init_database()
        db = SessionLocal()
        try:
            create_user(db, "server-admin", "ServerPass123", "Administrator")
            create_user(db, "server-viewer", "ServerPass123", "Viewer")
            db.add(Server(name="This server", host="localhost", enabled=True, is_local=True))
            db.commit()
        finally:
            db.close()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        reset_engine()

    def login(self, username: str) -> None:
        self.client.cookies.clear()
        response = self.client.post("/api/v1/auth/login", json={"username": username, "password": "ServerPass123"})
        self.assertEqual(response.status_code, 200, response.text)

    def csrf(self) -> dict:
        token = self.client.cookies.get("dasher_csrf")
        return {"X-CSRF-Token": token} if token else {}

    def test_local_server_row_exists(self):
        self.login("server-admin")
        response = self.client.get("/api/v1/servers")
        self.assertEqual(response.status_code, 200, response.text)
        servers = response.json()["servers"]
        local = [server for server in servers if server["is_local"]]
        self.assertEqual(len(local), 1)
        self.assertEqual(local[0]["name"], "This server")

    def test_create_update_delete_roundtrip(self):
        self.login("server-admin")
        created = self.client.post(
            "/api/v1/servers",
            json={"name": "edge-1", "host": "192.168.122.52", "ssh_user": "dasher"},
            headers=self.csrf(),
        )
        self.assertEqual(created.status_code, 201, created.text)
        server_id = created.json()["id"]
        self.assertFalse(created.json()["is_local"])

        duplicate = self.client.post(
            "/api/v1/servers",
            json={"name": "edge-1", "host": "192.168.122.53"},
            headers=self.csrf(),
        )
        self.assertEqual(duplicate.status_code, 409)

        updated = self.client.put(
            f"/api/v1/servers/{server_id}",
            json={"ssh_port": 2222, "enabled": False},
            headers=self.csrf(),
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["ssh_port"], 2222)
        self.assertFalse(updated.json()["enabled"])

        deleted = self.client.delete(f"/api/v1/servers/{server_id}", headers=self.csrf())
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(self.client.get(f"/api/v1/servers/{server_id}").status_code, 404)

    def test_local_server_cannot_be_deleted(self):
        self.login("server-admin")
        servers = self.client.get("/api/v1/servers").json()["servers"]
        local = next(server for server in servers if server["is_local"])
        response = self.client.delete(f"/api/v1/servers/{local['id']}", headers=self.csrf())
        self.assertEqual(response.status_code, 400)

    def test_validation_rejects_bad_input(self):
        self.login("server-admin")
        for payload in (
            {"name": "bad name!", "host": "10.0.0.1"},
            {"name": "ok-name", "host": "not a host"},
            {"name": "ok-name", "host": "10.0.0.1", "ssh_port": 0},
            {"name": "ok-name", "host": "10.0.0.1", "ssh_user": "Bad User"},
            {"name": "ok-name", "host": "10.0.0.1", "agent_socket": "relative/sock"},
            {"name": "ok-name", "host": "10.0.0.1", "agent_socket": "/run/x\nsocat"},
            {"name": "ok-name", "host": "10.0.0.1", "agent_socket": "/run/my socket"},
        ):
            response = self.client.post("/api/v1/servers", json=payload, headers=self.csrf())
            self.assertEqual(response.status_code, 422, payload)

    def test_update_cannot_bypass_validation(self):
        self.login("server-admin")
        created = self.client.post(
            "/api/v1/servers", json={"name": "validate-me", "host": "10.0.0.5"}, headers=self.csrf()
        )
        server_id = created.json()["id"]
        for payload in (
            {"host": "bad host!"},
            {"ssh_user": "-oProxyCommand=id"},
            {"ssh_port": 70000},
            {"agent_socket": "/run/x\nsocat"},
            {"name": "bad name!"},
        ):
            response = self.client.put(f"/api/v1/servers/{server_id}", json=payload, headers=self.csrf())
            self.assertEqual(response.status_code, 422, payload)

    def test_remote_named_localhost_still_routes_remotely(self):
        from unittest.mock import patch

        import backend.app.api.v1.router as router_module
        from backend.app.services.remote_agent import RemoteTarget

        self.login("server-admin")
        created = self.client.post(
            "/api/v1/servers", json={"name": "tunnel-host", "host": "localhost"}, headers=self.csrf()
        )
        server_id = created.json()["id"]
        seen = {}

        def fake_call_agent(operation, parameters=None, timeout=5.0, target=None):
            seen["target"] = target
            return {"suggested_pool": "10.60.0.10-10.60.0.50"}

        with patch.object(router_module, "call_agent", side_effect=fake_call_agent):
            response = self.client.post(
                "/api/v1/dhcp/subnets",
                json={"subnet": "10.60.0.0/24", "family": 4},
                headers={**self.csrf(), "X-Dasher-Server": server_id},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsInstance(seen["target"], RemoteTarget)
        self.assertEqual(seen["target"].host, "localhost")

    def test_viewer_cannot_manage_servers(self):
        self.login("server-viewer")
        self.assertEqual(self.client.get("/api/v1/servers").status_code, 403)
        response = self.client.post(
            "/api/v1/servers", json={"name": "x1", "host": "10.0.0.2"}, headers=self.csrf()
        )
        self.assertEqual(response.status_code, 403)

    def test_mutations_require_csrf(self):
        self.login("server-admin")
        response = self.client.post("/api/v1/servers", json={"name": "x2", "host": "10.0.0.3"})
        self.assertEqual(response.status_code, 403)

    def test_agent_calls_route_to_selected_server_and_audit_it(self):
        from unittest.mock import patch

        import backend.app.api.v1.router as router_module

        self.login("server-admin")
        created = self.client.post(
            "/api/v1/servers",
            json={"name": "remote-1", "host": "192.168.122.52"},
            headers=self.csrf(),
        )
        self.assertEqual(created.status_code, 201, created.text)
        server_id = created.json()["id"]
        seen = {}

        def fake_call_agent(operation, parameters=None, timeout=5.0, target=None):
            seen["operation"] = operation
            seen["target"] = target
            return {"suggested_pool": "10.20.0.10-10.20.0.100"}

        with patch.object(router_module, "call_agent", side_effect=fake_call_agent):
            response = self.client.post(
                "/api/v1/dhcp/subnets",
                json={"subnet": "10.20.0.0/24", "family": 4},
                headers={**self.csrf(), "X-Dasher-Server": server_id},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNotNone(seen["target"])
        self.assertEqual(seen["target"].host, "192.168.122.52")

        db = SessionLocal()
        try:
            from backend.app.models import AuditLog

            entry = (
                db.query(AuditLog)
                .filter(AuditLog.resource.like("server:remote-1/%"))
                .order_by(AuditLog.created_at.desc())
                .first()
            )
            self.assertIsNotNone(entry)
        finally:
            db.close()

    def test_repeated_failures_open_the_circuit(self):
        from unittest.mock import patch

        import backend.app.api.v1.router as router_module
        from backend.app.services import circuit_breaker
        from backend.app.services.agent_client import AgentError

        circuit_breaker.reset_all()
        self.login("server-admin")
        created = self.client.post(
            "/api/v1/servers", json={"name": "flaky", "host": "192.168.122.99"}, headers=self.csrf()
        )
        server_id = created.json()["id"]
        headers = {**self.csrf(), "X-Dasher-Server": server_id}
        payload = {"subnet": "10.40.0.0/24", "family": 4}
        with patch.object(
            router_module, "call_agent", side_effect=AgentError("agent_unavailable", "Dasher agent did not respond in time")
        ) as agent_call:
            for _ in range(circuit_breaker.OPEN_AFTER_FAILURES):
                response = self.client.post("/api/v1/dhcp/subnets", json=payload, headers=headers)
                self.assertEqual(response.status_code, 502, response.text)
            calls_before = agent_call.call_count
            blocked = self.client.post("/api/v1/dhcp/subnets", json=payload, headers=headers)
        self.assertEqual(blocked.status_code, 503, blocked.text)
        self.assertIn("temporarily unreachable", blocked.json()["detail"])
        self.assertEqual(agent_call.call_count, calls_before, "open circuit must not reach the agent")
        circuit_breaker.reset_all()

    def test_unknown_or_disabled_server_rejected(self):
        from unittest.mock import patch

        import backend.app.api.v1.router as router_module

        self.login("server-admin")
        created = self.client.post(
            "/api/v1/servers", json={"name": "remote-2", "host": "192.168.122.11"}, headers=self.csrf()
        )
        server_id = created.json()["id"]
        with patch.object(router_module, "call_agent", return_value={"suggested_pool": "x"}):
            unknown = self.client.post(
                "/api/v1/dhcp/subnets",
                json={"subnet": "10.30.0.0/24", "family": 4},
                headers={**self.csrf(), "X-Dasher-Server": "no-such-server"},
            )
        self.assertEqual(unknown.status_code, 404, unknown.text)
        self.client.put(f"/api/v1/servers/{server_id}", json={"enabled": False}, headers=self.csrf())
        with patch.object(router_module, "call_agent", return_value={"suggested_pool": "x"}):
            disabled = self.client.post(
                "/api/v1/dhcp/subnets",
                json={"subnet": "10.30.0.0/24", "family": 4},
                headers={**self.csrf(), "X-Dasher-Server": server_id},
            )
        self.assertEqual(disabled.status_code, 403, disabled.text)


if __name__ == "__main__":
    unittest.main()
