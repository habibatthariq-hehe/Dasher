import { Card } from '../components/Ui';
import { EmptyState } from '../components/WireRouter';

export default function WireRouterFullTunnelPage() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Full Tunnel</h1>
        <p className="mt-1 text-sm text-slate-400">Split tunnel, full tunnel, and kill-switch policy configuration.</p>
      </header>

      <Card title="Tunnel Mode" subtitle="Initial supported HA mode: Active-Standby">
        <div className="space-y-3">
          <label className="block text-sm">
            <span className="text-slate-300">Mode</span>
            <select className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-600 focus:outline-none">
              <option value="disabled">Disabled</option>
              <option value="split">Split Tunnel</option>
              <option value="full">Full Tunnel</option>
            </select>
          </label>
          <p className="text-xs text-slate-500">
            Active-Active behavior is not implemented unless the backend explicitly supports it.
          </p>
        </div>
      </Card>

      <EmptyState message="Full Tunnel configuration endpoints are not yet implemented in the backend." />
    </div>
  );
}