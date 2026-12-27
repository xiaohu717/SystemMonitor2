export interface PaginationMeta {
  page: number
  per_page: number
  total: number
  pages: number
  has_next: boolean
  has_prev: boolean
}

export interface Paginated<T> {
  items: T[]
  meta: PaginationMeta
}

export interface ServerSystemBrief {
  id: number
  name: string
  deployment_path: string
  environment: string
}

export interface Server {
  id: number
  name: string
  ip_address: string
  os_type: 'windows' | 'linux'
  os_label: string
  connection_type: 'ssh' | 'winrm' | 'rdp' | 'local' | 'agent'
  connection_label: string
  port: number | null
  username: string | null
  auth_type: 'password' | 'private_key' | 'none'
  auth_label: string
  has_credentials: boolean
  credential_hint: string | null
  status: 'online' | 'offline' | 'agent_online' | 'local_online' | 'unchecked'
  last_checked_at: string | null
  last_error: string | null
  description: string | null
  systems_count: number
  agent: AgentInfo
  created_at: string
  updated_at: string
  systems?: ServerSystemBrief[]
}

export interface LanguageRule {
  id: number
  language_key: string
  name: string
  description: string | null
  include_patterns: string[]
  exclude_patterns: string[]
  interval_seconds: number
  stable_checks: number
  session_window_minutes: number
  builtin: boolean
  systems_count: number
  system_names: string[]
  created_at: string
  updated_at: string
}

export interface MonitorRule {
  id: number
  system_id: number
  system_name: string | null
  include_patterns: string[]
  exclude_patterns: string[]
  interval_seconds: number
  stable_checks: number
  session_window_minutes: number
  enabled: boolean
  last_run_at: string | null
  created_at: string
  updated_at: string
}

export interface AgentInfo {
  installed: boolean
  version: string | null
  latest_version: string
  update_available: boolean
  online: boolean
  last_seen_at: string | null
  hostname: string | null
  scope?: 'server' | 'system' | 'legacy'
  install_dir?: string | null
  agent_path?: string | null
  config_path?: string | null
  log_path?: string | null
  source_path?: string | null
  location_reported?: boolean
}

export interface MonitorStatus {
  code: 'normal' | 'authorized' | 'pending' | 'unauthorized' | 'pending_confirmation' | 'failed' | 'disabled'
  label: string
  tone: 'success' | 'info' | 'warning' | 'danger' | 'neutral'
}

export interface SystemServerBrief {
  id: number
  name: string
  ip_address: string
  os_type: string
  connection_type: string
}

export interface ScanFile {
  id: number
  name: string
  relative_path: string
  size: number
  modified_at: string | null
  sha256: string
  change_type: string
  collected_at: string
}

export interface ChangeEvent {
  id: number
  session_id: number
  scan_id: number
  system_id: number
  system_name: string | null
  relative_path: string
  file_name: string
  change_type: 'added' | 'modified' | 'deleted'
  change_type_label: string
  before_size: number | null
  after_size: number | null
  before_modified_at: string | null
  after_modified_at: string | null
  before_sha256: string | null
  after_sha256: string | null
  authorization_status: 'authorized' | 'unauthorized' | 'pending'
  authorization_label: string
  authorization_note: string | null
  approved_change_id: number | null
  approved_change_code: string | null
  detected_at: string
}

export interface Scan {
  id: number
  system_id: number
  system_name: string | null
  status: 'success' | 'failed'
  trigger_type: string
  started_at: string | null
  completed_at: string
  duration_ms: number | null
  fingerprint: string | null
  file_count: number
  total_size: number
  added_count: number
  modified_count: number
  deleted_count: number
  change_count: number
  is_baseline: boolean
  agent_version: string | null
  error_message: string | null
  created_at: string
  files?: ScanFile[]
  events?: ChangeEvent[]
}

export interface ChangeSession {
  id: number
  session_code: string
  system_id: number
  system_name: string | null
  server_id: number | null
  server_name: string | null
  status: 'active' | 'stabilizing' | 'stable'
  status_label: string
  authorization_status: 'authorized' | 'unauthorized' | 'pending'
  authorization_label: string
  started_at: string
  last_change_at: string
  stabilized_at: string | null
  stable_run_count: number
  change_count: number
  added_count: number
  modified_count: number
  deleted_count: number
  scan_count: number
  created_at: string
  updated_at: string
  events?: ChangeEvent[]
  alerts?: Alert[]
}

