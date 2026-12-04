import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Card, DiffBlock, Field, PreviewBlock, inputClass, Button } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { useAuth } from '../hooks/useAuth';
import { api } from '../services/api';
import type { DhcpApplyResult, DhcpPreview, IscPreview, SubnetCalculation } from '../types';

type Family = 4 | 6;

export default function DhcpPage() {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const canWrite = user?.role === 'Administrator' || user?.role === 'Operator';
  const canAdmin = user?.role === 'Administrator';
  const DEFAULT_SUBNET: Record<Family, string> = { 4: '192.168.50.0/24', 6: '2001:db8:50::/64' };

  const [family, setFamily] = useState<Family>(4);
  const [subnet, setSubnet] = useState(DEFAULT_SUBNET[4]);
  const [pool, setPool] = useState('');
  const [routers, setRouters] = useState('');
  const [dnsServers, setDnsServers] = useState('');
  const [domainName, setDomainName] = useState('');
  const [prefix, setPrefix] = useState('');
  const [prefixLen, setPrefixLen] = useState('');
  const [delegatedLen, setDelegatedLen] = useState('');
  const [preview, setPreview] = useState<DhcpPreview | null>(null);
  const [showFull, setShowFull] = useState(false);
  const [dryRun, setDryRun] = useState(false);
  const [applyResult, setApplyResult] = useState<DhcpApplyResult | null>(null);

  const [editing, setEditing] = useState<string | null>(null);
  const [editValue, setEditValue] = useState('');
  const [deleting, setDeleting] = useState<string | null>(null);

  const [reservationSubnet, setReservationSubnet] = useState('');
  const [reservationIp, setReservationIp] = useState('');
  const [reservationValue, setReservationValue] = useState('');

  const [leaseLimit, setLeaseLimit] = useState(50);
  const [leaseOffset, setLeaseOffset] = useState(0);

  const [iscSubnetInput, setIscSubnetInput] = useState('10.90.0.0/24');
  const [iscPool, setIscPool] = useState('');
  const [iscRouters, setIscRouters] = useState('');
  const [iscPreviewResult, setIscPreviewResult] = useState<IscPreview | null>(null);
  const [iscShowFull, setIscShowFull] = useState(false);
  const [iscDryRun, setIscDryRun] = useState(false);
  const [iscResult, setIscResult] = useState<DhcpApplyResult | null>(null);

  const status = useQuery({ queryKey: ['dhcp-status'], queryFn: api.dhcpStatus });
  const subnets = useQuery({ queryKey: ['dhcp-subnets', family], queryFn: () => api.dhcpSubnets(family) });
  const isc = useQuery({ queryKey: ['isc-status', family], queryFn: () => api.iscStatus(family) });
  const conflicts = useQuery({ queryKey: ['dhcp-conflicts'], queryFn: api.dhcpConflicts });
  const leases = useQuery({
    queryKey: ['dhcp-leases', family, leaseLimit, leaseOffset],
    queryFn: () => api.dhcpLeases(family, leaseLimit, leaseOffset),
  });
  const iscSubnets = useQuery({ queryKey: ['isc-subnets', family], queryFn: () => api.iscSubnets(family) });
  const reservations = useQuery({ queryKey: ['dhcp-reservations', family], queryFn: () => api.dhcpReservations(family) });

  const calculation = useQuery({
    queryKey: ['dhcp-calc', subnet, family],
    queryFn: () => api.dhcpCalculate(subnet, family),
    enabled: subnet.trim().length > 0,
    retry: false,
  });

  const splitList = (value: string) => (value.trim() ? value.split(',').map((item) => item.trim()) : undefined);
  const refresh = (keys: string[][]) => {
    for (const key of keys) {
      void queryClient.invalidateQueries({ queryKey: key });
    }
  };

  const previewMutation = useMutation({
    mutationFn: () =>
      api.dhcpPreview({
        subnet,
        family,
        pool: pool.trim() || undefined,
        routers: splitList(routers),
        dns_servers: splitList(dnsServers),
        domain_name: domainName.trim() || undefined,
        prefix_delegation:
          family === 6 && prefix.trim()
            ? { prefix: prefix.trim(), prefix_len: prefixLen.trim() || undefined, delegated_len: delegatedLen.trim() || undefined }
            : undefined,
      }),
    onSuccess: (result) => {
      setPreview(result);
      setApplyResult(null);
      setShowFull(false);
    },
  });

  const applyMutation = useMutation({
    mutationFn: () => {
      if (!preview) throw new Error('No preview to apply');
      return api.dhcpApply({ subnet, family, candidate_id: preview.candidate_id, dry_run: dryRun });
    },
    onSuccess: (result) => {
      setApplyResult(result);
      if (!result.dry_run) {
        setPreview(null);
        setPool('');
        refresh([['dhcp-subnets'], ['dhcp-reservations'], ['operations'], ['dhcp-conflicts']]);
      }
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ identifier, value }: { identifier: string; value: string }) =>
      api.dhcpUpdateSubnet(identifier, family, value),
    onSuccess: () => {
      setEditing(null);
      refresh([['dhcp-subnets'], ['operations']]);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (identifier: string) => api.dhcpDeleteSubnet(identifier, family),
    onSuccess: () => {
      setDeleting(null);
      refresh([['dhcp-subnets'], ['operations']]);
    },
  });

  const reservationMutation = useMutation({
    mutationFn: () =>
      api.dhcpAddReservation({
        subnet: reservationSubnet,
        family,
        ip_address: reservationIp,
        ...(family === 4 ? { hw_address: reservationValue } : { duid: reservationValue }),
      }),
    onSuccess: () => {
      setReservationIp('');
      setReservationValue('');
      refresh([['dhcp-reservations'], ['operations']]);
    },
  });

  const iscPreviewMutation = useMutation({
    mutationFn: () =>
      api.iscPreview({ subnet: iscSubnetInput, family: 4, pool: iscPool.trim() || undefined, routers: splitList(iscRouters) }),
    onSuccess: (result) => {
      setIscPreviewResult(result);
      setIscResult(null);
      setIscShowFull(false);
    },
  });

  const iscApplyMutation = useMutation({
    mutationFn: () => {
      if (!iscPreviewResult) throw new Error('No preview to apply');
      return api.iscApply(iscPreviewResult.candidate_id, iscDryRun);
    },
    onSuccess: (result) => {
      setIscResult(result);
      if (!result.dry_run) {
        setIscPreviewResult(null);
        refresh([['isc-subnets'], ['operations']]);
      }
    },
  });

  const changeFamily = (next: Family) => {
    setFamily(next);
    setSubnet(DEFAULT_SUBNET[next]);
    setPool('');
    setRouters('');
    setDnsServers('');
    setDomainName('');
    setPrefix('');
    setPrefixLen('');
    setDelegatedLen('');
    setPreview(null);
    setApplyResult(null);
    setShowFull(false);
    setEditing(null);
    setDeleting(null);
    setReservationSubnet('');
    setLeaseOffset(0);
    setIscPreviewResult(null);
    setIscResult(null);
  };

  if (status.isPending || subnets.isPending) return <Loading label="Loading DHCP information…" />;
  if (status.error instanceof Error) return <ErrorState message={status.error.message} />;

  const calc: SubnetCalculation | undefined = calculation.data;
  const leasePage = leases.data;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-white">DHCP management</h1>
          <p className="mt-1 text-sm text-slate-400">Kea primary backend · ISC DHCP legacy compatibility</p>
        </div>
        <div className="flex rounded-md border border-slate-700 p-1">
          {([4, 6] as Family[]).map((value) => (
            <Button
              key={value}
              variant={family === value ? 'primary' : 'ghost'}
              onClick={() => changeFamily(value)}
              className="px-4 py-1.5 text-sm"
            >
              DHCPv{value}
            </Button>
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
              <dl className="grid grid-cols-2 gap-2 rounded-md bg-slate-950 p-3 text-xs">
                <dt className="text-slate-500">Network</dt><dd className="text-slate-200">{calc.network}</dd>
                <dt className="text-slate-500">Netmask</dt><dd className="text-slate-200">{calc.netmask ?? 'none'}</dd>
                <dt className="text-slate-500">Usable</dt><dd className="text-slate-200">{calc.usable_addresses.toLocaleString()}</dd>
                <dt className="text-slate-500">Gateway</dt><dd className="text-slate-200">{calc.gateway_suggestion ?? 'none'}</dd>
              </dl>
            )}
            <Field label={`Address pool (optional; suggested: ${calc?.suggested_pool ?? 'none'})`}>
              <input className={inputClass} placeholder={calc?.suggested_pool ?? ''} value={pool} onChange={(event) => setPool(event.target.value)} />
            </Field>
            <Field label={family === 4 ? 'Routers (comma separated)' : 'DNS servers (comma separated)'}>
              <input className={inputClass} value={routers} onChange={(event) => setRouters(event.target.value)} />
            </Field>
            <Field label="DNS servers option (comma separated)">
              <input className={inputClass} value={dnsServers} onChange={(event) => setDnsServers(event.target.value)} />
            </Field>
            <Field label="Domain name (optional)">
              <input className={inputClass} value={domainName} onChange={(event) => setDomainName(event.target.value)} />
            </Field>
            {family === 6 && (
              <div className="space-y-3 rounded-md border border-slate-700 p-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Prefix delegation</p>
                <Field label="Delegated prefix">
                  <input className={inputClass} placeholder="2001:db8:10::/48" value={prefix} onChange={(event) => setPrefix(event.target.value)} />
                </Field>
                <div className="grid grid-cols-2 gap-2">
                  <Field label="Prefix length">
                    <input className={inputClass} placeholder="48" value={prefixLen} onChange={(event) => setPrefixLen(event.target.value)} />
                  </Field>
                  <Field label="Delegated length">
                    <input className={inputClass} placeholder="56" value={delegatedLen} onChange={(event) => setDelegatedLen(event.target.value)} />
                  </Field>
                </div>
              </div>
            )}
            {canWrite && (
              <Button variant="primary" disabled={previewMutation.isPending} onClick={() => previewMutation.mutate()} className="w-full">
                {previewMutation.isPending ? 'Generating…' : 'Preview change'}
              </Button>
            )}
            {previewMutation.error instanceof Error && <Banner tone="error">{previewMutation.error.message}</Banner>}
          </div>
        </Card>

        <Card title="Managed subnets" subtitle={`Kea DHCPv${family}`}>
          {subnets.data?.subnets.length ? (
            <ul className="space-y-2 text-sm">
              {subnets.data.subnets.map((item) => (
                <li key={item.subnet} className="rounded-md bg-slate-950 p-3">
                  {editing === item.subnet ? (
                    <div className="space-y-2">
                      <input className={inputClass} value={editValue} onChange={(event) => setEditValue(event.target.value)} />
                      <div className="flex gap-2">
                        <Button
                          variant="primary"
                          disabled={updateMutation.isPending}
                          onClick={() => updateMutation.mutate({ identifier: item.subnet, value: editValue })}
                          className="px-3 py-1 text-xs"
                        >
                          Save
                        </Button>
                        <Button
                          variant="ghost"
                          onClick={() => setEditing(null)}
                          className="px-3 py-1 text-xs text-slate-300"
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : deleting === item.subnet ? (
                    <div className="space-y-2">
                      <p className="text-amber-300">Delete {item.subnet}? A backup is created first.</p>
                      <div className="flex gap-2">
                        <Button
                          variant="danger"
                          disabled={deleteMutation.isPending}
                          onClick={() => deleteMutation.mutate(item.subnet)}
                          className="px-3 py-1 text-xs"
                        >
                          Confirm delete
                        </Button>
                        <Button
                          variant="ghost"
                          onClick={() => setDeleting(null)}
                          className="px-3 py-1 text-xs text-slate-300"
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="font-medium text-slate-200">{item.subnet}</div>
                      <div className="text-xs text-slate-500">{item.pools?.map((p) => p.pool).join(', ') || 'no pool'}</div>
                      {canWrite && (
                        <div className="mt-2 flex gap-2">
                          <Button
                            variant="ghost"
                            onClick={() => { setEditing(item.subnet); setEditValue(item.subnet); }}
                            className="px-3 py-1 text-xs text-slate-300"
                          >
                            Edit
                          </Button>
                          {canAdmin && (
                            <Button
                              variant="danger"
                              onClick={() => setDeleting(item.subnet)}
                              className="px-3 py-1 text-xs text-rose-400 border border-rose-800"
                            >
                              Delete
                            </Button>
                          )}
                        </div>
                      )}
                    </>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">No subnets configured.</p>
          )}
          {updateMutation.error instanceof Error && <Banner tone="error">{updateMutation.error.message}</Banner>}
          {deleteMutation.error instanceof Error && <Banner tone="error">{deleteMutation.error.message}</Banner>}
        </Card>

        <Card title="Legacy ISC view" subtitle={isc.data?.config_path ?? ''}>
          {isc.data?.read_only ? (
            <p className="text-sm text-amber-300">DHCPv6 ISC configuration is read-only in this release.</p>
          ) : (
            <>
              <p className="text-sm text-slate-400">Limited v4 editing supported.</p>
              {canWrite && (
                <div className="mt-3 space-y-3">
                  <Field label="ISC subnet (CIDR)">
                    <input className={inputClass} value={iscSubnetInput} onChange={(event) => setIscSubnetInput(event.target.value)} />
                  </Field>
                  <Field label="Pool (optional)">
                    <input className={inputClass} value={iscPool} onChange={(event) => setIscPool(event.target.value)} />
                  </Field>
                  <Field label="Routers (comma separated)">
                    <input className={inputClass} value={iscRouters} onChange={(event) => setIscRouters(event.target.value)} />
                  </Field>
                  <Button
                    variant="primary"
                    disabled={iscPreviewMutation.isPending}
                    onClick={() => iscPreviewMutation.mutate()}
                    className="w-full"
                  >
                    {iscPreviewMutation.isPending ? 'Generating…' : 'Preview ISC change'}
                  </Button>
                </div>
              )}
              {iscPreviewMutation.error instanceof Error && <Banner tone="error">{iscPreviewMutation.error.message}</Banner>}
            </>
          )}
          <ul className="mt-3 space-y-1 text-xs text-slate-400">
            {iscSubnets.data?.subnets.map((item) => <li key={item.subnet}>{item.subnet}</li>)}
            {iscSubnets.data?.subnets.length === 0 && <li>No ISC subnets parsed.</li>}
          </ul>
        </Card>
      </div>

      {iscPreviewResult && (
        <Card title="ISC configuration preview" subtitle="Legacy ISC v4 candidate">
          <div className="space-y-4">
            <Banner tone="warn">{iscPreviewResult.warning}</Banner>
            {!iscPreviewResult.validation.valid && <Banner tone="error">{iscPreviewResult.validation.message}</Banner>}
            {iscPreviewResult.diff && !iscShowFull ? <DiffBlock diff={iscPreviewResult.diff} /> : <PreviewBlock content={iscPreviewResult.preview} />}
            <div className="flex flex-wrap gap-3">
              {canAdmin && (
                <Button
                  variant="primary"
                  disabled={iscApplyMutation.isPending || !iscPreviewResult.validation.valid}
                  onClick={() => iscApplyMutation.mutate()}
                >
                  {iscApplyMutation.isPending ? 'Applying…' : 'Apply ISC configuration'}
                </Button>
              )}
              <Button variant="ghost" onClick={() => setIscPreviewResult(null)}>
                Cancel
              </Button>
              {iscPreviewResult.diff && (
                <Button variant="ghost" onClick={() => setIscShowFull((value) => !value)} className="text-indigo-300 hover:text-indigo-200">
                  {iscShowFull ? 'Show changes only' : 'Show full candidate'}
                </Button>
              )}
              {canAdmin && (
                <label className="flex items-center gap-2 text-sm text-slate-300">
                  <input type="checkbox" checked={iscDryRun} onChange={(event) => setIscDryRun(event.target.checked)} />
                  Dry run
                </label>
              )}
            </div>
            {iscResult && (
              <Banner tone={iscResult.dry_run ? 'info' : 'success'}>
                {iscResult.dry_run ? 'ISC dry run passed; no files were changed.' : 'ISC configuration applied and recorded in operations.'}
              </Banner>
            )}
            {iscApplyMutation.error instanceof Error && <Banner tone="error">{iscApplyMutation.error.message}</Banner>}
          </div>
        </Card>
      )}

      {preview && (
        <Card title="Configuration preview" subtitle="Review the generated candidate before applying">
          <div className="space-y-4">
            {!preview.validation.valid && <Banner tone="error">{preview.validation.message}</Banner>}
            {preview.diff && !showFull ? <DiffBlock diff={preview.diff} /> : <PreviewBlock content={preview.preview} />}
            <div className="flex flex-wrap items-center gap-3">
              {canAdmin && (
                <Button
                  variant="primary"
                  disabled={applyMutation.isPending || !preview.validation.valid}
                  onClick={() => applyMutation.mutate()}
                >
                  {applyMutation.isPending ? 'Applying…' : 'Apply configuration'}
                </Button>
              )}
              <Button
                variant="ghost"
                onClick={() => { setPreview(null); setApplyResult(null); }}
              >
                Cancel
              </Button>
              {preview.diff && (
                <Button variant="ghost" onClick={() => setShowFull((value) => !value)} className="text-indigo-300 hover:text-indigo-200">
                  {showFull ? 'Show changes only' : 'Show full candidate'}
                </Button>
              )}
              {canAdmin && (
                <label className="flex items-center gap-2 text-sm text-slate-300">
                  <input type="checkbox" checked={dryRun} onChange={(event) => setDryRun(event.target.checked)} />
                  Dry run
                </label>
              )}
            </div>
            {applyResult && (
              <Banner tone={applyResult.dry_run ? 'info' : 'success'}>
                {applyResult.dry_run ? 'Dry run passed; no files were changed.' : 'Configuration applied and recorded in operations.'}
              </Banner>
            )}
            {applyMutation.error instanceof Error && <Banner tone="error">{applyMutation.error.message}</Banner>}
          </div>
        </Card>
      )}

      <Card title="Reservations" subtitle={`Kea DHCPv${family} host reservations`}>
        <div className="space-y-4">
          {canWrite && (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Subnet">
                <input className={inputClass} value={reservationSubnet} onChange={(event) => setReservationSubnet(event.target.value)} />
              </Field>
              <Field label="IP address">
                <input className={inputClass} value={reservationIp} onChange={(event) => setReservationIp(event.target.value)} />
              </Field>
              <Field label={family === 4 ? 'Hardware address' : 'DUID'}>
                <input className={inputClass} value={reservationValue} onChange={(event) => setReservationValue(event.target.value)} />
              </Field>
              <div className="flex items-end">
                <Button variant="primary" disabled={reservationMutation.isPending} onClick={() => reservationMutation.mutate()} className="w-full">
                  Add reservation
                </Button>
              </div>
            </div>
          )}
          {reservations.data?.reservations.length ? (
            <ul className="space-y-1 text-sm">
              {reservations.data.reservations.map((item, index) => (
                <li key={`${item.subnet}-${item['ip-address']}-${index}`} className="rounded-md bg-slate-950 p-2 text-xs text-slate-300">
                  {item.subnet} · {item['ip-address']} · {item['hw-address'] ?? item.duid ?? 'none'}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">No reservations found.</p>
          )}
          {reservationMutation.error instanceof Error && <Banner tone="error">{reservationMutation.error.message}</Banner>}
          {reservationMutation.isSuccess && <Banner tone="success">Reservation added.</Banner>}
        </div>
      </Card>

      <Card title={`Leases (DHCPv${family})`} subtitle={leasePage ? `${leasePage.total} total` : undefined}>
        <div className="space-y-3">
          {leasePage?.leases.length ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase text-slate-500"><tr><th className="pb-2">Address</th><th className="pb-2">Hardware</th></tr></thead>
                <tbody>
                  {leasePage.leases.map((lease) => (
                    <tr key={lease.address} className="border-t border-slate-800"><td className="py-2 text-slate-200 font-mono">{lease.address}</td><td className="py-2 text-slate-400">{lease.hwaddr ?? 'none'}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-slate-500">No leases found (or lease file not present).</p>
          )}
          {leasePage && (
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
              <label className="flex items-center gap-2">
                Rows
                <select
                  className="rounded-md border border-slate-700 bg-slate-900 px-2 py-1"
                  value={leaseLimit}
                  onChange={(event) => { setLeaseLimit(Number(event.target.value)); setLeaseOffset(0); }}
                >
                  {[25, 50, 100].map((value) => <option key={value} value={value}>{value}</option>)}
                </select>
              </label>
              <span>
                {leasePage.total ? `${leasePage.offset + 1}–${Math.min(leasePage.offset + leaseLimit, leasePage.total)} of ${leasePage.total}` : '0 of 0'}
              </span>
              <Button
                variant="ghost"
                disabled={leaseOffset === 0}
                onClick={() => setLeaseOffset((value) => Math.max(0, value - leaseLimit))}
                className="px-3 py-1 opacity-50 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Previous
              </Button>
              <Button
                variant="ghost"
                disabled={leaseOffset + leaseLimit >= leasePage.total}
                onClick={() => setLeaseOffset((value) => value + leaseLimit)}
                className="px-3 py-1 opacity-50 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Next
              </Button>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}