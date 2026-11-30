import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Card, DiffBlock, Field, PreviewBlock, inputClass } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import type { DhcpPreview, SubnetCalculation } from '../types';

type Family = 4 | 6;

export default function DhcpPage() {
  const queryClient = useQueryClient();
  const DEFAULT_SUBNET: Record<Family, string> = { 4: '192.168.50.0/24', 6: '2001:db8:50::/64' };
  const [family, setFamily] = useState<Family>(4);
  const [subnet, setSubnet] = useState(DEFAULT_SUBNET[4]);
  const [pool, setPool] = useState('');
  const [routers, setRouters] = useState('');
  const [preview, setPreview] = useState<DhcpPreview | null>(null);
  const [showFull, setShowFull] = useState(false);

  const status = useQuery({ queryKey: ['dhcp-status'], queryFn: api.dhcpStatus });
  const subnets = useQuery({ queryKey: ['dhcp-subnets', family], queryFn: () => api.dhcpSubnets(family) });
  const isc = useQuery({ queryKey: ['isc-status', family], queryFn: () => api.iscStatus(family) });
  const conflicts = useQuery({ queryKey: ['dhcp-conflicts'], queryFn: api.dhcpConflicts });
  const leases = useQuery({ queryKey: ['dhcp-leases', family], queryFn: () => api.dhcpLeases(family) });
  const iscSubnets = useQuery({ queryKey: ['isc-subnets', family], queryFn: () => api.iscSubnets(family) });

  const calculation = useQuery({
    queryKey: ['dhcp-calc', subnet],
    queryFn: () => api.dhcpCalculate(subnet),
    enabled: subnet.trim().length > 0,
    retry: false,
  });

  const previewMutation = useMutation({
    mutationFn: () =>
      api.dhcpPreview({
        subnet,
        family,
        pool: pool.trim() || undefined,
        routers: routers.trim() ? routers.split(',').map((value) => value.trim()) : undefined,
      }),
    onSuccess: (result) => {
      setPreview(result);
      setShowFull(false);
    },
  });

  const applyMutation = useMutation({
    mutationFn: () => api.dhcpApply({ subnet, family, candidate_id: preview!.candidate_id }),
    onSuccess: () => {
      setPreview(null);
      setPool('');
      queryClient.invalidateQueries({ queryKey: ['dhcp-subnets'] });
      queryClient.invalidateQueries({ queryKey: ['operations'] });
      queryClient.invalidateQueries({ queryKey: ['dhcp-conflicts'] });
    },
  });

  const changeFamily = (next: Family) => {
    setFamily(next);
    setSubnet(DEFAULT_SUBNET[next]);
    setPreview(null);
    setShowFull(false);
  };

  if (status.isPending || subnets.isPending) return <Loading label="Loading DHCP information…" />;
  if (status.error instanceof Error) return <ErrorState message={status.error.message} />;

  const calc: SubnetCalculation | undefined = calculation.data;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-white">DHCP management</h1>
          <p className="mt-1 text-sm text-slate-400">Kea primary backend · ISC DHCP legacy compatibility</p>
        </div>
        <div className="flex rounded-lg border border-slate-700 p-1">
          {([4, 6] as Family[]).map((value) => (
            <button
              key={value}
              type="button"
              onClick={() => changeFamily(value)}
              className={`rounded-md px-4 py-1.5 text-sm ${family === value ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}
            >
              DHCPv{value}
            </button>
          ))}
        </div>
      </header>

      {conflicts.data && !conflicts.data.safe && (
        <Banner tone="error">
          Conflicting DHCP services detected: {conflicts.data.conflicts.map((item) => `v${item.family}: ${item.services.join(' + ')}`).join('; ')}
        </Banner>
      )}
      {isc.data?.end_of_life && (
        <Banner tone="warn">
          ISC DHCP is end-of-life ({isc.data.read_only ? 'read-only' : 'legacy editing'}). {isc.data.warning}
        </Banner>
      )}
      {status.data && !status.data[`v${family}`].installed && (
        <Banner tone="info">Kea DHCPv{family} is not installed on this host. You can still stage configuration previews.</Banner>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Add subnet" subtitle="Network is calculated automatically from the CIDR value">
          <div className="space-y-4">
            <Field label="Subnet (CIDR)">
              <input className={inputClass} value={subnet} onChange={(event) => setSubnet(event.target.value)} />
            </Field>
            {calculation.error instanceof Error && <Banner tone="error">{calculation.error.message}</Banner>}
            {calc && (
              <dl className="grid grid-cols-2 gap-2 rounded-lg bg-slate-950 p-3 text-xs">
                <dt className="text-slate-500">Network</dt><dd className="text-slate-200">{calc.network}</dd>
                <dt className="text-slate-500">Netmask</dt><dd className="text-slate-200">{calc.netmask ?? '—'}</dd>
                <dt className="text-slate-500">Usable</dt><dd className="text-slate-200">{calc.usable_addresses.toLocaleString()}</dd>
                <dt className="text-slate-500">Gateway</dt><dd className="text-slate-200">{calc.gateway_suggestion ?? '—'}</dd>
              </dl>
            )}
            <Field label={`Address pool (optional; suggested: ${calc?.suggested_pool ?? '—'})`}>
              <input className={inputClass} placeholder={calc?.suggested_pool ?? ''} value={pool} onChange={(event) => setPool(event.target.value)} />
            </Field>
            <Field label={family === 4 ? 'Routers (comma separated)' : 'DNS servers (comma separated)'}>
              <input className={inputClass} value={routers} onChange={(event) => setRouters(event.target.value)} />
            </Field>
            <button
              type="button"
              disabled={previewMutation.isPending}
              onClick={() => previewMutation.mutate()}
              className="w-full rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
            >
              {previewMutation.isPending ? 'Generating…' : 'Preview change'}
            </button>
            {previewMutation.error instanceof Error && <Banner tone="error">{previewMutation.error.message}</Banner>}
          </div>
        </Card>

        <Card title="Managed subnets" subtitle={`Kea DHCPv${family}`}>
          {subnets.data?.subnets.length ? (
            <ul className="space-y-2 text-sm">
              {subnets.data.subnets.map((item) => (
                <li key={item.subnet} className="rounded-lg bg-slate-950 p-3">
                  <div className="font-medium text-slate-200">{item.subnet}</div>
                  <div className="text-xs text-slate-500">{item.pools?.map((p) => p.pool).join(', ') || 'no pool'}</div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">No subnets configured.</p>
          )}
        </Card>

        <Card title="Legacy ISC view" subtitle={`${isc.data?.config_path ?? ''}`}>
          {isc.data?.read_only ? (
            <p className="text-sm text-amber-300">DHCPv6 ISC configuration is read-only in this release.</p>
          ) : (
            <p className="text-sm text-slate-400">limited editing supported</p>
          )}
          <ul className="mt-3 space-y-1 text-xs text-slate-400">
            {iscSubnets.data?.subnets.map((item) => (
              <li key={item.subnet}>{item.subnet}</li>
            ))}
            {iscSubnets.data?.subnets.length === 0 && <li>No ISC subnets parsed.</li>}
          </ul>
        </Card>
      </div>

      {preview && (
        <Card title="Configuration preview" subtitle="Review the generated candidate before applying">
          <div className="space-y-4">
            {!preview.validation.valid && <Banner tone="error">{preview.validation.message}</Banner>}
            {preview.diff && !showFull ? <DiffBlock diff={preview.diff} /> : <PreviewBlock content={preview.preview} />}
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => applyMutation.mutate()}
                disabled={applyMutation.isPending || !preview.validation.valid}
                className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-60"
              >
                {applyMutation.isPending ? 'Applying…' : 'Apply configuration'}
              </button>
              <button type="button" onClick={() => setPreview(null)} className="rounded-md border border-slate-700 px-4 py-2 text-sm text-slate-300">
                Cancel
              </button>
              {preview.diff && (
                <button type="button" onClick={() => setShowFull((value) => !value)} className="rounded-md px-4 py-2 text-sm text-indigo-300 hover:text-indigo-200">
                  {showFull ? 'Show changes only' : 'Show full candidate'}
                </button>
              )}
            </div>
            {applyMutation.error instanceof Error && <Banner tone="error">{applyMutation.error.message}</Banner>}
            {applyMutation.isSuccess && <Banner tone="success">Configuration applied and recorded in operations.</Banner>}
          </div>
        </Card>
      )}

      <Card title={`Leases (DHCPv${family})`}>
        {leases.data?.leases.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500"><tr><th className="pb-2">Address</th><th className="pb-2">Hardware</th></tr></thead>
              <tbody>
                {leases.data.leases.slice(0, 100).map((lease) => (
                  <tr key={lease.address} className="border-t border-slate-800"><td className="py-2 text-slate-200">{lease.address}</td><td className="py-2 text-slate-400">{lease.hwaddr ?? '—'}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-slate-500">No leases found (or lease file not present).</p>
        )}
      </Card>
    </div>
  );
}
