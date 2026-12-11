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

DHCP_DB = Path(tempfile.gettempdir()) / "dasher-dhcp-nopool-test.db"
SUGGESTED_POOL = "192.168.50.10-192.168.50.100"


def _fake_agent_factory(calls):
    def fake(operation, parameters=None, timeout=5.0, target=None):
        calls.append((operation, dict(parameters or {})))
        if operation in ("dhcp.kea.calculate", "dhcp.isc.calculate"):
            return {"suggested_pool": SUGGESTED_POOL}
        if operation == "dhcp.kea.subnet.preview":
            return {"candidate_id": "cand-kea", "preview": "{}", "family": 4}
        if operation == "dhcp.isc.subnet.preview":
            return {"candidate_id": "cand-isc", "preview": "subnet {}", "family": 4}
        if operation == "dhcp.kea.subnet.create":
            return {}
        raise AssertionError(f"unexpected agent operation: {operation}")

    return fake


class DhcpNoPoolApiTest(unittest.TestCase):
    """Regression: preview/create/apply without an explicit pool must use the
    agent-calculated suggested pool instead of failing with
    TypeError: 'coroutine' object is not subscriptable (await precedence bug).
    """

    @classmethod
    def setUpClass(cls):
        DHCP_DB.unlink(missing_ok=True)
        os.environ["DASHER_DB_PATH"] = str(DHCP_DB)
        core_config.settings = _replace(core_config.settings, db_path=str(DHCP_DB))
        reset_engine()
        init_database()
        cls.client = TestClient(app)
        r = cls.client.post("/api/v1/auth/bootstrap", json={"username": "admin", "password": "AdminPass1234"})
        assert r.status_code == 200, r.text

    def _hdr(self):
        return {"X-CSRF-Token": self.client.cookies.get("dasher_csrf")}

    def _post_with_fake_agent(self, path, payload):
        calls = []
        with _patch.object(router_module, "call_agent", side_effect=_fake_agent_factory(calls)):
            response = self.client.post(path, json=payload, headers=self._hdr())
        return response, calls

    def test_preview_without_pool_uses_suggested_pool(self):
        r, calls = self._post_with_fake_agent(
            "/api/v1/dhcp/preview", {"subnet": "192.168.50.0/24", "family": 4}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["candidate_id"], "cand-kea")
        preview_params = next(p for op, p in calls if op == "dhcp.kea.subnet.preview")
        self.assertEqual(preview_params["pool"], SUGGESTED_POOL)

    def test_create_without_pool_uses_suggested_pool(self):
        r, calls = self._post_with_fake_agent(
            "/api/v1/dhcp/subnets", {"subnet": "192.168.50.0/24", "family": 4}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["created"])
        create_params = next(p for op, p in calls if op == "dhcp.kea.subnet.create")
        self.assertEqual(create_params["pool"], SUGGESTED_POOL)

    def test_apply_without_pool_uses_suggested_pool(self):
        r, calls = self._post_with_fake_agent(
            "/api/v1/dhcp/apply", {"subnet": "192.168.50.0/24", "family": 4}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["applied"])
        create_params = next(p for op, p in calls if op == "dhcp.kea.subnet.create")
        self.assertEqual(create_params["pool"], SUGGESTED_POOL)

    def test_isc_preview_without_pool_uses_suggested_pool(self):
        r, calls = self._post_with_fake_agent(
            "/api/v1/dhcp/isc/preview", {"subnet": "192.168.50.0/24", "family": 4}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["candidate_id"], "cand-isc")
        preview_params = next(p for op, p in calls if op == "dhcp.isc.subnet.preview")
        self.assertEqual(preview_params["pool"], SUGGESTED_POOL)

    def test_preview_with_explicit_pool_skips_calculate(self):
        calls = []
        with _patch.object(router_module, "call_agent", side_effect=_fake_agent_factory(calls)):
            r = self.client.post(
                "/api/v1/dhcp/preview",
                json={"subnet": "192.168.50.0/24", "family": 4, "pool": "192.168.50.20-192.168.50.30"},
                headers=self._hdr(),
            )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("dhcp.kea.calculate", [op for op, _ in calls])


if __name__ == "__main__":
    unittest.main()
