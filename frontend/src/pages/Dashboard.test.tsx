import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import DashboardPage from './Dashboard';

vi.mock('../services/api', () => ({
  api: {
    overview: vi.fn(),
  },
}));

const overview = {
  hostname: 'dasher-test',
  os: 'Debian 13',
  kernel: '6.12.0',
  cpu: { cpu_percent: 12, cores: 1, load_average: { '1m': 0.1, '5m': 0.2, '15m': 0.3 }, per_cpu: [{ cpu: 'cpu0', percent: 12 }] },
  memory: {
    total_bytes: 1024,
    available_bytes: 512,
    used_bytes: 512,
    free_bytes: 512,
    buffers_bytes: 0,
    cached_bytes: 0,
    swap_total_bytes: 0,
    swap_free_bytes: 0,
    used_percent: 50,
  },
  disk: { total_bytes: 2048, used_bytes: 1024, free_bytes: 1024, used_percent: 50, partitions: [] },
  network: { interfaces: [], routes: [], resolvers: [] },
  uptime: { uptime_seconds: 60, uptime: '1 minute' },
  services: [{ name: 'kea-dhcp4.service', load: 'loaded', active: 'inactive', sub: 'dead', description: 'Kea' }],
  recent_activities: [],
};

function renderPage(page: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{page}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(api.overview).mockResolvedValue(overview as never);
});

describe('Dashboard', () => {
  it('degrades health when a service is inactive and summarizes it briefly', async () => {
    renderPage(<DashboardPage />);
    expect(await screen.findByText('Degraded')).toBeTruthy();
    expect(screen.getByText('1 of 1 service inactive. Full detail on the System page.')).toBeTruthy();
    // The full service list lives on the System page, not here.
    expect(screen.queryByText('kea-dhcp4.service inactive')).toBeNull();
    expect(screen.getByRole('link', { name: 'Open System' })).toBeTruthy();
  });

  it('renders empty states for interfaces, partitions and activity', async () => {
    renderPage(<DashboardPage />);
    expect(await screen.findByText('No interfaces reported.')).toBeTruthy();
    expect(screen.getByText('No partitions reported.')).toBeTruthy();
    expect(screen.getByText('No activity recorded yet.')).toBeTruthy();
    expect(screen.getByText(/Check that dasher-agent is running/)).toBeTruthy();
  });

  it('reports unhealthy when a metric crosses the threshold', async () => {
    vi.mocked(api.overview).mockResolvedValue({
      ...overview,
      services: [],
      cpu: { ...overview.cpu, cpu_percent: 95 },
    } as never);
    renderPage(<DashboardPage />);
    expect(await screen.findByText('Unhealthy')).toBeTruthy();
    expect(screen.getByText('No services reported by the agent.')).toBeTruthy();
  });

  it('paginates long interface lists at 10 per page', async () => {
    const interfaces = Array.from({ length: 12 }, (_, index) => ({
      name: `eth${index}`,
      state: 'up',
      mac: '00:00:00:00:00:00',
      addresses: [],
    }));
    vi.mocked(api.overview).mockResolvedValue({
      ...overview,
      services: [],
      network: { interfaces, routes: [], resolvers: [] },
    } as never);
    renderPage(<DashboardPage />);
    expect(await screen.findByText('eth0')).toBeTruthy();
    expect(screen.getByText('eth9')).toBeTruthy();
    expect(screen.queryByText('eth10')).toBeNull();
    expect(screen.getByText('Page 1 of 2')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('eth10')).toBeTruthy();
    expect(screen.queryByText('eth0')).toBeNull();
    expect(screen.getByText('Page 2 of 2')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Next' }) as HTMLButtonElement).disabled).toBe(true);
  });
});
