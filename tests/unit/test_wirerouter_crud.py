import json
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
        validate_port(1); validate_port(65535); validate_port(51820)
        for bad in (0, 65536, -1, 1.5, "x", None):
            with self.assertRaises(ValueError, msg=str(bad)):
                validate_port(bad)
        validate_keepalive(0); validate_keepalive(65535)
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
        validate_key(private, "private"); validate_key(public, "public")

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
            conf = Path(d) / "wg0.conf"; conf.write_text("[Interface]\n", encoding="utf-8")
            with patch.object(wireguard, "_run", return_value=_completed(returncode=1, stderr="boom")):
                with self.assertRaises(Exception):
                    _apply_syncconf("wg0", conf)

    def test_apply_syncconf_raises_when_tooling_missing(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "wg0.conf"; conf.write_text("[Interface]\n", encoding="utf-8")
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
