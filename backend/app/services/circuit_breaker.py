"""Per-server circuit breaker.

Repeated agent failures for one server stop it from being hammered: the
circuit opens and further calls fail fast until a cooldown passes, then one
probe is allowed (half-open). A success closes it again. State is per process
and keyed by server id; the local server always keeps a circuit.
"""

import threading
import time
from dataclasses import dataclass

OPEN_AFTER_FAILURES = 3
COOLDOWN_SECONDS = 30

# Agent error codes that mean "the server could not be reached", as opposed to
# a valid agent answering with a rejected operation.
UNREACHABLE_CODES = frozenset({
    "agent_unavailable",
    "ssh_unavailable",
    "socat_unavailable",
    "host_unreachable",
    "host_key_unconfirmed",
    "host_key_mismatch",
    "ssh_key_missing",
})


@dataclass
class Circuit:
    failures: int = 0
    opened_at: float | None = None
    probing: bool = False

    def state(self, now: float) -> str:
        if self.opened_at is None:
            return "closed"
        if now - self.opened_at >= COOLDOWN_SECONDS:
            return "half-open"
        return "open"


_lock = threading.Lock()
_circuits: dict[str, Circuit] = {}


def _circuit(server_id: str) -> Circuit:
    return _circuits.setdefault(server_id, Circuit())


def allow(server_id: str) -> bool:
    """True when a request may go through; half-open allows exactly one probe."""
    with _lock:
        circuit = _circuit(server_id)
        state = circuit.state(time.monotonic())
        if state == "closed":
            return True
        if state == "open":
            return False
        if circuit.probing:
            return False
        circuit.probing = True
        return True


def record_success(server_id: str) -> None:
    with _lock:
        _circuits[server_id] = Circuit()


def record_failure(server_id: str) -> None:
    with _lock:
        circuit = _circuit(server_id)
        circuit.failures += 1
        circuit.probing = False
        if circuit.opened_at is None and circuit.failures >= OPEN_AFTER_FAILURES:
            circuit.opened_at = time.monotonic()


def snapshot(server_id: str) -> dict:
    with _lock:
        circuit = _circuit(server_id)
        state = circuit.state(time.monotonic())
        return {"state": state, "failures": circuit.failures}


def reset_all() -> None:
    with _lock:
        _circuits.clear()
