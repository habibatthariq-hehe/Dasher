import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

DB_PATH = Path(tempfile.gettempdir()) / "dasher-wirerouter-unittest.db"
DB_PATH.unlink(missing_ok=True)
os.environ["DASHER_DB_PATH"] = str(DB_PATH)

from dataclasses import replace

from fastapi.testclient import TestClient

import backend.app.core.config as core_config
from backend.app.core.database import init_database, reset_engine
from backend.app.main import app
from backend.app.services.agent_client import AgentError

WG_SAMPLE = """interface: wg0
  public key: PubKeyAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=
  private key: (hidden)
  listening port: 51820

peer: PeerKeyBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=
  endpoint: 203.0.113.5:51820
  allowed ips: 10.0.0.2/32, fd00::2/128
  latest handshake: 1 minutes, 5 seconds ago
  transfer: 2.50 KiB received, 1.25 MiB sent
  persistent keepalive: every 25 seconds

peer: PeerKeyCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=
  allowed ips: 10.0.0.3/32
  transfer: 0 bytes received, 0 bytes sent
"""

ADDR_SAMPLE = json.dumps([
    {
        "ifname": "wg0",
        "mtu": 1420,
        "flags": ["UP", "POINTOPOINT", "NOARP"],
        "operstate": "UNKNOWN",
        "addr_info": [{"family": "inet", "local": "10.0.0.1", "prefixlen": 24}],
    },
    {
        "ifname": "eth0",
        "mtu": 1500,
        "flags": ["UP", "BROADCAST"],
        "operstate": "UP",
        "addr_info": [{"family": "inet", "local": "192.168.1.10", "prefixlen": 24}],
    },
])

ROUTE_SAMPLE = json.dumps([
    {"dst": "10.0.0.0/24", "dev": "wg0", "metric": 0},
    {"dst": "default", "via": "10.0.0.1", "dev": "wg0", "metric": 50},
    {"dst": "192.168.1.0/24", "dev": "eth0", "metric": 0},
])


def _completed(stdout: str):
    from subprocess import CompletedProcess

    return CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def _fake_run(argv, *args, **kwargs):
    command = argv[0]
    if command == "wg":
        return _completed(WG_SAMPLE)
    if command == "ip":
        return _completed(ADDR_SAMPLE if "addr" in argv else ROUTE_SAMPLE)
    return None


