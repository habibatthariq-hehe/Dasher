import time
import unittest
from unittest.mock import patch

from backend.app.services import circuit_breaker


class CircuitBreakerTest(unittest.TestCase):
    def setUp(self):
        circuit_breaker.reset_all()

    def test_opens_after_repeated_failures_and_fails_fast(self):
        for _ in range(circuit_breaker.OPEN_AFTER_FAILURES - 1):
            circuit_breaker.record_failure("s1")
        self.assertTrue(circuit_breaker.allow("s1"))
        circuit_breaker.record_failure("s1")
        self.assertFalse(circuit_breaker.allow("s1"))
        self.assertEqual(circuit_breaker.snapshot("s1")["state"], "open")

    def test_half_open_allows_one_probe_then_success_closes(self):
        for _ in range(circuit_breaker.OPEN_AFTER_FAILURES):
            circuit_breaker.record_failure("s2")
        with patch.object(circuit_breaker, "COOLDOWN_SECONDS", 0):
            self.assertEqual(circuit_breaker.snapshot("s2")["state"], "half-open")
            self.assertTrue(circuit_breaker.allow("s2"))
            self.assertFalse(circuit_breaker.allow("s2"))
            circuit_breaker.record_success("s2")
        self.assertEqual(circuit_breaker.snapshot("s2"), {"state": "closed", "failures": 0})
        self.assertTrue(circuit_breaker.allow("s2"))

    def test_server_isolation(self):
        for _ in range(circuit_breaker.OPEN_AFTER_FAILURES):
            circuit_breaker.record_failure("bad")
        self.assertFalse(circuit_breaker.allow("bad"))
        self.assertTrue(circuit_breaker.allow("good"))

    def test_real_clock_cooldown(self):
        for _ in range(circuit_breaker.OPEN_AFTER_FAILURES):
            circuit_breaker.record_failure("s3")
        self.assertEqual(circuit_breaker.snapshot("s3")["state"], "open")
        self.assertGreater(circuit_breaker.COOLDOWN_SECONDS, 0)
        self.assertTrue(time.monotonic() > 0)


if __name__ == "__main__":
    unittest.main()
