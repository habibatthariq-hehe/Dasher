import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import DnsPage from './Dns';

vi.mock('../services/api', () => ({
  api: {
    dnsStatus: vi.fn(),
    dnsZones: vi.fn(),
    dnsZone: vi.fn(),
    dnsCalculate: vi.fn(),
    dnsCreateZone: vi.fn(),
    dnsApply: vi.fn(),
    dnsPreviewRecord: vi.fn(),
    dnsZoneAdoptionToken: vi.fn(),
    dnsRecordAdoptionToken: vi.fn(),
    dnsDeleteZone: vi.fn(),
    dnsDeleteRecord: vi.fn(),
  },
}));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DnsPage />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.dnsStatus).mockResolvedValue({
    backend: 'BIND9',
    installed: true,
    active: true,
    version: '9.18',
    checkzone_available: true,
  } as never);
  vi.mocked(api.dnsZones).mockResolvedValue({ zones: [{ name: 'example.com', declared_in_named_conf: true }] } as never);
  vi.mocked(api.dnsZone).mockResolvedValue({ zone: 'example.com', origin: 'example.com.', serial: 1, records: [] } as never);
  vi.mocked(api.dnsCalculate).mockResolvedValue({ reverse_zone: '20.10.in-addr.arpa', network: '10.20.0.0/24' } as never);
});

describe('DNS zone creation', () => {
  it('rejects an existing zone name without calling the backend', async () => {
    renderPage();
    const input = await screen.findByPlaceholderText('example.com');
    fireEvent.change(input, { target: { value: 'example.com' } });
    expect(screen.getByText('This zone already exists.')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Preview new zone' }) as HTMLButtonElement).disabled).toBe(true);
    expect(api.dnsCreateZone).not.toHaveBeenCalled();
  });

  it('rejects a malformed zone name', async () => {
    renderPage();
    const input = await screen.findByPlaceholderText('example.com');
    fireEvent.change(input, { target: { value: 'not a zone' } });
    expect(screen.getByText(/Enter a forward zone name like example.com/)).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Preview new zone' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('previews then applies a new zone', async () => {
    vi.mocked(api.dnsCreateZone).mockResolvedValue({ zone: 'lab.example', candidate_id: 'cand-1', preview: 'x', validation: { valid: true, message: '' } } as never);
    vi.mocked(api.dnsApply).mockResolvedValue({ applied: true } as never);
    renderPage();
    const input = await screen.findByPlaceholderText('example.com');
    fireEvent.change(input, { target: { value: 'lab.example' } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview new zone' }));
    await waitFor(() => expect(api.dnsCreateZone).toHaveBeenCalledWith('lab.example'));
    expect(await screen.findByText(/was generated and staged/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Apply zone' }));
    await waitFor(() => expect(api.dnsApply).toHaveBeenCalledWith('lab.example', 'cand-1'));
  });

  it('passes the TTL from the form to the record preview', async () => {
    vi.mocked(api.dnsPreviewRecord).mockResolvedValue({ candidate_id: 'cand-2', preview: 'x', diff: null, validation: { valid: true, message: '' } } as never);
    renderPage();
    const valueInput = await screen.findByPlaceholderText('192.0.2.10');
    fireEvent.change(valueInput, { target: { value: '192.0.2.20' } });
    fireEvent.change(screen.getByLabelText('TTL (seconds)'), { target: { value: '300' } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview change' }));
    await waitFor(() =>
      expect(api.dnsPreviewRecord).toHaveBeenCalledWith(
        'example.com',
        expect.objectContaining({ name: 'www', record_type: 'A', value: '192.0.2.20', ttl: 300 }),
      ),
    );
  });

  it('shows a backend error and keeps the form usable', async () => {
    vi.mocked(api.dnsCreateZone).mockRejectedValue(new Error('agent unavailable'));
    renderPage();
    const input = await screen.findByPlaceholderText('example.com');
    fireEvent.change(input, { target: { value: 'lab.example' } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview new zone' }));
    expect(await screen.findByText('agent unavailable')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Preview new zone' })).toBeTruthy();
  });
});
