# Dasher Manager — Design Direction

## Identity
Dasher Manager is a network infrastructure administration tool for managing DHCP, DNS, and system services. It is used by operators and administrators who need precise, reliable control over network configuration. The interface should feel like a professional management console: utilitarian, precise, and trustworthy.

## Personality
- **Professional** — not playful, not experimental. Operators need confidence that actions are deliberate and reversible.
- **Utilitarian** — every element serves a control or information purpose. Decoration is minimized.
- **Precise** — monospace for technical values (addresses, tokens, serials), clear hierarchy for state.

## Palette (R-29 — 2-3 core + 1 accent)
- **Core 1:** Slate (`slate-950` background, `slate-900` surfaces, `slate-100` primary text) — neutral base for a dark management console.
- **Core 2:** Indigo (`indigo-600`) — primary action color, active states, selected navigation.
- **Accent 1:** Emerald (`emerald-600`) — success, apply, positive confirmation actions.
- **Semantic (not counted in palette):** Rose (`rose-600`) for destructive/delete actions, Amber (`amber-300`) for warnings.

**Reason (R-31):** Slate keeps the console neutral so technical data stands out. Indigo is reserved for primary actions so operators know what to click. Emerald marks irreversible apply actions distinctly from primary navigation. Rose and amber are semantic only — used for destructive and warning states respectively, never as decorative colors.

## Typography (R-06 — written reason)
- **Headings and section labels:** `uppercase tracking-wide` at `text-xs`/`text-sm`, `font-semibold`, `text-slate-400`.
- **Body text:** `text-slate-200` / `text-slate-300`, `text-sm` default.
- **Technical values:** `font-mono`, `text-xs` for addresses, tokens, serials, operation IDs.
- **Primary headings (H1):** `text-2xl font-semibold text-white`, not uppercase.

**Reason (R-31):** Uppercase tracking-wide section labels create scannable visual separation in a dense management console. They are used only for section/card labels, never for body copy or H1s, so they act as a hierarchy signal rather than a decorative default. Monospace for technical values makes addresses and tokens distinguishable at a glance (R-39 accessible naming).

## Dials
- **ENERGY: 1** — Calm. This is a management tool, not a marketing page. It should not shout.
- **RHYTHM: 2** — Balanced. Most sections follow a consistent card/grid pattern for predictability, but the Dashboard varies composition (chart + stats + lists) because the content differs.
- **MOTION: 1** — Hover states only. No entrance animations, no loops, no parallax. Operators need stability, not motion.

## Layout Structure (R-05 — content-driven)
- **Sidebar navigation** (PageLayout): fixed left rail on desktop, collapsed to icons on mobile. Primary destinations always visible. Administration is admin-only.
- **Dashboard:** mixed composition — top row of stat cards (CPU/Memory/Disk), then a two-column grid of network interfaces + recent activity. Not every section uses the same card grid.
- **System, Network:** uniform card grid because the content (metrics tables, interface lists) benefits from consistent comparison.
- **DHCP, DNS, Operations, Administration:** form-heavy pages with cards grouping related controls. Layout follows the task flow, not a template.

**Reason (R-31):** The Dashboard is the landing page and benefits from varied composition to distinguish CPU/Memory/Disk stats from network and activity data. System and Network pages show tabular data where uniform cards aid scanning. DHCP/DNS/Operations/Administration are task-oriented and use cards to group related inputs.

## Component Standards (R-39, R-03, R-25, R-32)
- All interactive elements are native `<button>` or `<a href>`, never clickable divs/spans.
- Every enabled control shows `cursor: pointer`; disabled shows `cursor: not-allowed` and `disabled:opacity-60`.
- Icon-only buttons have `aria-label` matching the visible action.
- Focus outlines are never removed without replacement.
- Text meets WCAG AA (4.5:1 normal, 3:1 large).
- Touch targets minimum 44x44px.
- No em dashes in any UI text (R-02).
- No fabricated statistics, testimonials, or claims (R-17, R-18, R-36).

## Not a Deliverable Until
- DESIGN.md is in place (this file).
- All Hard Gate findings from the audit are fixed.
- Runtime non-null assertion crashes are guarded.
- Every design decision above has a written reason (this file serves as that record).