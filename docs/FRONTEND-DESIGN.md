# DESIGN.md — Network Router/Server Web Console

> **Purpose of this file:** This is the single source of truth for building the UI. An agent should read this file completely before writing any code. Every rule here is intentional. When something is not specified, default to the *simplest, quietest* option—not the most decorative one.

---

## 0. Anti-Slop Directive (read this first)

This project has a specific failure mode to avoid. Read it carefully.

**Do not generate "AI slop" UI.** That means:

- **No gradients.** Not on buttons, not on cards, not on headers, not "subtle" radial glows behind elements, not mesh backgrounds. Every surface is a flat solid color. If you feel the urge to add a gradient "for depth," use a 1px border instead.
- **No emoji** anywhere in the UI—not in nav labels, not in empty states, not in toasts, not in button text, not in status messages. Use text, a status dot, or a 16px line icon. Emoji are not icons.
- **No decorative blobs, orbs, noise textures, or "aurora" backgrounds.**
- **No oversized hero sections** on a tool interface. This is a console, not a landing page.
- **No glassmorphism / frosted glass** panels.
- **No purple-to-pink accent gradients,** no neon glows, no glow shadows.
- **No emoji-style "friendly" copy.** Write plain, factual UI text: "Stopped", "12%", "Connected". Not "Uh oh! Something went wrong 🚨".
- **No marketing copy** ("Supercharge your network!", "Blazingly fast"). Labels are nouns and verbs.
- **No rounded-pill everything.** Corner radius is small and consistent (see §4). Not every element is a pill.
- **No drop shadows beyond the single defined level** (see §5). No layered multi-shadow "depth" stacks.
- **No confetti, no bounce easing, no springy overshoot.** Motion is a quiet fade or resize, 150–200ms, ease-out.
- **No fake data that looks like placeholder lorem ipsum** ("Lorem 42%", "Foo Bar Interface"). Use realistic network values (see §9).
- **Do not invent extra features** not described here. Build exactly the surfaces specified. Restraint is the design.
- **No icon-in-colored-rounded-square** treatment for nav items or feature lists. Icons sit bare.
- **No animated counters or number tickers.** Values are static until they change, then they update plainly.

If a design decision is not covered by this file, choose the option that adds the *least* visual noise. When in doubt: flat, bordered, monospace for data, muted color, small radius.

---

## 1. Product Summary

A web console for managing a network router or server. It replaces a desktop windowed admin tool with a clean single-page web app. Two primary modes: **see** (dashboard) and **do** (management pages reached via sidebar).

The aesthetic target: **operational, technical, calm, dense but breathable.** Think a well-kept terminal dashboard, not a consumer SaaS product.

---

## 2. Layout Model

**Single-page app. Sidebar navigation. One scrolling content area. No floating windows, no MDI, no modals on the dashboard.**

```
┌──────────────────────────────────────────────────────────┐
│ TOP BAR:  [Logo]  Hostname ▾        [Search]   [Theme]   │ 52px
├──────────┬───────────────────────────────────────────────┤
│ SIDEBAR  │  CONTENT AREA (scrolls)                       │
│          │                                               │
│ Dash     │  page content for the active route            │
│ Interf   │                                               │
│ IP       │                                               │
│ Firewall │                                               │
│ Queues   │                                               │
│ Services │                                               │
│ Logs     │                                               │
│ System   │                                               │
│          │                                               │
│ 216px    │                                               │
├──────────┴───────────────────────────────────────────────┤
│ STATUS BAR: ● Connected · Uptime 14d · 2 alerts · v7.15  │ 30px
└──────────────────────────────────────────────────────────┘
```

- Sidebar is fixed width 216px. Collapsible to 60px icon-only rail (optional; if built, label hides, icon centers).
- Top bar and status bar are fixed. Only the content area scrolls.
- The sidebar is the *only* top-level navigation. Do not add a second nav layer (no top tabs duplicating the sidebar).
- Dashboard is the default route and is always the first sidebar item.

---

## 3. Color System

Defined as CSS custom properties. Theming switches by setting `data-theme="light"` or `data-theme="dark"` on `<html>`. Dark is the default.

All values are **solid, flat colors**. No alpha-blended gradient stacks. Alpha is used only where explicitly noted (hover overlays, focus rings, chart fills).

### Dark theme (default)

