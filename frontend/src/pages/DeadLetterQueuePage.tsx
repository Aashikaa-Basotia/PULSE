import { AlertTriangle, RefreshCw, RotateCcw } from 'lucide-react';
import { useState } from 'react';
import { api, ApiError } from '../api/client';
import type { DeadLetter } from '../types/api';
import { formatRelative, formatTimestamp, shortId } from '../utils/format';

interface DeadLetterQueuePageProps {
  dlq: DeadLetter[];
  onRefresh: () => void;
  onOpenWorkflow: (workflowId: string) => void;
}

export function DeadLetterQueuePage({
  dlq,
  onRefresh,
  onOpenWorkflow,
}: DeadLetterQueuePageProps) {
  const [redrivingId, setRedrivingId] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  const handleRedrive = async (taskId: string) => {
    setRedrivingId(taskId);
    setNotice(null);
    try {
      await api.redriveDeadLetter(taskId);
      setNotice({ kind: 'ok', text: `Task ${shortId(taskId, 12)} re-queued for execution.` });
      onRefresh();
    } catch (err) {
      setNotice({
        kind: 'err',
        text: err instanceof ApiError ? err.detail : (err as Error).message,
      });
    } finally {
      setRedrivingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
            Failure Recovery
          </div>
          <h1 className="mt-1 text-[24px] font-medium tracking-[-0.02em] text-[#F5F5F5]">
            Dead Letter Queue
          </h1>
          <p className="mt-1 text-[13px] text-[#929292]">
            Exhausted tasks persisted in PostgreSQL. Redrive resets the task via{' '}
            <code className="font-mono text-[#D8D8D8]">POST /dlq/&#123;task_id&#125;/redrive</code>.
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

      {notice && (
        <div
          className={`rounded-md border px-4 py-2.5 text-[12.5px] ${
            notice.kind === 'err'
              ? 'border-[#B84A4A]/40 bg-[#B84A4A]/10 text-[#D97C7C]'
              : 'border-[#B59A62]/40 bg-[#B59A62]/10 text-[#D4BE8A]'
          }`}
        >
          {notice.text}
        </div>
      )}

      <div className="rounded-md border border-white/[0.08] bg-[#171717]">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] border-collapse text-left">
            <thead>
              <tr className="border-b border-white/[0.08] text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                <th className="px-5 py-3.5">Task ID</th>
                <th className="px-5 py-3.5">Workflow ID</th>
                <th className="px-5 py-3.5">Activity</th>
                <th className="px-5 py-3.5">Attempts</th>
                <th className="px-5 py-3.5">Error Message</th>
                <th className="px-5 py-3.5">Died</th>
                <th className="px-5 py-3.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {dlq.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-16 text-center">
                    <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full border border-white/[0.08] bg-[#080808]">
                      <AlertTriangle className="h-4 w-4 text-[#929292]" />
                    </div>
                    <div className="mt-3 text-[13.5px] font-medium text-[#F5F5F5]">
                      Dead letter queue is empty
                    </div>
                    <div className="mt-1 text-[12px] text-[#929292]">
                      All workflow and activity tasks are clear.
                    </div>
                  </td>
                </tr>
              ) : (
                dlq.map((item) => (
                  <tr key={item.task_id} className="hover:bg-white/[0.02]">
                    <td className="px-5 py-3.5 font-mono text-[12px] text-[#F5F5F5]">
                      {shortId(item.task_id, 12)}
                    </td>
                    <td className="px-5 py-3.5 font-mono text-[12px]">
                      {item.workflow_id ? (
                        <button
                          type="button"
                          onClick={() => onOpenWorkflow(item.workflow_id!)}
                          className="text-[#D4BE8A] underline-offset-4 hover:underline"
                        >
                          {shortId(item.workflow_id, 12)}
                        </button>
                      ) : (
                        <span className="text-[#929292]">—</span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 font-mono text-[12px] text-[#D8D8D8]">
                      {item.activity_name || 'workflow_task'}
                    </td>
                    <td className="px-5 py-3.5">
                      <span className="rounded border border-[#B84A4A]/40 bg-[#B84A4A]/10 px-2 py-0.5 font-mono text-[11px] text-[#D97C7C]">
                        {item.attempts}
                      </span>
                    </td>
                    <td className="max-w-[320px] px-5 py-3.5">
                      <div
                        className="truncate font-mono text-[11.5px] text-[#D97C7C]"
                        title={item.last_error ?? ''}
                      >
                        {item.last_error || 'No error message recorded'}
                      </div>
                    </td>
                    <td
                      className="px-5 py-3.5 font-mono text-[11.5px] text-[#929292]"
                      title={formatTimestamp(item.died_at)}
                    >
                      {formatRelative(item.died_at)}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <button
                        type="button"
                        disabled={redrivingId === item.task_id}
                        onClick={() => handleRedrive(item.task_id)}
                        className="inline-flex items-center gap-1.5 rounded-md border border-[#B84A4A]/45 bg-[#B84A4A]/10 px-3 py-1.5 text-[11.5px] font-medium text-[#F5F5F5] transition hover:border-[#B59A62]/60 hover:bg-[#B59A62]/15 disabled:opacity-50"
                      >
                        <RotateCcw className="h-3 w-3" />
                        {redrivingId === item.task_id ? 'Redriving…' : 'Redrive'}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
