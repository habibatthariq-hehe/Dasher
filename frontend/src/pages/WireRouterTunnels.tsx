import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import {
  EmptyState,
  ErrorState as WRErrorState,
  LoadingState as WRLoadingState,
  PeerDetails,
  TunnelStatus,
} from '../components/WireRouter';

export default function WireRouterTunnelsPage() {
  const { data: tunnelsData, isPending: tunnelsPending, error: tunnelsError } = useQuery({
    queryKey: ['wirerouter-tunnels'],
    queryFn: api.wirerouterTunnels,
  });
  const { data: peersData, isPending: peersPending, error: peersError } = useQuery({
    queryKey: ['wirerouter-peers'],
    queryFn: api.wirerouterPeers,
  });

  if (tunnelsPending || peersPending) return <WRLoadingState label="Loading tunnels and peers…" />;
  if (tunnelsError instanceof Error) return <WRErrorState message={tunnelsError.message} />;
  if (peersError instanceof Error) return <WRErrorState message={peersError.message} />;

  const tunnels = tunnelsData?.tunnels ?? [];
  const peers = peersData?.peers ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Tunnels & Peers</h1>
        <p className="mt-1 text-sm text-slate-400">WireGuard tunnel and peer management.</p>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Tunnels" subtitle={`${tunnels.length} tunnel${tunnels.length !== 1 ? 's' : ''}`}>
          {tunnels.length ? (
            <ul className="space-y-2 text-sm">
              {tunnels.map((tunnel) => (
                <li key={tunnel.tunnel_id} className="border-b border-slate-800 pb-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-medium text-slate-200">{tunnel.name}</div>
                      <div className="text-xs text-slate-500 font-mono">{tunnel.local_interface}</div>
                    </div>
                    <TunnelStatus tunnel={{ state: tunnel.state, name: tunnel.name } } />
                  </div>
                  <div className="mt-1 flex gap-4 text-xs text-slate-500">
                    <span>Peers: {tunnel.peers.length}</span>
                    <span>RX: {tunnel.rx_bytes.toLocaleString()} B</span>
                    <span>TX: {tunnel.tx_bytes.toLocaleString()} B</span>
                    <span className="font-mono">Handshake: {tunnel.last_handshake ?? 'never'}</span>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState message="No tunnels configured." />
          )}
        </Card>

        <Card title="Peers" subtitle={`${peers.length} peer${peers.length !== 1 ? 's' : ''}`}>
          {peers.length ? (
            <ul className="space-y-2 text-sm">
              {peers.map((peer) => (
                <li key={peer.peer_id} className="border-b border-slate-800 pb-2">
                  <PeerDetails peer={peer} />
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState message="No peers configured." />
          )}
        </Card>
      </div>
    </div>
  );
}