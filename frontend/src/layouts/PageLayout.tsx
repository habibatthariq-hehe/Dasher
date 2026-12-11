import { NavLink, Outlet } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { Button } from '../components/Ui';
import ServerSwitcher from '../components/ServerSwitcher';

type NavItem = { to?: string; label: string; roles?: string[]; section?: boolean };

const navigation: Array<NavItem> = [
  { to: '/', label: 'Dashboard' },
  { to: '/system', label: 'System' },
  { to: '/network', label: 'Network' },
  { to: '/dhcp', label: 'DHCP' },
  { to: '/dns', label: 'DNS' },
  { to: '/operations', label: 'Operations' },
  { to: '/administration', label: 'Administration', roles: ['Administrator'] },
  { to: '/servers', label: 'Servers', roles: ['Administrator'] },
  { to: '/sessions', label: 'Login History', roles: ['Administrator', 'Operator'] },
  { section: true, label: 'WireRouter' },
  { to: '/wirerouter/dashboard', label: 'Overview', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/cores', label: 'Core Routers', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/interfaces', label: 'Interfaces', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/tunnels', label: 'Tunnels & Peers', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/routing', label: 'Routing', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/topology', label: 'Topology', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/full-tunnel', label: 'Full Tunnel', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/private-dns', label: 'Private DNS', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/failover', label: 'Multi-Core & Failover', roles: ['Administrator', 'Operator'] },
  { to: '/wirerouter/config-history', label: 'Configuration History', roles: ['Administrator', 'Operator'] },
];

function hasRole(item: NavItem, userRole: string | undefined): boolean {
  if (item.section) return true;
  if (!item.roles) return true;
  return Boolean(userRole && item.roles.includes(userRole));
}

export default function PageLayout() {
  const { user, logout } = useAuth();

  return (
    <div className="min-h-screen lg:flex">
      <aside className="border-r border-slate-800 bg-slate-900 p-4 lg:w-64 lg:border-r lg:p-6">
        <div className="mb-8 text-lg font-semibold tracking-tight text-white">Dasher Manager</div>
        <ServerSwitcher />
        <nav className="flex flex-col gap-1">
          {navigation.map((item) => {
            if (item.section) {
              return (
                <div key={item.label} className="mx-2 mt-3 mb-1">
                  <span className="text-[10px] uppercase tracking-widest text-slate-500">{item.label}</span>
                </div>
              );
            }
            if (!item.to || !hasRole(item, user?.role)) return null;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `rounded-md px-3 py-2.5 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  }`
                }
              >
                {item.label}
              </NavLink>
            );
          })}
        </nav>
        <div className="mt-10 border-t border-slate-800 pt-4 lg:mt-auto">
          <div className="text-sm text-slate-200">{user?.username}</div>
          <div className="text-xs text-slate-500">{user?.role}</div>
          <Button
            variant="ghost"
            onClick={() => void logout()}
            className="mt-3 w-full text-xs text-slate-300 hover:bg-slate-800"
          >
            Sign out
          </Button>
        </div>
      </aside>
      <main className="flex-1 p-6">
        <Outlet />
      </main>
    </div>
  );
}