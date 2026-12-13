import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from backend.app.agent.core.config import _json_list_env, agent_settings
from backend.app.agent.ipc.protocol import AgentRequest
from backend.app.agent.ipc.server import AgentServer
from backend.app.agent.operations import bind9, bind9_zone, handlers, isc, kea_config, transaction


class AgentBugfixesTest(unittest.TestCase):
    def test_apply_staged_isc6_and_dry_run(self):
        from backend.app.core.distro import isc_service_unit

        isc6_unit = isc_service_unit(6, agent_settings)
        settings = replace(agent_settings, service_units=frozenset({isc6_unit}))
        with patch.object(handlers.transaction, "apply", return_value={"applied": True}), patch.object(
            handlers.isc, "_reload", return_value="reload requested"
        ) as isc_reload, patch.object(
            handlers, "service_health", return_value={"unit": isc6_unit, "active": True}
        ) as health_mock:
            res = handlers.dispatch(
                settings,
                AgentRequest(operation="config.apply.staged", request_id="r1", parameters={"config": "isc6", "candidate_id": "c"}),
            )
        self.assertEqual(res["family"], 6)
        isc_reload.assert_called_once_with(settings, 6)
        health_mock.assert_called_once_with(settings, isc6_unit)

        with patch.object(handlers.transaction, "apply", return_value={"applied": False, "dry_run": True}), patch.object(
            handlers.kea, "_reload_kea"
        ) as kea_reload:
            dry_res = handlers.dispatch(
                settings,
                AgentRequest(
                    operation="config.apply.staged",
                    request_id="r2",
                    parameters={"config": "kea", "candidate_id": "c", "dry_run": True},
                ),
            )
        self.assertEqual(dry_res["reload"], "skipped: dry run")
        kea_reload.assert_not_called()

    def test_isc_native_validate_uses_temp_file_and_v6_flag(self):
        seen_cmds = []

        def fake_run(cmd, **kwargs):
            seen_cmds.append((cmd, Path(cmd[-1]).read_text(encoding="utf-8")))
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with patch.object(isc.shutil, "which", return_value="/usr/sbin/dhcpd"), patch.object(
            isc.subprocess, "run", side_effect=fake_run
        ):
            res = isc._native_validate("subnet6 2001:db8::/64 {\n}\n", 6)
        self.assertTrue(res["valid"])
        self.assertEqual(seen_cmds[0][0][1:4], ["-6", "-t", "-cf"])
        self.assertIn("subnet6 2001:db8::/64", seen_cmds[0][1])

        with self.assertRaises(ValueError):
            isc.dispatch_isc(
                agent_settings,
                AgentRequest(operation="dhcp.isc.subnet.preview", request_id="r3", parameters={"family": 6, "subnet": "2001:db8::/64"}),
            )

    def test_bind9_apply_rejects_traversal_and_delete_nested_braces(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            zone_dir = base / "zones"
            zone_dir.mkdir()
            zone_file = zone_dir / "example.com.zone"
            zone_file.write_text(
                "$ORIGIN example.com.\n$TTL 3600\n"
                "@ IN SOA ns1.example.com. hostmaster.example.com. ( 1 604800 86400 2419200 604800 )\n"
                "@ IN NS ns1.example.com.\n"
                "ns1 IN A 192.0.2.1\n",
                encoding="utf-8",
            )
            conf = base / "named.conf"
            conf.write_text(
                'zone "example.com" {\n  type master;\n  allow-transfer { 10.0.0.2; };\n  file "/etc/bind/zones/example.com.zone";\n};\n'
                'zone "keep.com" { type master; file "/etc/bind/zones/keep.com.zone"; };\n',
                encoding="utf-8",
            )
            settings = replace(
                agent_settings,
                staging_dir=str(base / "staging"),
                backup_dir=str(base / "backups"),
                config_paths={"bind9": str(conf)},
                zone_dir=str(zone_dir),
            )
            with self.assertRaises(ValueError):
                bind9.dispatch_bind9(
                    settings,
                    AgentRequest(operation="dns.bind9.zone.apply", request_id="r4", parameters={"zone": "example.com", "candidate_id": "../evil"}),
                )

            token = bind9_zone.adoption_token("zone", "example.com", bind9_zone._adoption_secret(settings))
            with patch.object(bind9, "_checkconf", return_value={"available": True, "valid": True, "message": "valid"}):
                res = bind9.dispatch_bind9(
                    settings,
                    AgentRequest(operation="dns.bind9.zone.delete", request_id="r5", parameters={"zone": "example.com", "adoption_token": token}),
                )
            self.assertTrue(res["named_conf_updated"])
            remaining = conf.read_text(encoding="utf-8")
            self.assertNotIn("example.com", remaining)
            self.assertNotIn("allow-transfer", remaining)
            self.assertIn('zone "keep.com"', remaining)

    def test_bind9_ns_in_zone_allowed_and_cname_rejected(self):
        ns = bind9_zone.validate_record("@", "NS", "ns1.example.com.", "example.com")
        self.assertEqual(ns["type"], "NS")
        cname_ok = bind9_zone.validate_record("www", "CNAME", "target.notexample.com.", "example.com")
        self.assertEqual(cname_ok["type"], "CNAME")
        with self.assertRaises(ValueError):
            bind9_zone.validate_record("www", "CNAME", "target.example.com.", "example.com")

    def test_kea_list_leases_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            lease_file = Path(tmp) / "kea-leases4.csv"
            lease_file.write_text(
                "address,hwaddr,client_id,valid_lifetime,expire,subnet_id,fqdn_fwd,fqdn_rev,hostname,state\n"
                "10.0.0.50,aa:bb:cc:dd:ee:ff,,3600,1700000000,1,0,0,host1,0\n",
                encoding="utf-8",
            )
            leases = kea_config.list_leases(str(lease_file))
            self.assertEqual(len(leases), 1)
            self.assertEqual(leases[0]["address"], "10.0.0.50")
            self.assertEqual(leases[0]["hwaddr"], "aa:bb:cc:dd:ee:ff")
            self.assertEqual(leases[0]["hostname"], "host1")

    def test_transaction_list_operations_excludes_staged_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = base / "kea.conf"
            cfg.write_text('{"Dhcp4": {"subnet4": []}}\n', encoding="utf-8")
            settings = replace(
                agent_settings,
                staging_dir=str(base / "staging"),
                backup_dir=str(base / "backups"),
                config_paths={"kea": str(cfg)},
            )
            transaction.stage(settings, {"config": "kea", "content": '{"Dhcp4": {"subnet4": []}}\n'})
            ops = transaction.list_operations(settings)
            self.assertEqual(len(ops), 1)
            self.assertIn("state", ops[0])

    def test_json_list_env_invalid_raises(self):
        with patch.dict(os.environ, {"DASHER_AGENT_UNITS": "not-json"}):
            with self.assertRaises(ValueError):
                _json_list_env("DASHER_AGENT_UNITS", ["a.service"])

    def test_audit_logs_actual_operation_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            settings = replace(
                agent_settings,
                backend_uid=os.getuid(),
                backend_gid=os.getgid(),
                backup_dir=str(base / "backups"),
                log_path=str(base / "agent.log"),
            )
            server = AgentServer(settings)

            class FakeConn:
                def __init__(self, payload: bytes):
                    self._chunks = [payload]
                    self.sent = b""

                def settimeout(self, _):
                    pass

                def recv(self, _):
                    return self._chunks.pop(0) if self._chunks else b""

                def sendall(self, data):
                    self.sent += data

                def close(self):
                    pass

            conn = FakeConn(json.dumps({"operation": "operations.get", "request_id": "req-err", "parameters": {"operation_id": "missing"}}).encode() + b"\n")
            with patch.object(server, "_peer_credentials", return_value=(1, os.getuid(), os.getgid())):
                server._handle_connection(conn)
            log_entry = json.loads((base / "agent.log").read_text(encoding="utf-8").strip())
            self.assertEqual(log_entry["operation"], "operations.get")
            self.assertEqual(log_entry["result"], "invalid_parameters")


class RhelDistroOperationsTest(unittest.TestCase):
    def test_isc_detect_reports_rhel_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "dhcpd.conf"
            conf.write_text("# empty\n")
            settings = replace(agent_settings, distro_family="rhel", config_paths={"isc": str(conf), "isc6": str(conf)})
            with patch.object(isc.shutil, "which", return_value=None):
                self.assertEqual(isc._detect(settings, 4)["service"], "dhcpd.service")
                self.assertEqual(isc._detect(settings, 6)["service"], "dhcpd6.service")


class SelinuxRestoreconTest(unittest.TestCase):
    def _run_restore(self, which_value, selinux_mounted):
        fake_fs = Path("/unused")
        with patch.object(bind9.shutil, "which", return_value=which_value), patch.object(
            bind9, "SELINUXFS", fake_fs
        ), patch.object(Path, "is_dir", return_value=selinux_mounted), patch.object(
            bind9.subprocess, "run"
        ) as run:
            bind9._restore_selinux_context(Path("/var/named/example.com.zone"))
        return run

    def test_restorecon_runs_when_selinux_mounted(self):
        run = self._run_restore("/usr/sbin/restorecon", True)
        run.assert_called_once()
        self.assertEqual(run.call_args[0][0], ["/usr/sbin/restorecon", "/var/named/example.com.zone"])

    def test_restorecon_skipped_without_selinux(self):
        run = self._run_restore("/usr/sbin/restorecon", False)
        run.assert_not_called()

    def test_restorecon_skipped_without_binary(self):
        run = self._run_restore(None, True)
        run.assert_not_called()
