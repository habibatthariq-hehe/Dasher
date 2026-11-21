import os
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

import backend.app.services.agent_client as agent_client
from backend.app.agent.core.config import agent_settings
from backend.app.agent.ipc.server import AgentServer
from backend.app.agent.operations import isc_config


class ISCConfigTest(unittest.TestCase):
    def test_calculate_v4_v6(self):
        v4 = isc_config.calculate_subnet("10.20.0.0/24", 4)
        v6 = isc_config.calculate_subnet("2001:db8:20::/64", 6)
        self.assertEqual(v4["family"], "ipv4")
        self.assertEqual(v4["usable_addresses"], 254)
        self.assertEqual(v6["family"], "ipv6")
        self.assertEqual(v6["usable_addresses"], 2**64)
        self.assertIn("-", v6["suggested_pool"])

    def test_list_subnets_v4_v6(self):
        content = (
            "ddns-update-style none;\n"
            "subnet 10.0.0.0 netmask 255.255.255.0 { range 10.0.0.10 10.0.0.20; }\n"
            "subnet6 2001:db8::/64 { range6 2001:db8::10 2001:db8::20; }\n"
            "# custom comment\n"
            "option custom code 222 = text;\n"
        )
        v4 = isc_config.list_subnets(content, 4)
        v6 = isc_config.list_subnets(content, 6)
        self.assertEqual(len(v4), 1)
        self.assertEqual(v4[0]["subnet"], "10.0.0.0")
        self.assertEqual(len(v6), 1)
        self.assertEqual(v6[0]["subnet"], "2001:db8::/64")

    def test_add_subnet_preserves_unmanaged_text(self):
        content = "# keep this comment\noption custom code 222 = text;\nsubnet 10.0.0.0 netmask 255.255.255.0 {\n  range 10.0.0.10 10.0.0.20;\n}\n"
        pool = isc_config.calculate_subnet("10.1.0.0/24", 4)["suggested_pool"]
        updated = isc_config.add_subnet(content, "10.1.0.0/24", pool, 4)
        self.assertIn("# keep this comment", updated)
        self.assertIn("option custom code 222 = text;", updated)
        self.assertIn("subnet 10.1.0.0 netmask 255.255.255.0 {", updated)
        self.assertIn("range 10.1.0.25 10.1.0.254;", updated)

    def test_delete_subnet_preserves_others(self):
        content = "subnet 10.0.0.0 netmask 255.255.255.0 { range 10.0.0.10 10.0.0.20; }\nsubnet 10.1.0.0 netmask 255.255.255.0 { range 10.1.0.10 10.1.0.20; }\n"
        updated = isc_config.delete_subnet(content, "10.0.0.0", 4)
        self.assertNotIn("subnet 10.0.0.0", updated)
        self.assertIn("subnet 10.1.0.0", updated)


class ISCAgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.c4 = base / "dhcpd.conf"
        cls.c6 = base / "dhcpd6.conf"
        cls.c4.write_text("# legacy\nsubnet 10.0.0.0 netmask 255.255.255.0 {\n  range 10.0.0.10 10.0.0.20;\n}\n", encoding="utf-8")
        cls.c6.write_text("# legacy v6\nsubnet6 2001:db8::/64 {\n  range6 2001:db8::10 2001:db8::20;\n}\n", encoding="utf-8")
        cls.settings = replace(
            agent_settings,
            socket_path=str(base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            log_path=str(base / "agent.log"),
            config_paths={"isc": str(cls.c4), "isc6": str(cls.c6)},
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

    def test_status_v4_v6_and_eol(self):
        v4 = agent_client.call_agent("dhcp.isc.status", {"family": 4})
        v6 = agent_client.call_agent("dhcp.isc.status", {"family": 6})
        self.assertEqual(v4["config_path"], str(self.c4))
        self.assertEqual(v6["config_path"], str(self.c6))
        self.assertTrue(v6["read_only"])
        self.assertTrue(v6["end_of_life"])

    def test_subnets_and_calculate(self):
        v4 = agent_client.call_agent("dhcp.isc.subnets", {"family": 4})
        v6 = agent_client.call_agent("dhcp.isc.subnets", {"family": 6})
        self.assertEqual(v4["subnets"][0]["subnet"], "10.0.0.0")
        self.assertEqual(v6["subnets"][0]["subnet"], "2001:db8::/64")
        calc = agent_client.call_agent("dhcp.isc.calculate", {"subnet": "2001:db8:30::/64", "family": 6})
        self.assertEqual(calc["usable_addresses"], 2**64)

    def test_preview_preserves_legacy_text(self):
        result = agent_client.call_agent("dhcp.isc.subnet.preview", {"subnet": "10.5.0.0/24", "family": 4})
        self.assertIn("candidate_id", result)
        self.assertIn("# legacy", result["preview"])
        self.assertIn("subnet 10.5.0.0 netmask 255.255.255.0 {", result["preview"])