```
--bg-base:        #0f1419;
--bg-surface:     #161b22;
--bg-elevated:    #1c2128;
--bg-hover:       #21262d;
--bg-active:      #282e36;

--border:         #30363d;
--border-subtle:  #21262d;

--text-primary:   #e6edf3;
--text-secondary: #8b949e;
--text-muted:     #6e7681;

--accent:         #2f81f7;
--accent-hover:   #4a93f8;
--accent-fg:      #ffffff;

--success:        #3fb950;
--warning:        #d29922;
--danger:         #f85149;
--info:           #58a6ff;

--chart-line:     #2f81f7;
--chart-fill:     rgba(47,129,247,0.14);
```

### Light theme

```
--bg-base:        #f6f8fa;
--bg-surface:     #ffffff;
--bg-elevated:    #ffffff;
--bg-hover:       #f3f4f6;
--bg-active:      #eaeef2;

--border:         #d0d7de;
--border-subtle:  #e8ecef;

--text-primary:   #1f2328;
--text-secondary: #57606a;
--text-muted:     #8c959f;

--accent:         #0969da;
--accent-hover:   #0550ae;
--accent-fg:      #ffffff;

--success:        #1a7f37;
--warning:        #9a6700;
--danger:         #cf222e;
--info:           #0969da;

--chart-line:     #0969da;
--chart-fill:     rgba(9,105,218,0.10);
```

**Rules:**
- Exactly one accent hue. Do not introduce a second brand color.
- Semantic colors (success/warning/danger) are for status only—not for decoration, headers, or "flair".
- Never use pure black (`#000`) or pure white (`#fff`) as a page background. (Surface may be `#ffffff` in light mode; base may not be `#000` in dark.)
- Do not create additional surface colors beyond the five defined. If you need separation, use a border.

---

## 4. Typography & Radius

**Fonts:**
- UI: `Inter, system-ui, -apple-system, sans-serif`
- Data (IPs, MACs, counters, log lines, CLI, metric values): `"JetBrains Mono", ui-monospace, "SF Mono", Menlo, monospace`

**Sizes:**

```
--text-xs:   11px   (status bar, section labels, badges)
--text-sm:   12px   (table cells, secondary text)
--text-base: 13px   (body, default)
--text-md:   14px   (form inputs, prominent labels)
--text-lg:   16px   (card titles, section headers)
--text-xl:   20px   (page titles)
--text-2xl:  24px   (hero metric values on dashboard)
```

Weights: 400 regular, 500 medium, 600 semibold. Nothing heavier. Section labels use 600 + uppercase + `letter-spacing: 0.4px`.

**Radius:**

```
--radius-sm: 4px   (inputs, buttons, badges)
--radius-md: 6px   (cards, panels)
--radius-lg: 8px   (modal, if one exists)
```

Do not exceed 8px. Do not use pill radius except for the status dot itself, which is a circle.

---

## 5. Elevation & Borders

There is exactly **one** shadow level in this design, used only on the top bar and any true overlay:

```
--shadow-sm: 0 1px 2px rgba(0,0,0,0.06);
```

Everything else uses **1px borders** for separation. Cards have a border. Tables have row separators. Do not stack shadows. Do not add inset highlights. Do not use "elevated" styling to imply clickability—use hover states and cursor.

---

## 6. Core Components

### 6.1 Top Bar
Height 52px. `bg-surface`, bottom border `--border`. Left: 16px logo mark (a plain geometric SVG, no glow) + hostname in `--text-md` semibold + a small `▾` affordance. Center-right: a search input (width ~240px, icon-only placeholder). Right: theme toggle button (32×32 icon button) and an account icon button. No user avatar photo—use a single 16px line icon.

### 6.2 Sidebar
`bg-surface`, right border `--border`. Items 32px tall, 12px horizontal padding, 8px icon + 8px gap + label at `--text-base`. Icons are 16px line icons, stroke 1.5, monochrome (`--text-secondary`), never colored. Active item: `bg-active`, text `--text-primary`, and a 3px accent bar on the left edge (full item height, inset 0). Hover: `bg-hover`. Section grouping is allowed with an 11px uppercase muted label above a group, with 16px top margin.

### 6.3 Status Bar
Height 30px, `bg-surface`, top border `--border-subtle`. `--text-xs` in `--text-secondary`. Left-to-right: connection dot + "Connected", uptime, alert count, version. Items separated by a single `·` glyph. Monospace for numeric values.

### 6.4 Status Dot
A 8px circle. Filled `--success` for up/running, filled `--danger` for down/error, hollow (1.5px border, no fill, `--text-muted` border) for stopped/disabled, `--warning` for degraded/warning. Always paired with a short text label. Never used alone without text except in extremely tight table cells where a header clarifies it.

