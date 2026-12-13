import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner, Card, Field, inputClass, Button, IconButton } from '../components/Ui';
import { ErrorState, Loading } from '../components/Status';
import { useAuth } from '../hooks/useAuth';
import { api } from '../services/api';
import type { ApiTokenCreated } from '../types';

export default function AdministrationPage() {
  const { user, logout } = useAuth();
  const queryClient = useQueryClient();
  const [username, setUsername] = useState('');
  const [newUserPassword, setNewUserPassword] = useState('');
  const [role, setRole] = useState('Viewer');
  const [currentPassword, setCurrentPassword] = useState('');
  const [nextPassword, setNextPassword] = useState('');
  const [tokenName, setTokenName] = useState('');
  const [tokenScopes, setTokenScopes] = useState<string[]>(['read']);
  const [tokenDays, setTokenDays] = useState(30);
  const [createdToken, setCreatedToken] = useState<ApiTokenCreated | null>(null);
  const [auditAction, setAuditAction] = useState('');
  const [auditLimit, setAuditLimit] = useState(50);
  const [auditOffset, setAuditOffset] = useState(0);
  const [settingKey, setSettingKey] = useState('');
  const [settingValue, setSettingValue] = useState('{}');
  const [passwordMessage, setPasswordMessage] = useState('');
  const [bindPreset, setBindPreset] = useState<'all' | 'loopback' | 'specific'>('all');
  const [bindInterface, setBindInterface] = useState('');

  const users = useQuery({ queryKey: ['admin-users'], queryFn: api.users, enabled: user?.role === 'Administrator' });
  const sessions = useQuery({ queryKey: ['admin-sessions'], queryFn: api.sessions, enabled: user?.role === 'Administrator' });
  const tokens = useQuery({ queryKey: ['admin-tokens'], queryFn: api.tokens, enabled: user?.role === 'Administrator' });
  const audit = useQuery({
    queryKey: ['admin-audit', auditLimit, auditOffset, auditAction],
    queryFn: () => api.auditLogs(auditLimit, auditOffset, auditAction),
    enabled: user?.role === 'Administrator',
  });
  const settings = useQuery({ queryKey: ['admin-settings'], queryFn: api.settings, enabled: user?.role === 'Administrator' });
  const systemBind = useQuery({ queryKey: ['admin-system-bind'], queryFn: api.backendBind, enabled: user?.role === 'Administrator' });

  useEffect(() => {
    const bind = systemBind.data;
    if (!bind) return;
    if (bind.host === '127.0.0.1' || bind.host === '::1') {
      setBindPreset('loopback');
    } else if (bind.host === '0.0.0.0' || bind.host === '::') {
      setBindPreset('all');
    } else {
      setBindPreset('specific');
      const match = bind.addresses.find((entry) => entry.addresses.some((a) => a.address === bind.host));
      if (match) setBindInterface(match.name);
    }
  }, [systemBind.data]);

  const refresh = (keys: string[][]) => {
    for (const key of keys) {
      void queryClient.invalidateQueries({ queryKey: key });
    }
  };

  const createUserMutation = useMutation({
    mutationFn: () => api.createUser({ username, password: newUserPassword, role }),
    onSuccess: () => {
      setUsername('');
      setNewUserPassword('');
      refresh([['admin-users']]);
    },
  });

  const revokeSessionMutation = useMutation({
    mutationFn: (id: string) => api.revokeSession(id),
    onSuccess: () => refresh([['admin-sessions']]),
  });

  const passwordMutation = useMutation({
    mutationFn: () => api.changePassword(currentPassword, nextPassword),
    onSuccess: () => {
      setCurrentPassword('');
      setNextPassword('');
      setPasswordMessage('Password changed. Sign in again with the new password.');
      void logout().catch(() => {});
    },
  });

  const createTokenMutation = useMutation({
    mutationFn: () => api.createToken({ name: tokenName, scopes: tokenScopes, days: tokenDays }),
    onSuccess: (result) => {
      setCreatedToken(result);
      setTokenName('');
      refresh([['admin-tokens']]);
    },
  });

  const revokeTokenMutation = useMutation({
    mutationFn: (id: string) => api.revokeToken(id),
    onSuccess: () => refresh([['admin-tokens']]),
  });

  const settingMutation = useMutation({
    mutationFn: () => {
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(settingValue) as Record<string, unknown>;
      } catch {
        throw new Error('Value must be valid JSON');
      }
      return api.updateSetting(settingKey, parsed);
    },
    onSuccess: () => {
      setSettingKey('');
      setSettingValue('{}');
      refresh([['admin-settings']]);
    },
  });

  const bindInterfaces = systemBind.data?.addresses ?? [];
  const primaryIpv4 = (name: string) =>
    bindInterfaces.find((entry) => entry.name === name)?.addresses.find((a) => a.family === 'inet')?.address ?? '';
  const selectedBindHost =
    bindPreset === 'all' ? '0.0.0.0' :
    bindPreset === 'loopback' ? '127.0.0.1' :
    primaryIpv4(bindInterface || bindInterfaces.find((e) => e.addresses.some((a) => a.family === 'inet'))?.name || '');

  const bindMutation = useMutation({
    mutationFn: (host: string) => api.updateBackendBind(host),
    onSuccess: () => refresh([['admin-system-bind']]),
  });

  const saveBind = () => {
    const host = selectedBindHost;
    const port = systemBind.data?.port ?? 8000;
    if (!host) return;
    const url = `http://${host}:${port}`;
    const loopbackNote = host === '127.0.0.1' || host === '::1'
      ? ' Note: 127.0.0.1 is this server itself; from another machine reach it through your reverse proxy or an SSH tunnel.'
      : '';
    if (window.confirm(`Change the backend listen address to ${host}:${port}? The backend will restart and this connection will drop. Reconnect at ${url}.${loopbackNote}`)) {
      bindMutation.mutate(host);
    }
  };

  if (user?.role !== 'Administrator') {
    return <ErrorState message="Administrator access is required for this page." />;
  }
  if (users.isPending || sessions.isPending || tokens.isPending || settings.isPending) {
    return <Loading label="Loading administration data…" />;
  }
  if (users.error instanceof Error) return <ErrorState message={users.error.message} />;

  const toggleScope = (scope: string) => {
    setTokenScopes((current) => (current.includes(scope) ? current.filter((item) => item !== scope) : [...current, scope]));
  };

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Administration</h1>
        <p className="mt-1 text-sm text-slate-400">Users, sessions, API tokens, audit history and settings.</p>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Users" subtitle="Create accounts with Administrator, Operator or Viewer roles">
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Username">
                <input className={inputClass} value={username} onChange={(event) => setUsername(event.target.value)} />
              </Field>
              <Field label="Password">
                <input type="password" className={inputClass} value={newUserPassword} onChange={(event) => setNewUserPassword(event.target.value)} />
              </Field>
              <Field label="Role">
                <select className={inputClass} value={role} onChange={(event) => setRole(event.target.value)}>
                  {['Administrator', 'Operator', 'Viewer'].map((value) => <option key={value}>{value}</option>)}
                </select>
              </Field>
            </div>
            <Button variant="primary" disabled={createUserMutation.isPending} onClick={() => createUserMutation.mutate()}>
              Create user
            </Button>
            {createUserMutation.error instanceof Error && <Banner tone="error">{createUserMutation.error.message}</Banner>}
            {createUserMutation.isSuccess && <Banner tone="success">User created.</Banner>}
            <ul className="space-y-1 text-sm">
              {users.data?.map((item) => (
                <li key={item.id} className="flex justify-between rounded-md bg-slate-950 p-2 text-xs text-slate-300">
                  <span>{item.username}</span><span className="text-slate-500">{item.role}</span>
                </li>
              ))}
            </ul>
          </div>
        </Card>

        <Card title="Change password" subtitle="Changing your password revokes all sessions">
          <div className="space-y-3">
            <Field label="Current password">
              <input type="password" className={inputClass} value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} />
            </Field>
            <Field label="New password">
              <input type="password" className={inputClass} value={nextPassword} onChange={(event) => setNextPassword(event.target.value)} />
            </Field>
            <Button variant="primary" disabled={passwordMutation.isPending} onClick={() => passwordMutation.mutate()}>
              Change password
            </Button>
            {passwordMessage && <Banner tone="info">{passwordMessage}</Banner>}
            {passwordMutation.error instanceof Error && <Banner tone="error">{passwordMutation.error.message}</Banner>}
          </div>
        </Card>

        <Card title="Sessions" subtitle="Active login sessions">
          <ul className="space-y-1 text-sm">
            {sessions.data?.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-slate-950 p-2 text-xs text-slate-300">
                <span>{new Date(item.expires_at).toLocaleString()}</span>
                <IconButton
                  icon={<span className="text-rose-400">×</span>}
                  label="Revoke session"
                  onClick={() => revokeSessionMutation.mutate(item.id)}
                  className="text-rose-400"
                />
              </li>
            ))}
            {sessions.data?.length === 0 && <li className="text-slate-500">No active sessions.</li>}
          </ul>
          {revokeSessionMutation.error instanceof Error && <Banner tone="error">{revokeSessionMutation.error.message}</Banner>}
        </Card>

        <Card title="API tokens" subtitle="Scoped tokens for automation">
          <div className="space-y-3">
            <Field label="Name">
              <input className={inputClass} value={tokenName} onChange={(event) => setTokenName(event.target.value)} />
            </Field>
            <div className="flex flex-wrap gap-3 text-sm text-slate-300">
              {['read', 'write', 'admin'].map((scope) => (
                <label key={scope} className="flex items-center gap-1">
                  <input type="checkbox" checked={tokenScopes.includes(scope)} onChange={() => toggleScope(scope)} />
                  {scope}
                </label>
              ))}
            </div>
            <p className="text-xs text-slate-400">
              Write and admin scopes grant full API access at your role. Treat tokens like passwords.
            </p>
            <Field label="Valid for (days)">
              <input type="number" min={1} max={365} className={inputClass} value={tokenDays} onChange={(event) => setTokenDays(Number(event.target.value))} />
            </Field>
            <Button
              variant="primary"
              disabled={createTokenMutation.isPending || tokenScopes.length === 0}
              onClick={() => createTokenMutation.mutate()}
            >
              Create token
            </Button>
            {createdToken && (
              <div className="space-y-1 rounded-md bg-slate-950 p-3">
                <p className="text-xs text-amber-300">Copy this token now. It is shown only once.</p>
                <code className="break-all text-xs text-emerald-300 font-mono">{createdToken.token}</code>
              </div>
            )}
            {createTokenMutation.error instanceof Error && <Banner tone="error">{createTokenMutation.error.message}</Banner>}
            <ul className="space-y-1 text-sm">
              {tokens.data?.map((item) => (
                <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-slate-950 p-2 text-xs text-slate-300">
                  <span>{item.name} · {item.scopes.join(',')} · {item.revoked ? 'revoked' : 'active'}</span>
                  {!item.revoked && (
                    <IconButton
                      icon={<span className="text-rose-400">×</span>}
                      label="Revoke token"
                      onClick={() => revokeTokenMutation.mutate(item.id)}
                      className="text-rose-400"
                    />
                  )}
                </li>
              ))}
            </ul>
            {revokeTokenMutation.error instanceof Error && <Banner tone="error">{revokeTokenMutation.error.message}</Banner>}
          </div>
        </Card>

        <Card title="Settings" subtitle="Store non-secret JSON values">
          <div className="space-y-3">
            {settings.data?.settings.map((item) => (
              <div key={item.key} className="rounded-md bg-slate-950 p-2 text-xs text-slate-300">
                {item.key}: <code className="font-mono">{JSON.stringify(item.value)}</code>
              </div>
            ))}
            <Field label="Key">
              <input className={inputClass} value={settingKey} onChange={(event) => setSettingKey(event.target.value)} />
            </Field>
            <Field label="JSON value">
              <textarea className={inputClass} rows={3} value={settingValue} onChange={(event) => setSettingValue(event.target.value)} />
            </Field>
            <Button variant="primary" disabled={settingMutation.isPending} onClick={() => settingMutation.mutate()}>
              Save setting
            </Button>
            {settingMutation.error instanceof Error && <Banner tone="error">{settingMutation.error.message}</Banner>}
            {settingMutation.isSuccess && <Banner tone="success">Setting saved.</Banner>}
          </div>
        </Card>

        <Card title="Backend Listen Address" subtitle="Where the webapp backend listens; applies immediately and persists across reboot">
          <div className="space-y-3">
            <p className="text-sm text-slate-300">
              Current listen address:{' '}
              <code className="font-mono">{systemBind.data ? `${systemBind.data.host}:${systemBind.data.port}` : 'loading…'}</code>
            </p>
            {systemBind.error instanceof Error && (
              <Banner tone="error">Could not load current listen address: {systemBind.error.message}</Banner>
            )}
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-sm text-slate-300">
                <input type="radio" name="bind-preset" disabled={!systemBind.data || bindMutation.isPending} checked={bindPreset === 'all'} onChange={() => setBindPreset('all')} />
                All interfaces (0.0.0.0)
              </label>
              <label className="flex items-center gap-2 text-sm text-slate-300">
                <input type="radio" name="bind-preset" disabled={!systemBind.data || bindMutation.isPending} checked={bindPreset === 'loopback'} onChange={() => setBindPreset('loopback')} />
                Loopback only (127.0.0.1, reachable remotely only through a reverse proxy or SSH tunnel)
              </label>
              <label className="flex items-center gap-2 text-sm text-slate-300">
                <input type="radio" name="bind-preset" disabled={!systemBind.data || bindMutation.isPending} checked={bindPreset === 'specific'} onChange={() => setBindPreset('specific')} />
                Specific interface
              </label>
              <label className="block text-sm text-slate-300">
                Interface
                <select aria-label="Interface" className={inputClass} value={bindInterface}
                  disabled={bindPreset !== 'specific'}
                  onChange={(event) => setBindInterface(event.target.value)}>
                  {bindInterfaces.filter((entry) => entry.addresses.some((a) => a.family === 'inet')).map((entry) => (
                    <option key={entry.name} value={entry.name}>{entry.name} ({primaryIpv4(entry.name)})</option>
                  ))}
                </select>
              </label>
            </div>
            {selectedBindHost && (
              <p className="text-xs text-slate-400">
                New address after saving: <code className="font-mono">http://{selectedBindHost}:{systemBind.data?.port ?? 8000}</code>
              </p>
            )}
            <Button
              variant="primary"
              disabled={!systemBind.data || !selectedBindHost || bindMutation.isPending}
              onClick={saveBind}
            >
              Save listen address
            </Button>
            {bindMutation.error instanceof Error && <Banner tone="error">{bindMutation.error.message}</Banner>}
            {bindMutation.isSuccess && (
              <Banner tone="success">
                Listen address change submitted. The backend is restarting; reconnect at the new address.
              </Banner>
            )}
            <p className="text-xs text-slate-500">
              Planning to expose this beyond a trusted LAN? HTTPS setup is guided from a terminal:{' '}
              <code className="font-mono text-slate-400">sudo dasher-admin tls guide</code> (see
              docs/RUNNING_ON_DEBIAN.md, section 11).
            </p>
            <p className="text-xs text-slate-500">
              If the web UI becomes unreachable, recover from a server terminal with:{' '}
              <code className="font-mono">sudo dasher-admin bind-address reset</code>
            </p>
          </div>
        </Card>

        <Card title="Audit log" subtitle="Backend-enforced administrative actions">
          <div className="space-y-3">
            <div className="flex flex-wrap gap-3">
              <Field label="Action filter">
                <input className={inputClass} placeholder="auth.login" value={auditAction} onChange={(event) => { setAuditAction(event.target.value); setAuditOffset(0); }} />
              </Field>
              <Field label="Rows">
                <select
                  className={inputClass}
                  value={auditLimit}
                  onChange={(event) => { setAuditLimit(Number(event.target.value)); setAuditOffset(0); }}
                >
                  {[25, 50, 100].map((value) => <option key={value}>{value}</option>)}
                </select>
              </Field>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="uppercase text-slate-500">
                  <tr><th className="pb-2">When</th><th>Action</th><th>Result</th></tr>
                </thead>
                <tbody>
                  {audit.data?.logs.map((item) => (
                    <tr key={item.id} className="border-t border-slate-800">
                      <td className="py-2 text-slate-400">{item.created_at ? new Date(item.created_at).toLocaleString() : 'none'}</td>
                      <td className="py-2 text-slate-200">{item.action}</td>
                      <td className="py-2 text-slate-400">{item.result}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {audit.data && (
              <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
                <span>{audit.data.total ? `${audit.data.offset + 1}–${Math.min(audit.data.offset + auditLimit, audit.data.total)} of ${audit.data.total}` : '0 of 0'}</span>
                <Button
                  variant="ghost"
                  disabled={auditOffset === 0}
                  onClick={() => setAuditOffset((value) => Math.max(0, value - auditLimit))}
                  className="px-3 py-1 opacity-50 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Previous
                </Button>
                <Button
                  variant="ghost"
                  disabled={auditOffset + auditLimit >= audit.data.total}
                  onClick={() => setAuditOffset((value) => value + auditLimit)}
                  className="px-3 py-1 opacity-50 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Next
                </Button>
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}