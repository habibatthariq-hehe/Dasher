import { Card } from '../components/Ui';
import { EmptyState } from '../components/WireRouter';

export default function WireRouterPrivateDNSPage() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Private DNS</h1>
        <p className="mt-1 text-sm text-slate-400">Internal zones, DNS records, forwarders, and split-horizon configuration.</p>
      </header>

      <Card title="DNS Configuration" subtitle="Recommended default: Hybrid DNS">
        <div className="space-y-3">
          <label className="block text-sm">
            <span className="text-slate-300">Mode</span>
            <select className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-600 focus:outline-none">
              <option value="hybrid">Hybrid DNS</option>
              <option value="split">Split Horizon</option>
            </select>
          </label>
          <p className="text-xs text-slate-500">
            An unrestricted public DNS resolver is not exposed.
          </p>
        </div>
      </Card>

      <EmptyState message="Private DNS configuration endpoints are not yet implemented in the backend." />
    </div>
  );
}