export interface User {
  id: string;
  username: string;
  role: string;
  is_active: boolean;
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
