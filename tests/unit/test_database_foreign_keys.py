import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

import backend.app.core.config as core_config
import backend.app.core.database as database
from backend.app.core.database import SessionLocal, init_database, reset_engine
from backend.app.models import AuditLog, User
from backend.app.models import Session as SessionModel
from backend.app.security import hash_token


class ForeignKeyEnforcementTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temporary.name) / "fk.db"
        self.original_settings = core_config.settings
        core_config.settings = replace(core_config.settings, db_path=str(self.db_path))
        reset_engine()
        init_database()

    def tearDown(self):
        reset_engine()
        core_config.settings = self.original_settings
        self.temporary.cleanup()

    def test_pragma_enabled_on_connection(self):
        with database.get_engine().connect() as connection:
            self.assertEqual(connection.execute(sa.text("PRAGMA foreign_keys")).scalar(), 1)

    def test_session_with_unknown_user_rejected(self):
        import uuid
        from datetime import datetime, timedelta, timezone

        expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)
        db = SessionLocal()
        try:
            db.add(SessionModel(user_id=uuid.uuid4(), token_hash=hash_token("x"), expires_at=expires))
            with self.assertRaises(IntegrityError):
                db.commit()
        finally:
            db.rollback()
            db.close()

    def test_deleting_user_cascades_sessions_and_keeps_audit(self):
        from datetime import datetime, timedelta, timezone

        expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)
        db = SessionLocal()
        try:
            user = User(username="fkuser", password_hash="x", role="Viewer")
            db.add(user)
            db.commit()
            db.add(SessionModel(user_id=user.id, token_hash=hash_token("tok"), expires_at=expires))
            db.add(AuditLog(user_id=user.id, action="t", resource="r", result="success"))
            db.commit()
            db.delete(user)
            db.commit()
            self.assertEqual(db.query(SessionModel).count(), 0)
            audit = db.query(AuditLog).one()
            self.assertIsNone(audit.user_id)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
