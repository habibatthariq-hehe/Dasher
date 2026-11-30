# Dasher Manager FigCraft Design Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a distinctive, accessible FigCraft design for Dasher Manager web administration, covering shared app shell, core screens, safe-change states, responsive mobile, and honest empty/loading/error states.

**Architecture:** Build a FigCraft document with reusable variable collections, text styles, components, and page-level frames. Use a ledger-like operations identity centered on a change ledger. Keep source code unchanged. Verify every frame by inspecting FigCraft JSON and screenshots, not by claiming a running app was tested.

**Tech Stack:** FigCraft MCP, FigCraft frames/components/variables/styles, React + TypeScript + Tailwind + TanStack Query + Recharts existing app context, Debian 12/13 target.

**Spec:** `docs/superpowers/plans/2026-11-27-dasher-manager-figcraft-design.md` and approved design direction in conversation.

## Global Constraints

- Product name: Dasher Manager.
- Audience: Administrator, Operator, Viewer roles; Operators change DHCP/DNS, Viewers inspect, Administrators manage users/settings/audit.
- Primary job: inspect Linux server state and make DHCP/DNS changes safely with preview, validation, backup, apply, verify, rollback, audit.
- No source code changes unless user later asks.
- No generated logo, avatar, fake people, fake testimonials, fake activity, fake diffs, or fake statistics.
- Real data slots use `[REAL DATA]` or honest empty state; no invented IPs, serials, hostnames, counts, timestamps, or audit rows.
- No em dash in any created text.
- No all-caps labels, no eyebrow labels, no accenting a single word in a headline, no generic CTAs such as Get Started, no template chrome.
- No bento-grid default, no 3-pricing, no 4-column template footer, no generic Lucide-style icon set, no decorative dots/stripes/glow/gradient/glass/shadow-everything.
- Navigation only to real destinations represented in design: Dashboard, System, Network, DHCP, DNS, Operations, Administration.
- Viewer does not see mutating controls. Administrator-only screens are separated.
- Safe-change semantics match backend: preview, validate, backup, apply, verify, rollback, audit. Dangerous actions require confirmation. Deletion uses real adoption-token workflow where applicable.
- Light theme default. Dark theme tokens and working theme toggle are included in design; no shipped code claim.
- Mobile layout reflows; no horizontal overflow; tap targets at least 44px; bottom nav does not cover content; safe areas respected in implementation notes.
- Keyboard order follows visual order; visible focus; dialogs close with Escape; no `outline:none` without replacement; reduced motion respected; WCAG AA contrast target.
- No render/run claim for source app; FigCraft static design verification only.

Token values:

- `paper` `#F4F5F2`
- `surface` `#FFFFFF`
- `ink` `#18211F`
- `muted` `#5C6662`
- `rule` `#D4DBD8`
- `signal` `#0F6B5B`
- `danger` `#B42318`
- `warning` `#9A5B00`
- `success` `#1F7A4D`
- Base spacing 4px; common steps 4, 8, 12, 16, 24, 32, 48, 64.
- Radius controls 4px; panels 8px.
- Type scale H1 32/40, H2 24/32, H3 18/24, body 15/22, small 13/18, data 13/18.
- Heading font: `STIX Two Text`, 600. Body/UI font: `Adwaita Sans`, 400/500/600.
- FigCraft font fallback reason: Fraunces and Source Sans 3 are not installed in FigCraft; STIX Two Text and Adwaita Sans are installed and keep heading/body distinct.

Dial: **ENERGY 1 / RHYTHM 2 / MOTION 1**.

## Review Focus

- Real data absent: all metrics, IPs, hostnames, serials, timestamps, audit rows, diffs, users, and service states must not look fabricated; empty or `[REAL DATA]` is shown.
- Permission differences: Viewer cannot see mutating controls; Operator cannot see Administration; Administrator-only actions are separated.
- Dangerous actions: apply, rollback, delete, recovery required, ISC legacy warning, adoption-token deletion require explicit confirmation and clear outcome.
- Safe-change failure: validation fails, apply fails, verify fails, rollback starts, rollback completes, recovery required states are designed, not hidden.
- Narrow widths: mobile stacking, no horizontal overflow, no clipped text, no sidebar-only navigation, no content under bottom nav.
- Async states: loading, empty, error for every data view; no indefinite blank screen.
- Accessibility: contrast, focus, keyboard, labels, reduced motion, 44px targets.
- No fake assets: logo is text `Dasher`, no avatar images, no generated icons.
- Real navigation: no links to undesigned pages.
- Source app not modified or run; verification is FigCraft inspection and screenshots only.

## Task 1: Create FigCraft document shell and token system

