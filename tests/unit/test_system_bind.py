import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.app.agent.operations import system_bind


def _settings(base):
    return SimpleNamespace(
        systemd_system_dir=str(Path(base) / "systemd"), bind_port=8000,
        bind_health_attempts=3, bind_health_delay=0.01,
    )


def _completed(rc=0):
    return subprocess.CompletedProcess([], rc, stdout="", stderr="")


class SystemBindTest(unittest.TestCase):
    def test_validation_rejects_nonlocal_and_garbage_without_writing(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            calls = []
            with patch.object(system_bind, "_local_addresses", return_value={"203.0.113.9"}), \
                    patch.object(system_bind, "_systemctl", side_effect=lambda args: calls.append(list(args)) or _completed()):
                for bad in ("198.51.100.5", "127.0.0.1; rm -rf /", "not-an-ip", "", None):
                    with self.assertRaises(ValueError, msg=repr(bad)):
                        system_bind.set_bind(settings, {"host": bad}, schedule_delay=0.01)
            self.assertEqual(calls, [])
            self.assertFalse(system_bind._dropin_path(settings).exists())

    def test_set_localhost_writes_dropin_and_restarts_after_delay(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            calls = []
            with patch.object(system_bind, "_local_addresses", return_value={"203.0.113.9"}), \
                    patch.object(system_bind, "_systemctl", side_effect=lambda args: calls.append(list(args)) or _completed()), \
                    patch.object(system_bind, "_health_ok", return_value=True) as health:
                result = system_bind.set_bind(settings, {"host": "127.0.0.1"}, schedule_delay=0.05)
                self.assertEqual(result, {"host": "127.0.0.1", "port": 8000, "restarting": True})
                time.sleep(0.4)
            content = system_bind._dropin_path(settings).read_text()
            self.assertEqual(content, "[Service]\nEnvironment=DASHER_BIND_HOST=127.0.0.1\n")
            self.assertIn(["daemon-reload"], calls)
            self.assertIn(["restart", "dasher-backend.service"], calls)
            health.assert_called_with("127.0.0.1", 8000)

    def test_health_failure_restores_previous_dropin_and_restarts_again(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            path = system_bind._dropin_path(settings)
            path.parent.mkdir(parents=True)
            previous = "[Service]\nEnvironment=DASHER_BIND_HOST=203.0.113.9\n"
            path.write_text(previous)
            calls = []
            with patch.object(system_bind, "_local_addresses", return_value={"203.0.113.9"}), \
                    patch.object(system_bind, "_systemctl", side_effect=lambda args: calls.append(list(args)) or _completed()), \
                    patch.object(system_bind, "_health_ok", side_effect=[False, False, False, True]):
                system_bind.set_bind(settings, {"host": "127.0.0.1"}, schedule_delay=0.05)
                time.sleep(0.6)
            self.assertEqual(path.read_text(), previous)
            restarts = [c for c in calls if c == ["restart", "dasher-backend.service"]]
            self.assertGreaterEqual(len(restarts), 2)

    def test_wildcard_and_specific_local_ip_accepted(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            with patch.object(system_bind, "_local_addresses", return_value={"203.0.113.9"}), \
                    patch.object(system_bind, "_systemctl", return_value=_completed()), \
                    patch.object(system_bind, "_health_ok", return_value=True):
                self.assertEqual(system_bind.set_bind(settings, {"host": "0.0.0.0"}, schedule_delay=0.01)["host"], "0.0.0.0")
                time.sleep(0.3)
                self.assertEqual(system_bind.set_bind(settings, {"host": "203.0.113.9"}, schedule_delay=0.01)["host"], "203.0.113.9")
                time.sleep(0.2)


    def test_concurrent_bind_change_conflicts(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            with patch.object(system_bind, "_local_addresses", return_value={"203.0.113.9"}), \
                    patch.object(system_bind, "_systemctl", return_value=_completed()), \
                    patch.object(system_bind, "_health_ok", return_value=True):
                system_bind.set_bind(settings, {"host": "127.0.0.1"}, schedule_delay=0.3)
                with self.assertRaises(Exception) as cm:
                    system_bind.set_bind(settings, {"host": "203.0.113.9"}, schedule_delay=0.01)
                self.assertEqual(getattr(cm.exception, "code", None), "conflict")
                time.sleep(0.6)

    def test_restart_failure_rolls_back_even_if_old_process_healthy(self):
        with tempfile.TemporaryDirectory() as base:
            settings = _settings(base)
            path = system_bind._dropin_path(settings)
            path.parent.mkdir(parents=True)
            previous = "[Service]\nEnvironment=DASHER_BIND_HOST=203.0.113.9\n"
            path.write_text(previous)
            outcomes = [_completed(0), _completed(1), _completed(0), _completed(0)]

            def fake_systemctl(args):
                return outcomes.pop(0) if outcomes else _completed(0)

            with patch.object(system_bind, "_local_addresses", return_value={"203.0.113.9"}), \
                    patch.object(system_bind, "_systemctl", side_effect=fake_systemctl), \
                    patch.object(system_bind, "_health_ok", return_value=True):
                system_bind.set_bind(settings, {"host": "127.0.0.1"}, schedule_delay=0.05)
                time.sleep(0.6)
            self.assertEqual(path.read_text(), previous)


if __name__ == "__main__":
    unittest.main()
