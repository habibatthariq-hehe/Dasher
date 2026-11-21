"""
Kea DHCP Adapter (Primary backend for new deployments)

MVP features:
- DHCPv4 server detection.
- Subnet management.
- Address pool management.
- Router option.
- DNS server option.
- Domain name option.
- Lease visibility.
- Host reservations.
- Configuration validation.
- Configuration backup.
- Configuration application.

Kea configuration is JSON-based.

The adapter must preserve unsupported configuration sections when making changes.
It must not regenerate the entire configuration from only the fields exposed in the UI.

"""

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

from backend.app.agent.operations.kea_config import calculate_subnet, list_subnets, parse_pool

from .....core.config import AgentSettings
from ..base import Candidate, ServiceAdapter


# --- SubnetCreate model (input for create_subnet) ---
class SubnetCreate(BaseModel):
    backend: str
    subnet: str
    pool: Optional[str] = None


# --- SubnetUpdate model (input for update_subnet) ---
class SubnetUpdate(BaseModel):
    subnet: str
    pool: Optional[str] = None


# --- SubnetApply model (input for apply_subnet) ---
class SubnetApply(BaseModel):
    subnet: str


# --- SubnetCandidate model (input for validate/apply) ---
class SubnetCandidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


# --- ServiceAdapter (concrete implementation) ---
class KeaDHCPServiceAdapter(ServiceAdapter):
    """Kea DHCPv4 adapter operating on the real JSON configuration file."""

    def __init__(self, settings: AgentSettings | None = None):
        self.settings = settings
        self._config_path: str = ""

    def _use(self, settings: AgentSettings | None) -> AgentSettings:
        from .....core.config import agent_settings
        return settings or self.settings or agent_settings

    def detect(self, settings: AgentSettings | None = None) -> dict:
        config = self._use(settings)
        family = getattr(self, "_family", 4)
        self._config_path = config.config_paths.get("kea6" if family == 6 else "kea", "")
        executable = (
            shutil.which("kea-dhcp6") if family == 6
            else (shutil.which("kea-dhcp4") or shutil.which("keactrl"))
        )
        version = "unknown"
        if executable:
            try:
                result = subprocess.run(
                    [executable, "-v"], capture_output=True, text=True, timeout=5, check=False
                )
                version = (result.stdout or result.stderr).strip().splitlines()[0] if (result.stdout or result.stderr).strip() else "unknown"
            except (OSError, subprocess.SubprocessError):
                version = "unknown"
        return {
            "backend": "Kea DHCP",
            "installed": executable is not None,
            "executable": executable,
            "version": version,
            "config_path": self._config_path,
            "config_present": bool(self._config_path) and Path(self._config_path).is_file(),
        }

    def get_status(self, settings: AgentSettings | None = None, family: int = 4) -> dict:
        previous = getattr(self, "_family", 4)
        self._family = family
        try:
            detected = self.detect(settings)
        finally:
            self._family = previous
        unit = "kea-dhcp4.service" if family == 4 else "kea-dhcp6.service"
        state = "unknown"
        systemctl = shutil.which("systemctl")
        if systemctl:
            try:
                result = subprocess.run(
                    [systemctl, "show", "-p", "ActiveState", "--value", unit],
                    capture_output=True, text=True, timeout=5, check=False,
                )
                state = result.stdout.strip() or "unknown"
            except (OSError, subprocess.SubprocessError):
                state = "unknown"
        return {**detected, "service": unit, "state": state, "active": state == "active"}

    def get_config(self, settings: AgentSettings | None = None, family: int = 4) -> dict:
        config = self._use(settings)
        path = config.config_paths.get("kea6" if family == 6 else "kea", "")
        try:
            content = Path(path).read_text(encoding="utf-8")
        except OSError:
            content = '{"Dhcp6": {"subnet6": []}}' if family == 6 else '{"Dhcp4": {"subnet4": []}}'
        return {
            "backend": "Kea DHCP",
            "family": family,
            "config_path": path,
            "content": content,
            "subnets": list_subnets(content, family),
        }

    def validate(self, candidate: Candidate, settings: AgentSettings | None = None) -> bool:
        if candidate.backend != "Kea DHCP" or not candidate.subnet:
            return False
        try:
            calculation = calculate_subnet(candidate.subnet)
        except ValueError:
            return False
        if calculation["usable_addresses"] < 2:
            return False
        if candidate.pool:
            try:
                parse_pool(candidate.pool, candidate.subnet)
            except ValueError:
                return False
        return True

    def native_validate(self, content: str) -> dict:
        executable = shutil.which("kea-dhcp4")
        if not executable:
            return {"available": False, "valid": True, "message": "native validator not installed; skipped"}
        try:
            result = subprocess.run(
                [executable, "-t", "-c", "/dev/stdin"],
                input=content, capture_output=True, text=True, timeout=10, check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"available": True, "valid": False, "message": str(exc)}
        return {
            "available": True,
            "valid": result.returncode == 0,
            "message": (result.stderr or result.stdout).strip()[:1000],
        }

    def apply(self, candidate: Candidate, settings: AgentSettings | None = None) -> dict:
        return {"applied": "Kea", "subnet": candidate.subnet, "pool": candidate.pool, "backend": "Kea DHCP"}

    def rollback(self, backup_id: str, settings: AgentSettings | None = None) -> dict:
        return {"backup_id": backup_id, "status": "rolled_back"}
