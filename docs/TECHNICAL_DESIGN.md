# Dasher Manager
## Technical Design Document (TDD)

**Document Version:** 1.0  
**Status:** Implemented (v1.0 design; implementation may have evolved)  
**Related Document:** PROJECT_SPEC.md  
**Architecture:** Single-server, modular, agent-based  
**Deployment:** Native packages (.deb on Debian/Ubuntu, .rpm on Fedora/Rocky Linux)

---

# 1. Architecture Overview

Dasher Manager consists of three primary application components:

1. Frontend
2. Backend API
3. Privileged Dasher Agent

The application interacts with Linux services through controlled service adapters.

## 1.1 High-Level Architecture


                 ADMINISTRATOR
                       |
                       v
                WEB BROWSER
                       |
                       v
          +-------------------------+
          | React + TypeScript      |
          | Frontend                |
          +-------------------------+
                       |
                 HTTPS / REST
                       |
                       v
          +-------------------------+
          | FastAPI Backend         |
          |                         |
          | Authentication         |
          | Authorization           |
          | Business Logic          |
          | Validation              |
          | Audit Logging           |
          +-------------------------+
                  |          |
                  |          v
                  |     +----------+
                  |     | SQLite   |
                  |     | Database |
                  |     +----------+
                  |
             Unix Domain Socket
                  |
                  v
          +-------------------------+
          | Dasher Agent           |
          | Restricted Privileged   |
          | Operations               |
          +-------------------------+
                       |
                       v
          +-------------------------+
          | Service Adapters        |
          +-------------------------+
             |       |        |
             v       v        v
           DHCP     BIND9   systemd
             |
        +----+-----+
        |          |
        v          v
       Kea       ISC DHCP
       Adapter   Legacy Adapter
```

# 2. Technology Stack

## 2.1 Frontend

- React.
- TypeScript.
- Vite.
- Tailwind CSS.
- React Router.
- TanStack Query.
- Recharts for monitoring charts.

Responsibilities:
- Render dashboard.
- Display system information.
- Manage forms.
- Display configuration previews.
- Display operation results.
- Present audit history.
- Handle user interactions.

The frontend must not directly access Linux system files or execute operating system commands.

## 2.2 Backend

- Python 3.
- FastAPI.
- Pydantic.
- SQLAlchemy.
- Alembic.
- SQLite.

Responsibilities:
- REST API.
- Authentication.
- Authorization.
- Business logic.
- Input validation.
- Service orchestration.
- Database management.
- Audit logging.
- Agent communication.

## 2.3 Dasher Agent

The agent is a separate privileged service.

Responsibilities:
- Execute approved system operations.
- Read permitted system information.
- Validate service configurations.
- Create and restore backups.
- Manage supported systemd services.
- Apply configuration transactions.

The agent must not expose a generic shell execution API.

## 2.4 Operating System Integration

| Component | Integration |
|---|---|
| DHCP Kea | Kea configuration and control interfaces |
| DHCP ISC | dhcpd configuration and daemon validation |
| DNS | BIND9 configuration and zone files |
| Services | systemd D-Bus or controlled systemctl operations |
| System monitoring | /proc, /sys, and OS utilities |
| Network information | iproute2 |
| Database | SQLite |

Prefer structured APIs and libraries over shell commands where available.

When native commands are necessary, use fixed executable paths, argument arrays, controlled environments, timeouts, and allowlisted operations. Never concatenate user input into shell commands.

# 3. Application Directory Structure

## 3.1 Source Repository

```text
Dasher-manager/
|
+-- frontend/
|   +-- src/
|   |   +-- components/
|   |   +-- layouts/
|   |   +-- pages/
|   |   +-- hooks/
|   |   +-- services/
|   |   +-- types/
|   |   +-- utils/
|   |   +-- App.tsx
|   |   +-- main.tsx
|   +-- package.json
|
+-- backend/
|   +-- app/
|       +-- api/
|       |   +-- v1/
|       +-- core/
|       +-- models/
|       +-- schemas/
|       +-- services/
|       +-- repositories/
|       +-- security/
|       +-- main.py
|
+-- agent/
|   +-- core/
|   +-- ipc/
|   +-- operations/
|   +-- adapters/
|   |   +-- dhcp/
|   |   |   +-- kea.py
|   |   |   +-- isc.py
|   |   +-- dns/
|   |   |   +-- bind9.py
|   |   +-- systemd/
|   |   +-- networking/
|   +-- validators/
|   +-- main.py
|
+-- shared/
|   +-- contracts/
|   +-- schemas/
|
+-- tests/
|   +-- unit/
|   +-- integration/
|   +-- security/
|   +-- fixtures/
|
+-- packaging/
|   +-- debian/
|   +-- systemd/
|   +-- config/
|
+-- docs/
|   +-- PROJECT_SPEC.md
|   +-- TECHNICAL_DESIGN.md
|
+-- scripts/
+-- README.md
+-- LICENSE
```

## 3.2 Installed System Directories

Proposed layout:

```text
/usr/lib/Dasher-manager/
    backend/
    agent/
    frontend/

