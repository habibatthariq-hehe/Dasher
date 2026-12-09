import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { StatusBadge, ErrorState as WRErrorState, LoadingState as WRLoadingState } from '../components/WireRouter';

export default function WireRouterRoutingPage() {
  const { user } = useAuth();
  const canManage = user?.role === 'Administrator' || user?.role === 'Operator';
  const queryClient = useQueryClient();
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-routes'],
    queryFn: api.wirerouterRoutes,
  });
  const interfacesQuery = useQuery({
    queryKey: ['wirerouter-interfaces'],
    queryFn: api.wirerouterInterfaces,
    enabled: canManage,
  });
  const [routeInterface, setRouteInterface] = useState('');
  const [destination, setDestination] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['wirerouter-routes'] });
    void queryClient.invalidateQueries({ queryKey: ['wirerouter-interfaces'] });
  };
  const updateRoutesMut = useMutation({
    mutationFn: ({ interfaceId, routes }: { interfaceId: string; routes: string[] }) =>
      api.updateWireRouterInterface(interfaceId, { routes }),
    onSuccess: () => { setNotice('Managed routes updated.'); setActionError(null); setDestination(''); invalidate(); },
    onError: (e: unknown) => { setActionError(e instanceof Error ? e.message : 'Operation failed'); setNotice(null); },
  });

  const ifaceOptions = interfacesQuery.data?.interfaces ?? [];
  const routingOptions = ifaceOptions.filter((i) => i.routing_enabled);
  const routesFor = (interfaceId: string) =>
    ifaceOptions.find((i) => i.interface_id === interfaceId)?.routes ?? [];
  const normRoute = (d: string) => d.replace(/\/(32|128)$/, '');

  const addRoute = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const target = routeInterface || routingOptions[0]?.interface_id;
    const dest = destination.trim();
    if (!target || !dest) return;
    updateRoutesMut.mutate({ interfaceId: target, routes: [...routesFor(target), dest] });
  };

  if (isPending) return <WRLoadingState label="Loading routes…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;

  const routes = data?.routes ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Routing</h1>
        <p className="mt-1 text-sm text-slate-400">Route table, policy routing, and diagnostics.</p>
      </header>

      {notice && <p role="status" className="rounded-md bg-emerald-900/40 px-3 py-2 text-sm text-emerald-300">{notice}</p>}
      {actionError && <p role="alert" className="rounded-md bg-rose-900/40 px-3 py-2 text-sm text-rose-300">{actionError}</p>}

      {canManage && (
        <Card title="Managed Routes" subtitle="Routes applied through routing-enabled interfaces and restored at boot">
          <form className="grid gap-3 sm:grid-cols-3" onSubmit={addRoute}>
            <label className="text-sm text-slate-300">
              Interface
              <select aria-label="Route interface" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={routeInterface || routingOptions[0]?.interface_id || ''}
                onChange={(e) => setRouteInterface(e.target.value)}>
                {routingOptions.map((iface) => (<option key={iface.interface_id} value={iface.interface_id}>{iface.name}</option>))}
              </select>
            </label>
            <label className="text-sm text-slate-300">
              Destination CIDR
              <input aria-label="Destination CIDR" className="mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                value={destination} onChange={(e) => setDestination(e.target.value)} placeholder="192.168.30.0/24" />
            </label>
            <div className="flex items-end">
              <button type="submit" className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500">Add route</button>
            </div>
          </form>
        </Card>
      )}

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
                <th className="pb-3">Managed</th>
                {canManage && <th className="pb-3">Actions</th>}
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
                    <td className="py-2 pr-4 text-slate-400 text-xs">{route.managed ? 'Dasher' : 'System'}</td>
                    {canManage && (
                      <td className="py-2 pr-4">
                        {route.managed && (
                          <button type="button" className="text-rose-300 hover:underline"
                            aria-label={`Delete managed route ${route.destination}`}
                            onClick={() => updateRoutesMut.mutate({
                              interfaceId: route.interface,
                              routes: routesFor(route.interface).filter((r) => normRoute(r) !== normRoute(route.destination)),
                            })}>
                            Delete
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={canManage ? 9 : 8} className="py-4 text-slate-500 text-center">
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