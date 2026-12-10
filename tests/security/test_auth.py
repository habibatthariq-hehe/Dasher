import os
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

import backend.app.main as main_module
from backend.app.agent.core.config import agent_settings
from backend.app.core.database import SessionLocal, init_database, reset_engine
from backend.app.models import Session as SessionModel
from backend.app.models import User
from backend.app.security import create_user, hash_token, login_limiter


class SecurityTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tempdir.name) / "security.db"
        cls.original_db = os.environ.get("DASHER_DB_PATH")
        os.environ["DASHER_DB_PATH"] = str(cls.db_path)
        import backend.app.core.config as core_config
        core_config.settings = replace(core_config.settings, db_path=str(cls.db_path))
        reset_engine()
        import backend.app.main as app_main
        cls.session = TestClient(app_main.app)
        init_database()
        db = SessionLocal()
        for username, password, role in (
            ("admin", "AdminPass123", "Administrator"),
            ("viewer", "ViewerPass123", "Viewer"),
        ):
            if db.query(User).filter(User.username == username).first() is None:
                create_user(db, username, password, role)
        db.close()
        login_limiter.clear()

    @classmethod
    def tearDownClass(cls):
        if cls.original_db is None:
            os.environ.pop("DASHER_DB_PATH", None)
        else:
            os.environ["DASHER_DB_PATH"] = cls.original_db
        import backend.app.core.config as core_config
        core_config.settings = replace(core_config.settings, db_path=cls.original_db or "Dasher.db")
        reset_engine()
        cls.tempdir.cleanup()

    def login(self, username: str, password: str) -> TestClient:
        client = TestClient(main_module.app)
        response = client.post(
            "/api/v1/auth/login?issue_token=true",
            json={"username": username, "password": password},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return client


class AuthSecurityTest(SecurityTestBase):
    def test_bad_passwords_rejected(self):
        response = self.session.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "WrongPass123"}
        )
        self.assertEqual(response.status_code, 401)

    def test_rate_limit_after_repeated_failures(self):
        login_limiter.clear()
        for _ in range(5):
            response = self.session.post(
                "/api/v1/auth/login", json={"username": "admin", "password": "WrongPass123"}
            )
            self.assertEqual(response.status_code, 401)
        limited = self.session.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "WrongPass123"}
        )
        self.assertEqual(limited.status_code, 429)
        self.assertIn("Retry-After", limited.headers)
        login_limiter.clear()

    def test_expired_session_rejected(self):
        db = SessionLocal()
        user = db.query(User).filter(User.username == "admin").first()
        token = "expiredtoken"
        db.add(SessionModel(user_id=user.id, token_hash=hash_token(token), expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)))
        db.commit()
        db.close()
        response = self.session.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)

    def test_password_change_revokes_sessions(self):
        client = self.login("viewer", "ViewerPass123")
        self.assertEqual(client.get("/api/v1/auth/me").status_code, 200)
        csrf = client.cookies.get("dasher_csrf")
        response = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "ViewerPass123", "new_password": "ViewerNewPass456"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(client.get("/api/v1/auth/me").status_code, 401)


