import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import {
  EmptyState,
  ErrorState as WRErrorState,
  LoadingState as WRLoadingState,
  PeerDetails,
  TunnelStatus,
} from '../components/WireRouter';
import type { WireRouterPeer } from '../types';

const WR_KEYS = ['wirerouter-tunnels', 'wirerouter-peers', 'wirerouter-routes', 'wirerouter-dashboard', 'wirerouter-interfaces', 'wirerouter-config-history', 'wirerouter-audit'];

export default function WireRouterTunnelsPage() {
  const { user } = useAuth();
  const canManage = user?.role === 'Administrator' || user?.role === 'Operator';
  const queryClient = useQueryClient();
  const { data: tunnelsData, isPending: tunnelsPending, error: tunnelsError } = useQuery({
    queryKey: ['wirerouter-tunnels'],
    queryFn: api.wirerouterTunnels,
  });
  const { data: peersData, isPending: peersPending, error: peersError } = useQuery({
    queryKey: ['wirerouter-peers'],
    queryFn: api.wirerouterPeers,
  });

  const [editing, setEditing] = useState<WireRouterPeer | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({ interface_id: '', public_key: '', preshared_key: '', endpoint: '', allowed_ips: '', persistent_keepalive: '', name: '' });
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const invalidate = () => { for (const key of WR_KEYS) void queryClient.invalidateQueries({ queryKey: [key] }); };
  const onDone = (msg: string) => { setNotice(msg); setActionError(null); setShowAdd(false); setEditing(null); invalidate(); };
  const onFail = (e: unknown) => { setActionError(e instanceof Error ? e.message : 'Operation failed'); setNotice(null); };

  const splitIps = (v: string) => v.split(',').map((s) => s.trim()).filter(Boolean);

  const createMut = useMutation({
    mutationFn: () => api.createWireRouterPeer(form.interface_id, {
      public_key: form.public_key.trim(),
      ...(form.preshared_key.trim() ? { preshared_key: form.preshared_key.trim() } : {}),
      ...(form.endpoint.trim() ? { endpoint: form.endpoint.trim() } : {}),
      allowed_ips: splitIps(form.allowed_ips),
      ...(form.persistent_keepalive.trim() ? { persistent_keepalive: Number(form.persistent_keepalive) } : {}),
      ...(form.name.trim() ? { name: form.name.trim() } : {}),
    }),
    onSuccess: () => onDone('Peer added'), onError: onFail,
  });

  const updateMut = useMutation({
    mutationFn: () => {
      if (!editing) return Promise.reject(new Error('no peer'));
      const interfaceId = form.interface_id || peerInterface(editing);
      return api.updateWireRouterPeer(interfaceId, editing.peer_id, {
        ...(form.endpoint !== undefined ? { endpoint: form.endpoint.trim() ? form.endpoint.trim() : null } : {}),
        allowed_ips: splitIps(form.allowed_ips),
        persistent_keepalive: form.persistent_keepalive.trim() ? Number(form.persistent_keepalive) : null,
        preshared_key: form.preshared_key.trim() ? form.preshared_key.trim() : null,
        name: form.name.trim() ? form.name.trim() : null,
      });
    },
    onSuccess: () => onDone('Peer saved'), onError: onFail,
  });

  const deleteMut = useMutation({
    mutationFn: (p: WireRouterPeer) => api.deleteWireRouterPeer(peerInterface(p), p.peer_id),
    onSuccess: () => onDone('Peer removed'), onError: onFail,
  });

  if (tunnelsPending || peersPending) return <WRLoadingState label="Loading tunnels and peers…" />;
  if (tunnelsError instanceof Error) return <WRErrorState message={tunnelsError.message} />;
  if (peersError instanceof Error) return <WRErrorState message={peersError.message} />;

  const tunnels = tunnelsData?.tunnels ?? [];
  const peers = peersData?.peers ?? [];
  const interfaces = tunnels.map((t) => t.local_interface).filter(Boolean);

  function peerInterface(p: WireRouterPeer): string {
    const t = tunnels.find((x) => x.tunnel_id === p.tunnel_id);
    return t?.local_interface ?? p.tunnel_id.replace(/^tunnel-/, '');
  }

  const startEdit = (p: WireRouterPeer) => {
    setEditing(p); setShowAdd(false);
    setForm({ interface_id: peerInterface(p), public_key: p.public_key, preshared_key: '', endpoint: p.endpoint ?? '',
      allowed_ips: p.allowed_ips.join(', '), persistent_keepalive: p.persistent_keepalive != null ? String(p.persistent_keepalive) : '',
      name: '' });
    setActionError(null); setNotice(null);
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-white">Tunnels & Peers</h1>
          <p className="mt-1 text-sm text-slate-400">WireGuard tunnels and peers. Private/preshared keys are never shown.</p>
        </div>
        {canManage && (
          <button type="button" className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
            onClick={() => { setShowAdd((v) => !v); setEditing(null); setForm({ interface_id: interfaces[0] ?? '', public_key: '', preshared_key: '', endpoint: '', allowed_ips: '', persistent_keepalive: '', name: '' }); setActionError(null); setNotice(null); }}>
            Add peer
          </button>
        )}
      </header>

      {notice && <p role="status" className="rounded-md bg-emerald-900/40 px-3 py-2 text-sm text-emerald-300">{notice}</p>}
      {actionError && <p role="alert" className="rounded-md bg-rose-900/40 px-3 py-2 text-sm text-rose-300">{actionError}</p>}

      {canManage && (showAdd || editing) && (
        <Card title={editing ? `Edit peer` : 'Add WireGuard peer'} subtitle="Applied to WireGuard safely. Preshared key is stored, never shown.">
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (editing) updateMut.mutate(); else createMut.mutate(); }}>
            <label className="text-sm text-slate-300">Interface
              <select aria-label="Interface" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.interface_id} disabled={!!editing} onChange={(e) => setForm((f) => ({ ...f, interface_id: e.target.value }))}>
                {interfaces.length ? interfaces.map((i) => <option key={i} value={i}>{i}</option>) : <option value="" disabled>No interfaces available</option>}
              </select>
            </label>
            <label className="text-sm text-slate-300">Public key
              <input aria-label="Public key" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100 font-mono"
                value={form.public_key} disabled={!!editing} onChange={(e) => setForm((f) => ({ ...f, public_key: e.target.value }))} placeholder="base64 public key" />
            </label>
            <label className="text-sm text-slate-300">Preshared key (optional)
              <input aria-label="Preshared key" type="password" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.preshared_key} onChange={(e) => setForm((f) => ({ ...f, preshared_key: e.target.value }))} placeholder={editing ? 'leave blank to keep' : 'optional'} />
            </label>
            <label className="text-sm text-slate-300">Endpoint
              <input aria-label="Endpoint" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.endpoint} onChange={(e) => setForm((f) => ({ ...f, endpoint: e.target.value }))} placeholder="host:port" />
            </label>
            <label className="text-sm text-slate-300">Allowed IPs (CIDR, comma-separated)
              <input aria-label="Allowed IPs" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.allowed_ips} onChange={(e) => setForm((f) => ({ ...f, allowed_ips: e.target.value }))} placeholder="10.0.0.2/32" />
            </label>
            <label className="text-sm text-slate-300">Persistent keepalive (s)
              <input aria-label="Persistent keepalive" type="number" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.persistent_keepalive} onChange={(e) => setForm((f) => ({ ...f, persistent_keepalive: e.target.value }))} />
            </label>
            <label className="text-sm text-slate-300 sm:col-span-2">Name (Dasher label)
              <input aria-label="Peer name" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
            </label>
            <div className="sm:col-span-2 flex gap-2">
              <button type="submit" className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500">{editing ? 'Save peer' : 'Add peer'}</button>
              <button type="button" className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-300" onClick={() => { setShowAdd(false); setEditing(null); }}>Cancel</button>
            </div>
          </form>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Tunnels" subtitle={`${tunnels.length} tunnel${tunnels.length !== 1 ? 's' : ''}`}>
          {tunnels.length ? (
            <ul className="space-y-2 text-sm">
              {tunnels.map((tunnel) => (
                <li key={tunnel.tunnel_id} className="border-b border-slate-800 pb-2">
                  <div className="flex items-start justify-between gap-2">
                    <div><div className="font-medium text-slate-200">{tunnel.name}</div><div className="text-xs text-slate-500 font-mono">{tunnel.local_interface}</div></div>
                    <TunnelStatus tunnel={tunnel} />
                  </div>
                  <div className="mt-1 flex gap-4 text-xs text-slate-500">
                    <span>Peers: {tunnel.peers.length}</span><span>RX: {tunnel.rx_bytes.toLocaleString()} B</span><span>TX: {tunnel.tx_bytes.toLocaleString()} B</span><span className="font-mono">Handshake: {tunnel.last_handshake ?? 'never'}</span>
                  </div>
                </li>
              ))}
            </ul>
          ) : <EmptyState message="No tunnels configured." />}
        </Card>

        <Card title="Peers" subtitle={`${peers.length} peer${peers.length !== 1 ? 's' : ''}`}>
          {peers.length ? (
            <ul className="space-y-2 text-sm">
              {peers.map((peer) => (
                <li key={peer.peer_id} className="border-b border-slate-800 pb-2">
                  <PeerDetails peer={peer} />
                  {canManage && (
                    <div className="mt-1 flex gap-2 text-xs">
                      <button type="button" className="text-indigo-300 hover:underline" onClick={() => startEdit(peer)}>Edit peer</button>
                      <button type="button" className="text-rose-300 hover:underline"
                        onClick={() => { if (window.confirm('Remove this peer?')) deleteMut.mutate(peer); }}>Remove peer</button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          ) : <EmptyState message="No peers configured." />}
        </Card>
      </div>
    </div>
  );
}