/etc/Dasher-manager/
    config.yaml

/var/lib/Dasher-manager/
    Dasher.db
    backups/
    operations/

/var/log/Dasher-manager/
    application.log
    agent.log

/run/Dasher-manager/
    agent.sock
    backend.pid
```

Actual service configuration locations must be discovered or configured rather than assuming every installation uses identical paths. The agent detects the distribution family from `/etc/os-release` (`backend/app/core/distro.py`): Debian-family hosts default to `/etc/bind/named.conf` and `/etc/bind/zones`, RHEL-family hosts (Fedora, Rocky Linux) to `/etc/named.conf` and `/var/named`, with matching ISC DHCP unit names (`isc-dhcp-server*` vs `dhcpd*`). `DASHER_AGENT_CONFIGS`, `DASHER_AGENT_ZONE_DIR`, and `DASHER_AGENT_UNITS` override every default.

# 4. Service Adapter Architecture

Each supported Linux service must implement a common adapter contract.

Example:

```python
from abc import ABC, abstractmethod


class ServiceAdapter(ABC):

    @abstractmethod
    def detect(self):
        pass

    @abstractmethod
    def get_status(self):
        pass

    @abstractmethod
    def get_config(self):
        pass

    @abstractmethod
    def validate(self, candidate):
        pass

    @abstractmethod
    def apply(self, candidate):
        pass

    @abstractmethod
    def rollback(self, backup_id):
        pass
```

The contract is a conceptual interface. Production adapters must use typed input/output models, explicit capability definitions, and controlled operation results.

Each adapter must also provide:
- Supported features.
- Installed version.
- Configuration locations.
- Service identifiers.
- Validation capabilities.
- Reload or restart capabilities.
- Error information.

# 5. DHCP Architecture

## 5.1 Backend Selection

The DHCP module must detect installed implementations.

```text
DHCP Manager
    |
    +-- Backend Detection
          |
          +-- Kea DHCP
          |     |
          |     +-- Kea Adapter
          |
          +-- ISC DHCP
                |
                +-- Legacy Adapter
