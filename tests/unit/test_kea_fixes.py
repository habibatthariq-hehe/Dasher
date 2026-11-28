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
from backend.app.agent.operations import kea_config
from backend.app.agent.operations.kea_config import calculate_subnet, mutate_config


class KeaFixesTest(unittest.TestCase):
    def test_ipv6_exact_counts(self):
        result = calculate_subnet("2001:db8::/64")
        self.assertEqual(result["total_addresses"], 2**64)
        self.assertEqual(result["usable_addresses"], 2**64)
        self.assertEqual(result["family"], "ipv6")
        self.assertTrue(result["suggested_pool"].endswith("-2001:db8::ffff:ffff:ffff:ffff"))

    def test_update_preserves_unmanaged_fields(self):
        original = json.dumps({"Dhcp4": {"subnet4": [{"subnet": "10.0.0.0/24", "comment": "keep", "client-classes": ["a"]}]}})
        updated = mutate_config(original, "update", subnet="10.1.0.0/24", original_subnet="10.0.0.0/24")
        entry = json.loads(updated)["Dhcp4"]["subnet4"][0]
        self.assertEqual(entry["comment"], "keep")
        self.assertEqual(entry["client-classes"], ["a"])
        self.assertEqual(entry["previous-subnet"], "10.0.0.0/24")

    def test_parse_json_with_kea_comments(self):
        content = (
            '// Debian Kea config uses comments\n'
            '{ "Dhcp4": { "subnet4": [], /* block comment */ }, "url": "http://example//x", }\n'
        )
        config = kea_config.parse_json(content)
        self.assertEqual(config["Dhcp4"]["subnet4"], [])
        self.assertEqual(config["url"], "http://example//x")

    def test_mutate_config_with_comments(self):
        content = '// header\n{ "Dhcp4": { "subnet4": [], "client-classes": ["keep"] } }\n'
        candidate = mutate_config(content, "create", subnet="10.70.0.0/24", pool="10.70.0.10-10.70.0.20")
        parsed = json.loads(candidate)
        self.assertEqual(parsed["Dhcp4"]["client-classes"], ["keep"])
        self.assertEqual(parsed["Dhcp4"]["subnet4"][0]["subnet"], "10.70.0.0/24")
        self.assertGreater(parsed["Dhcp4"]["subnet4"][0]["id"], 0)

    def test_v6_router_and_dns_options_distinct(self):
        original = json.dumps({"Dhcp6": {"subnet6": []}})
        candidate = mutate_config(
            original, "create", subnet="2001:db8::/64", family=6,
            options={"routers": ["2001:db8::1"], "dns_servers": ["2001:4860:4860::8888"]},
        )
        names = [item["name"] for item in json.loads(candidate)["Dhcp6"]["subnet6"][0]["option-data"]]
        self.assertEqual(sorted(names), ["dns-servers", "domain-name-servers"])


class KeaPreviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.c4 = base / "kea4.conf"
        cls.c6 = base / "kea6.conf"
        cls.c4.write_text(json.dumps({"Dhcp4": {"subnet4": []}}), encoding="utf-8")
        cls.c6.write_text(json.dumps({"Dhcp6": {"subnet6": []}}), encoding="utf-8")
        cls.settings = replace(
            agent_settings,
            socket_path=str(base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            log_path=str(base / "agent.log"),
            config_paths={"kea": str(cls.c4), "kea6": str(cls.c6)},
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

    def test_preview_then_apply(self):
        preview = agent_client.call_agent(
            "dhcp.kea.subnet.preview",
            {"subnet": "10.50.0.0/24", "family": 4, "pool": "10.50.0.10-10.50.0.50"},
        )
        self.assertIn("candidate_id", preview)
        self.assertIn("subnet", preview["preview"])
        self.assertEqual(json.loads(self.c4.read_text())["Dhcp4"]["subnet4"], [])

        applied = agent_client.call_agent(
            "config.apply.staged",
            {"config": "kea", "candidate_id": preview["candidate_id"]},
        )
        self.assertTrue(applied["applied"])
        self.assertEqual(applied["family"], 4)
        self.assertEqual(json.loads(self.c4.read_text())["Dhcp4"]["subnet4"][0]["subnet"], "10.50.0.0/24")

    def test_conflicts(self):
        result = agent_client.call_agent("dhcp.conflicts")
        self.assertIn("conflicts", result)
        self.assertIn("safe", result)

    def test_v6_status_paths(self):
        v6 = agent_client.call_agent("dhcp.kea6.status")
        v4 = agent_client.call_agent("dhcp.kea.status")
        self.assertEqual(v6["config_path"], str(self.c6))
        self.assertEqual(v4["config_path"], str(self.c4))
