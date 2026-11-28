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
