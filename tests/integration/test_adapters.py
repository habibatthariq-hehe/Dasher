import os
import tempfile
import unittest
from pathlib import Path

import backend.app.services.agent_client as ac
from backend.app.core.config import settings as backend_settings
from tests.helpers import FIXTURES, IsolatedAgent


class AdapterIntegrationTest(unittest.TestCase):
    def test_kea_v4_and_v6_against_fixtures(self):
        with IsolatedAgent({
            "kea": (FIXTURES / "kea_dhcp4.json").read_text(),
            "kea6": (FIXTURES / "kea_dhcp6.json").read_text(),
        }) as agent:
            v4 = agent.call("dhcp.kea.subnets", {"family": 4})
            v6 = agent.call("dhcp.kea.subnets", {"family": 6})
            self.assertEqual(v4["subnets"][0]["subnet"], "10.0.0.0/24")
            self.assertEqual(v6["subnets"][0]["subnet"], "2001:db8:1::/64")

    def test_isc_v4_and_v6_against_fixtures(self):
        with IsolatedAgent({
            "isc": (FIXTURES / "isc_dhcpd.conf").read_text(),
            "isc6": (FIXTURES / "isc_dhcpd6.conf").read_text(),
        }) as agent:
            v4 = agent.call("dhcp.isc.subnets", {"family": 4})
            v6 = agent.call("dhcp.isc.subnets", {"family": 6})
            self.assertEqual(v4["subnets"][0]["subnet"], "192.168.1.0")
            self.assertEqual(v6["subnets"][0]["subnet"], "2001:db8:2::/64")

    def test_bind9_zone_against_fixture(self):
        with IsolatedAgent({"bind9": 'zone "example.com" { type master; };'}) as agent:
            zone_dir = Path(agent.settings.zone_dir)
            zone_dir.mkdir(parents=True, exist_ok=True)
            (zone_dir / "example.com.zone").write_text((FIXTURES / "bind9_zone.txt").read_text())
            zones = agent.call("dns.bind9.zones")
            self.assertIn("example.com", [item["name"] for item in zones["zones"]])
            data = agent.call("dns.bind9.zone", {"zone": "example.com"})
            self.assertEqual(data["serial"], 2026010101)


class BackupRestoreIntegrationTest(unittest.TestCase):
    def test_full_cycle_via_agent(self):
        with IsolatedAgent({"kea": (FIXTURES / "kea_dhcp4.json").read_text()}) as agent:
            original = (agent.base / "kea.conf").read_text()
            preview = agent.call("dhcp.kea.subnet.preview", {"subnet": "172.20.0.0/24", "family": 4})
            self.assertNotIn("172.20.0.0/24", (agent.base / "kea.conf").read_text())
            applied = agent.call("config.apply.staged", {"config": "kea", "candidate_id": preview["candidate_id"]})
            self.assertIn("172.20.0.0/24", (agent.base / "kea.conf").read_text())
            rollback = agent.call("config.rollback", {"backup_id": applied["backup_id"]})
            self.assertTrue(rollback["rolled_back"])
            self.assertEqual((agent.base / "kea.conf").read_text(), original)


class AgentIPCIntegrationTest(unittest.TestCase):
    def test_peer_identity_and_allowlist(self):
        with IsolatedAgent({"kea": (FIXTURES / "kea_dhcp4.json").read_text()}) as agent:
            self.assertTrue(agent.call("system.ping")["pong"])
            with self.assertRaises(ac.AgentError):
                agent.call("shell.exec", {"command": "id"})

    def test_audit_log_records_operations(self):
        with IsolatedAgent({"kea": (FIXTURES / "kea_dhcp4.json").read_text()}) as agent:
            agent.call("system.ping")
            log = (agent.base / "agent.log").read_text()
            self.assertIn('"operation":"system.ping"', log)
            self.assertIn('"result":"success"', log)


class DatabaseMigrationIntegrationTest(unittest.TestCase):
    def test_migrations_create_all_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "test.db"
            os.environ["DASHER_DB_PATH"] = str(db_path)
            try:
                from backend.app.core.database import get_engine, init_database
                init_database()
                engine = get_engine()
                inspector = __import__("sqlalchemy").inspect(engine)
                tables = set(inspector.get_table_names())
                expected = {"users", "sessions", "service_instances", "configuration_backups", "operations", "audit_logs", "settings"}
                self.assertTrue(expected.issubset(tables), f"missing: {expected - tables}")
            finally:
                os.environ["DASHER_DB_PATH"] = backend_settings.db_path
