import type { ReactNode } from 'react';
import type { WireRouterPeer } from '../types';

export function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    online: 'bg-emerald-900 text-emerald-300',
    offline: 'bg-rose-900 text-rose-300',
    unknown: 'bg-slate-800 text-slate-300',
    up: 'bg-emerald-900 text-emerald-300',
    down: 'bg-rose-900 text-rose-300',
    active: 'bg-emerald-900 text-emerald-300',
    inactive: 'bg-rose-900 text-rose-300',
    pending: 'bg-amber-900 text-amber-300',
    backup: 'bg-amber-900 text-amber-300',
    connected: 'bg-emerald-900 text-emerald-300',
    disconnected: 'bg-rose-900 text-rose-300',
    never_connected: 'bg-slate-800 text-slate-300',
    nominal: 'bg-emerald-900 text-emerald-300',
    failover: 'bg-rose-900 text-rose-300',
    degraded: 'bg-amber-900 text-amber-300',
    healthy: 'bg-emerald-900 text-emerald-300',
    unhealthy: 'bg-rose-900 text-rose-300',
    critical: 'bg-rose-900 text-rose-300',
    warning: 'bg-amber-900 text-amber-300',
    info: 'bg-sky-900 text-sky-300',
  };
  const key = status.toLowerCase().replace(/\s+/g, '_');
  return (
    <span className={`rounded-md px-2 py-1 text-xs font-medium ${styles[key] || styles.unknown}`}>
      {status}
    </span>
  );
}

export function MetricCard({
  title,
  value,
  subtitle,
  status,
}: {
  title: string;
  value: string | number;
  subtitle?: string;
  status?: 'healthy' | 'degraded' | 'unhealthy';
}) {
  const statusColor =
    status === 'healthy' ? 'text-emerald-400' : status === 'degraded' ? 'text-amber-400' : 'text-rose-400';
  return (
    <section className="rounded-md border border-slate-800 bg-slate-900 p-5">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-400">{title}</h2>
      <p className="mt-1 text-2xl font-semibold text-white">{value}</p>
      {subtitle && <p className="mt-1 text-xs text-slate-500">{subtitle}</p>}
      {status && (
        <span className={`mt-2 inline-block px-2 py-0.5 rounded text-xs font-medium ${statusColor}`}>
          {status}
        </span>
      )}
    </section>
  );
}

export function EmptyState({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <section className="rounded-md border border-slate-800 bg-slate-900 p-8 text-center">
      <p className="text-sm text-slate-500">{message}</p>
      {action && <div className="mt-4">{action}</div>}
    </section>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <section className="rounded-md border border-rose-800 bg-rose-950/40 p-4 text-sm text-rose-200">
      <p>{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 inline-flex min-h-[44px] items-center text-xs text-indigo-300 underline underline-offset-2 hover:text-indigo-200"
        >
          Retry
        </button>
      )}
    </section>
  );
}

export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex min-h-[12rem] items-center justify-center text-sm text-slate-400">
      {label}
    </div>
  );
}

export function TrafficChart({
  label,
  rxBytes,
  txBytes,
}: {
  label: string;
  rxBytes: number;
  txBytes: number;
}) {
  const total = rxBytes + txBytes;
  const rxPct = total > 0 ? (rxBytes / total) * 100 : 50;
  const txPct = total > 0 ? (txBytes / total) * 100 : 50;
  return (
    <section className="rounded-md border border-slate-800 bg-slate-900 p-5">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-3">
        {label}
      </h2>
      <div className="flex items-end gap-2 h-32">
        <div
          className="flex-1 bg-emerald-600 rounded-t-md"
          style={{ height: `${rxPct}%` }}
          title={`${label} RX`}
        />
        <div
          className="flex-1 bg-indigo-600 rounded-t-md"
          style={{ height: `${txPct}%` }}
          title={`${label} TX`}
        />
      </div>
      <div className="mt-3 flex justify-between text-xs text-slate-400">
        <span>RX</span>
        <span>TX</span>
      </div>
      <div className="mt-1 flex justify-between text-sm font-mono text-slate-200">
        <span>{rxBytes.toLocaleString()} B</span>
        <span>{txBytes.toLocaleString()} B</span>
      </div>
    </section>
  );
}

