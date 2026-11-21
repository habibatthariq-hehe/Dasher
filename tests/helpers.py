import os
import tempfile
import threading
from dataclasses import replace
from pathlib import Path

import backend.app.services.agent_client as agent_client
from backend.app.agent.core.config import agent_settings
from backend.app.agent.ipc.server import AgentServer

FIXTURES = Path(__file__).parent / "fixtures"


class IsolatedAgent:
    """Context manager that runs an AgentServer in a temporary directory."""

    def __init__(self, configs: dict[str, str] | None = None):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.configs = configs or {}
        self.server = None
        self.thread = None
        self.original = None

    def __enter__(self):
        for key, content in self.configs.items():
            (self.base / f"{key}.conf").write_text(content, encoding="utf-8")
        self.settings = replace(
            agent_settings,
            socket_path=str(self.base / "agent.sock"),
            backend_uid=os.getuid(),
            backend_gid=os.getgid(),
            staging_dir=str(self.base / "staging"),
            backup_dir=str(self.base / "backups"),
            log_path=str(self.base / "agent.log"),
            config_paths={key: str(self.base / f"{key}.conf") for key in self.configs},
            zone_dir=str(self.base / "zones"),
        )
        self.original = agent_client.agent_settings
        agent_client.agent_settings = self.settings
        self.server = AgentServer(self.settings)
        self.server.start()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.server.close()
        self.thread.join(timeout=2)
        agent_client.agent_settings = self.original
        self.temporary.cleanup()

    def call(self, operation: str, parameters: dict | None = None):
        return agent_client.call_agent(operation, parameters)
