export interface User {
  id: string;
  username: string;
  role: string;
  is_active: boolean;
}

export interface ServerRecord {
  id: string;
  name: string;
  host: string;
  ssh_user: string;
  ssh_port: number;
  agent_socket: string;
  enabled: boolean;
  is_local: boolean;
  host_key_confirmed: boolean;
  host_key_fingerprint: string | null;
  last_seen_at: string | null;
  last_error: string | null;
  circuit: { state: 'closed' | 'open' | 'half-open'; failures: number };
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface LoadAverage {
  '1m': number;
  '5m': number;
  '15m': number;
}

export interface CpuCore {
  cpu: string;
  percent: number;
}

export interface CpuMetrics {
  cpu_percent: number;
  cores: number;
  load_average: LoadAverage;
  per_cpu: CpuCore[];
}

export interface MemoryMetrics {
  total_bytes: number;
  available_bytes: number;
  used_bytes: number;
  free_bytes: number;
  buffers_bytes: number;
  cached_bytes: number;
  swap_total_bytes: number;
  swap_free_bytes: number;
  used_percent: number;
}

export interface DiskUsage {
  total_bytes: number;
  used_bytes: number;
  free_bytes: number;
  used_percent: number;
}

export interface Partition extends DiskUsage {
  device: string;
  mountpoint: string;
  filesystem: string;
}

export interface DiskMetrics extends DiskUsage {
  partitions: Partition[];
}

export interface NetworkAddress {
  family: string;
  address: string;
  prefixlen: number;
}

export interface NetworkInterface {
  name: string;
  state: string;
  mac: string;
  addresses: NetworkAddress[];
  rx_bytes?: number;
  rx_packets?: number;
  rx_errors?: number;
  rx_dropped?: number;
  tx_bytes?: number;
  tx_packets?: number;
  tx_errors?: number;
  tx_dropped?: number;
}

export interface Route {
  interface: string;
  destination: string;
  gateway: string;
  flags: string;
  metric: number;
  netmask: string;
  is_default: boolean;
}

export interface NetworkMetrics {
  interfaces: NetworkInterface[];
  routes: Route[];
  resolvers: string[];
}

export interface UptimeMetrics {
  uptime_seconds: number;
  uptime: string;
}

export interface ServiceStatus {
  name: string;
  load: string;
  active: string;
  sub: string;
  description: string;
}

export interface AuditEntry {
  id: string;
  action: string;
  resource: string;
  result: string;
  created_at: string | null;
}

export interface Overview {
  hostname: string;
  os: string;
  kernel: string;
  cpu: CpuMetrics;
  memory: MemoryMetrics;
  disk: DiskMetrics;
  network: NetworkMetrics;
  uptime: UptimeMetrics;
  services: ServiceStatus[];
  recent_activities: AuditEntry[];
}

export interface ResourceSummary {
  cpu: CpuMetrics;
  memory: MemoryMetrics;
  disk: DiskMetrics;
}

// --- Configuration diff ---
export interface DiffLine {
  kind: 'header' | 'hunk' | 'meta' | 'context' | 'add' | 'remove';
  text: string;
  old_line: number | null;
  new_line: number | null;
}

export interface ConfigDiff {
  lines: DiffLine[];
  added: number;
  removed: number;
  truncated: boolean;
}

// --- DHCP ---
export interface IpPool {
  pool: string;
}
export interface DhcpSubnet {
  subnet: string;
  pools?: IpPool[];
  reservations?: Array<{ 'hw-address'?: string; duid?: string; 'ip-address': string }>;
  'option-data'?: Array<{ name: string; data: string }>;
}
export interface SubnetCalculation {
  family: 'ipv4' | 'ipv6';
  network: string;
  netmask: string | null;
  prefixlen: number;
  total_addresses: number;
  usable_addresses: number;
  first_host: string | null;
  last_host: string | null;
  suggested_pool: string;
  gateway_suggestion: string | null;
}
export interface DhcpPreview {
  candidate_id: string;
  preview: string;
  diff?: ConfigDiff;
  family: number;
  calculation: SubnetCalculation;
  validation: { valid: boolean; message: string };
}
export interface IscPreview {
  candidate_id: string;
  preview: string;
  diff?: ConfigDiff;
  family: number;
  end_of_life: boolean;
  warning: string;
  validation: { valid: boolean; message: string };
}
export interface PrefixDelegation {
  prefix: string;
  prefix_len?: string;
  delegated_len?: string;
}
export interface DhcpReservation {
  subnet: string;
  'hw-address'?: string;
  duid?: string;
  'ip-address': string;
}
export interface DhcpStatus {
  backend: string;
  v4: { installed: boolean; config_path: string; state: string; active: boolean };
  v6: { installed: boolean; config_path: string; state: string; active: boolean };
}
export interface DhcpConflict {
  family: number;
  services: string[];
}
export interface DhcpConflictResult {
  conflicts: DhcpConflict[];
  safe: boolean;
}
export interface DhcpLease {
  address: string;
  hwaddr?: string;
}
export interface DhcpLeasePage {
  leases: DhcpLease[];
  total: number;
  limit: number;
  offset: number;
  family: number;
}
export interface DhcpApplyResult {
  applied: boolean;
  dry_run?: boolean;
  backup_id?: string;
  operation_id?: string;
  family?: number;
  reload?: string;
}

// --- DNS ---
export interface DnsRecord {
  name: string;
  ttl: number;
  type: string;
  value: string;
}
export interface DnsZoneSummary {
  name: string;
  declared_in_named_conf: boolean;
}
export interface DnsZoneData {
  zone: string;
  origin: string | null;
  serial: number | null;
  records: DnsRecord[];
}
export interface DnsPreview {
  candidate_id: string;
  zone: string;
  preview: string;
  diff?: ConfigDiff;
  validation: { valid: boolean; message: string };
}
export interface DnsStatus {
  backend: string;
  installed: boolean;
  version: string;
  config_path: string;
  state: string;
  active: boolean;
  checkzone_available: boolean;
}

// --- Administration ---
export interface SessionOut {
  id: string;
  expires_at: string;
  created_at: string | null;
}
export interface ApiTokenRecord {
  id: string;
  name: string;
  scopes: string[];
  expires_at: string;
  created_at: string | null;
  revoked: boolean;
}
export interface ApiTokenCreated extends ApiTokenRecord {
  token: string;
}
export interface AuditLogRecord {
  id: string;
  user_id: string | null;
  action: string;
  resource: string;
  result: string;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string | null;
}
export interface SettingsRecord {
  key: string;
  value: Record<string, unknown>;
}

// --- Operations ---
export interface OperationRecord {
  operation_id: string;
  config: string;
  state: string;
  diff?: ConfigDiff;
  history: Array<{ from: string; to: string; at: string; detail: string }>;
  created_at: string;
  backup_id?: string;
  candidate_id?: string;
}

// --- WireRouter (WireGuard) ---

export type WireRouterEndpointType =
  | 'public_ipv4'
  | 'nat_vps'
  | 'ipv6'
  | 'private'
  | 'unknown';

export type WireRouterCoreRole = 'primary' | 'secondary' | 'member';

export type WireRouterInterfaceState = 'up' | 'down' | 'unknown';

export type WireRouterTunnelState = 'active' | 'inactive' | 'pending';

export type WireRouterPeerState = 'connected' | 'disconnected' | 'never_connected';

export type WireRouterFailoverState = 'nominal' | 'failover' | 'degraded' | 'unknown';

export type WireRouterTopologyType = 'hub_spoke' | 'full_mesh' | 'custom';

export interface WireRouterCore {
  core_id: string;
  name: string;
  role: WireRouterCoreRole;
  endpoint_type: WireRouterEndpointType;
  endpoint_address: string | null;
  endpoint_port: number | null;
  provider: string | null;
  location: string | null;
  state: 'online' | 'offline' | 'unknown';
  capabilities: string[];
  last_seen: string | null;
  cpu_percent?: number;
  memory_percent?: number;
  interfaces: WireRouterInterface[];
  tunnels: WireRouterTunnel[];
}

export interface WireRouterInterface {
  interface_id: string;
  name: string;
  core_id: string;
  state: WireRouterInterfaceState;
  listen_port: number;
  address: string | null;
  private_key_status: 'present' | 'absent'; // never expose the actual key
  public_key: string | null;
  mtu: number;
  peer_count: number;
  rx_bytes: number;
  tx_bytes: number;
  routing_enabled?: boolean;
  nat6?: boolean;
  boot_persistent?: boolean;
  routes?: string[];
  egress_ip?: string | null;
  created_at?: string;
}

export interface WireRouterTunnel {
  tunnel_id: string;
  name: string;
  core_id: string;
  state: WireRouterTunnelState;
  local_interface: string;
  remote_endpoint: string | null;
  peers: WireRouterPeer[];
  rx_bytes: number;
  tx_bytes: number;
  last_handshake: string | null;
}

export interface WireRouterPeer {
  peer_id: string;
  name: string;
  tunnel_id: string;
  public_key: string;
  endpoint: string | null;
  allowed_ips: string[];
  persistent_keepalive: number | null;
  state: WireRouterPeerState;
  last_handshake: string | null;
  rx_bytes: number;
  tx_bytes: number;
  routes: string[];
}

export interface WireRouterRoute {
  route_id: string;
  destination: string;
  gateway: string | null;
  interface: string;
  core_id: string;
  metric: number;
  state: 'active' | 'inactive' | 'backup';
  is_primary: boolean;
  managed?: boolean;
}

export interface WireRouterTopology {
  topology_type: WireRouterTopologyType;
  nodes: WireRouterTopologyNode[];
  links: WireRouterTopologyLink[];
}

export interface WireRouterTopologyNode {
  node_id: string;
  label: string;
  type: 'core' | 'site' | 'peer';
  state: 'online' | 'offline' | 'degraded';
  x: number;
  y: number;
  core_id?: string;
}

export interface WireRouterTopologyLink {
  link_id: string;
  source: string;
  target: string;
  state: 'up' | 'down' | 'degraded';
  type: 'core_to_core' | 'site_to_core';
}

export interface WireRouterDashboardSummary {
  total_cores: number;
  online_cores: number;
  offline_cores: number;
  active_interfaces: number;
  inactive_interfaces: number;
  active_tunnels: number;
  inactive_tunnels: number;
  total_peers: number;
  connected_peers: number;
  rx_bytes: number;
  tx_bytes: number;
  dns_health: WireRouterHealth;
  routing_health: WireRouterHealth;
  inter_core_connectivity: WireRouterHealth;
  alerts: WireRouterAlert[];
}

export type WireRouterHealth = 'healthy' | 'degraded' | 'unhealthy' | 'unknown';

export interface WireRouterStatus {
  available: boolean;
  reason: string | null;
}

export interface WireRouterAlert {
  alert_id: string;
  severity: 'critical' | 'warning' | 'info';
  message: string;
  core_id?: string;
  created_at: string;
}

export interface WireRouterFailover {
  state: WireRouterFailoverState;
  primary_core: string | null;
  secondary_core: string | null;
  failover_history: Array<{
    event_id: string;
    from_core: string;
    to_core: string;
    reason: string;
    at: string;
  }>;
}



// --- WireRouter CRUD (WireGuard-native; no private/preshared key outputs) ---

export interface WireRouterInterfaceCreate {
  name: string;
  listen_port?: number;
  address?: string | null;
  mtu?: number | null;
  routing_enabled?: boolean;
  nat6?: boolean;
  boot_persistent?: boolean;
  routes?: string[];
}

export interface WireRouterInterfaceUpdate {
  listen_port?: number;
  address?: string | null;
  mtu?: number | null;
  routing_enabled?: boolean;
  nat6?: boolean;
  boot_persistent?: boolean;
  routes?: string[];
}

export interface FirewallRule {
  direction: 'input' | 'forward' | 'output';
  action: 'accept' | 'drop' | 'reject';
  protocol: 'tcp' | 'udp' | 'any';
  port: number | null;
  source: string | null;
}

export interface HostFirewall {
  rules: FirewallRule[];
  path?: string;
}

export interface BackendBind {
  host: string;
  port: number;
  addresses: Array<{
    name: string;
    state: string;
    mac?: string;
    addresses: Array<{ family: string; address: string; prefixlen: number }>;
  }>;
}

export interface WireRouterBackup {
  id: string;
  created_at: string | null;
  action: string;
  interface: string;
  resource: string;
  boot_persistent?: boolean | null;
}

export interface WireRouterSettings {
  endpoint: string | null;
  dns_primary: string | null;
  dns_secondary: string | null;
  dns_forwarders: string[];
}

export interface WireRouterSettingsUpdate {
  endpoint?: string | null;
  dns_primary?: string | null;
  dns_secondary?: string | null;
  dns_forwarders?: string[];
}

export interface WireRouterClientProfileCreate {
  interface_id: string;
  name: string;
  mode: 'split' | 'full';
  split_networks?: string[];
  exclusions?: string[];
  behind_nat?: boolean;
  endpoint?: string | null;
  dns_primary?: string | null;
  dns_secondary?: string | null;
  mtu?: number | null;
}

export interface WireRouterClientProfileResult {
  peer_public_key: string;
  tunnel_addresses: string[];
  client_config: string;
  mode: string;
  interface_id?: string;
  name?: string;
}

export interface WireRouterPeerCreate {
  public_key: string;
  preshared_key?: string | null;
  endpoint?: string | null;
  allowed_ips?: string[];
  persistent_keepalive?: number | null;
  name?: string | null;
  interface_id?: string;
}

export interface WireRouterPeerUpdate {
  preshared_key?: string | null;
  endpoint?: string | null;
  allowed_ips?: string[];
  persistent_keepalive?: number | null;
  name?: string | null;
}

export interface WireRouterConfigRevision {
  revision_id: string;
  core_id?: string;
  operator: string | null;
  timestamp: string;
  apply_result: 'success' | 'failed' | 'pending';
  diff_summary: string;
  secrets_redacted: boolean;
}
