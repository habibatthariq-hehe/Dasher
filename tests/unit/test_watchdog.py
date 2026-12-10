import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.app.agent.operations import watchdog


def _snapshot(interfaces=None, peers=None):
    return {"interfaces": interfaces or [], "peers": peers or []}


def _settings(base):
    return SimpleNamespace(
        wireguard_dir=str(Path(base) / "wireguard"),
        watchdog_log=str(Path(base) / "watchdog.log"),
        watchdog_handshake_max_age_minutes=30,
        service_units=frozenset({"kea-dhcp4.service", "named.service"}),
    )


class WatchdogTest(unittest.TestCase):
    def test_clean_snapshot_writes_ok_line(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            snap = _snapshot(
                interfaces=[{"name": "wg0", "state": "up", "routing_enabled": True}],
                peers=[{"public_key": "P1", "tunnel_id": "tunnel-wg0", "handshake_age": 60, "state": "connected"}],
            )
            with patch.object(watchdog.wireguard, "snapshot", return_value=snap), \
                    patch.object(watchdog.shutil, "which", return_value=None), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=True):
                result = watchdog.run_check(settings)
            self.assertEqual(result["findings"], [])
            lines = Path(settings.watchdog_log).read_text().splitlines()
            self.assertEqual(json.loads(lines[-1])["status"], "ok")

    def test_down_interface_and_stale_handshake_alert(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            snap = _snapshot(
                interfaces=[{"name": "wg0", "state": "down", "routing_enabled": False}],
                peers=[{"public_key": "P1", "tunnel_id": "tunnel-wg0", "handshake_age": 7200, "state": "disconnected"}],
            )
            with patch.object(watchdog.wireguard, "snapshot", return_value=snap), \
                    patch.object(watchdog.shutil, "which", return_value=None), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=True):
                result = watchdog.run_check(settings)
            checks = {f["check"] for f in result["findings"]}
            self.assertEqual(checks, {"interface_down", "stale_handshake"})

    def test_never_connected_peer_does_not_alert(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            snap = _snapshot(
                interfaces=[{"name": "wg0", "state": "up", "routing_enabled": False}],
                peers=[{"public_key": "P1", "tunnel_id": "tunnel-wg0", "handshake_age": None, "state": "never_connected"}],
            )
            with patch.object(watchdog.wireguard, "snapshot", return_value=snap), \
                    patch.object(watchdog.shutil, "which", return_value=None), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=True):
                result = watchdog.run_check(settings)
            self.assertEqual(result["findings"], [])

    def test_installed_but_inactive_service_alerts_missing_binary_does_not(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            with patch.object(watchdog.wireguard, "snapshot", return_value=_snapshot()), \
                    patch.object(watchdog.shutil, "which", side_effect=lambda name: "/usr/sbin/" + name if name == "named" else None), \
                    patch.object(watchdog, "_service_active", return_value=False), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=True):
                result = watchdog.run_check(settings)
            checks = [f["check"] for f in result["findings"]]
            self.assertEqual(checks, ["service_inactive"])

    def test_forwarding_disabled_alerts_only_for_routing_interfaces(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            snap = _snapshot(interfaces=[{"name": "wg0", "state": "up", "routing_enabled": True}])
            with patch.object(watchdog.wireguard, "snapshot", return_value=snap), \
                    patch.object(watchdog.shutil, "which", return_value=None), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=False):
                result = watchdog.run_check(settings)
            self.assertEqual([f["check"] for f in result["findings"]], ["forwarding_disabled"])

    def test_unavailable_snapshot_is_an_error_finding(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            snap = {"available": False, "reason": "WireGuard tooling is not installed", "interfaces": [], "peers": []}
            with patch.object(watchdog.wireguard, "snapshot", return_value=snap), \
                    patch.object(watchdog.shutil, "which", return_value=None), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=True):
                result = watchdog.run_check(settings)
            self.assertEqual([f["check"] for f in result["findings"]], ["wireguard_unavailable"])

    def test_intentionally_stopped_interface_does_not_alert(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            snap = _snapshot(interfaces=[{"name": "wg0", "state": "down", "routing_enabled": False, "boot_persistent": False}])
            with patch.object(watchdog.wireguard, "snapshot", return_value=snap), \
                    patch.object(watchdog.shutil, "which", return_value=None), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=True):
                result = watchdog.run_check(settings)
            self.assertEqual(result["findings"], [])

    def test_webhook_failure_is_tolerated_and_reported(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            snap = _snapshot(interfaces=[{"name": "wg0", "state": "down", "routing_enabled": False}])
            sent = {}

            def fake_urlopen(request, timeout=None):
                sent["url"] = request.full_url
                sent["data"] = request.data
                raise OSError("connection refused")

            with patch.object(watchdog.wireguard, "snapshot", return_value=snap), \
                    patch.object(watchdog.shutil, "which", return_value=None), \
                    patch.object(watchdog, "_forwarding_enabled", return_value=True), \
                    patch.object(watchdog.urllib.request, "urlopen", side_effect=fake_urlopen):
                result = watchdog.run_check(settings, webhook_url="http://127.0.0.1:9999/alerts")
            self.assertEqual(result["webhook"], "failed")
            self.assertIn("interface_down", sent["data"].decode())


if __name__ == "__main__":
    unittest.main()
