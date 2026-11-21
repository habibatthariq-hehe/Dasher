# Tests

- `unit/` — fast tests for pure logic and API smoke checks.
- `integration/` — service adapter, agent/IPC, backup/restore, DB migration, and failure-path tests.
- `security/` — auth, RBAC, CSRF, rate limiting, command injection, path traversal, symlink, HTTPS, and session-expiry tests.
- `fixtures/` — reusable Kea, ISC DHCP, and BIND9 sample configurations.

Run everything with `make test`, or individual suites with `make test-unit`, `make test-integration`, `make test-security`.
Integration tests use temporary directories and isolated agents; they never modify host DHCP, DNS, or network configuration.
