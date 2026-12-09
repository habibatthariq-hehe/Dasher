import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import {
  ErrorState as WRErrorState,
  LoadingState as WRLoadingState,
} from '../components/WireRouter';

const inputClass = 'mt-1 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100';
const parseList = (value: string) => value.split(/[,\n]/).map((v) => v.trim()).filter(Boolean);

export default function WireRouterPrivateDNSPage() {
  const { user } = useAuth();
  const canManage = user?.role === 'Administrator' || user?.role === 'Operator';
  const queryClient = useQueryClient();
  const settingsQuery = useQuery({
    queryKey: ['wirerouter-settings'],
    queryFn: api.wirerouterSettings,
    enabled: canManage,
  });

  const [endpoint, setEndpoint] = useState('');
  const [dnsPrimary, setDnsPrimary] = useState('');
  const [dnsSecondary, setDnsSecondary] = useState('');
  const [forwarders, setForwarders] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    const s = settingsQuery.data;
    if (s) {
      setEndpoint(s.endpoint ?? '');
      setDnsPrimary(s.dns_primary ?? '');
      setDnsSecondary(s.dns_secondary ?? '');
      setForwarders((s.dns_forwarders ?? []).join(', '));
    }
  }, [settingsQuery.data]);

  const settingsMut = useMutation({
    mutationFn: () => api.updateWireRouterSettings({
      endpoint: endpoint.trim() || null,
      dns_primary: dnsPrimary.trim() || null,
      dns_secondary: dnsSecondary.trim() || null,
      dns_forwarders: parseList(forwarders),
    }),
    onSuccess: () => {
      setNotice('Private DNS settings saved and BIND9 forwarders applied.');
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ['wirerouter-settings'] });
    },
    onError: (e: unknown) => {
      setActionError(e instanceof Error ? e.message : 'Operation failed');
      setNotice(null);
    },
  });

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    settingsMut.mutate();
  };

  if (settingsQuery.isPending && canManage) return <WRLoadingState label="Loading DNS settings…" />;
  if (settingsQuery.error instanceof Error) return <WRErrorState message={settingsQuery.error.message} />;

  const current = settingsQuery.data;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Private DNS</h1>
        <p className="mt-1 text-sm text-slate-400">Client DNS policy and BIND9 forwarders for WireGuard clients on this server.</p>
      </header>

      {notice && <p role="status" className="rounded-md bg-emerald-900/40 px-3 py-2 text-sm text-emerald-300">{notice}</p>}
      {actionError && <p role="alert" className="rounded-md bg-rose-900/40 px-3 py-2 text-sm text-rose-300">{actionError}</p>}

      <Card title="How this works" subtitle="Hybrid DNS model">
        <p className="text-sm text-slate-400">
          Client DNS servers below are baked into newly issued client profiles. Point clients at this server (its WireGuard
          address) so internal zones resolve locally, and set forwarders so everything else is resolved upstream by BIND9.
          Client DNS and forwarders are separate lists on purpose: a forwarder that points back at this server is rejected.
          Manage internal zones and records on the DNS pages; this page only sets policy and forwarders, then reloads BIND9.
        </p>
        {current && (
          <dl className="mt-3 grid gap-1 text-sm">
            <div className="flex justify-between">
              <dt className="text-slate-500">Client DNS</dt>
              <dd className="text-slate-300 font-mono">{[current.dns_primary, current.dns_secondary].filter(Boolean).join(', ') || 'not set'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">BIND9 forwarders</dt>
              <dd className="text-slate-300 font-mono">{current.dns_forwarders.join(', ') || 'not set'}</dd>
            </div>
          </dl>
        )}
      </Card>

      {canManage && (
        <Card title="DNS Settings" subtitle="Saving applies forwarders to BIND9 on this server (backup, validated, then reload)">
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={submit}>
            <label className="text-sm text-slate-300">
              Server endpoint (host:port)
              <input aria-label="Server endpoint" className={inputClass} value={endpoint} onChange={(e) => setEndpoint(e.target.value)} placeholder="203.0.113.10:51820" />
            </label>
            <label className="text-sm text-slate-300">
              Client DNS primary (this server)
              <input aria-label="Client DNS primary" className={inputClass} value={dnsPrimary} onChange={(e) => setDnsPrimary(e.target.value)} placeholder="10.8.0.1" />
            </label>
            <label className="text-sm text-slate-300">
              Client DNS secondary
              <input aria-label="Client DNS secondary" className={inputClass} value={dnsSecondary} onChange={(e) => setDnsSecondary(e.target.value)} placeholder="1.1.1.1" />
            </label>
            <label className="text-sm text-slate-300">
              BIND9 forwarders (comma separated IPs)
              <input aria-label="BIND9 forwarders" className={inputClass} value={forwarders} onChange={(e) => setForwarders(e.target.value)} placeholder="1.1.1.1, 8.8.8.8" />
            </label>
            <div className="sm:col-span-2">
              <button type="submit" disabled={settingsMut.isPending || !settingsQuery.data}
                className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
                {settingsMut.isPending ? 'Saving…' : 'Save DNS settings'}
              </button>
            </div>
          </form>
          <p className="mt-3 text-xs text-slate-500">
            Deployment note: BIND9 must listen on the WireGuard interface for clients to reach it, and must not be exposed as an
            unrestricted public resolver on the internet-facing address.
          </p>
        </Card>
      )}
    </div>
  );
}
