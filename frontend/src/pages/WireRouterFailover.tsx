import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { StatusBadge, ErrorState as WRErrorState, LoadingState as WRLoadingState } from '../components/WireRouter';
import type { WireRouterFailover } from '../types';

export default function WireRouterFailoverPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-failover'],
    queryFn: api.wirerouterFailover,
  });

  if (isPending) return <WRLoadingState label="Loading failover state…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;
  if (!data) return <WRLoadingState label="Loading failover state…" />;

  const failover = data as WireRouterFailover;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Multi-Core & Failover</h1>
        <p className="mt-1 text-sm text-slate-400">Core membership, failover policy, and recovery state. Dasher currently manages this single server only; multi-core failover is not implemented.</p>
      </header>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card title="Failover State">
          <div className="flex items-center gap-2">
            <StatusBadge status={failover.state} />
            <span className="text-sm text-slate-200">{failover.state.replace('_', ' ')}</span>
          </div>
          <dl className="mt-3 grid gap-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Primary</dt>
              <dd className="text-slate-300 font-mono truncate">{failover.primary_core ?? 'none'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Secondary</dt>
              <dd className="text-slate-300 font-mono truncate">{failover.secondary_core ?? 'none'}</dd>
            </div>
          </dl>
        </Card>

        <Card title="Policy">
          <p className="text-sm text-slate-500">
            No failover policy is configured by this release. This view reflects backend state only.
          </p>
        </Card>
      </div>

      <Card title="Failover Event History" subtitle={`${failover.failover_history.length} event${failover.failover_history.length !== 1 ? 's' : ''}`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Event</th>
                <th className="pb-3">From</th>
                <th className="pb-3">To</th>
                <th className="pb-3">Reason</th>
                <th className="pb-3">At</th>
              </tr>
            </thead>
            <tbody>
              {failover.failover_history.length ? (
                failover.failover_history.map((event: { event_id: string; from_core: string; to_core: string; reason: string; at: string }) => (
                  <tr key={event.event_id} className="border-t border-slate-800">
                    <td className="py-2 pr-4 text-slate-200 font-mono text-xs">{event.event_id}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono text-xs">{event.from_core}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono text-xs">{event.to_core}</td>
                    <td className="py-2 pr-4 text-slate-400">{event.reason}</td>
                    <td className="py-2 text-slate-400 font-mono text-xs">{event.at}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="py-4 text-slate-500 text-center">
                    No failover events recorded.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Failover state is displayed from backend data. A successful failover is never simulated.
        </p>
      </Card>
    </div>
  );
}