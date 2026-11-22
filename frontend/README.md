# Frontend

React + TypeScript + Vite + Tailwind CSS application for Dasher Manager.

- Data fetching with TanStack Query; charts with Recharts; routing with React Router.
- Pages: Dashboard, System, Network, DHCP, DNS, Operations, Login and Bootstrap.
- Authentication uses HttpOnly cookies with a CSRF header; the API client lives in `src/services/api.ts`.

Commands: `npm run dev` (dev server, proxies `/api` to the backend), `npm run build` (type-check + production bundle), `npm run typecheck`.

See [docs/RUNNING_ON_DEBIAN.md](../docs/RUNNING_ON_DEBIAN.md) for the full walkthrough.
