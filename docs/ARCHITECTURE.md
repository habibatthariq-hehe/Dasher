# Dasher Manager — Architectural Diagram

**Version:** 1.0 (derived from TECHNICAL_DESIGN.md)

## 1. Overview

- **Frontend**: React + TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, Recharts.
- **Backend**: FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite.
- **Dasher Agent**: Privileged root service, communicates via Unix Domain Socket `/run/Dasher-manager/agent.sock`.
- **Service Adapters**: Kea DHCP, ISC DHCP, BIND9 DNS, systemd.
- **Database**: SQLite (`Dasher.db`).
- **API**: `/api/v1/...` (REST, Pydantic-validated).
- **Transaction Engine**: Config-driven atomic file replacement + backup + rollback + recovery.

## 2. Component Diagram (Mermaid)

```mermaid
graph LR
    A[Administrator] --> B[Web Browser]
    B --> C[React + TypeScript Frontend]
    C --> D[FastAPI Backend]
    D --> E[SQLite Database]
    D --> F[DHCP Kea Adapter]
    D --> G[BIND9 DNS Adapter]
    D --> H[Systemd Service Units]
    H --> I[Dasher Agent (root, restricted)]
    I --> J[Kea DHCP Adapter]
    I --> K[ISC DHCP Adapter]
    I --> L[Service Adapters (DHCP, DNS, systemd)]
    L --> D
    G --> D
    F --> D
    style A fill:#4f46e5,stroke:#333
    style C fill:#0891bae,stroke:#333
    style D fill:#d97706,stroke:#333
    style I fill:#d97706,stroke:#333
    style J fill:#2563eb,stroke:#333
    style K fill:#2563eb,stroke:#333
```

## 3. Data Flow

```
Administrator (via trusted management path)
    |
    v
Web Browser (HTTPS)
    |
    v
React + TypeScript Frontend (cannot execute OS commands)
    |
    v
FastAPI Backend (unprivileged Dasher user)
    |
    +---> SQLite DB (Dasher.db)
    |        |
    |        +---> DHCP Kea Adapter
    |        +---> BIND9 DNS Adapter
    |        +---> systemd Units
    |
    v
Unix Domain Socket: /run/Dasher-manager/agent.sock
    |
    v
Dasher Agent (root, restricted IPC, operation allowlist)
    |
    +---> Kea DHCP Adapter
    +---> ISC DHCP Adapter
    +---> BIND9 DNS Adapter
    +---> systemd Service Units
```

## 4. Key Architectural Constraints

1. No direct root execution from FastAPI.
2. No arbitrary shell execution API.
3. Native service configuration remains authoritative.
4. Service adapters must preserve unsupported configuration.
5. Configuration validation mandatory before application.
6. Backup mandatory before modifying managed files.
7. Destructive operations require explicit authorization.
8. Frontend visibility does not replace backend authorization.
9. DHCP implementations must not create conflicting listeners.
10. All privileged operations must be auditable.

## 5. Transaction Engine (Configuration Changes)

```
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

## 6. Security

- Argon2id password hashing.
- Secure server-side sessions, HttpOnly cookies, SameSite, CSRF, rate limiting.
- RBAC (backend-enforced).
- Network: backend binds `DASHER_BIND_HOST` `0.0.0.0` (not only localhost; local IP + VPN; `127.0.0.1` to restrict); agent socket local only + `SO_PEERCRED`; **HTTPS** `DASHER_REQUIRE_HTTPS`+`DASHER_COOKIE_SECURE`; **firewall + VPN separate**; **no default creds** + `bootstrap`.
- Filesystem security: root-owned config remains root-owned; backup dir not user-accessible; symlink/path traversal checks.
- Audit logs: privileged ops, no password/key storage, rollback tracking.

## 7. Service Adapters

| Adapter | Role | Notes |
|---|---|---|
| Kea DHCP | Primary backend (new deployments) | MVP features: detection, subnet/pool mgmt, reservations, leases, validation, backup, rollback |
| ISC DHCP | Legacy compatibility | End-of-life; must show persistent warning & migration to Kea |

## 8. File & Directory Layout

```
Dasher-manager/
├── frontend/
│   └── src/
├── backend/
│   └── app/
│       ├── api/
│       ├── core/
│       ├── models/
│       ├── schemas/
│       ├── services/
│       ├── repositories/
│       ├── security/
│       └── main.py
├── agent/
│   ├── core/
│   ├── ipc/
│   ├── operations/
│   ├── adapters/
│   │   ├── dhcp/kea.py
│   │   ├── adapters/isc.py
│   │   ├── dns/bind9.py
│   │   └── systemd/
│   ├── validators/
│   └── main.py
├── shared/
│   ├── contracts/
│   └── schemas/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   └── fixtures/
├── packaging/
│   ├── debian/
│   ├── rpm/
│   ├── systemd/
│   └── config/
├── docs/
│   ├── PROJECT_SPEC.md
│   └── TECHNICAL_DESIGN.md
└── scripts/
```

## 9. API Endpoints (Excerpt)

- `GET /api/v1/system/overview`
- `GET /api/v1/system/resources`
- `GET /api/v1/system/uptime`
- `GET /api/v1/network/interfaces`
- `GET /api/v1/network/routes`
- `GET /api/v1/network/resolvers`
- `GET /api/v1/dhcp/backend`
- `GET /api/v1/dhcp/status`
- `GET /api/v1/dhcp/subnets`
- `POST /api/v1/dhcp/subnets`
- `PUT /api/v1/dhcp/subnets/{id}`
- `DELETE /api/v1/dhcp/subnets/{id}`
- `GET /api/v1/dhcp/leases`
- `GET /api/v1/dhcp/reservations`
- `POST /api/v1/dhcp/reservations`
- `POST /api/v1/dhcp/validate`
- `POST /api/v1/dhcp/apply`

## 10. Future Extensions (Optional)

- nftables firewall manager
- NAT/port forwarding
- WireGuard manager
- VLAN management
- Multi-server agent architecture
- Prometheus integration
- Notification system
- Plugin SDK

---

*Diagram generated from TECHNICAL_DESIGN.md (v1.0).*
