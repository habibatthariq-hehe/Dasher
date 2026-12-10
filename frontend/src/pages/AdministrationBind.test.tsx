import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import AdministrationPage from './Administration';
import { api } from '../services/api';

vi.mock('../services/api', () => ({
  api: {
    users: vi.fn(),
    sessions: vi.fn(),
    tokens: vi.fn(),
    auditLogs: vi.fn(),
    settings: vi.fn(),
    backendBind: vi.fn(),
    updateBackendBind: vi.fn(),
    createUser: vi.fn(),
    revokeSession: vi.fn(),
    createToken: vi.fn(),
    revokeToken: vi.fn(),
    changePassword: vi.fn(),
    updateSetting: vi.fn(),
    logout: vi.fn(),
  },
}));

vi.mock('../hooks/useAuth', () => ({
  useAuth: () => ({ user: { role: 'Administrator', username: 'admin' }, loading: false, logout: vi.fn() }),
}));

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><AdministrationPage /></QueryClientProvider>);
}

describe('Administration backend listen address', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.users).mockResolvedValue([] as never);
    vi.mocked(api.sessions).mockResolvedValue([] as never);
    vi.mocked(api.tokens).mockResolvedValue([] as never);
    vi.mocked(api.auditLogs).mockResolvedValue({ logs: [], total: 0, limit: 50, offset: 0 } as never);
    vi.mocked(api.settings).mockResolvedValue({ settings: [] } as never);
    vi.mocked(api.backendBind).mockResolvedValue({
      host: '0.0.0.0',
      port: 8000,
      addresses: [{
        name: 'eth0', state: 'UP', mac: '',
        addresses: [{ family: 'inet', address: '192.168.1.10', prefixlen: 24 }],
      }],
    } as never);
  });

  it('shows current bind and submits loopback preset after confirm', async () => {
    vi.mocked(api.updateBackendBind).mockResolvedValue({ host: '127.0.0.1', port: 8000, restarting: true } as never);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    renderPage();
    expect(await screen.findByText(/Current listen address/)).toBeTruthy();
    expect(screen.getByText('0.0.0.0:8000')).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Loopback only/));
    fireEvent.click(screen.getByRole('button', { name: 'Save listen address' }));
    await waitFor(() => expect(api.updateBackendBind).toHaveBeenCalledWith('127.0.0.1'));
  });

  it('shows an error when the current bind cannot be loaded', async () => {
    vi.mocked(api.backendBind).mockRejectedValue(new Error('boom'));
    renderPage();
    expect(await screen.findByText(/Could not load current listen address/)).toBeTruthy();
  });

  it('specific interface preset submits its primary IPv4', async () => {
    vi.mocked(api.updateBackendBind).mockResolvedValue({ host: '192.168.1.10', port: 8000, restarting: true } as never);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    renderPage();
    await screen.findByText(/Current listen address/);
    fireEvent.click(screen.getByLabelText(/Specific interface/));
    fireEvent.change(screen.getByLabelText('Interface'), { target: { value: 'eth0' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save listen address' }));
    await waitFor(() => expect(api.updateBackendBind).toHaveBeenCalledWith('192.168.1.10'));
  });
});
