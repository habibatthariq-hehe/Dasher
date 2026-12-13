import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Card, DiffBlock, Field, PreviewBlock, inputClass, Button, IconButton } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import type { DnsPreview, DnsRecord } from '../types';

export default function DnsPage() {
  const queryClient = useQueryClient();
  const [zone, setZone] = useState('');
  const [name, setName] = useState('www');
  const [recordType, setRecordType] = useState('A');
  const [value, setValue] = useState('');
  const [ttl, setTtl] = useState('3600');
  const [oldValue, setOldValue] = useState('');
  const [action, setAction] = useState<'add' | 'update'>('add');
  const [network, setNetwork] = useState('10.20.0.0/24');
  const [preview, setPreview] = useState<DnsPreview | null>(null);
  const [showFull, setShowFull] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<{ type: 'zone'; zone: string } | { type: 'record'; zone: string; record: DnsRecord } | null>(null);
  const [deleteToken, setDeleteToken] = useState('');
  const [newZone, setNewZone] = useState('');
  const [pendingZone, setPendingZone] = useState<{ zone: string; candidate_id: string } | null>(null);

  const status = useQuery({ queryKey: ['dns-status'], queryFn: api.dnsStatus });
  const zones = useQuery({ queryKey: ['dns-zones'], queryFn: api.dnsZones });
  const zoneData = useQuery({
    queryKey: ['dns-zone', zone],
    queryFn: () => api.dnsZone(zone),
    enabled: Boolean(zone),
    retry: false,
  });
  const reverse = useQuery({
    queryKey: ['dns-reverse', network],
    queryFn: () => api.dnsCalculate(network),
    enabled: network.trim().length > 0,
    retry: false,
  });
  const activeZone = zone || zones.data?.zones?.[0]?.name || '';
  const typedName = name.trim().replace(/\.$/, '');
  const relativeTypedName =
    activeZone && typedName.toLowerCase() === activeZone.toLowerCase()
      ? '@'
      : activeZone && typedName.toLowerCase().endsWith(`.${activeZone.toLowerCase()}`)
        ? typedName.slice(0, -(activeZone.length + 1))
        : typedName;
  const matchingRecords = (zoneData.data?.records ?? []).filter(
    (record) => record.name.toLowerCase() === relativeTypedName.toLowerCase() && record.type === recordType,
  );

  const previewMutation = useMutation({
    mutationFn: () =>
      api.dnsPreviewRecord(activeZone, {
        name,
        record_type: recordType,
        value,
        action,
        ttl: Number(ttl) || 3600,
        ...(action === 'update' && oldValue ? { old_value: oldValue } : {}),
      }),
    onSuccess: (result) => {
      setPreview(result);
      setShowFull(false);
    },
  });

  const applyMutation = useMutation({
    mutationFn: () => {
      if (!preview) throw new Error('No preview to apply');
      return api.dnsApply(activeZone, preview.candidate_id);
    },
    onSuccess: () => {
      setPreview(null);
      setShowFull(false);
      setValue('');
      queryClient.invalidateQueries({ queryKey: ['dns-zone', activeZone] });
      queryClient.invalidateQueries({ queryKey: ['operations'] });
    },
  });

  const tokenQuery = useQuery({
    queryKey: ['adoption-token', deleteTarget],
    queryFn: () => {
      if (!deleteTarget) throw new Error('No delete target');
      if (deleteTarget.type === 'zone') return api.dnsZoneAdoptionToken(deleteTarget.zone);
      return api.dnsRecordAdoptionToken(deleteTarget.zone, deleteTarget.record.name, deleteTarget.record.type);
    },
    enabled: Boolean(deleteTarget),
    retry: false,
  });

  const deleteMutation = useMutation({
    mutationFn: (target: NonNullable<typeof deleteTarget>) => {
      if (target.type === 'zone') return api.dnsDeleteZone(target.zone, deleteToken);
      return api.dnsDeleteRecord(target.zone, target.record.name, target.record.type, deleteToken, target.record.value);
    },
    onSuccess: (_data, target) => {
      setDeleteTarget(null);
      setDeleteToken('');
      if (target.type === 'zone') { setZone(''); }
      queryClient.invalidateQueries({ queryKey: ['dns-zones'] });
      queryClient.invalidateQueries({ queryKey: ['dns-zone'] });
      queryClient.invalidateQueries({ queryKey: ['operations'] });
    },
  });

  const createZoneMutation = useMutation({
    mutationFn: (zoneName: string) => api.dnsCreateZone(zoneName),
    onSuccess: (result) => {
      setPendingZone({ zone: result.zone, candidate_id: result.candidate_id });
      setNewZone('');
      queryClient.invalidateQueries({ queryKey: ['operations'] });
    },
  });

  const confirmZoneMutation = useMutation({
    mutationFn: (pending: { zone: string; candidate_id: string }) => api.dnsApply(pending.zone, pending.candidate_id),
    onSuccess: (_data, pending) => {
      setPendingZone(null);
      setZone(pending.zone);
      queryClient.invalidateQueries({ queryKey: ['dns-zones'] });
      queryClient.invalidateQueries({ queryKey: ['dns-zone'] });
      queryClient.invalidateQueries({ queryKey: ['operations'] });
    },
  });

  if (status.isPending || zones.isPending) return <Loading label="Loading DNS information…" />;
  if (status.error instanceof Error) return <ErrorState message={status.error.message} />;

  const availableZones = zones.data?.zones ?? [];
  const trimmedZone = newZone.trim();
  const zoneExists = availableZones.some((item) => item.name.toLowerCase() === trimmedZone.toLowerCase());
  const zoneError = trimmedZone && !/^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/i.test(trimmedZone)
    ? 'Enter a forward zone name like example.com (labels: letters, digits, hyphens).'
    : zoneExists
      ? 'This zone already exists.'
      : null;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">DNS management</h1>
        <p className="mt-1 text-sm text-slate-400">
          BIND9 {status.data?.version} · {status.data?.active ? 'service active' : 'service inactive'} ·
          zone validation {status.data?.checkzone_available ? 'available' : 'unavailable'}
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-4">
        <Card title="Zones" subtitle="Declared in named.conf or discovered on disk">
          <ul className="space-y-1 text-sm">
            {availableZones.map((item) => (
              <li key={item.name} className="flex items-center gap-1">
                <Button
                  variant={activeZone === item.name ? 'primary' : 'ghost'}
                  onClick={() => { setZone(item.name); setPreview(null); setShowFull(false); }}
                  className="w-full text-left px-3 py-2 text-sm"
                >
                  {item.name}{!item.declared_in_named_conf && <span className="ml-2 text-xs opacity-70">(file only)</span>}
                </Button>
                <IconButton
                  icon={<span className="text-rose-400">×</span>}
                  label="Delete zone"
                  onClick={() => { setDeleteTarget({ type: 'zone', zone: item.name }); setDeleteToken(''); }}
                  className="text-rose-400 hover:bg-rose-950/40"
                />
              </li>
            ))}
            {availableZones.length === 0 && (
              <li className="text-sm text-slate-500">
                No zones found. Create one with the form on the right.
              </li>
            )}
          </ul>
        </Card>

        <Card title="Create zone" subtitle="Forward zone with an ns1 NS record">
          {pendingZone ? (
            <div className="space-y-4 text-sm">
              <Banner tone="info">
                A preview for <span className="font-mono">{pendingZone.zone}</span> was generated and staged. Apply it to
                write the zone file and reload BIND9.
              </Banner>
              <div className="flex flex-wrap gap-3">
                <Button
                  variant="primary"
                  disabled={confirmZoneMutation.isPending}
                  onClick={() => confirmZoneMutation.mutate(pendingZone)}
                >
                  {confirmZoneMutation.isPending ? 'Applying…' : 'Apply zone'}
                </Button>
                <Button variant="ghost" onClick={() => setPendingZone(null)} disabled={confirmZoneMutation.isPending}>
                  Discard
                </Button>
              </div>
              {confirmZoneMutation.error instanceof Error && <Banner tone="error">{confirmZoneMutation.error.message}</Banner>}
            </div>
          ) : (
            <div className="space-y-4">
              <Field label="Zone name">
                <input
                  className={inputClass}
                  value={newZone}
                  onChange={(event) => setNewZone(event.target.value)}
                  placeholder="example.com"
                />
              </Field>
              {zoneError && <p className="text-xs text-amber-300">{zoneError}</p>}
              <Button
                variant="primary"
                className="w-full"
                disabled={!trimmedZone || Boolean(zoneError) || createZoneMutation.isPending}
                onClick={() => createZoneMutation.mutate(trimmedZone)}
              >
                {createZoneMutation.isPending ? 'Generating preview…' : 'Preview new zone'}
              </Button>
              {createZoneMutation.error instanceof Error && <Banner tone="error">{createZoneMutation.error.message}</Banner>}
            </div>
          )}
        </Card>

        <Card title="Add / update record" subtitle={activeZone || 'Select a zone first'}>
          <div className="space-y-4">
            <Field label="Record name">
              <input
                className={inputClass}
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                  setOldValue('');
                }}
                placeholder="www or @"
              />
            </Field>
            <Field label="Type">
              <select
                className={inputClass}
                value={recordType}
                onChange={(event) => {
                  setRecordType(event.target.value);
                  setOldValue('');
                }}
              >
                {['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'NS', 'PTR'].map((type) => (
                  <option key={type}>{type}</option>
                ))}
              </select>
            </Field>
            <Field label="Action">
              <select
                className={inputClass}
                value={action}
                onChange={(event) => {
                  setAction(event.target.value as 'add' | 'update');
                  setOldValue('');
                }}
              >
                <option value="add">Add</option>
                <option value="update">Update</option>
              </select>
            </Field>
            {action === 'update' && matchingRecords.length > 1 && (
              <Field label="Current record to update">
                <select className={inputClass} value={oldValue} onChange={(event) => setOldValue(event.target.value)}>
                  <option value="">Select a current value</option>
                  {matchingRecords.map((record) => (
                    <option key={record.value} value={record.value}>
                      {record.value}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            <Field label="Value">
              <input
                className={inputClass}
                value={value}
                onChange={(event) => setValue(event.target.value)}
                placeholder={recordType === 'A' ? '192.0.2.10' : recordType === 'MX' ? '10 mail.example.com.' : 'value'}
              />
            </Field>
            <Field label="TTL (seconds)">
              <input className={inputClass} type="number" min="0" step="1" value={ttl} onChange={(event) => setTtl(event.target.value)} />
            </Field>
            <Button
              variant="primary"
              disabled={!activeZone || previewMutation.isPending}
              onClick={() => previewMutation.mutate()}
              className="w-full"
            >
              {previewMutation.isPending ? 'Generating…' : 'Preview change'}
            </Button>
            {previewMutation.error instanceof Error && <Banner tone="error">{previewMutation.error.message}</Banner>}
          </div>
        </Card>

        <Card title="Reverse zone helper" subtitle="Derive an in-addr.arpa name from a network">
          <Field label="Network (CIDR)">
            <input className={inputClass} value={network} onChange={(event) => setNetwork(event.target.value)} />
          </Field>
          {reverse.data && <p className="mt-3 rounded-md bg-slate-950 p-3 font-mono text-sm text-emerald-300">{reverse.data.reverse_zone}</p>}
          {reverse.error instanceof Error && <div className="mt-3"><Banner tone="error">{reverse.error.message}</Banner></div>}
        </Card>
      </div>

      <Card title={activeZone ? `Records in ${activeZone}` : 'Records'}>
        {zoneData.isPending && activeZone ? <Loading label="Loading records…" /> : null}
        {zoneData.data?.records.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr><th className="pb-2">Name</th><th className="pb-2">Type</th><th className="pb-2">TTL</th><th className="pb-2">Value</th><th className="pb-2" /></tr>
              </thead>
              <tbody>
                {zoneData.data.records.map((record, index) => (
                  <tr key={`${record.name}-${record.type}-${index}`} className="border-t border-slate-800">
                    <td className="py-2 pr-4 text-slate-200">{record.name}</td>
                    <td className="py-2 pr-4 text-slate-400">{record.type}</td>
                    <td className="py-2 pr-4 text-slate-400">{record.ttl}</td>
                    <td className="py-2 text-slate-400 font-mono">{record.value}</td>
                    <td className="py-2 text-right">
                      <IconButton
                        icon={<span className="text-rose-400">×</span>}
                        label="Delete record"
                        onClick={() => { setDeleteTarget({ type: 'record', zone: activeZone, record }); setDeleteToken(''); }}
                        className="text-rose-400 hover:bg-rose-950/40"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-slate-500">No records found in this zone.</p>
        )}
        {zoneData.data?.serial != null && <p className="mt-3 text-xs text-slate-500">Current serial: {zoneData.data.serial}</p>}
      </Card>

      {preview && (
        <Card title="Zone preview" subtitle="Serial is incremented automatically">
          <div className="space-y-4">
            {!preview.validation.valid && <Banner tone="error">{preview.validation.message}</Banner>}
            {preview.diff && !showFull ? <DiffBlock diff={preview.diff} /> : <PreviewBlock content={preview.preview} />}
            <div className="flex flex-wrap gap-3">
              <Button
                variant="primary"
                disabled={applyMutation.isPending || !preview.validation.valid}
                onClick={() => applyMutation.mutate()}
              >
                {applyMutation.isPending ? 'Applying…' : 'Apply zone'}
              </Button>
              <Button variant="ghost" onClick={() => setPreview(null)}>
                Cancel
              </Button>
              {preview.diff && (
                <Button variant="ghost" onClick={() => setShowFull((value) => !value)} className="text-indigo-300 hover:text-indigo-200">
                  {showFull ? 'Show changes only' : 'Show full candidate'}
                </Button>
              )}
            </div>
            {applyMutation.error instanceof Error && <Banner tone="error">{applyMutation.error.message}</Banner>}
            {applyMutation.isSuccess && <Banner tone="success">Zone applied successfully.</Banner>}
          </div>
        </Card>
      )}

      {deleteTarget && (
        <Card title="Confirm destructive change" subtitle="Explicit adoption token required">
          <div className="space-y-4 text-sm">
            <Banner tone="warn">
              You are about to delete {deleteTarget.type === 'zone' ? `the zone ${deleteTarget.zone}` : `record ${deleteTarget.record.name} ${deleteTarget.record.type} in ${deleteTarget.zone}`}.
              This creates a backup before removing the configuration.
            </Banner>
            {tokenQuery.isPending && <Loading label="Fetching confirmation token…" />}
            {tokenQuery.data && (
              <p className="text-xs text-slate-400">
                Adoption token: <code className="rounded-md bg-slate-950 px-2 py-1 font-mono text-emerald-300">{tokenQuery.data.token}</code>
              </p>
            )}
            <Field label="Enter the adoption token to confirm">
              <input className={inputClass} value={deleteToken} onChange={(event) => setDeleteToken(event.target.value)} placeholder="token" />
            </Field>
            <div className="flex gap-3">
              <Button
                variant="danger"
                disabled={deleteMutation.isPending || !deleteToken}
                onClick={() => deleteMutation.mutate(deleteTarget!)}
              >
                {deleteMutation.isPending ? 'Deleting…' : 'Delete'}
              </Button>
              <Button variant="ghost" onClick={() => { setDeleteTarget(null); setDeleteToken(''); }}>
                Cancel
              </Button>
            </div>
            {deleteMutation.error instanceof Error && <Banner tone="error">{deleteMutation.error.message}</Banner>}
            {deleteMutation.isSuccess && <Banner tone="success">Deletion completed and recorded in operations.</Banner>}
          </div>
        </Card>
      )}
    </div>
  );
}