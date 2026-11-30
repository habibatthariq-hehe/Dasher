import os
import subprocess
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import backend.app.services.agent_client as agent_client
from backend.app.agent.core.config import agent_settings
from backend.app.agent.ipc.server import AgentServer
from backend.app.agent.operations import bind9, bind9_zone


class Bind9ZoneTest(unittest.TestCase):
    def test_record_validation(self):
        self.assertEqual(bind9_zone.validate_record("www", "A", "192.0.2.10")["type"], "A")
        self.assertEqual(bind9_zone.validate_record("@", "MX", "10 mail.example.com.")["type"], "MX")
        for name, rtype, value in [
            ("bad..name", "A", "192.0.2.1"),
            ("www", "A", "999.1.1.1"),
            ("www", "CNAME", "target.example.com"),
            ("www", "MX", "not-valid"),
            ("@" , "SRV", "x"),
        ]:
            with self.assertRaises(ValueError):
                bind9_zone.validate_record(name, rtype, value, "example.com")

    def test_serial_increments(self):
        content = "@ IN SOA ns.example.com. hostmaster.example.com. (\n  2026010101 ; serial\n  604800 ; refresh\n)\n"
        added = bind9_zone.add_record(content, "example.com", "www", "A", "192.0.2.10")
        self.assertIn("2026010102 ; serial", added)
        self.assertIn("www 3600 IN A 192.0.2.10", added)

    def test_duplicate_and_conflict_detection(self):
        content = "@ IN SOA ns.example.com. hostmaster.example.com. (\n  1 ; serial\n)\nwww 3600 IN A 192.0.2.10\n"
        with self.assertRaises(ValueError):
            bind9_zone.add_record(content, "example.com", "www", "A", "192.0.2.10")
        with self.assertRaises(ValueError):
            bind9_zone.add_record(content, "example.com", "www", "A", "192.0.2.11")

    def test_parse_and_update_delete(self):
        content = "$ORIGIN example.com.\n$TTL 3600\n@ IN SOA ns hostmaster (\n 1 ; serial\n)\nwww 300 IN A 192.0.2.10\nmail 300 IN A 192.0.2.20\n"
        parsed = bind9_zone.parse_zone(content)
        self.assertEqual(parsed["serial"], 1)
        self.assertEqual(len(parsed["records"]), 2)
        updated = bind9_zone.update_record(content, "example.com", "www", "A", "192.0.2.30", 300)
        self.assertIn("192.0.2.30", updated)
        self.assertIn("1" , bind9_zone.parse_zone(updated)["records"][0]["value"])
        deleted = bind9_zone.delete_record(updated, "example.com", "www", "A")
        self.assertNotIn("192.0.2.30", deleted)

    def test_reverse_zone(self):
        self.assertEqual(bind9_zone.reverse_zone_name("10.20.0.0/24"), "0.20.10.in-addr.arpa")

    def test_unsupported_directives_preserved(self):
        content = "; top comment\n$ORIGIN example.com.\n$TTL 3600\n\n@ IN SOA ns hostmaster (\n 1 ; serial\n)\n"
        added = bind9_zone.add_record(content, "example.com", "txt", "TXT", "hello world")
        self.assertIn("; top comment", added)
        self.assertIn('txt 3600 IN TXT hello world', added)


class CheckzoneTempFileTest(unittest.TestCase):
    def test_temp_file_removed_after_validation(self):
        with tempfile.TemporaryDirectory() as base:
            settings = replace(agent_settings, staging_dir=base)
            content = "$ORIGIN example.com.\n$TTL 3600\n@ IN SOA ns hostmaster (\n 1 ; serial\n)\n"
            with patch.object(bind9.shutil, "which", return_value="/usr/sbin/named-checkzone"), patch.object(
                bind9.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "ok")
            ):
                result = bind9._checkzone(settings, "example.com", content)
        self.assertTrue(result["valid"])
        self.assertEqual(list(Path(base).glob("zone-*.conf")), [])


class Bind9AgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.zone_dir = base / "zones"
        cls.zone_dir.mkdir()
        cls.conf = base / "named.conf"
        cls.conf.write_text('zone "example.com" { type master; file "/etc/bind/zones/example.com.zone"; };\n', encoding="utf-8")
        cls.zone_file = cls.zone_dir / "example.com.zone"
        cls.zone_file.write_text(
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
            config_paths={"bind9": str(cls.conf)},
            zone_dir=str(cls.zone_dir),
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

    def test_status_zones_records(self):
        status = agent_client.call_agent("dns.bind9.status")
        self.assertIn("backend", status)
        zones = agent_client.call_agent("dns.bind9.zones")
        self.assertIn("example.com", [z["name"] for z in zones["zones"]])
        data = agent_client.call_agent("dns.bind9.zone", {"zone": "example.com"})
        self.assertGreaterEqual(data["serial"], 2026010101)
        self.assertGreaterEqual(len(data["records"]), 2)

    def test_preview_and_apply(self):
        preview = agent_client.call_agent(
            "dns.bind9.zone.preview",
            {"zone": "example.com", "name": "www", "record_type": "A", "value": "192.0.2.50", "action": "add"},
        )
        self.assertIn("candidate_id", preview)
        self.assertIn("192.0.2.50", preview["preview"])
        self.assertNotIn("192.0.2.50", self.zone_file.read_text())

        applied = agent_client.call_agent("dns.bind9.zone.apply", {"zone": "example.com", "candidate_id": preview["candidate_id"]})
        self.assertEqual(applied["zone"], "example.com")
        self.assertIn("192.0.2.50", self.zone_file.read_text())
        self.assertIn("2026010102 ; serial", self.zone_file.read_text())

    def test_status_both_ops(self):
        self.assertEqual(agent_client.call_agent("dns.bind9.detect")["backend"], "BIND9 DNS")
        self.assertEqual(agent_client.call_agent("dns.bind9.status")["backend"], "BIND9 DNS")

    def test_reverse_calculation(self):
        result = agent_client.call_agent("dns.bind9.calculate", {"network": "10.20.0.0/24"})
        self.assertEqual(result["reverse_zone"], "0.20.10.in-addr.arpa")
