import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { StatusBadge, ErrorState as WRErrorState, LoadingState as WRLoadingState } from '../components/WireRouter';
import type { WireRouterInterface } from '../types';

const WR_KEYS = ['wirerouter-interfaces', 'wirerouter-tunnels', 'wirerouter-peers', 'wirerouter-routes', 'wirerouter-dashboard', 'wirerouter-config-history', 'wirerouter-audit'];

export default function WireRouterInterfacesPage() {
  const { user } = useAuth();
  const canManage = user?.role === 'Administrator' || user?.role === 'Operator';
  const queryClient = useQueryClient();
  const { data, isPending, error } = useQuery({ queryKey: ['wirerouter-interfaces'], queryFn: api.wirerouterInterfaces });

  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<WireRouterInterface | null>(null);
  const emptyForm = { name: '', listen_port: '51820', address: '', mtu: '', routing_enabled: false, nat6: false, boot_persistent: true, routes: '' };
  const [form, setForm] = useState(emptyForm);
  const parseRoutes = (value: string) => value.split(/[,\n]/).map((r) => r.trim()).filter(Boolean);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const invalidate = () => { for (const key of WR_KEYS) void queryClient.invalidateQueries({ queryKey: [key] }); };
  const onDone = (msg: string) => { setNotice(msg); setActionError(null); setShowCreate(false); setEditing(null); invalidate(); };
  const onFail = (e: unknown) => { setActionError(e instanceof Error ? e.message : 'Operation failed'); setNotice(null); };

  const createMut = useMutation({
    mutationFn: () => api.createWireRouterInterface({
      name: form.name.trim(),
      listen_port: Number.isFinite(Number(form.listen_port)) && form.listen_port.trim() !== '' ? Number(form.listen_port) : 51820,
      ...(form.address.trim() ? { address: form.address.trim() } : {}),
      ...(form.mtu.trim() ? { mtu: Number(form.mtu) } : {}),
      routing_enabled: form.routing_enabled,
      nat6: form.nat6,
      boot_persistent: form.boot_persistent,
      routes: parseRoutes(form.routes),
    }),
    onSuccess: () => { onDone(`Created interface ${form.name.trim()}`); setForm(emptyForm); },
    onError: onFail,
  });

  const updateMut = useMutation({
    mutationFn: () => {
      if (!editing) return Promise.reject(new Error('no interface'));
      return api.updateWireRouterInterface(editing.interface_id, {
        listen_port: form.listen_port.trim() !== '' && Number.isFinite(Number(form.listen_port)) ? Number(form.listen_port) : editing.listen_port,
        address: form.address.trim() ? form.address.trim() : null,
        mtu: form.mtu.trim() && Number.isFinite(Number(form.mtu)) ? Number(form.mtu) : null,
        routing_enabled: form.routing_enabled,
        nat6: form.nat6,
        boot_persistent: form.boot_persistent,
        routes: parseRoutes(form.routes),
      });
    },
    onSuccess: (_d, _v, _c) => onDone(`Saved changes to ${editing?.name ?? 'interface'}`),
    onError: onFail,
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => api.deleteWireRouterInterface(id),
    onSuccess: (_d, id) => onDone(`Deleted interface ${id}`),
    onError: onFail,
  });

  const startMut = useMutation({
    mutationFn: (id: string) => api.startWireRouterInterface(id),
    onSuccess: (_d, id) => onDone(`Started interface ${id}`),
    onError: onFail,
  });

  const stopMut = useMutation({
    mutationFn: (id: string) => api.stopWireRouterInterface(id),
    onSuccess: (_d, id) => onDone(`Stopped interface ${id}`),
    onError: onFail,
  });

  if (isPending) return <WRLoadingState label="Loading interfaces…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;

  const interfaces = data?.interfaces ?? [];

  const startEdit = (iface: WireRouterInterface) => {
    setEditing(iface);
    setShowCreate(false);
    setForm({
      name: iface.name, listen_port: String(iface.listen_port), address: iface.address ?? '', mtu: iface.mtu ? String(iface.mtu) : '',
      routing_enabled: iface.routing_enabled ?? false, nat6: iface.nat6 ?? false,
      boot_persistent: iface.boot_persistent ?? true, routes: (iface.routes ?? []).join(', '),
    });
    setActionError(null); setNotice(null);
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-white">Interfaces</h1>
          <p className="mt-1 text-sm text-slate-400">WireGuard interface list and configuration.</p>
        </div>
        {canManage && (
          <button
            type="button"
            className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
            onClick={() => { setShowCreate((v) => !v); setEditing(null); setForm(emptyForm); setActionError(null); setNotice(null); }}
          >
            Create interface
          </button>
        )}
      </header>

      {notice && <p role="status" className="rounded-md bg-emerald-900/40 px-3 py-2 text-sm text-emerald-300">{notice}</p>}
      {actionError && <p role="alert" className="rounded-md bg-rose-900/40 px-3 py-2 text-sm text-rose-300">{actionError}</p>}

      {canManage && (showCreate || editing) && (
        <Card title={editing ? `Edit ${editing.name}` : 'Create WireGuard interface'} subtitle="Changes are applied to WireGuard safely; private keys are generated server-side and never shown.">
          <form
            className="grid gap-3 sm:grid-cols-2"
            onSubmit={(e) => { e.preventDefault(); if (editing) updateMut.mutate(); else createMut.mutate(); }}
          >
            <label className="text-sm text-slate-300">
              Name
              <input aria-label="Interface name" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.name} disabled={!!editing}
                onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} placeholder="wg0" />
            </label>
            <label className="text-sm text-slate-300">
              Listen port
              <input aria-label="Listen port" type="number" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.listen_port} onChange={(e) => setForm((f) => ({ ...f, listen_port: e.target.value }))} />
            </label>
            <label className="text-sm text-slate-300">
              Address (CIDR)
              <input aria-label="Address" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.address} onChange={(e) => setForm((f) => ({ ...f, address: e.target.value }))} placeholder="10.0.0.1/24" />
            </label>
            <label className="text-sm text-slate-300">
              MTU
              <input aria-label="MTU" type="number" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={form.mtu} onChange={(e) => setForm((f) => ({ ...f, mtu: e.target.value }))} placeholder="1420" />
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-300">
              <input type="checkbox" checked={form.routing_enabled}
                onChange={(e) => setForm((f) => ({ ...f, routing_enabled: e.target.checked }))} />
              Enable routing (forwarding and NAT)
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-300">
              <input type="checkbox" checked={form.nat6}
                onChange={(e) => setForm((f) => ({ ...f, nat6: e.target.checked }))} />
              NAT IPv6 (masquerade)
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-300">
              <input type="checkbox" checked={form.boot_persistent}
                onChange={(e) => setForm((f) => ({ ...f, boot_persistent: e.target.checked }))} />
              Start on boot
            </label>
            <label className="text-sm text-slate-300">
              Managed routes (comma separated CIDRs, requires routing above)
              <input aria-label="Managed routes" disabled={!form.routing_enabled} className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100 disabled:opacity-50"
                value={form.routes} onChange={(e) => setForm((f) => ({ ...f, routes: e.target.value }))} placeholder="192.168.30.0/24" />
            </label>
            <div className="sm:col-span-2 flex gap-2">
              <button type="submit" className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500">
                {editing ? 'Save changes' : 'Create'}
              </button>
              <button type="button" className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-300" onClick={() => { setShowCreate(false); setEditing(null); }}>Cancel</button>
            </div>
          </form>
        </Card>
      )}

      <Card title="WireGuard Interfaces" subtitle={`${interfaces.length} interface${interfaces.length !== 1 ? 's' : ''}`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Name</th><th className="pb-3">State</th><th className="pb-3">Listen Port</th>
                <th className="pb-3">Address</th><th className="pb-3">MTU</th><th className="pb-3">Peers</th>
                <th className="pb-3">RX</th><th className="pb-3">TX</th><th className="pb-3">Public Key</th>
                {canManage && <th className="pb-3">Actions</th>}
              </tr>
            </thead>
            <tbody>
              {interfaces.length ? interfaces.map((iface) => (
                <tr key={iface.interface_id} className="border-t border-slate-800">
                  <td className="py-2 pr-4 text-slate-200 font-mono">{iface.name}</td>
                  <td className="py-2 pr-4 text-slate-400"><StatusBadge status={iface.state} /></td>
                  <td className="py-2 pr-4 text-slate-300 font-mono">{iface.listen_port}</td>
                  <td className="py-2 pr-4 text-slate-400 font-mono">{iface.address ?? 'none'}</td>
                  <td className="py-2 pr-4 text-slate-400 font-mono">{iface.mtu}</td>
                  <td className="py-2 pr-4 text-slate-400 font-mono">{iface.peer_count}</td>
                  <td className="py-2 pr-4 text-slate-400 font-mono">{iface.rx_bytes.toLocaleString()} B</td>
                  <td className="py-2 pr-4 text-slate-400 font-mono">{iface.tx_bytes.toLocaleString()} B</td>
                  <td className="py-2 pr-4 text-slate-400 font-mono text-xs truncate max-w-[12rem]" title={iface.public_key ?? ''}>
                    {iface.public_key ? `${iface.public_key.slice(0, 12)}…` : 'none'}
                    <span className="sr-only">private key {iface.private_key_status}; private key not shown</span>
                  </td>
                  {canManage && (
                    <td className="py-2 pr-4">
                      <div className="flex gap-2">
                        {iface.state === 'up' ? (
                          <button type="button" className="text-indigo-300 hover:underline" onClick={() => stopMut.mutate(iface.interface_id)}>Stop</button>
                        ) : (
                          <button type="button" className="text-indigo-300 hover:underline" onClick={() => startMut.mutate(iface.interface_id)}>Start</button>
                        )}
                        <button type="button" className="text-indigo-300 hover:underline" onClick={() => startEdit(iface)}>Edit</button>
                        <button type="button" className="text-rose-300 hover:underline"
                          onClick={() => { if (window.confirm(`Delete interface ${iface.name}? This removes WireGuard config.`)) deleteMut.mutate(iface.interface_id); }}>
                          Delete
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              )) : (
                <tr><td colSpan={canManage ? 9 : 8} className="py-4 text-slate-500 text-center">
                  No interfaces configured.{canManage ? ' Create one to get started.' : ''}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
