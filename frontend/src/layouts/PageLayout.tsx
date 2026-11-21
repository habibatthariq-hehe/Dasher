import { NavLink, Outlet } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

const navigation = [
  { to: '/', label: 'Dashboard' },
  { to: '/system', label: 'System' },
  { to: '/network', label: 'Network' },
  { to: '/dhcp', label: 'DHCP' },
  { to: '/dns', label: 'DNS' },
  { to: '/operations', label: 'Operations' },
];

export default function PageLayout() {
  const { user, logout } = useAuth();

  return (
    <div className="min-h-screen lg:flex">
      <aside className="border-b border-slate-800 bg-slate-900 p-4 lg:w-64 lg:border-b-0 lg:border-r lg:p-6">
        <div className="mb-8 text-lg font-semibold tracking-tight text-white">Dasher Manager</div>
        <nav className="flex flex-wrap gap-2 lg:flex-col">
          {navigation.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                `rounded-md px-3 py-2 text-sm transition-colors ${
                  isActive
                    ? 'bg-indigo-600 text-white'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-10 border-t border-slate-800 pt-4 lg:mt-auto">
          <div className="text-sm text-slate-200">{user?.username}</div>
          <div className="text-xs text-slate-500">{user?.role}</div>
          <button
            type="button"
            onClick={() => void logout()}
            className="mt-3 rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="flex-1 p-6">
        <Outlet />
      </main>
    </div>
  );
}