```

The selected backend must be explicit and visible to the administrator.

The application must detect conflicting DHCP daemons before enabling or applying configurations.

## 5.2 Kea DHCP

Primary backend for new deployments.

MVP features:
- DHCPv4 server detection.
- Subnet management.
- Address pool management.
- Router option.
- DNS server option.
- Domain name option.
- Lease visibility.
- Host reservations.
- Configuration validation.
- Configuration backup.
- Configuration application.

Kea configuration is JSON-based.

The adapter must preserve unsupported configuration sections when making changes. It must not regenerate the entire configuration from only the fields exposed in the UI.

## 5.3 ISC DHCP

Legacy compatibility backend.

Supported operations:
- Detect installation.
- Read existing configuration.
- Display supported subnet and pool definitions.
- Validate candidate configuration.
- Backup configuration.
- Controlled editing of supported sections.
- Service status and logs.

ISC DHCP is end-of-life. It must display a persistent warning and migration recommendation.

Unsupported syntax must be preserved rather than silently discarded.

The MVP must not promise complete round-trip conversion between ISC DHCP configuration and an internal model.

## 5.4 DHCP Capability Matrix

| Capability | Kea | ISC DHCP |
|---|---|---|
| Detection | Yes | Yes |
| Status | Yes | Yes |
| Read configuration | Yes | Yes |
| Subnet management | Yes | Limited |
| Pool management | Yes | Limited |
| Reservations | Yes | Limited |
| Lease visibility | Yes | Yes |
| Native validation | Yes | Yes |
| Backup | Yes | Yes |
| Rollback | Yes | Yes |
| New installation | Recommended | Not recommended |

# 6. DNS Architecture — BIND9

The DNS module communicates with BIND9 through configuration files and supported administrative interfaces.

## 6.1 MVP Features

Zone management:
- Forward zone.
- Reverse zone.
- Zone metadata.
- Serial number management.

Record management:
- A.
- AAAA.
- CNAME.
- MX.
- TXT.
- NS.
- PTR.

## 6.2 Configuration Workflow

```text
Administrator Input
        |
        v
DNS Record Validation
        |
        v
Generate Candidate Zone
        |
        v
Preview Changes
        |
        v
named-checkconf
        |
        v
named-checkzone
        |
        v
Create Backup
        |
        v
Apply Configuration
        |
        v
Reload BIND9
        |
        v
Health Verification
        |
    +---+---+
    |       |
    v       v
 Success  Failure
    |       |
    v       v
 Audit   Rollback
```

The exact validation commands and configuration paths must be determined from the installed BIND9 version and system configuration.

## 6.3 DNS Safety Rules

- Validate DNS names and record types.
- Prevent duplicate conflicting records.
- Validate zone syntax.
- Increment serial numbers safely.
- Preserve unsupported zone directives.
- Never overwrite unmanaged files without an explicit adoption process.
- Verify service health after applying changes.

# 7. Configuration Transaction Engine

This is one of the most important components of Dasher Manager.

All configuration-changing modules must use a shared transaction engine.

## 7.1 Operation Lifecycle

```text
CREATED
   |
   v
VALIDATING
   |
   v
PREVIEW_READY
   |
   v
BACKUP_CREATED
   |
   v
APPLYING
   |
   v
VERIFYING
   |
   +------> SUCCEEDED
   |
   +------> ROLLING_BACK
                 |
                 +----> ROLLED_BACK
                 |
                 +----> RECOVERY_REQUIRED
