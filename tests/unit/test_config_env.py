import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.core.config import Settings, _bool_env, _int_env
from backend.app.security import RateLimiter


class BackendEnvParsingTest(unittest.TestCase):
    def test_bool_env_accepts_common_spellings(self):
        for raw in ("true", "TRUE", "1", "yes", "on"):
            with patch.dict(os.environ, {"DASHER_TEST_BOOL": raw}):
                self.assertTrue(_bool_env("DASHER_TEST_BOOL", False), raw)
        for raw in ("false", "FALSE", "0", "no", "off"):
            with patch.dict(os.environ, {"DASHER_TEST_BOOL": raw}):
                self.assertFalse(_bool_env("DASHER_TEST_BOOL", True), raw)

    def test_bool_env_unset_and_empty_use_default(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DASHER_TEST_BOOL", None)
            self.assertFalse(_bool_env("DASHER_TEST_BOOL", False))
        with patch.dict(os.environ, {"DASHER_TEST_BOOL": ""}):
            self.assertTrue(_bool_env("DASHER_TEST_BOOL", True))

    def test_bool_env_rejects_unknown_values(self):
        with patch.dict(os.environ, {"DASHER_TEST_BOOL": "enabled"}):
            with self.assertRaises(ValueError):
                _bool_env("DASHER_TEST_BOOL", False)

    def test_int_env_rejects_garbage_and_below_minimum(self):
        with patch.dict(os.environ, {"DASHER_TEST_INT": "abc"}):
            with self.assertRaises(ValueError):
                _int_env("DASHER_TEST_INT", 5, minimum=1)
        with patch.dict(os.environ, {"DASHER_TEST_INT": "0"}):
            with self.assertRaises(ValueError):
                _int_env("DASHER_TEST_INT", 5, minimum=1)

    def test_settings_rejects_zero_session_hours_and_window(self):
        with patch.dict(os.environ, {"DASHER_SESSION_HOURS": "0"}):
            with self.assertRaises(ValueError):
                Settings()
        with patch.dict(os.environ, {"DASHER_LOGIN_WINDOW": "0"}):
            with self.assertRaises(ValueError):
                Settings()
        with patch.dict(os.environ, {"DASHER_LOGIN_RATE_LIMIT": "abc"}):
            with self.assertRaises(ValueError):
                Settings()

    def test_settings_yes_enables_cookie_secure(self):
        with patch.dict(os.environ, {"DASHER_COOKIE_SECURE": "yes", "DASHER_REQUIRE_HTTPS": "1"}):
            settings = Settings()
            self.assertTrue(settings.cookie_secure)
            self.assertTrue(settings.require_https)


class RateLimiterValidationTest(unittest.TestCase):
    def test_zero_max_attempts_rejected(self):
        with self.assertRaises(ValueError):
            RateLimiter(0, 900)

    def test_zero_window_rejected(self):
        with self.assertRaises(ValueError):
            RateLimiter(5, 0)

    def test_negative_values_rejected(self):
        with self.assertRaises(ValueError):
            RateLimiter(-1, 900)
        with self.assertRaises(ValueError):
            RateLimiter(5, -1)

    def test_prune_expired_drops_stale_keys(self):
        limiter = RateLimiter(5, 60)
        limiter._attempts["stale"] = [0.0]
        limiter._prune_expired(now=10_000.0)
        self.assertNotIn("stale", limiter._attempts)


class DocsDefaultTest(unittest.TestCase):
    def _docs_url(self, extra_env):
        root = Path(__file__).resolve().parents[2]
        env = {k: v for k, v in os.environ.items() if k != "DASHER_ENABLE_DOCS"}
        env.update(extra_env)
        result = subprocess.run(
            [sys.executable, "-c", "from backend.app.main import app; print(app.docs_url)"],
            cwd=root, env=env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_docs_disabled_by_default(self):
        self.assertEqual(self._docs_url({}), "None")

    def test_docs_enabled_only_when_requested(self):
        self.assertEqual(self._docs_url({"DASHER_ENABLE_DOCS": "true"}), "/docs")


class AgentEnvParsingTest(unittest.TestCase):
    def test_malformed_configs_json_raises(self):
        from backend.app.agent.core.config import AgentSettings

        with patch.dict(os.environ, {"DASHER_AGENT_CONFIGS": '{"kea": "/tmp/x.conf"'}):
            with self.assertRaises(ValueError):
                AgentSettings()

    def test_malformed_units_json_raises(self):
        from backend.app.agent.core.config import AgentSettings

        with patch.dict(os.environ, {"DASHER_AGENT_UNITS": "not-json"}):
            with self.assertRaises(ValueError):
                AgentSettings()

    def test_valid_configs_override_merges_with_defaults(self):
        from backend.app.agent.core.config import AgentSettings
        from backend.app.core.distro import default_config_paths

        with patch.dict(os.environ, {"DASHER_AGENT_CONFIGS": '{"kea": "/tmp/x.conf"}'}):
            settings = AgentSettings()
            self.assertEqual(settings.config_paths["kea"], "/tmp/x.conf")
            self.assertEqual(settings.config_paths["bind9"], default_config_paths(settings.distro_family)["bind9"])

    def test_uid_typo_raises(self):
        from backend.app.agent.core.config import AgentSettings

        with patch.dict(os.environ, {"DASHER_BACKEND_UID": "notanumber"}):
            with self.assertRaises(ValueError):
                AgentSettings()

    def test_uid_and_gid_accept_names(self):
        import grp
        import pwd

        from backend.app.agent.core.config import AgentSettings

        uid_name = pwd.getpwuid(os.getuid()).pw_name
        gid_name = grp.getgrgid(os.getgid()).gr_name
        with patch.dict(
            os.environ,
            {"DASHER_BACKEND_UID": uid_name, "DASHER_BACKEND_GID": gid_name},
        ):
            settings = AgentSettings()
            self.assertEqual(settings.backend_uid, os.getuid())
            self.assertEqual(settings.backend_gid, os.getgid())

    def test_timeout_typo_and_zero_raise(self):
        from backend.app.agent.core.config import AgentSettings

        with patch.dict(os.environ, {"DASHER_AGENT_TIMEOUT": "abc"}):
            with self.assertRaises(ValueError):
                AgentSettings()
        with patch.dict(os.environ, {"DASHER_AGENT_TIMEOUT": "0"}):
            with self.assertRaises(ValueError):
                AgentSettings()

    def test_zero_and_negative_limits_raise(self):
        from backend.app.agent.core.config import AgentSettings

        with patch.dict(os.environ, {"DASHER_AGENT_MAX_BYTES": "0"}):
            with self.assertRaises(ValueError):
                AgentSettings()
        with patch.dict(os.environ, {"DASHER_AGENT_MAX_BYTES": "-5"}):
            with self.assertRaises(ValueError):
                AgentSettings()
        with patch.dict(os.environ, {"DASHER_BIND_PORT": "70000"}):
            with self.assertRaises(ValueError):
                AgentSettings()


if __name__ == "__main__":
    unittest.main()
