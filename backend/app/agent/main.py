import signal

from .core.config import agent_settings
from .ipc.server import AgentServer


def main() -> None:
    server = AgentServer(agent_settings)

    def stop(signum, frame) -> None:
        server.close()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    server.serve_forever()


if __name__ == "__main__":
    main()