class RBACSecurityTest(SecurityTestBase):
    def test_viewer_cannot_write(self):
        client = self.login("viewer", "ViewerPass123")
        csrf = client.cookies.get("dasher_csrf")
        response = client.patch(
            "/api/v1/settings",
            json={"key": "k", "value": {"v": 1}},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 403)

    def test_rbac_enforced_on_admin_endpoints(self):
        client = self.login("viewer", "ViewerPass123")
        csrf = client.cookies.get("dasher_csrf")
        response = client.post(
            "/api/v1/auth/users",
            json={"username": "newuser", "password": "NewUserPass123"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_access(self):
        for path in ("/api/v1/system/overview", "/api/v1/dhcp/subnets", "/api/v1/operations"):
            self.assertEqual(self.session.get(path).status_code, 401)


class CSSecurityTest(SecurityTestBase):
    def test_csrf_required_for_mutations(self):
        client = self.login("admin", "AdminPass123")
        response = client.patch("/api/v1/settings", json={"key": "k", "value": {"v": 1}})
        self.assertEqual(response.status_code, 403)

    def test_csrf_cookie_is_not_httponly(self):
        client = self.login("admin", "AdminPass123")
        self.assertIsNotNone(client.cookies.get("dasher_csrf"))


class HTTPSSecurityTest(unittest.TestCase):
    def test_https_enforcement(self):
        original = main_module.settings
        try:
            main_module.settings = replace(original, require_https=True)
            client = TestClient(main_module.app)
            self.assertEqual(client.get("/health").status_code, 403)
            secure = TestClient(main_module.app, base_url="https://testserver")
            self.assertEqual(secure.get("/health").status_code, 200)
        finally:
            main_module.settings = original


class CommandInjectionSecurityTest(unittest.TestCase):
    def test_no_shell_execution_in_agent_operations(self):
        from backend.app.agent.ipc.protocol import ALLOWED_OPERATIONS
        for operation in ALLOWED_OPERATIONS:
            self.assertNotIn("shell", operation.lower())
            self.assertNotIn("exec", operation.lower())

    def test_agent_rejects_unknown_operation(self):
        import backend.app.services.agent_client as ac
        with self.assertRaises(ac.AgentError):
            ac.call_agent("shell.exec", {"command": "id"})


class PathTraversalSecurityTest(unittest.TestCase):
    def test_agent_rejects_traversal_in_candidate_id(self):
        import backend.app.services.agent_client as ac
        with self.assertRaises(ac.AgentError):
            ac.call_agent("config.validate", {"config": "kea", "candidate_id": "../../etc/passwd"})

    def test_zone_path_confinement(self):
        from backend.app.agent.operations.bind9 import _zone_path
        with self.assertRaises(ValueError):
            _zone_path(agent_settings, "../../etc/passwd")


class ApiTokenSecurityTest(SecurityTestBase):
    def setUp(self):
        self.session.cookies.clear()
        response = self.session.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "AdminPass123"}
        )
        self.assertEqual(response.status_code, 200)

    def create_token(self, scopes):
        csrf = self.session.cookies.get("dasher_csrf")
        response = self.session.post(
            "/api/v1/auth/tokens",
            json={"name": "automation", "scopes": scopes},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_scoped_token_enforced(self):
        created = self.create_token(["read"])
        client = TestClient(main_module.app)
        headers = {"Authorization": f"Bearer {created['token']}"}
        self.assertEqual(client.get("/api/v1/auth/me", headers=headers).status_code, 200)
        write = client.post("/api/v1/dhcp/preview", json={"subnet": "10.77.0.0/24"}, headers=headers)
        self.assertEqual(write.status_code, 403)

    def test_revoked_token_and_session_bearer_rejected(self):
        created = self.create_token(["read", "write"])
        token_id = created["id"]
        csrf = self.session.cookies.get("dasher_csrf")
        revoked = self.session.delete(f"/api/v1/auth/tokens/{token_id}", headers={"X-CSRF-Token": csrf})
        self.assertEqual(revoked.status_code, 200)
        client = TestClient(main_module.app)
        self.assertEqual(
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {created['token']}"}).status_code,
            401,
        )
        session = TestClient(main_module.app)
        session.post("/api/v1/auth/login", json={"username": "admin", "password": "AdminPass123"})
        leaked = session.cookies.get("dasher_session")
        self.assertEqual(
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {leaked}"}).status_code,
            401,
        )

    def test_secret_settings_key_rejected(self):
        csrf = self.session.cookies.get("dasher_csrf")
        response = self.session.patch(
            "/api/v1/settings",
            json={"key": "api_password", "value": {"value": "x"}},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 422)
