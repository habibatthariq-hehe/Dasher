# Dasher Manager
## Project Specification

**Document Version:** 1.0  
**Status:** Implemented (v1.0 scope complete; design baseline document)  
**Project Type:** Open-source Linux Server Administration Platform  
**Target OS:** Debian 12/13, Ubuntu Server LTS, Fedora 41+, Rocky Linux 9/10  
**Deployment:** Native packages (.deb for Debian/Ubuntu, .rpm for Fedora/Rocky Linux)  
**Architecture:** Single-server  
**Frontend:** React + TypeScript  
**Backend:** Python + FastAPI  
**DHCP:** Kea DHCP + ISC DHCP compatibility  
**DNS:** BIND9

---

# 1. Project Overview

Dasher Manager is a web-based Linux server administration platform designed to simplify the management of Linux server infrastructure, particularly network-related services.

The platform provides a centralized web interface for managing server configuration, monitoring services, and performing administrative operations.

Dasher Manager integrates with existing Linux services rather than replacing their underlying functionality.

Its primary objective is to make Linux server administration more accessible, consistent, auditable, and reliable.

# 2. Project Vision

To build a modular, secure, and extensible administration platform that provides centralized management of Linux server infrastructure through a modern web interface.

# 3. Project Objectives

1. Centralize Linux server administration.
2. Simplify DHCP and DNS configuration management.
3. Provide network and system monitoring.
4. Reduce manual configuration errors.
5. Implement configuration backup and rollback.
6. Provide configuration preview and dry-run functionality.
7. Maintain an audit trail of administrative operations.
8. Support future service modules through a modular architecture.

# 4. Target Users

- Linux system administrators.
- Network administrators.
- IT infrastructure engineers.
- Linux learners and laboratory administrators.
- Small and medium infrastructure operators.

# 5. Scope

## 5.1 Initial Scope — MVP 1.0

### A. Authentication & Access Control

- Administrator login.
- Session management.
- Password hashing.
- Role-based access control.
- Session expiration.
- Login activity logging.

### B. Dashboard

Display:
- Hostname.
- Operating system and kernel version.
- CPU utilization.
- Memory utilization.
- Disk utilization.
- Network interface information.
- System uptime.
- Service status.
- Recent administrative activities.

### C. System Management

- View system information.
- View systemd service status.
- Start and stop supported services.
- Restart supported services.
- View service logs.
- Monitor resource utilization.

### D. Network Management

- List network interfaces.
- Display interface state.
- Display assigned IP addresses.
- Display interface statistics.
- Display routing table.
- Display DNS resolver configuration.

Initial network configuration editing is excluded from MVP to avoid accidentally disrupting the management connection.

### E. DHCP Management

Support two DHCP implementations.

**Kea DHCP**
- Detect installed Kea components.
- View DHCP configuration.
- Manage DHCPv4 subnets.
- Manage DHCPv6 subnets and prefixes (delegation where supported by the installed Kea version).
- Manage address pools for both address families.
- Manage DHCP reservations for both address families.
- View active DHCPv4 and DHCPv6 leases.
- Validate configuration.
- Apply configuration.
- Reload or restart the service when necessary.

**ISC DHCP — Legacy Compatibility**
- Detect existing ISC DHCP installations.
- Read existing configuration.
- Display DHCPv4 subnet and pool information where parsing is supported.
- Display legacy DHCPv6 subnet/prefix declarations where parsing is supported (read-only in MVP).
- Validate configuration using the installed daemon.
- Provide controlled configuration editing for supported DHCPv4 sections.
- Backup and restore configuration.
- Display an end-of-life warning.
- Provide migration guidance toward Kea.

Kea is the recommended implementation for new installations.

ISC DHCP support is provided for legacy environments only. It must not be installed automatically.

Kea and ISC DHCP must not be allowed to compete for the same interface and DHCP service simultaneously without an explicitly supported and validated configuration.

### F. DNS Management — BIND9

- Detect BIND9 installation.
- View DNS service status.
- Manage forward zones.
- Manage reverse zones.
- Manage DNS records:
  - A
  - AAAA
  - CNAME
  - MX
  - TXT
  - NS
  - PTR
- Validate DNS configuration.
- Validate DNS zone files.
- Apply configuration.
- Reload BIND9.
- View service logs.

### G. Configuration Safety

All supported configuration changes must follow a controlled workflow:

1. Validate administrator input.
2. Generate a candidate configuration.
3. Display a change preview.
4. Validate the candidate configuration.
5. Create a backup.
6. Apply the configuration atomically where supported.
7. Verify service health.
8. Record the result.
9. Roll back if verification fails and recovery is safe.

### H. Audit Logging

Record:
- Administrator identity.
- Operation type.
- Target service.
- Timestamp.
- Configuration change summary.
- Operation status.
- Error details.
- Rollback status.

Sensitive values and private credentials must never be written into ordinary audit logs.

# 6. Non-Functional Requirements

## 6.1 Security

