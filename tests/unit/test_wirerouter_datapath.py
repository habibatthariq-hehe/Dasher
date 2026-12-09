import unittest
from pathlib import Path

from backend.app.agent.operations.wirerouter_datapath import (
    apply_managed_hooks,
    client_subnets_for,
    hook_commands,
    hooks_to_text,
    render_nft_ruleset,
    render_sysctl_dropin,
    strip_managed_hooks,
)

WG_IFACE = {
    "name": "wg0",
    "address": "10.8.0.1/24, fd00:8::1/64",
    "routing_enabled": True,
    "nat6": False,
    "routes": ["192.168.30.0/24"],
}
PLAIN_IFACE = {
    "name": "wg1",
    "address": "10.9.0.1/24",
    "routing_enabled": False,
    "nat6": False,
    "routes": [],
}


class RenderNftRulesetTest(unittest.TestCase):
    def test_routing_interface_produces_forward_and_masquerade(self):
        text = render_nft_ruleset([WG_IFACE, PLAIN_IFACE], egress="eth0")
        self.assertIn("table inet dasher_wg", text)
        self.assertIn("policy drop", text)
        self.assertIn('iifname "wg0"', text)
        self.assertIn('oifname "eth0"', text)
        self.assertIn("ip saddr { 10.8.0.0/24 } masquerade", text)
        self.assertNotIn("wg1", text)

    def test_no_egress_omits_masquerade_but_keeps_forward(self):
        text = render_nft_ruleset([WG_IFACE], egress=None)
        self.assertIn('iifname "wg0"', text)
        self.assertNotIn("masquerade", text)

    def test_ipv6_masquerade_only_with_nat6(self):
        self.assertNotIn("ip6 saddr", render_nft_ruleset([WG_IFACE], egress="eth0"))
        nat6 = {**WG_IFACE, "nat6": True}
        self.assertIn("ip6 saddr { fd00:8::/64 } masquerade", render_nft_ruleset([nat6], egress="eth0"))

    def test_no_routing_interfaces_returns_empty(self):
        self.assertEqual(render_nft_ruleset([PLAIN_IFACE], egress="eth0"), "")

    def test_invalid_egress_name_rejected(self):
        with self.assertRaises(ValueError):
            render_nft_ruleset([WG_IFACE], egress='eth0"; rm -rf /')


class RenderSysctlDropinTest(unittest.TestCase):
    def test_both_families(self):
        text = render_sysctl_dropin(True, True)
        self.assertIn("net.ipv4.ip_forward = 1", text)
        self.assertIn("net.ipv6.conf.all.forwarding = 1", text)

    def test_disabled_writes_zeroes(self):
        text = render_sysctl_dropin(False, False)
        self.assertIn("net.ipv4.ip_forward = 0", text)
        self.assertIn("net.ipv6.conf.all.forwarding = 0", text)


class HookCommandsTest(unittest.TestCase):
    def test_routing_interface_hooks_cover_forwarding_nat_and_routes(self):
        post_up, pre_down = hook_commands(WG_IFACE, egress="eth0", ruleset_path="/etc/wireguard/dasher-wg.nft")
        self.assertIn(["sysctl", "-w", "net.ipv4.ip_forward=1"], post_up)
        self.assertIn(["sysctl", "-w", "net.ipv6.conf.all.forwarding=1"], post_up)
        self.assertIn(["nft", "-f", "/etc/wireguard/dasher-wg.nft"], post_up)
        self.assertIn(["ip", "route", "replace", "192.168.30.0/24", "dev", "wg0"], post_up)
        self.assertIn(["ip", "route", "del", "192.168.30.0/24", "dev", "wg0"], pre_down)
        self.assertIn(["nft", "delete", "table", "inet", "dasher_wg"], pre_down)

    def test_non_routing_interface_has_no_hooks(self):
        self.assertEqual(hook_commands(PLAIN_IFACE, egress="eth0", ruleset_path="/x.nft"), ([], []))

    def test_hook_text_marks_managed_lines_and_tolerates_table_delete(self):
        post_up, pre_down = hook_commands(WG_IFACE, egress="eth0", ruleset_path="/etc/wireguard/dasher-wg.nft")
        post_text, pre_text = hooks_to_text(post_up, pre_down)
        self.assertTrue(all(line.endswith("# dasher-wg") for line in post_text + pre_text))
        self.assertTrue(any("nft delete table inet dasher_wg 2>/dev/null || true" in line for line in post_text))


