"""Reach a remote server's agent over SSH, speaking the existing agent protocol.

The agent on a remote host keeps its own allowlist and peer checks; this module
only carries the same newline-delimited JSON frames over an SSH child process
running `socat - UNIX-CONNECT:<agent socket>`. Nothing listens on the network on
the remote host and no shell is involved beyond that fixed command.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..agent.core.config import agent_settings
from .agent_client import MAX_RESPONSE_BYTES, AgentError

SSH_OPTIONS = (
    "-o BatchMode=yes",
    "-o StrictHostKeyChecking=yes",
    "-o ConnectTimeout=5",
    "-o ServerAliveInterval=10",
    "-o ServerAliveCountMax=3",
)


@dataclass(frozen=True)
class RemoteTarget:
    host: str
    ssh_user: str
    ssh_port: int
    agent_socket: str
    known_hosts: str | None = None


def ssh_key_path() -> Path:
    return Path(os.getenv("DASHER_SSH_KEY") or "/var/lib/dasher-manager/ssh/id_ed25519")


def known_hosts_path(server_id: str) -> Path:
    base = Path(os.getenv("DASHER_KNOWN_HOSTS_DIR") or "/var/lib/dasher-manager/ssh")
    return base / f"known_hosts.{server_id}"


def _ssh_binary() -> str:
    ssh = shutil.which("ssh")
    if ssh is None:
        raise AgentError("ssh_unavailable", "ssh client not found on this host (install openssh-client)")
    return ssh


def _socat_available() -> bool:
    return shutil.which("socat") is not None


def _host_keys(target: RemoteTarget) -> tuple[list[str], list[tuple[str, str]]]:
    """Read the host keys and their SHA256 fingerprints without trusting them yet."""
    ssh_keyscan = shutil.which("ssh-keyscan")
    ssh_keygen = shutil.which("ssh-keygen")
    if ssh_keyscan is None or ssh_keygen is None:
        raise AgentError("ssh_unavailable", "ssh-keyscan and ssh-keygen are needed (install openssh-client)")
    result = subprocess.run(
        [ssh_keyscan, "-p", str(target.ssh_port), "-T", "5", target.host],
        capture_output=True, text=True, timeout=20, check=False,
    )
    keys = [line for line in result.stdout.splitlines() if line and not line.startswith("#")]
    if not keys:
        raise AgentError("host_unreachable", f"could not read the SSH host key from {target.host}:{target.ssh_port}")
    with tempfile.NamedTemporaryFile("w", suffix=".known_hosts", delete=False) as handle:
        handle.write("\n".join(keys) + "\n")
        temp_path = handle.name
    try:
        # `ssh -Q fingerprint` was removed in OpenSSH 10; ssh-keygen -l is stable.
        listed = subprocess.run(
            [ssh_keygen, "-l", "-E", "sha256", "-f", temp_path],
            capture_output=True, text=True, timeout=10, check=False,
        )
    finally:
        Path(temp_path).unlink(missing_ok=True)
    fingerprints: list[tuple[str, str]] = []
    for line in listed.stdout.splitlines():
        match = re.match(r"^\d+ (\S+) \S+ \((.+)\)$", line.strip())
        if match:
            fingerprints.append((match.group(2).lower(), match.group(1)))
    if not fingerprints:
        raise AgentError("host_unreachable", f"could not compute the host key fingerprint for {target.host}")
    return keys, fingerprints


def _preferred(fingerprints: list[tuple[str, str]]) -> str:
    for key_type, fingerprint in fingerprints:
        if key_type == "ed25519":
            return fingerprint
    return fingerprints[0][1]


def probe_host_key(target: RemoteTarget) -> str:
    """Return the SHA256 fingerprint of the host key, without trusting it yet."""
    return _preferred(_host_keys(target)[1])


def pin_host_key(target: RemoteTarget, server_id: str, fingerprint: str) -> Path:
    keys, fingerprints = _host_keys(target)
    if fingerprint not in {value for _key_type, value in fingerprints}:
        raise AgentError("host_key_mismatch", f"the host key of {target.host} does not match the confirmed fingerprint")
    path = known_hosts_path(server_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(keys) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def call_remote_agent(target: RemoteTarget, operation: str, parameters: dict | None = None, timeout: float = 15.0) -> dict:
    if not _socat_available():
        raise AgentError("socat_unavailable", "socat is required for remote servers (install socat)")
    key = ssh_key_path()
    if not key.is_file():
        raise AgentError("ssh_key_missing", "the backend SSH key is missing; run: sudo dasher-admin ssh-key-init")
    if not target.known_hosts or not Path(target.known_hosts).is_file():
        raise AgentError("host_key_unconfirmed", f"the SSH host key of {target.host} has not been confirmed yet")
    ssh = _ssh_binary()
    payload = {
        "operation": operation,
        "request_id": uuid.uuid4().hex,
        "parameters": parameters or {},
    }
    command = [
        ssh,
        *SSH_OPTIONS,
        "-o", "IdentitiesOnly=yes",
        "-o", f"UserKnownHostsFile={target.known_hosts}",
        "-i", str(key),
        "-p", str(target.ssh_port),
        "-T",
        f"{target.ssh_user}@{target.host}",
        f"socat - UNIX-CONNECT:{shlex.quote(target.agent_socket)}",
    ]
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=False,
        )
    except OSError as exc:
        raise AgentError("agent_unavailable", f"could not start ssh: {exc}") from exc
    try:
        stdout, stderr = process.communicate(
            json.dumps(payload, separators=(",", ":")).encode("utf-8") + b"\n",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise AgentError("agent_unavailable", "the remote agent did not respond in time") from None
    if len(stdout) > MAX_RESPONSE_BYTES:
        raise AgentError("agent_protocol_error", "agent response exceeds size limit")
    line = stdout.split(b"\n", 1)[0]
    if not line:
        detail = stderr.decode("utf-8", "replace").strip()[-300:]
        raise AgentError("agent_unavailable", f"no response from {target.host}: {detail or 'connection failed'}")
    try:
        response = json.loads(line)
    except ValueError as exc:
        raise AgentError("agent_protocol_error", "agent response was not valid JSON") from exc
    if response.get("status") != "ok":
        raise AgentError(response.get("code", "agent_error"), response.get("error", "agent request failed"))
    return response.get("result") or {}


def local_target() -> RemoteTarget:
    return RemoteTarget(
        host="localhost",
        ssh_user="dasher",
        ssh_port=22,
        agent_socket=agent_settings.socket_path,
    )
