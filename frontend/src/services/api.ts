import type {
  ApiTokenCreated,
  BackendBind,
  FirewallRule,
  HostFirewall,
  ApiTokenRecord,
  AuditLogRecord,
  CpuMetrics,
  DhcpApplyResult,
  DhcpConflictResult,
  DhcpLeasePage,
  DhcpPreview,
  DhcpReservation,
  DhcpStatus,
  DhcpSubnet,
  IscPreview,
  PrefixDelegation,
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
  SessionOut,
  SettingsRecord,
  SubnetCalculation,
  ServerRecord,
  UptimeMetrics,
  User,
  WireRouterCore,
  WireRouterDashboardSummary,
  WireRouterFailover,
  WireRouterInterface,
  WireRouterPeer,
  WireRouterRoute,
  WireRouterTopology,
  WireRouterTunnel,
  WireRouterConfigRevision,
  WireRouterStatus,
  WireRouterClientProfileCreate,
  WireRouterClientProfileResult,
  WireRouterInterfaceCreate,
  WireRouterInterfaceUpdate,
  WireRouterBackup,
  WireRouterSettings,
  WireRouterSettingsUpdate,
  WireRouterPeerCreate,
  WireRouterPeerUpdate,
} from '../types';

const API_BASE = '/api/v1';
const CSRF_COOKIE = 'dasher_csrf';
const CSRF_HEADER = 'X-CSRF-Token';
const SERVER_HEADER = 'X-Dasher-Server';
export const UNAUTHORIZED_EVENT = 'dasher:unauthorized';

let activeServerId: string | null = null;

export function setActiveServer(id: string | null): void {
  activeServerId = id;
}

