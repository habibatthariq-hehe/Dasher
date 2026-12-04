import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { Button } from '../components/Ui';

export default function SessionsPage() {
  const { user } = useAuth();
  const canAdmin = user?.role === 'Administrator';

  const sessions = useQuery({
    queryKey: ['login-history'],
    queryFn: api.sessions,
    enabled: user?.role === 'Administrator' || user?.role === 'Operator',
  });

  if (sessions.isPending) return <Loading label="Loading login history…" />;
  if (sessions.error instanceof Error) return <ErrorState message={sessions.error.message} />;

  const records = sessions.data ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Login History</h1>
        <p className="mt-1 text-sm text-slate-400">
          Authentication sessions for all users. Visible to Administrator and Operator roles.
        </p>
      </header>

      <Card title="Active Sessions" subtitle={`${records.length} session${records.length !== 1 ? 's' : ''} recorded`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Session ID</th>
                <th className="pb-3">Created</th>
                <th className="pb-3">Expires</th>
                <th className="pb-3">Status</th>
                {canAdmin && <th className="pb-3" />}
              </tr>
            </thead>
            <tbody>
              {records.length ? (
                records.map((item) => {
                  const created = item.created_at ? new Date(item.created_at) : null;
                  const expires = item.expires_at ? new Date(item.expires_at) : null;
                  const now = new Date();
                  const isExpired = expires ? expires <= now : false;
                  const status = isExpired ? 'Expired' : 'Active';
                  const statusColor = isExpired ? 'text-rose-400' : 'text-emerald-400';
                  return (
                    <tr key={item.id} className="border-t border-slate-800">
                      <td className="py-2 pr-4 text-slate-200 font-mono text-xs truncate max-w-[200px]">
                        {item.id}
                      </td>
                      <td className="py-2 pr-4 text-slate-400 font-mono text-xs">
                        {created ? created.toLocaleString() : '—'}
                      </td>
                      <td className="py-2 pr-4 text-slate-400 font-mono text-xs">
                        {expires ? expires.toLocaleString() : '—'}
                      </td>
                      <td className={`py-2 pr-4 text-xs font-medium ${statusColor}`}>{status}</td>
                      {canAdmin && (
                        <td className="py-2 text-right">
                          <Button
                            variant="danger"
                            onClick={() => api.revokeSession(item.id).catch(() => {})}
                            className="px-3 py-1 text-xs"
                          >
                            Revoke
                          </Button>
                        </td>
                      )}
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={canAdmin ? 5 : 4} className="py-4 text-slate-500 text-center">
                    No sessions recorded.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}