import json
import os
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

import backend.app.services.agent_client as agent_client
from backend.app.agent.core.config import agent_settings
from backend.app.agent.ipc.server import AgentServer
from backend.app.agent.operations import transaction


class TransactionEngineTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        base = Path(self.temporary.name)
        self.config_file = base / "service.conf"
        self.config_file.write_text('{"original": true}\n', encoding="utf-8")
        self.settings = replace(
            agent_settings,
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            config_paths={"service": str(self.config_file)},
        )
        transaction._operations.clear()

    def tearDown(self):
        self.temporary.cleanup()

    def test_state_machine_success(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"updated": true}\n'})
        record = transaction.get_operation(self.settings, staged["operation_id"])
        self.assertEqual(record["state"], "PREVIEW_READY")

        applied = transaction.apply(self.settings, {"config": "service", "candidate_id": staged["candidate_id"]})
        self.assertEqual(applied["state"], "SUCCEEDED")
        self.assertEqual(json.loads(self.config_file.read_text()), {"updated": True})

        record = transaction.get_operation(self.settings, applied["operation_id"])
        self.assertEqual([item["to"] for item in record["history"]][-1], "SUCCEEDED")
        self.assertIn("BACKUP_CREATED", [item["to"] for item in record["history"]])

    def test_dry_run_does_not_modify_file(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"updated": true}\n'})
        result = transaction.apply(
            self.settings,
            {"config": "service", "candidate_id": staged["candidate_id"], "dry_run": True},
        )
        self.assertFalse(result["applied"])
        self.assertEqual(result["state"], "PREVIEW_READY")
        self.assertEqual(json.loads(self.config_file.read_text()), {"original": True})

    def test_plan_applies_multiple_files(self):
        second = Path(self.temporary.name) / "second.conf"
        second.write_text('{"original": 2}\n', encoding="utf-8")
        settings = replace(
            self.settings,
            config_paths={"service": str(self.config_file), "second": str(second)},
        )
        first = transaction.stage(settings, {"config": "service", "content": '{"updated": 1}\n'})
        other = transaction.stage(settings, {"config": "second", "content": '{"updated": 2}\n'})
        result = transaction.apply_plan(
            settings,
            [
                {"config": "service", "candidate_id": first["candidate_id"]},
                {"config": "second", "candidate_id": other["candidate_id"]},
            ],
        )
        self.assertEqual(result["state"], "SUCCEEDED")
        self.assertEqual(len(result["steps"]), 2)
        self.assertEqual(json.loads(self.config_file.read_text()), {"updated": 1})
        self.assertEqual(json.loads(second.read_text()), {"updated": 2})

    def test_recover_pending_marks_operations(self):
        record = transaction._operation_record("a" * 32, "service")
        transaction._transition(self.settings, record, transaction.OperationState.APPLYING)
        recovered = transaction.recover_pending(self.settings)
        self.assertIn(record["operation_id"], recovered)
        self.assertEqual(transaction.get_operation(self.settings, record["operation_id"])["state"], "RECOVERY_REQUIRED")

    def test_auto_rollback_on_verification_failure(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"bad": true}\n'})
        with self.assertRaises(ValueError):
            transaction.apply(
                self.settings,
                {"config": "service", "candidate_id": staged["candidate_id"]},
                verifier=lambda content: False,
            )
        self.assertEqual(json.loads(self.config_file.read_text()), {"original": True})
        record = transaction.get_operation(self.settings, staged["operation_id"])
        self.assertEqual(record["state"], "ROLLED_BACK")

    def test_rollback_restores_original(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"new": 1}\n'})
        applied = transaction.apply(self.settings, {"config": "service", "candidate_id": staged["candidate_id"]})
        self.assertEqual(json.loads(self.config_file.read_text()), {"new": 1})
        result = transaction.rollback(self.settings, {"backup_id": applied["backup_id"]})
        self.assertEqual(result["state"], "ROLLED_BACK")
        self.assertEqual(json.loads(self.config_file.read_text()), {"original": True})

    def test_tampered_candidate_rejected(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"safe": true}\n'})
        transaction._staged_path(self.settings, staged["candidate_id"]).write_text('{"tampered": true}\n')
        with self.assertRaises(ValueError):
            transaction.apply(self.settings, {"config": "service", "candidate_id": staged["candidate_id"]})
        self.assertEqual(json.loads(self.config_file.read_text()), {"original": True})

    def test_symlink_target_rejected(self):
        base = Path(self.settings.staging_dir).parent
        link = base / "link.conf"
        if not link.is_symlink():
            link.symlink_to(self.config_file)
        settings = replace(self.settings, config_paths={"service": str(link)})
        staged = transaction.stage(settings, {"config": "service", "content": '{"safe": true}\n'})
        with self.assertRaises(ValueError):
            transaction.apply(settings, {"config": "service", "candidate_id": staged["candidate_id"]})

    def test_operation_persistence(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"persist": 1}\n'})
        transaction.apply(self.settings, {"config": "service", "candidate_id": staged["candidate_id"]})
        records = transaction.list_operations(self.settings)
        self.assertTrue(any(item["operation_id"] == staged["operation_id"] for item in records))


class TransactionIPCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.config_file = base / "service.conf"
        cls.config_file.write_text('{"v": 1}\n', encoding="utf-8")
        cls.settings = replace(
            agent_settings,
            socket_path=str(base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            log_path=str(base / "agent.log"),
            config_paths={"service": str(cls.config_file)},
        )
        cls.original = agent_client.agent_settings
        agent_client.agent_settings = cls.settings
        cls.server = AgentServer(cls.settings)
        cls.server.start()
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.close()
        cls.thread.join(timeout=2)
        agent_client.agent_settings = cls.original
        cls.temporary.cleanup()

    def test_operations_over_ipc(self):
        staged = agent_client.call_agent("config.stage", {"config": "service", "content": '{"v": 2}\n'})
        agent_client.call_agent("config.apply", {"config": "service", "candidate_id": staged["candidate_id"]})
        operations = agent_client.call_agent("operations.list")["operations"]
        self.assertTrue(any(item["operation_id"] == staged["operation_id"] for item in operations))
        detail = agent_client.call_agent("operations.get", {"operation_id": staged["operation_id"]})
        self.assertEqual(detail["state"], "SUCCEEDED")
