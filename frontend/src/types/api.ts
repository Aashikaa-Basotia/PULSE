export interface HealthResponse {
  status: string;
  postgres: string;
}

export type WorkflowStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'
  | string;

export interface Workflow {
  id: string;
  type: string;
  client_key: string | null;
  input: Record<string, unknown>;
  status: WorkflowStatus;
  result: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  created?: boolean;
}

export interface WorkflowEvent {
  workflow_id: string;
  seq: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface WorkerInfo {
  worker_id: string;
  task_id: string;
  workflow_id: string;
  kind: string;
  activity_name: string | null;
  fencing_token: number | null;
  lease_expires_at: string | null;
  status: string;
}

export interface DeadLetter {
  task_id: string;
  workflow_id: string | null;
  activity_name: string | null;
  args: Record<string, unknown> | unknown[] | null;
  attempts: number;
  last_error: string | null;
  died_at: string;
}

export interface RedriveResult {
  id: string;
  workflow_id: string;
  kind: string;
  status: string;
  attempt: number;
  last_error: string | null;
}

export interface Schedule {
  id: string;
  workflow_type: string;
  input: Record<string, unknown>;
  cron: string;
  next_run_at: string;
  enabled: boolean;
}

export interface StartWorkflowPayload {
  type: string;
  input: Record<string, unknown>;
  client_key?: string | null;
}

export interface SignalWorkflowPayload {
  name: string;
  payload: Record<string, unknown>;
}

export interface CreateSchedulePayload {
  workflow_type: string;
  input: Record<string, unknown>;
  cron: string;
  next_run_at?: string | null;
  enabled: boolean;
}

export type NavRoute =
  | 'overview'
  | 'workflows'
  | 'events'
  | 'workers'
  | 'dlq'
  | 'schedules'
  | 'observability';
