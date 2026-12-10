import unittest
from unittest.mock import patch

from backend.app.core.proxy import (
    effective_client_ip,
    effective_scheme,
    is_trusted_proxy,
    parse_trusted_proxies,
)


class ParseTrustedProxiesTest(unittest.TestCase):
    def test_empty_and_none(self):
        self.assertEqual(parse_trusted_proxies(None), ())
        self.assertEqual(parse_trusted_proxies(""), ())
        self.assertEqual(parse_trusted_proxies("  "), ())

    def test_ips_and_cidrs(self):
        nets = parse_trusted_proxies("127.0.0.1, 10.0.0.0/8, fd00::1")
        self.assertEqual(len(nets), 3)
        self.assertTrue(is_trusted_proxy("10.4.5.6", nets))
        self.assertTrue(is_trusted_proxy("127.0.0.1", nets))
        self.assertFalse(is_trusted_proxy("192.168.1.5", nets))
        self.assertFalse(is_trusted_proxy("not-an-ip", nets))
        self.assertFalse(is_trusted_proxy(None, nets))

    def test_invalid_entry_raises(self):
        with self.assertRaises(ValueError):
            parse_trusted_proxies("127.0.0.1, garbage")


class EffectiveClientIpTest(unittest.TestCase):
    def setUp(self):
        self.nets = parse_trusted_proxies("127.0.0.1, 10.0.0.0/8")

    def test_untrusted_peer_ignores_xff(self):
        headers = {"x-forwarded-for": "1.2.3.4"}
        self.assertEqual(effective_client_ip(headers, "198.51.100.9", self.nets), "198.51.100.9")

    def test_trusted_peer_walks_chain_to_first_untrusted(self):
        headers = {"x-forwarded-for": "1.2.3.4, 10.0.0.5, 127.0.0.1"}
        self.assertEqual(effective_client_ip(headers, "127.0.0.1", self.nets), "1.2.3.4")

    def test_spoofed_leftmost_skipped_when_real_client_present(self):
        headers = {"x-forwarded-for": "9.9.9.9, 1.2.3.4, 127.0.0.1"}
        self.assertEqual(effective_client_ip(headers, "127.0.0.1", self.nets), "1.2.3.4")

    def test_all_trusted_chain_falls_back_to_leftmost(self):
        headers = {"x-forwarded-for": "10.0.0.9, 127.0.0.1"}
        self.assertEqual(effective_client_ip(headers, "127.0.0.1", self.nets), "10.0.0.9")

    def test_no_headers_returns_peer_or_unknown(self):
        self.assertEqual(effective_client_ip({}, "203.0.113.1", self.nets), "203.0.113.1")
        self.assertEqual(effective_client_ip({}, None, self.nets), "unknown")


class EffectiveSchemeTest(unittest.TestCase):
    def setUp(self):
        self.nets = parse_trusted_proxies("127.0.0.1")

    def test_untrusted_forwarded_proto_ignored(self):
        headers = {"x-forwarded-proto": "https"}
        self.assertEqual(effective_scheme(headers, "198.51.100.9", self.nets, "http"), "http")

    def test_trusted_forwarded_proto_honored(self):
        headers = {"x-forwarded-proto": "https"}
        self.assertEqual(effective_scheme(headers, "127.0.0.1", self.nets, "http"), "https")

    def test_forwarded_proto_rightmost_wins(self):
        headers = {"x-forwarded-proto": "https, http"}
        self.assertEqual(effective_scheme(headers, "127.0.0.1", self.nets, "http"), "http")

    def test_non_ip_forwarded_tokens_skipped(self):
        headers = {"x-forwarded-for": "garbage, 1.2.3.4, 127.0.0.1"}
        nets = parse_trusted_proxies("127.0.0.1")
        self.assertEqual(effective_client_ip(headers, "127.0.0.1", nets), "1.2.3.4")

    def test_strict_network_parse_and_ipv4_mapped_peer(self):
        with self.assertRaises(ValueError):
            parse_trusted_proxies("127.0.0.1/24")
        nets = parse_trusted_proxies("127.0.0.1")
        self.assertTrue(is_trusted_proxy("::ffff:127.0.0.1", nets))

    def test_direct_https_without_headers(self):
        self.assertEqual(effective_scheme({}, "198.51.100.9", self.nets, "https"), "https")


class MiddlewareWiringTest(unittest.TestCase):
    def test_require_https_spoof_blocked_trusted_allowed(self):
        from dataclasses import replace

        from fastapi.testclient import TestClient

        import backend.app.core.config as core_config
        import backend.app.main as main_module
        from backend.app.main import app

        original = core_config.settings
        trusted_settings = replace(original, require_https=True, trusted_proxies=parse_trusted_proxies("127.0.0.1"))
        try:
            with patch.object(main_module, "settings", trusted_settings):
                untrusted = TestClient(app, client=("198.51.100.9", 50000))
                r = untrusted.get("/health", headers={"X-Forwarded-Proto": "https"})
                self.assertEqual(r.status_code, 403, r.text)
                trusted = TestClient(app, client=("127.0.0.1", 50000))
                r = trusted.get("/health", headers={"X-Forwarded-Proto": "https"})
                self.assertEqual(r.status_code, 200, r.text)
                r = trusted.get("/health")
                self.assertEqual(r.status_code, 403, r.text)
        finally:
            pass


if __name__ == "__main__":
    unittest.main()