**Files:**
- Create: FigCraft pages in current `Untitled` document.
- Create: FigCraft variable collection `Dasher Tokens`.
- Create: FigCraft text styles for H1, H2, H3, body, small, data.

**Interfaces:**
- Consumes: approved token values above.
- Produces: variables `paper`, `surface`, `ink`, `muted`, `rule`, `signal`, `danger`, `warning`, `success`; modes `Light`, `Dark`; text styles `H1`, `H2`, `H3`, `Body`, `Small`, `Data`.

- [ ] **Step 1: Inspect current document**

Run `figcraft_inspect_document` with `allPages: true`, `depth: 3`.
Expected: empty page, no styles, no variables.

- [ ] **Step 2: Verify fonts**

Run `figcraft_run_command` `text.fonts`.
Expected: `STIX Two Text` and `Adwaita Sans` are installed; no missing-font claim before checking `text.missingFonts`.

- [ ] **Step 3: Create pages**

Create pages named `Shell`, `Dashboard`, `DHCP`, `DNS`, `Operations`, `Administration`, `System`, `States`, `Mobile`, `Design Notes`.
Expected: `page.list` returns real pages; no divider links.

- [ ] **Step 4: Create variable collection**

Create `Dasher Tokens` with modes `Light`, `Dark`.
Create color variables exactly with approved values. Dark mode values are designed but not invented branding; verify contrast before shipping.
Expected: `variable.list` returns variables.

- [ ] **Step 5: Create text styles**

Create text styles using `STIX Two Text` and `Adwaita Sans`, approved sizes/line heights, sentence case, no all caps.
Expected: `style.list` returns text styles; `text.missingFonts` returns no missing fonts for used families.

- [ ] **Step 6: Verify**

Run `figcraft_inspect_document`; run `text.missingFonts`.
Expected: variables/styles present; no missing fonts; no fake content.

## Task 2: Build shared app shell components

**Files:**
- Create: FigCraft components on `Shell` page.

**Interfaces:**
- Consumes: Task 1 tokens/styles.
- Produces: components `AppShell`, `Sidebar`, `MobileNav`, `PageHeader`, `SafeAction`, `StatusBadge`, `DataRow`, `LedgerRow`, `EmptyState`, `LoadingState`, `ErrorState`, `ConfirmDialog`, `ThemeToggle`, `RoleBadge`, `Button`, `IconButton`, `Input`, `Select`, `Textarea`, `Checkbox`, `Radio`, `Table`, `Tabs`, `FilterBar`.

- [ ] **Step 1: Create shell layout**

Create desktop `AppShell` 1440x900 with grouped sidebar, page header, main work area, audit/operation rail.
Sidebar groups: `Dashboard`; `System`, `Network`; `DHCP`, `DNS`; `Operations`; `Administration`. Active marker uses shape/weight plus `signal`, not color alone. No collapse clipping. No fake user photo; account shows `[REAL DATA]` or `Account`.
Expected: no dead nav, no extra destinations.

- [ ] **Step 2: Create mobile shell**

Create `MobileNav` 390x844 with stacked page, safe-change full width, compact bottom nav for primary destinations, trigger label, no content covered, reserved bottom space.
Expected: no horizontal overflow; 44px targets; primary destinations real.

- [ ] **Step 3: Create controls**

Create accessible `Button`, `IconButton`, `Input`, `Select`, `Textarea`, `Checkbox`, `Radio`, `Tabs`, `FilterBar`.
Every control has visible label or accessible name in notes; disabled state is not color-only; hover/active/disabled/focus states represented.
Expected: no clickable divs in implementation notes; no dead controls.

- [ ] **Step 4: Create status and ledger patterns**

Create `StatusBadge` for real states only; `LedgerRow`; `DataRow`; `SafeAction`.
No decorative dots. Status uses text plus shape/color, not color alone.
Expected: `SUCCEEDED`, `ROLLED_BACK`, `RECOVERY_REQUIRED`, `VALIDATING`, `PREVIEW_READY`, `BACKUP_CREATED`, `APPLYING`, `VERIFYING`, `ROLLING_BACK`, `CREATED`, `warning`, `danger`, `success` are real states, not invented data.

- [ ] **Step 5: Create state components**

Create `EmptyState`, `LoadingState`, `ErrorState`, `ConfirmDialog`, `ThemeToggle`, `RoleBadge`.
Empty says why and next action. Loading says what is loading. Error says what failed and next step. Dialog closes with Escape in notes. Theme toggle has real light/dark modes.
Expected: no placeholder empty state as product shot; no skeleton fake data.

- [ ] **Step 6: Verify components**

