import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

DB_PATH = Path(tempfile.gettempdir()) / "dasher-unittest.db"
DB_PATH.unlink(missing_ok=True)
os.environ["DASHER_DB_PATH"] = str(DB_PATH)

from dataclasses import replace

from fastapi.testclient import TestClient

import backend.app.core.config as core_config
import backend.app.main as main_module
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
        original = main_module.settings
        try:
            main_module.settings = replace(original, bind_host="127.0.0.1")
            with patch.dict(os.environ, {}):
                os.environ.pop("DASHER_METRICS_TOKEN", None)
                os.environ.pop("DASHER_ENABLE_METRICS", None)
                metrics = self.client.get("/metrics")
        finally:
            main_module.settings = original
        self.assertEqual(metrics.status_code, 200)
        self.assertIn("dasher_cpu_percent", metrics.text)

        logs = self.client.get("/api/v1/audit/logs?limit=1&offset=0")
        self.assertEqual(logs.status_code, 200)
        self.assertEqual(logs.json()["limit"], 1)
        self.assertLessEqual(len(logs.json()["logs"]), 1)

    def test_metrics_token_gate(self):
        previous = os.environ.get("DASHER_METRICS_TOKEN")
        os.environ["DASHER_METRICS_TOKEN"] = "s3cret-metrics-token"
        try:
            self.assertEqual(self.client.get("/metrics").status_code, 401)
            self.assertEqual(
                self.client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code, 401
            )
            # Non-ASCII must be rejected cleanly, not crash compare_digest.
            # The HTTP client itself refuses non-ASCII header text, so check the
            # byte comparison the gate uses directly.
            import secrets

            odd = "passwörd-日本語"
            self.assertFalse(secrets.compare_digest(odd.encode(), "s3cret-metrics-token".encode()))
            allowed = self.client.get("/metrics", headers={"Authorization": "Bearer s3cret-metrics-token"})
            self.assertEqual(allowed.status_code, 200)
            self.assertIn("dasher_cpu_percent", allowed.text)
        finally:
            if previous is None:
                del os.environ["DASHER_METRICS_TOKEN"]
            else:
                os.environ["DASHER_METRICS_TOKEN"] = previous

    def test_metrics_empty_token_is_misconfigured(self):
        with patch.dict(os.environ, {"DASHER_METRICS_TOKEN": ""}):
            self.assertEqual(self.client.get("/metrics").status_code, 503)

    def test_metrics_hidden_on_exposed_bind_without_token(self):
        original = main_module.settings
        try:
            main_module.settings = replace(original, bind_host="0.0.0.0")
            with patch.dict(os.environ, {}):
                os.environ.pop("DASHER_METRICS_TOKEN", None)
                os.environ.pop("DASHER_ENABLE_METRICS", None)
                self.assertEqual(self.client.get("/metrics").status_code, 404)
        finally:
            main_module.settings = original

    def test_frontend_spa_fallback(self):
        with tempfile.TemporaryDirectory() as base:
            Path(base, "index.html").write_text("<html>dasher</html>", encoding="utf-8")
            Path(base, "assets").mkdir()
            Path(base, "assets", "app.js").write_text("console.log(1)", encoding="utf-8")
            previous = os.environ.get("DASHER_FRONTEND_DIR")
            os.environ["DASHER_FRONTEND_DIR"] = base
            try:
                self.assertEqual(self.client.get("/").text, "<html>dasher</html>")
                self.assertEqual(self.client.get("/dhcp").text, "<html>dasher</html>")
                self.assertEqual(self.client.get("/assets/app.js").text, "console.log(1)")
                self.assertEqual(self.client.get("/api/v1/unknown").status_code, 404)
            finally:
                if previous is None:
                    os.environ.pop("DASHER_FRONTEND_DIR", None)
                else:
                    os.environ["DASHER_FRONTEND_DIR"] = previous

    def test_user_list(self):
        response = self.client.get("/api/v1/auth/users")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(item["username"] == "admin" for item in response.json()))

    def test_settings_list(self):
        response = self.client.get("/api/v1/settings")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(item["key"] == "theme" for item in response.json()["settings"]))

    def test_subnet_identifier_accepts_cidr(self):
        from unittest.mock import patch

        import backend.app.api.v1.router as router

        csrf = self.client.cookies.get("dasher_csrf")
        with patch.object(router, "_agent_call", return_value={"updated": True}) as mocked:
            response = self.client.put(
                "/api/v1/dhcp/subnets/10.0.0.0%2F24?family=4",
                json={"subnet": "10.0.1.0/24", "family": 4},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mocked.call_args.args[1]["subnet"], "10.0.0.0/24")

    def test_isc_apply_endpoint(self):
        from unittest.mock import patch

        import backend.app.api.v1.router as router

        csrf = self.client.cookies.get("dasher_csrf")
        with patch.object(router, "_agent_call", return_value={"applied": True, "backup_id": "b"}) as mocked:
            response = self.client.post(
                "/api/v1/dhcp/isc/apply",
                json={"subnet": "10.5.0.0/24", "family": 4, "candidate_id": "a" * 32, "dry_run": True},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["applied"])
        self.assertEqual(mocked.call_args.args[1]["config"], "isc")
        self.assertTrue(mocked.call_args.args[1]["dry_run"])

        v6 = self.client.post(
            "/api/v1/dhcp/isc/apply",
            json={"subnet": "2001:db8::/64", "family": 6, "candidate_id": "a" * 32},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(v6.status_code, 403)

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

    def test_dns_zone_update_calls_rename(self):
        import backend.app.api.v1.router as router

        with patch.object(router, "_agent_call", return_value={"renamed": True, "zone": "renamed.example.com", "previous": "example.com"}) as mocked:
            response = self.client.put(
                "/api/v1/dns/zones/example.com",
                json={"zone_name": "renamed.example.com"},
                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mocked.call_args.args[0], "dns.bind9.zone.rename")
        self.assertEqual(mocked.call_args.args[1], {"zone": "example.com", "new_zone": "renamed.example.com"})

    def test_dns_delete_record_uses_header_adoption_token(self):
        import backend.app.api.v1.router as router

        with patch.object(
            router,
            "_agent_call",
            side_effect=[
                {"candidate_id": "c" * 32, "preview": "x"},
                {"applied": True, "zone": "example.com"},
            ],
        ) as mocked:
            response = self.client.delete(
                "/api/v1/dns/records/www?zone=example.com&record_type=A",
                headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf"), "X-Adoption-Token": "tok123"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mocked.call_args_list[0].args[1]["adoption_token"], "tok123")

    def test_dns_validate_requires_candidate(self):
        response = self.client.post(
            "/api/v1/dns/validate",
            json={},
            headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")},
        )
        self.assertEqual(response.status_code, 422)

    def test_dns_record_schema_rejects_bad_input(self):
        response = self.client.post(
            "/api/v1/dns/zones/example.com/records",
            json={"name": "www", "record_type": "SRV", "value": "x", "ttl": -1},
            headers={"X-CSRF-Token": self.client.cookies.get("dasher_csrf")},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
