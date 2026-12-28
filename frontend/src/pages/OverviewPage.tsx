import { ArrowRight, RefreshCw } from 'lucide-react';
import { useMemo } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AnimatedNumber } from '../components/AnimatedNumber';
import { StatusBadge } from '../components/StatusBadge';
import type { DeadLetter, NavRoute, WorkerInfo, Workflow } from '../types/api';
import {
  formatDuration,
  formatRelative,
  isFailedStatus,
  isRunningStatus,
  shortId,
} from '../utils/format';

interface OverviewPageProps {
  workflows: Workflow[];
  workers: WorkerInfo[];
  dlq: DeadLetter[];
  healthy: boolean | null;
  lastUpdated: Date | null;
  onRefresh: () => void;
  onOpenWorkflow: (workflowId: string) => void;
  onNavigate: (route: NavRoute) => void;
}

export function OverviewPage({
  workflows,
  workers,
  dlq,
  healthy,
  lastUpdated,
  onRefresh,
  onOpenWorkflow,
  onNavigate,
}: OverviewPageProps) {
  const stats = useMemo(() => {
    const active = workflows.filter((w) => isRunningStatus(w.status)).length;
    const completed = workflows.filter((w) => w.status.toUpperCase() === 'COMPLETED').length;
    const failed = workflows.filter((w) => isFailedStatus(w.status)).length;
    const cancelled = workflows.filter((w) => w.status.toUpperCase() === 'CANCELLED').length;
    const activeWorkers = workers.filter(
      (w) => w.status.toUpperCase() !== 'DONE' && w.lease_expires_at,
    ).length;
    const workersDisplayed = activeWorkers > 0 ? activeWorkers : workers.length;
    const dlqOrFailed = dlq.length + failed;

    const statusData = [
      { name: 'Active', count: active, color: '#B59A62' },
      { name: 'Completed', count: completed, color: '#F5F5F5' },
      { name: 'Failed', count: failed, color: '#B84A4A' },
      { name: 'Cancelled', count: cancelled, color: '#525252' },
      { name: 'DLQ', count: dlq.length, color: '#9E3E3E' },
    ];

    const typeCounts = new Map<string, number>();
    for (const wf of workflows) {
      typeCounts.set(wf.type, (typeCounts.get(wf.type) ?? 0) + 1);
    }
    const typeBreakdown = [...typeCounts.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6)
      .map(([name, count]) => ({ name, count }));

    return {
      active,
      completed,
      failed,
      workersDisplayed,
      activeWorkers,
      dlqOrFailed,
      statusData,
      typeBreakdown,
    };
  }, [workflows, workers, dlq]);

  const recentWorkflows = workflows.slice(0, 12);

  return (
    <div className="space-y-8">
      {/* Top Status Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-6">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
            System Telemetry
          </div>
          <h1 className="mt-1.5 text-[24px] font-medium tracking-[-0.02em] text-[#F5F5F5]">
            Overview
          </h1>
          <p className="mt-1 text-[13px] text-[#929292]">
            {healthy === true
              ? 'Durable workflow execution state derived directly from PostgreSQL.'
              : healthy === false
                ? 'Unable to reach the Pulse API. Ensure Docker Compose is running on port 8001.'
                : 'Connecting to Pulse API…'}
          </p>
        </div>
        <div className="flex items-center gap-3">
          {lastUpdated && (
            <span className="font-mono text-[11px] text-[#929292]">
              Updated {lastUpdated.toLocaleTimeString([], { hour12: false })}
            </span>
          )}
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#171717] px-3 py-1.5 text-[12px] text-[#F5F5F5] transition hover:border-white/20"
          >
            <RefreshCw className="h-3.5 w-3.5 text-[#929292]" />
            Refresh
          </button>
        </div>
      </div>

      {/* 4 Large Metric Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-md border border-white/[0.08] bg-[#171717] p-5">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              Active Workflows
            </span>
            {stats.active > 0 && (
              <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62] animate-pulse" />
            )}
          </div>
          <div className="mt-4 font-mono text-[34px] font-normal leading-none tracking-[-0.03em] text-[#F5F5F5]">
            <AnimatedNumber value={stats.active} />
          </div>
          <div className="mt-3 text-[12px] text-[#929292]">
            Running or pending execution
          </div>
        </div>

        <div className="rounded-md border border-white/[0.08] bg-[#171717] p-5">
          <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
            Completed Workflows
          </div>
          <div className="mt-4 font-mono text-[34px] font-normal leading-none tracking-[-0.03em] text-[#F5F5F5]">
            <AnimatedNumber value={stats.completed} />
          </div>
          <div className="mt-3 text-[12px] text-[#929292]">
            Out of {workflows.length} loaded records
          </div>
        </div>

        <button
          type="button"
          onClick={() => onNavigate('workers')}
          className="rounded-md border border-white/[0.08] bg-[#171717] p-5 text-left transition hover:border-white/20"
        >
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              Running Workers
            </span>
            {stats.workersDisplayed > 0 && (
              <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62]" />
            )}
          </div>
          <div className="mt-4 font-mono text-[34px] font-normal leading-none tracking-[-0.03em] text-[#F5F5F5]">
            <AnimatedNumber value={stats.workersDisplayed} />
          </div>
          <div className="mt-3 text-[12px] text-[#929292]">
            {stats.activeWorkers > 0
              ? `${stats.activeWorkers} holding active lease`
              : `${workers.length} reported via /workers`}
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('dlq')}
          className={`rounded-md border p-5 text-left transition ${
            stats.dlqOrFailed > 0
              ? 'border-[#B84A4A]/35 bg-[#171717] hover:border-[#B84A4A]/65'
              : 'border-white/[0.08] bg-[#171717] hover:border-white/20'
          }`}
        >
          <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
            DLQ / Failed
          </div>
          <div
            className={`mt-4 font-mono text-[34px] font-normal leading-none tracking-[-0.03em] ${
              stats.dlqOrFailed > 0 ? 'text-[#D97C7C]' : 'text-[#F5F5F5]'
            }`}
          >
            <AnimatedNumber value={stats.dlqOrFailed} />
          </div>
          <div className="mt-3 text-[12px] text-[#929292]">
            {dlq.length} dead letter · {stats.failed} failed
          </div>
        </button>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="rounded-md border border-white/[0.08] bg-[#171717] p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                Distribution
              </div>
              <h2 className="mt-0.5 text-[14px] font-medium text-[#F5F5F5]">
                Workflow &amp; DLQ Status Breakdown
              </h2>
            </div>
            <span className="font-mono text-[11px] text-[#929292]">Live snapshot</span>
          </div>
          <div className="h-[220px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={stats.statusData} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fill: '#929292', fontSize: 11, fontFamily: 'monospace' }}
                  axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
                  tickLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fill: '#929292', fontSize: 11, fontFamily: 'monospace' }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(255,255,255,0.03)' }}
                  contentStyle={{
                    backgroundColor: '#0E0E0E',
                    border: '1px solid rgba(255,255,255,0.12)',
                    borderRadius: '6px',
                    color: '#F5F5F5',
                    fontSize: '12px',
                    fontFamily: 'monospace',
                  }}
                />
                <Bar dataKey="count" radius={[3, 3, 0, 0]} maxBarSize={46}>
                  {stats.statusData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} fillOpacity={0.9} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-md border border-white/[0.08] bg-[#171717] p-5">
          <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
            By Type
          </div>
          <h2 className="mt-0.5 text-[14px] font-medium text-[#F5F5F5]">
            Workflow Definitions
          </h2>
          <div className="mt-5 space-y-3.5">
            {stats.typeBreakdown.length === 0 ? (
              <div className="py-8 text-center text-[12px] text-[#929292]">
                No workflows recorded yet.
              </div>
            ) : (
              stats.typeBreakdown.map((item) => {
                const pct = workflows.length > 0 ? Math.round((item.count / workflows.length) * 100) : 0;
                return (
                  <div key={item.name}>
                    <div className="flex items-center justify-between text-[12px]">
                      <span className="truncate font-mono text-[#F5F5F5]">{item.name}</span>
                      <span className="font-mono text-[#929292]">
                        {item.count} ({pct}%)
                      </span>
                    </div>
                    <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-[#F5F5F5]/75 transition-all duration-300"
                        style={{ width: `${Math.max(4, pct)}%` }}
                      />
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>

      {/* Recent Workflow Executions Table */}
      <div className="rounded-md border border-white/[0.08] bg-[#171717]">
        <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-4">
          <div>
            <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              Recent Activity
            </div>
            <h2 className="mt-0.5 text-[14px] font-medium text-[#F5F5F5]">
              Workflow Executions
            </h2>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('workflows')}
            className="inline-flex items-center gap-1.5 text-[12px] text-[#929292] transition hover:text-[#F5F5F5]"
          >
            View all
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[700px] border-collapse text-left">
            <thead>
              <tr className="border-b border-white/[0.08] text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                <th className="px-5 py-3">Workflow ID</th>
                <th className="px-5 py-3">Type</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3">Client Key</th>
                <th className="px-5 py-3">Duration</th>
                <th className="px-5 py-3 text-right">Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {recentWorkflows.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-5 py-10 text-center text-[13px] text-[#929292]">
                    No workflows found. Start one from the Workflows view.
                  </td>
                </tr>
              ) : (
                recentWorkflows.map((wf) => (
                  <tr
                    key={wf.id}
                    onClick={() => onOpenWorkflow(wf.id)}
                    className="cursor-pointer transition-colors hover:bg-white/[0.03]"
                  >
                    <td className="px-5 py-3 font-mono text-[12px] text-[#F5F5F5]">
                      {shortId(wf.id, 12)}
                    </td>
                    <td className="px-5 py-3 font-mono text-[12px] text-[#D8D8D8]">
                      {wf.type}
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge status={wf.status} subtle />
                    </td>
                    <td className="px-5 py-3 font-mono text-[11.5px] text-[#929292]">
                      {wf.client_key || '—'}
                    </td>
                    <td className="px-5 py-3 font-mono text-[11.5px] text-[#929292]">
                      {formatDuration(wf.created_at, wf.updated_at)}
                    </td>
                    <td className="px-5 py-3 text-right font-mono text-[11.5px] text-[#929292]">
                      {formatRelative(wf.updated_at)}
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
