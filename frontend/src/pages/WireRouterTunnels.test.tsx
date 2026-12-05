import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import WireRouterTunnelsPage from './WireRouterTunnels';
import { api } from '../services/api';

vi.mock('../services/api', () => ({
  api: {
    wirerouterTunnels: vi.fn(),
    wirerouterPeers: vi.fn(),
    createWireRouterPeer: vi.fn(),
    updateWireRouterPeer: vi.fn(),
    deleteWireRouterPeer: vi.fn(),
  },
}));

let role = 'Administrator';
vi.mock('../hooks/useAuth', () => ({ useAuth: () => ({ user: { role, username: 'u' }, loading: false }) }));

const KEY_B = 'B'.repeat(43) + '=';
const tunnel = { tunnel_id: 'tunnel-wg0', name: 'wg0', core_id: 'h', state: 'active', local_interface: 'wg0', remote_endpoint: null, peers: [], rx_bytes: 0, tx_bytes: 0, last_handshake: null };
const peer = { peer_id: KEY_B, name: 'peer', tunnel_id: 'tunnel-wg0', public_key: KEY_B, endpoint: null, allowed_ips: ['10.0.0.2/32'], persistent_keepalive: null, state: 'never_connected', last_handshake: null, rx_bytes: 0, tx_bytes: 0, routes: ['10.0.0.2/32'] };

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><WireRouterTunnelsPage /></QueryClientProvider>);
}

describe('WireRouterTunnels peer CRUD', () => {
  beforeEach(() => {
    vi.clearAllMocks(); role = 'Administrator';
    vi.mocked(api.wirerouterTunnels).mockResolvedValue({ tunnels: [tunnel as never] });
    vi.mocked(api.wirerouterPeers).mockResolvedValue({ peers: [peer as never] });
  });

  it('renders, never shows preshared key', async () => {
    renderPage();
    expect((await screen.findAllByText('wg0')).length).toBeGreaterThan(0);
    expect(document.body.textContent?.toLowerCase()).not.toContain('presharedkey');
  });

  it('add peer', async () => {
    vi.mocked(api.createWireRouterPeer).mockResolvedValue(peer as never);
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Add peer' }));
    fireEvent.change(screen.getByLabelText('Public key'), { target: { value: KEY_B } });
    fireEvent.change(screen.getByLabelText('Allowed IPs'), { target: { value: '10.0.0.2/32' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Add peer' })[1]);
    await waitFor(() => expect(api.createWireRouterPeer).toHaveBeenCalledWith('wg0', expect.objectContaining({ public_key: KEY_B, allowed_ips: ['10.0.0.2/32'] })));
  });

  it('edit + save peer', async () => {
    vi.mocked(api.updateWireRouterPeer).mockResolvedValue(peer as never);
    renderPage();
    fireEvent.click(await screen.findByText('Edit peer'));
    fireEvent.change(screen.getByLabelText('Endpoint'), { target: { value: 'h:1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save peer' }));
    await waitFor(() => expect(api.updateWireRouterPeer).toHaveBeenCalledWith('wg0', KEY_B, expect.objectContaining({ endpoint: 'h:1' })));
  });

  it('remove peer with confirm', async () => {
    vi.mocked(api.deleteWireRouterPeer).mockResolvedValue({ peer_id: KEY_B, deleted: true });
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    renderPage();
    fireEvent.click(await screen.findByText('Remove peer'));
    await waitFor(() => expect(api.deleteWireRouterPeer).toHaveBeenCalledWith('wg0', KEY_B));
  });

  it('Viewer cannot manage', async () => {
    role = 'Viewer';
    renderPage();
    expect((await screen.findAllByText('wg0')).length).toBeGreaterThan(0);
    expect(screen.queryByText('Add peer')).toBeNull();
    expect(screen.queryByText('Edit peer')).toBeNull();
    expect(screen.queryByText('Remove peer')).toBeNull();
  });
});
