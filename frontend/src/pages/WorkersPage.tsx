import { Cpu, RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { StatusBadge } from '../components/StatusBadge';
import type { WorkerInfo } from '../types/api';
import { formatLeaseCountdown, formatTimestamp, shortId } from '../utils/format';

interface WorkersPageProps {
  workers: WorkerInfo[];
  onRefresh: () => void;
  onOpenWorkflow: (workflowId: string) => void;
}

export function WorkersPage({ workers, onRefresh, onOpenWorkflow }: WorkersPageProps) {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
            Lease Telemetry
          </div>
          <h1 className="mt-1 text-[24px] font-medium tracking-[-0.02em] text-[#F5F5F5]">
            Workers
          </h1>
          <p className="mt-1 text-[13px] text-[#929292]">
            Active lease owners, fencing tokens, and task assignments reported by{' '}
            <code className="font-mono text-[#D8D8D8]">GET /workers</code>.
          </p>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#171717] px-3 py-1.5 text-[12px] text-[#F5F5F5] transition hover:border-white/20"
        >
          <RefreshCw className="h-3.5 w-3.5 text-[#929292]" />
          Refresh
        </button>
      </div>

      {workers.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-md border border-white/[0.08] bg-[#171717] px-6 py-16 text-center">
          <div className="flex h-11 w-11 items-center justify-center rounded-full border border-white/[0.08] bg-[#080808]">
            <Cpu className="h-5 w-5 text-[#929292]" />
          </div>
          <h2 className="mt-4 text-[15px] font-medium text-[#F5F5F5]">
            No active worker leases
          </h2>
          <p className="mt-1.5 max-w-md text-[12.5px] text-[#929292]">
            No worker currently holds a lease in PostgreSQL. When tasks are dispatched and claimed,
            lease owners and fencing tokens will appear here automatically.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {workers.map((worker) => {
            const countdown = formatLeaseCountdown(worker.lease_expires_at, nowMs);
            const isLiveLease = worker.status.toUpperCase() !== 'DONE' && !countdown.expired;

            return (
              <div
                key={`${worker.worker_id}-${worker.task_id}`}
                className="flex flex-col rounded-md border border-white/[0.08] bg-[#171717] p-5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          isLiveLease ? 'bg-[#B59A62] animate-pulse' : 'bg-[#929292]'
                        }`}
                      />
                      <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                        Lease Owner
                      </span>
                    </div>
                    <div className="mt-1 truncate font-mono text-[13.5px] text-[#F5F5F5]">
                      {worker.worker_id}
                    </div>
                  </div>
                  <StatusBadge status={worker.status} subtle />
                </div>

                <div className="mt-5 space-y-2.5 border-t border-white/[0.06] pt-4 text-[12px]">
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[#929292]">Task ID</span>
                    <span className="font-mono text-[#D8D8D8]">{shortId(worker.task_id, 12)}</span>
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[#929292]">Workflow</span>
                    <button
                      type="button"
                      onClick={() => onOpenWorkflow(worker.workflow_id)}
                      className="font-mono text-[#D4BE8A] underline-offset-4 hover:underline"
                    >
                      {shortId(worker.workflow_id, 12)}
                    </button>
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[#929292]">Kind / Activity</span>
                    <span className="font-mono text-[#D8D8D8]">
                      {worker.activity_name ? `${worker.kind} · ${worker.activity_name}` : worker.kind}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[#929292]">Fencing Token</span>
                    <span className="rounded border border-white/[0.08] bg-[#080808] px-2 py-0.5 font-mono text-[11px] text-[#F5F5F5]">
                      {worker.fencing_token ?? '—'}
                    </span>
                  </div>
                </div>

                <div className="mt-4 flex items-center justify-between rounded-md border border-white/[0.06] bg-[#0C0C0C] px-3 py-2">
                  <span className="text-[10px] font-medium uppercase tracking-[0.1em] text-[#929292]">
                    Lease Expiry
                  </span>
                  <span
                    className={`font-mono text-[11.5px] ${
                      countdown.expired ? 'text-[#929292]' : 'text-[#D4BE8A]'
                    }`}
                    title={formatTimestamp(worker.lease_expires_at)}
                  >
                    {countdown.label}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
