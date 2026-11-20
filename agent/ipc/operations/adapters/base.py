from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from .base import ServiceAdapter


class ServiceAdapter(ServiceAdapter):
    """Concrete service adapter implementations.

    Each adapter must implement the following abstract methods:
    - detect()
    - get_status()
    - get_config()
    - validate(candidate: ServiceAdapterCandidate)
    - apply(candidate: ServiceAdapterCandidate)
    - rollback(backup_id: str)

    The adapter contract is a conceptual interface. Production adapters must use typed input/output models, explicit capability definitions, and controlled operation results.
    """