Run `component.list`, `figcraft_get_node`, screenshot `Shell`.
Expected: components named correctly; no dead controls; no generated assets.

## Task 3: Design Dashboard

**Files:**
- Create: frames on `Dashboard` page.

**Interfaces:**
- Consumes: Task 2 components.
- Produces: `Dashboard Desktop`, `Dashboard Mobile`, `Dashboard Loading`, `Dashboard Empty`, `Dashboard Error`.

- [ ] **Step 1: Define screen job**

One decision: what needs attention and what safe action is available. Not a generic four-stat-card row.
Expected: no invented chart, no invented metrics.

- [ ] **Step 2: Create desktop dashboard**

Create summary strip with real service state only `[REAL DATA]`, current warnings, recent real activity, one safe next action. Use change ledger motif. No Recharts fake chart. No fabricated uptime/CPU/memory/disk values.
Expected: content-driven; no template section rhythm.

- [ ] **Step 3: Create mobile dashboard**

Stack summary, warnings, activity, safe action; no horizontal scroll; no huge padding; bottom nav safe area.
Expected: 44px targets; readable text.

- [ ] **Step 4: Create async states**

Create loading, empty, error variants.
Expected: empty says no activity yet and next action; error says what failed and retry; loading says what is loading.

- [ ] **Step 5: Verify**

Screenshot desktop and mobile; inspect JSON.
Expected: no em dash, no fake data, no missing fonts.

## Task 4: Design DHCP safe-change flow

**Files:**
- Create: frames on `DHCP` page.

**Interfaces:**
- Consumes: Task 2 safe-change components; real backend semantics.
- Produces: `DHCP Desktop`, `DHCP Mobile`, `DHCP Preview`, `DHCP Apply Confirm`, `DHCP Validation Failed`, `DHCP Rollback`, `DHCP Empty`, `DHCP Loading`, `DHCP Error`, `DHCP Viewer`.

- [ ] **Step 1: Create DHCP overview**

Show detected backend, subnets, pools, options, reservations, leases, conflicts. Kea v4/v6 and ISC legacy states. ISC EOL warning is real. No fake subnet rows.
Expected: no invented CIDRs; `[REAL DATA]` or empty.

- [ ] **Step 2: Create subnet calculator**

Show calculate subnet inputs and outputs `[REAL DATA]`; no fake network/netmask/gateway/pool.
Expected: accessible labels; no dead calculate button in implementation notes.

- [ ] **Step 3: Create safe-change panel**

Preview candidate, validation result, structured diff, backup id `[REAL DATA]`, apply with candidate id, verify, rollback. State sequence `CREATED`, `VALIDATING`, `PREVIEW_READY`, `BACKUP_CREATED`, `APPLYING`, `VERIFYING`, `SUCCEEDED`, `ROLLING_BACK`, `ROLLED_BACK`, `RECOVERY_REQUIRED`.
Expected: real API semantics; no invented diff.

- [ ] **Step 4: Create confirmation and role variants**

Apply confirm, rollback confirm, ISC legacy warning, Viewer read-only variant. Administrator/Operator controls separated from Viewer.
Expected: no destructive action without confirmation; no Viewer mutating controls.

- [ ] **Step 5: Create async states**

Loading, empty, error, validation failed, rollback, recovery required.
Expected: each says what failed and next step; no color-only status.

- [ ] **Step 6: Verify**

Screenshot DHCP desktop/mobile and safe-change frames; inspect JSON.
Expected: no fake leases/reservations; no generated assets.

## Task 5: Design DNS

**Files:**
- Create: frames on `DNS` page.

**Interfaces:**
- Consumes: Task 2 components; BIND9 real semantics.
- Produces: `DNS Desktop`, `DNS Mobile`, `DNS Preview`, `DNS Apply Confirm`, `DNS Delete Confirm`, `DNS Adoption Token`, `DNS Empty`, `DNS Loading`, `DNS Error`, `DNS Viewer`.

- [ ] **Step 1: Create zone list and record view**

Zones, forward/reverse, records A/AAAA/CNAME/MX/TXT/NS/PTR, serial state. No fake records.
Expected: `[REAL DATA]` or empty; no invented serial.

- [ ] **Step 2: Create reverse-zone helper**

Inputs/outputs `[REAL DATA]`; no fake derived zone.
Expected: accessible labels.

- [ ] **Step 3: Create safe-change panel**

Preview record change, serial handling `[REAL DATA]`, structured diff, apply, verify, rollback. No invented diff.
Expected: real BIND9 semantics.

- [ ] **Step 4: Create deletion confirmation and adoption token**

