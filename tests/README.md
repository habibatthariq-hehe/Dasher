# Tests

- `unit/` — fast tests for component logic, adapters, agent IPC, transactions, auth, DNS deletion and packaging.
- `integration/` — service adapter, agent/IPC, backup/restore, DB migration, and failure-path tests.
- `security/` — auth, RBAC, CSRF, rate limiting, command injection, path traversal, symlink, HTTPS, and session-expiry tests.
- `fixtures/` — reusable Kea, ISC DHCP, and BIND9 sample configurations.

Run everything with `make test`, or individual suites with `make test-unit`, `make test-integration`, `make test-security`, `make deb-verify`. Frontend Vitest security tests run with `make test-frontend`.
Integration tests use temporary directories and isolated agents; they never modify host DHCP, DNS, or network configuration.
