export function shortId(id: string | null | undefined, head = 8): string {
  if (!id) return '—';
  return id.length > head ? id.slice(0, head) : id;
}

export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

export function formatTimeOnly(iso: string | null | undefined): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

export function formatRelative(iso: string | null | undefined, nowMs = Date.now()): string {
  if (!iso) return '—';
  const target = new Date(iso).getTime();
  if (Number.isNaN(target)) return iso;
  const diffSec = Math.round((nowMs - target) / 1000);
  const abs = Math.abs(diffSec);
  if (abs < 5) return diffSec >= 0 ? 'just now' : 'in a moment';
  if (abs < 60) return diffSec >= 0 ? `${abs}s ago` : `in ${abs}s`;
  const min = Math.floor(abs / 60);
  if (min < 60) return diffSec >= 0 ? `${min}m ago` : `in ${min}m`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return diffSec >= 0 ? `${hr}h ago` : `in ${hr}h`;
  const days = Math.floor(hr / 24);
  return diffSec >= 0 ? `${days}d ago` : `in ${days}d`;
}

export function formatDuration(startIso: string, endIso: string): string {
  const start = new Date(startIso).getTime();
  const end = new Date(endIso).getTime();
  if (Number.isNaN(start) || Number.isNaN(end)) return '—';
  const ms = Math.max(0, end - start);
  if (ms < 1000) return `${ms}ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(2)}s`;
  const min = Math.floor(ms / 60000);
  const sec = Math.floor((ms % 60000) / 1000);
  return `${min}m ${sec}s`;
}

export function formatLeaseCountdown(iso: string | null | undefined, nowMs: number): {
  label: string;
  expired: boolean;
  remainingSec: number;
} {
  if (!iso) {
    return { label: '—', expired: true, remainingSec: 0 };
  }
  const expiresMs = new Date(iso).getTime();
  if (Number.isNaN(expiresMs)) {
    return { label: iso, expired: true, remainingSec: 0 };
  }
  const diffSec = (expiresMs - nowMs) / 1000;
  if (diffSec <= 0) {
    return { label: 'expired', expired: true, remainingSec: 0 };
  }
  if (diffSec < 60) {
    return { label: `${diffSec.toFixed(1)}s`, expired: false, remainingSec: diffSec };
  }
  const min = Math.floor(diffSec / 60);
  const sec = Math.floor(diffSec % 60);
  return { label: `${min}m ${sec}s`, expired: false, remainingSec: diffSec };
}

export function prettyJson(value: unknown): string {
  try {
    return JSON.stringify(value ?? {}, null, 2);
  } catch {
    return String(value);
  }
}

export function isRunningStatus(status: string): boolean {
  const upper = status.toUpperCase();
  return upper === 'RUNNING' || upper === 'PENDING';
}

export function isFailedStatus(status: string): boolean {
  const upper = status.toUpperCase();
  return upper === 'FAILED' || upper === 'ERROR';
}

export function isFailureEvent(type: string): boolean {
  const lower = type.toLowerCase();
  return lower.includes('failed') || lower.includes('dead');
}

export function isActiveEvent(type: string): boolean {
  return (
    type === 'WorkflowStarted' ||
    type === 'ActivityScheduled' ||
    type === 'TimerStarted' ||
    type === 'SignalReceived'
  );
}