```

## 7.2 Transaction Requirements

1. Generate candidate files separately.
2. Validate before applying.
3. Record the original file metadata.
4. Create a backup.
5. Use temporary files on the same filesystem when atomic replacement is possible.
6. Preserve ownership and permissions.
7. Apply changes using a controlled operation.
8. Verify service health.
9. Restore the backup on safe, recoverable failure.
10. Record the final operation state.

Atomic file replacement alone does not guarantee that a multi-file service configuration change is atomic. Multi-file operations require a transaction plan and recovery procedure.

## 7.3 Dry Run

Dry-run mode must:
- Generate candidate configuration.
- Perform validation.
- Produce a change preview.
- Avoid modifying active configuration.
- Avoid restarting or reloading services.
- Avoid creating persistent changes outside designated temporary workspace.

# 8. Dasher Agent Design

## 8.1 Process Separation

Backend:

```text
User: Dasher
Group: Dasher
Privileges: Unprivileged
```

Agent:

```text
User: root
Group: root
Privileges: Restricted by operation policy
```

Although the agent runs with root privileges, its public interface must expose only explicitly implemented operations.

## 8.2 IPC Communication

Use a Unix Domain Socket:

```text
/run/Dasher-manager/agent.sock
```

Requirements:
- Socket permissions restricted to the backend identity.
- Strict message schema.
- Operation allowlist.
- Request validation.
- Request size limits.
- Timeouts.
- Structured error responses.
- No arbitrary executable paths or shell fragments.

The agent must verify caller identity using operating-system peer credentials where supported.

## 8.3 Example Agent Request

Conceptual request:

```json
{
  "operation": "dns.validate",
  "request_id": "generated-uuid",
  "parameters": {
    "zone": "debian.lab",
    "candidate_id": "candidate-001"
  }
}
```

The request must refer to a previously staged candidate. The agent must independently verify its location, ownership, size, and allowed operation.

# 9. REST API Design

API prefix:

```text
/api/v1/
```

## 9.1 Authentication

| Method | Endpoint | Description |
|---|---|---|
| POST | /auth/login | Login |
| POST | /auth/logout | Logout |
| GET | /auth/me | Current user |

## 9.2 Dashboard

| Method | Endpoint | Description |
|---|---|---|
| GET | /system/overview | System summary |
| GET | /system/resources | CPU, RAM, disk |
| GET | /system/uptime | Uptime |
| GET | /system/services | Service status |

## 9.3 Network

| Method | Endpoint | Description |
|---|---|---|
| GET | /network/interfaces | Interface list |
| GET | /network/routes | Routing table |
| GET | /network/resolvers | Resolver information |

## 9.4 DHCP

| Method | Endpoint | Description |
|---|---|---|
| GET | /dhcp/backend | Selected backend |
| GET | /dhcp/status | DHCP status |
| GET | /dhcp/subnets | Subnet list |
| POST | /dhcp/subnets | Create subnet |
| PUT | /dhcp/subnets/{id} | Update subnet |
| DELETE | /dhcp/subnets/{id} | Delete subnet |
| GET | /dhcp/leases | Lease list |
| GET | /dhcp/reservations | Reservation list |
| POST | /dhcp/reservations | Create reservation |
| POST | /dhcp/validate | Validate candidate |
| POST | /dhcp/apply | Apply candidate |

## 9.5 DNS

| Method | Endpoint | Description |
|---|---|---|
| GET | /dns/zones | Zone list |
| POST | /dns/zones | Create zone |
| GET | /dns/zones/{id} | Zone details |
| PUT | /dns/zones/{id} | Update zone |
| DELETE | /dns/zones/{id} | Delete zone |
| GET | /dns/zones/{id}/records | DNS records |
| POST | /dns/zones/{id}/records | Create record |
| PUT | /dns/records/{id} | Update record |
| DELETE | /dns/records/{id} | Delete record |
| POST | /dns/validate | Validate configuration |
| POST | /dns/apply | Apply configuration |

## 9.6 Operations

| Method | Endpoint | Description |
|---|---|---|
| GET | /operations | Operation history |
| GET | /operations/{id} | Operation details |
| POST | /operations/{id}/rollback | Request rollback |

## 9.7 API Rules

- Validate every request with Pydantic.
- Require authorization for administrative operations.
- Use appropriate HTTP status codes.
- Apply pagination.
- Generate unique operation IDs.
- Implement idempotency for operations where appropriate.
- Avoid exposing sensitive system information.
- Do not return arbitrary filesystem paths to untrusted clients.

The endpoint definitions are proposed contracts and will be refined during implementation.

# 10. Database Design

Use SQLite for MVP.

SQLAlchemy provides database abstraction, while Alembic handles schema migrations.

## 10.1 Tables

### users

| Field | Type |
|---|---|
| id | UUID |
| username | String |
| password_hash | String |
| role | String |
| is_active | Boolean |
| created_at | DateTime |

### sessions

| Field | Type |
|---|---|
| id | UUID |
| user_id | UUID |
| token_hash | String |
| expires_at | DateTime |
| created_at | DateTime |

### service_instances

| Field | Type |
|---|---|
| id | UUID |
| service_type | String |
| implementation | String |
| version | String |
| detected | Boolean |
| status | String |
| last_detected_at | DateTime |

### configuration_backups

| Field | Type |
|---|---|
| id | UUID |
| service_instance_id | UUID |
| operation_id | UUID |
| backup_location | String |
| checksum | String |
| created_at | DateTime |

### operations

| Field | Type |
|---|---|
| id | UUID |
| user_id | UUID |
| operation_type | String |
| service_type | String |
| status | String |
| started_at | DateTime |
| completed_at | DateTime |
| error_summary | Text |

### audit_logs

| Field | Type |
|---|---|
| id | UUID |
| user_id | UUID |
| action | String |
| resource | String |
| result | String |
| created_at | DateTime |

### settings

| Field | Type |
|---|---|
| key | String |
| value | JSON |
| updated_at | DateTime |

The database must not become the authoritative source for native service configuration. Linux service files remain authoritative.

Secrets must not be stored as plaintext in the settings table.

# 11. Frontend Design

## 11.1 Main Navigation

```text
Dasher Manager
|
+-- Dashboard
|
+-- System
|   +-- Overview
|   +-- Services
|   +-- Logs
|
+-- Network
|   +-- Interfaces
|   +-- Routes
|   +-- Resolver
|
+-- DHCP
|   +-- Overview
|   +-- Subnets
|   +-- Address Pools
|   +-- Reservations
|   +-- Leases
|
+-- DNS
|   +-- Overview
|   +-- Zones
|   +-- Records
|
+-- Operations
|   +-- Pending Changes
|   +-- History
|   +-- Backups
|
+-- Administration
    +-- Users
    +-- Settings
    +-- Audit Logs
