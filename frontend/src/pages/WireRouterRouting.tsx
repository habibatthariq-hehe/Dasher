import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { StatusBadge, ErrorState as WRErrorState, LoadingState as WRLoadingState } from '../components/WireRouter';

export default function WireRouterRoutingPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-routes'],
    queryFn: api.wirerouterRoutes,
  });

  if (isPending) return <WRLoadingState label="Loading routes…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;

  const routes = data?.routes ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Routing</h1>
        <p className="mt-1 text-sm text-slate-400">Route table, policy routing, and diagnostics.</p>
      </header>

      <Card title="Route Table" subtitle={`${routes.length} route${routes.length !== 1 ? 's' : ''}`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Destination</th>
                <th className="pb-3">Gateway</th>
                <th className="pb-3">Interface</th>
                <th className="pb-3">Core</th>
                <th className="pb-3">Metric</th>
                <th className="pb-3">State</th>
                <th className="pb-3">Primary</th>
              </tr>
            </thead>
            <tbody>
              {routes.length ? (
                routes.map((route) => (
                  <tr key={route.route_id} className="border-t border-slate-800">
                    <td className="py-2 pr-4 text-slate-200 font-mono">{route.destination}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono">{route.gateway ?? 'none'}</td>
                    <td className="py-2 pr-4 text-slate-400">{route.interface}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono text-xs truncate">{route.core_id}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono">{route.metric}</td>
                    <td className="py-2 pr-4 text-slate-400">
                      <StatusBadge status={route.state} />
                    </td>
                    <td className="py-2 pr-4 text-slate-400">
                      {route.is_primary ? <span className="text-emerald-400 text-xs">yes</span> : <span className="text-slate-500 text-xs">no</span>}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} className="py-4 text-slate-500 text-center">
                    No routes configured.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Route metrics alone do not provide health detection or automatic failover. Failover state
          is determined by the backend and shown on the Multi-Core & Failover page.
        </p>
      </Card>
    </div>
  );
}