class ManagedHooksInConfigTest(unittest.TestCase):
    ORIGINAL = (
        "[Interface]\n"
        "PrivateKey = abc=\n"
        "ListenPort = 51820\n"
        "PostUp = /usr/local/bin/operator-hook.sh\n"
        "\n"
        "[Peer]\n"
        "PublicKey = def=\n"
    )

    def test_apply_preserves_operator_hook_and_inserts_managed(self):
        post_up, pre_down = hook_commands(WG_IFACE, egress="eth0", ruleset_path="/etc/wireguard/dasher-wg.nft")
        post_text, pre_text = hooks_to_text(post_up, pre_down)
        updated = apply_managed_hooks(self.ORIGINAL, post_text, pre_text)
        self.assertIn("PostUp = /usr/local/bin/operator-hook.sh", updated)
        self.assertIn("# dasher-wg", updated)
        self.assertLess(updated.index("[Interface]"), updated.index("[Peer]"))

    def test_strip_round_trips_to_original(self):
        post_up, pre_down = hook_commands(WG_IFACE, egress="eth0", ruleset_path="/etc/wireguard/dasher-wg.nft")
        post_text, pre_text = hooks_to_text(post_up, pre_down)
        updated = apply_managed_hooks(self.ORIGINAL, post_text, pre_text)
        self.assertEqual(strip_managed_hooks(updated), self.ORIGINAL)

    def test_reapply_is_idempotent(self):
        post_up, pre_down = hook_commands(WG_IFACE, egress="eth0", ruleset_path="/etc/wireguard/dasher-wg.nft")
        post_text, pre_text = hooks_to_text(post_up, pre_down)
        once = apply_managed_hooks(self.ORIGINAL, post_text, pre_text)
        twice = apply_managed_hooks(once, post_text, pre_text)
        self.assertEqual(once, twice)


class ClientSubnetsTest(unittest.TestCase):
    def test_union_of_peer_allowed_ips(self):
        cfg = {"peers": [{"allowed_ips": ["10.8.0.2/32"]}, {"allowed_ips": ["10.8.0.3/32", "10.8.0.2/32"]}]}
        self.assertEqual(client_subnets_for(cfg), ["10.8.0.2/32", "10.8.0.3/32"])