### 6.5 Buttons
Height 32px, padding 0 12px, radius `--radius-sm`, font `--text-sm` medium.
- **Primary:** `bg-accent`, text `--accent-fg`, no border. Hover `--accent-hover`.
- **Secondary:** `bg-surface`, `1px solid --border`, text `--text-primary`. Hover `bg-hover`.
- **Ghost:** transparent, text `--text-secondary`. Hover `bg-hover`, text `--text-primary`.
- **Danger:** `bg-surface`, `1px solid --danger`, text `--danger`. Hover fills `--danger` with `--accent-fg` text. (Only for destructive confirmations—not applied to every action.)
- **Icon button:** 32×32, centered 16px icon, ghost styling.

No gradients. No glow. No shadows on buttons. Active state: `transform: translateY(1px)` only—no scale bounce.

### 6.6 Table
The workhorse. Rows 36px, header 32px. Header: `--text-xs` semibold uppercase `--text-secondary`, `bg-surface`, bottom border `--border`. Rows: `--text-sm`, bottom border `--border-subtle`, hover `bg-hover`. No zebra striping. Sticky header on scroll. Sortable columns show a small chevron only on the active sort column. Numeric/mono columns right-aligned. Row actions appear as ghost icon buttons on the right, revealed on hover (always visible on touch). Checkbox column optional, leftmost.

### 6.7 Card / Panel
`bg-surface`, `1px solid --border`, radius `--radius-md`, padding 16px. Title row: `--text-lg` semibold, optional right-aligned action (a ghost text button or icon button). No shadow. No colored top border. No gradient. A card with a critical state may carry a **3px left border in `--danger`**—that is the only colored border permitted.

### 6.8 Chart (sparkline)
Line + subtle area fill using `--chart-line` and `--chart-fill`. No gridlines, no axes, no legend unless two series. If two series, distinguish by line color (`--accent` and `--text-muted`) and label them in small text above the chart—not a legend box. Line stroke 1.5px. Area fill flat at the defined alpha. No gradient fill. No dots on the line except an optional current-value endpoint dot (4px).

### 6.9 Inputs & Forms
Height 32px, radius `--radius-sm`, `1px solid --border`, `bg-base`, text `--text-base`. Focus: `border-color: --accent` plus `box-shadow: 0 0 0 3px rgba(47,129,247,0.20)` (dark) / `rgba(9,105,218,0.15)` (light). Labels above inputs, `--text-sm` medium, `--text-secondary`. Monospace for address fields (IP, MAC, CIDR). No inner shadows. No floating labels.

### 6.10 Badges
Small inline `--text-xs` label, radius `--radius-sm`, padding 2px 6px. For status text. Muted background (`--bg-hover`), text `--text-secondary`—or semantic tinted background at low alpha with semantic text. **Never** a solid bright fill for a badge except `--danger` background with white text for errors. No emoji in badges.

### 6.11 Toast
Bottom-right, 320px max-width, `bg-elevated`, `1px solid --border`, radius `--radius-md`, padding 12px 16px, `--shadow-sm`. A 3px left border in the semantic color. Auto-dismiss 4s. Slide-up 150ms ease-out. No icons inside toasts beyond an optional status dot. No emoji.

---

## 7. Dashboard (default page)

The dashboard is **read-only and glanceable**. It never contains forms or modals. Configuration happens on other pages.

Vertical order:

1. **System status hero** — full-width card, 88px tall. Left: connection dot + "Connected", then uptime, RouterOS version, model. Right: three inline metric chips for CPU, Memory, Temperature, each a label + monospace value. A 3px left border in `--success` normally, `--danger` when a critical alert exists. Clicking the hero scrolls to Alerts.

2. **Metric row** — three cards side by side (equal width): CPU, Memory, WAN traffic. Each card: uppercase 11px muted label, 24px monospace primary value, 60px sparkline, 11px muted secondary line ("avg 12% · peak 41%"). No gauges, no donuts.

3. **Two-column row** — left: Interfaces card (compact table, max 5 rows, "View all" ghost link in the card header). right: Services card (compact list, max 5, same pattern).

4. **Recent logs** — full-width card. 5 rows of monospace log lines: time, topic, level, message. Level shown as plain colored text (`info` muted, `warning` warning, `error` danger)—no badge, no emoji. Header has "Open full log" ghost link.

5. (Optional, only if space justifies) **Alerts** — only rendered when there is at least one alert. Else omitted entirely, not shown empty.

Dashboard content rules:
- Never show a full table—always cap at 5 rows with a "View all →" link.
- Never place two primary actions on the same card.
- Never use a modal on this page. Any navigation is a route change.
- Charts are sparkline-only; no full chart widgets on the dashboard.

