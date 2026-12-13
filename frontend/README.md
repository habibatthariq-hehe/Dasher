# Frontend

React + TypeScript + Vite + Tailwind CSS application for Dasher Manager.

- Data fetching with TanStack Query; charts with Recharts; routing with React Router.
- Pages: Dashboard, System, Network, DHCP, DNS, Operations, Login and Bootstrap.
- Authentication uses HttpOnly cookies with a CSRF header; the API client lives in `src/services/api.ts`.

Commands: `npm run dev` (dev server, proxies `/api` to the backend), `npm run build` (type-check + production bundle), `npm run typecheck`, `npm test` (Vitest security tests: CSRF header handling and safe rendering).

Preview endpoints return a structured unified diff (`diff`) alongside the full candidate (`preview`); `DiffBlock` renders added/removed lines, with a toggle to view the full candidate.

See [docs/RUNNING_ON_DEBIAN.md](../docs/RUNNING_ON_DEBIAN.md) for the full walkthrough on Debian/Ubuntu, and [docs/RUNNING_ON_FEDORA_ROCKY.md](../docs/RUNNING_ON_FEDORA_ROCKY.md) for Fedora/Rocky Linux.
