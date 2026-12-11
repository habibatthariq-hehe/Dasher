import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../hooks/useAuth';
import { useServer } from '../hooks/useServer';
import { api } from '../services/api';

export default function ServerSwitcher() {
  const { user } = useAuth();
  const { activeServerId, selectServer } = useServer();
  const isAdmin = user?.role === 'Administrator';
  const servers = useQuery({ queryKey: ['servers'], queryFn: api.servers, enabled: isAdmin, retry: false });

  if (!isAdmin) {
    return null;
  }
  const list = servers.data?.servers ?? [];
  const active = list.find((server) => server.id === activeServerId) ?? list.find((server) => server.is_local);

  return (
    <div className="mb-6">
      <label className="block text-[10px] uppercase tracking-widest text-slate-500" htmlFor="active-server">
        Active server
      </label>
      <select
        id="active-server"
        className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-2 text-sm text-slate-200 focus:outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500"
        value={active?.id ?? ''}
        onChange={(event) => selectServer(event.target.value || null)}
        disabled={servers.isPending}
      >
        {servers.isPending && <option value="">Loading servers…</option>}
        {servers.error instanceof Error && <option value="">Servers unavailable: {servers.error.message}</option>}
        {list.map((server) => (
          <option key={server.id} value={server.id}>
            {server.name}
            {server.is_local ? ' (this server)' : ''}
            {server.enabled ? '' : ' (disabled)'}
          </option>
        ))}
      </select>
      {active && !active.is_local && !active.host_key_confirmed && (
        <p className="mt-1 text-[11px] text-amber-300">Host key not confirmed yet. Open Administration → Servers.</p>
      )}
      {active && active.circuit?.state === 'open' && (
        <p className="mt-1 text-[11px] text-amber-300">
          Unreachable after {active.circuit.failures} failures; retrying automatically.
        </p>
      )}
      {active && active.circuit?.state === 'half-open' && (
        <p className="mt-1 text-[11px] text-slate-400">Probing connection again…</p>
      )}
      {active && active.last_error && (
        <p className="mt-1 text-[11px] text-rose-400">{active.last_error}</p>
      )}
      {active && active.last_seen_at && (
        <p className="mt-1 text-[11px] text-emerald-400">Last seen {active.last_seen_at}</p>
      )}
    </div>
  );
}
