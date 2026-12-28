import { isFailedStatus, isRunningStatus } from '../utils/format';

interface StatusBadgeProps {
  status: string;
  subtle?: boolean;
}

export function StatusBadge({ status, subtle = false }: StatusBadgeProps) {
  const upper = status.toUpperCase();
  const running = isRunningStatus(upper);
  const failed = isFailedStatus(upper);
  const completed = upper === 'COMPLETED' || upper === 'DONE' || upper === 'OK';
  const cancelled = upper === 'CANCELLED';

  let container = 'border-white/10 bg-white/[0.03] text-[#929292]';
  let dot = 'bg-[#929292]';

  if (failed) {
    container = 'border-[#B84A4A]/40 bg-[#B84A4A]/10 text-[#D97C7C]';
    dot = 'bg-[#B84A4A]';
  } else if (running) {
    container = 'border-[#B59A62]/40 bg-[#B59A62]/10 text-[#D4BE8A]';
    dot = 'bg-[#B59A62] animate-pulse';
  } else if (completed) {
    container = 'border-white/15 bg-white/[0.05] text-[#F5F5F5]';
    dot = 'bg-[#F5F5F5]';
  } else if (cancelled) {
    container = 'border-white/10 bg-transparent text-[#929292]';
    dot = 'bg-[#5A5A5A]';
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.08em] ${
        subtle ? 'py-0.5' : ''
      } ${container}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {upper}
    </span>
  );
}
