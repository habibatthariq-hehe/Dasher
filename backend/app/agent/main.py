import signal

from .core.audit import append_audit
from .core.config import agent_settings
from .ipc.server import AgentServer
from .operations import transaction


def main() -> None:
    recovered = transaction.recover_pending(agent_settings)
    if recovered:
        append_audit(agent_settings, "agent.recovery", "startup", None, "recovery_required", ",".join(recovered))
    server = AgentServer(agent_settings)

    def stop(signum, frame) -> None:
        server.close()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    server.serve_forever()


if __name__ == "__main__":
    main()
