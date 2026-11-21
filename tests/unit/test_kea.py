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
from backend.app.agent.operations.kea_config import (
    calculate_subnet,
    list_subnets,
    mutate_config,
    parse_pool,
)


class KeaConfigTest(unittest.TestCase):
    def test_calculate_subnet(self):
        result = calculate_subnet("192.168.10.0/24")
        self.assertEqual(result["network"], "192.168.10.0")
        self.assertEqual(result["netmask"], "255.255.255.0")
        self.assertEqual(result["broadcast"], "192.168.10.255")
        self.assertEqual(result["prefixlen"], 24)
        self.assertEqual(result["first_host"], "192.168.10.1")
        self.assertEqual(result["last_host"], "192.168.10.254")
        self.assertEqual(result["suggested_pool"], "192.168.10.26-192.168.10.254")
        self.assertEqual(result["gateway_suggestion"], "192.168.10.1")

    def test_calculate_invalid(self):
        for value in ["999.1.1.1/24", "10.0.0.0/31", "2001:db8::/127"]:
            with self.assertRaises(ValueError):
                calculate_subnet(value)

    def test_parse_pool(self):
        self.assertEqual(parse_pool("10.0.0.10 - 10.0.0.20", "10.0.0.0/24"), {"first": "10.0.0.10", "last": "10.0.0.20"})
        with self.assertRaises(ValueError):
            parse_pool("10.1.0.10-10.1.0.20", "10.0.0.0/24")

    def test_mutation_preserves_unknown_config(self):
        original = json.dumps({
            "Dhcp4": {
                "interfaces-config": {"interfaces": ["eth0"]},
                "subnet4": [],
                "custom-unknown": {"keep": True},
            },
            "DhcpDns": {"value": 42},
        })
        candidate = mutate_config(
            original,
            action="create",
            subnet="192.168.50.0/24",
            pool="192.168.50.10-192.168.50.100",
            options={"routers": ["192.168.50.1"], "dns_servers": ["1.1.1.1"], "domain_name": "lab.local"},
        )
        parsed = json.loads(candidate)
        self.assertEqual(parsed["Dhcp4"]["custom-unknown"], {"keep": True})
        self.assertEqual(parsed["DhcpDns"], {"value": 42})
        entry = parsed["Dhcp4"]["subnet4"][0]
        self.assertEqual(entry["subnet"], "192.168.50.0/24")
        self.assertEqual(entry["pools"][0]["pool"], "192.168.50.10-192.168.50.100")
        self.assertIn("routers", [option["name"] for option in entry["option-data"]])

    def test_mutation_update_delete_and_reservation(self):
        content = json.dumps({"Dhcp4": {"subnet4": []}})
        content = mutate_config(content, action="create", subnet="10.10.0.0/24", pool="10.10.0.5-10.10.0.50")
        content = mutate_config(content, action="update", subnet="10.10.0.0/24", pool="10.10.0.10-10.10.0.60")
        content = mutate_config(content, action="reservation", subnet="10.10.0.0/24", reservation={"hw_address": "aa:bb:cc:dd:ee:ff", "ip_address": "10.10.0.20"})
        self.assertEqual(list_subnets(content)[0]["reservations"][0]["ip-address"], "10.10.0.20")
        with self.assertRaises(ValueError):
            mutate_config(content, action="reservation", subnet="10.10.0.0/24", reservation={"hw_address": "aa:bb:cc:dd:ee:ff", "ip_address": "10.10.0.21"})
        content = mutate_config(content, action="delete", subnet="10.10.0.0/24")
        self.assertEqual(list_subnets(content), [])


class KeaAgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.config_file = base / "kea.conf"
        cls.config_file.write_text(json.dumps({"Dhcp4": {"subnet4": [], "custom": {"preserve": True}}}), encoding="utf-8")
        cls.settings = replace(
            agent_settings,
            socket_path=str(base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            log_path=str(base / "agent.log"),
            config_paths={"kea": str(cls.config_file)},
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

    def test_agent_kea_flow(self):
        calculated = agent_client.call_agent("dhcp.kea.calculate", {"subnet": "172.16.0.0/24"})
        self.assertEqual(calculated["suggested_pool"], "172.16.0.26-172.16.0.254")

        created = agent_client.call_agent(
            "dhcp.kea.subnet.create",
            {"subnet": "172.16.0.0/24", "pool": "172.16.0.50-172.16.0.100", "routers": ["172.16.0.1"]},
        )
        self.assertIn("backup_id", created)
        config = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(config["Dhcp4"]["subnet4"][0]["subnet"], "172.16.0.0/24")
        self.assertEqual(config["Dhcp4"]["custom"], {"preserve": True})

        backup = agent_client.call_agent("config.rollback", {"backup_id": created["backup_id"]})
        self.assertTrue(backup["rolled_back"])
        self.assertEqual(json.loads(self.config_file.read_text(encoding="utf-8"))["Dhcp4"]["subnet4"], [])
