# Dasher Manager Backend

FastAPI application implementing the Dasher Manager admin platform.

- FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite
- Unprivileged user: `dasher` (group: `dasher`)
- REST API under `/api/v1/` (see `app/api/v1/router.py`)
- Authentication: Argon2id, secure cookie sessions, CSRF, rate limiting, RBAC
- Privileged operations delegated to the root agent via `/run/Dasher-manager/agent.sock`
- Service adapters: Kea DHCPv4/v6, ISC DHCP legacy (v4 + read-only v6), BIND9 DNS, systemd
- Real monitoring from `/proc`, `/sys`, `ip` and `systemctl` (`app/services/monitoring.py`)
- Configuration transactions with state machine, backups and rollback (`app/agent/operations/transaction.py`)

Run with `make run-backend`, or `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`.
