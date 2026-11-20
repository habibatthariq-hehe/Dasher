"""
Systemd Adapter (Legacy Compatibility)

Proposed units: Dasher-backend.service, Dasher-agent.service.
"""

from abc import ABC, abstractmethod

class ServiceAdapter(ABC):
    @abstractmethod
    def detect(self):
        pass

    @abstractmethod
    def get_status(self):
        pass

    @abstractmethod
    def get_config(self):
        pass

    @abstractmethod
    def validate(self, candidate):
        pass

    @abstractmethod
    def apply(self, candidate):
        pass

    @abstractmethod
    def rollback(self, backup_id):
        pass
