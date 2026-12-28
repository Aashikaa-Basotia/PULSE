import 'reactflow/dist/style.css';

import {
  Ban,
  History,
  Play,
  Radio,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  type Node,
} from 'reactflow';
import { api, ApiError } from '../api/client';
import { EventNode } from '../components/EventNode';
import { JsonBlock } from '../components/JsonBlock';
import { StartWorkflowModal } from '../components/StartWorkflowModal';
import { StatusBadge } from '../components/StatusBadge';
import type { Workflow, WorkflowEvent } from '../types/api';
import {
  formatRelative,
  formatTimestamp,
  isRunningStatus,
  shortId,
} from '../utils/format';
import { buildExecutionGraph, type EventNodeData } from '../utils/graph';

const NODE_TYPES = { eventNode: EventNode };
const STATUS_FILTERS = ['ALL', 'RUNNING', 'PENDING', 'COMPLETED', 'FAILED', 'CANCELLED'];

interface WorkflowsPageProps {
  workflows: Workflow[];
  selectedWorkflowId: string | null;
  onSelectWorkflow: (id: string) => void;
  onRefreshWorkflows: () => void;
  onOpenEventHistory: (id: string) => void;
}

export function WorkflowsPage({
  workflows,
  selectedWorkflowId,
  onSelectWorkflow,
  onRefreshWorkflows,
  onOpenEventHistory,
}: WorkflowsPageProps) {
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [search, setSearch] = useState('');
  const [selectedWorkflow, setSelectedWorkflow] = useState<Workflow | null>(null);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [loadingEvents, setLoadingEvents] = useState(false);
  const [selectedEventSeq, setSelectedEventSeq] = useState<number | null>(null);
  const [actionMessage, setActionMessage] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [showStartModal, setShowStartModal] = useState(false);

  // Signal form state
  const [showSignalForm, setShowSignalForm] = useState(false);
  const [signalName, setSignalName] = useState('approve');
  const [signalPayload, setSignalPayload] = useState('{"approved": true}');
  const [sendingSignal, setSendingSignal] = useState(false);

  const filteredWorkflows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return workflows.filter((wf) => {
      if (statusFilter !== 'ALL' && wf.status.toUpperCase() !== statusFilter) {
        return false;
      }
      if (!q) return true;
      return (
        wf.id.toLowerCase().includes(q) ||
        wf.type.toLowerCase().includes(q) ||
        (wf.client_key ?? '').toLowerCase().includes(q)
      );
    });
  }, [workflows, statusFilter, search]);

  const loadWorkflowDetail = useCallback(async (id: string) => {
    setLoadingEvents(true);
    try {
      const [wf, evs] = await Promise.all([
        api.getWorkflow(id),
        api.getWorkflowEvents(id),
      ]);
      setSelectedWorkflow(wf);
      setEvents(evs);
    } catch (err) {
      setActionMessage({
        kind: 'err',
        text: err instanceof ApiError ? err.detail : (err as Error).message,
      });
    } finally {
      setLoadingEvents(false);
    }
  }, []);

  useEffect(() => {
    if (selectedWorkflowId) {
      loadWorkflowDetail(selectedWorkflowId);
      setSelectedEventSeq(null);
      setActionMessage(null);
    } else if (workflows.length > 0 && !selectedWorkflow) {
      onSelectWorkflow(workflows[0].id);
    }
  }, [selectedWorkflowId, loadWorkflowDetail, onSelectWorkflow, workflows, selectedWorkflow]);

  const selectedEvent = useMemo(
    () => events.find((e) => e.seq === selectedEventSeq) ?? null,
    [events, selectedEventSeq],
  );

  const { nodes, edges } = useMemo(
    () => buildExecutionGraph(events, selectedEventSeq),
    [events, selectedEventSeq],
  );

  const handleNodeClick = (_: unknown, node: Node<EventNodeData>) => {
    setSelectedEventSeq(node.data.event.seq);
  };

  const handleCancel = async () => {
    if (!selectedWorkflow) return;
    setCancelling(true);
    setActionMessage(null);
    try {
      const updated = await api.cancelWorkflow(selectedWorkflow.id);
      setSelectedWorkflow(updated);
      setActionMessage({ kind: 'ok', text: 'Workflow cancellation requested.' });
      await loadWorkflowDetail(selectedWorkflow.id);
      onRefreshWorkflows();
    } catch (err) {
      setActionMessage({
        kind: 'err',
        text: err instanceof ApiError ? err.detail : (err as Error).message,
      });
    } finally {
      setCancelling(false);
    }
  };

  const handleSendSignal = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedWorkflow) return;
    setActionMessage(null);

    let parsed: Record<string, unknown>;
    try {
      const val = JSON.parse(signalPayload || '{}');
      if (val === null || typeof val !== 'object' || Array.isArray(val)) {
        setActionMessage({ kind: 'err', text: 'Signal payload must be a JSON object.' });
        return;
      }
      parsed = val as Record<string, unknown>;
    } catch (err) {
      setActionMessage({ kind: 'err', text: `Invalid JSON: ${(err as Error).message}` });
      return;
    }

    setSendingSignal(true);
    try {
      await api.signalWorkflow(selectedWorkflow.id, {
        name: signalName.trim(),
        payload: parsed,
      });
      setActionMessage({ kind: 'ok', text: `Signal "${signalName.trim()}" recorded.` });
      setShowSignalForm(false);
      await loadWorkflowDetail(selectedWorkflow.id);
      onRefreshWorkflows();
    } catch (err) {
      setActionMessage({
        kind: 'err',
        text: err instanceof ApiError ? err.detail : (err as Error).message,
      });
    } finally {
      setSendingSignal(false);
    }
  };

  const canMutate = selectedWorkflow ? isRunningStatus(selectedWorkflow.status) : false;

  return (
    <div className="flex h-[calc(100vh-3rem)] flex-col gap-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-4">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
            Execution Graph
          </div>
          <h1 className="mt-1 text-[22px] font-medium tracking-[-0.02em] text-[#F5F5F5]">
            Workflow Explorer
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              onRefreshWorkflows();
              if (selectedWorkflowId) loadWorkflowDetail(selectedWorkflowId);
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#171717] px-3 py-1.5 text-[12px] text-[#F5F5F5] transition hover:border-white/20"
          >
            <RefreshCw className="h-3.5 w-3.5 text-[#929292]" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setShowStartModal(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#B59A62]/50 bg-[#B59A62]/15 px-3 py-1.5 text-[12px] font-medium text-[#F5F5F5] transition hover:bg-[#B59A62]/25"
          >
            <Play className="h-3.5 w-3.5 text-[#B59A62]" />
            Start Workflow
          </button>
        </div>
      </div>

      {/* Main Split Pane */}
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left List */}
        <div className="flex min-h-0 flex-col rounded-md border border-white/[0.08] bg-[#171717] lg:col-span-4 xl:col-span-3">
          <div className="space-y-2.5 border-b border-white/[0.08] p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[#929292]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter by ID, type, key…"
                className="w-full rounded-md border border-white/[0.08] bg-[#080808] py-1.5 pl-8 pr-3 text-[12px] text-[#F5F5F5] placeholder-[#929292] outline-none focus:border-[#B59A62]"
              />
            </div>
            <div className="flex flex-wrap gap-1">
              {STATUS_FILTERS.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStatusFilter(s)}
                  className={`rounded border px-2 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.06em] transition ${
                    statusFilter === s
                      ? 'border-[#B59A62]/50 bg-[#B59A62]/15 text-[#F5F5F5]'
                      : 'border-white/[0.06] bg-transparent text-[#929292] hover:border-white/15 hover:text-[#F5F5F5]'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 divide-y divide-white/[0.05] overflow-y-auto">
            {filteredWorkflows.length === 0 ? (
              <div className="p-6 text-center text-[12px] text-[#929292]">
                No workflows match this filter.
              </div>
            ) : (
              filteredWorkflows.map((wf) => {
                const isSelected = wf.id === selectedWorkflowId;
                return (
                  <button
                    key={wf.id}
                    type="button"
                    onClick={() => onSelectWorkflow(wf.id)}
                    className={`w-full px-3.5 py-3 text-left transition-colors ${
                      isSelected ? 'bg-white/[0.05]' : 'hover:bg-white/[0.025]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-[11.5px] text-[#F5F5F5]">
                        {shortId(wf.id, 12)}
                      </span>
                      <StatusBadge status={wf.status} subtle />
                    </div>
                    <div className="mt-1 truncate text-[12px] text-[#D8D8D8]">{wf.type}</div>
                    <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-[#929292]">
                      <span className="truncate pr-2">{wf.client_key || 'no client key'}</span>
                      <span className="shrink-0">{formatRelative(wf.updated_at)}</span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right Graph + Inspector */}
        <div className="flex min-h-0 flex-col rounded-md border border-white/[0.08] bg-[#171717] lg:col-span-8 xl:col-span-9">
          {!selectedWorkflow ? (
            <div className="flex flex-1 items-center justify-center text-[13px] text-[#929292]">
              Select a workflow to inspect its execution graph.
            </div>
          ) : (
            <>
              {/* Selected Workflow Header */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] px-4 py-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2.5">
                    <span className="truncate font-mono text-[13px] text-[#F5F5F5]">
                      {selectedWorkflow.id}
                    </span>
                    <StatusBadge status={selectedWorkflow.status} />
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-3 text-[11.5px] text-[#929292]">
                    <span className="font-mono text-[#D8D8D8]">{selectedWorkflow.type}</span>
                    <span>·</span>
                    <span>{events.length} events</span>
                    <span>·</span>
                    <span>Started {formatTimestamp(selectedWorkflow.created_at)}</span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onOpenEventHistory(selectedWorkflow.id)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#080808] px-2.5 py-1.5 text-[11.5px] text-[#F5F5F5] transition hover:border-white/20"
                  >
                    <History className="h-3.5 w-3.5 text-[#929292]" />
                    Timeline
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowSignalForm((v) => !v)}
                    disabled={!canMutate}
                    title={canMutate ? 'Send signal to workflow' : 'Workflow is terminal'}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#B59A62]/40 bg-[#B59A62]/10 px-2.5 py-1.5 text-[11.5px] text-[#F5F5F5] transition hover:bg-[#B59A62]/20 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Radio className="h-3.5 w-3.5 text-[#B59A62]" />
                    Send Signal
                  </button>
                  <button
                    type="button"
                    onClick={handleCancel}
                    disabled={!canMutate || cancelling}
                    title={canMutate ? 'Cancel running workflow' : 'Workflow is terminal'}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#B84A4A]/40 bg-[#B84A4A]/10 px-2.5 py-1.5 text-[11.5px] text-[#D97C7C] transition hover:bg-[#B84A4A]/20 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Ban className="h-3.5 w-3.5" />
                    {cancelling ? 'Cancelling…' : 'Cancel'}
                  </button>
                </div>
              </div>

              {/* Action Banner */}
              {actionMessage && (
                <div
                  className={`flex items-center justify-between border-b border-white/[0.08] px-4 py-2 text-[12px] ${
                    actionMessage.kind === 'err'
                      ? 'bg-[#B84A4A]/10 text-[#D97C7C]'
                      : 'bg-[#B59A62]/10 text-[#D4BE8A]'
                  }`}
                >
                  <span>{actionMessage.text}</span>
                  <button
                    type="button"
                    onClick={() => setActionMessage(null)}
                    className="opacity-70 hover:opacity-100"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              {/* Inline Send Signal Form */}
              {showSignalForm && (
                <form
                  onSubmit={handleSendSignal}
                  className="grid grid-cols-1 gap-3 border-b border-white/[0.08] bg-[#111111] px-4 py-3 md:grid-cols-12"
                >
                  <div className="md:col-span-3">
                    <label className="mb-1 block text-[10px] uppercase tracking-[0.1em] text-[#929292]">
                      Signal Name
                    </label>
                    <input
                      type="text"
                      required
                      value={signalName}
                      onChange={(e) => setSignalName(e.target.value)}
                      className="w-full rounded border border-white/[0.1] bg-[#080808] px-2.5 py-1.5 font-mono text-[12px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
                    />
                  </div>
                  <div className="md:col-span-6">
                    <label className="mb-1 block text-[10px] uppercase tracking-[0.1em] text-[#929292]">
                      JSON Payload
                    </label>
                    <input
                      type="text"
                      value={signalPayload}
                      onChange={(e) => setSignalPayload(e.target.value)}
                      className="w-full rounded border border-white/[0.1] bg-[#080808] px-2.5 py-1.5 font-mono text-[12px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
                    />
                  </div>
                  <div className="flex items-end gap-2 md:col-span-3">
                    <button
                      type="submit"
                      disabled={sendingSignal}
                      className="flex-1 rounded border border-[#B59A62]/50 bg-[#B59A62]/15 px-3 py-1.5 text-[12px] text-[#F5F5F5] hover:bg-[#B59A62]/25 disabled:opacity-50"
                    >
                      {sendingSignal ? 'Sending…' : 'Dispatch'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setShowSignalForm(false)}
                      className="rounded border border-white/[0.1] px-2.5 py-1.5 text-[12px] text-[#929292] hover:text-[#F5F5F5]"
                    >
                      Close
                    </button>
                  </div>
                </form>
              )}

              {/* Graph + Optional Right Drawer */}
              <div className="relative flex min-h-0 flex-1 overflow-hidden bg-[#080808]">
                <div className="min-h-0 flex-1">
                  {loadingEvents && events.length === 0 ? (
                    <div className="flex h-full items-center justify-center text-[12.5px] text-[#929292]">
                      Loading event history…
                    </div>
                  ) : events.length === 0 ? (
                    <div className="flex h-full items-center justify-center text-[12.5px] text-[#929292]">
                      No events recorded for this workflow yet.
                    </div>
                  ) : (
                    <ReactFlow
                      nodes={nodes}
                      edges={edges}
                      nodeTypes={NODE_TYPES}
                      onNodeClick={handleNodeClick}
                      fitView
                      fitViewOptions={{ padding: 0.25 }}
                      proOptions={{ hideAttribution: true }}
                    >
                      <Background color="rgba(255,255,255,0.06)" gap={24} size={1} />
                      <Controls className="!border-white/[0.08] !bg-[#171717]" />
                      <MiniMap
                        nodeColor={() => '#2A2A2A'}
                        maskColor="rgba(8,8,8,0.75)"
                        className="!border-white/[0.08] !bg-[#121212]"
                      />
                    </ReactFlow>
                  )}
                </div>

                {/* Right-side Node Inspector Drawer */}
                {selectedEvent && (
                  <div className="flex w-[340px] shrink-0 flex-col border-l border-white/[0.08] bg-[#121212]">
                    <div className="flex items-center justify-between border-b border-white/[0.08] px-4 py-3">
                      <div>
                        <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-[#929292]">
                          Event Inspector · SEQ {String(selectedEvent.seq).padStart(2, '0')}
                        </div>
                        <div className="mt-0.5 text-[13.5px] font-medium text-[#F5F5F5]">
                          {selectedEvent.type}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => setSelectedEventSeq(null)}
                        className="rounded p-1 text-[#929292] hover:bg-white/5 hover:text-[#F5F5F5]"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>

                    <div className="flex-1 space-y-4 overflow-y-auto p-4">
                      <div className="space-y-2 rounded-md border border-white/[0.08] bg-[#171717] p-3 text-[12px]">
                        <div className="flex justify-between gap-2">
                          <span className="text-[#929292]">Sequence</span>
                          <span className="font-mono text-[#F5F5F5]">{selectedEvent.seq}</span>
                        </div>
                        <div className="flex justify-between gap-2">
                          <span className="text-[#929292]">Type</span>
                          <span className="font-mono text-[#F5F5F5]">{selectedEvent.type}</span>
                        </div>
                        <div className="flex justify-between gap-2">
                          <span className="text-[#929292]">Timestamp</span>
                          <span className="font-mono text-[#D8D8D8]">
                            {formatTimestamp(selectedEvent.created_at)}
                          </span>
                        </div>
                        <div className="flex justify-between gap-2">
                          <span className="text-[#929292]">Workflow ID</span>
                          <span className="font-mono text-[#D8D8D8]">
                            {shortId(selectedEvent.workflow_id, 12)}
                          </span>
                        </div>
                      </div>

                      <div>
                        <div className="mb-1.5 text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                          Payload JSON
                        </div>
                        <JsonBlock data={selectedEvent.payload} maxHeightClass="max-h-[420px]" />
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      <StartWorkflowModal
        open={showStartModal}
        onClose={() => setShowStartModal(false)}
        onStarted={(wf) => {
          onRefreshWorkflows();
          onSelectWorkflow(wf.id);
        }}
      />
    </div>
  );
}
