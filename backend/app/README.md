# Dasher Manager Backend

FastAPI application implementing the Dasher Manager admin platform.

- FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite
- Unprivileged user: `dasher` (group: `dasher`)
- REST API under `/api/v1/`
- Service adapters: Kea DHCP, ISC DHCP, BIND9 DNS, systemd
- Unix Domain Socket: `/run/Dasher-manager/agent.sock` for Dasher Agent (root)
- Auth: Argon2id, secure sessions, CSRF, rate limiting
- RBAC: Admin/Operator/Viewer
