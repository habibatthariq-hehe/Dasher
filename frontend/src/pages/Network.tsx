import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Button, Card, inputClass } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { useAuth } from '../hooks/useAuth';
import { api } from '../services/api';
import type { FirewallRule } from '../types';
import { formatBytes } from '../utils/format';

export default function NetworkPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'Administrator';
  const canReadFirewall = isAdmin || user?.role === 'Operator';
  const queryClient = useQueryClient();
  const interfaces = useQuery({ queryKey: ['interfaces'], queryFn: api.interfaces });
  const routes = useQuery({ queryKey: ['routes'], queryFn: api.routes });
  const resolvers = useQuery({ queryKey: ['resolvers'], queryFn: api.resolvers });
  const firewall = useQuery({
    queryKey: ['host-firewall'],
    queryFn: api.hostFirewall,
    enabled: canReadFirewall,
  });
  const [fwDirection, setFwDirection] = useState<FirewallRule['direction']>('input');
  const [fwAction, setFwAction] = useState<FirewallRule['action']>('accept');
  const [fwProtocol, setFwProtocol] = useState<FirewallRule['protocol']>('tcp');
  const [fwPort, setFwPort] = useState('');
  const [fwSource, setFwSource] = useState('');

  const firewallMut = useMutation({
    mutationFn: (rules: FirewallRule[]) => api.updateHostFirewall(rules),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['host-firewall'] }),
  });
  const firewallRules = firewall.data?.rules ?? [];

  const addFirewallRule = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const rule: FirewallRule = {
      direction: fwDirection,
      action: fwAction,
      protocol: fwProtocol,
      port: fwProtocol === 'any' ? null : Number(fwPort),
      source: fwSource.trim() || null,
    };
    firewallMut.mutate([...firewallRules, rule]);
  };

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

      <Card title="Host Firewall" subtitle="Dasher-managed nftables rules; base chain policies stay accept">
        {!canReadFirewall ? (
          <p className="text-sm text-slate-400">Administrator or Operator access is required to view host firewall rules.</p>
        ) : (
          <div className="space-y-3">
            {firewall.error instanceof Error && <Banner tone="error">{firewall.error.message}</Banner>}
            {firewallMut.error instanceof Error && <Banner tone="error">{firewallMut.error.message}</Banner>}
            {firewallMut.isSuccess && <Banner tone="success">Host firewall rules applied.</Banner>}
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase text-slate-500">
                  <tr><th className="pb-3">Direction</th><th className="pb-3">Action</th><th className="pb-3">Protocol</th><th className="pb-3">Port</th><th className="pb-3">Source</th>{isAdmin && <th className="pb-3">Actions</th>}</tr>
                </thead>
                <tbody>
                  {firewallRules.length ? firewallRules.map((rule, index) => (
                    <tr key={`${rule.direction}-${rule.action}-${rule.protocol}-${rule.port}-${index}`} className="border-t border-slate-800">
                      <td className="py-2 pr-3 text-slate-300">{rule.direction}</td>
                      <td className="py-2 pr-3 text-slate-300">{rule.action}</td>
                      <td className="py-2 pr-3 text-slate-300">{rule.protocol}</td>
                      <td className="py-2 pr-3 text-slate-400 font-mono">{rule.port ?? 'any'}</td>
                      <td className="py-2 pr-3 text-slate-400 font-mono">{rule.source ?? 'any'}</td>
                      {isAdmin && (
                        <td className="py-2 pr-3">
                          <button type="button" className="text-rose-300 hover:underline" disabled={firewallMut.isPending}
                            onClick={() => firewallMut.mutate(firewallRules.filter((_, i) => i !== index))}>
                            Delete
                          </button>
                        </td>
                      )}
                    </tr>
                  )) : (
                    <tr><td colSpan={isAdmin ? 6 : 5} className="py-4 text-center text-slate-500">No host firewall rules configured.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            {isAdmin && (
              <form className="grid gap-3 sm:grid-cols-5" onSubmit={addFirewallRule}>
                <label className="text-sm text-slate-300">
                  Direction
                  <select aria-label="Direction" className={inputClass} value={fwDirection} onChange={(e) => setFwDirection(e.target.value as FirewallRule['direction'])}>
                    <option value="input">input</option><option value="forward">forward</option><option value="output">output</option>
                  </select>
                </label>
                <label className="text-sm text-slate-300">
                  Action
                  <select aria-label="Action" className={inputClass} value={fwAction} onChange={(e) => setFwAction(e.target.value as FirewallRule['action'])}>
                    <option value="accept">accept</option><option value="drop">drop</option><option value="reject">reject</option>
                  </select>
                </label>
                <label className="text-sm text-slate-300">
                  Protocol
                  <select aria-label="Protocol" className={inputClass} value={fwProtocol} onChange={(e) => setFwProtocol(e.target.value as FirewallRule['protocol'])}>
                    <option value="tcp">tcp</option><option value="udp">udp</option><option value="any">any</option>
                  </select>
                </label>
                <label className="text-sm text-slate-300">
                  Port
                  <input aria-label="Port" type="number" className={inputClass} value={fwPort} disabled={fwProtocol === 'any'} onChange={(e) => setFwPort(e.target.value)} placeholder="51820" />
                </label>
                <label className="text-sm text-slate-300">
                  Source CIDR (optional)
                  <input aria-label="Source CIDR" className={inputClass} value={fwSource} onChange={(e) => setFwSource(e.target.value)} placeholder="192.168.1.0/24" />
                </label>
                <div className="sm:col-span-5">
                  <Button variant="primary" type="submit" disabled={firewallMut.isPending}>Add rule</Button>
                </div>
              </form>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}