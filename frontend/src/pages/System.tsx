import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { Pager, PAGE_SIZE } from '../components/Pager';
import { ErrorState, Loading } from '../components/Status';
import { api } from '../services/api';
import { formatBytes, formatPercent } from '../utils/format';

function PagedTable({ headers, rows, empty }: { headers: string[]; rows: Array<Array<string | number>>; empty: string }) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const current = Math.min(page, pages - 1);
  const visible = rows.slice(current * PAGE_SIZE, current * PAGE_SIZE + PAGE_SIZE);
  if (rows.length === 0) {
    return <p className="text-sm text-slate-500">{empty}</p>;
  }
  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase text-slate-500">
            <tr>
              {headers.map((header, index) => (
                <th key={index} className="pb-3">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((cells, index) => (
              <tr key={current * PAGE_SIZE + index} className="border-t border-slate-800">
                {cells.map((cell, cellIndex) => (
                  <td key={cellIndex} className={cellIndex === 0 ? 'py-2 pr-4 text-slate-200' : 'py-2 pr-4 text-slate-400'}>
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pager page={current} pages={pages} onPage={setPage} />
    </>
  );
}

export default function SystemPage() {
  const cpu = useQuery({ queryKey: ['cpu'], queryFn: api.cpu });
  const memory = useQuery({ queryKey: ['memory'], queryFn: api.memory });
  const disk = useQuery({ queryKey: ['disk'], queryFn: api.disk });
  const uptime = useQuery({ queryKey: ['uptime'], queryFn: api.uptime });
  const services = useQuery({ queryKey: ['services'], queryFn: api.services });
  const network = useQuery({ queryKey: ['network'], queryFn: api.network });

  const queries = [cpu, memory, disk, uptime, services, network];
  if (queries.some((query) => query.isPending)) {
    return <Loading label="Loading system metrics…" />;
  }
  const failed = queries.find((query) => query.error instanceof Error);
  if (failed?.error instanceof Error) {
    return <ErrorState message={failed.error.message} />;
  }

  const serviceRows =
    services.data?.services.map((service) => [service.name, service.load, service.active, service.sub, service.description]) ?? [];
  const partitionRows =
    disk.data?.partitions.map((partition) => [
      partition.mountpoint,
      partition.device,
      partition.filesystem,
      `${formatBytes(partition.used_bytes)} / ${formatBytes(partition.total_bytes)} (${formatPercent(partition.used_percent)})`,
    ]) ?? [];
  const coreRows = cpu.data?.per_cpu.map((core) => [core.cpu, formatPercent(core.percent)]) ?? [];
  const interfaceRows =
    network.data?.interfaces.map((interfaceItem) => [
      interfaceItem.name,
      interfaceItem.state,
      interfaceItem.addresses.map((address) => `${address.address}/${address.prefixlen}`).join(', ') || '-',
      interfaceItem.mac || '-',
      interfaceItem.rx_bytes !== undefined ? formatBytes(interfaceItem.rx_bytes) : '-',
      interfaceItem.tx_bytes !== undefined ? formatBytes(interfaceItem.tx_bytes) : '-',
    ]) ?? [];
  const routeRows =
    network.data?.routes.map((route) => [
      route.destination,
      route.gateway || '-',
      route.interface,
      route.metric.toString(),
      route.is_default ? 'default' : '',
    ]) ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">System</h1>
        <p className="mt-1 text-sm text-slate-400">Live resource usage and service status.</p>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-md border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-400">Uptime</p>
          <p className="mt-2 text-lg text-white font-mono">{uptime.data?.uptime}</p>
        </div>
        <div className="rounded-md border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-400">CPU</p>
          <p className="mt-2 text-lg text-white font-mono">{formatPercent(cpu.data?.cpu_percent ?? 0)}</p>
          <p className="text-xs text-slate-500">{cpu.data?.cores} cores</p>
        </div>
        <div className="rounded-md border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-400">Memory</p>
          <p className="mt-2 text-lg text-white font-mono">{formatPercent(memory.data?.used_percent ?? 0)}</p>
          <p className="text-xs text-slate-500">{formatBytes(memory.data?.used_bytes ?? 0)} used</p>
        </div>
        <div className="rounded-md border border-slate-800 bg-slate-900 p-5">
          <p className="text-xs uppercase tracking-wide text-slate-400">Disk</p>
          <p className="mt-2 text-lg text-white font-mono">{formatPercent(disk.data?.used_percent ?? 0)}</p>
          <p className="text-xs text-slate-500">{formatBytes(disk.data?.total_bytes ?? 0)} total</p>
        </div>
      </section>

      <Card title="Services">
        <PagedTable
          headers={['Unit', 'Load', 'Active', 'Sub', 'Description']}
          rows={serviceRows}
          empty="No services reported by the agent."
        />
      </Card>

      <Card title="CPU cores">
        <PagedTable headers={['Core', 'Usage']} rows={coreRows} empty="No per-core data reported." />
      </Card>

      <Card title="Filesystems">
        <PagedTable
          headers={['Mountpoint', 'Device', 'Type', 'Usage']}
          rows={partitionRows}
          empty="No partitions reported."
        />
      </Card>

      <Card title="Network interfaces">
        <PagedTable
          headers={['Interface', 'State', 'Addresses', 'MAC', 'Received', 'Sent']}
          rows={interfaceRows}
          empty="No interfaces reported."
        />
      </Card>

      <Card title="Routes">
        <PagedTable
          headers={['Destination', 'Gateway', 'Interface', 'Metric', '']}
          rows={routeRows}
          empty="No routes reported."
        />
        {network.data?.resolvers.length ? (
          <p className="mt-3 text-xs text-slate-500">Resolvers: {network.data.resolvers.join(', ')}</p>
        ) : null}
      </Card>
    </div>
  );
}
