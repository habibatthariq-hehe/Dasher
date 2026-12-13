import json
import os
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import backend.app.services.agent_client as agent_client
from backend.app.agent.core.config import agent_settings
from backend.app.agent.ipc.server import AgentServer
from backend.app.agent.operations import bind9
from backend.app.agent.operations.diff import unified_diff


class DiffUtilityTest(unittest.TestCase):
    def test_identical_content_has_no_diff(self):
        diff = unified_diff("same\n", "same\n")
        self.assertEqual(diff["lines"], [])
        self.assertEqual(diff["added"], 0)
        self.assertEqual(diff["removed"], 0)
        self.assertFalse(diff["truncated"])

    def test_added_and_removed_lines(self):
        diff = unified_diff("a\nb\nc\n", "a\nB\nc\nd\n")
        kinds = [line["kind"] for line in diff["lines"]]
        self.assertIn("remove", kinds)
        self.assertIn("add", kinds)
        self.assertEqual(diff["added"], 2)
        self.assertEqual(diff["removed"], 1)
        added = [line["text"] for line in diff["lines"] if line["kind"] == "add"]
        removed = [line["text"] for line in diff["lines"] if line["kind"] == "remove"]
        self.assertEqual(added, ["B", "d"])
        self.assertEqual(removed, ["b"])

    def test_line_numbers_track_changes(self):
        diff = unified_diff("one\ntwo\nthree\n", "one\nTWO\nthree\n")
        removed = next(line for line in diff["lines"] if line["kind"] == "remove")
        added = next(line for line in diff["lines"] if line["kind"] == "add")
        self.assertEqual(removed["old_line"], 2)
        self.assertIsNone(removed["new_line"])
        self.assertEqual(added["new_line"], 2)
        self.assertIsNone(added["old_line"])

    def test_large_diff_is_truncated(self):
        original = "".join(f"line{i}\n" for i in range(1000))
        candidate = "".join(f"changed{i}\n" for i in range(1000))
        diff = unified_diff(original, candidate)
        self.assertTrue(diff["truncated"])
        self.assertEqual(len(diff["lines"]), 501)
        self.assertEqual(diff["lines"][-1]["kind"], "meta")


class PreviewDiffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.kea = base / "kea.conf"
        cls.kea.write_text(json.dumps({"Dhcp4": {"subnet4": []}}), encoding="utf-8")
        isc = base / "isc.conf"
        isc.write_text("# empty\n", encoding="utf-8")
        conf = base / "named.conf"
        conf.write_text("", encoding="utf-8")
        zones = base / "zones"
        zones.mkdir()
        (zones / "example.com.zone").write_text(
            "$ORIGIN example.com.\n$TTL 3600\n"
            "@ IN SOA ns.example.com. hostmaster.example.com. (\n"
            "  2026010101 ; serial\n  604800 ; refresh\n)\n"
            "@ 3600 IN NS ns.example.com.\nns 3600 IN A 192.0.2.1\n",
            encoding="utf-8",
        )
        cls.settings = replace(
            agent_settings,
            socket_path=str(base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            log_path=str(base / "agent.log"),
            config_paths={"kea": str(cls.kea), "isc": str(isc), "bind9": str(conf)},
            zone_dir=str(zones),
        )
        cls.original_settings = agent_client.agent_settings
        agent_client.agent_settings = cls.settings
        cls.server = AgentServer(cls.settings)
        cls.server.start()
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.close()
        cls.thread.join(timeout=2)
        agent_client.agent_settings = cls.original_settings
        cls.temporary.cleanup()

    def test_kea_preview_includes_diff(self):
        result = agent_client.call_agent(
            "dhcp.kea.subnet.preview",
            {"subnet": "10.60.0.0/24", "family": 4, "pool": "10.60.0.10-10.60.0.50"},
        )
        self.assertIn("diff", result)
        added = [line["text"] for line in result["diff"]["lines"] if line["kind"] == "add"]
        self.assertTrue(any("10.60.0.0/24" in text for text in added))
        self.assertNotIn("10.60.0.0/24", self.kea.read_text())

    def test_isc_preview_includes_diff(self):
        result = agent_client.call_agent(
            "dhcp.isc.subnet.preview",
            {"subnet": "10.61.0.0/24", "family": 4},
        )
        self.assertIn("diff", result)
        added = [line["text"] for line in result["diff"]["lines"] if line["kind"] == "add"]
        self.assertTrue(any("10.61.0.0" in text for text in added))

    def test_dns_preview_includes_diff(self):
        valid = {"available": True, "valid": True, "message": "ok"}
        with patch.object(bind9, "_checkzone", return_value=dict(valid)):
            result = agent_client.call_agent(
                "dns.bind9.zone.preview",
                {"zone": "example.com", "name": "www", "record_type": "A", "value": "192.0.2.60", "action": "add"},
            )
        self.assertIn("diff", result)
        added = [line["text"] for line in result["diff"]["lines"] if line["kind"] == "add"]
        self.assertTrue(any("192.0.2.60" in text for text in added))

    def test_diff_is_persisted_on_operation(self):
        preview = agent_client.call_agent(
            "dhcp.kea.subnet.preview",
            {"subnet": "10.62.0.0/24", "family": 4, "pool": "10.62.0.10-10.62.0.20"},
        )
        applied = agent_client.call_agent(
            "config.apply.staged",
            {"config": "kea", "candidate_id": preview["candidate_id"]},
        )
        operation = agent_client.call_agent("operations.get", {"operation_id": applied["operation_id"]})
        self.assertEqual(operation.get("diff"), preview["diff"])