```

## 11.2 Design Principles

- Responsive layout.
- Consistent navigation.
- Clear service status indicators.
- Confirmation for destructive operations.
- Visible validation errors.
- Configuration diff preview.
- Accessible forms.
- Clear distinction between read-only and modifying operations.

# 12. Security Architecture

Security is a core requirement, not a future enhancement.

## 12.1 Authentication

- Argon2id password hashing.
- Secure server-side sessions.
- HttpOnly cookies.
- Secure cookie flag when HTTPS is enabled.
- SameSite protection.
- CSRF protection.
- Login rate limiting.
- Session revocation.

## 12.2 Authorization

Backend-enforced RBAC.

Every operation must verify:
1. User authentication.
2. User authorization.
3. Operation availability.
4. Input validity.
5. Agent operation policy.

## 12.3 Network Exposure

Default behavior:
- Backend binds `DASHER_BIND_HOST` (default `0.0.0.0`; `127.0.0.1` to restrict); `DASHER_BIND_PORT`. **Reachable on local IP / VPN, not only localhost.** **Firewall + VPN restriction separate.** **HTTPS** `DASHER_REQUIRE_HTTPS`+`DASHER_COOKIE_SECURE`. Agent local Unix + `SO_PEERCRED`, not networked.
- Agent socket is local only.
- Administrative access requires a trusted management path.
- Remote access requires HTTPS.
- No public exposure by default.

## 12.4 Filesystem Security

- Root-owned system configuration remains root-owned.
- Agent controls approved modifications.
- Backup directory is not accessible to ordinary users.
- Symlink and path traversal checks are mandatory.
- File permissions and ownership are preserved.
- Configuration writes use controlled temporary files.

## 12.5 Audit Security

Audit logs must:
- Record privileged operations.
- Avoid storing passwords and private keys.
- Protect against unauthorized modification.
- Record rollback attempts and outcomes.

# 13. Systemd Services

Proposed units:

```text
Dasher-backend.service
Dasher-agent.service
```

The backend:
- Runs as unprivileged Dasher.
- Uses a dedicated working directory.
- Has limited filesystem access.
- Does not receive unrestricted sudo privileges.

The agent:
- Runs as root.
- Has a narrow IPC interface.
- Uses explicit operation policies.
- Applies systemd hardening options where compatible with its required functionality.

Both units must support predictable startup, shutdown, and failure reporting.

# 14. Package Design (.deb and .rpm)

Package name:

```text
dasher-manager
```

The same payload ships as a `.deb` on Debian/Ubuntu (maintainer scripts in
`packaging/debian/`) and as an `.rpm` on Fedora/Rocky Linux
(`packaging/rpm/dasher-manager.spec`, built by `scripts/build_rpm.py`
sharing the staging code in `scripts/build_deb.py`). Differences are
limited to packaging mechanics and dependency names: systemd units go to
`/usr/lib/systemd/system` in the RPM, service accounts are created with
`useradd` instead of `adduser`, RHEL package names apply (`iproute`,
`procps-ng`, `bind`, `kea-dhcp4`, `dhcp-server`), Rocky/RHEL 9 requires
`python3.11`, and the RPM relabels Dasher trees with `restorecon` for
SELinux. Lifecycle behaviour (install, upgrade, remove semantics) mirrors
the Debian scripts through RPM scriptlets.

Both packages must provide:

- Application binaries and Python environment.
- Compiled frontend assets.
- systemd service units.
- Default application configuration.
- Dedicated service accounts.
- Installation and upgrade scripts.
- Removal scripts.

Package lifecycle requirements:

### Install
- Create service accounts.
- Create directories.
- Set ownership and permissions.
- Initialize application database.
- Install service definitions.

### Upgrade
- Preserve administrator settings.
- Preserve database and backups.
- Run database migrations safely.
- Avoid overwriting unmanaged service configurations.

### Remove
- Stop application services.
- Remove application binaries when requested.
- Preserve administrator data by default.
- Provide a separate, explicit purge process.

# 15. Testing Strategy

## 15.1 Unit Tests

- Input validation.
- Configuration parsing.
- Service adapters.
- Authorization.
- Transaction engine.
- Database models.

## 15.2 Integration Tests

- Kea configuration validation.
- ISC DHCP configuration validation.
- BIND9 zone validation.
- systemd service detection.
- Agent communication.
- Backup and restore.

## 15.3 Security Tests

- Unauthorized API access.
- Privilege escalation attempts.
- Command injection.
- Path traversal.
- Symlink attacks.
- CSRF and XSS.
- Invalid agent requests.
- Session expiration.

## 15.4 Failure Tests

- Invalid candidate configuration.
- Service restart failure.
- Missing service binaries.
- Permission errors.
- Disk write failures.
- Interrupted transactions.
- Backup restoration failures.

All integration tests must run in disposable virtual machines or isolated test environments rather than modifying a production server.

# 16. Development Milestones

| Milestone | Technical Deliverable |
|---|---|
| M1 | Repository and development environment |
| M2 | Backend foundation |
| M3 | Frontend foundation |
| M4 | Authentication and RBAC |
| M5 | Dasher Agent and IPC |
| M6 | System monitoring |
| M7 | Kea adapter |
| M8 | ISC legacy adapter |
| M9 | BIND9 adapter |
| M10 | Transaction engine |
| M11 | Integration and security tests |
| M12 | Debian packaging |

# 17. Architectural Constraints

1. No direct root execution from FastAPI.
2. No arbitrary shell execution API.
3. Native service configuration remains authoritative.
4. Service adapters must preserve unsupported configuration.
5. Configuration validation is mandatory before application.
6. Backup is mandatory before modifying managed files.
7. Destructive operations require explicit authorization.
8. Frontend visibility does not replace backend authorization.
9. DHCP implementations must not create conflicting listeners.
10. All privileged operations must be auditable.

# 18. Future Architecture Extensions

Potential future modules:

- nftables firewall manager.
- NAT and port forwarding.
- WireGuard manager.
- VLAN management.
- Multi-server agent architecture.
- Network topology visualization.
- Prometheus integration.
- Notification system.
- Plugin SDK.

These extensions must preserve the security boundaries and service adapter model established in version 1.0.

---

**End of Technical Design Document v1.0**