export function CoreCard({
  core,
}: {
  core: { core_id: string; name: string; state: string; role: string; endpoint_type: string };
}) {
  const stateColor =
    core.state === 'online' ? 'bg-emerald-600' : core.state === 'offline' ? 'bg-rose-600' : 'bg-slate-600';
  return (
    <article className="rounded-md border border-slate-800 bg-slate-900 p-4">
      <div className="flex items-start justify-between mb-2">
        <h3 className="text-sm font-semibold text-slate-200">{core.name}</h3>
        <span className={`w-2 h-2 rounded-full ${stateColor}`} aria-hidden="true" />
      </div>
      <dl className="grid gap-2 text-xs">
        <div className="flex justify-between">
          <dt className="text-slate-500">State</dt>
          <dd className="text-slate-300">{core.state}</dd>
        </div>
        <div className="flex justify-between">
          <dt className="text-slate-500">Role</dt>
          <dd className="text-slate-300 capitalize">{core.role}</dd>
        </div>
        <div className="flex justify-between">
          <dt className="text-slate-500">Endpoint</dt>
          <dd className="text-slate-300 font-mono">{core.endpoint_type}</dd>
        </div>
      </dl>
    </article>
  );
}

export function TunnelStatus({ tunnel }: { tunnel: { state: string } }) {
  const dotColor =
    tunnel.state === 'active'
      ? 'bg-emerald-600'
      : tunnel.state === 'inactive'
        ? 'bg-rose-600'
        : 'bg-amber-600';
  const textColor =
    tunnel.state === 'active'
      ? 'text-emerald-400'
      : tunnel.state === 'inactive'
        ? 'text-rose-400'
        : 'text-amber-400';
  return (
    <div className="flex items-center gap-2">
      <span className={`w-2 h-2 rounded-full ${dotColor}`} aria-hidden="true" />
      <span className={`text-xs font-medium ${textColor}`}>{tunnel.state}</span>
    </div>
  );
}

export function PeerDetails({ peer }: { peer: WireRouterPeer }) {
  return (
    <dl className="grid gap-2 text-xs text-slate-300">
      <div className="flex justify-between gap-2">
        <dt className="text-slate-500">Public key</dt>
        <dd className="font-mono truncate max-w-[200px]">{peer.public_key}</dd>
      </div>
      <div className="flex justify-between gap-2">
        <dt className="text-slate-500">Endpoint</dt>
        <dd className="font-mono">{peer.endpoint ?? 'none'}</dd>
      </div>
      <div className="flex justify-between gap-2">
        <dt className="text-slate-500">State</dt>
        <dd>{peer.state.replace('_', ' ')}</dd>
      </div>
      <div className="flex justify-between gap-2">
        <dt className="text-slate-500">Allowed IPs</dt>
        <dd className="font-mono text-right">{peer.allowed_ips.join(', ') || 'none'}</dd>
      </div>
      <div className="flex justify-between gap-2">
        <dt className="text-slate-500">Keepalive</dt>
        <dd className="font-mono">{peer.persistent_keepalive ? `${peer.persistent_keepalive}s` : 'none'}</dd>
      </div>
      <div className="flex justify-between gap-2">
        <dt className="text-slate-500">Handshake</dt>
        <dd className="font-mono">{peer.last_handshake ?? 'never'}</dd>
      </div>
      <div className="flex justify-between gap-2">
        <dt className="text-slate-500">RX / TX</dt>
        <dd className="font-mono">
          {peer.rx_bytes.toLocaleString()} / {peer.tx_bytes.toLocaleString()} B
        </dd>
      </div>
    </dl>
  );
}