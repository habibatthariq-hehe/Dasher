import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, UNAUTHORIZED_EVENT } from './api';

function stubFetch(response: Partial<Response> = {}) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    statusText: 'OK',
    json: async () => ({}),
    ...response,
  } as Response);
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function setCsrf(value: string) {
  document.cookie = `dasher_csrf=${value}; path=/`;
}

function clearCsrf() {
  document.cookie = 'dasher_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
}

beforeEach(clearCsrf);

describe('api CSRF handling', () => {
  it('sends the CSRF cookie as a header on mutating requests', async () => {
    setCsrf('csrf-token-1');
    const fetchMock = stubFetch();

    await api.login('admin', 'AdminPass123');

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/v1/auth/login');
    const headers = new Headers(init.headers);
    expect(headers.get('X-CSRF-Token')).toBe('csrf-token-1');
    expect(headers.get('Content-Type')).toBe('application/json');
    expect(headers.get('Accept')).toBe('application/json');
    expect(init.credentials).toBe('include');
    expect(init.method).toBe('POST');
  });

  it('decodes the CSRF cookie value before sending it', async () => {
    setCsrf('a%2Bb');
    const fetchMock = stubFetch();

    await api.logout();

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).get('X-CSRF-Token')).toBe('a+b');
  });

  it('does not send a CSRF header on read-only requests', async () => {
    setCsrf('csrf-token-1');
    const fetchMock = stubFetch({ json: async () => ({ bootstrap_required: false }) });

    await api.status();

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).has('X-CSRF-Token')).toBe(false);
    expect(init.method).toBeUndefined();
  });

  it('omits the CSRF header when the cookie is absent', async () => {
    clearCsrf();
    const fetchMock = stubFetch();

    await api.logout();

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).has('X-CSRF-Token')).toBe(false);
  });

  it('announces unauthorized responses and reports the server error', async () => {
    const listener = vi.fn();
    window.addEventListener(UNAUTHORIZED_EVENT, listener);
    stubFetch({
      ok: false,
      status: 401,
      statusText: 'Unauthorized',
      json: async () => ({ detail: 'Invalid credentials' }),
    });

    await expect(api.status()).rejects.toMatchObject({ status: 401, message: 'Invalid credentials' });
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener(UNAUTHORIZED_EVENT, listener);
  });
});

describe('dhcp API wiring', () => {
  it('calls reservation, subnet and ISC endpoints', async () => {
    const fetchMock = stubFetch();

    await api.dhcpReservations(4);
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/dhcp/reservations?family=4');

    await api.dhcpUpdateSubnet('10.0.0.0/24', 4, '10.0.1.0/24');
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/dhcp/subnets/10.0.0.0%2F24?family=4');
    expect((fetchMock.mock.calls[1][1] as RequestInit).method).toBe('PUT');

    await api.dhcpDeleteSubnet('10.0.0.0/24', 4);
    expect((fetchMock.mock.calls[2][1] as RequestInit).method).toBe('DELETE');

    await api.iscApply('a'.repeat(32), true);
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/dhcp/isc/apply');
    expect(JSON.parse((fetchMock.mock.calls[3][1] as RequestInit).body as string)).toMatchObject({ dry_run: true, family: 4 });
  });

  it('calls administration endpoints', async () => {
    const fetchMock = stubFetch();

    await api.users();
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/auth/users');

    await api.createToken({ name: 'ci', scopes: ['read', 'write'], days: 7 });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/auth/tokens');
    expect(JSON.parse((fetchMock.mock.calls[1][1] as RequestInit).body as string)).toMatchObject({ days: 7 });

    await api.revokeToken('abc');
    expect((fetchMock.mock.calls[2][1] as RequestInit).method).toBe('DELETE');

    await api.auditLogs(25, 50, 'auth.login');
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/audit/logs?limit=25&offset=50&action=auth.login');

    await api.updateSetting('theme', { mode: 'dark' });
    expect((fetchMock.mock.calls[4][1] as RequestInit).method).toBe('PATCH');
  });

  it('sends lease pagination and dry-run apply flags', async () => {
    const fetchMock = stubFetch();

    await api.dhcpLeases(6, 25, 50);
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/dhcp/leases?family=6&limit=25&offset=50');

    await api.dhcpApply({ subnet: '10.0.0.0/24', family: 4, candidate_id: 'c', dry_run: true });
    expect(JSON.parse((fetchMock.mock.calls[1][1] as RequestInit).body as string)).toMatchObject({ dry_run: true });
  });
});

