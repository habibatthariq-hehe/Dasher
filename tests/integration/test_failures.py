import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from backend.app.agent.core.config import agent_settings
from backend.app.agent.operations import transaction


class FailurePathTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        base = Path(self.temporary.name)
        self.target = base / "service.conf"
        self.target.write_text('{"stable": true}\n', encoding="utf-8")
        self.settings = replace(
            agent_settings,
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            config_paths={"service": str(self.target)},
        )

    def tearDown(self):
        self.temporary.cleanup()

    def test_missing_binary_reported_not_crash(self):
        from backend.app.agent.operations.kea import _native_validate
        original_path = os.environ.get("PATH", "")
        try:
            os.environ["PATH"] = "/nonexistent"
            result = _native_validate('{"Dhcp4": {}}', self.settings, 4)
            self.assertFalse(result["available"])
            self.assertTrue(result["valid"])
        finally:
            os.environ["PATH"] = original_path

    def test_verification_failure_rolls_back(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"broken": true}\n'})
        with self.assertRaises(ValueError):
            transaction.apply(
                self.settings,
                {"config": "service", "candidate_id": staged["candidate_id"]},
                verifier=lambda content: False,
            )
        self.assertEqual(self.target.read_text(), '{"stable": true}\n')

    def test_backup_checksum_mismatch_blocked(self):
        staged = transaction.stage(self.settings, {"config": "service", "content": '{"new": true}\n'})
        applied = transaction.apply(self.settings, {"config": "service", "candidate_id": staged["candidate_id"]})
        backup_path = transaction._backup_path(self.settings, applied["backup_id"])
        backup_path.write_text('{"corrupted": true}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            transaction.rollback(self.settings, {"backup_id": applied["backup_id"]})
        self.assertNotEqual(self.target.read_text(), '{"stable": true}\n')

    def test_symlink_target_rejected(self):
        base = Path(self.settings.staging_dir).parent
        link = base / "link.conf"
        link.symlink_to(self.target)
        settings = replace(self.settings, config_paths={"service": str(link)})
        staged = transaction.stage(settings, {"config": "service", "content": '{"new": true}\n'})
        with self.assertRaises(ValueError):
            transaction.apply(settings, {"config": "service", "candidate_id": staged["candidate_id"]})

    def test_invalid_json_rejected_at_stage(self):
        json_path = Path(self.settings.staging_dir).parent / "config.json"
        json_path.write_text('{"ok": true}\n', encoding="utf-8")
        settings = replace(self.settings, config_paths={"json": str(json_path)})
        with self.assertRaises(ValueError):
            transaction.stage(settings, {"config": "json", "content": "not json"})
        self.assertEqual(self.target.read_text(), '{"stable": true}\n')
