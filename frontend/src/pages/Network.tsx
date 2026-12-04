import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import { formatBytes } from '../utils/format';

export default function NetworkPage() {
  const interfaces = useQuery({ queryKey: ['interfaces'], queryFn: api.interfaces });
  const routes = useQuery({ queryKey: ['routes'], queryFn: api.routes });
  const resolvers = useQuery({ queryKey: ['resolvers'], queryFn: api.resolvers });

  const queries = [interfaces, routes, resolvers];
  if (queries.some((query) => query.isPending)) {
    return <Loading label="Loading network information…" />;
  }
  const failed = queries.find((query) => query.error instanceof Error);
  if (failed?.error instanceof Error) {
    return <ErrorState message={failed.error.message} />;
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Network</h1>
        <p className="mt-1 text-sm text-slate-400">Interfaces, routes, and resolver configuration.</p>
      </header>

      <Card title="Interfaces">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Name</th>
                <th className="pb-3">State</th>
                <th className="pb-3">Addresses</th>
                <th className="pb-3">Received</th>
                <th className="pb-3">Transmitted</th>
              </tr>
            </thead>
            <tbody>
              {interfaces.data?.interfaces.map((interfaceItem) => (
                <tr key={interfaceItem.name} className="border-t border-slate-800">
                  <td className="py-2 pr-4 text-slate-200">{interfaceItem.name}</td>
                  <td className="py-2 pr-4 text-slate-400">{interfaceItem.state}</td>
                  <td className="py-2 pr-4 text-slate-400 font-mono">
                    {interfaceItem.addresses.map((address) => `${address.address}/${address.prefixlen}`).join(', ') || 'none'}
                  </td>
                  <td className="py-2 pr-4 text-slate-400">{formatBytes(interfaceItem.rx_bytes ?? 0)}</td>
                  <td className="py-2 text-slate-400">{formatBytes(interfaceItem.tx_bytes ?? 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Routes">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="uppercase text-slate-500">
                <tr>
                  <th className="pb-3">Destination</th>
                  <th className="pb-3">Gateway</th>
                  <th className="pb-3">Interface</th>
                  <th className="pb-3">Metric</th>
                </tr>
              </thead>
              <tbody>
                {routes.data?.routes.map((route, index) => (
                  <tr key={`${route.interface}-${route.destination}-${index}`} className="border-t border-slate-800">
                    <td className="py-2 pr-3 text-slate-200 font-mono">{route.destination}/{route.netmask}</td>
                    <td className="py-2 pr-3 text-slate-400">{route.gateway}</td>
                    <td className="py-2 pr-3 text-slate-400">{route.interface}</td>
                    <td className="py-2 text-slate-400">{route.metric}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Resolvers">
          <ul className="space-y-2 text-sm">
            {resolvers.data?.resolvers.map((resolver) => (
              <li key={resolver} className="rounded-md bg-slate-950 px-3 py-2 text-slate-200 font-mono">
                {resolver}
              </li>
            ))}
            {resolvers.data?.resolvers.length === 0 && (
              <li className="text-sm text-slate-500">No resolvers configured.</li>
            )}
          </ul>
        </Card>
      </div>
    </div>
  );
}