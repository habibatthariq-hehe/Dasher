import { useQuery } from '@tanstack/react-query';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import { formatBytes, formatPercent } from '../utils/format';

export default function SystemPage() {
  const cpu = useQuery({ queryKey: ['cpu'], queryFn: api.cpu });
  const memory = useQuery({ queryKey: ['memory'], queryFn: api.memory });
  const disk = useQuery({ queryKey: ['disk'], queryFn: api.disk });
  const uptime = useQuery({ queryKey: ['uptime'], queryFn: api.uptime });
  const services = useQuery({ queryKey: ['services'], queryFn: api.services });

  const queries = [cpu, memory, disk, uptime, services];
  if (queries.some((query) => query.isPending)) {
    return <Loading label="Loading system metrics…" />;
  }
  const failed = queries.find((query) => query.error instanceof Error);
  if (failed?.error instanceof Error) {
    return <ErrorState message={failed.error.message} />;
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">System</h1>
        <p className="mt-1 text-sm text-slate-400">Live resource usage and service status.</p>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-500">Uptime</p>
          <p className="mt-2 text-lg text-white">{uptime.data?.uptime}</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-500">CPU</p>
          <p className="mt-2 text-lg text-white">{formatPercent(cpu.data?.cpu_percent ?? 0)}</p>
          <p className="text-xs text-slate-500">{cpu.data?.cores} cores</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-500">Memory</p>
          <p className="mt-2 text-lg text-white">{formatPercent(memory.data?.used_percent ?? 0)}</p>
          <p className="text-xs text-slate-500">{formatBytes(memory.data?.used_bytes ?? 0)} used</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-500">Disk</p>
          <p className="mt-2 text-lg text-white">{formatPercent(disk.data?.used_percent ?? 0)}</p>
          <p className="text-xs text-slate-500">{formatBytes(disk.data?.total_bytes ?? 0)} total</p>
        </div>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-400">Services</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Unit</th>
                <th className="pb-3">Load</th>
                <th className="pb-3">Active</th>
                <th className="pb-3">Sub</th>
                <th className="pb-3">Description</th>
              </tr>
            </thead>
            <tbody>
              {services.data?.services.map((service) => (
                <tr key={service.name} className="border-t border-slate-800">
                  <td className="py-2 pr-4 text-slate-200">{service.name}</td>
                  <td className="py-2 pr-4 text-slate-400">{service.load}</td>
                  <td className="py-2 pr-4 text-slate-400">{service.active}</td>
                  <td className="py-2 pr-4 text-slate-400">{service.sub}</td>
                  <td className="py-2 text-slate-500">{service.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-400">Filesystems</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="pb-3">Mountpoint</th>
                <th className="pb-3">Device</th>
                <th className="pb-3">Type</th>
                <th className="pb-3">Usage</th>
              </tr>
            </thead>
            <tbody>
              {disk.data?.partitions.map((partition) => (
                <tr key={partition.mountpoint} className="border-t border-slate-800">
                  <td className="py-2 pr-4 text-slate-200">{partition.mountpoint}</td>
                  <td className="py-2 pr-4 text-slate-400">{partition.device}</td>
                  <td className="py-2 pr-4 text-slate-400">{partition.filesystem}</td>
                  <td className="py-2 text-slate-400">
                    {formatBytes(partition.used_bytes)} / {formatBytes(partition.total_bytes)} (
                    {formatPercent(partition.used_percent)})
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
