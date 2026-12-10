import { useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Card } from '../components/Ui';
import { Pager, PAGE_SIZE } from '../components/Pager';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import type { Overview } from '../types';
import { formatBytes, formatPercent } from '../utils/format';

const DEGRADED_THRESHOLD = 80;
const UNHEALTHY_THRESHOLD = 90;

type HealthLevel = 'healthy' | 'degraded' | 'unhealthy';

function levelFor(percent: number): HealthLevel {
  if (percent >= UNHEALTHY_THRESHOLD) return 'unhealthy';
  if (percent >= DEGRADED_THRESHOLD) return 'degraded';
  return 'healthy';
}

function assessHealth(data: Overview): { level: HealthLevel; label: string; inactive: string[] } {
  const worst = Math.max(data.cpu.cpu_percent, data.memory.used_percent, data.disk.used_percent);
  const inactive = data.services.filter((service) => service.active !== 'active').map((service) => service.name);
  let level = levelFor(worst);
  // A stopped DHCP/DNS/WireGuard service matters more than a low metric.
  if (inactive.length > 0 && level === 'healthy') {
    level = 'degraded';
  }
  const label = level === 'unhealthy' ? 'Unhealthy' : level === 'degraded' ? 'Degraded' : 'Healthy';
  return { level, label, inactive };
}

function healthSummary(data: Overview, health: ReturnType<typeof assessHealth>): string {
  if (data.services.length === 0) {
    return 'No services reported by the agent.';
  }
  if (health.inactive.length > 0) {
    const unit = data.services.length === 1 ? 'service' : 'services';
    return `${health.inactive.length} of ${data.services.length} ${unit} inactive. Full detail on the System page.`;
  }
  return `All ${data.services.length} services active.`;
}

const LEVEL_TEXT: Record<HealthLevel, string> = {
  healthy: 'text-emerald-400',
  degraded: 'text-amber-300',
  unhealthy: 'text-rose-400',
};

const LEVEL_DOT: Record<HealthLevel, string> = {
  healthy: 'bg-emerald-600',
  degraded: 'bg-amber-600',
  unhealthy: 'bg-rose-600',
};

const LEVEL_BAR: Record<HealthLevel, string> = {
  healthy: 'bg-indigo-600',
  degraded: 'bg-amber-600',
  unhealthy: 'bg-rose-600',
};

function MeterRow({ label, percent }: { label: string; percent: number }) {
  const level = levelFor(percent);
  return (
    <li className="flex items-center gap-2 text-xs">
      <span className="w-8 shrink-0 text-right text-slate-500">{label}</span>
      <div className="h-1.5 flex-1 overflow-hidden rounded-sm bg-slate-800">
        <div className={`h-full ${LEVEL_BAR[level]}`} style={{ width: `${Math.min(Math.max(percent, 0), 100)}%` }} />
      </div>
      <span className={`w-10 shrink-0 text-right font-mono ${LEVEL_TEXT[level]}`}>{formatPercent(percent)}</span>
    </li>
  );
}

function CoreUsage({ cores }: { cores: Array<{ name: string; percent: number }> }) {
  if (cores.length === 0) {
    return <p className="text-sm text-slate-500">No per-core data reported.</p>;
  }
  return (
    <ul className="space-y-1.5" aria-label="CPU usage per core">
      {cores.map((core) => (
        <MeterRow key={core.name} label={core.name} percent={core.percent} />
      ))}
    </ul>
  );
}

function UsageBar({ label, used, total, percent }: { label: string; used: number; total: number; percent: number }) {
  const level = levelFor(percent);
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-sm">
        <span className="text-slate-300">{label}</span>
        <span className={LEVEL_TEXT[level]}>{formatPercent(percent)}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-md bg-slate-800">
        <div className={`h-full ${LEVEL_BAR[level]}`} style={{ width: `${Math.min(Math.max(percent, 0), 100)}%` }} />
      </div>
      <p className="text-xs text-slate-500">
        {formatBytes(used)} of {formatBytes(total)}
      </p>
    </div>
  );
}

function EmptyState({ title, hint }: { title: string; hint: string }) {
  return (
    <div className="space-y-1">
      <p className="text-sm text-slate-400">{title}</p>
      <p className="text-xs text-slate-500">{hint}</p>
    </div>
  );
}

function PagedList<T>({ items, render }: { items: T[]; render: (item: T) => ReactNode }) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
  const current = Math.min(page, pages - 1);
  const visible = items.slice(current * PAGE_SIZE, current * PAGE_SIZE + PAGE_SIZE);
  return (
    <>
      <ul className="space-y-2 text-sm">{visible.map(render)}</ul>
      <Pager page={current} pages={pages} onPage={setPage} />
    </>
  );
}

