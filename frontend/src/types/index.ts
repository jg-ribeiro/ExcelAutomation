export type ScheduleType = 'daily' | 'interval' | 'manual';

export interface User {
  id: number;
  username: string;
  display_name?: string | null;
  role: 'ADMIN' | 'OPERATOR';
  is_active: boolean;
  last_login_at?: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface BootstrapStatus {
  bootstrap_completed: boolean;
  initial_admin_user?: string | null;
}

export interface Job {
  id: number;
  name: string;
  file_path: string;
  macro_name: string | null;
  schedule_type: ScheduleType;
  schedule_value: string;
  is_active: boolean;
  pause_reason: string | null;
  query_timeout: number;
  lock_timeout: number;
  created_at?: string;
  updated_at?: string;
  avg_duration_seconds?: number | null;
  last_status?: string | null;
  last_run_at?: string | null;
  next_run_at?: string | null;
  has_conflict: boolean;
  conflict_message?: string | null;
  duration_ratio?: number | null;
}

export interface JobFormData {
  name: string;
  file_path: string;
  macro_name: string;
  schedule_type: ScheduleType;
  schedule_value: string;
  is_active: boolean;
  query_timeout: number;
  lock_timeout: number;
}

export interface Execution {
  id: number;
  job_id: number;
  job_name?: string;
  status: 'queued' | 'running' | 'success' | 'failed' | 'timeout' | 'lock_timeout' | 'aborted';
  trigger_type: 'schedule' | 'manual' | 'retry';
  started_at?: string | null;
  finished_at?: string | null;
  duration_seconds?: number | null;
  excel_pid?: number | null;
  error_message?: string | null;
  log_snippet?: string | null;
}

export interface Alert {
  id: number;
  job_id: number;
  job_name?: string;
  alert_type: string;
  severity: 'warning' | 'critical';
  title: string;
  message: string;
  details_json?: string | null;
  status: 'pending' | 'acknowledged' | 'auto_paused' | 'resolved';
  consecutive_count: number;
  action_deadline?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export interface QueuedJob {
  job_id: number;
  job_name: string;
  execution_id: number;
}

export interface SystemStatus {
  is_worker_running: boolean;
  current_job?: {
    job_id: number;
    job_name: string;
    execution_id: number;
    started_at: string;
  } | null;
  queue_length: number;
  queued_jobs: QueuedJob[];
  total_jobs: number;
  active_jobs: number;
  pending_alerts: number;
  last_execution?: Execution | null;
  server_time: string;
}

export interface LogEntry {
  id: string;
  timestamp: string;
  level: 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL';
  name: string;
  message: string;
}

// ==========================================
// WhatsApp (Evolution API)
// ==========================================

export type WhatsAppContactKind = 'person' | 'group';

export interface WhatsAppContact {
  id: number;
  name: string;
  kind: WhatsAppContactKind;
  number: string;
  is_active: boolean;
  created_at?: string | null;
}

export interface WhatsAppContactInput {
  name: string;
  kind: WhatsAppContactKind;
  number: string;
  is_active?: boolean;
}

export type NotificationItemType = 'text' | 'image' | 'document';

export interface NotificationItem {
  id?: number;
  position?: number;
  item_type: NotificationItemType;
  content: string;
  caption?: string | null;
}

export interface NotificationMessage {
  id?: number;
  position?: number;
  name?: string | null;
  contact_ids: number[];
  items: NotificationItem[];
}

export interface JobNotification {
  job_id: number;
  job_name: string;
  is_enabled: boolean;
  messages: NotificationMessage[];
}

export interface JobNotificationInput {
  is_enabled: boolean;
  messages: NotificationMessage[];
}

export interface NotificationDispatch {
  id: number;
  job_id: number;
  job_name?: string | null;
  execution_id?: number | null;
  message_id?: number | null;
  message_name?: string | null;
  contact_id?: number | null;
  contact_name?: string | null;
  status: 'sent' | 'partial' | 'failed' | 'skipped';
  detail?: string | null;
  created_at: string;
}

export interface WhatsAppStatus {
  enabled: boolean;
  api_url?: string | null;
  instance?: string | null;
  api_version?: string | null;
  connection_state?: string | null;
  error?: string | null;
}

export interface WhatsAppGroup {
  id: string;
  subject: string;
  size?: number | null;
}

export interface PathCheck {
  path: string;
  exists: boolean;
  size_bytes?: number | null;
  modified_at?: string | null;
  error?: string | null;
}
