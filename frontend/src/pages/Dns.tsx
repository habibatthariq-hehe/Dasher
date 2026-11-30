import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Card, DiffBlock, Field, PreviewBlock, inputClass } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import type { DnsPreview, DnsRecord } from '../types';

export default function DnsPage() {
  const queryClient = useQueryClient();
  const [zone, setZone] = useState('');
  const [name, setName] = useState('www');
  const [recordType, setRecordType] = useState('A');
  const [value, setValue] = useState('');
  const [action, setAction] = useState<'add' | 'update'>('add');
  const [network, setNetwork] = useState('10.20.0.0/24');
  const [preview, setPreview] = useState<DnsPreview | null>(null);
  const [showFull, setShowFull] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<{ type: 'zone'; zone: string } | { type: 'record'; zone: string; record: DnsRecord } | null>(null);
  const [deleteToken, setDeleteToken] = useState('');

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

  const previewMutation = useMutation({
    mutationFn: () => api.dnsPreviewRecord(zone, { name, record_type: recordType, value, action }),
    onSuccess: (result) => {
      setPreview(result);
      setShowFull(false);
    },
  });

  const applyMutation = useMutation({
    mutationFn: () => api.dnsApply(zone, preview!.candidate_id),
    onSuccess: () => {
      setPreview(null);
      setShowFull(false);
      setValue('');
      queryClient.invalidateQueries({ queryKey: ['dns-zone', zone] });
      queryClient.invalidateQueries({ queryKey: ['operations'] });
    },
  });

  const tokenQuery = useQuery({
    queryKey: ['adoption-token', deleteTarget],
    queryFn: () => {
      if (deleteTarget?.type === 'zone') return api.dnsZoneAdoptionToken(deleteTarget.zone);
      const target = deleteTarget! as { type: 'record'; zone: string; record: DnsRecord };
      return api.dnsRecordAdoptionToken(target.zone, target.record.name, target.record.type);
    },
    enabled: Boolean(deleteTarget),
    retry: false,
  });

  const deleteMutation = useMutation({
    mutationFn: (target: NonNullable<typeof deleteTarget>) => {
      if (target.type === 'zone') return api.dnsDeleteZone(target.zone, deleteToken);
      return api.dnsDeleteRecord(target.zone, target.record.name, target.record.type, deleteToken);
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

  if (status.isPending || zones.isPending) return <Loading label="Loading DNS information…" />;
  if (status.error instanceof Error) return <ErrorState message={status.error.message} />;

  const availableZones = zones.data?.zones ?? [];
  const activeZone = zone || availableZones[0]?.name || '';

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">DNS management</h1>
        <p className="mt-1 text-sm text-slate-400">
          BIND9 {status.data?.version} · {status.data?.active ? 'service active' : 'service inactive'} ·
          zone validation {status.data?.checkzone_available ? 'available' : 'unavailable'}
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Zones" subtitle="Declared in named.conf or discovered on disk">
          <ul className="space-y-1 text-sm">
            {availableZones.map((item) => (
              <li key={item.name} className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => { setZone(item.name); setPreview(null); setShowFull(false); }}
                  className={`flex-1 rounded-md px-3 py-2 text-left ${activeZone === item.name ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'}`}
                >
                  {item.name}{!item.declared_in_named_conf && <span className="ml-2 text-xs opacity-70">(file only)</span>}
                </button>
                <button
                  type="button"
                  title="Delete zone"
                  onClick={() => { setDeleteTarget({ type: 'zone', zone: item.name }); setDeleteToken(''); }}
                  className="rounded-md border border-rose-800 px-2 py-1.5 text-xs text-rose-400 hover:bg-rose-950/40"
                >
                  Delete
                </button>
              </li>
            ))}
            {availableZones.length === 0 && <li className="text-slate-500">No zones found.</li>}
          </ul>
        </Card>

        <Card title="Add / update record" subtitle={activeZone || 'Select a zone first'}>
          <div className="space-y-4">
            <Field label="Record name">
              <input className={inputClass} value={name} onChange={(event) => setName(event.target.value)} placeholder="www or @" />
            </Field>
            <Field label="Type">
              <select className={inputClass} value={recordType} onChange={(event) => setRecordType(event.target.value)}>
                {['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'NS', 'PTR'].map((type) => (
                  <option key={type}>{type}</option>
                ))}
              </select>
            </Field>
            <Field label="Action">
              <select className={inputClass} value={action} onChange={(event) => setAction(event.target.value as 'add' | 'update')}>
                <option value="add">Add</option>
                <option value="update">Update</option>
              </select>
            </Field>
            <Field label="Value">
              <input
                className={inputClass}
                value={value}
                onChange={(event) => setValue(event.target.value)}
                placeholder={recordType === 'A' ? '192.0.2.10' : recordType === 'MX' ? '10 mail.example.com.' : 'value'}
              />
            </Field>
            <button
              type="button"
              disabled={!activeZone || previewMutation.isPending}
              onClick={() => previewMutation.mutate()}
              className="w-full rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
            >
              {previewMutation.isPending ? 'Generating…' : 'Preview change'}
            </button>
            {previewMutation.error instanceof Error && <Banner tone="error">{previewMutation.error.message}</Banner>}
          </div>
        </Card>

        <Card title="Reverse zone helper" subtitle="Derive an in-addr.arpa name from a network">
          <Field label="Network (CIDR)">
            <input className={inputClass} value={network} onChange={(event) => setNetwork(event.target.value)} />
          </Field>
          {reverse.data && <p className="mt-3 rounded-lg bg-slate-950 p-3 font-mono text-sm text-emerald-300">{reverse.data.reverse_zone}</p>}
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
                    <td className="py-2 text-slate-400">{record.value}</td>
                    <td className="py-2 text-right">
                      <button
                        type="button"
                        title="Delete record"
                        onClick={() => { setDeleteTarget({ type: 'record', zone: activeZone, record }); setDeleteToken(''); }}
                        className="rounded border border-rose-800 px-2 py-0.5 text-xs text-rose-400 hover:bg-rose-950/40"
                      >
                        Delete
                      </button>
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
        <Card title="Zone preview" subtitle="Serial is incremented automatically on apply">
          <div className="space-y-4">
            {!preview.validation.valid && <Banner tone="error">{preview.validation.message}</Banner>}
            {preview.diff && !showFull ? <DiffBlock diff={preview.diff} /> : <PreviewBlock content={preview.preview} />}
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                disabled={applyMutation.isPending || !preview.validation.valid}
                onClick={() => applyMutation.mutate()}
                className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-60"
              >
                {applyMutation.isPending ? 'Applying…' : 'Apply zone'}
              </button>
              <button type="button" onClick={() => setPreview(null)} className="rounded-md border border-slate-700 px-4 py-2 text-sm text-slate-300">Cancel</button>
              {preview.diff && (
                <button type="button" onClick={() => setShowFull((value) => !value)} className="rounded-md px-4 py-2 text-sm text-indigo-300 hover:text-indigo-200">
                  {showFull ? 'Show changes only' : 'Show full candidate'}
                </button>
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
                Adoption token: <code className="rounded bg-slate-950 px-2 py-1 font-mono text-emerald-300">{tokenQuery.data.token}</code>
              </p>
            )}
            <Field label="Enter the adoption token to confirm">
              <input className={inputClass} value={deleteToken} onChange={(event) => setDeleteToken(event.target.value)} placeholder="token" />
            </Field>
            <div className="flex gap-3">
              <button
                type="button"
                disabled={deleteMutation.isPending || !deleteToken}
                onClick={() => deleteMutation.mutate(deleteTarget!)}
                className="rounded-md bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-500 disabled:opacity-60"
              >
                {deleteMutation.isPending ? 'Deleting…' : 'Delete'}
              </button>
              <button type="button" onClick={() => { setDeleteTarget(null); setDeleteToken(''); }} className="rounded-md border border-slate-700 px-4 py-2 text-sm text-slate-300">
                Cancel
              </button>
            </div>
            {deleteMutation.error instanceof Error && <Banner tone="error">{deleteMutation.error.message}</Banner>}
            {deleteMutation.isSuccess && <Banner tone="success">Deletion completed and recorded in operations.</Banner>}
          </div>
        </Card>
      )}
    </div>
  );
}
