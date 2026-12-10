import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { ErrorState as WRErrorState, LoadingState as WRLoadingState } from '../components/WireRouter';

export default function WireRouterConfigHistoryPage() {
  const { user } = useAuth();
  const canManage = user?.role === 'Administrator' || user?.role === 'Operator';
  const queryClient = useQueryClient();
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-config-history'],
    queryFn: api.wirerouterConfigHistory,
  });
  const backupsQuery = useQuery({
    queryKey: ['wirerouter-backups'],
    queryFn: api.wirerouterBackups,
    enabled: canManage,
  });
  const rollbackMut = useMutation({
    mutationFn: (backupId: string) => api.rollbackWireRouterBackup(backupId),
    onSuccess: () => {
      for (const key of ['wirerouter-backups', 'wirerouter-config-history', 'wirerouter-interfaces', 'wirerouter-peers', 'wirerouter-tunnels', 'wirerouter-routes']) {
        void queryClient.invalidateQueries({ queryKey: [key] });
      }
    },
  });

  if (isPending) return <WRLoadingState label="Loading configuration history…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;

  const revisions = data?.revisions ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Configuration History</h1>
        <p className="mt-1 text-sm text-slate-400">WireRouter configuration revisions recorded in the backend audit log.</p>
      </header>

      {canManage && (
        <Card title="Rollback Backups" subtitle="Retained WireGuard config backups from successful changes">
          {backupsQuery.error instanceof Error && <WRErrorState message={backupsQuery.error.message} />}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr><th className="pb-3">Created</th><th className="pb-3">Action</th><th className="pb-3">Interface</th><th className="pb-3">Resource</th><th className="pb-3">Rollback</th></tr>
              </thead>
              <tbody>
                {(backupsQuery.data?.backups ?? []).length ? (
                  (backupsQuery.data?.backups ?? []).map((backup) => (
                    <tr key={backup.id} className="border-t border-slate-800">
                      <td className="py-2 pr-4 text-slate-400 font-mono text-xs">{backup.created_at ?? ''}</td>
                      <td className="py-2 pr-4 text-slate-300 font-mono text-xs">{backup.action}</td>
                      <td className="py-2 pr-4 text-slate-300 font-mono">{backup.interface}</td>
                      <td className="py-2 pr-4 text-slate-400 font-mono text-xs truncate max-w-[12rem]">{backup.resource}</td>
                      <td className="py-2 pr-4">
                        <button type="button" className="text-indigo-300 hover:underline" disabled={rollbackMut.isPending}
                          onClick={() => {
                            if (window.confirm(`Roll ${backup.interface} back to the backup from ${backup.created_at ?? ''}? Current WireGuard config for this interface will be replaced. A delete rollback recreates and starts the interface; other rollbacks restore its previous up/down state.`)) {
                              rollbackMut.mutate(backup.id);
                            }
                          }}>
                          Rollback
                        </button>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr><td colSpan={5} className="py-4 text-slate-500 text-center">No retained backups yet. Successful WireGuard changes create one.</td></tr>
                )}
              </tbody>
            </table>
          </div>
          {rollbackMut.error instanceof Error && <p role="alert" className="mt-3 text-sm text-rose-400">{rollbackMut.error.message}</p>}
        </Card>
      )}

      <Card title="Revisions" subtitle={`${revisions.length} revision${revisions.length !== 1 ? 's' : ''}`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Revision</th>
                <th className="pb-3">Core</th>
                <th className="pb-3">Operator</th>
                <th className="pb-3">Timestamp</th>
                <th className="pb-3">Result</th>
              </tr>
            </thead>
            <tbody>
              {revisions.length ? (
                revisions.map((rev) => (
                  <tr key={rev.revision_id} className="border-t border-slate-800">
                    <td className="py-2 pr-4 text-slate-200 font-mono text-xs truncate">{rev.revision_id}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono text-xs truncate">{rev.core_id ?? 'global'}</td>
                    <td className="py-2 pr-4 text-slate-400">{rev.operator ?? 'system'}</td>
                    <td className="py-2 pr-4 text-slate-400 font-mono text-xs">{rev.timestamp}</td>
                    <td className="py-2 pr-4 text-slate-400">
                      <span
                        className={`text-xs font-medium ${
                          rev.apply_result === 'success' ? 'text-emerald-400' : rev.apply_result === 'failed' ? 'text-rose-400' : 'text-amber-400'
                        }`}
                      >
                        {rev.apply_result}
                      </span>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="py-4 text-slate-500 text-center">
                    No configuration revisions recorded.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          No secrets are stored in these records. Rollback backups above contain previous WireGuard configs and are never shown here.
        </p>
      </Card>
    </div>
  );
}