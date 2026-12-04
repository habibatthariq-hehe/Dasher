import json
import os
import socket
import stat
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import backend.app.services.agent_client as agent_client
from backend.app.agent.core.config import agent_settings
from backend.app.agent.ipc.protocol import AgentRequest
from backend.app.agent.ipc.server import AgentServer
from backend.app.agent.operations import handlers


def raw_call(path: str, payload: bytes) -> dict:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(5)
        connection.connect(path)
        connection.sendall(payload + b"\n")
        buffer = bytearray()
        while b"\n" not in buffer:
            chunk = connection.recv(4096)
            if not chunk:
                break
            buffer.extend(chunk)
    return json.loads(bytes(buffer.split(b"\n", 1)[0]))


class AgentIPCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = Path(cls.temporary.name)
        cls.config_file = base / "kea-test.conf"
        cls.config_file.write_text('{"DHCPv4": {}}', encoding="utf-8")
        cls.settings = replace(
            agent_settings,
            socket_path=str(base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(base / "staging"),
            backup_dir=str(base / "backups"),
            log_path=str(base / "agent.log"),
            config_paths={"kea": str(cls.config_file)},
            max_request_bytes=65536,
            socket_timeout=3,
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

    def test_socket_permissions(self):
        mode = stat.S_IMODE(Path(self.settings.socket_path).stat().st_mode)
        self.assertEqual(mode, 0o660)

    def test_close_during_serve_does_not_raise(self):
        class FakeSocket:
            def __init__(self, server):
                self.server = server
                self.calls = 0

            def settimeout(self, value):
                self.calls += 1
                if self.calls >= 2:
                    self.server._socket = None

            def accept(self):
                raise socket.timeout()

        server = AgentServer(self.settings)
        server._socket = FakeSocket(server)
        server.serve_forever()

    def test_apply_staged_reloads_matching_service(self):
        with patch.object(handlers.transaction, "apply", return_value={"applied": True}), patch.object(
            handlers.kea, "_reload_kea", return_value="kea reload"
        ) as kea_reload, patch.object(handlers.isc, "_reload", return_value="isc reload") as isc_reload:
            results = {}
            for key, identifier in (("bind9", "x"), ("kea", "y"), ("isc", "z")):
                request = AgentRequest(
                    operation="config.apply.staged",
                    request_id=identifier,
                    parameters={"config": key, "candidate_id": "c"},
                )
                results[key] = handlers.dispatch(self.settings, request)
        self.assertEqual(results["bind9"]["reload"], "skipped: unsupported config")
        self.assertEqual(results["kea"]["reload"], "kea reload")
        self.assertEqual(results["isc"]["reload"], "isc reload")
        self.assertEqual(kea_reload.call_count, 1)
        self.assertEqual(isc_reload.call_count, 1)

    def test_ping(self):
        self.assertEqual(agent_client.call_agent("system.ping"), {"pong": True})

    def test_request_id_echo(self):
        request = json.dumps({"operation": "system.ping", "request_id": "test-123", "parameters": {}}).encode()
        response = raw_call(self.settings.socket_path, request)
        self.assertEqual(response["request_id"], "test-123")
        self.assertEqual(response["status"], "ok")

    def test_operation_allowlist(self):
        request = json.dumps({"operation": "delete-everything", "request_id": "x", "parameters": {}}).encode()
        response = raw_call(self.settings.socket_path, request)
        self.assertEqual(response["status"], "error")

    def test_oversized_request(self):
        payload = b'{"operation":"system.ping","request_id":"x","parameters":{"data":"' + b"a" * 70000 + b'"}}'
        response = raw_call(self.settings.socket_path, payload)
        self.assertEqual(response["code"], "request_too_large")

    def test_peer_identity_enforced(self):
        base = Path(self.settings.staging_dir).parent
        settings = replace(self.settings, socket_path=str(base / "deny.sock"), backend_uid=os.getuid() + 1)
        with AgentServer(settings) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            request = json.dumps({"operation": "system.ping", "request_id": "x", "parameters": {}}).encode()
            response = raw_call(settings.socket_path, request)
            server.close()
            thread.join(timeout=2)
        self.assertEqual(response["code"], "permission_denied")

    def test_stage_validate_apply_rollback(self):
        original = self.config_file.read_text(encoding="utf-8")
        staged = agent_client.call_agent(
            "config.stage",
            {"config": "kea", "content": '{"DHCPv4": {"subnet": "192.0.2.0/24"}}'},
        )
        candidate_id = staged["candidate_id"]
        self.assertEqual(len(candidate_id), 32)

        validated = agent_client.call_agent("config.validate", {"config": "kea", "candidate_id": candidate_id})
        self.assertTrue(validated["valid"])

        applied = agent_client.call_agent("config.apply", {"config": "kea", "candidate_id": candidate_id})
        self.assertTrue(applied["applied"])
        self.assertIn("192.0.2.0/24", self.config_file.read_text(encoding="utf-8"))

        rolled_back = agent_client.call_agent("config.rollback", {"backup_id": applied["backup_id"]})
        self.assertTrue(rolled_back["rolled_back"])
        self.assertEqual(self.config_file.read_text(encoding="utf-8"), original)

    def test_invalid_content_rejected(self):
        with self.assertRaises(agent_client.AgentError) as caught:
            agent_client.call_agent("config.stage", {"config": "kea", "content": "not json"})
        self.assertEqual(caught.exception.code, "invalid_parameters")

    def test_audit_log(self):
        agent_client.call_agent("system.ping")
        records = [json.loads(line) for line in Path(self.settings.log_path).read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(record["operation"] == "system.ping" for record in records))
        self.assertTrue(all(record["peer"]["uid"] == os.getuid() for record in records))
