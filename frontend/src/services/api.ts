import type {
  CpuMetrics,
  DhcpConflictResult,
  DhcpLease,
  DhcpPreview,
  DhcpStatus,
  DhcpSubnet,
  DnsPreview,
  DnsRecord,
  DnsStatus,
  DnsZoneData,
  DnsZoneSummary,
  DiskMetrics,
  LoginResponse,
  MemoryMetrics,
  NetworkInterface,
  NetworkMetrics,
  OperationRecord,
  Overview,
  ResourceSummary,
  Route,
  ServiceStatus,
  SubnetCalculation,
  UptimeMetrics,
  User,
} from '../types';

const API_BASE = '/api/v1';
const CSRF_COOKIE = 'dasher_csrf';
const CSRF_HEADER = 'X-CSRF-Token';
export const UNAUTHORIZED_EVENT = 'dasher:unauthorized';

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function readCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

async function parseError(response: Response): Promise<string> {
  try {
    const payload: unknown = await response.json();
    if (payload && typeof payload === 'object' && 'detail' in payload) {
      const detail = (payload as { detail: unknown }).detail;
      return typeof detail === 'string' ? detail : JSON.stringify(detail);
    }
  } catch {}
  return response.statusText || `Request failed (${response.status})`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set('Accept', 'application/json');
  if (init.body !== undefined) {
    headers.set('Content-Type', 'application/json');
  }
  const method = (init.method ?? 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) {
      headers.set(CSRF_HEADER, csrf);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      credentials: 'include',
    });
  } catch {
    throw new ApiError('Unable to reach the Dasher backend', 0);
  }

  if (!response.ok) {
    const message = await parseError(response);
    if (response.status === 401 && path !== '/auth/login') {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(message, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  status: () => request<{ bootstrap_required: boolean }>('/auth/status'),
  bootstrap: (username: string, password: string) =>
    request<LoginResponse>('/auth/bootstrap', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  login: (username: string, password: string) =>
    request<LoginResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  me: () => request<User>('/auth/me'),
  logout: () => request<{ status: string }>('/auth/logout', { method: 'POST' }),
  overview: () => request<Overview>('/system/overview'),
  resources: () => request<ResourceSummary>('/system/resources'),
  cpu: () => request<CpuMetrics>('/system/monitor/cpu'),
  memory: () => request<MemoryMetrics>('/system/monitor/memory'),
  disk: () => request<DiskMetrics>('/system/monitor/disk'),
  network: () => request<NetworkMetrics>('/system/monitor/network'),
  uptime: () => request<UptimeMetrics>('/system/monitor/uptime'),
  services: () => request<{ services: ServiceStatus[] }>('/system/services'),
  interfaces: () => request<{ interfaces: NetworkInterface[] }>('/network/interfaces'),
  routes: () => request<{ routes: Route[] }>('/network/routes'),
  resolvers: () => request<{ resolvers: string[] }>('/network/resolvers'),

  dhcpStatus: () => request<DhcpStatus>('/dhcp/status'),
  dhcpSubnets: (family: number) => request<{ subnets: DhcpSubnet[] }>(`/dhcp/subnets?family=${family}`),
  dhcpCalculate: (subnet: string, family?: number) =>
    request<SubnetCalculation>(`/dhcp/subnets/calculate?subnet=${encodeURIComponent(subnet)}${family ? `&family=${family}` : ''}`),
  dhcpPreview: (data: { subnet: string; family: number; pool?: string; routers?: string[]; dns_servers?: string[]; domain_name?: string }) =>
    request<DhcpPreview>('/dhcp/preview', { method: 'POST', body: JSON.stringify(data) }),
  dhcpApply: (data: { subnet: string; family: number; candidate_id: string }) =>
    request<{ applied: boolean; backup_id?: string; operation_id?: string }>('/dhcp/apply', { method: 'POST', body: JSON.stringify(data) }),
  dhcpLeases: (family: number) => request<{ leases: DhcpLease[] }>(`/dhcp/leases?family=${family}`),
  dhcpConflicts: () => request<DhcpConflictResult>('/dhcp/conflicts'),
  iscStatus: (family: number) => request<{ backend: string; config_path: string; end_of_life: boolean; read_only: boolean; warning: string }>(`/dhcp/isc/status?family=${family}`),
  iscSubnets: (family: number) => request<{ subnets: Array<{ subnet: string }> }>(`/dhcp/isc/subnets?family=${family}`),

  dnsStatus: () => request<DnsStatus>('/dns/status'),
  dnsZones: () => request<{ zones: DnsZoneSummary[] }>('/dns/zones'),
  dnsZone: (zone: string) => request<DnsZoneData>(`/dns/zones/${encodeURIComponent(zone)}`),
  dnsRecords: (zone: string) => request<{ records: DnsRecord[] }>(`/dns/zones/${encodeURIComponent(zone)}/records`),
  dnsCalculate: (network: string) => request<{ reverse_zone: string; network: string }>(`/dns/calculate?network=${encodeURIComponent(network)}`),
  dnsPreviewRecord: (zone: string, data: { name: string; record_type: string; value: string; action?: 'add' | 'update' }) =>
    request<DnsPreview>(`/dns/zones/${encodeURIComponent(zone)}/records`, { method: 'POST', body: JSON.stringify(data) }),
  dnsApply: (zone: string, candidate_id: string) =>
    request<{ applied: boolean; backup_id?: string; operation_id?: string }>('/dns/apply', { method: 'POST', body: JSON.stringify({ zone, candidate_id }) }),
  dnsZoneAdoptionToken: (zone: string) =>
    request<{ action: string; target: string; token: string }>(`/dns/zones/${encodeURIComponent(zone)}/adoption-token`),
  dnsRecordAdoptionToken: (zone: string, name: string, recordType: string) =>
    request<{ action: string; target: string; token: string }>(`/dns/records/${encodeURIComponent(name)}/adoption-token?zone=${encodeURIComponent(zone)}&record_type=${encodeURIComponent(recordType)}`),
  dnsDeleteZone: (zone: string, token: string) =>
    request<{ deleted: boolean; backup_id?: string }>(`/dns/zones/${encodeURIComponent(zone)}?adoption_token=${encodeURIComponent(token)}`, { method: 'DELETE' }),
  dnsDeleteRecord: (zone: string, name: string, recordType: string, token: string) =>
    request<{ deleted: boolean }>(`/dns/records/${encodeURIComponent(name)}?zone=${encodeURIComponent(zone)}&record_type=${encodeURIComponent(recordType)}&adoption_token=${encodeURIComponent(token)}`, { method: 'DELETE' }),

  operations: () => request<{ operations: OperationRecord[] }>('/operations'),
  operation: (id: string) => request<OperationRecord>(`/operations/${encodeURIComponent(id)}`),
  rollback: (backupId: string) =>
    request<{ rolled_back: boolean }>(`/operations/${encodeURIComponent(backupId)}/rollback?backup_id=${encodeURIComponent(backupId)}`, { method: 'POST' }),
};