class ApplyDatapathTest(unittest.TestCase):
    def setUp(self):
        import json as _json
        import tempfile
        from types import SimpleNamespace

        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.wg_dir = Path(self._tmpdir.name) / "wireguard"
        self.wg_dir.mkdir()
        self.sysctl_conf = Path(self._tmpdir.name) / "sysctl" / "99-dasher.conf"
        self.settings = SimpleNamespace(wireguard_dir=str(self.wg_dir), sysctl_conf=str(self.sysctl_conf))
        (self.wg_dir / "wg0.conf").write_text("[Interface]\nAddress = 10.8.0.1/24, fd00:8::1/64\n\n[Peer]\nPublicKey = x\n")
        (self.wg_dir / "wg0.dasher.json").write_text(_json.dumps({
            "routing_enabled": True, "nat6": False, "boot_persistent": True, "routes": ["192.168.30.0/24"],
        }))
        (self.wg_dir / "wg1.conf").write_text("[Interface]\nAddress = 10.9.0.1/24\n")
        self.calls = []

    def _fake_run(self, argv, **kwargs):
        import subprocess

        self.calls.append(list(argv))
        if argv[:2] == ["wg", "show"]:
            return subprocess.CompletedProcess(argv, 0, stdout="interface: wg0\n", stderr="")
        if argv[:3] == ["ip", "link", "show"]:
            return subprocess.CompletedProcess(argv, 0, stdout="2: wg0: <POINTOPOINT> mtu 1420 state UP mode DEFAULT\n", stderr="")
        if argv[:3] == ["ip", "route", "show"]:
            return subprocess.CompletedProcess(argv, 0, stdout="default via 203.0.113.1 dev eth0 proto dhcp\n", stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    def test_validate_address_accepts_dual_stack(self):
        from backend.app.agent.operations.wirerouter_crud import validate_address

        self.assertEqual(validate_address("10.8.0.1/24, fd00:8::1/64", "address"), "10.8.0.1/24, fd00:8::1/64")
        with self.assertRaises(ValueError):
            validate_address("10.8.0.1/24, garbage", "address")
        with self.assertRaises(ValueError):
            validate_address("10.8.0.1", "address")

    def test_apply_datapath_writes_ruleset_sysctl_and_executes(self):
        from unittest.mock import patch

        from backend.app.agent.operations import wireguard as wg_module
        from backend.app.agent.operations.wirerouter_crud import _apply_datapath

        with patch.object(wg_module, "_run", side_effect=self._fake_run):
            summary = _apply_datapath(self.settings)

        self.assertEqual(summary["egress"], "eth0")
        self.assertTrue(summary["forward_v4"])
        self.assertTrue(summary["forward_v6"])
        self.assertEqual(summary["interfaces"], ["wg0"])
        ruleset = (self.wg_dir / "dasher-wg.nft").read_text()
        self.assertIn("masquerade", ruleset)
        self.assertIn("net.ipv4.ip_forward = 1", self.sysctl_conf.read_text())
        self.assertIn(["nft", "-c", "-f", str(self.wg_dir / "dasher-wg.nft.tmp")], self.calls)
        self.assertIn(["nft", "-f", str(self.wg_dir / "dasher-wg.nft")], self.calls)
        self.assertIn(["sysctl", "-w", "net.ipv4.ip_forward=1"], self.calls)
        self.assertIn(["ip", "route", "replace", "192.168.30.0/24", "dev", "wg0"], self.calls)

    def test_failed_nft_validation_leaves_previous_ruleset_untouched(self):
        import subprocess
        from unittest.mock import patch

        from backend.app.agent.operations import wireguard as wg_module
        from backend.app.agent.operations.wirerouter_crud import _apply_datapath

        previous = "# previous good ruleset\n"
        (self.wg_dir / "dasher-wg.nft").write_text(previous)

        def failing_run(argv, **kwargs):
            self.calls.append(list(argv))
            if argv[:2] == ["nft", "-c"]:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="syntax error")
            if argv[:3] == ["ip", "route", "show"]:
                return subprocess.CompletedProcess(argv, 0, stdout="default via 203.0.113.1 dev eth0\n", stderr="")
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        with patch.object(wg_module, "_run", side_effect=failing_run):
            with self.assertRaises(Exception):
                _apply_datapath(self.settings)
        self.assertEqual((self.wg_dir / "dasher-wg.nft").read_text(), previous)
        self.assertFalse(self.sysctl_conf.exists())
        self.assertNotIn(["nft", "-f", str(self.wg_dir / "dasher-wg.nft")], self.calls)

    def test_no_routing_interfaces_disables_forwarding(self):
        import json as _json
        from unittest.mock import patch

        from backend.app.agent.operations import wireguard as wg_module
        from backend.app.agent.operations.wirerouter_crud import _apply_datapath

        (self.wg_dir / "wg0.dasher.json").write_text(_json.dumps({"routing_enabled": False, "routes": []}))
        with patch.object(wg_module, "_run", side_effect=self._fake_run):
            summary = _apply_datapath(self.settings)
        self.assertEqual(summary["interfaces"], [])
        self.assertFalse(summary["forward_v4"])
        self.assertIn("net.ipv4.ip_forward = 0", self.sysctl_conf.read_text())
        self.assertFalse((self.wg_dir / "dasher-wg.nft").exists())


if __name__ == "__main__":
    unittest.main()
