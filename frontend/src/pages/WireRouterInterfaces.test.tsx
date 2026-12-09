import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import WireRouterInterfacesPage from './WireRouterInterfaces';
import { api } from '../services/api';

vi.mock('../services/api', () => ({
  api: {
    wirerouterInterfaces: vi.fn(),
    createWireRouterInterface: vi.fn(),
    updateWireRouterInterface: vi.fn(),
    deleteWireRouterInterface: vi.fn(),
    startWireRouterInterface: vi.fn(),
    stopWireRouterInterface: vi.fn(),
  },
}));

let role = 'Administrator';
vi.mock('../hooks/useAuth', () => ({ useAuth: () => ({ user: { role, username: 'u' }, loading: false }) }));

const iface = {
  interface_id: 'wg0', name: 'wg0', core_id: 'h', state: 'up', listen_port: 51820, address: '10.0.0.1/24',
  private_key_status: 'present', public_key: 'B'.repeat(43) + '=', mtu: 1420, peer_count: 0, rx_bytes: 0, tx_bytes: 0,
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><WireRouterInterfacesPage /></QueryClientProvider>);
}

describe('WireRouterInterfaces CRUD', () => {
  beforeEach(() => { vi.clearAllMocks(); role = 'Administrator'; vi.mocked(api.wirerouterInterfaces).mockResolvedValue({ interfaces: [iface as never] }); });

  it('renders interface, never shows private key', async () => {
    renderPage();
    expect(await screen.findByText('wg0')).toBeTruthy();
    expect(screen.queryByText(/private key =/i)).toBeNull();
    expect(document.body.textContent).not.toContain('AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=');
  });

  it('create interface', async () => {
    vi.mocked(api.createWireRouterInterface).mockResolvedValue(iface as never);
    renderPage();
    fireEvent.click(await screen.findByText('Create interface'));
    fireEvent.change(screen.getByLabelText('Interface name'), { target: { value: 'wg9' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(api.createWireRouterInterface).toHaveBeenCalledWith(expect.objectContaining({ name: 'wg9' })));
  });

  it('edit + save interface', async () => {
    vi.mocked(api.updateWireRouterInterface).mockResolvedValue(iface as never);
    renderPage();
    fireEvent.click(await screen.findByText('Edit'));
    fireEvent.change(screen.getByLabelText('Listen port'), { target: { value: '51821' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.updateWireRouterInterface).toHaveBeenCalledWith('wg0', expect.objectContaining({ listen_port: 51821 })));
  });

  it('delete interface with confirm', async () => {
    vi.mocked(api.deleteWireRouterInterface).mockResolvedValue({ interface_id: 'wg0', deleted: true });
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    renderPage();
    fireEvent.click(await screen.findByText('Delete'));
    await waitFor(() => expect(api.deleteWireRouterInterface).toHaveBeenCalledWith('wg0'));
  });

  it('stop interface', async () => {
    vi.mocked(api.stopWireRouterInterface).mockResolvedValue({ interface_id: 'wg0', state: 'down' } as never);
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Stop' }));
    await waitFor(() => expect(api.stopWireRouterInterface).toHaveBeenCalledWith('wg0'));
  });

  it('create with routing enabled and managed routes', async () => {
    vi.mocked(api.createWireRouterInterface).mockResolvedValue(iface as never);
    renderPage();
    fireEvent.click(await screen.findByText('Create interface'));
    fireEvent.change(screen.getByLabelText('Interface name'), { target: { value: 'wg9' } });
    fireEvent.click(screen.getByLabelText(/Enable routing/));
    fireEvent.change(screen.getByLabelText(/Managed routes/), { target: { value: '192.168.30.0/24' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(api.createWireRouterInterface).toHaveBeenCalledWith(expect.objectContaining({
      name: 'wg9', routing_enabled: true, routes: ['192.168.30.0/24'],
    })));
  });

  it('Viewer cannot manage', async () => {
    role = 'Viewer';
    renderPage();
    expect(await screen.findByText('wg0')).toBeTruthy();
    expect(screen.queryByText('Create interface')).toBeNull();
    expect(screen.queryByText('Edit')).toBeNull();
    expect(screen.queryByText('Delete')).toBeNull();
  });
});