---

## 8. Theme Switching

- Toggle is a 32×32 icon button in the top bar. Sun icon in dark mode, moon icon in light mode. Icon is a line icon, 16px, monochrome.
- Persist choice in `localStorage` under key `theme`.
- On first load, respect `prefers-color-scheme` if no stored choice.
- Apply via `document.documentElement.dataset.theme`.
- Transition: only `background-color` and `color`, duration 200ms, ease-out. Do not transition borders or shadows (it looks unstable). Do not add a page-wide cross-fade.

---

## 9. Content & Copy Rules

- **Use realistic network data** in all mockups: `ether1`, `ether2`, `wlan1`, `bridge1`, `192.168.88.1/24`, `RB5009UG+S+IN`, `RouterOS 7.15`, `14d 6h`. Never `Lorem`, `Foo`, `Example 1`, or generic placeholder strings in shipped UI.
- Copy is plain and factual. Labels: nouns ("Interfaces", "Uptime", "Rules"). Buttons: verbs ("Save", "Restart", "Disable"). States: adjectives ("Running", "Stopped", "Degraded").
- No exclamation marks. No emoji. No "Oops". No cheerful asides.
- Numbers use monospace. Percentages have no space before `%` if the design language is tight; pick one (recommended: `12%`) and apply everywhere.
- Time format: `14d 6h`, `02:14:33`, `2024-06-01 12:04:22`. Pick and apply consistently.

---

## 10. Icons

- Line icons only, stroke 1.5, 16px (nav and buttons) or 20px (empty states).
- Monochrome; inherit `currentColor`.
- Recommended set: Lucide.
- Never place an icon in a colored circle or rounded square for decoration.
- Never use emoji as an icon. Ever.
- Icons must have an accessible label (`aria-label` on icon-only buttons).

---

## 11. Motion

- Duration: 150ms for micro (hover, focus), 200ms for state changes (sidebar, theme).
- Easing: `ease-out` only. No spring, no overshoot, no bounce.
- No entrance animations on page load except a single 150ms opacity fade on route change.
- No skeleton *shimmer* gradients—use flat `bg-hover` blocks if a skeleton is needed at all.

---

## 12. Accessibility Requirements

- Contrast meets WCAG AA on all text/background pairs in both themes.
- Focus ring visible on all interactive elements: `outline: 2px solid --accent; outline-offset: 2px;` (or the input focus style from §6.9). Never `outline: none` without a replacement.
- Icon-only buttons have `aria-label`. Status is never conveyed by color alone—always color + text.
- Sidebar nav uses `<nav>` with `aria-current="page"` on the active item.
- Tables use `<table>` semantics; numeric columns `<th scope="col">` and right-aligned via CSS.
- Respect `prefers-reduced-motion: reduce`—disable non-essential transitions.

---

## 13. Explicit "Do Not Build" List

The agent must not add any of the following, even if they seem helpful:

- A settings gear in the top bar that opens a modal with theme + other options. Theme is a single top-bar toggle; nothing else belongs there.
- A notification bell with a dropdown panel. Alerts are a section on the dashboard and a page in the sidebar.
- Onboarding tours, product tips, or "new!" badges.
- A command palette (`Cmd+K`) unless explicitly requested later.
- Full-page empty states with large illustrations. A muted line icon, one line of text, and one action is enough.
- Dark mode easter eggs, accent color pickers, or "themes" beyond light/dark.
- Any component with a gradient. Any component using emoji. Any "glass" effect.

---

## 14. Acceptance Checklist

Before considering the UI complete, verify:

- [ ] No gradient exists anywhere in the CSS.
- [ ] No emoji exist anywhere in markup or copy.
- [ ] Only the color tokens in §3 are used—no invented colors.
- [ ] Only one shadow token exists and it is used sparingly.
- [ ] Dark and light themes both pass contrast and look intentional.
- [ ] Dashboard is read-only and contains no forms, modals, or full tables.
- [ ] All tables cap at 5 rows on the dashboard with a "View all" link.
- [ ] All icons are 16px line icons from one set, monochrome.
- [ ] All interactive elements have visible focus states.
- [ ] Motion is limited to 150–200ms ease-out; no bounce.
- [ ] Mock data uses realistic network values, never Lorem/Foo.
- [ ] Theme persists across reloads and respects `prefers-color-scheme` on first load.
- [ ] The design looks *quiet*. If any element draws the eye for a reason other than being data or an active state, remove that styling.

---

**End of file.** Build only what is specified. When ambiguous, choose the flatter, quieter, more bordered option.