Deletion confirmation, real adoption-token entry, token verified in implementation notes. No token value shown as real; use `[REAL DATA]`.
Expected: no dead delete; no fabricated token; dangerous action confirmed.

- [ ] **Step 5: Create async and role states**

Loading, empty, error, Viewer read-only, validation failed, rollback.
Expected: honest states.

- [ ] **Step 6: Verify**

Screenshot DNS desktop/mobile; inspect JSON.
Expected: no fake zones/records/serials.

## Task 6: Design Operations

**Files:**
- Create: frames on `Operations` page.

**Interfaces:**
- Consumes: Task 2 `LedgerRow`, `StatusBadge`, `ConfirmDialog`.
- Produces: `Operations Desktop`, `Operations Mobile`, `Operation Detail`, `Operation Diff`, `Rollback Confirm`, `Operations Empty`, `Operations Loading`, `Operations Error`.

- [ ] **Step 1: Create transaction list**

History with operation type, service, user `[REAL DATA]`, state, started/completed `[REAL DATA]`, error summary, backup id `[REAL DATA]`. No invented rows.
Expected: real state labels.

- [ ] **Step 2: Create transaction state machine**

Show sequence `CREATED → VALIDATING → PREVIEW_READY → BACKUP_CREATED → APPLYING → VERIFYING → SUCCEEDED`, `ROLLING_BACK → ROLLED_BACK`, `RECOVERY_REQUIRED`. Use real sequence; no fake current state.
Expected: sequence numbering allowed because it is a real sequence; no decorative numbering elsewhere.

- [ ] **Step 3: Create detail and diff**

Operation detail, persisted diff, backup id, rollback link. No invented diff.
Expected: real operation semantics.

- [ ] **Step 4: Create rollback confirm**

Rollback by backup id `[REAL DATA]`; confirm dangerous action; no fake backup.
Expected: no dead rollback.

- [ ] **Step 5: Create async states**

Loading, empty, error.
Expected: empty says no operations yet and what will create one; error says what failed and next step.

- [ ] **Step 6: Verify**

Screenshot Operations; inspect JSON.
Expected: no invented audit/activity.

## Task 7: Design Administration

**Files:**
- Create: frames on `Administration` page.

**Interfaces:**
- Consumes: Task 2 components; RBAC roles.
- Produces: `Administration Desktop`, `Administration Mobile`, `Users`, `Sessions`, `AuditLogs`, `Settings`, `Administration Empty`, `Administration Loading`, `Administration Error`.

- [ ] **Step 1: Create users and roles**

Users `[REAL DATA]`, roles Administrator/Operator/Viewer, active state, sessions, revoke. No fake people, no generated avatars. Initial-based avatar placeholder only if no image, not fabricated identity.
Expected: no fake names/job titles; no generated asset without confirmation.

- [ ] **Step 2: Create audit logs**

Audit log rows `[REAL DATA]`, action, resource, result, created_at `[REAL DATA]`. No invented audit.
Expected: empty state honest.

- [ ] **Step 3: Create settings**

Settings and security `[REAL DATA]`; no plaintext secrets; no fake SOC2/ISO/security claims. Administrator-only.
Expected: no generated claims.

- [ ] **Step 4: Create async states**

Loading, empty, error.
Expected: permission denied state names what happened and next step if known.

- [ ] **Step 5: Verify**

Screenshot Administration; inspect JSON.
Expected: no fake people; no dead controls.

## Task 8: Design System and Network

**Files:**
- Create: frames on `System` page.

**Interfaces:**
- Consumes: Task 2 components.
- Produces: `System Overview`, `System Services`, `Network Interfaces`, `Network Routes`, `Network Resolvers`, `System Empty`, `System Loading`, `System Error`, `System Mobile`.

- [ ] **Step 1: Create system overview**

Hostname/OS/kernel `[REAL DATA]`, service status, resource state `[REAL DATA]`, uptime `[REAL DATA]`. No invented numbers.
Expected: no fake stats.

- [ ] **Step 2: Create services**

systemd service status `[REAL DATA]`; read-only vs modifying clear. No fake service names.
Expected: real destination only.

- [ ] **Step 3: Create network**

Interfaces, routes, resolvers `[REAL DATA]`. No fake IPs.
Expected: no horizontal overflow.

- [ ] **Step 4: Create async states**

Loading, empty, error.
Expected: honest states.

- [ ] **Step 5: Verify**

Screenshot System; inspect JSON.
Expected: no invented data.

## Task 9: Create shared state sheet and mobile variants

**Files:**
- Create: frames on `States` and `Mobile` pages.

