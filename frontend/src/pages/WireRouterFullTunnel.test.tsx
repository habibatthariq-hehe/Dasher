import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import WireRouterFullTunnelPage from './WireRouterFullTunnel';
import { api } from '../services/api';

vi.mock('../services/api', () => ({
  api: {
    wirerouterStatus: vi.fn(),
    wirerouterInterfaces: vi.fn(),
    wirerouterSettings: vi.fn(),
    updateWireRouterSettings: vi.fn(),
    createWireRouterClientProfile: vi.fn(),
  },
}));

vi.mock('../hooks/useAuth', () => ({ useAuth: () => ({ user: { role: 'Administrator', username: 'u' }, loading: false }) }));

vi.mock('qrcode', () => ({
  default: { toDataURL: vi.fn().mockResolvedValue('data:image/png;base64,fakeqr') },
}));

const iface = {
  interface_id: 'wg0', name: 'wg0', core_id: 'h', state: 'up', listen_port: 51820, address: '10.8.0.1/24',
  private_key_status: 'present', public_key: 'B'.repeat(43) + '=', mtu: 1420, peer_count: 0, rx_bytes: 0, tx_bytes: 0,
  routing_enabled: true, nat6: false, boot_persistent: true, routes: [], egress_ip: '203.0.113.10',
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><WireRouterFullTunnelPage /></QueryClientProvider>);
}

describe('WireRouterFullTunnel profiles', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.wirerouterStatus).mockResolvedValue({ available: true, reason: null } as never);
    vi.mocked(api.wirerouterInterfaces).mockResolvedValue({ interfaces: [iface as never] });
    vi.mocked(api.wirerouterSettings).mockResolvedValue({
      endpoint: '203.0.113.10:51820', dns_primary: '10.8.0.1', dns_secondary: null, dns_forwarders: [],
    } as never);
  });

  it('creates a full tunnel client profile with NAT keepalive default', async () => {
    vi.mocked(api.createWireRouterClientProfile).mockResolvedValue({
      peer_public_key: 'B'.repeat(43) + '=',
      tunnel_addresses: ['10.8.0.2/32'],
      client_config: '[Interface]\nPrivateKey = SECRET\nAddress = 10.8.0.2/32\n\n[Peer]\nPublicKey = B\nEndpoint = 203.0.113.10:51820\nAllowedIPs = 0.0.0.0/0\nPersistentKeepalive = 25\n',
      mode: 'full',
    } as never);
    renderPage();
    fireEvent.change(await screen.findByLabelText('Profile name'), { target: { value: 'phone' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create client profile' }));
    await waitFor(() => expect(api.createWireRouterClientProfile).toHaveBeenCalledWith(expect.objectContaining({
      interface_id: 'wg0', name: 'phone', mode: 'full', behind_nat: true,
    })));
    expect(await screen.findByRole('button', { name: 'Download client config' })).toBeTruthy();
    expect(await screen.findByAltText('Client config QR code')).toBeTruthy();
    expect(screen.getByText(/10\.8\.0\.2\/32/)).toBeTruthy();
  });
});