export interface MonitoredSystem {
  id: number
  name: string
  owner: string
  environment: string
  environment_label: string
  language: string
  server_id: number
  server: SystemServerBrief | null
  deployment_path: string
  description: string | null
  path_valid: boolean | null
  path_checked_at: string | null
  path_validation_message: string | null
  latest_fingerprint: string | null
  last_scan_at: string | null
  last_success_at: string | null
  rule: MonitorRule | null
  agent: AgentInfo
  monitor_status: MonitorStatus
  open_alert_count: number
  created_at: string
  updated_at: string
  recent_scans?: Scan[]
  recent_sessions?: ChangeSession[]
}

export interface OperationLogStep {
  sequence: number
  time: string
  level: 'info' | 'warning' | 'error'
  action: string
  message: string
  status_code: number
  duration_ms?: number | null
  request?: unknown
  response?: unknown
  error_message?: string | null
  traceback?: string | null
  code_file?: string | null
  code_function?: string | null
  code_line?: number | null
  code_location?: string | null
}

export interface OperationLog {
  id: number
  request_id: string
  created_at: string
  level: 'info' | 'warning' | 'error'
  module: string
  action: string
  method: string
  path: string
  endpoint: string | null
  status_code: number
  duration_ms: number | null
  client_ip: string | null
  user_agent: string | null
  entity_id: number | null
  message: string | null
  code_file: string | null
  code_function: string | null
  code_line: number | null
  code_location: string | null
  error_message: string | null
  request_payload?: string | null
  response_payload?: string | null
  traceback?: string | null
  operation_trace?: OperationLogStep[]
}

export interface AgentSetup {
  system_id?: number
  system_name?: string
  server_id?: number
  server_name?: string
  agent_scope?: 'server' | 'system'
  systems_count?: number
  enabled_systems_count?: number
  server_url: string
  token: string
  config_path?: string
  download_url: string
  install_script_url: string
  windows_install_script_url: string
  latest_version: string
  linux_command: string
  windows_command: string
}

export interface ExpectedChange {
  path: string
  change_type?: 'added' | 'modified' | 'deleted' | ''
  before_sha256?: string | null
  after_sha256?: string | null
}

export interface ApprovedChange {
  id: number
  approval_code: string
  system_id: number
  system_name: string | null
  title: string
  ticket_no: string
  description: string | null
  approved_by: string
  deployment_path: string | null
  expected_changes: ExpectedChange[]
  starts_at: string
  expires_at: string | null
  status: 'active' | 'expired' | 'revoked'
  created_at: string
  updated_at: string
}

export interface Alert {
  id: number
  alert_code: string
  system_id: number
  system_name: string | null
  server_name: string | null
  session_id: number | null
  session_code: string | null
  scan_id: number | null
  alert_type: 'unauthorized_change' | 'pending_confirmation' | 'detection_failed'
  alert_type_label: string
  severity: 'high' | 'medium' | 'low'
  severity_label: string
  status: 'open' | 'acknowledged' | 'resolved'
  status_label: string
  title: string
  message: string
  handled_by: string | null
  handle_note: string | null
  acknowledged_at: string | null
  resolved_at: string | null
  created_at: string
  updated_at: string
  notification_count: number
  notifications?: NotificationRecord[]
}

export interface NotificationRecord {
  id: number
  alert_id: number | null
  alert_code: string | null
  alert_title: string | null
  system_id: number | null
  system_name: string | null
  channel: 'email' | 'teams'
  channel_label: string
  recipient: string | null
  subject: string
  body?: string
  status: 'sent' | 'failed' | 'skipped'
  status_label: string
  provider_response: string | null
  error_message: string | null
  sent_at: string | null
  created_at: string
}

export interface ChannelConfig {
  email: { configured: boolean; recipients: string[]; host: string | null }
  teams: { configured: boolean }
}

export interface DashboardSummary {
  counts: {
    total_systems: number
    enabled_systems: number
    normal_systems: number
    changed_systems: number
    unauthorized_systems: number
    failed_systems: number
    open_alerts: number
    total_servers: number
  }
  latest_scan_at: string | null
  latest_change_at: string | null
  trend: { date: string; changes: number; unauthorized: number }[]
  systems: MonitoredSystem[]
  recent_alerts: Alert[]
  recent_sessions: ChangeSession[]
  channels: ChannelConfig
}