import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ServerSwitcher from './ServerSwitcher';
import { ServerProvider } from '../hooks/useServer';
import { api } from '../services/api';

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../services/api')>();
  return {
    ...actual,
    api: { servers: vi.fn() },
  };
});

vi.mock('../hooks/useAuth', () => ({
  useAuth: () => ({ user: { role: 'Administrator', username: 'admin' }, loading: false, logout: vi.fn() }),
}));

const servers = [
  { id: 'local-id', name: 'This server', host: 'localhost', ssh_user: 'dasher', ssh_port: 22, agent_socket: '/x', enabled: true, is_local: true, host_key_confirmed: true, host_key_fingerprint: null, last_seen_at: null, last_error: null, circuit: { state: 'closed', failures: 0 } },
  { id: 'remote-id', name: 'edge-1', host: '192.168.1.20', ssh_user: 'dasher', ssh_port: 22, agent_socket: '/x', enabled: true, is_local: false, host_key_confirmed: false, host_key_fingerprint: null, last_seen_at: null, last_error: null, circuit: { state: 'closed', failures: 0 } },
  { id: 'disabled-id', name: 'edge-2', host: '192.168.1.21', ssh_user: 'dasher', ssh_port: 22, agent_socket: '/x', enabled: false, is_local: false, host_key_confirmed: true, host_key_fingerprint: 'SHA256:x', last_seen_at: null, last_error: null, circuit: { state: 'closed', failures: 0 } },
];

function renderSwitcher() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ServerProvider>
        <ServerSwitcher />
      </ServerProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  vi.mocked(api.servers).mockResolvedValue({ servers } as never);
});

describe('ServerSwitcher', () => {
  it('lists servers with local and disabled markers', async () => {
    renderSwitcher();
    expect(await screen.findByRole('option', { name: 'This server (this server)' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'edge-1' })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'edge-2 (disabled)' })).toBeTruthy();
  });

  it('selects a server, shows the host-key warning and persists the choice', async () => {
    renderSwitcher();
    const select = (await screen.findByRole('combobox')) as HTMLSelectElement;
    await screen.findByRole('option', { name: 'edge-1' });
    await act(async () => {
      fireEvent.change(select, { target: { value: 'remote-id' } });
    });
    await waitFor(() => expect(select.value).toBe('remote-id'));
    expect(window.localStorage.getItem('dasher.activeServer')).toBe('remote-id');
    expect(screen.getByText(/Host key not confirmed/)).toBeTruthy();
  });

  it('restores a persisted selection on mount', async () => {
    window.localStorage.setItem('dasher.activeServer', 'disabled-id');
    renderSwitcher();
    const select = (await screen.findByRole('combobox')) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe('disabled-id'));
  });
});
