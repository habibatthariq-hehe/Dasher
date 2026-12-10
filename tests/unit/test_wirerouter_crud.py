import json
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.agent.operations import wireguard
from backend.app.agent.operations.wirerouter_crud import (
    _apply_syncconf,
    _verify,
    genkey,
    validate_allowed_ips,
    validate_cidr,
    validate_endpoint,
    validate_interface_name,
    validate_keepalive,
    validate_key,
    validate_optional_key,
    validate_port,
    wireguard_dir,
)

KEY_A = "A" * 43 + "="
KEY_B = "B" * 43 + "="


def _completed(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class ValidationTest(unittest.TestCase):
    def test_interface_name(self):
        for good in ("wg0", "wg-home", "wg_test", "a.b", "x=y+z", "wg" + "a" * 13):
            validate_interface_name(good)
        for bad in ("", "a" * 16, "wg/0", "wg 0", "..", "wg..0", "all", "default", "ALL", "wg;rm", "wg\nx", "wg0/eth"):
            with self.assertRaises(ValueError, msg=bad):
                validate_interface_name(bad)

    def test_key(self):
        validate_key(KEY_A, "k")
        for bad in ("", "short", KEY_A[:-1], KEY_A + "x", "!" * 43 + "=", KEY_A + " "):
            with self.assertRaises(ValueError, msg=bad):
                validate_key(bad, "k")
        self.assertIsNone(validate_optional_key(None, "k"))
        self.assertIsNone(validate_optional_key("", "k"))
        with self.assertRaises(ValueError):
            validate_optional_key("nope", "k")

    def test_cidr_and_allowed_ips(self):
        validate_cidr("10.0.0.1/24", "a")
        validate_cidr("fd00::1/64", "a")
        validate_cidr("0.0.0.0/0", "a")
        with self.assertRaises(ValueError):
            validate_cidr("10.0.0.1/33", "a")
        with self.assertRaises(ValueError):
            validate_cidr("notanip", "a")
        self.assertEqual(validate_allowed_ips(["10.0.0.2/32", "fd00::2/128"]), ["10.0.0.2/32", "fd00::2/128"])
        self.assertEqual(validate_allowed_ips([]), [])  # empty allowed_ips is valid
        with self.assertRaises(ValueError):
            validate_allowed_ips(["bad"])

    def test_port_and_keepalive(self):
        validate_port(1)
        validate_port(65535)
        validate_port(51820)
        for bad in (0, 65536, -1, 1.5, "x", None):
            with self.assertRaises(ValueError, msg=str(bad)):
                validate_port(bad)
        validate_keepalive(0)
        validate_keepalive(65535)
        for bad in (-1, 65536, 1.5, "x"):
            with self.assertRaises(ValueError, msg=str(bad)):
                validate_keepalive(bad)

    def test_endpoint(self):
        validate_endpoint("203.0.113.5:51820")
        validate_endpoint("example.com:51820")
        validate_endpoint("[fd00::1]:51820")
        self.assertIsNone(validate_endpoint(None))
        self.assertIsNone(validate_endpoint(""))
        for bad in ("nope", "host:", "host:0", "host:65536", ":51820", "host:port"):
            with self.assertRaises(ValueError, msg=bad):
                validate_endpoint(bad)


class KeygenTest(unittest.TestCase):
    def test_genkey_returns_distinct_44_char_keys(self):
        calls = {"n": 0}
        real_priv = "A" * 43 + "="

        def fake_run(argv, *a, **k):
            calls["n"] += 1
            if argv[0] == "wg" and argv[1] == "genkey":
                return _completed(stdout=real_priv + "\n")
            if argv[0] == "wg" and argv[1] == "pubkey":
                return _completed(stdout=KEY_B + "\n")
            return None

        with patch.object(wireguard, "_run", side_effect=fake_run):
            private, public = genkey()
        self.assertEqual(private, real_priv)
        self.assertEqual(public, KEY_B)
        self.assertNotEqual(private, public)
        validate_key(private, "private")
        validate_key(public, "public")

    def test_genkey_errors_when_wg_missing(self):
        with patch.object(wireguard, "_run", return_value=None):
            with self.assertRaises(Exception):
                genkey()


class ApplyTest(unittest.TestCase):
    def test_apply_syncconf_runs_strip_then_syncconf(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = X\n", encoding="utf-8")
            seen = {}

            def fake_run(argv, *a, **k):
                seen.setdefault("calls", []).append(argv)
                if argv[:2] == ["wg-quick", "strip"]:
                    return _completed(stdout="[Interface]\nPrivateKey = X\n")
                if argv[:2] == ["wg", "syncconf"]:
                    return _completed()
                return None

            with patch.object(wireguard, "_run", side_effect=fake_run):
                _apply_syncconf("wg0", conf)
            kinds = [c[:2] for c in seen["calls"]]
            self.assertIn(["wg-quick", "strip"], kinds)
            self.assertIn(["wg", "syncconf"], kinds)

    def test_apply_syncconf_raises_on_wg_failure(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\n", encoding="utf-8")
            with patch.object(wireguard, "_run", return_value=_completed(returncode=1, stderr="boom")):
                with self.assertRaises(Exception):
                    _apply_syncconf("wg0", conf)

    def test_apply_syncconf_raises_when_tooling_missing(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\n", encoding="utf-8")
            with patch.object(wireguard, "_run", return_value=None):
                with self.assertRaises(Exception):
                    _apply_syncconf("wg0", conf)

    def test_verify(self):
        with patch.object(wireguard, "_run", return_value=_completed(stdout="interface: wg0\n")):
            self.assertTrue(_verify("wg0"))
        with patch.object(wireguard, "_run", return_value=_completed(returncode=1)):
            self.assertFalse(_verify("wg0"))
        with patch.object(wireguard, "_run", return_value=None):
            self.assertFalse(_verify("wg0"))

    def test_wireguard_dir_default_and_env(self):
        class S:  # minimal settings stand-in
            wireguard_dir = None
        self.assertEqual(wireguard_dir(object()), "/etc/wireguard")


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------ Task 3: interface CRUD
from types import SimpleNamespace  # noqa: E402

from backend.app.agent.ipc.protocol import AgentError  # noqa: E402
from backend.app.agent.operations.wirerouter_crud import (  # noqa: E402
    interface_create,
    interface_delete,
    interface_update,
)


def _settings(d):
    return SimpleNamespace(wireguard_dir=str(d))


def _wg_mock_factory(priv=KEY_A, pub=KEY_B, fail_syncconf=False, fail_ip=False):
    def fake_run(argv, *a, **k):
        if argv[0] == "wg" and len(argv) > 1 and argv[1] == "genkey":
            return _completed(stdout=priv + "\n")
        if argv[0] == "wg" and len(argv) > 1 and argv[1] == "pubkey":
            return _completed(stdout=pub + "\n")
        if argv[:2] == ["wg-quick", "strip"]:
            return _completed(stdout="[Interface]\nPrivateKey = X\n")
        if argv[:2] == ["wg", "syncconf"]:
            return _completed(returncode=1, stderr="boom") if fail_syncconf else _completed()
        if argv[:2] == ["wg", "show"]:
            return _completed(stdout="interface: x\n")
        if argv[0] == "ip":
            if argv[1:3] == ["link", "show"]:
                return _completed(returncode=1)  # not present (removed)
            return _completed(returncode=1, stderr="ipfail") if fail_ip else _completed()
        return _completed()
    return fake_run


class InterfaceCrudTest(unittest.TestCase):
    def test_create_generates_key_writes_config_applies_no_private_key(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                res = interface_create(_settings(d), {"name": "wg0", "listen_port": 51820, "address": "10.0.0.1/24"})
            conf = Path(d) / "wg0.conf"
            self.assertTrue(conf.exists())
            text = conf.read_text(encoding="utf-8")
            self.assertIn("[Interface]", text)
            self.assertIn("PrivateKey = " + KEY_A, text)  # private key STORED in file
            self.assertIn("ListenPort = 51820", text)
            self.assertIn("Address = 10.0.0.1/24", text)
            self.assertEqual(res["interface_id"], "wg0")
            self.assertEqual(res["public_key"], KEY_B)  # public returned
            self.assertEqual(res["private_key_status"], "present")
            self.assertTrue(res["created"])
            blob = json.dumps(res).lower()
            self.assertNotIn(KEY_A.lower(), blob)  # NO private key in result
            self.assertNotIn("private key", blob)
            self.assertNotIn(KEY_A, blob)

    def test_create_duplicate_name_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "wg0.conf").write_text("[Interface]\nPrivateKey = X\n", encoding="utf-8")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(AgentError) as cm:
                    interface_create(_settings(d), {"name": "wg0"})
            self.assertEqual(cm.exception.code, "conflict")

    def test_create_invalid_name(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(ValueError):
                    interface_create(_settings(d), {"name": "bad/name"})

    def test_create_rollback_on_apply_failure(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory(fail_syncconf=True)):
                with self.assertRaises(AgentError):
                    interface_create(_settings(d), {"name": "wg0", "address": "10.0.0.1/24"})
            self.assertFalse((Path(d) / "wg0.conf").exists())  # no partial file

    def test_create_no_file_when_wg_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(wireguard, "_run", return_value=None):
                with self.assertRaises(Exception):
                    interface_create(_settings(d), {"name": "wg0"})
            self.assertFalse((Path(d) / "wg0.conf").exists())

    def test_update_preserves_private_key_and_unknown_applies(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = " + KEY_A + "\nListenPort = 51820\nFoo = bar\n", encoding="utf-8")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                res = interface_update(_settings(d), {"interface_id": "wg0", "listen_port": 51821, "address": "10.0.0.1/24", "mtu": 1420})
            text = conf.read_text(encoding="utf-8")
            self.assertIn("PrivateKey = " + KEY_A, text)
            self.assertIn("Foo = bar", text)
            self.assertIn("ListenPort = 51821", text)
            self.assertIn("MTU = 1420", text)
            self.assertTrue(res["updated"])
            self.assertNotIn(KEY_A, json.dumps(res))
            self.assertFalse((Path(d) / "wg0.conf.bak").exists())  # backup cleaned

    def test_update_unknown_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(AgentError) as cm:
                    interface_update(_settings(d), {"interface_id": "nope", "listen_port": 51820})
            self.assertEqual(cm.exception.code, "not_found")

    def test_update_rollback_on_apply_failure(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = " + KEY_A + "\nListenPort = 51820\n", encoding="utf-8")
            original = conf.read_text(encoding="utf-8")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory(fail_syncconf=True)):
                with self.assertRaises(AgentError):
                    interface_update(_settings(d), {"interface_id": "wg0", "listen_port": 51821})
            self.assertEqual(conf.read_text(encoding="utf-8"), original)  # restored

    def test_delete_removes_config_and_link(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = X\n", encoding="utf-8")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()) as m:
                res = interface_delete(_settings(d), {"interface_id": "wg0"})
            self.assertFalse(conf.exists())
            self.assertTrue(res["deleted"])
            self.assertTrue(any(c.args[0][:3] == ["ip", "link", "del"] for c in m.call_args_list))

    def test_delete_unknown_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(AgentError) as cm:
                    interface_delete(_settings(d), {"interface_id": "nope"})
            self.assertEqual(cm.exception.code, "not_found")


# ------------------------------------------------------------ Task 4: peer CRUD
from backend.app.agent.operations.wirerouter_crud import (  # noqa: E402
    peer_create,
    peer_delete,
    peer_update,
)

BASE_CONF = "[Interface]\nPrivateKey = " + KEY_A + "\nListenPort = 51820\n"


class PeerCrudTest(unittest.TestCase):
    def _mk(self, d, extra=""):
        conf = Path(d) / "wg0.conf"
        conf.write_text(BASE_CONF + extra, encoding="utf-8")
        return conf

    def test_peer_create_writes_applies_returns_no_secret(self):
        with tempfile.TemporaryDirectory() as d:
            conf = self._mk(d)
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                res = peer_create(_settings(d), {
                    "interface_id": "wg0", "public_key": KEY_B, "allowed_ips": ["10.0.0.2/32"],
                    "endpoint": "h:1", "persistent_keepalive": 25, "name": "site",
                    "preshared_key": "D" * 43 + "=",
                })
            text = conf.read_text(encoding="utf-8")
            self.assertIn("[Peer]", text)
            self.assertIn("PublicKey = " + KEY_B, text)
            self.assertIn("AllowedIPs = 10.0.0.2/32", text)
            self.assertIn("PresharedKey = " + "D" * 43 + "=", text)  # stored in file
            self.assertEqual(res["peer_id"], KEY_B)
            self.assertEqual(res["interface_id"], "wg0")
            self.assertTrue(res["created"])
            blob = json.dumps(res)
            self.assertNotIn("D" * 43 + "=", blob)  # preshared not returned
            self.assertNotIn(KEY_A, blob)  # private not returned
            self.assertNotIn("PresharedKey", blob)

    def test_peer_create_duplicate_public_key_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            self._mk(d, "\n[Peer]\nPublicKey = " + KEY_B + "\nAllowedIPs = 10.0.0.2/32\n")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(AgentError) as cm:
                    peer_create(_settings(d), {"interface_id": "wg0", "public_key": KEY_B, "allowed_ips": []})
            self.assertEqual(cm.exception.code, "conflict")

    def test_peer_create_unknown_interface_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(AgentError) as cm:
                    peer_create(_settings(d), {"interface_id": "nope", "public_key": KEY_B, "allowed_ips": []})
            self.assertEqual(cm.exception.code, "not_found")

    def test_peer_create_invalid_key_422(self):
        with tempfile.TemporaryDirectory() as d:
            self._mk(d)
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(ValueError):
                    peer_create(_settings(d), {"interface_id": "wg0", "public_key": "nope", "allowed_ips": []})

    def test_peer_create_empty_allowed_ips_ok(self):
        with tempfile.TemporaryDirectory() as d:
            conf = self._mk(d)
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                peer_create(_settings(d), {"interface_id": "wg0", "public_key": KEY_B, "allowed_ips": []})
            self.assertIn("PublicKey = " + KEY_B, conf.read_text(encoding="utf-8"))

    def test_peer_create_rollback_on_apply_failure(self):
        with tempfile.TemporaryDirectory() as d:
            conf = self._mk(d)
            original = conf.read_text(encoding="utf-8")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory(fail_syncconf=True)):
                with self.assertRaises(AgentError):
                    peer_create(_settings(d), {"interface_id": "wg0", "public_key": KEY_B, "allowed_ips": []})
            self.assertEqual(conf.read_text(encoding="utf-8"), original)

    def test_peer_update(self):
        with tempfile.TemporaryDirectory() as d:
            conf = self._mk(d, "\n[Peer]\nPublicKey = " + KEY_B + "\nAllowedIPs = 10.0.0.2/32\n")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                res = peer_update(_settings(d), {
                    "interface_id": "wg0", "peer_id": KEY_B, "endpoint": "h:2",
                    "allowed_ips": ["0.0.0.0/0"], "persistent_keepalive": 0, "preshared_key": "E" * 43 + "=",
                })
            text = conf.read_text(encoding="utf-8")
            self.assertIn("Endpoint = h:2", text)
            self.assertIn("AllowedIPs = 0.0.0.0/0", text)
            self.assertIn("PersistentKeepalive = 0", text)
            self.assertTrue(res["updated"])
            self.assertNotIn("E" * 43 + "=", json.dumps(res))

    def test_peer_update_public_key_immutable(self):
        with tempfile.TemporaryDirectory() as d:
            self._mk(d, "\n[Peer]\nPublicKey = " + KEY_B + "\nAllowedIPs = 10.0.0.2/32\n")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(ValueError):
                    peer_update(_settings(d), {"interface_id": "wg0", "peer_id": KEY_B, "public_key": "C" * 43 + "="})

    def test_peer_update_unknown_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            self._mk(d)
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(AgentError) as cm:
                    peer_update(_settings(d), {"interface_id": "wg0", "peer_id": KEY_B, "endpoint": "h:1"})
            self.assertEqual(cm.exception.code, "not_found")

    def test_peer_delete(self):
        with tempfile.TemporaryDirectory() as d:
            conf = self._mk(d, "\n[Peer]\nPublicKey = " + KEY_B + "\nAllowedIPs = 10.0.0.2/32\n")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                res = peer_delete(_settings(d), {"interface_id": "wg0", "peer_id": KEY_B})
            self.assertNotIn(KEY_B, conf.read_text(encoding="utf-8"))
            self.assertTrue(res["deleted"])

    def test_peer_delete_unknown_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            self._mk(d)
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(AgentError) as cm:
                    peer_delete(_settings(d), {"interface_id": "wg0", "peer_id": KEY_B})
            self.assertEqual(cm.exception.code, "not_found")

    def test_peer_name_preserved_and_unknown_keys_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            conf = self._mk(d, "\n# name=site\n[Peer]\nPublicKey = " + KEY_B + "\nAllowedIPs = 10.0.0.2/32\nWeird = keep\n")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                peer_update(_settings(d), {"interface_id": "wg0", "peer_id": KEY_B, "endpoint": "h:9"})
            text = conf.read_text(encoding="utf-8")
            self.assertIn("Weird = keep", text)
            self.assertIn("name=site", text)


# ------------------------------------------------------------ Task 5: allowlist + dispatch
from backend.app.agent.ipc.protocol import (
    ALLOWED_OPERATIONS,  # noqa: E402
    AgentRequest,  # noqa: E402
)
from backend.app.agent.operations.handlers import dispatch  # noqa: E402


class DispatchTest(unittest.TestCase):
    def _req(self, op, params=None):
        return AgentRequest(operation=op, request_id="x", parameters=params or {})

    def test_ops_allowlisted(self):
        for op in ("wirerouter.interface.create", "wirerouter.interface.update", "wirerouter.interface.delete",
                   "wirerouter.peer.create", "wirerouter.peer.update", "wirerouter.peer.delete"):
            self.assertIn(op, ALLOWED_OPERATIONS)
        self.assertIn("wirerouter.snapshot", ALLOWED_OPERATIONS)

    def test_invalid_op_rejected(self):
        with self.assertRaises(ValueError):
            AgentRequest(operation="wirerouter.interface.hack", request_id="x", parameters={})

    def test_dispatch_routes(self):
        import backend.app.agent.operations.wirerouter_crud as crud
        with patch.object(crud, "interface_create", return_value={"ok": 1}) as m, \
             patch.object(crud, "peer_create", return_value={"ok": 2}) as p:
            self.assertEqual(dispatch(object(), self._req("wirerouter.interface.create", {"name": "wg0"})), {"ok": 1})
            self.assertEqual(dispatch(object(), self._req("wirerouter.peer.create", {"interface_id": "wg0"})), {"ok": 2})
            m.assert_called_once()
            p.assert_called_once()

    def test_snapshot_still_works(self):
        with patch.object(wireguard, "snapshot", return_value={"available": True}) as s:
            self.assertEqual(dispatch(object(), self._req("wirerouter.snapshot")), {"available": True})
            s.assert_called_once()


# ------------------------------------------------------------ Task 7: REST CRUD + RBAC + audit
import os  # noqa: E402
import tempfile as _tempfile  # noqa: E402
from dataclasses import replace as _replace  # noqa: E402
from unittest.mock import patch as _patch  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

import backend.app.core.config as core_config  # noqa: E402
from backend.app.core.database import (  # noqa: E402
    SessionLocal,  # noqa: E402
    init_database,
    reset_engine,
)
from backend.app.main import app  # noqa: E402
from backend.app.models import AuditLog  # noqa: E402
from backend.app.services.agent_client import AgentError as AgentApiError  # noqa: E402

WR_DB = Path(_tempfile.gettempdir()) / "dasher-wirerouter-crud-test.db"
KEY_B = "B" * 43 + "="


def _snapshot_result(**over):
    base = {"available": True, "reason": None, "cores": [], "interfaces": [], "tunnels": [],
            "peers": [], "routes": [], "topology": {}, "failover": {}, "dashboard": {}}
    base.update(over)
    return base


class WireRouterApiCrudTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        WR_DB.unlink(missing_ok=True)
        os.environ["DASHER_DB_PATH"] = str(WR_DB)
        core_config.settings = _replace(core_config.settings, db_path=str(WR_DB))
        reset_engine()
        init_database()
        cls.client = TestClient(app)
        r = cls.client.post("/api/v1/auth/bootstrap", json={"username": "admin", "password": "AdminPass1234"})
        assert r.status_code == 200, r.text

    def _csrf(self):
        return self.client.cookies.get("dasher_csrf")

    def _hdr(self):
        return {"X-CSRF-Token": self._csrf()}

    def test_create_interface(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value={"interface_id": "wg0", "created": True, "public_key": KEY_B}) as m:
            r = self.client.post("/api/v1/wirerouter/interfaces", json={"name": "wg0", "listen_port": 51820}, headers=self._hdr())
        self.assertEqual(r.status_code, 201, r.text)
        self.assertTrue(r.json()["created"])
        self.assertNotIn("private_key", json.dumps(r.json()))
        self.assertEqual(m.call_args.args[0], "wirerouter.interface.create")

    def test_create_interface_invalid_422(self):
        r = self.client.post("/api/v1/wirerouter/interfaces", json={"name": "bad/name"}, headers=self._hdr())
        self.assertEqual(r.status_code, 422)

    def test_update_interface(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value={"interface_id": "wg0", "updated": True}):
            r = self.client.patch("/api/v1/wirerouter/interfaces/wg0", json={"listen_port": 51821}, headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["updated"])

    def test_delete_interface(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value={"interface_id": "wg0", "deleted": True}):
            r = self.client.delete("/api/v1/wirerouter/interfaces/wg0", headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["deleted"])

    def test_create_peer(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value={"peer_id": KEY_B, "created": True}) as m:
            r = self.client.post("/api/v1/wirerouter/interfaces/wg0/peers",
                                 json={"public_key": KEY_B, "allowed_ips": ["10.0.0.2/32"]}, headers=self._hdr())
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(m.call_args.args[0], "wirerouter.peer.create")
        params = m.call_args.args[1]
        self.assertEqual(params["interface_id"], "wg0")
        self.assertEqual(params["public_key"], KEY_B)
        self.assertNotIn("preshared_key", json.dumps(r.json()))

    def test_update_peer_and_delete_peer(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value={"peer_id": KEY_B, "updated": True}):
            r = self.client.patch(f"/api/v1/wirerouter/peers/{KEY_B}?interface_id=wg0",
                                  json={"endpoint": "h:1"}, headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        with _patch.object(wr, "call_agent", return_value={"peer_id": KEY_B, "deleted": True}):
            r = self.client.delete(f"/api/v1/wirerouter/peers/{KEY_B}?interface_id=wg0", headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)

    def test_agent_error_mapping_and_audit(self):
        import backend.app.api.v1.wirerouter as wr
        # 502
        with _patch.object(wr, "call_agent", side_effect=AgentApiError("agent_unavailable", "down")):
            r = self.client.post("/api/v1/wirerouter/interfaces", json={"name": "wg9"}, headers=self._hdr())
        self.assertEqual(r.status_code, 502)
        # 404 not_found
        with _patch.object(wr, "call_agent", side_effect=AgentApiError("not_found", "nope")):
            r = self.client.delete("/api/v1/wirerouter/interfaces/nope", headers=self._hdr())
        self.assertEqual(r.status_code, 404)
        # 409 conflict
        with _patch.object(wr, "call_agent", side_effect=AgentApiError("conflict", "dup")):
            r = self.client.post("/api/v1/wirerouter/interfaces", json={"name": "wg9"}, headers=self._hdr())
        self.assertEqual(r.status_code, 409)
        # 422 invalid_parameters
        with _patch.object(wr, "call_agent", side_effect=AgentApiError("invalid_parameters", "bad")):
            r = self.client.post("/api/v1/wirerouter/interfaces", json={"name": "wg9"}, headers=self._hdr())
        self.assertEqual(r.status_code, 422)

    def test_audit_written_wirerouter_prefix_no_secrets(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value={"peer_id": KEY_B, "created": True}):
            self.client.post("/api/v1/wirerouter/interfaces/wg0/peers",
                             json={"public_key": KEY_B, "preshared_key": "D" * 43 + "=", "allowed_ips": []},
                             headers=self._hdr())
        db = SessionLocal()
        try:
            rows = db.query(AuditLog).filter(AuditLog.action.like("wirerouter.%")).all()
            actions = {r.action for r in rows}
            self.assertIn("wirerouter.peer.create", actions)
            blob = json.dumps([{c.name: getattr(r, c.name) for c in r.__table__.columns} for r in rows], default=str)
            self.assertNotIn("D" * 43 + "=", blob)  # no preshared in audit
            self.assertNotIn("preshared_key", blob)
        finally:
            db.close()

    def test_viewer_forbidden_unauthenticated_401_csrf_403(self):
        import backend.app.api.v1.wirerouter as wr
        # unauthenticated
        anon = TestClient(app)
        r = anon.post("/api/v1/wirerouter/interfaces", json={"name": "wg0"}, headers={"X-CSRF-Token": "x"})
        self.assertEqual(r.status_code, 401)
        # create viewer
        with _patch.object(wr, "call_agent", return_value=_snapshot_result()):
            csrf = self._csrf()
            self.client.post("/api/v1/auth/users?role=Viewer", json={"username": "wview", "password": "ViewerPass123"},
                             headers={"X-CSRF-Token": csrf})
        viewer = TestClient(app)
        viewer.post("/api/v1/auth/login", json={"username": "wview", "password": "ViewerPass123"})
        vc = viewer.cookies.get("dasher_csrf")
        with _patch.object(wr, "call_agent", return_value={"created": True}):
            r = viewer.post("/api/v1/wirerouter/interfaces", json={"name": "wg0"}, headers={"X-CSRF-Token": vc})
        self.assertEqual(r.status_code, 403)  # Viewer forbidden
        # CSRF missing on admin cookie mutation
        with _patch.object(wr, "call_agent", return_value={"created": True}):
            r = self.client.post("/api/v1/wirerouter/interfaces", json={"name": "wg0"})  # no CSRF header
        self.assertEqual(r.status_code, 403)

    def test_start_stop_interface(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value={"interface_id": "wg0", "state": "up", "started": True}) as m:
            r = self.client.post("/api/v1/wirerouter/interfaces/wg0/start", headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(m.call_args.args[0], "wirerouter.interface.start")
        with _patch.object(wr, "call_agent", return_value={"interface_id": "wg0", "state": "down", "stopped": True}) as m:
            r = self.client.post("/api/v1/wirerouter/interfaces/wg0/stop", headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(m.call_args.args[0], "wirerouter.interface.stop")

    def test_settings_roundtrip_and_role_gate(self):
        import backend.app.api.v1.wirerouter as wr

        with _patch.object(wr, "call_agent", return_value={"forwarders_applied": ["1.1.1.1"], "changed": True}):
            r = self.client.patch("/api/v1/wirerouter/settings", json={
                "endpoint": "203.0.113.10:51820", "dns_primary": "10.8.0.1", "dns_forwarders": ["1.1.1.1"],
            }, headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        got = self.client.get("/api/v1/wirerouter/settings")
        self.assertEqual(got.status_code, 200, got.text)
        body = got.json()
        self.assertEqual(body["endpoint"], "203.0.113.10:51820")
        self.assertEqual(body["dns_primary"], "10.8.0.1")
        self.assertEqual(body["dns_forwarders"], ["1.1.1.1"])
        self.client.post("/api/v1/auth/users?role=Viewer", json={"username": "wview", "password": "ViewerPass123"},
                         headers={"X-CSRF-Token": self._csrf()})
        viewer = TestClient(app)
        viewer.post("/api/v1/auth/login", json={"username": "wview", "password": "ViewerPass123"})
        self.assertEqual(viewer.get("/api/v1/wirerouter/settings").status_code, 403)

    def test_client_profile_resolves_settings_and_audit_has_no_secret(self):
        import backend.app.api.v1.wirerouter as wr
        from backend.app.core.database import SessionLocal
        from backend.app.models import AuditLog

        self.client.patch("/api/v1/wirerouter/settings", json={
            "endpoint": "203.0.113.10:51820", "dns_primary": "10.8.0.1", "dns_secondary": "1.1.1.1",
        }, headers=self._hdr())
        profile = {
            "peer_public_key": KEY_B,
            "tunnel_addresses": ["10.8.0.2/32"],
            "client_config": "[Interface]\nPrivateKey = CLIENTSECRETKEY\nAddress = 10.8.0.2/32\n",
            "mode": "full",
        }
        with _patch.object(wr, "call_agent", return_value=profile) as m:
            r = self.client.post("/api/v1/wirerouter/client-profiles", json={
                "interface_id": "wg0", "name": "phone", "mode": "full",
            }, headers=self._hdr())
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        self.assertEqual(m.call_args.args[0], "wirerouter.client_profile.create")
        params = m.call_args.args[1]
        self.assertEqual(params["endpoint"], "203.0.113.10:51820")
        self.assertEqual(params["dns_servers"], ["10.8.0.1", "1.1.1.1"])
        self.assertEqual(params["persistent_keepalive"], 25)
        db = SessionLocal()
        try:
            rows = db.query(AuditLog).filter(AuditLog.action == "wirerouter.client_profile.create").all()
            self.assertTrue(rows)
            blob = json.dumps([{"a": row.action, "r": row.resource, "res": row.result} for row in rows])
            self.assertNotIn("CLIENTSECRETKEY", blob)
        finally:
            db.close()
        # per-request override wins over stored settings
        with _patch.object(wr, "call_agent", return_value=profile) as m:
            r = self.client.post("/api/v1/wirerouter/client-profiles", json={
                "interface_id": "wg0", "name": "phone", "mode": "split",
                "split_networks": ["192.168.7.0/24"], "endpoint": "198.51.100.9:51820", "behind_nat": False,
            }, headers=self._hdr())
        self.assertEqual(r.status_code, 201, r.text)
        params = m.call_args.args[1]
        self.assertEqual(params["endpoint"], "198.51.100.9:51820")
        self.assertNotIn("persistent_keepalive", params)

    def test_settings_forwarders_applied_via_agent_before_save(self):
        import backend.app.api.v1.wirerouter as wr

        with _patch.object(wr, "call_agent", return_value={"forwarders_applied": ["1.1.1.1"], "changed": True}) as m:
            r = self.client.patch("/api/v1/wirerouter/settings", json={
                "dns_primary": "10.8.0.1", "dns_secondary": "9.9.9.9", "dns_forwarders": ["1.1.1.1"],
            }, headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(m.call_args.args[0], "dns.bind9.forwarders.set")
        self.assertEqual(m.call_args.args[1], {"forwarders": ["1.1.1.1"]})

        with _patch.object(wr, "call_agent", side_effect=AgentApiError("invalid_parameters", "self forwarder")):
            r = self.client.patch("/api/v1/wirerouter/settings", json={"dns_forwarders": ["10.8.0.1"]}, headers=self._hdr())
        self.assertEqual(r.status_code, 422, r.text)
        got = self.client.get("/api/v1/wirerouter/settings").json()
        self.assertEqual(got["dns_forwarders"], ["1.1.1.1"])

    def test_backups_list_and_rollback(self):
        import backend.app.api.v1.wirerouter as wr

        entry = {"id": "20260101T000000-wg0-abcd1234", "created_at": "2026-01-01T00:00:00+00:00",
                 "action": "interface.update", "interface": "wg0", "resource": "wg0"}
        with _patch.object(wr, "call_agent", return_value={"backups": [entry]}) as m:
            r = self.client.get("/api/v1/wirerouter/backups")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["backups"][0]["id"], entry["id"])
        self.assertEqual(m.call_args.args[0], "wirerouter.rollback.list")

        with _patch.object(wr, "call_agent", return_value={"backup_id": entry["id"], "interface_id": "wg0", "rolled_back": True}) as m:
            r = self.client.post(f"/api/v1/wirerouter/backups/{entry['id']}/rollback", headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(m.call_args.args[0], "wirerouter.rollback.apply")
        self.assertEqual(m.call_args.args[1], {"backup_id": entry["id"]})

    def test_readonly_gets_still_work(self):
        import backend.app.api.v1.wirerouter as wr
        with _patch.object(wr, "call_agent", return_value=_snapshot_result(
                dashboard={"total_cores": 1}, cores=[], interfaces=[], tunnels=[], peers=[], routes=[],
                topology={}, failover={"state": "unknown"}, available=True, reason=None)):
            self.assertEqual(self.client.get("/api/v1/wirerouter/dashboard").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/wirerouter/cores").status_code, 200)

class ReviewFixesTest(unittest.TestCase):
    def test_empty_allowed_ips_omits_line_agent(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = " + KEY_A + "\n", encoding="utf-8")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                peer_create(_settings(d), {"interface_id": "wg0", "public_key": KEY_B, "allowed_ips": []})
            self.assertNotIn("AllowedIPs", conf.read_text(encoding="utf-8"))

    def test_interface_delete_no_wg_quick_down_and_502_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = X\n", encoding="utf-8")
            calls = []
            def fake(argv, *a, **k):
                calls.append(argv)
                if argv[:2] == ["wg", "show"]:
                    return _completed(stdout="interface: wg0\n")
                if argv[0] == "ip" and argv[1:3] == ["link", "del"]:
                    return _completed(returncode=1, stderr="fail")
                if argv[0] == "ip" and argv[1:3] == ["link", "show"]:
                    return _completed(returncode=1)
                if argv[:2] == ["wg-quick", "strip"]:
                    return _completed(stdout="[Interface]\nPrivateKey = X\n")
                return _completed()
            with patch.object(wireguard, "_run", side_effect=fake):
                with self.assertRaises(AgentError) as cm:
                    interface_delete(_settings(d), {"interface_id": "wg0"})
            self.assertEqual(cm.exception.code, "internal_error")
            self.assertNotIn(["wg-quick", "down", "wg0"], calls)
            self.assertTrue(any(c[:3] == ["ip", "link", "del"] for c in calls))
            self.assertTrue(conf.exists())  # restored

    def test_wg_quick_strip_failure_is_502_not_422(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = X\n", encoding="utf-8")
            def fake(argv, *a, **k):
                if argv[:2] == ["wg-quick", "strip"]:
                    return _completed(returncode=1, stderr="bad")
                return _completed()
            with patch.object(wireguard, "_run", side_effect=fake):
                with self.assertRaises(AgentError) as cm:
                    _apply_syncconf("wg0", conf)
            self.assertEqual(cm.exception.code, "internal_error")

    def test_peer_update_rejects_newline_and_hash_name(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = X\n[Peer]\nPublicKey = " + KEY_B + "\nAllowedIPs = 10.0.0.2/32\n", encoding="utf-8")
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                with self.assertRaises(ValueError):
                    peer_update(_settings(d), {"interface_id": "wg0", "peer_id": KEY_B, "name": "x\nAllowedIPs = 0.0.0.0/0"})

    def test_peer_create_preserves_mode_and_owner(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = X\n", encoding="utf-8")
            os.chmod(conf, 0o640)
            st0 = conf.stat()
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory()):
                peer_create(_settings(d), {"interface_id": "wg0", "public_key": KEY_B, "allowed_ips": []})
            st1 = conf.stat()
            self.assertEqual(stat.S_IMODE(st1.st_mode), 0o640)
            self.assertEqual(st1.st_uid, st0.st_uid)
            self.assertEqual(st1.st_gid, st0.st_gid)


# ------------------------------------------------------------ Task 3: lifecycle + routing
from backend.app.agent.operations.wirerouter_crud import (  # noqa: E402
    interface_start,
    interface_stop,
)


def _lifecycle_settings(d):
    return SimpleNamespace(
        wireguard_dir=str(Path(d) / "wireguard"),
        sysctl_conf=str(Path(d) / "sysctl.conf"),
        systemd_wants_dir=str(Path(d) / "wants"),
        wg_quick_service=str(Path(d) / "wg-quick@.service"),
    )


def _lifecycle_run_factory(kernel_up=True):
    base = _wg_mock_factory()

    def fake(argv, *a, **k):
        if argv[:2] == ["wg", "show"] and not kernel_up:
            return _completed(returncode=1, stderr="Unable to access interface")
        if argv[:3] == ["ip", "route", "show"]:
            return _completed(stdout="default via 203.0.113.1 dev eth0 proto dhcp\n")
        return base(argv, *a, **k)

    return fake


class InterfaceLifecycleTest(unittest.TestCase):
    def test_create_routing_enabled_writes_hooks_sidecar_and_boot_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                res = interface_create(settings, {
                    "name": "wg0", "listen_port": 51820, "address": "10.8.0.1/24",
                    "routing_enabled": True, "boot_persistent": True, "routes": ["192.168.30.0/24"],
                })
            text = (Path(settings.wireguard_dir) / "wg0.conf").read_text()
            self.assertIn("# dasher-wg", text)
            self.assertIn("192.168.30.0/24", text)
            self.assertTrue(res["routing_enabled"])
            self.assertTrue(res["boot_persistent_applied"])
            link = Path(settings.systemd_wants_dir) / "wg-quick@wg0.service"
            self.assertTrue(link.is_symlink())
            self.assertEqual(res["routes"], ["192.168.30.0/24"])
            self.assertEqual(res["egress"], "eth0")

    def test_update_disabling_routing_strips_hooks_and_boot_link(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_create(settings, {
                    "name": "wg0", "address": "10.8.0.1/24",
                    "routing_enabled": True, "boot_persistent": True, "routes": ["192.168.30.0/24"],
                })
                res = interface_update(settings, {
                    "interface_id": "wg0", "routing_enabled": False, "boot_persistent": False, "routes": [],
                })
            text = (Path(settings.wireguard_dir) / "wg0.conf").read_text()
            self.assertNotIn("# dasher-wg", text)
            self.assertFalse(res["routing_enabled"])
            self.assertFalse((Path(settings.systemd_wants_dir) / "wg-quick@wg0.service").exists())

    def test_start_stop_idempotent_and_unknown_interface(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            (Path(settings.wireguard_dir) / "wg0.conf").write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/24\n")
            calls = []
            factory = _lifecycle_run_factory(kernel_up=True)

            def recording(argv, *a, **k):
                calls.append(list(argv))
                return factory(argv, *a, **k)

            with patch.object(wireguard, "_run", side_effect=recording):
                started = interface_start(settings, {"interface_id": "wg0"})
                stopped = interface_stop(settings, {"interface_id": "wg0"})
            self.assertEqual(started["state"], "up")
            self.assertEqual(stopped["state"], "down")
            self.assertIn(["ip", "link", "set", "dev", "wg0", "down"], calls)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                with self.assertRaises(AgentError) as cm:
                    interface_start(settings, {"interface_id": "wg9"})
            self.assertEqual(cm.exception.code, "not_found")

    def test_peer_create_on_stopped_interface_is_config_only(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            (Path(settings.wireguard_dir) / "wg0.conf").write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/24\n")
            calls = []
            factory = _lifecycle_run_factory(kernel_up=False)

            def recording(argv, *a, **k):
                calls.append(list(argv))
                return factory(argv, *a, **k)

            with patch.object(wireguard, "_run", side_effect=recording):
                res = peer_create(settings, {"interface_id": "wg0", "public_key": KEY_B, "allowed_ips": ["10.8.0.2/32"]})
            self.assertTrue(res["created"])
            self.assertNotIn(["wg", "syncconf"], [c[:2] for c in calls])
            self.assertIn(KEY_B, (Path(settings.wireguard_dir) / "wg0.conf").read_text())

    def test_client_profile_full_mode_allocates_and_builds_config(self):
        from backend.app.agent.operations.wirerouter_crud import client_profile_create

        key_c = "C" * 43 + "="
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            conf = Path(settings.wireguard_dir) / "wg0.conf"
            conf.write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nListenPort = 51820\nAddress = 10.8.0.1/24, fd00:8::1/64\nMTU = 1420\n"
                "\n[Peer]\nPublicKey = " + key_c + "\nAllowedIPs = 10.8.0.2/32, fd00:8::2/128\n"
            )
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                res = client_profile_create(settings, {
                    "interface_id": "wg0", "name": "phone", "mode": "full",
                    "exclusions": ["192.168.30.0/24"], "endpoint": "203.0.113.10:51820",
                    "dns_servers": ["10.8.0.1", "1.1.1.1"], "persistent_keepalive": 25,
                })
            self.assertEqual(res["tunnel_addresses"], ["10.8.0.3/32", "fd00:8::3/128"])
            client = res["client_config"]
            self.assertIn(f"PrivateKey = {KEY_A}", client)
            self.assertIn("Address = 10.8.0.3/32, fd00:8::3/128", client)
            self.assertIn("DNS = 10.8.0.1, 1.1.1.1", client)
            self.assertIn("Endpoint = 203.0.113.10:51820", client)
            self.assertIn("PersistentKeepalive = 25", client)
            self.assertLess(client.index("192.168.30.0/24"), client.index("0.0.0.0/0"))
            self.assertIn("::/0", client)
            server_text = conf.read_text()
            self.assertIn("PublicKey = " + KEY_B, server_text)
            self.assertIn("# name=phone", server_text)
            self.assertNotIn(KEY_A, server_text.split("[Peer]")[-1].split("PublicKey = " + KEY_B)[-1])

    def test_client_profile_split_mode_exact_networks(self):
        from backend.app.agent.operations.wirerouter_crud import client_profile_create

        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            (Path(settings.wireguard_dir) / "wg0.conf").write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/24\n")
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                res = client_profile_create(settings, {
                    "interface_id": "wg0", "name": "laptop", "mode": "split",
                    "split_networks": ["192.168.7.0/24"], "endpoint": "203.0.113.10:51820",
                })
            self.assertIn("AllowedIPs = 192.168.7.0/24", res["client_config"])
            self.assertNotIn("0.0.0.0/0", res["client_config"])
            self.assertEqual(res["tunnel_addresses"], ["10.8.0.2/32"])

    def test_client_profile_validation_and_rollback(self):
        from backend.app.agent.operations.wirerouter_crud import client_profile_create

        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            conf = Path(settings.wireguard_dir) / "wg0.conf"
            original = "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/24\n"
            conf.write_text(original)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                with self.assertRaises(ValueError):
                    client_profile_create(settings, {"interface_id": "wg0", "name": "x", "mode": "disabled", "endpoint": "h:1"})
                with self.assertRaises(ValueError):
                    client_profile_create(settings, {"interface_id": "wg0", "name": "x", "mode": "full"})
            with patch.object(wireguard, "_run", side_effect=_wg_mock_factory(fail_syncconf=True)):
                with self.assertRaises(AgentError):
                    client_profile_create(settings, {
                        "interface_id": "wg0", "name": "x", "mode": "split",
                        "split_networks": ["192.168.7.0/24"], "endpoint": "h:51820",
                    })
            self.assertEqual(conf.read_text(), original)

    def test_dual_stack_create_splits_address_argv(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            calls = []
            factory = _lifecycle_run_factory()

            def recording(argv, *a, **k):
                calls.append(list(argv))
                return factory(argv, *a, **k)

            with patch.object(wireguard, "_run", side_effect=recording):
                interface_create(settings, {"name": "wg0", "address": "10.8.0.1/24, fd00:8::1/64"})
            self.assertIn(["ip", "address", "add", "10.8.0.1/24", "dev", "wg0"], calls)
            self.assertIn(["ip", "address", "add", "fd00:8::1/64", "dev", "wg0"], calls)
            self.assertFalse(any("10.8.0.1/24, fd00:8::1/64" in argv for argv in calls))

    def test_start_flushes_addresses_before_readding(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            (Path(settings.wireguard_dir) / "wg0.conf").write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/24\n")
            calls = []
            factory = _lifecycle_run_factory(kernel_up=True)

            def recording(argv, *a, **k):
                calls.append(list(argv))
                return factory(argv, *a, **k)

            with patch.object(wireguard, "_run", side_effect=recording):
                interface_start(settings, {"interface_id": "wg0"})
            flush_index = next(i for i, c in enumerate(calls) if c[:3] == ["ip", "address", "flush"])
            add_index = next(i for i, c in enumerate(calls) if c[:3] == ["ip", "address", "add"])
            self.assertLess(flush_index, add_index)

    def test_stopped_routing_interface_route_update_succeeds(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_create(settings, {
                    "name": "wg0", "address": "10.8.0.1/24", "routing_enabled": True, "routes": [],
                })

            def stopped_factory(argv, *a, **k):
                if argv[:2] == ["wg", "show"]:
                    return _completed(stdout="interface: wg0\n")
                if argv[:3] == ["ip", "link", "show"]:
                    return _completed(stdout="2: wg0: <POINTOPOINT> mtu 1420 qdisc noop state DOWN mode DEFAULT\n")
                if argv[:3] == ["ip", "route", "replace"]:
                    return _completed(returncode=1, stderr="Error: Device for nexthop is not up.")
                if argv[:3] == ["ip", "route", "show"]:
                    return _completed(stdout="default via 203.0.113.1 dev eth0 proto dhcp\n")
                return _lifecycle_run_factory()(argv, *a, **k)

            with patch.object(wireguard, "_run", side_effect=stopped_factory):
                res = interface_update(settings, {
                    "interface_id": "wg0", "routes": ["192.168.30.0/24"],
                })
            self.assertEqual(res["routes"], ["192.168.30.0/24"])
            self.assertIn("192.168.30.0/24", (Path(settings.wireguard_dir) / "wg0.conf").read_text())

    def test_delete_one_of_two_routing_interfaces_regenerates_ruleset(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_create(settings, {"name": "wg0", "address": "10.8.0.1/24", "routing_enabled": True})
                interface_create(settings, {"name": "wg1", "address": "10.9.0.1/24", "routing_enabled": True})
                interface_delete(settings, {"interface_id": "wg0"})
            ruleset = (Path(settings.wireguard_dir) / "dasher-wg.nft").read_text()
            self.assertIn('iifname "wg1"', ruleset)
            self.assertNotIn("wg0", ruleset)

    def test_operator_hook_survives_routing_enable_disable_via_update(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            conf = Path(settings.wireguard_dir) / "wg0.conf"
            conf.write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/24\n"
                "PostUp = /usr/local/bin/operator-hook.sh\n")
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_update(settings, {"interface_id": "wg0", "routing_enabled": True, "routes": ["192.168.30.0/24"]})
                enabled_text = conf.read_text()
                interface_update(settings, {"interface_id": "wg0", "routing_enabled": False, "routes": []})
                disabled_text = conf.read_text()
            self.assertIn("/usr/local/bin/operator-hook.sh", enabled_text)
            self.assertIn("# dasher-wg", enabled_text)
            self.assertIn("/usr/local/bin/operator-hook.sh", disabled_text)
            self.assertNotIn("# dasher-wg", disabled_text)

    def test_routes_without_routing_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                with self.assertRaises(ValueError):
                    interface_create(settings, {
                        "name": "wg0", "address": "10.8.0.1/24", "routes": ["192.168.30.0/24"],
                    })

    def test_allocation_skips_peer_subnet_and_exhaustion_is_conflict(self):
        from backend.app.agent.operations.wirerouter_crud import client_profile_create

        key_c = "C" * 43 + "="
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            conf = Path(settings.wireguard_dir) / "wg0.conf"
            conf.write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/24\n"
                "\n[Peer]\nPublicKey = " + key_c + "\nAllowedIPs = 10.8.0.0/25\n")
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                res = client_profile_create(settings, {
                    "interface_id": "wg0", "name": "phone", "mode": "split",
                    "split_networks": ["192.168.7.0/24"], "endpoint": "h:51820",
                })
            self.assertEqual(res["tunnel_addresses"], ["10.8.0.128/32"])

        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            conf = Path(settings.wireguard_dir) / "wg0.conf"
            conf.write_text(
                "[Interface]\nPrivateKey = " + KEY_A + "\nAddress = 10.8.0.1/30\n"
                "\n[Peer]\nPublicKey = " + key_c + "\nAllowedIPs = 10.8.0.2/32\n")
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                with self.assertRaises(AgentError) as cm:
                    client_profile_create(settings, {
                        "interface_id": "wg0", "name": "phone", "mode": "split",
                        "split_networks": ["192.168.7.0/24"], "endpoint": "h:51820",
                    })
            self.assertEqual(cm.exception.code, "conflict")

    def test_delete_stopped_routing_interface(self):
        with tempfile.TemporaryDirectory() as d:
            settings = _lifecycle_settings(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_create(settings, {
                    "name": "wg0", "address": "10.8.0.1/24", "routing_enabled": True, "routes": [],
                })
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory(kernel_up=False)):
                res = interface_delete(settings, {"interface_id": "wg0"})
            self.assertTrue(res["deleted"])
            self.assertFalse((Path(settings.wireguard_dir) / "wg0.conf").exists())
            self.assertFalse((Path(settings.wireguard_dir) / "wg0.dasher.json").exists())


class RetainedRollbackTest(unittest.TestCase):
    def _settings_with_backups(self, d):
        settings = _lifecycle_settings(d)
        settings.backup_dir = str(Path(d) / "backups")
        return settings

    def test_update_retains_backup_and_rollback_restores_listen_port(self):
        from backend.app.agent.operations.wirerouter_crud import rollback_apply, rollback_list

        with tempfile.TemporaryDirectory() as d:
            settings = self._settings_with_backups(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            conf = Path(settings.wireguard_dir) / "wg0.conf"
            conf.write_text("[Interface]\nPrivateKey = " + KEY_A + "\nListenPort = 51820\nAddress = 10.8.0.1/24\n")
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_update(settings, {"interface_id": "wg0", "listen_port": 51821})
                self.assertIn("ListenPort = 51821", conf.read_text())
                listed = rollback_list(settings)
                self.assertEqual(len(listed["backups"]), 1)
                entry = listed["backups"][0]
                self.assertEqual(entry["interface"], "wg0")
                self.assertEqual(entry["action"], "interface.update")
                self.assertNotIn("sidecar", entry)
                self.assertNotIn(KEY_A, json.dumps(listed))
                rollback_apply(settings, {"backup_id": entry["id"]})
            self.assertIn("ListenPort = 51820", conf.read_text())

    def test_rollback_unknown_and_traversal_rejected(self):
        from backend.app.agent.operations.wirerouter_crud import rollback_apply

        with tempfile.TemporaryDirectory() as d:
            settings = self._settings_with_backups(d)
            with self.assertRaises(ValueError):
                rollback_apply(settings, {"backup_id": "../Dasher.db"})
            with self.assertRaises(AgentError) as cm:
                rollback_apply(settings, {"backup_id": "20260101T000000000000Z-wg0-deadbeef"})
            self.assertEqual(cm.exception.code, "not_found")

    def test_rollback_to_routing_disabled_regenerates_datapath(self):
        from unittest.mock import Mock

        from backend.app.agent.operations import wirerouter_crud as crud
        from backend.app.agent.operations.wirerouter_crud import rollback_apply, rollback_list

        with tempfile.TemporaryDirectory() as d:
            settings = self._settings_with_backups(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_create(settings, {"name": "wg0", "address": "10.8.0.1/24", "boot_persistent": False})
                interface_update(settings, {"interface_id": "wg0", "routing_enabled": True, "routes": []})
                entry = rollback_list(settings)["backups"][0]
                spy = Mock(return_value={"egress": "eth0", "interfaces": []})
                with patch.object(crud, "_apply_datapath", side_effect=spy):
                    rollback_apply(settings, {"backup_id": entry["id"]})
            self.assertTrue(spy.called)

    def test_peer_backup_rollback_on_deleted_interface_conflicts(self):
        from backend.app.agent.operations.wirerouter_crud import rollback_apply, rollback_list

        with tempfile.TemporaryDirectory() as d:
            settings = self._settings_with_backups(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            conf = Path(settings.wireguard_dir) / "wg0.conf"
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_create(settings, {"name": "wg0", "address": "10.8.0.1/24", "boot_persistent": False})
                peer_create(settings, {"interface_id": "wg0", "public_key": KEY_B, "allowed_ips": ["10.8.0.2/32"]})
                peer_entry = rollback_list(settings)["backups"][0]
                interface_delete(settings, {"interface_id": "wg0"})
                with self.assertRaises(AgentError) as cm:
                    rollback_apply(settings, {"backup_id": peer_entry["id"]})
            self.assertEqual(cm.exception.code, "conflict")
            self.assertFalse(conf.exists())

    def test_rollback_corrupt_meta_is_internal_error(self):
        from backend.app.agent.operations.wirerouter_crud import _retained_dir, rollback_apply

        with tempfile.TemporaryDirectory() as d:
            settings = self._settings_with_backups(d)
            directory = _retained_dir(settings)
            directory.mkdir(parents=True)
            (directory / "badmeta.bak").write_text("[Interface]\n")
            (directory / "badmeta.json").write_text('["not", "a", "dict"]')
            with self.assertRaises(AgentError) as cm:
                rollback_apply(settings, {"backup_id": "badmeta"})
            self.assertEqual(cm.exception.code, "internal_error")

    def test_retain_prunes_to_twenty_per_interface(self):
        from backend.app.agent.operations.wirerouter_crud import _retain_backup, _retained_dir

        with tempfile.TemporaryDirectory() as d:
            settings = self._settings_with_backups(d)
            directory = _retained_dir(settings)
            directory.mkdir(parents=True)
            for i in range(21):
                stamp = f"20260101T0000{i:02d}000000Z-wg0-x{i:08d}"
                (directory / f"{stamp}.bak").write_text("[Interface]\n")
                (directory / f"{stamp}.json").write_text(json.dumps({"id": stamp, "interface": "wg0", "created_at": f"2026-01-01T00:00:{i:02d}+00:00"}))
            dummy = Path(d) / "dummy.bak"
            dummy.write_text("[Interface]\n")
            _retain_backup(settings, dummy, action="interface.update", interface="wg0")
            self.assertEqual(len(list(directory.glob("*-wg0-*.bak"))), 20)

    def test_delete_rollback_recreates_interface(self):
        from backend.app.agent.operations.wirerouter_crud import rollback_apply, rollback_list

        with tempfile.TemporaryDirectory() as d:
            settings = self._settings_with_backups(d)
            Path(settings.wireguard_dir).mkdir(parents=True)
            with patch.object(wireguard, "_run", side_effect=_lifecycle_run_factory()):
                interface_create(settings, {"name": "wg0", "address": "10.8.0.1/24", "boot_persistent": False})
                interface_delete(settings, {"interface_id": "wg0"})
                self.assertFalse((Path(settings.wireguard_dir) / "wg0.conf").exists())
                entry = rollback_list(settings)["backups"][0]
                rollback_apply(settings, {"backup_id": entry["id"]})
            self.assertTrue((Path(settings.wireguard_dir) / "wg0.conf").exists())
