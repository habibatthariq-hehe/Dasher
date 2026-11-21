import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { ReactNode } from 'react';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import { formatBytes, formatPercent } from '../utils/format';

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-5">
      <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-400">{title}</h2>
      {children}
    </section>
  );
}

function UsageBar({ label, used, total, percent }: { label: string; used: number; total: number; percent: number }) {
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-sm">
        <span className="text-slate-300">{label}</span>
        <span className="text-slate-400">{formatPercent(percent)}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-800">
        <div className="h-full bg-indigo-500" style={{ width: `${Math.min(Math.max(percent, 0), 100)}%` }} />
      </div>
      <p className="text-xs text-slate-500">
        {formatBytes(used)} of {formatBytes(total)}
      </p>
    </div>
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

  const cpuData = data.cpu.per_cpu.map((core) => ({
    name: core.cpu.replace('cpu', ''),
    percent: core.percent,
  }));

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Dashboard</h1>
        <p className="mt-1 text-sm text-slate-400">
          {data.hostname} · {data.os} · kernel {data.kernel} · up {data.uptime.uptime}
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="CPU">
          <p className="mb-4 text-3xl font-semibold text-white">{formatPercent(data.cpu.cpu_percent)}</p>
          <p className="mb-4 text-xs text-slate-500">
            {data.cpu.cores} cores · load {data.cpu.load_average['1m']} / {data.cpu.load_average['5m']} /{' '}
            {data.cpu.load_average['15m']}
          </p>
          <div className="h-40">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={cpuData}>
                <CartesianGrid stroke="#1e293b" vertical={false} />
                <XAxis dataKey="name" stroke="#64748b" tick={{ fontSize: 10 }} />
                <YAxis domain={[0, 100]} stroke="#64748b" tick={{ fontSize: 10 }} />
                <Tooltip />
                <Bar dataKey="percent" fill="#6366f1" />
              </BarChart>
            </ResponsiveContainer>
          </div>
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
          <ul className="mt-5 space-y-2 text-xs text-slate-400">
            {data.disk.partitions.slice(0, 5).map((partition) => (
              <li key={partition.mountpoint} className="flex justify-between gap-3">
                <span className="truncate">{partition.mountpoint}</span>
                <span>{formatPercent(partition.used_percent)}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Network interfaces">
          <ul className="space-y-2 text-sm">
            {data.network.interfaces.map((interfaceItem) => (
              <li key={interfaceItem.name} className="flex justify-between border-b border-slate-800 pb-2">
                <span className="text-slate-200">{interfaceItem.name}</span>
                <span className="text-slate-500">{interfaceItem.state}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Recent activity">
          {data.recent_activities.length === 0 ? (
            <p className="text-sm text-slate-500">No activity recorded yet.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {data.recent_activities.map((entry) => (
                <li key={entry.id} className="flex justify-between border-b border-slate-800 pb-2">
                  <span className="text-slate-200">{entry.action}</span>
                  <span className="text-slate-500">{entry.result}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
