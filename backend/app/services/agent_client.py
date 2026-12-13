import json
import socket
import uuid

from ..agent.core.config import agent_settings

MAX_RESPONSE_BYTES = 1_048_576


class AgentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _is_remote(target) -> bool:
    # An explicit target means the caller resolved a remote server; never infer
    # it from the host string (a remote server may legitimately be "localhost").
    return target is not None


def call_agent(
    operation: str,
    parameters: dict[str, object] | None = None,
    timeout: float = 5.0,
    target=None,
) -> dict[str, object]:
    if _is_remote(target):
        from .remote_agent import call_remote_agent

        return call_remote_agent(target, operation, parameters, timeout)
    payload = {
        "operation": operation,
        "request_id": uuid.uuid4().hex,
        "parameters": parameters or {},
    }
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        try:
            connection.connect(agent_settings.socket_path)
            connection.sendall(json.dumps(payload, separators=(",", ":")).encode("utf-8") + b"\n")

            buffer = bytearray()
            while b"\n" not in buffer:
                chunk = connection.recv(4096)
                if not chunk:
                    raise AgentError("agent_protocol_error", "agent closed the connection")
                buffer.extend(chunk)
                if len(buffer) > MAX_RESPONSE_BYTES:
                    raise AgentError("agent_protocol_error", "agent response exceeds size limit")
        except AgentError:
            raise
        except (OSError, TimeoutError) as exc:
            raise AgentError("agent_unavailable", "Dasher agent did not respond in time") from exc

    try:
        response = json.loads(bytes(buffer.split(b"\n", 1)[0]))
    except ValueError as exc:
        raise AgentError("agent_protocol_error", "agent response was not valid JSON") from exc
    if response.get("status") != "ok":
        raise AgentError(response.get("code", "agent_error"), response.get("error", "agent request failed"))
    return response.get("result") or {}
