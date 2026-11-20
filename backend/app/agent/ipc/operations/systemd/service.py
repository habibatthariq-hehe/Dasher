"""
Systemd Adapter (Legacy Compatibility)

Proposed units:
- Dasher-backend.service
- Dasher-agent.service

The backend runs as unprivileged Dasher user with limited filesystem access.
The agent runs as root with a narrow IPC interface.

"""

from abc import ABC, abstractmethod

from .base import ServiceAdapter

# --- ServiceAdapter (concrete implementation) ---
class SystemdServiceAdapter(ServiceAdapter):
    """Systemd service adapter implementing ServiceAdapter."""

    def detect(self):
        return "systemd"

    def get_status(self):
        return {"detected": True, "status": "active"}

    def get_config(self):
        return {"service_type": "systemd", "implementation": "systemd"}

    def validate(self, candidate):
        # Placeholder: validate candidate service
        return True

    def apply(self, candidate):
        return {"status": "applied"}

    def rollback(self, backup_id):
        return {"backup_id": backup_id, "status": "rolled_back"}
