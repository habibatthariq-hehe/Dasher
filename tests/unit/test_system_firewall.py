import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.app.agent.operations import system_firewall


def _settings(base):
    return SimpleNamespace(host_firewall_path=str(Path(base) / "host-firewall.nft"))


def _completed(rc=0):
    return subprocess.CompletedProcess([], rc, stdout="", stderr="")


class SystemFirewallTest(unittest.TestCase):
    def test_render_and_validate(self):
        rules = system_firewall.validate_rules([
            {"direction": "input", "action": "accept", "protocol": "tcp", "port": 2222, "source": "192.168.1.0/24"},
            {"direction": "input", "action": "drop", "protocol": "any", "port": None, "source": "203.0.113.0/24"},
        ])
        text = system_firewall.render_ruleset(rules)
        self.assertIn("table inet dasher_host", text)
        self.assertIn("policy accept", text)
        self.assertIn("ip saddr 192.168.1.0/24 tcp dport 2222 accept", text)
        with self.assertRaises(ValueError):
            system_firewall.validate_rules([{"direction": "sideways", "action": "accept", "protocol": "tcp", "port": 22, "source": None}])
        with self.assertRaises(ValueError):
            system_firewall.validate_rules([{"direction": "input", "action": "accept", "protocol": "tcp", "port": None, "source": None}])
        with self.assertRaises(ValueError):
            system_firewall.validate_rules([{"direction": "input", "action": "accept", "protocol": "tcp", "port": 22, "source": "nope", "evil": 1}])

    def test_set_writes_files_validates_and_loads(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            calls = []
            with patch.object(system_firewall.wireguard, "_run", side_effect=lambda argv, **k: calls.append(list(argv)) or _completed()):
                result = system_firewall.firewall_set(settings, {"rules": [
                    {"direction": "input", "action": "drop", "protocol": "tcp", "port": 23, "source": None},
                ]})
            self.assertTrue(result["applied"])
            self.assertIn(["nft", "delete", "table", "inet", "dasher_host"], calls)
            listed = system_firewall.firewall_list(settings)
            self.assertEqual(listed["rules"][0]["port"], 23)

    def test_validation_failure_preserves_previous_files(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            path = Path(settings.host_firewall_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# previous\n")
            path.with_suffix(".json").write_text('{"rules": []}')

            def failing(argv, **kwargs):
                if argv[:2] == ["nft", "-c"]:
                    return _completed(1)
                return _completed(0)

            with patch.object(system_firewall.wireguard, "_run", side_effect=failing):
                with self.assertRaises(Exception):
                    system_firewall.firewall_set(settings, {"rules": [
                        {"direction": "input", "action": "drop", "port": 23},
                    ]})
            self.assertEqual(path.read_text(), "# previous\n")


if __name__ == "__main__":
    unittest.main()
