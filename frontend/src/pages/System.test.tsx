import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import type { ReactElement } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import SystemPage from './System';

vi.mock('../services/api', () => ({
  api: {
    cpu: vi.fn(),
    memory: vi.fn(),
    disk: vi.fn(),
    uptime: vi.fn(),
    services: vi.fn(),
    network: vi.fn(),
  },
}));

const services = Array.from({ length: 12 }, (_, index) => ({
  name: `svc-${index}.service`,
  load: 'loaded',
  active: 'active',
  sub: 'running',
  description: `Service ${index}`,
}));

function renderPage(page: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{page}</QueryClientProvider>);
}

beforeEach(() => {
  vi.mocked(api.cpu).mockResolvedValue({
    cpu_percent: 10,
    cores: 1,
    load_average: { '1m': 0, '5m': 0, '15m': 0 },
    per_cpu: [{ cpu: 'cpu0', percent: 10 }],
  } as never);
  vi.mocked(api.memory).mockResolvedValue({
    total_bytes: 100,
    available_bytes: 50,
    used_bytes: 50,
    free_bytes: 50,
    buffers_bytes: 0,
    cached_bytes: 0,
    swap_total_bytes: 0,
    swap_free_bytes: 0,
    used_percent: 50,
  } as never);
  vi.mocked(api.disk).mockResolvedValue({
    total_bytes: 100,
    used_bytes: 50,
    free_bytes: 50,
    used_percent: 50,
    partitions: [],
  } as never);
  vi.mocked(api.uptime).mockResolvedValue({ uptime_seconds: 60, uptime: '1 minute' } as never);
  vi.mocked(api.services).mockResolvedValue({ services } as never);
  vi.mocked(api.network).mockResolvedValue({ interfaces: [], routes: [], resolvers: ['1.1.1.1'] } as never);
});

describe('System', () => {
  it('pages the services table at 10 rows', async () => {
    renderPage(<SystemPage />);
    expect(await screen.findByText('svc-0.service')).toBeTruthy();
    expect(screen.getByText('svc-9.service')).toBeTruthy();
    expect(screen.queryByText('svc-10.service')).toBeNull();
    expect(screen.getByText('Page 1 of 2')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('svc-10.service')).toBeTruthy();
    expect(screen.queryByText('svc-0.service')).toBeNull();
  });

  it('shows empty states and resolvers when there is no data', async () => {
    vi.mocked(api.services).mockResolvedValue({ services: [] } as never);
    renderPage(<SystemPage />);
    expect(await screen.findByText('No services reported by the agent.')).toBeTruthy();
    expect(screen.getByText('No interfaces reported.')).toBeTruthy();
    expect(screen.getByText('No routes reported.')).toBeTruthy();
    expect(screen.getByText('Resolvers: 1.1.1.1')).toBeTruthy();
  });
});