**Interfaces:**
- Consumes: all previous tasks.
- Produces: `Empty Loading Error Sheet`, `SafeChange State Sheet`, `Role State Sheet`, `Mobile Shell Sheet`, `Mobile DHCP Sheet`, `Mobile DNS Sheet`, `Mobile Operations Sheet`.

- [ ] **Step 1: Create empty/loading/error sheet**

Every data view pattern. No fake skeleton data. No "No data available" without cause/next action.
Expected: honest states.

- [ ] **Step 2: Create safe-change state sheet**

All transaction states. No invented backups/diffs. No color-only.
Expected: real sequence.

- [ ] **Step 3: Create role sheet**

Viewer, Operator, Administrator. No fake user identities. No Viewer mutating controls.
Expected: no fabricated names.

- [ ] **Step 4: Create mobile variants**

Mobile shell, Dashboard, DHCP, DNS, Operations. No horizontal overflow; no clipped text; no huge padding; no bottom nav covering content; no hover-only interaction.
Expected: 44px targets; reflow.

- [ ] **Step 5: Verify**

Screenshot States and Mobile; inspect JSON.
Expected: no dead controls; no fake assets.

## Task 10: Run antislop Delivery Gate and save FigCraft file

**Files:**
- Create: saved `.figcraft` file after verification.
- Create: `Design Notes` page inside FigCraft with token and rationale notes; no extra docs file unless user asks.

**Interfaces:**
- Consumes: all tasks.
- Produces: verified FigCraft design and honest limitation report.

- [ ] **Step 1: Run antislop scan**

Check no em dash, no fake numbers, no fake people, no fake testimonials, no generated assets, no dead nav, no generic CTAs, no all-caps labels, no eyebrow, no bento, no 3-pricing, no template footer, no colored stripes, no decorative dots, no claimed cloning, no missing fonts.
Expected: no Hard Gate FAIL.

- [ ] **Step 2: Run contrast checks**

Verify `ink` on `paper`, `ink` on `surface`, `muted` on `paper`, `muted` on `surface`, `signal` on `paper`, `signal` on `surface`, `danger`, `warning`, `success`, focus `signal`, and dark-mode pairs. Use antislop contrast checker or formula. No claim without computation.
Expected: WCAG AA normal text 4.5:1; large text 3:1; non-text 3:1.

- [ ] **Step 3: Run FigCraft verification**

Run `figcraft_inspect_document`, `text.missingFonts`, `component.list`, `style.list`, `variable.list`, `figcraft_screenshot` for key frames.
Expected: no missing fonts; no broken layout; no horizontal overflow in screenshots; no generated assets.

- [ ] **Step 4: Run antislop Delivery Gate**

Output PASS/FAIL report in final response. No FAIL shipped.
Expected: R-35 says source app not run; static FigCraft design verified by inspection/screenshot; no click-through claim.

- [ ] **Step 5: Save file**

Save `.figcraft` via `figcraft_save_file`. 
Expected: file saved; no source code changes.

## Reasons for major decisions

- Color `paper`, `surface`, `ink`, `muted`, `rule`: readable operational hierarchy with hairline structure, not default white/gray slop.
- `signal` accent: one key moment for safe-change action/current selection/focus, not excessive accent.
- `danger`, `warning`, `success`: real status only; not decoration.
- `STIX Two Text` + `Adwaita Sans`: installed FigCraft fonts; distinct heading/body, readable admin text; not a default AI pick.
- 4px spacing scale: consistent alignment for dense admin data.
- 4px/8px radius: hierarchy without pill-everything.
- Hairline borders: ledger structure without shadows everywhere.
- No gradients/glow/glass: clarity for operational tool.
- Light default + dark tokens/toggle: admins in varied lighting; both modes must work; no dark-for-no-reason claim.
- Grouped sidebar: real navigation structure, not scaffold sidebar.
- Mobile bottom nav: primary destinations one tap away; no content covered.
- Change ledger motif: memorable safe-change identity; rest quiet.
- No fake data/assets: honesty and antislop hard gate.
- MOTION 1: operational clarity, no scattered animation.

## Self-Review

1. Spec coverage: every approved requirement maps to tasks. No source code tasks because user asked FigCraft only.
2. Step scan: each step has checkable result. No `TBD`.
3. Type consistency: variable names, component names, state names, font names consistent.
4. Review Focus: no fabricated data, role differences, dangerous actions, safe-change failures, narrow widths, async states, accessibility, no fake assets, real nav, no source app run claim.
5. Proportion: plan is for FigCraft production, not source implementation transcript.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-11-27-dasher-manager-figcraft-design.md`. Please review the plan. Does it capture what you want? The user already supplied execution method: use FigCraft MCP. No source-code execution method is needed.
