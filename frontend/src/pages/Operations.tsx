import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Card, DiffBlock, StateBadge } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import type { OperationRecord } from '../types';

export default function OperationsPage() {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<OperationRecord | null>(null);
  const operations = useQuery({ queryKey: ['operations'], queryFn: api.operations, refetchInterval: 10000 });

  const detail = useQuery({
    queryKey: ['operation', selected?.operation_id],
    queryFn: () => api.operation(selected!.operation_id),
    enabled: Boolean(selected),
  });

  const rollback = useMutation({
    mutationFn: (backupId: string) => api.rollback(backupId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['operations'] });
      queryClient.invalidateQueries({ queryKey: ['operation'] });
    },
  });

  if (operations.isPending) return <Loading label="Loading operations…" />;
  if (operations.error instanceof Error) return <ErrorState message={operations.error.message} />;

  const records = operations.data?.operations ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Operations & history</h1>
        <p className="mt-1 text-sm text-slate-400">Configuration transactions, their states, and rollback actions.</p>
      </header>

      {rollback.error instanceof Error && <Banner tone="error">{rollback.error.message}</Banner>}
      {rollback.isSuccess && <Banner tone="success">Rollback completed.</Banner>}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Recent operations">
          {records.length ? (
            <ul className="space-y-2">
              {records.map((item) => (
                <li key={item.operation_id}>
                  <button
                    type="button"
                    onClick={() => setSelected(item)}
                    className={`w-full rounded-lg border p-3 text-left ${selected?.operation_id === item.operation_id ? 'border-indigo-500 bg-slate-800' : 'border-slate-800 bg-slate-950'}`}
                  >
                    <div className="flex items-center justify-between gap-3">
                      <span className="font-mono text-xs text-slate-300">{item.config}</span>
                      <StateBadge state={item.state} />
                    </div>
                    <div className="mt-2 text-xs text-slate-500">{item.operation_id} · {new Date(item.created_at).toLocaleString()}</div>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">No operations recorded yet.</p>
          )}
        </Card>

        <Card title="Operation details" subtitle={selected?.operation_id}>
          {!selected ? (
            <p className="text-sm text-slate-500">Select an operation to inspect its history.</p>
          ) : detail.isPending ? (
            <Loading label="Loading details…" />
          ) : detail.data ? (
            <div className="space-y-4 text-sm">
              <div className="flex items-center gap-3">
                <StateBadge state={detail.data.state} />
                <span className="text-slate-400">{detail.data.config}</span>
              </div>
              {detail.data.diff && detail.data.diff.lines.length > 0 && (
                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">Configuration diff</h3>
                  <DiffBlock diff={detail.data.diff} />
                </div>
              )}
              <ol className="space-y-2 border-l border-slate-700 pl-4">
                {detail.data.history.map((item, index) => (
                  <li key={index} className="relative text-xs">
                    <span className="absolute -left-[21px] mt-1 h-2 w-2 rounded-full bg-indigo-500" />
                    <div className="text-slate-300">{item.from} → {item.to}</div>
                    <div className="text-slate-500">{new Date(item.at).toLocaleString()} {item.detail && `· ${item.detail}`}</div>
                  </li>
                ))}
              </ol>
              {selected.backup_id && (
                <button
                  type="button"
                  disabled={rollback.isPending}
                  onClick={() => rollback.mutate(selected.backup_id!)}
                  className="rounded-md border border-rose-700 px-4 py-2 text-sm text-rose-300 hover:bg-rose-950/40 disabled:opacity-60"
                >
                  {rollback.isPending ? 'Rolling back…' : 'Roll back using this backup'}
                </button>
              )}
              {!selected.backup_id && <p className="text-xs text-slate-500">This operation has no associated backup.</p>}
            </div>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
