import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { StatusBadge, ErrorState as WRErrorState, LoadingState as WRLoadingState } from '../components/WireRouter';

export default function WireRouterInterfacesPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-interfaces'],
    queryFn: api.wirerouterInterfaces,
  });

  if (isPending) return <WRLoadingState label="Loading interfaces…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;

  const interfaces = data?.interfaces ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Interfaces</h1>
        <p className="mt-1 text-sm text-slate-400">WireGuard interface list and configuration.</p>
      </header>

      <Card title="WireGuard Interfaces" subtitle={`${interfaces.length} interface${interfaces.length !== 1 ? 's' : ''}`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Name</th>
                <th className="pb-3">State</th>
                <th className="pb-3">Listen Port</th>
                <th className="pb-3">Address</th>
                <th className="pb-3">MTU</th>
                <th className="pb-3">Peers</th>
                <th className="pb-3">RX</th>
                <th className="pb-3">TX</th>
              </tr>
            </thead>
            <tbody>
              {interfaces.length ? (
                interfaces.map((iface) => (
                  <tr key={iface.interface_id} className="border-t border-slate-800">
                    <td className="py-2 pr-4 text-slate-200 font-mono">{iface.name}</td>
                    <td className="py-2 pr-4 text-slate-400">
                      <StatusBadge status={iface.state} />
                    </td>
                    <td className="py-2 pr-4 text-slate-300 font-mono">{iface.listen_port}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono">{iface.address ?? 'none'}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono">{iface.mtu}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono">{iface.peer_count}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono">{iface.rx_bytes.toLocaleString()} B</td>
                    <td className="py-2 text-slate-400 font-mono">{iface.tx_bytes.toLocaleString()} B</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={8} className="py-4 text-slate-500 text-center">
                    No interfaces configured.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}