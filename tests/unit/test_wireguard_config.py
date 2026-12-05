import os
import stat
import tempfile
import unittest
from pathlib import Path

from backend.app.agent.operations.wireguard_config import (
    WgPeer,
    backup,
    parse_wg,
    restore,
    write_atomic,
)

SAMPLE = """[Interface]
PrivateKey = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=
ListenPort = 51820
Address = 10.0.0.1/24
DNS = 10.0.0.1
Foo = bar
SaveConfig = false

# name=site-a
[Peer]
PublicKey = BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=
AllowedIPs = 10.0.0.2/32, fd00::2/128
Endpoint = 203.0.113.5:51820
PersistentKeepalive = 25
PresharedKey = CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=
UnknownPeerKey = keepme
"""


class WireGuardConfigTest(unittest.TestCase):
    def test_roundtrip_preserves_known_unknown_and_name(self):
        cfg = parse_wg(SAMPLE)
        out = cfg.render()
        self.assertIn("PrivateKey = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", out)
        self.assertIn("Foo = bar", out)  # unknown interface key preserved
        self.assertIn("UnknownPeerKey = keepme", out)  # unknown peer key preserved
        self.assertIn("# name=site-a", out)
        self.assertIn("SaveConfig = false", out)
        self.assertIn("DNS = 10.0.0.1", out)
        self.assertIn("PresharedKey = CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=", out)
        self.assertEqual(parse_wg(out).render(), out)  # stable

    def test_find_interface_and_peer(self):
        cfg = parse_wg(SAMPLE)
        iface = cfg.find_interface()
        self.assertIsNotNone(iface)
        peer = cfg.find_peer("BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=")
        self.assertIsNotNone(peer)
        self.assertEqual(peer.public_key, "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=")
        self.assertEqual(peer.allowed_ips, ["10.0.0.2/32", "fd00::2/128"])
        self.assertEqual(peer.endpoint, "203.0.113.5:51820")
        self.assertEqual(peer.persistent_keepalive, 25)
        self.assertEqual(peer.preshared_key, "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=")
        self.assertEqual(peer.name, "site-a")
        self.assertEqual(peer.extra, [("UnknownPeerKey", "keepme")])
        self.assertIsNone(cfg.find_peer("NOPE"))

    def test_add_update_remove_peer(self):
        cfg = parse_wg(SAMPLE)
        new = WgPeer(public_key="DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD=", allowed_ips=["10.0.0.9/32"])
        cfg.add_peer(new)
        self.assertIsNotNone(cfg.find_peer(new.public_key))
        cfg.update_peer(new.public_key, endpoint="h:1", allowed_ips=["0.0.0.0/0"], persistent_keepalive=0)
        p = cfg.find_peer(new.public_key)
        self.assertEqual(p.endpoint, "h:1")
        self.assertEqual(p.allowed_ips, ["0.0.0.0/0"])
        self.assertEqual(p.persistent_keepalive, 0)
        self.assertTrue(cfg.remove_peer(new.public_key))
        self.assertIsNone(cfg.find_peer(new.public_key))
        self.assertFalse(cfg.remove_peer(new.public_key))

    def test_set_interface_preserves_private_key_and_unknown(self):
        cfg = parse_wg(SAMPLE)
        cfg.set_interface(listen_port=51821, address="10.0.0.1/24", mtu=1420)
        iface = cfg.find_interface()
        self.assertEqual(iface.entries_map["ListenPort"], "51821")
        self.assertEqual(iface.entries_map["Address"], "10.0.0.1/24")
        self.assertEqual(iface.entries_map["MTU"], "1420")
        self.assertEqual(iface.entries_map["PrivateKey"], "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
        self.assertEqual(iface.entries_map["Foo"], "bar")

    def test_atomic_write_preserves_mode_and_owner(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "wg0.conf"
            p.write_text("old", encoding="utf-8")
            os.chmod(p, 0o600)
            st = p.stat()
            write_atomic(p, "new content\n", mode=stat.S_IMODE(st.st_mode), uid=st.st_uid, gid=st.st_gid)
            self.assertEqual(p.read_text(encoding="utf-8"), "new content\n")
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
            self.assertFalse(list(Path(d).glob("*.tmp")))  # no leftover temp

    def test_backup_and_restore(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "wg0.conf"
            p.write_text("original", encoding="utf-8")
            b = backup(p)
            p.write_text("changed", encoding="utf-8")
            restore(b, p)
            self.assertEqual(p.read_text(encoding="utf-8"), "original")


if __name__ == "__main__":
    unittest.main()

class EmptyAllowedIPsTest(unittest.TestCase):
    def test_empty_allowed_ips_omits_line(self):
        cfg = parse_wg("[Interface]\nPrivateKey = X\n")
        cfg.add_peer(WgPeer(public_key="B" * 43 + "=", allowed_ips=[]))
        out = cfg.render()
        self.assertIn("PublicKey = " + "B" * 43 + "=", out)
        self.assertNotIn("AllowedIPs", out)