export function getActiveServer(): string | null {
  return activeServerId;
}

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
  if (activeServerId) {
    headers.set(SERVER_HEADER, activeServerId);
  }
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
  users: () => request<User[]>('/auth/users'),
  createUser: (data: { username: string; password: string; role: string }) =>
    request<User>(`/auth/users?role=${encodeURIComponent(data.role)}`, {
      method: 'POST',
      body: JSON.stringify({ username: data.username, password: data.password }),
    }),
  sessions: () => request<SessionOut[]>('/auth/sessions'),
  revokeSession: (id: string) =>
    request<{ id: string; revoked: boolean }>(`/auth/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<{ status: string }>('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
  tokens: () => request<ApiTokenRecord[]>('/auth/tokens'),
  createToken: (data: { name: string; scopes: string[]; days: number }) =>
    request<ApiTokenCreated>('/auth/tokens', { method: 'POST', body: JSON.stringify(data) }),
  revokeToken: (id: string) =>
    request<{ id: string; revoked: boolean }>(`/auth/tokens/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  auditLogs: (limit = 50, offset = 0, action = '') =>
    request<{ total: number; limit: number; offset: number; logs: AuditLogRecord[] }>(
      `/audit/logs?limit=${limit}&offset=${offset}${action ? `&action=${encodeURIComponent(action)}` : ''}`,
    ),
  settings: () => request<{ settings: SettingsRecord[] }>('/settings'),
  backendBind: () => request<BackendBind>('/system/bind'),
  hostFirewall: () => request<HostFirewall>('/system/firewall'),
  updateHostFirewall: (rules: FirewallRule[]) =>
    request<HostFirewall>('/system/firewall', { method: 'PUT', body: JSON.stringify({ rules }) }),
  updateBackendBind: (host: string) =>
    request<{ host: string; port: number; restarting: boolean }>('/system/bind', {
      method: 'PUT',
      body: JSON.stringify({ host }),
    }),
  updateSetting: (key: string, value: Record<string, unknown>) =>
    request<{ key: string; value: Record<string, unknown> }>('/settings', {
      method: 'PATCH',
      body: JSON.stringify({ key, value }),
    }),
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
  dhcpUpdateSubnet: (identifier: string, family: number, subnet: string) =>
    request<{ updated: boolean }>(`/dhcp/subnets/${encodeURIComponent(identifier)}?family=${family}`, {
      method: 'PUT',
      body: JSON.stringify({ subnet, family }),
    }),
  dhcpDeleteSubnet: (identifier: string, family: number) =>
    request<{ deleted: boolean }>(`/dhcp/subnets/${encodeURIComponent(identifier)}?family=${family}`, { method: 'DELETE' }),
  dhcpReservations: (family: number) => request<{ reservations: DhcpReservation[] }>(`/dhcp/reservations?family=${family}`),
  dhcpAddReservation: (data: { subnet: string; family: number; ip_address: string; hw_address?: string; duid?: string }) =>
    request<{ created: boolean }>('/dhcp/reservations', { method: 'POST', body: JSON.stringify(data) }),
  dhcpPreview: (data: {
    subnet: string;
    family: number;
    pool?: string;
    routers?: string[];
    dns_servers?: string[];
    domain_name?: string;
    prefix_delegation?: PrefixDelegation;
  }) => request<DhcpPreview>('/dhcp/preview', { method: 'POST', body: JSON.stringify(data) }),
  dhcpApply: (data: { subnet: string; family: number; candidate_id: string; dry_run?: boolean }) =>
    request<DhcpApplyResult>('/dhcp/apply', { method: 'POST', body: JSON.stringify(data) }),
  dhcpLeases: (family: number, limit = 50, offset = 0) =>
    request<DhcpLeasePage>(`/dhcp/leases?family=${family}&limit=${limit}&offset=${offset}`),
  dhcpConflicts: () => request<DhcpConflictResult>('/dhcp/conflicts'),
  iscStatus: (family: number) => request<{ backend: string; config_path: string; end_of_life: boolean; read_only: boolean; warning: string }>(`/dhcp/isc/status?family=${family}`),
  iscSubnets: (family: number) => request<{ subnets: Array<{ subnet: string }> }>(`/dhcp/isc/subnets?family=${family}`),
  iscCalculate: (subnet: string, family: number) =>
    request<{ suggested_pool: string }>(`/dhcp/isc/calculate?subnet=${encodeURIComponent(subnet)}&family=${family}`),
  iscPreview: (data: { subnet: string; family: number; pool?: string; routers?: string[] }) =>
    request<IscPreview>('/dhcp/isc/preview', { method: 'POST', body: JSON.stringify(data) }),
  iscApply: (candidateId: string, dryRun = false) =>
    request<DhcpApplyResult>('/dhcp/isc/apply', {
      method: 'POST',
      body: JSON.stringify({ subnet: 'isc', family: 4, candidate_id: candidateId, dry_run: dryRun }),
    }),

  dnsStatus: () => request<DnsStatus>('/dns/status'),
  dnsZones: () => request<{ zones: DnsZoneSummary[] }>('/dns/zones'),
  dnsZone: (zone: string) => request<DnsZoneData>(`/dns/zones/${encodeURIComponent(zone)}`),
  dnsCreateZone: (zone_name: string) =>
    request<DnsPreview & { zone: string }>('/dns/zones', { method: 'POST', body: JSON.stringify({ zone_name }) }),
  dnsUpdateZone: (identifier: string, zone_name: string) =>
    request<{ renamed: boolean; zone: string; previous: string }>(`/dns/zones/${encodeURIComponent(identifier)}`, { method: 'PUT', body: JSON.stringify({ zone_name }) }),
  dnsRecords: (zone: string) => request<{ records: DnsRecord[] }>(`/dns/zones/${encodeURIComponent(zone)}/records`),
  dnsCalculate: (network: string) => request<{ reverse_zone: string; network: string }>(`/dns/calculate?network=${encodeURIComponent(network)}`),
  dnsPreviewRecord: (zone: string, data: { name: string; record_type: string; value: string; action?: 'add' | 'update'; ttl?: number; old_value?: string }) =>
    request<DnsPreview>(`/dns/zones/${encodeURIComponent(zone)}/records`, { method: 'POST', body: JSON.stringify(data) }),
  dnsApply: (zone: string, candidate_id: string) =>
    request<{ applied: boolean; backup_id?: string; operation_id?: string }>('/dns/apply', { method: 'POST', body: JSON.stringify({ zone, candidate_id }) }),
  dnsZoneAdoptionToken: (zone: string) =>
    request<{ action: string; target: string; token: string }>(`/dns/zones/${encodeURIComponent(zone)}/adoption-token`),
  dnsRecordAdoptionToken: (zone: string, name: string, recordType: string) =>
    request<{ action: string; target: string; token: string }>(`/dns/records/${encodeURIComponent(name)}/adoption-token?zone=${encodeURIComponent(zone)}&record_type=${encodeURIComponent(recordType)}`),
  dnsDeleteZone: (zone: string, token: string) =>
    request<{ deleted: boolean; backup_id?: string }>(`/dns/zones/${encodeURIComponent(zone)}`, { method: 'DELETE', headers: { 'X-Adoption-Token': token } }),
  dnsDeleteRecord: (zone: string, name: string, recordType: string, token: string, value?: string) => {
    const params = new URLSearchParams({ zone, record_type: recordType });
    if (value) params.set('value', value);
    return request<{ deleted: boolean }>(`/dns/records/${encodeURIComponent(name)}?${params.toString()}`, { method: 'DELETE', headers: { 'X-Adoption-Token': token } });
  },

  operations: () => request<{ operations: OperationRecord[] }>('/operations'),
  operation: (id: string) => request<OperationRecord>(`/operations/${encodeURIComponent(id)}`),
  rollback: (backupId: string) =>
    request<{ rolled_back: boolean }>(`/operations/${encodeURIComponent(backupId)}/rollback`, { method: 'POST' }),

  // --- WireRouter (WireGuard) ---
  wirerouterStatus: () => request<WireRouterStatus>('/wirerouter/status'),
  wirerouterDashboard: () =>
    request<WireRouterDashboardSummary>('/wirerouter/dashboard'),
  wirerouterCores: () =>
    request<{ cores: WireRouterCore[] }>('/wirerouter/cores'),
  wirerouterCore: (coreId: string) =>
    request<WireRouterCore>(`/wirerouter/cores/${encodeURIComponent(coreId)}`),
  wirerouterInterfaces: () =>
    request<{ interfaces: WireRouterInterface[] }>('/wirerouter/interfaces'),
  wirerouterInterface: (interfaceId: string) =>
    request<WireRouterInterface>(`/wirerouter/interfaces/${encodeURIComponent(interfaceId)}`),
  wirerouterTunnels: () =>
    request<{ tunnels: WireRouterTunnel[] }>('/wirerouter/tunnels'),
  wirerouterPeers: () =>
    request<{ peers: WireRouterPeer[] }>('/wirerouter/peers'),
  wirerouterRoutes: () =>
    request<{ routes: WireRouterRoute[] }>('/wirerouter/routes'),
  wirerouterTopology: () =>
    request<WireRouterTopology>('/wirerouter/topology'),
  wirerouterFailover: () =>
    request<WireRouterFailover>('/wirerouter/failover'),
  wirerouterConfigHistory: () =>
    request<{ revisions: WireRouterConfigRevision[] }>('/wirerouter/config/history'),
  // WireRouter CRUD (Administrator + Operator; no private/preshared key outputs)
  createWireRouterInterface: (data: WireRouterInterfaceCreate) =>
    request<WireRouterInterface>('/wirerouter/interfaces', { method: 'POST', body: JSON.stringify(data) }),
  updateWireRouterInterface: (interfaceId: string, data: WireRouterInterfaceUpdate) =>
    request<WireRouterInterface>(`/wirerouter/interfaces/${encodeURIComponent(interfaceId)}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),
  deleteWireRouterInterface: (interfaceId: string) =>
    request<{ interface_id: string; deleted: boolean }>(`/wirerouter/interfaces/${encodeURIComponent(interfaceId)}`, {
      method: 'DELETE',
    }),
  startWireRouterInterface: (interfaceId: string) =>
    request<{ interface_id: string; state: string; started: boolean }>(`/wirerouter/interfaces/${encodeURIComponent(interfaceId)}/start`, {
      method: 'POST',
    }),
  stopWireRouterInterface: (interfaceId: string) =>
    request<{ interface_id: string; state: string; stopped: boolean }>(`/wirerouter/interfaces/${encodeURIComponent(interfaceId)}/stop`, {
      method: 'POST',
    }),
  wirerouterSettings: () => request<WireRouterSettings>('/wirerouter/settings'),
  updateWireRouterSettings: (data: WireRouterSettingsUpdate) =>
    request<WireRouterSettings>('/wirerouter/settings', { method: 'PATCH', body: JSON.stringify(data) }),
  createWireRouterClientProfile: (data: WireRouterClientProfileCreate) =>
    request<WireRouterClientProfileResult>('/wirerouter/client-profiles', { method: 'POST', body: JSON.stringify(data) }),
  createWireRouterPeer: (interfaceId: string, data: WireRouterPeerCreate) =>
    request<WireRouterPeer>(`/wirerouter/interfaces/${encodeURIComponent(interfaceId)}/peers`, {
      method: 'POST',
      body: JSON.stringify({ ...data, interface_id: interfaceId }),
    }),
  updateWireRouterPeer: (interfaceId: string, peerId: string, data: WireRouterPeerUpdate) =>
    request<WireRouterPeer>(`/wirerouter/peers/${encodeURIComponent(peerId)}?interface_id=${encodeURIComponent(interfaceId)}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),
  deleteWireRouterPeer: (interfaceId: string, peerId: string) =>
    request<{ peer_id: string; deleted: boolean }>(
      `/wirerouter/peers/${encodeURIComponent(peerId)}?interface_id=${encodeURIComponent(interfaceId)}`,
      { method: 'DELETE' },
    ),

  wirerouterBackups: () => request<{ backups: WireRouterBackup[] }>('/wirerouter/backups'),
  rollbackWireRouterBackup: (backupId: string) =>
    request<{ backup_id: string; interface_id: string; rolled_back: boolean }>(`/wirerouter/backups/${encodeURIComponent(backupId)}/rollback`, {
      method: 'POST',
    }),
  wirerouterAudit: (limit = 50, offset = 0, action = '') =>
    request<{ total: number; limit: number; offset: number; logs: AuditLogRecord[] }>(
      `/wirerouter/audit?limit=${limit}&offset=${offset}${action ? `&action=${encodeURIComponent(action)}` : ''}`,
    ),

  servers: () => request<{ servers: ServerRecord[] }>('/servers'),
  createServer: (data: { name: string; host: string; ssh_user?: string; ssh_port?: number; agent_socket?: string }) =>
    request<ServerRecord>('/servers', { method: 'POST', body: JSON.stringify(data) }),
  updateServer: (id: string, data: Partial<{ name: string; host: string; ssh_user: string; ssh_port: number; agent_socket: string; enabled: boolean }>) =>
    request<ServerRecord>(`/servers/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteServer: (id: string) =>
    request<{ deleted: boolean; name: string }>(`/servers/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  serverHostKey: (id: string) =>
    request<{ host: string; fingerprint: string; confirmed: boolean }>(`/servers/${encodeURIComponent(id)}/host-key`, {
      method: 'POST',
    }),
  confirmServerHostKey: (id: string, fingerprint: string) =>
    request<{ confirmed: boolean; fingerprint: string }>(`/servers/${encodeURIComponent(id)}/host-key/confirm`, {
      method: 'POST',
      body: JSON.stringify({ fingerprint }),
    }),
  testServer: (id: string) =>
    request<{ reachable: boolean; server: string; agent: Record<string, unknown> }>(`/servers/${encodeURIComponent(id)}/test`, {
      method: 'POST',
    }),
};
