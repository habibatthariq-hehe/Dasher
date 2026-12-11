import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Button, Card, Field, inputClass } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { useAuth } from '../hooks/useAuth';
import { api } from '../services/api';
import type { ServerRecord } from '../types';

export default function ServersPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState('');
  const [host, setHost] = useState('');
  const [sshUser, setSshUser] = useState('dasher');
  const [sshPort, setSshPort] = useState('22');
  const [pendingKey, setPendingKey] = useState<{ server: ServerRecord; fingerprint: string } | null>(null);
  const [confirmText, setConfirmText] = useState('');

  const isAdmin = user?.role === 'Administrator';
  const servers = useQuery({ queryKey: ['servers'], queryFn: api.servers, enabled: isAdmin });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['servers'] });

  const create = useMutation({
    mutationFn: () =>
      api.createServer({ name, host, ssh_user: sshUser, ssh_port: Number(sshPort) }),
    onSuccess: () => {
      setName('');
      setHost('');
      setShowForm(false);
      void refresh();
    },
  });

  const remove = useMutation({
    mutationFn: (server: ServerRecord) => api.deleteServer(server.id),
    onSuccess: () => void refresh(),
  });

  const toggle = useMutation({
    mutationFn: (server: ServerRecord) => api.updateServer(server.id, { enabled: !server.enabled }),
    onSuccess: () => void refresh(),
  });

  const probe = useMutation({
    mutationFn: (server: ServerRecord) => api.serverHostKey(server.id),
    onSuccess: (result, server) => setPendingKey({ server, fingerprint: result.fingerprint }),
  });

  const confirmKey = useMutation({
    mutationFn: (pending: { server: ServerRecord; fingerprint: string }) =>
      api.confirmServerHostKey(pending.server.id, pending.fingerprint),
    onSuccess: () => {
      setPendingKey(null);
      setConfirmText('');
      void refresh();
    },
  });

  const test = useMutation({
    mutationFn: (server: ServerRecord) => api.testServer(server.id),
    onSuccess: () => void refresh(),
  });

  if (!isAdmin) {
    return <ErrorState message="Only Administrators can manage servers." />;
  }
  if (servers.isPending) {
    return <Loading label="Loading servers…" />;
  }
  if (servers.error instanceof Error) {
    return <ErrorState message={servers.error.message} />;
  }

  const list = servers.data?.servers ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Servers</h1>
        <p className="mt-1 text-sm text-slate-400">
          Manage the servers this console controls. Remote servers are reached over SSH to their local agent.
        </p>
      </header>

      <Card title="Server inventory">
        <ul className="divide-y divide-slate-800">
          {list.map((server) => (
            <li key={server.id} className="flex flex-wrap items-center gap-3 py-3">
              <div className="min-w-0 flex-1">
                <p className="flex items-center gap-2 text-sm font-medium text-slate-200">
                  {server.name}
                  {server.is_local && (
                    <span className="rounded-sm border border-slate-700 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-slate-400">
                      this server
                    </span>
                  )}
                  {!server.enabled && (
                    <span className="rounded-sm border border-amber-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-amber-300">
                      disabled
                    </span>
                  )}
                </p>
                <p className="mt-0.5 truncate font-mono text-xs text-slate-500">
                  {server.is_local ? 'local agent socket' : `${server.ssh_user}@${server.host}:${server.ssh_port}`}
                  {!server.is_local && (server.host_key_confirmed ? ' · host key confirmed' : ' · host key not confirmed')}
                  {server.last_seen_at ? ` · last seen ${server.last_seen_at}` : ''}
                </p>
                <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs">
                  <span
                    className={
                      server.circuit.state === 'closed'
                        ? 'text-emerald-400'
                        : server.circuit.state === 'half-open'
                          ? 'text-slate-400'
                          : 'text-amber-300'
                    }
                  >
                    {server.circuit.state === 'closed'
                      ? 'reachable'
                      : server.circuit.state === 'half-open'
                        ? 'probing'
                        : `unreachable (${server.circuit.failures} failures, retrying)`}
                  </span>
                  {server.last_error && <span className="text-rose-400">{server.last_error}</span>}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button variant="ghost" onClick={() => test.mutate(server)} disabled={test.isPending}>
                  {test.isPending ? 'Testing…' : 'Test'}
                </Button>
                {!server.is_local && (
                  <Button variant="ghost" onClick={() => probe.mutate(server)} disabled={probe.isPending}>
                    Host key
                  </Button>
                )}
                {!server.is_local && (
                  <Button variant="ghost" onClick={() => toggle.mutate(server)} disabled={toggle.isPending}>
                    {server.enabled ? 'Disable' : 'Enable'}
                  </Button>
                )}
                {!server.is_local && (
                  <Button
                    variant="danger"
                    onClick={() => {
                      if (window.confirm(`Remove server ${server.name}? This only removes it from Dasher.`)) {
                        remove.mutate(server);
                      }
                    }}
                    disabled={remove.isPending}
                  >
                    Remove
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
        {(test.error instanceof Error || probe.error instanceof Error) && (
          <div className="mt-3">
            <Banner tone="error">{(test.error ?? probe.error)?.message}</Banner>
          </div>
        )}
        {test.data && (
          <p className="mt-3 text-xs text-emerald-400">
            {test.data.server} reachable; agent answered {JSON.stringify(test.data.agent)}
          </p>
        )}
      </Card>

      {pendingKey && (
        <Card title="Confirm SSH host key" subtitle={pendingKey.server.host}>
          <div className="space-y-3 text-sm">
            <Banner tone="warn">
              Compare this fingerprint with the one printed on {pendingKey.server.host} (
              <code className="font-mono">ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</code>) before confirming.
              A mismatch can mean the connection is being intercepted.
            </Banner>
            <p className="font-mono text-xs text-emerald-300 break-all">{pendingKey.fingerprint}</p>
            <Field label="Type the fingerprint to confirm">
              <input className={inputClass} value={confirmText} onChange={(event) => setConfirmText(event.target.value)} />
            </Field>
            <div className="flex gap-3">
              <Button
                variant="primary"
                disabled={confirmText.trim() !== pendingKey.fingerprint || confirmKey.isPending}
                onClick={() => confirmKey.mutate(pendingKey)}
              >
                {confirmKey.isPending ? 'Confirming…' : 'Confirm host key'}
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setPendingKey(null);
                  setConfirmText('');
                }}
              >
                Cancel
              </Button>
            </div>
            {confirmKey.error instanceof Error && <Banner tone="error">{confirmKey.error.message}</Banner>}
          </div>
        </Card>
      )}

      <Card title="Add server">
        {showForm ? (
          <div className="space-y-4">
            <Field label="Name">
              <input className={inputClass} value={name} onChange={(event) => setName(event.target.value)} placeholder="edge-fw-1" />
            </Field>
            <Field label="Host (IP or DNS name)">
              <input className={inputClass} value={host} onChange={(event) => setHost(event.target.value)} placeholder="192.168.1.20" />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="SSH user">
                <input className={inputClass} value={sshUser} onChange={(event) => setSshUser(event.target.value)} />
              </Field>
              <Field label="SSH port">
                <input className={inputClass} type="number" min={1} max={65535} value={sshPort} onChange={(event) => setSshPort(event.target.value)} />
              </Field>
            </div>
            <div className="flex gap-3">
              <Button
                variant="primary"
                onClick={() => create.mutate()}
                disabled={!name.trim() || !host.trim() || create.isPending}
              >
                {create.isPending ? 'Adding…' : 'Add server'}
              </Button>
              <Button variant="ghost" onClick={() => setShowForm(false)}>
                Cancel
              </Button>
            </div>
            {create.error instanceof Error && <Banner tone="error">{create.error.message}</Banner>}
          </div>
        ) : (
          <Button variant="primary" onClick={() => setShowForm(true)}>
            Add server
          </Button>
        )}
        <p className="mt-4 text-xs text-slate-500">
          The backend authenticates with its SSH key. On the Dasher host run{' '}
          <code className="font-mono text-slate-400">sudo dasher-admin ssh-key-init</code> then{' '}
          <code className="font-mono text-slate-400">sudo dasher-admin ssh-key-show</code> and copy that public key
          into the target server's authorized_keys. The target must run the Dasher agent, and{' '}
          <code className="font-mono text-slate-400">socat</code> must be installed on the target.
        </p>
      </Card>
    </div>
  );
}
