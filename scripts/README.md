# Scripts

Development and packaging utilities. Use the root `Makefile` for the common workflow:

- `make install` — install backend and frontend dependencies.
- `make migrate` — apply Alembic migrations from `backend/`.
- `make run-backend` / `make run-frontend` — start the local servers.
- `make test`, `make lint`, `make build` — quality checks.

Packaging scripts for the native Debian package will be added under `packaging/` in M12.
