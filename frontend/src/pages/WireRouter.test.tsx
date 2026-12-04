import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactElement } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import WireRouterDashboardPage from './WireRouterDashboard';
import WireRouterTopologyPage from './WireRouterTopology';

vi.mock('../services/api', () => ({
  api: {
    wirerouterDashboard: vi.fn(),
    wirerouterTopology: vi.fn(),
  },
}));

const dashboard = {
  total_cores: 1,
  online_cores: 1,
  offline_cores: 0,
  active_interfaces: 1,
  inactive_interfaces: 0,
  active_tunnels: 1,
  inactive_tunnels: 0,
  total_peers: 2,
  connected_peers: 2,
  rx_bytes: 1024,
  tx_bytes: 2048,
  dns_health: 'healthy',
  routing_health: 'healthy',
  inter_core_connectivity: 'unknown',
  alerts: [],
};

const topology = {
  topology_type: 'hub_spoke',
  nodes: [
    { node_id: 'node-a', label: 'node-a', type: 'core', state: 'online', x: 120, y: 300 },
    { node_id: 'peer-a', label: 'peer-a', type: 'peer', state: 'online', x: 420, y: 60 },
  ],
  links: [
    {
      link_id: 'link-a',
      source: 'node-a',
      target: 'peer-a',
      state: 'up',
      type: 'site_to_core',
    },
  ],
};

function renderPage(page: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{page}</QueryClientProvider>);
}

beforeEach(() => {
  vi.mocked(api.wirerouterDashboard).mockResolvedValue(dashboard as never);
  vi.mocked(api.wirerouterTopology).mockResolvedValue(topology as never);
});

describe('WireRouter dashboard', () => {
  it('renders backend traffic totals instead of a placeholder notice', async () => {
    renderPage(<WireRouterDashboardPage />);

    expect(await screen.findByText('WireRouter Overview')).toBeTruthy();
    expect(screen.getByText('1 online · 0 offline')).toBeTruthy();
    expect(screen.getByText('1,024 B')).toBeTruthy();
    expect(screen.getByText('2,048 B')).toBeTruthy();
    expect(screen.queryByText('View API contract status')).toBeNull();
    expect(screen.queryByText('No alerts.')).toBeTruthy();
  });

  it('retries a failed request from the error state', async () => {
    vi.mocked(api.wirerouterDashboard)
      .mockRejectedValueOnce(new Error('backend down'))
      .mockResolvedValueOnce(dashboard as never);
    renderPage(<WireRouterDashboardPage />);

    fireEvent.click(await screen.findByRole('button', { name: 'Retry' }));

    await waitFor(() => expect(api.wirerouterDashboard).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('WireRouter Overview')).toBeTruthy();
  });
});

describe('WireRouter topology', () => {
  it('zooms the graph with the visible controls', async () => {
    renderPage(<WireRouterTopologyPage />);

    expect(await screen.findByText('Network Topology')).toBeTruthy();
    const graph = document.querySelector('svg g[transform]');
    expect(graph?.getAttribute('transform')).toBe('scale(1)');

    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }));
    expect(graph?.getAttribute('transform')).toBe('scale(1.2)');

    fireEvent.click(screen.getByRole('button', { name: 'Zoom out' }));
    expect(graph?.getAttribute('transform')).toBe('scale(1)');
  });

  it('shows an empty topology as zero nodes and links in table view', async () => {
    vi.mocked(api.wirerouterTopology).mockResolvedValue({
      topology_type: 'custom',
      nodes: [],
      links: [],
    } as never);
    renderPage(<WireRouterTopologyPage />);

    expect(await screen.findByText('Network Topology')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Table' }));
    expect(screen.getByText('0 nodes')).toBeTruthy();
    expect(screen.getByText('0 links')).toBeTruthy();
  });
});
