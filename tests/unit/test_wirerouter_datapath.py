import unittest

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


if __name__ == "__main__":
    unittest.main()
