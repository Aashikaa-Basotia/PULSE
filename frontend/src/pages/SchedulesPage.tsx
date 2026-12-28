import { CalendarClock, Plus, RefreshCw, X } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import type { Schedule } from '../types/api';
import { formatRelative, formatTimestamp, prettyJson, shortId } from '../utils/format';

interface SchedulesPageProps {
  schedules: Schedule[];
  onRefresh: () => void;
}

export function SchedulesPage({ schedules, onRefresh }: SchedulesPageProps) {
  const [modalOpen, setModalOpen] = useState(false);
  const [workflowType, setWorkflowType] = useState('order_workflow');
  const [cron, setCron] = useState('*/5 * * * *');
  const [inputJson, setInputJson] = useState('{\n  "order_id": "scheduled-order",\n  "amount": 1999\n}');
  const [enabled, setEnabled] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    let parsed: Record<string, unknown>;
    try {
      const value = JSON.parse(inputJson || '{}');
      if (value === null || typeof value !== 'object' || Array.isArray(value)) {
        setError('Input payload must be a JSON object.');
        return;
      }
      parsed = value as Record<string, unknown>;
    } catch (err) {
      setError(`Invalid JSON: ${(err as Error).message}`);
      return;
    }

    setSubmitting(true);
    try {
      const created = await api.createSchedule({
        workflow_type: workflowType.trim(),
        cron: cron.trim(),
        input: parsed,
        enabled,
      });
      setNotice(`Schedule created (${shortId(created.id, 10)}) for ${created.cron}.`);
      setModalOpen(false);
      onRefresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : (err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
            Recurring Triggers
          </div>
          <h1 className="mt-1 text-[24px] font-medium tracking-[-0.02em] text-[#F5F5F5]">
            Schedules
          </h1>
          <p className="mt-1 text-[13px] text-[#929292]">
            Persistent cron definitions polled by the Pulse scheduler.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#171717] px-3 py-1.5 text-[12px] text-[#F5F5F5] transition hover:border-white/20"
          >
            <RefreshCw className="h-3.5 w-3.5 text-[#929292]" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setError(null);
              setModalOpen(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#B59A62]/50 bg-[#B59A62]/15 px-3 py-1.5 text-[12px] font-medium text-[#F5F5F5] transition hover:bg-[#B59A62]/25"
          >
            <Plus className="h-3.5 w-3.5 text-[#B59A62]" />
            New Schedule
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-md border border-[#B59A62]/40 bg-[#B59A62]/10 px-4 py-2.5 text-[12.5px] text-[#D4BE8A]">
          {notice}
        </div>
      )}

      <div className="rounded-md border border-white/[0.08] bg-[#171717]">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] border-collapse text-left">
            <thead>
              <tr className="border-b border-white/[0.08] text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                <th className="px-5 py-3.5">Schedule ID</th>
                <th className="px-5 py-3.5">Workflow Type</th>
                <th className="px-5 py-3.5">Cron</th>
                <th className="px-5 py-3.5">Status</th>
                <th className="px-5 py-3.5">Next Run</th>
                <th className="px-5 py-3.5">Input Preview</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {schedules.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-5 py-16 text-center">
                    <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full border border-white/[0.08] bg-[#080808]">
                      <CalendarClock className="h-4 w-4 text-[#929292]" />
                    </div>
                    <div className="mt-3 text-[13.5px] font-medium text-[#F5F5F5]">
                      No schedules configured
                    </div>
                    <div className="mt-1 text-[12px] text-[#929292]">
                      Create a cron schedule to trigger durable workflows automatically.
                    </div>
                  </td>
                </tr>
              ) : (
                schedules.map((sch) => (
                  <tr key={sch.id} className="hover:bg-white/[0.02]">
                    <td className="px-5 py-3.5 font-mono text-[12px] text-[#F5F5F5]">
                      {shortId(sch.id, 12)}
                    </td>
                    <td className="px-5 py-3.5 font-mono text-[12px] text-[#D8D8D8]">
                      {sch.workflow_type}
                    </td>
                    <td className="px-5 py-3.5">
                      <span className="rounded border border-white/[0.08] bg-[#080808] px-2 py-0.5 font-mono text-[11.5px] text-[#F5F5F5]">
                        {sch.cron}
                      </span>
                    </td>
                    <td className="px-5 py-3.5">
                      <span
                        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.08em] ${
                          sch.enabled
                            ? 'border-[#B59A62]/40 bg-[#B59A62]/10 text-[#D4BE8A]'
                            : 'border-white/10 bg-white/[0.03] text-[#929292]'
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            sch.enabled ? 'bg-[#B59A62]' : 'bg-[#5A5A5A]'
                          }`}
                        />
                        {sch.enabled ? 'ENABLED' : 'PAUSED'}
                      </span>
                    </td>
                    <td
                      className="px-5 py-3.5 font-mono text-[11.5px] text-[#D8D8D8]"
                      title={formatTimestamp(sch.next_run_at)}
                    >
                      {formatRelative(sch.next_run_at)}
                    </td>
                    <td className="max-w-[260px] px-5 py-3.5">
                      <div className="truncate font-mono text-[11px] text-[#929292]" title={prettyJson(sch.input)}>
                        {JSON.stringify(sch.input)}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Create Schedule Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-[2px]">
          <div className="w-full max-w-lg rounded-md border border-white/[0.1] bg-[#171717] p-6">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-[15px] font-medium text-[#F5F5F5]">Create Cron Schedule</h2>
                <p className="mt-1 text-[12px] text-[#929292]">
                  Dispatches <code className="font-mono text-[#D4BE8A]">POST /schedules</code>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded p-1 text-[#929292] hover:bg-white/5 hover:text-[#F5F5F5]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-5 space-y-4">
              <div>
                <label className="mb-1.5 block text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                  Workflow Type
                </label>
                <input
                  type="text"
                  required
                  value={workflowType}
                  onChange={(e) => setWorkflowType(e.target.value)}
                  className="w-full rounded-md border border-white/[0.1] bg-[#080808] px-3 py-2 font-mono text-[12.5px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
                  placeholder="order_workflow"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                  Cron Expression
                </label>
                <input
                  type="text"
                  required
                  value={cron}
                  onChange={(e) => setCron(e.target.value)}
                  className="w-full rounded-md border border-white/[0.1] bg-[#080808] px-3 py-2 font-mono text-[12.5px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
                  placeholder="*/5 * * * *"
                />
                <div className="mt-1 text-[11px] text-[#929292]">
                  5-field cron format: minute hour day-of-month month day-of-week
                </div>
              </div>

              <div>
                <label className="mb-1.5 block text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                  Input JSON
                </label>
                <textarea
                  rows={4}
                  value={inputJson}
                  onChange={(e) => setInputJson(e.target.value)}
                  className="w-full rounded-md border border-white/[0.1] bg-[#080808] px-3 py-2 font-mono text-[12px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
                />
              </div>

              <label className="flex items-center gap-2.5 text-[12.5px] text-[#D8D8D8]">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#B59A62]"
                />
                Enable schedule immediately
              </label>

              {error && (
                <div className="rounded border border-[#B84A4A]/40 bg-[#B84A4A]/10 px-3 py-2 text-[12px] text-[#D97C7C]">
                  {error}
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="rounded-md border border-white/[0.1] px-3.5 py-2 text-[12px] text-[#929292] hover:text-[#F5F5F5]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="rounded-md border border-[#B59A62]/60 bg-[#B59A62]/15 px-4 py-2 text-[12px] font-medium text-[#F5F5F5] hover:bg-[#B59A62]/25 disabled:opacity-50"
                >
                  {submitting ? 'Creating…' : 'Create Schedule'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
