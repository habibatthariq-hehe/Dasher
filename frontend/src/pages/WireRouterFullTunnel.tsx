import { useEffect, useState, type FormEvent } from 'react';
import QRCode from 'qrcode';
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

export default function WireRouterFullTunnelPage() {
  const { user } = useAuth();
  const canManage = user?.role === 'Administrator' || user?.role === 'Operator';
  const queryClient = useQueryClient();
  const statusQuery = useQuery({ queryKey: ['wirerouter-status'], queryFn: api.wirerouterStatus });
  const interfacesQuery = useQuery({ queryKey: ['wirerouter-interfaces'], queryFn: api.wirerouterInterfaces });
  const settingsQuery = useQuery({
    queryKey: ['wirerouter-settings'],
    queryFn: api.wirerouterSettings,
    enabled: canManage,
  });

  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [endpoint, setEndpoint] = useState('');
  const [dnsPrimary, setDnsPrimary] = useState('');
  const [dnsSecondary, setDnsSecondary] = useState('');

  const [profileInterface, setProfileInterface] = useState('');
  const [profileName, setProfileName] = useState('');
  const [mode, setMode] = useState<'split' | 'full'>('full');
  const [splitNetworks, setSplitNetworks] = useState('');
  const [exclusions, setExclusions] = useState('');
  const [behindNat, setBehindNat] = useState(true);
  const [mtu, setMtu] = useState('');
  const [clientConfig, setClientConfig] = useState<string | null>(null);
  const [qrCodeUrl, setQrCodeUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!clientConfig) {
      setQrCodeUrl(null);
      return;
    }
    let cancelled = false;
    QRCode.toDataURL(clientConfig, { margin: 1, width: 220 })
      .then((url) => { if (!cancelled) setQrCodeUrl(url); })
      .catch(() => { if (!cancelled) setQrCodeUrl(null); });
    return () => { cancelled = true; };
  }, [clientConfig]);

  useEffect(() => {
    const s = settingsQuery.data;
    if (s) {
      setEndpoint(s.endpoint ?? '');
      setDnsPrimary(s.dns_primary ?? '');
      setDnsSecondary(s.dns_secondary ?? '');
    }
  }, [settingsQuery.data]);

  const interfaces = interfacesQuery.data?.interfaces ?? [];
  useEffect(() => {
    if (!profileInterface && interfaces.length > 0) setProfileInterface(interfaces[0].interface_id);
  }, [interfaces, profileInterface]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['wirerouter-settings'] });
    void queryClient.invalidateQueries({ queryKey: ['wirerouter-interfaces'] });
    void queryClient.invalidateQueries({ queryKey: ['wirerouter-peers'] });
    void queryClient.invalidateQueries({ queryKey: ['wirerouter-tunnels'] });
  };
  const onFail = (e: unknown) => {
    setActionError(e instanceof Error ? e.message : 'Operation failed');
    setNotice(null);
  };

  const settingsMut = useMutation({
    mutationFn: () => api.updateWireRouterSettings({
      endpoint: endpoint.trim() || null,
      dns_primary: dnsPrimary.trim() || null,
      dns_secondary: dnsSecondary.trim() || null,
    }),
    onSuccess: () => { setNotice('Server endpoint and DNS settings saved. New profiles will use them.'); setActionError(null); invalidate(); },
    onError: onFail,
  });

  const profileMut = useMutation({
    mutationFn: () => api.createWireRouterClientProfile({
      interface_id: profileInterface,
      name: profileName.trim(),
      mode,
      split_networks: mode === 'split' ? parseList(splitNetworks) : [],
      exclusions: parseList(exclusions),
      behind_nat: behindNat,
      mtu: mtu.trim() && Number.isFinite(Number(mtu)) ? Number(mtu) : null,
    }),
    onSuccess: (result) => {
      setClientConfig(result.client_config);
      setNotice(`Created client profile ${profileName.trim()}. Save the config now; it will not be shown again.`);
      setActionError(null);
      invalidate();
    },
    onError: onFail,
  });

  const submitProfile = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setClientConfig(null);
    profileMut.mutate();
  };

  const downloadConfig = () => {
    if (!clientConfig) return;
    const blob = new Blob([clientConfig], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `${profileName.trim() || 'dasher-client'}.conf`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const copyConfig = async () => {
    try {
      await navigator.clipboard.writeText(clientConfig ?? '');
      setNotice('Client config copied to clipboard.');
      setActionError(null);
    } catch {
      setActionError('Copy failed in this browser. Use Download client config instead.');
    }
  };

  if (statusQuery.isPending || interfacesQuery.isPending) return <WRLoadingState label="Loading WireGuard status…" />;
  if (statusQuery.error instanceof Error) return <WRErrorState message={statusQuery.error.message} />;
  if (interfacesQuery.error instanceof Error) return <WRErrorState message={interfacesQuery.error.message} />;

  const status = statusQuery.data;
  const routingInterfaces = interfaces.filter((i) => i.routing_enabled);

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Full Tunnel</h1>
        <p className="mt-1 text-sm text-slate-400">Client tunnel modes, forwarding and NAT, kill-switch isolation, and client profile export for this server.</p>
      </header>

      {notice && <p role="status" className="rounded-md bg-emerald-900/40 px-3 py-2 text-sm text-emerald-300">{notice}</p>}
      {actionError && <p role="alert" className="rounded-md bg-rose-900/40 px-3 py-2 text-sm text-rose-300">{actionError}</p>}

      <Card title="Backend Capability" subtitle="Single-server WireRouter profile">
        <dl className="grid gap-2 text-sm">
          <div className="flex justify-between">
            <dt className="text-slate-500">WireGuard tooling</dt>
            <dd className={status?.available ? 'text-emerald-400' : 'text-rose-400'}>
              {status?.available ? 'available' : 'unavailable'}
            </dd>
          </div>
          {status?.reason && <p className="text-xs text-slate-500">{status.reason}</p>}
          <div className="flex justify-between">
            <dt className="text-slate-500">Routing interfaces</dt>
            <dd className="text-slate-300">{routingInterfaces.length}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-slate-500">Detected egress IP</dt>
            <dd className="text-slate-300 font-mono">{interfaces[0]?.egress_ip ?? 'unknown'}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-slate-500">Forward isolation (kill-switch)</dt>
            <dd className={routingInterfaces.length ? 'text-emerald-400' : 'text-slate-400'}>
              {routingInterfaces.length ? 'active for routing interfaces' : 'inactive (no routing-enabled interfaces)'}
            </dd>
          </div>
        </dl>
        <p className="mt-3 text-xs text-slate-500">
          Enable routing on an interface (Interfaces page) to apply forwarding, NAT, and forward isolation on this server.
          Multi-core failover is not implemented; Dasher manages this server only.
        </p>
      </Card>

      {canManage && (
        <Card title="Server Endpoint and Client DNS" subtitle="Used by new client profiles; changing these does not rewrite already downloaded configs">
          <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); settingsMut.mutate(); }}>
            <label className="text-sm text-slate-300">
              Server endpoint (host:port)
              <input aria-label="Server endpoint" className={inputClass} value={endpoint} onChange={(e) => setEndpoint(e.target.value)} placeholder="203.0.113.10:51820" />
            </label>
            <label className="text-sm text-slate-300">
              Client DNS primary
              <input aria-label="Client DNS primary" className={inputClass} value={dnsPrimary} onChange={(e) => setDnsPrimary(e.target.value)} placeholder="10.8.0.1" />
            </label>
            <label className="text-sm text-slate-300">
              Client DNS secondary
              <input aria-label="Client DNS secondary" className={inputClass} value={dnsSecondary} onChange={(e) => setDnsSecondary(e.target.value)} placeholder="1.1.1.1" />
            </label>
            <div className="sm:col-span-3">
              <button type="submit" disabled={!settingsQuery.data || settingsMut.isPending} className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50">Save endpoint and DNS</button>
            </div>
          </form>
        </Card>
      )}

      {canManage && (
        <Card title="Create Client Profile" subtitle="Generates a keypair, adds the peer on this server, and shows the client config once">
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={submitProfile}>
            <label className="text-sm text-slate-300">
              Interface
              <select aria-label="Interface" className={inputClass} value={profileInterface} onChange={(e) => setProfileInterface(e.target.value)}>
                {interfaces.map((iface) => (<option key={iface.interface_id} value={iface.interface_id}>{iface.name}</option>))}
              </select>
            </label>
            <label className="text-sm text-slate-300">
              Profile name
              <input aria-label="Profile name" className={inputClass} value={profileName} onChange={(e) => setProfileName(e.target.value)} placeholder="phone" />
            </label>
            <label className="text-sm text-slate-300">
              Tunnel mode
              <select aria-label="Tunnel mode" className={inputClass} value={mode} onChange={(e) => setMode(e.target.value as 'split' | 'full')}>
                <option value="full">Full tunnel</option>
                <option value="split">Split tunnel</option>
              </select>
            </label>
            <label className="text-sm text-slate-300">
              MTU (optional)
              <input aria-label="Profile MTU" type="number" className={inputClass} value={mtu} onChange={(e) => setMtu(e.target.value)} placeholder="1420" />
            </label>
            {mode === 'split' && (
              <label className="text-sm text-slate-300">
                Split networks (comma separated CIDRs)
                <input aria-label="Split networks" className={inputClass} value={splitNetworks} onChange={(e) => setSplitNetworks(e.target.value)} placeholder="192.168.7.0/24" />
              </label>
            )}
            <label className="text-sm text-slate-300">
              Exclusions (optional, full tunnel only)
              <input aria-label="Exclusions" className={inputClass} value={exclusions} onChange={(e) => setExclusions(e.target.value)} placeholder="192.168.30.0/24" />
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-300">
              <input type="checkbox" checked={behindNat} onChange={(e) => setBehindNat(e.target.checked)} />
              Behind NAT (persistent keepalive 25)
            </label>
            <div className="sm:col-span-2">
              <button type="submit" disabled={!profileInterface || !profileName.trim() || profileMut.isPending}
                className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
                {profileMut.isPending ? 'Creating…' : 'Create client profile'}
              </button>
            </div>
          </form>
          {clientConfig && (
            <div className="mt-4 space-y-3">
              <p className="text-sm font-medium text-slate-200">Client config (shown once)</p>
              <pre className="overflow-x-auto rounded-md border border-slate-800 bg-slate-950 p-3 text-xs text-slate-200">{clientConfig}</pre>
              {qrCodeUrl && (
                <img src={qrCodeUrl} alt="Client config QR code" width={220} height={220} className="rounded-md bg-white p-2" />
              )}
              <div className="flex gap-2">
                <button type="button" className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500" onClick={downloadConfig}>
                  Download client config
                </button>
                <button type="button" className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-300"
                  onClick={() => { void copyConfig(); }}>
                  Copy config
                </button>
              </div>
              <p className="text-xs text-slate-500">Save this file now. Dasher cannot show it again; delete the peer and create a new profile to reissue access.</p>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
