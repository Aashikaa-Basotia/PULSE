import type {
  CreateSchedulePayload,
  DeadLetter,
  HealthResponse,
  RedriveResult,
  Schedule,
  SignalWorkflowPayload,
  StartWorkflowPayload,
  WorkerInfo,
  Workflow,
  WorkflowEvent,
} from '../types/api';

export const API_BASE_URL = (
  import.meta.env.VITE_API_URL || 'http://localhost:8001'
).replace(/\/+$/, '');

export const PROMETHEUS_URL = 'http://localhost:9090';
export const GRAFANA_URL = 'http://localhost:3000';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail || `Request failed with status ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const res = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data && typeof data.detail === 'string') {
        detail = data.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, detail);
  }

  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<HealthResponse>('/health'),

  getWorkflows: (params?: { status?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status && params.status !== 'ALL') qs.set('status', params.status);
    if (params?.limit) qs.set('limit', String(params.limit));
    const query = qs.toString();
    return request<Workflow[]>(`/workflows${query ? `?${query}` : ''}`);
  },

  startWorkflow: (payload: StartWorkflowPayload) =>
    request<Workflow>('/workflows', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getWorkflow: (id: string) => request<Workflow>(`/workflows/${id}`),

  getWorkflowEvents: (id: string) =>
    request<WorkflowEvent[]>(`/workflows/${id}/events`),

  signalWorkflow: (id: string, payload: SignalWorkflowPayload) =>
    request<WorkflowEvent>(`/workflows/${id}/signal`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  cancelWorkflow: (id: string) =>
    request<Workflow>(`/workflows/${id}/cancel`, {
      method: 'POST',
    }),

  getDeadLetters: (limit = 100) =>
    request<DeadLetter[]>(`/dlq?limit=${limit}`),

  redriveDeadLetter: (taskId: string) =>
    request<RedriveResult>(`/dlq/${taskId}/redrive`, {
      method: 'POST',
    }),

  getSchedules: (limit = 100) =>
    request<Schedule[]>(`/schedules?limit=${limit}`),

  createSchedule: (payload: CreateSchedulePayload) =>
    request<Schedule>('/schedules', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getWorkers: (limit = 100) =>
    request<WorkerInfo[]>(`/workers?limit=${limit}`),

  getMetricsText: async (): Promise<string> => {
    const res = await fetch(`${API_BASE_URL}/metrics`);
    if (!res.ok) {
      throw new ApiError(res.status, `Failed to load metrics (${res.status})`);
    }
    return res.text();
  },
};
