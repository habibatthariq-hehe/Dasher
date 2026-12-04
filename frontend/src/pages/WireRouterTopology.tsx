import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Card } from '../components/Ui';
import { api } from '../services/api';
import {
  ErrorState as WRErrorState,
  LoadingState as WRLoadingState,
  StatusBadge,
} from '../components/WireRouter';
import type { WireRouterTopology } from '../types';

export default function WireRouterTopologyPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wirerouter-topology'],
    queryFn: api.wirerouterTopology,
  });
  const [viewMode, setViewMode] = useState<'graph' | 'table'>('graph');
  const [zoom, setZoom] = useState(1);

  if (isPending) return <WRLoadingState label="Loading topology…" />;
  if (error instanceof Error) return <WRErrorState message={error.message} />;
  if (!data) return <WRLoadingState label="Loading topology…" />;

  const topology = data as WireRouterTopology;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-white">Topology</h1>
        <p className="mt-1 text-sm text-slate-400">
          Interactive network topology view ({topology.topology_type.replace('_', ' ')}).
        </p>
      </header>

      <div className="flex items-center gap-2 text-xs">
        <span className="text-slate-500">View:</span>
        <button
          type="button"
          onClick={() => setViewMode('graph')}
          className={`min-h-[44px] px-3 rounded text-xs ${viewMode === 'graph' ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'}`}
        >
          Graph
        </button>
        <button
          type="button"
          onClick={() => setViewMode('table')}
          className={`px-2 py-1 rounded text-xs ${viewMode === 'table' ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'}`}
        >
          Table
        </button>
      </div>

      {viewMode === 'graph' ? (
        <Card title="Network Topology" subtitle="Nodes and links come from the backend snapshot. Zoom with the controls.">
          <div className="relative w-full h-[600px] rounded-md border border-slate-800 bg-slate-950 overflow-hidden">
            <svg
              className="w-full h-full"
              viewBox="0 0 800 600"
              role="img"
              aria-label="Network topology graph"
            >
              <defs>
                <marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto">
                  <path d="M0,0 L0,6 L9,3 Z" fill="#64748b" />
                </marker>
              </defs>
              <g transform={`scale(${zoom})`}>
              {topology.links.map((link) => {
                const source = topology.nodes.find((n) => n.node_id === link.source);
                const target = topology.nodes.find((n) => n.node_id === link.target);
                if (!source || !target) return null;
                const linkColor =
                  link.state === 'up' ? '#10b981' : link.state === 'down' ? '#ef4444' : '#f59e0b';
                return (
                  <line
                    key={link.link_id}
                    x1={source.x}
                    y1={source.y}
                    x2={target.x}
                    y2={target.y}
                    stroke={linkColor}
                    strokeWidth={2}
                    markerEnd="url(#arrow)"
                    aria-label={`${source.label} to ${target.label}: ${link.state}`}
                  />
                );
              })}
              {topology.nodes.map((node) => {
                const nodeColor =
                  node.state === 'online' ? '#10b981' : node.state === 'offline' ? '#ef4444' : '#f59e0b';
                return (
                  <g key={node.node_id}>
                    <circle
                      cx={node.x}
                      cy={node.y}
                      r={12}
                      fill="#1e293b"
                      stroke={nodeColor}
                      strokeWidth={2}
                    />
                    <text
                      x={node.x}
                      y={node.y + 4}
                      textAnchor="middle"
                      fill="#e2e8f0"
                      fontSize="10"
                      fontFamily="monospace"
                    >
                      {node.label}
                    </text>
                    <title>{node.label} - {node.state}</title>
                  </g>
                );
              })}
              </g>
            </svg>
            <div className="absolute top-4 right-4 flex flex-col gap-1">
              <button
                type="button"
                aria-label="Zoom in"
                onClick={() => setZoom((value) => Math.min(2, Math.round((value + 0.2) * 10) / 10))}
                disabled={zoom >= 2}
                className="w-11 h-11 rounded bg-slate-900 border border-slate-700 text-slate-300 text-sm flex items-center justify-center hover:text-white disabled:opacity-40 disabled:cursor-not-allowed"
              >
                +
              </button>
              <button
                type="button"
                aria-label="Zoom out"
                onClick={() => setZoom((value) => Math.max(0.6, Math.round((value - 0.2) * 10) / 10))}
                disabled={zoom <= 0.6}
                className="w-11 h-11 rounded bg-slate-900 border border-slate-700 text-slate-300 text-sm flex items-center justify-center hover:text-white disabled:opacity-40 disabled:cursor-not-allowed"
              >
                −
              </button>
            </div>
          </div>
        </Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Nodes" subtitle={`${topology.nodes.length} node${topology.nodes.length !== 1 ? 's' : ''}`}>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase text-slate-500">
                  <tr>
                    <th className="pb-3">Label</th>
                    <th className="pb-3">Type</th>
                    <th className="pb-3">State</th>
                  </tr>
                </thead>
                <tbody>
                  {topology.nodes.map((node) => (
                    <tr key={node.node_id} className="border-t border-slate-800">
                      <td className="py-2 pr-4 text-slate-200 font-mono">{node.label}</td>
                      <td className="py-2 pr-4 text-slate-400">{node.type}</td>
                      <td className="py-2 pr-4 text-slate-400">
                        <StatusBadge status={node.state} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="Links" subtitle={`${topology.links.length} link${topology.links.length !== 1 ? 's' : ''}`}>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase text-slate-500">
                  <tr>
                    <th className="pb-3">Source</th>
                    <th className="pb-3">Target</th>
                    <th className="pb-3">Type</th>
                    <th className="pb-3">State</th>
                  </tr>
                </thead>
                <tbody>
                  {topology.links.map((link) => (
                    <tr key={link.link_id} className="border-t border-slate-800">
                      <td className="py-2 pr-4 text-slate-400 font-mono text-xs">{link.source}</td>
                      <td className="py-2 pr-4 text-slate-400 font-mono text-xs">{link.target}</td>
                      <td className="py-2 pr-4 text-slate-400">{link.type}</td>
                      <td className="py-2 pr-4 text-slate-400">
                        <StatusBadge status={link.state} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}