- Backend must not run as root.
- Privileged operations must be delegated to a restricted Dasher Agent.
- No arbitrary shell execution through API requests.
- All administrative endpoints require authentication.
- Apply role-based authorization.
- Validate all user input.
- Protect against CSRF, XSS, command injection, and path traversal.
- Use secure session cookies.
- Restrict management access to trusted interfaces.
- Require HTTPS for remote administration.
- Protect configuration backups with appropriate filesystem permissions.

## 6.2 Reliability

- Configuration changes must be recoverable.
- Failed configuration validation must prevent application.
- Service health must be checked after changes.
- Backup creation must happen before destructive modifications.
- Operations must avoid leaving partially written configuration files.

## 6.3 Performance

- Dashboard should load efficiently on a modest Debian server.
- Monitoring should avoid unnecessary system polling.
- Long-running operations must not block API request processing.
- Use pagination for large audit and lease datasets.

## 6.4 Maintainability

- Modular service adapters.
- Separation of frontend, backend, and privileged agent.
- Automated testing.
- Versioned API.
- Database migrations.
- Documented configuration formats.

## 6.5 Compatibility

Supported targets:
- Debian 12 (Bookworm) and Debian 13 (Trixie).
- Ubuntu Server 22.04 / 24.04 / 26.04 LTS.
- Fedora 41 and later.
- Rocky Linux 9 and 10.
- systemd.
- x86_64.

Distribution-specific defaults (BIND config paths and zone directory, ISC
DHCP unit names, package tooling) are selected from `/etc/os-release` at
runtime; see `backend/app/core/distro.py`. Other architectures (arm64 is
not built yet) may be considered later.

# 7. User Roles

| Role | Permissions |
|---|---|
| Administrator | Full administration |
| Operator | Approved service operations |
| Viewer | Read-only access |

Authorization must be enforced by the backend, not only by frontend visibility.

# 8. Deployment Requirements

Dasher Manager is distributed as native packages: `.deb` for Debian/Ubuntu and `.rpm` for Fedora/Rocky Linux, from the same payload and systemd units.

Expected installation behavior:

- Install application files.
- Create dedicated system users.
- Create required directories.
- Register systemd services.
- Initialize the database.
- Install default configuration.
- Provide an initial administrator setup process.

The installer must not silently modify existing DHCP, DNS, firewall, or network configurations.

# 9. MVP Acceptance Criteria

The MVP is considered complete when:

1. The application installs successfully on supported Debian, Ubuntu, Fedora, and Rocky Linux versions.
2. An administrator can authenticate.
3. The dashboard displays accurate system information.
4. The application detects installed DHCP and BIND9 services.
5. DHCPv4 configuration can be safely managed for supported backends.
6. BIND9 zones and supported records can be managed.
7. Invalid configurations are rejected.
8. Configuration previews are available.
9. Backups are created before applying changes.
10. Failed changes can be recovered.
11. Administrative operations are recorded.
12. The backend cannot execute arbitrary shell commands through user-controlled input.

# 10. Development Roadmap

| Phase | Deliverable |
|---|---|
| 1 | Core application, authentication, dashboard |
| 2 | System and network monitoring |
| 3 | Kea DHCP management |
| 4 | ISC DHCP legacy compatibility |
| 5 | BIND9 DNS management |
| 6 | Backup, preview, validation, rollback |
| 7 | Security hardening and testing |
| 8 | Debian packaging and release |

# 11. Out of Scope for MVP

- Multi-server orchestration.
- Kubernetes management.
- Cloud infrastructure management.
- Advanced VLAN configuration.
- Advanced routing management.
- Firewall rule editor.
- WireGuard management.
- Mail server management.
- Advanced DHCPv6 features (prefix delegation beyond basic subnet/pool management, DHCPv6-only advanced options).
- Plugin marketplace.

These features may be introduced in subsequent releases.

# 12. Project Success Criteria

Dasher Manager must demonstrate that a system administrator can perform common DHCP and DNS administrative tasks through a centralized web interface while retaining the reliability, security, and native behavior of Linux services.

The project must prioritize safe configuration management over feature quantity.

---

**End of Project Specification v1.0**


## WireRouter (WireGuard)

Implemented `wirerouter.snapshot` (unions live kernel state with on-disk `/etc/wireguard` configs) + `GET /api/v1/wirerouter/*`; **WireGuard-native CRUD interfaces + peers** `POST`/`PATCH`/`PUT`/`DELETE`, Admin+Operator, safe backup+atomic+apply+verify+rollback, no server private/preshared keys in output, `wirerouter.*` audit, 422/404/409/502. **Single-VPS routing profile implemented and VM-verified**: `wg-quick@` boot persistence, interface start/stop, opt-in forwarding/NAT with forward isolation, managed routes, full/split client profiles (one-time download; client private key returned once, never persisted), Private DNS settings with BIND9 forwarders. Multi-core failover remains status-only. Backend bind defaults to `DASHER_BIND_HOST=0.0.0.0` + `DASHER_BIND_PORT=8000` and can be changed from Administration (all interfaces / loopback / specific local interface) with immediate agent-applied restart, reboot persistence via systemd drop-in, health-checked rollback, and `dasher-admin bind-address` terminal recovery. Verified on Debian 12 and 13 VMs including reboot persistence.
