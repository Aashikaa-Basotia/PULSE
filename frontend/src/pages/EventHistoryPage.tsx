import { ChevronDown, ChevronRight, GitBranch, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api, ApiError } from '../api/client';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';
import type { Workflow, WorkflowEvent } from '../types/api';
import {
  formatDuration,
  formatTimeOnly,
  formatTimestamp,
  isActiveEvent,
  isFailureEvent,
  shortId,
} from '../utils/format';

interface EventHistoryPageProps {
  workflows: Workflow[];
  selectedWorkflowId: string | null;
  onSelectWorkflow: (id: string) => void;
  onOpenExplorer: (id: string) => void;
}

export function EventHistoryPage({
  workflows,
  selectedWorkflowId,
  onSelectWorkflow,
  onOpenExplorer,
}: EventHistoryPageProps) {
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedSeqs, setExpandedSeqs] = useState<Set<number>>(new Set());
  const [highlightedSeq, setHighlightedSeq] = useState<number | null>(null);

  const activeId = selectedWorkflowId ?? workflows[0]?.id ?? null;
  const activeWorkflow = workflows.find((w) => w.id === activeId) ?? null;

  const loadEvents = useCallback(async (id: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getWorkflowEvents(id);
      setEvents(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : (err as Error).message);
      setEvents([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeId) {
      loadEvents(activeId);
      setExpandedSeqs(new Set());
      setHighlightedSeq(null);
    }
  }, [activeId, loadEvents]);

  const toggleExpand = (seq: number) => {
    setHighlightedSeq(seq);
    setExpandedSeqs((prev) => {
      const next = new Set(prev);
      if (next.has(seq)) next.delete(seq);
      else next.add(seq);
      return next;
    });
  };

  const expandAll = () => setExpandedSeqs(new Set(events.map((e) => e.seq)));
  const collapseAll = () => setExpandedSeqs(new Set());

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
            Append-Only Ledger
          </div>
          <h1 className="mt-1 text-[24px] font-medium tracking-[-0.02em] text-[#F5F5F5]">
            Event History
          </h1>
          <p className="mt-1 text-[13px] text-[#929292]">
            Gapless sequence replay log from <code className="font-mono text-[#D8D8D8]">GET /workflows/&#123;id&#125;/events</code>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {activeId && (
            <button
              type="button"
              onClick={() => onOpenExplorer(activeId)}
              className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#171717] px-3 py-1.5 text-[12px] text-[#F5F5F5] transition hover:border-white/20"
            >
              <GitBranch className="h-3.5 w-3.5 text-[#929292]" />
              Open Graph
            </button>
          )}
          <button
            type="button"
            onClick={() => activeId && loadEvents(activeId)}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#171717] px-3 py-1.5 text-[12px] text-[#F5F5F5] transition hover:border-white/20"
          >
            <RefreshCw className="h-3.5 w-3.5 text-[#929292]" />
            Refresh
          </button>
        </div>
      </div>

      {/* Selector Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-white/[0.08] bg-[#171717] p-4">
        <div className="flex min-w-[260px] flex-1 flex-wrap items-center gap-3">
          <label className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
            Workflow
          </label>
          <select
            value={activeId ?? ''}
            onChange={(e) => onSelectWorkflow(e.target.value)}
            className="min-w-[280px] flex-1 rounded-md border border-white/[0.1] bg-[#080808] px-3 py-1.5 font-mono text-[12px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
          >
            {workflows.length === 0 && <option value="">No workflows available</option>}
            {workflows.map((wf) => (
              <option key={wf.id} value={wf.id}>
                {shortId(wf.id, 12)} — {wf.type} ({wf.status})
              </option>
            ))}
          </select>
          {activeWorkflow && <StatusBadge status={activeWorkflow.status} />}
        </div>

        <div className="flex items-center gap-2 text-[11.5px]">
          <button
            type="button"
            onClick={expandAll}
            className="rounded border border-white/[0.08] px-2.5 py-1 text-[#929292] hover:border-white/20 hover:text-[#F5F5F5]"
          >
            Expand all
          </button>
          <button
            type="button"
            onClick={collapseAll}
            className="rounded border border-white/[0.08] px-2.5 py-1 text-[#929292] hover:border-white/20 hover:text-[#F5F5F5]"
          >
            Collapse all
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-[#B84A4A]/40 bg-[#B84A4A]/10 px-4 py-3 text-[12.5px] text-[#D97C7C]">
          {error}
        </div>
      )}

      {/* Chronological Timeline */}
      <div className="rounded-md border border-white/[0.08] bg-[#171717] p-5">
        {loading && events.length === 0 ? (
          <div className="py-12 text-center text-[13px] text-[#929292]">Loading events…</div>
        ) : events.length === 0 ? (
          <div className="py-12 text-center text-[13px] text-[#929292]">
            No events recorded for this workflow.
          </div>
        ) : (
          <div className="relative space-y-2.5 pl-6">
            <div className="absolute bottom-2 left-[7px] top-2 w-px bg-white/[0.08]" />

            {events.map((ev, idx) => {
              const isExpanded = expandedSeqs.has(ev.seq);
              const isHighlighted = highlightedSeq === ev.seq;
              const fail = isFailureEvent(ev.type);
              const active = isActiveEvent(ev.type);
              const prev = idx > 0 ? events[idx - 1] : null;

              const dotColor = fail
                ? 'bg-[#B84A4A] border-[#B84A4A]/60'
                : active
                  ? 'bg-[#B59A62] border-[#B59A62]/60'
                  : 'bg-[#F5F5F5] border-white/40';

              return (
                <div key={ev.seq} className="relative">
                  <span
                    className={`absolute -left-[22px] top-4 h-2.5 w-2.5 rounded-full border ${dotColor}`}
                  />
                  <div
                    className={`rounded-md border transition-colors ${
                      isHighlighted
                        ? fail
                          ? 'border-[#B84A4A]/55 bg-[#1C1414]'
                          : 'border-[#B59A62]/45 bg-[#1C1B18]'
                        : 'border-white/[0.08] bg-[#111111] hover:border-white/20'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => toggleExpand(ev.seq)}
                      className="flex w-full items-center justify-between gap-4 px-4 py-3 text-left"
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        {isExpanded ? (
                          <ChevronDown className="h-4 w-4 shrink-0 text-[#929292]" />
                        ) : (
                          <ChevronRight className="h-4 w-4 shrink-0 text-[#929292]" />
                        )}
                        <span className="rounded border border-white/[0.08] bg-[#171717] px-2 py-0.5 font-mono text-[10px] text-[#929292]">
                          #{String(ev.seq).padStart(2, '0')}
                        </span>
                        <span
                          className={`truncate text-[13px] font-medium ${
                            fail ? 'text-[#D97C7C]' : 'text-[#F5F5F5]'
                          }`}
                        >
                          {ev.type}
                        </span>
                      </div>
                      <div className="flex shrink-0 items-center gap-4 font-mono text-[11px] text-[#929292]">
                        {prev && (
                          <span className="hidden sm:inline">
                            +{formatDuration(prev.created_at, ev.created_at)}
                          </span>
                        )}
                        <span>{formatTimeOnly(ev.created_at)}</span>
                      </div>
                    </button>

                    {isExpanded && (
                      <div className="border-t border-white/[0.06] px-4 py-3.5">
                        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[10.5px] text-[#929292]">
                          <span>Recorded: {formatTimestamp(ev.created_at)}</span>
                          <span>Workflow: {ev.workflow_id}</span>
                        </div>
                        <JsonBlock data={ev.payload} />
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
