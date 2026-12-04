import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import {
  EmptyState,
  ErrorState as WRErrorState,
  LoadingState as WRLoadingState,
} from '../components/WireRouter';

export default function WireRouterPrivateDNSPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-status'],
    queryFn: api.wirerouterStatus,
  });

  if (isPending) return <WRLoadingState label="Loading WireGuard status…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;
  if (!data) return <WRLoadingState label="Loading WireGuard status…" />;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Private DNS</h1>
        <p className="mt-1 text-sm text-slate-400">Internal zones, DNS records, forwarders, and split-horizon configuration.</p>
      </header>

      <Card title="Backend Capability" subtitle="Read-only status">
        <dl className="grid gap-2 text-sm">
          <div className="flex justify-between">
            <dt className="text-slate-500">WireGuard tooling</dt>
            <dd className={data.available ? 'text-emerald-400' : 'text-rose-400'}>
              {data.available ? 'available' : 'unavailable'}
            </dd>
          </div>
          {data.reason && <p className="text-xs text-slate-500">{data.reason}</p>}
        </dl>
      </Card>

      <EmptyState message="Private DNS configuration endpoints are not implemented in the backend. No settings are applied from this page." />
    </div>
  );
}