describe('wirerouter API wiring', () => {
  it('reads every backend snapshot endpoint', async () => {
    const fetchMock = stubFetch({ json: async () => ({ available: true }) });

    await api.wirerouterStatus();
    await api.wirerouterDashboard();
    await api.wirerouterCores();
    await api.wirerouterCore('node-a');
    await api.wirerouterInterfaces();
    await api.wirerouterInterface('wg0');
    await api.wirerouterTunnels();
    await api.wirerouterPeers();
    await api.wirerouterRoutes();
    await api.wirerouterTopology();
    await api.wirerouterFailover();
    await api.wirerouterConfigHistory();

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      '/api/v1/wirerouter/status',
      '/api/v1/wirerouter/dashboard',
      '/api/v1/wirerouter/cores',
      '/api/v1/wirerouter/cores/node-a',
      '/api/v1/wirerouter/interfaces',
      '/api/v1/wirerouter/interfaces/wg0',
      '/api/v1/wirerouter/tunnels',
      '/api/v1/wirerouter/peers',
      '/api/v1/wirerouter/routes',
      '/api/v1/wirerouter/topology',
      '/api/v1/wirerouter/failover',
      '/api/v1/wirerouter/config/history',
    ]);
    for (const [, init] of fetchMock.mock.calls) {
      expect(new Headers((init as RequestInit).headers).has('X-CSRF-Token')).toBe(false);
    }
  });

  it('encodes audit filters as query parameters', async () => {
    const fetchMock = stubFetch();

    await api.wirerouterAudit(25, 50, 'wirerouter.apply');

    expect(fetchMock.mock.calls[0][0]).toBe(
      '/api/v1/wirerouter/audit?limit=25&offset=50&action=wirerouter.apply'
    );
  });
});

describe('wirerouter CRUD wiring', () => {
  it('create/update/delete interface + peer with CSRF, no secrets', async () => {
    const fetchMock = stubFetch({ json: async () => ({ created: true }) });

    await api.createWireRouterInterface({ name: 'wg0', listen_port: 51820 });
    await api.updateWireRouterInterface('wg0', { listen_port: 51821 });
    await api.deleteWireRouterInterface('wg0');
    await api.createWireRouterPeer('wg0', { public_key: 'B'.repeat(43) + '=', allowed_ips: ['10.0.0.2/32'] });
    await api.updateWireRouterPeer('wg0', 'B'.repeat(43) + '=', { endpoint: 'h:1' });
    await api.deleteWireRouterPeer('wg0', 'B'.repeat(43) + '=');

    const calls = fetchMock.mock.calls as Array<[string, RequestInit]>;
    expect(calls.map(([url]) => url)).toEqual([
      '/api/v1/wirerouter/interfaces',
      '/api/v1/wirerouter/interfaces/wg0',
      '/api/v1/wirerouter/interfaces/wg0',
      '/api/v1/wirerouter/interfaces/wg0/peers',
      `/api/v1/wirerouter/peers/${encodeURIComponent('B'.repeat(43) + '=')}?interface_id=wg0`,
      `/api/v1/wirerouter/peers/${encodeURIComponent('B'.repeat(43) + '=')}?interface_id=wg0`,
    ]);
    expect((calls[0][1].method as string).toUpperCase()).toBe('POST');
    expect((calls[1][1].method as string).toUpperCase()).toBe('PATCH');
    expect((calls[2][1].method as string).toUpperCase()).toBe('DELETE');
    expect((calls[3][1].method as string).toUpperCase()).toBe('POST');
    expect((calls[4][1].method as string).toUpperCase()).toBe('PATCH');
    expect((calls[5][1].method as string).toUpperCase()).toBe('DELETE');
    // no private key sent/received in interface create
    const body0 = JSON.parse(calls[0][1].body as string);
    expect(body0.private_key).toBeUndefined();
    expect(body0.private_key_status).toBeUndefined();
  });
});
