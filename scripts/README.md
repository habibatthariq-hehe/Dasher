# Scripts

Development and packaging utilities. Use the root `Makefile` for the common workflow:

- `make install` — install backend and frontend dependencies.
- `make migrate` — apply Alembic migrations from `backend/`.
- `make run-backend` / `make run-frontend` / `make run-agent` — start the local services.
- `make test`, `make test-frontend`, `make lint`, `make build` — quality checks.
- `make deb` / `make deb-verify` — build and verify the Debian package.
- `make rpm` / `make rpm-verify` — build and verify the Fedora/Rocky RPM.

`build_deb.py` stages the package tree and calls `dpkg-deb` when available; `build_rpm.py` shares that staging and calls `rpmbuild` with `packaging/rpm/dasher-manager.spec` when available. See [packaging/README.md](../packaging/README.md).