export default function DashboardPage() {
  const { data, isPending, error } = useQuery({ queryKey: ['overview'], queryFn: api.overview });

  if (isPending) {
    return <Loading label="Loading system overview…" />;
  }
  if (error instanceof Error) {
    return <ErrorState message={error.message} />;
  }
  if (!data) {
    return null;
  }

  const health = assessHealth(data);
  const cpuData = data.cpu.per_cpu.map((core) => ({
    name: core.cpu.replace('cpu', ''),
    percent: core.percent,
  }));
  const activeServices = data.services.filter((service) => service.active === 'active').length;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Dashboard</h1>
        <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-sm text-slate-400">
          <span className="text-slate-200">{data.hostname}</span>
          <span>{data.os}</span>
          <span>kernel {data.kernel}</span>
          <span>up {data.uptime.uptime}</span>
        </p>
      </header>

      <Card title="System Health" variant="primary">
        <div className="flex flex-wrap items-start gap-x-8 gap-y-4">
          <div className="flex items-center gap-2" role="status" aria-label={`System health: ${health.label}`}>
            <span className={`h-3 w-3 rounded-full ${LEVEL_DOT[health.level]}`} aria-hidden="true" />
            <span className={`font-semibold ${LEVEL_TEXT[health.level]}`}>{health.label}</span>
          </div>
          <dl className="grid grid-cols-2 gap-x-8 gap-y-2 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">CPU</dt>
              <dd className="font-mono text-slate-200">{formatPercent(data.cpu.cpu_percent)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Memory</dt>
              <dd className="font-mono text-slate-200">{formatPercent(data.memory.used_percent)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Disk</dt>
              <dd className="font-mono text-slate-200">{formatPercent(data.disk.used_percent)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Services</dt>
              <dd className="font-mono text-slate-200">
                {activeServices} / {data.services.length} active
              </dd>
            </div>
          </dl>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-3 text-sm">
          <p className="text-slate-400">{healthSummary(data, health)}</p>
          <Link
            to="/system"
            className="rounded-sm text-xs font-medium text-indigo-400 underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500"
          >
            Open System
          </Link>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="CPU" variant="primary">
          <p className={`mb-1 text-3xl font-semibold ${LEVEL_TEXT[levelFor(data.cpu.cpu_percent)]}`}>
            {formatPercent(data.cpu.cpu_percent)}
          </p>
          <p className="mb-4 text-xs text-slate-500">
            {data.cpu.cores} cores · load {data.cpu.load_average['1m']} / {data.cpu.load_average['5m']} /{' '}
            {data.cpu.load_average['15m']}
          </p>
          <CoreUsage cores={cpuData} />
        </Card>
        <Card title="Memory">
          <div className="space-y-6">
            <UsageBar
              label="RAM"
              used={data.memory.used_bytes}
              total={data.memory.total_bytes}
              percent={data.memory.used_percent}
            />
            <UsageBar
              label="Swap"
              used={data.memory.swap_total_bytes - data.memory.swap_free_bytes}
              total={data.memory.swap_total_bytes}
              percent={
                data.memory.swap_total_bytes > 0
                  ? ((data.memory.swap_total_bytes - data.memory.swap_free_bytes) / data.memory.swap_total_bytes) * 100
                  : 0
              }
            />
          </div>
        </Card>
        <Card title="Disk">
          <UsageBar
            label="Root filesystem"
            used={data.disk.used_bytes}
            total={data.disk.total_bytes}
            percent={data.disk.used_percent}
          />
          {data.disk.partitions.length === 0 ? (
            <div className="mt-5">
              <EmptyState title="No partitions reported." hint="The agent could not read the mount table. Check the System page." />
            </div>
          ) : (
            <div className="mt-5">
              <PagedList
                items={data.disk.partitions}
                render={(partition) => (
                  <li key={partition.mountpoint} className="flex justify-between gap-3 text-xs">
                    <span className="truncate font-mono text-slate-400">{partition.mountpoint}</span>
                    <span className={LEVEL_TEXT[levelFor(partition.used_percent)]}>
                      {formatPercent(partition.used_percent)}
                    </span>
                  </li>
                )}
              />
            </div>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Network interfaces">
          {data.network.interfaces.length === 0 ? (
            <EmptyState title="No interfaces reported." hint="The agent returned an empty interface list. Check that dasher-agent is running." />
          ) : (
            <PagedList
              items={data.network.interfaces}
              render={(interfaceItem) => (
                <li key={interfaceItem.name} className="flex justify-between border-b border-slate-800 pb-2 last:border-b-0">
                  <span className="font-mono text-slate-200">{interfaceItem.name}</span>
                  <span className="text-slate-500">{interfaceItem.state}</span>
                </li>
              )}
            />
          )}
        </Card>
        <Card title="Recent activity">
          {data.recent_activities.length === 0 ? (
            <EmptyState title="No activity recorded yet." hint="Administrative actions will appear here as they happen." />
          ) : (
            <PagedList
              items={data.recent_activities}
              render={(entry) => (
                <li key={entry.id} className="flex justify-between gap-3 border-b border-slate-800 pb-2 last:border-b-0">
                  <span className="truncate text-slate-200">{entry.action}</span>
                  <span className={entry.result === 'success' ? 'shrink-0 text-emerald-400' : 'shrink-0 text-rose-400'}>
                    {entry.result}
                  </span>
                </li>
              )}
            />
          )}
        </Card>
      </div>
    </div>
  );
}
