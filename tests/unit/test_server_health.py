import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

DB_PATH = Path(tempfile.gettempdir()) / "dasher-server-health-test.db"
DB_PATH.unlink(missing_ok=True)
os.environ["DASHER_DB_PATH"] = str(DB_PATH)

from unittest.mock import patch

import backend.app.core.config as core_config
from backend.app.core.database import SessionLocal, init_database, reset_engine
from backend.app.models import Server
from backend.app.services import server_health
from backend.app.services.agent_client import AgentError


class ServerHealthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        core_config.settings = replace(core_config.settings, db_path=str(DB_PATH))
        reset_engine()
        init_database()

    @classmethod
    def tearDownClass(cls):
        reset_engine()

    def setUp(self):
        db = SessionLocal()
        try:
            db.query(Server).delete()
            db.add(Server(name="This server", host="localhost", enabled=True, is_local=True))
            db.add(Server(name="remote", host="192.168.1.9", enabled=True, is_local=False))
            db.add(Server(name="disabled", host="192.168.1.10", enabled=False, is_local=False))
            db.commit()
        finally:
            db.close()

    def test_ping_records_success_and_failure_per_server(self):
        def fake_call_agent(operation, parameters=None, timeout=5.0, target=None):
            if target is not None:
                raise AgentError("agent_unavailable", "no route")
            return {"pong": True}

        with patch("backend.app.services.agent_client.call_agent", side_effect=fake_call_agent):
            results = server_health.ping_once()
        by_name = {item["server"]: item for item in results}
        self.assertTrue(by_name["This server"]["ok"])
        self.assertFalse(by_name["remote"]["ok"])
        self.assertNotIn("disabled", by_name)

        db = SessionLocal()
        try:
            remote = db.query(Server).filter(Server.name == "remote").one()
            self.assertIsNone(remote.last_seen_at)
            self.assertIn("no route", remote.last_error)
            local = db.query(Server).filter(Server.name == "This server").one()
            self.assertIsNotNone(local.last_seen_at)
            self.assertIsNone(local.last_error)
        finally:
            db.close()

    def test_worker_disabled_when_interval_is_zero(self):
        worker = server_health.PingWorker(interval=0)
        worker.start()
        self.assertIsNone(worker._thread)
        worker.stop()

    def test_interval_reads_environment(self):
        os.environ["DASHER_SERVER_PING_SECONDS"] = "15"
        try:
            self.assertEqual(server_health.interval_seconds(), 15)
        finally:
            del os.environ["DASHER_SERVER_PING_SECONDS"]
        self.assertEqual(server_health.interval_seconds(), 60)


if __name__ == "__main__":
    unittest.main()