class WireRouterSnapshotTest(unittest.TestCase):
    def test_parses_real_wireguard_state_without_private_keys(self):
        from backend.app.agent.operations import wireguard

        with patch.object(wireguard, "_run", side_effect=_fake_run), patch.object(
            wireguard, "_resolver_count", return_value=1
        ):
            snapshot = wireguard.snapshot(object())

        self.assertTrue(snapshot["available"])
        self.assertEqual(len(snapshot["interfaces"]), 1)
        interface = snapshot["interfaces"][0]
        self.assertEqual(interface["state"], "up")
        self.assertEqual(interface["listen_port"], 51820)
        self.assertEqual(interface["address"], "10.0.0.1/24")
        self.assertEqual(interface["mtu"], 1420)
        self.assertEqual(interface["peer_count"], 2)
        self.assertEqual(interface["private_key_status"], "present")
        self.assertNotIn("private key", json.dumps(snapshot).lower())

        peers = snapshot["peers"]
        self.assertEqual(peers[0]["state"], "connected")
        self.assertEqual(peers[0]["rx_bytes"], 2560)
        self.assertEqual(peers[0]["tx_bytes"], 1310720)
        self.assertEqual(peers[0]["persistent_keepalive"], 25)
        self.assertEqual(peers[0]["handshake_age"], 65)
        self.assertEqual(peers[0]["allowed_ips"], ["10.0.0.2/32", "fd00::2/128"])
        self.assertEqual(peers[1]["state"], "never_connected")
        self.assertEqual(peers[1]["rx_bytes"], 0)

        self.assertEqual(len(snapshot["tunnels"]), 1)
        self.assertEqual(snapshot["tunnels"][0]["state"], "active")
        self.assertEqual(len(snapshot["routes"]), 2)
        default = next(route for route in snapshot["routes"] if route["is_primary"])
        self.assertEqual(default["metric"], 50)
        self.assertEqual(default["gateway"], "10.0.0.1")

        self.assertEqual(len(snapshot["cores"]), 1)
        self.assertEqual(snapshot["topology"]["nodes"][0]["type"], "core")
        self.assertEqual(len(snapshot["topology"]["links"]), 2)
        self.assertEqual(snapshot["failover"]["state"], "unknown")

        dashboard = snapshot["dashboard"]
        self.assertEqual(dashboard["total_cores"], 1)
        self.assertEqual(dashboard["active_interfaces"], 1)
        self.assertEqual(dashboard["total_peers"], 2)
        self.assertEqual(dashboard["connected_peers"], 1)
        self.assertEqual(dashboard["rx_bytes"], 2560)
        self.assertEqual(dashboard["routing_health"], "healthy")
        self.assertEqual(dashboard["dns_health"], "unknown")

    def test_snapshot_operation_is_allowed_over_ipc(self):
        from backend.app.agent.operations import wireguard
        from tests.helpers import IsolatedAgent

        with IsolatedAgent() as agent, patch.object(
            wireguard, "_run", side_effect=_fake_run
        ), patch.object(wireguard, "_resolver_count", return_value=1):
            result = agent.call("wirerouter.snapshot")

        self.assertTrue(result["available"])
        self.assertEqual(result["dashboard"]["total_cores"], 1)
        self.assertEqual(len(result["peers"]), 2)

    def test_missing_wireguard_tooling_reports_unavailable(self):
        from backend.app.agent.operations import wireguard

        with patch.object(wireguard, "_run", return_value=None), patch.object(
            wireguard, "_resolver_count", return_value=None
        ):
            snapshot = wireguard.snapshot(object())

        self.assertFalse(snapshot["available"])
        self.assertEqual(snapshot["reason"], "WireGuard tooling is not installed")
        self.assertEqual(snapshot["cores"], [])
        self.assertEqual(snapshot["peers"], [])
        self.assertEqual(snapshot["failover"]["state"], "unknown")
        self.assertEqual(snapshot["dashboard"]["total_cores"], 0)
        self.assertEqual(snapshot["dashboard"]["dns_health"], "unknown")
        self.assertEqual(snapshot["dashboard"]["alerts"][0]["severity"], "critical")


class WireRouterApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        DB_PATH.unlink(missing_ok=True)
        os.environ["DASHER_DB_PATH"] = str(DB_PATH)
        core_config.settings = replace(core_config.settings, db_path=str(DB_PATH))
        reset_engine()
        init_database()
        cls.client = TestClient(app)
        response = cls.client.post(
            "/api/v1/auth/bootstrap", json={"username": "admin", "password": "WireRouterPass123"}
        )
        assert response.status_code == 200, response.text

    def test_authenticated_endpoints_match_frontend_contract(self):
        import backend.app.api.v1.wirerouter as wirerouter

        with patch.object(wirerouter, "call_agent", return_value={
            "available": True,
            "reason": None,
            "cores": [{"core_id": "node-a", "name": "node-a"}],
            "interfaces": [{"interface_id": "wg0", "name": "wg0"}],
            "tunnels": [{"tunnel_id": "tunnel-wg0"}],
            "peers": [{"peer_id": "key-a"}],
            "routes": [{"route_id": "wg0:default:0"}],
            "topology": {"topology_type": "hub_spoke", "nodes": [], "links": []},
            "failover": {"state": "unknown"},
            "dashboard": {"total_cores": 1, "alerts": [], "rx_bytes": 10, "tx_bytes": 20},
        }):
            self.assertEqual(self.client.get("/api/v1/wirerouter/status").json()["available"], True)
            self.assertEqual(self.client.get("/api/v1/wirerouter/dashboard").json()["total_cores"], 1)
            self.assertEqual(self.client.get("/api/v1/wirerouter/cores").json()["cores"][0]["core_id"], "node-a")
            self.assertEqual(self.client.get("/api/v1/wirerouter/cores/node-a").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/wirerouter/cores/missing").status_code, 404)
            self.assertEqual(self.client.get("/api/v1/wirerouter/interfaces").json()["interfaces"][0]["name"], "wg0")
            self.assertEqual(self.client.get("/api/v1/wirerouter/interfaces/wg0").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/wirerouter/interfaces/missing").status_code, 404)
            self.assertEqual(len(self.client.get("/api/v1/wirerouter/tunnels").json()["tunnels"]), 1)
            self.assertEqual(len(self.client.get("/api/v1/wirerouter/peers").json()["peers"]), 1)
            self.assertEqual(len(self.client.get("/api/v1/wirerouter/routes").json()["routes"]), 1)
            self.assertEqual(self.client.get("/api/v1/wirerouter/topology").json()["topology_type"], "hub_spoke")
            self.assertEqual(self.client.get("/api/v1/wirerouter/failover").json()["state"], "unknown")

    def test_agent_error_becomes_bad_gateway(self):
        import backend.app.api.v1.wirerouter as wirerouter

        with patch.object(wirerouter, "call_agent", side_effect=AgentError("agent_unavailable", "agent down")):
            response = self.client.get("/api/v1/wirerouter/dashboard")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["detail"], "agent down")

    def test_unauthenticated_access_is_rejected(self):
        anonymous = TestClient(app)
        for path in (
            "/dashboard",
            "/cores",
            "/interfaces",
            "/tunnels",
            "/peers",
            "/routes",
            "/topology",
            "/failover",
            "/config/history",
            "/audit",
        ):
            self.assertEqual(anonymous.get(f"/api/v1/wirerouter{path}").status_code, 401)

    def test_audit_requires_administrator(self):
        import backend.app.api.v1.wirerouter as wirerouter

        csrf = self.client.cookies.get("dasher_csrf")
        response = self.client.post(
            "/api/v1/auth/users?role=Viewer",
            json={"username": "wireviewer", "password": "ViewerPass123"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 201, response.text)
        viewer = TestClient(app)
        login = viewer.post(
            "/api/v1/auth/login", json={"username": "wireviewer", "password": "ViewerPass123"}
        )
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(viewer.get("/api/v1/wirerouter/audit").status_code, 403)
        # read-RBAC: WireRouter reads require Administrator + Operator
        with patch.object(wirerouter, "call_agent", return_value={"dashboard": {"total_cores": 0, "alerts": []}}):
            self.assertEqual(viewer.get("/api/v1/wirerouter/dashboard").status_code, 403)


class WireRouterDiskUnionTest(unittest.TestCase):
    def test_snapshot_unions_disk_configs_marks_managed_routes_and_egress(self):
        from types import SimpleNamespace

        from backend.app.agent.operations import wireguard

        routes_with_managed = json.dumps([
            {"dst": "10.0.0.0/24", "dev": "wg0", "metric": 0},
            {"dst": "192.168.30.0/24", "dev": "wg0", "metric": 0},
            {"dst": "192.168.1.0/24", "dev": "eth0", "metric": 0},
        ])

        def fake_run(argv, *args, **kwargs):
            if argv[:2] == ["wg", "show"]:
                return _completed(WG_SAMPLE)
            if argv[0] == "wg" and len(argv) > 1 and argv[1] == "pubkey":
                return _completed("DiskPubCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=\n")
            if argv[:3] == ["ip", "route", "get"]:
                return _completed("1.1.1.1 via 203.0.113.1 dev eth0 src 203.0.113.9 uid 1000\n")
            if argv[0] == "ip" and "-6" in argv:
                return _completed(json.dumps([
                    {"dst": "fd00:99::/64", "dev": "wg0", "metric": 0},
                    {"dst": "10.9.0.2", "dev": "wg1", "metric": 0},
                ]))
            if argv[0] == "ip":
                return _completed(ADDR_SAMPLE if "addr" in argv else routes_with_managed)
            return None

        phone_pub = "PeerKeyBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB="
        laptop_pub = "PeerKeyDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD="
        with tempfile.TemporaryDirectory() as d:
            wg_dir = Path(d)
            (wg_dir / "wg0.conf").write_text(
                "[Interface]\n"
                "PrivateKey = SECRETPRIVATEKEY\n"
                "ListenPort = 51820\n"
                "Address = 10.0.0.1/24\n"
                "PostUp = ip route replace 192.168.30.0/24 dev wg0 # dasher-wg\n"
                "PostUp = ip route replace fd00:99::/64 dev wg0 # dasher-wg\n"
                "\n"
                "# name=phone\n"
                "[Peer]\n"
                f"PublicKey = {phone_pub}\n"
                "AllowedIPs = 10.0.0.2/32, fd00::2/128\n"
            )
            (wg_dir / "wg1.conf").write_text(
                "[Interface]\n"
                "PrivateKey = SECRETPRIVATEKEY2\n"
                "ListenPort = 51821\n"
                "Address = 10.9.0.1/24\n"
                "MTU = 1420\n"
                "PostUp = ip route replace 10.9.0.2/32 dev wg1 # dasher-wg\n"
                "\n"
                "# name=laptop\n"
                "[Peer]\n"
                f"PublicKey = {laptop_pub}\n"
                "Endpoint = 198.51.100.7:51820\n"
                "AllowedIPs = 10.9.0.2/32\n"
                "PersistentKeepalive = 25\n"
            )
            (wg_dir / "wg0.dasher.json").write_text(json.dumps({
                "routing_enabled": True, "nat6": False, "boot_persistent": True,
                "routes": ["192.168.30.0/24"],
            }))
            settings = SimpleNamespace(wireguard_dir=str(wg_dir))
            with patch.object(wireguard, "_run", side_effect=fake_run):
                snap = wireguard.snapshot(settings)

        self.assertNotIn("SECRETPRIVATEKEY", json.dumps(snap))
        by_name = {i["name"]: i for i in snap["interfaces"]}
        self.assertEqual(set(by_name), {"wg0", "wg1"})
        self.assertEqual(by_name["wg1"]["state"], "down")
        self.assertEqual(by_name["wg1"]["address"], "10.9.0.1/24")
        self.assertEqual(by_name["wg1"]["listen_port"], 51821)
        self.assertEqual(by_name["wg1"]["mtu"], 1420)
        self.assertTrue(by_name["wg0"]["routing_enabled"])
        self.assertEqual(by_name["wg0"]["routes"], ["192.168.30.0/24"])
        self.assertFalse(by_name["wg1"]["routing_enabled"])
        self.assertEqual(by_name["wg1"]["routes"], [])

        peers_by_id = {p["peer_id"]: p for p in snap["peers"]}
        self.assertEqual(peers_by_id[phone_pub]["name"], "phone")
        self.assertEqual(peers_by_id[laptop_pub]["name"], "laptop")
        self.assertEqual(peers_by_id[laptop_pub]["state"], "never_connected")
        self.assertEqual(peers_by_id[laptop_pub]["persistent_keepalive"], 25)
        self.assertTrue(any(t["local_interface"] == "wg1" for t in snap["tunnels"]))

        managed_route = next(r for r in snap["routes"] if r["destination"] == "192.168.30.0/24")
        system_route = next(r for r in snap["routes"] if r["destination"] == "10.0.0.0/24")
        self.assertTrue(managed_route["managed"])
        self.assertFalse(system_route["managed"])
        v6_route = next(r for r in snap["routes"] if r["destination"] == "fd00:99::/64")
        self.assertTrue(v6_route["managed"])
        host_route = next(r for r in snap["routes"] if r["destination"] == "10.9.0.2")
        self.assertTrue(host_route["managed"])
        self.assertIn("boot_persistent_applied", by_name["wg1"])
        self.assertEqual(snap["egress_ip"], "203.0.113.9")
