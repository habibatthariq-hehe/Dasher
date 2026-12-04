import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { CoreCard, EmptyState, ErrorState as WRErrorState, LoadingState as WRLoadingState } from '../components/WireRouter';

export default function WireRouterCoresPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-cores'],
    queryFn: api.wirerouterCores,
  });

  if (isPending) return <WRLoadingState label="Loading core routers…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;

  const cores = data?.cores ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Core Routers</h1>
        <p className="mt-1 text-sm text-slate-400">
          WireGuard core routers detected by the backend. Registration is not available in this release.
        </p>
      </header>

      {cores.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {cores.map((core) => (
            <CoreCard key={core.core_id} core={core} />
          ))}
        </div>
      ) : (
        <EmptyState message="No core routers detected. WireGuard tooling may not be installed." />
      )}
    </div>
  );
}