import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import WireRouterRoutingPage from './WireRouterRouting';
import { api } from '../services/api';

vi.mock('../services/api', () => ({
  api: {
    wirerouterRoutes: vi.fn(),
    wirerouterInterfaces: vi.fn(),
    updateWireRouterInterface: vi.fn(),
  },
}));

vi.mock('../hooks/useAuth', () => ({ useAuth: () => ({ user: { role: 'Administrator', username: 'u' }, loading: false }) }));

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><WireRouterRoutingPage /></QueryClientProvider>);
}

describe('WireRouterRouting managed routes', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.wirerouterRoutes).mockResolvedValue({
      routes: [{
        route_id: 'wg0:192.168.30.0/24:0', destination: '192.168.30.0/24', gateway: null,
        interface: 'wg0', core_id: 'h', metric: 0, state: 'active', is_primary: false, managed: true,
      } as never],
    });
    vi.mocked(api.wirerouterInterfaces).mockResolvedValue({
      interfaces: [{
        interface_id: 'wg0', name: 'wg0', core_id: 'h', state: 'up', listen_port: 51820, address: '10.8.0.1/24',
        private_key_status: 'present', public_key: null, mtu: 1420, peer_count: 0, rx_bytes: 0, tx_bytes: 0,
        routing_enabled: true, nat6: false, boot_persistent: true, routes: ['192.168.30.0/24'], egress_ip: null,
      } as never, {
        interface_id: 'wg2', name: 'wg2', core_id: 'h', state: 'down', listen_port: 51822, address: '10.10.0.1/24',
        private_key_status: 'present', public_key: null, mtu: 1420, peer_count: 0, rx_bytes: 0, tx_bytes: 0,
        routing_enabled: false, nat6: false, boot_persistent: true, routes: [], egress_ip: null,
      } as never],
    });
  });

  it('offers only routing-enabled interfaces in the route form', async () => {
    renderPage();
    const select = await screen.findByLabelText('Route interface');
    const optionLabels = Array.from(select.querySelectorAll('option')).map((o) => o.textContent);
    expect(optionLabels).toContain('wg0');
    expect(optionLabels).not.toContain('wg2');
  });

  it('deletes a managed route via interface update', async () => {
    vi.mocked(api.updateWireRouterInterface).mockResolvedValue({} as never);
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Delete managed route 192.168.30.0/24' }));
    await waitFor(() => expect(api.updateWireRouterInterface).toHaveBeenCalledWith('wg0', expect.objectContaining({ routes: [] })));
  });
});
