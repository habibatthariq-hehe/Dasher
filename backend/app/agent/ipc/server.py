import json
import os
import socket
import struct
import threading
from pathlib import Path

from ..core.audit import append_audit
from ..core.config import AgentSettings, agent_settings
from ..operations.handlers import dispatch
from .protocol import AgentResponse, parse_request


class AgentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class AgentServer:
    def __init__(self, settings: AgentSettings = agent_settings):
        self.settings = settings
        self._socket: socket.socket | None = None
        self._stop = threading.Event()

    def __enter__(self) -> "AgentServer":
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def start(self) -> None:
        path = Path(self.settings.socket_path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
        if path.exists() or path.is_symlink():
            path.unlink()

        previous_umask = os.umask(0o117)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            server.bind(str(path))
            server.listen(16)
        finally:
            os.umask(previous_umask)

        os.chmod(path, 0o660)
        try:
            os.chown(path, -1, self.settings.backend_gid)
        except (PermissionError, OSError):
            pass
        self._socket = server

    def close(self) -> None:
        self._stop.set()
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        path = Path(self.settings.socket_path)
        if path.exists() or path.is_symlink():
            path.unlink()

    def serve_forever(self) -> None:
        if self._socket is None:
            self.start()
        while not self._stop.is_set():
            server = self._socket
            if server is None:
                break
            try:
                server.settimeout(0.5)
                connection, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            worker = threading.Thread(target=self._handle_connection, args=(connection,), daemon=True)
            worker.start()

    def _handle_connection(self, connection: socket.socket) -> None:
        peer = None
        request_id = ""
        try:
            peer = self._peer_credentials(connection)
            if peer is None or peer[1] != self.settings.backend_uid:
                raise AgentError("permission_denied", "caller identity is not allowed")
            if self.settings.backend_gid and peer[2] != self.settings.backend_gid:
                raise AgentError("permission_denied", "caller group is not allowed")

            raw = self._read_request(connection)
            request = parse_request(raw, self.settings.max_request_bytes)
            request_id = request.request_id
            result = dispatch(self.settings, request)
            response = AgentResponse(request_id=request_id, status="ok", result=result)
            append_audit(self.settings, request.operation, request_id, peer, "success")
        except AgentError as exc:
            response = AgentResponse(request_id=request_id, status="error", error=str(exc), code=exc.code)
            append_audit(self.settings, "invalid_request", request_id, peer, exc.code, str(exc))
        except (ValueError, TypeError) as exc:
            response = AgentResponse(request_id=request_id, status="error", error=str(exc), code="invalid_parameters")
            append_audit(self.settings, "invalid_request", request_id, peer, "invalid_parameters", str(exc))
        except Exception as exc:
            response = AgentResponse(
                request_id=request_id,
                status="error",
                error="internal agent error",
                code="internal_error",
            )
            detail = f"{type(exc).__name__}: {exc}"
            append_audit(self.settings, "invalid_request", request_id, peer, "internal_error", detail)
        finally:
            try:
                connection.settimeout(self.settings.socket_timeout)
                connection.sendall(json.dumps(response.model_dump(), separators=(",", ":")).encode("utf-8") + b"\n")
            except OSError:
                pass
            connection.close()

    @staticmethod
    def _peer_credentials(connection: socket.socket) -> tuple[int, int, int] | None:
        option = getattr(socket, "SO_PEERCRED", None)
        if option is None:
            return None
        try:
            raw = connection.getsockopt(socket.SOL_SOCKET, option, struct.calcsize("3i"))
        except OSError:
            return None
        return struct.unpack("3i", raw)

    def _read_request(self, connection: socket.socket) -> bytes:
        connection.settimeout(self.settings.socket_timeout)
        buffer = bytearray()
        while b"\n" not in buffer:
            chunk = connection.recv(4096)
            if not chunk:
                raise AgentError("bad_request", "empty request")
            buffer.extend(chunk)
            if len(buffer) > self.settings.max_request_bytes:
                raise AgentError("request_too_large", "request exceeds size limit")
        return bytes(buffer.split(b"\n", 1)[0])
