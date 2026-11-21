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
from backend.app.agent.operations.kea_config import calculate_subnet, list_subnets, mutate_config, parse_pool


class KeaV6ConfigTest(unittest.TestCase):
    def test_calculate_subnet_v6(self):
        result = calculate_subnet("2001:db8:1::/64")
        self.assertEqual(result["family"], "ipv6")
        self.assertEqual(result["network"], "2001:db8:1::")
        self.assertEqual(result["prefixlen"], 64)
        self.assertEqual(result["broadcast"], None)
        self.assertIn("-", result["suggested_pool"])
        self.assertTrue(result["suggested_pool"].startswith("2001:db8:1::"))

    def test_calculate_v6_too_small(self):
        with self.assertRaises(ValueError):
            calculate_subnet("2001:db8::/127")

    def test_parse_pool_v6(self):
        parsed = parse_pool("2001:db8:1::10-2001:db8:1::20", "2001:db8:1::/64")
        self.assertEqual(parsed["first"], "2001:db8:1::10")
        self.assertEqual(parsed["last"], "2001:db8:1::20")
        with self.assertRaises(ValueError):
            parse_pool("10.0.0.1-10.0.0.2", "2001:db8:1::/64")

    def test_v6_mutation_preserves_unknown_sections(self):
        original = json.dumps({"Dhcp4": {"subnet4": []}, "Dhcp6": {"subnet6": [], "custom-v6": {"keep": True}}})
        candidate = mutate_config(
            original,
            "create",
            subnet="2001:db8:10::/64",
            pool="2001:db8:10::10-2001:db8:10::100",
            options={"dns_servers": ["2001:4860:4860::8888"], "domain_name": "lab.example"},
            family=6,
        )
        parsed = json.loads(candidate)
        self.assertEqual(parsed["Dhcp6"]["custom-v6"], {"keep": True})
        self.assertEqual(parsed["Dhcp4"], {"subnet4": []})
        entry = parsed["Dhcp6"]["subnet6"][0]
        self.assertEqual(entry["subnet"], "2001:db8:10::/64")
        self.assertEqual(entry["pools"][0]["pool"], "2001:db8:10::10-2001:db8:10::100")
        self.assertIn("dns-servers", [option["name"] for option in entry["option-data"]])

    def test_v6_family_mismatch_rejected(self):
        original = json.dumps({"Dhcp6": {"subnet6": []}})
        with self.assertRaises(ValueError):
            mutate_config(original, "create", subnet="10.0.0.0/24", family=6)

    def test_v6_reservation_and_delete(self):
        content = json.dumps({"Dhcp6": {"subnet6": []}})
        content = mutate_config(content, "create", subnet="2001:db8:20::/64", family=6)
        content = mutate_config(
            content,
            "reservation",
            subnet="2001:db8:20::/64",
            reservation={"duid": "00:01:00:01:aa:bb:cc:dd:ee:ff", "ip_address": "2001:db8:20::5"},
            family=6,
        )
        subnet = list_subnets(content, 6)[0]
        self.assertEqual(subnet["reservations"][0]["duid"], "00:01:00:01:aa:bb:cc:dd:ee:ff")
        with self.assertRaises(ValueError):
            mutate_config(
                content,
                "reservation",
                subnet="2001:db8:20::/64",
                reservation={"duid": "00:01:00:01:aa:bb:cc:dd:ee:ff", "ip_address": "2001:db8:20::6"},
                family=6,
            )
        content = mutate_config(content, "delete", subnet="2001:db8:20::/64", family=6)
        self.assertEqual(list_subnets(content, 6), [])


class KeaV6AgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.config_file = base / "kea6.conf"
        cls.config_file.write_text(json.dumps({"Dhcp6": {"subnet6": [], "custom": {"preserve": True}}}), encoding="utf-8")
        cls.settings = replace(
            agent_settings,
            socket_path=str(base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            log_path=str(base / "agent.log"),
            config_paths={"kea6": str(cls.config_file)},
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

    def test_agent_v6_flow(self):
        calculated = agent_client.call_agent("dhcp.kea.calculate", {"subnet": "2001:db8:30::/64"})
        self.assertEqual(calculated["family"], "ipv6")

        detected = agent_client.call_agent("dhcp.kea6.detect")
        self.assertIn("backend", detected)

        created = agent_client.call_agent(
            "dhcp.kea.subnet.create",
            {"subnet": "2001:db8:30::/64", "pool": "2001:db8:30::10-2001:db8:30::50", "family": 6},
        )
        self.assertIn("backup_id", created)
        self.assertEqual(created["family"], 6)
        config = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(config["Dhcp6"]["subnet6"][0]["subnet"], "2001:db8:30::/64")
        self.assertEqual(config["Dhcp6"]["custom"], {"preserve": True})

        rollback = agent_client.call_agent("config.rollback", {"backup_id": created["backup_id"]})
        self.assertTrue(rollback["rolled_back"])
        self.assertEqual(json.loads(self.config_file.read_text(encoding="utf-8"))["Dhcp6"]["subnet6"], [])

    def test_v6_leases(self):
        lease_file = Path(self.settings.staging_dir).parent / "leases6.csv"
        lease_file.write_text('lease 2001:db8:30::10 {\n  hwaddr 00:01:02:03:04:05;\n}\n', encoding="utf-8")
        result = agent_client.call_agent("dhcp.kea.leases", {"family": 6, "lease_file": str(lease_file)})
        self.assertEqual(result["family"], 6)
        self.assertEqual(result["leases"][0]["address"], "2001:db8:30::10")
