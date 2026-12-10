# TASK: Implement WireRouter UI/UX for Dasher

## Implementation status (current repo, honest)

- **Frontend:** 10 `WireRouter*` pages + `WireRouter` components + `api` + `types`; role Admin+Operator. 
- **Backend:** snapshot (live + on-disk union) + reads; WireGuard-native CRUD interfaces+peers plus **single-VPS routing profile**: `wg-quick@` boot persistence, start/stop, opt-in forwarding/NAT with forward isolation, managed routes, full/split client profiles (one-time download), Private DNS settings + BIND9 forwarders (Admin+Operator, CSRF, `wirerouter.*` audit, server secrets never returned, rollback, 422/404/409/502). Spec: `docs/superpowers/specs/2026-12-09-wirerouter-vps-profile-design.md`.
- **Implemented in frontend:** Interfaces CRUD + start/stop + routing/boot toggles; Tunnels/Peers CRUD; Full Tunnel endpoint/DNS settings and client profile creation/download; Routing managed-route add/delete; Private DNS settings + forwarders.
- **Not implemented** (rendered honestly, don't invent APIs): Multi-Core/Failover beyond single-core status, core/tunnel CRUD, commit-confirm, Live Monitor. **Real changes require root agent + `wg`/`wg-quick` + `CAP_NET_ADMIN` + `/etc/wireguard` (+ `nftables`/`sysctl` for routing).** Verified Debian 12/13 VM e2e including reboot persistence.

## Role

You are a Senior Frontend Engineer and UI/UX Engineer working on Dasher, a Linux server and network management application.

Your task is to design and implement the WireRouter frontend module based on the specification below.

WireRouter is Dasher's WireGuard network routing and multi-core management module.

## 1. First: Inspect the Existing Project

Before changing any files:

1. Inspect the repository structure.
2. Identify the existing frontend framework, routing system, component library, CSS strategy, theme system, and state management.
3. Identify existing Dasher layouts, navigation, reusable components, API clients, authentication, and permission handling.
4. Inspect existing Network Manager, Firewall Manager, and NAT Manager interfaces.
5. Check existing backend API contracts and WireRouter endpoints, if implemented.
6. Identify established naming conventions and code patterns.

Do not assume a framework, library, API endpoint, or component exists without inspecting the repository.

Do not replace existing architecture simply to implement this task.

Produce a short implementation plan before making substantial changes.

## 2. Design Direction

Product: Dasher  
Module: WireRouter  
Design direction: Modern MikroTik WinBox-inspired Network Operations Center.

Visual principles:

- Professional network administration interface.
- Dense but readable information layout.
- Dark NOC theme as the primary theme.
- Light theme supported through the existing Dasher theme system.
- Consistent spacing, typography, icons, and status indicators.
- Responsive desktop, tablet, and mobile layouts.
- Clear separation between operational monitoring and configuration.

Use existing design tokens and components where available.

Do not introduce unnecessary UI dependencies.

## 3. Main Navigation

Implement the following WireRouter navigation structure:

OVERVIEW
- Dashboard
- Live Monitor

INFRASTRUCTURE
- Core Routers
- Topology
- Interfaces

VPN MANAGEMENT
- Tunnels
- Peers
- Routing

NETWORK SERVICES
- Full Tunnel
- Private DNS
- Firewall & NAT integration

HIGH AVAILABILITY
- Multi-Core
- Failover

SYSTEM
- Configuration History
- Audit Log
- Settings

Integrate this navigation into the existing Dasher navigation system.

Do not duplicate Network Manager, Firewall Manager, or NAT Manager functionality. WireRouter should link to or integrate with their existing capabilities.

## 4. Required Pages

### A. Dashboard

Display:
- Total Core Routers.
- Online and offline Core Routers.
- Active WireGuard interfaces.
- Active and inactive tunnels.
- Total peers.
- Latest handshake information.
- RX/TX traffic.
- Core resource utilization, if available.
- DNS health.
- Routing health.
- Inter-Core connectivity.
- Alerts and recent events.

Clearly distinguish:
- Interface state.
- Latest handshake state.
- Actual connectivity health.

Never display fabricated live statistics.

### B. Core Routers

Implement:
- Core list.
- Core detail page.
- Core registration wizard.
- Core role and preference.
- Endpoint configuration.
- Provider and location metadata.
- Capability detection results.
- Resource monitoring.
- Service status.

Support endpoint types:
- Dedicated public IPv4.
- NAT VPS with UDP port forwarding.
- IPv6 endpoint.
- Private endpoint.

Do not assume every Core has a dedicated public IPv4 address.

### C. Topology

Implement an interactive network topology view.

Support:
- Hub & Spoke.
- Full Mesh.
- Custom topology.
- Core-to-Core connections.
- Site-to-Core connections.
- Node details.
- Link details.
- Connection health indicators.
- Zoom and pan.
- Node filtering.

Provide an accessible alternative to drag-and-drop interactions.

Use real backend data when available. Do not invent connections or status values.

### D. Interfaces

Implement:
- Interface list.
- Interface detail.
- Create and edit forms.
- Address configuration.
- Listen port.
- MTU.
- Key status.
- Peer count.
- Interface lifecycle actions.

Never expose stored private keys.

### E. Tunnels & Peers

Implement:
- Peer list and detail.
- Public key.
- Endpoint.
- AllowedIPs.
- PersistentKeepalive.
- Latest handshake.
- RX/TX statistics.
- Related routes.
- Client configuration export.

Support adding, editing, disabling, and removing peers according to backend capabilities and permissions.

### F. Routing

Implement:
- Route table.
- Policy routing.
- Route rules.
- Route diagnostics.
- Primary and backup path visualization.
- Route metrics.
- Route validation.
- Route state.

Do not imply that route metrics alone provide health detection or automatic failover.

### G. Full Tunnel

Implement:
- Disabled, Split Tunnel, and Full Tunnel modes.
- IPv4 and IPv6 settings.
- Gateway selection.
- Active-Standby configuration.
- Egress routing status.
- Forwarding and NAT integration.
- Kill-switch policy status.
- Client DNS policy.
- Client profile export.

The initial supported HA mode should be Active-Standby.

Do not implement automatic Active-Active behavior unless the backend explicitly supports it.

### H. Private DNS

Implement:
- DNS server list.
- Primary and secondary DNS.
- Internal zones.
- DNS records.
- Forwarders.
- Split-horizon configuration.
- Client DNS policy.
- DNS diagnostics.
- DNS health monitoring.

The recommended default design is Hybrid DNS.

Do not expose an unrestricted public DNS resolver.

### I. Multi-Core & Failover

Implement:
- Core membership.
- Primary and secondary roles.
- Core health status.
- Inter-Core connectivity.
- Failover policy.
- Route preference.
- Recovery policy.
- Failover event history.

Display actual failover state from backend data.

Never simulate a successful failover.

### J. Configuration History & Audit Log

Implement:
- Revision list.
- Configuration diff.
- Operator information.
- Timestamp.
- Apply result.
- Rollback action.
- Audit events.

Secrets must always be redacted.

## 5. Critical Configuration Workflow

All risky configuration changes must follow this workflow:

1. Edit.
2. Validate.
3. Preview.
4. Backup.
5. Apply.
6. Verify.
7. Confirm or Rollback.

Build reusable UI components for:
- Validation results.
- Configuration preview.
- Configuration diff.
- Apply progress.
- Verification results.
- Commit-confirm countdown.
- Rollback confirmation.

For changes that may interrupt administrator connectivity, support the backend's commit-confirm workflow.

Do not create a frontend-only rollback mechanism. Rollback must be coordinated with the backend.

## 6. Shared Components

Create reusable components where appropriate:

- StatusBadge
- MetricCard
- DataTable
- CoreCard
- TunnelStatus
- PeerDetails
- TopologyCanvas
- TrafficChart
- ConfigEditor
- ConfigDiff
- ValidationPanel
- ApplyWizard
- ConfirmRollbackDialog
- EventTimeline
- EmptyState
- ErrorState
- LoadingState

Follow the existing project component conventions.

## 7. API and Data Handling

- Inspect actual API contracts before connecting UI components.
- Use the existing API client and authentication mechanism.
- Respect RBAC permissions.
- Handle loading, empty, error, and unavailable states.
- Avoid hardcoded operational data.
- Do not expose private keys or credentials.
- Do not store secrets in browser logs or local storage.
- Handle unsupported OS capabilities gracefully.
- Use the backend as the source of truth for network status.

If an endpoint does not exist, do not invent a working API integration. Document the missing contract and use a clearly labeled development mock only when necessary.

## 8. Responsive Design and Accessibility

Target WCAG 2.2 AA.

Requirements:
- Keyboard navigation.
- Visible focus indicators.
- Sufficient text contrast.
- Status must not rely on color alone.
- Accessible form labels and validation messages.
- Responsive data tables.
- Accessible alternatives to drag-only interactions.
- Clear confirmation for destructive or high-impact actions.

## 9. Implementation Constraints

- Preserve existing Dasher functionality.
- Do not rewrite unrelated modules.
- Do not duplicate existing Network, Firewall, or NAT management features.
- Do not change backend behavior unless explicitly required and approved.
- Keep components modular.
- Avoid unnecessary dependencies.
- Follow current project linting and formatting rules.
- Do not claim an operation succeeded until the backend confirms it.

## 10. Testing

Run applicable:
- Type checking.
- Linting.
- Unit tests.
- Component tests.
- Existing frontend tests.
- Build verification.

Test:
- Loading states.
- Empty states.
- API errors.
- Permission denied states.
- Invalid configuration.
- Responsive navigation.
- Configuration preview.
- Apply and rollback UI states.
- Secret redaction.

Do not mark tests as passed unless they were actually executed.

## 11. Delivery

Provide:

1. Repository inspection summary.
2. Implementation plan.
3. Files created.
4. Files modified.
5. Pages and components implemented.
6. API contracts used.
7. Missing backend dependencies.
8. Tests executed and their actual results.
9. Known limitations.
10. Suggested next implementation phase.

Implement incrementally and preserve the existing Dasher architecture.
