import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import {
  EmptyState,
  ErrorState as WRErrorState,
  LoadingState as WRLoadingState,
  MetricCard,
  StatusBadge,
} from '../components/WireRouter';
import type { WireRouterDashboardSummary } from '../types';

export default function WireRouterDashboardPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-dashboard'],
    queryFn: api.wirerouterDashboard,
  });

  if (isPending) return <WRLoadingState label="Loading WireRouter dashboard…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} onRetry={() => {}} />;

  const summary = data as WireRouterDashboardSummary;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">WireRouter Overview</h1>
        <p className="mt-1 text-sm text-slate-400">
          WireGuard network routing and multi-core management.
        </p>
      </header>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          title="Core Routers"
          value={summary.total_cores}
          subtitle={`${summary.online_cores} online · ${summary.offline_cores} offline`}
          status={summary.offline_cores > 0 ? 'degraded' : 'healthy'}
        />
        <MetricCard
          title="Interfaces"
          value={`${summary.active_interfaces} / ${summary.active_interfaces + summary.inactive_interfaces}`}
          subtitle="Active WireGuard interfaces"
          status={summary.inactive_interfaces > 0 ? 'degraded' : 'healthy'}
        />
        <MetricCard
          title="Tunnels"
          value={`${summary.active_tunnels} / ${summary.active_tunnels + summary.inactive_tunnels}`}
          subtitle="Active / inactive tunnels"
          status={summary.inactive_tunnels > 0 ? 'degraded' : 'healthy'}
        />
        <MetricCard
          title="Peers"
          value={`${summary.connected_peers} / ${summary.total_peers}`}
          subtitle="Connected / total peers"
          status={summary.connected_peers < summary.total_peers ? 'degraded' : 'healthy'}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="System Health">
          <dl className="grid gap-4 text-sm">
            <div className="flex items-center justify-between">
              <dt className="text-xs uppercase tracking-wide text-slate-500">DNS</dt>
              <dd className="flex items-center gap-1">
                <StatusBadge status={summary.dns_health} />
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-xs uppercase tracking-wide text-slate-500">Routing</dt>
              <dd className="flex items-center gap-1">
                <StatusBadge status={summary.routing_health} />
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-xs uppercase tracking-wide text-slate-500">Inter-Core</dt>
              <dd className="flex items-center gap-1">
                <StatusBadge status={summary.inter_core_connectivity} />
              </dd>
            </div>
          </dl>
        </Card>

        <Card title="Alerts & Recent Events">
          {summary.alerts.length === 0 ? (
            <p className="text-sm text-slate-500">No alerts.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {summary.alerts.map((alert) => (
                <li key={alert.alert_id} className="flex items-start gap-2 border-b border-slate-800 pb-2">
                  <span
                    className={`w-2 h-2 rounded-full shrink-0 ${
                      alert.severity === 'critical'
                        ? 'bg-rose-600'
                        : alert.severity === 'warning'
                          ? 'bg-amber-600'
                          : 'bg-sky-600'
                    }`}
                    aria-hidden="true"
                  />
                  <div className="flex-1">
                    <p className="text-sm text-slate-200">{alert.message}</p>
                    <p className="text-xs text-slate-500">{alert.created_at}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <EmptyState
          message="WireRouter configuration endpoints are not yet implemented in the backend."
          action={
            <button
              type="button"
              className="text-xs text-indigo-300 underline underline-offset-2 hover:text-indigo-200"
            >
              View API contract status
            </button>
          }
        />
      </div>
    </div>
  );
}