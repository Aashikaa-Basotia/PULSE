import { motion } from 'framer-motion';
import { ArrowDown, ArrowRight, RefreshCw, RotateCcw } from 'lucide-react';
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
import type { DeadLetter, WorkerInfo, Workflow } from '../types/api';
import { isFailedStatus, isRunningStatus } from '../utils/format';

interface LandingPageProps {
  workflows: Workflow[];
  workers: WorkerInfo[];
  dlq: DeadLetter[];
  healthy: boolean | null;
  postgresOk: boolean;
  lastUpdated: Date | null;
  onRefresh: () => void;
  onReplayIntro: () => void;
}

const CAPABILITIES = [
  {
    label: 'DURABLE',
    description: 'Persistent execution backed by PostgreSQL as the single source of truth.',
  },
  {
    label: 'REPLAY',
    description: 'Deterministic recovery from gapless append-only workflow event history.',
  },
  {
    label: 'DISTRIBUTED',
    description: 'Multi-worker task claiming using row locks, leases, and fencing tokens.',
  },
  {
    label: 'RESILIENT',
    description: 'Failure recovery with exponential backoff retries, timers, and DLQ redrive.',
  },
];

const GUARANTEES = [
  { id: '01', title: 'Gapless Event Log', desc: 'FOR UPDATE parent row locking keeps every event sequence strictly ordered with no gaps.' },
  { id: '02', title: 'Idempotent Dispatch', desc: 'client_key deduplication prevents duplicate workflow executions on retried requests.' },
  { id: '03', title: 'Crash Recovery', desc: 'Expired worker leases are safely reclaimed automatically by healthy workers.' },
  { id: '04', title: 'Fencing Tokens', desc: 'Monotonic tokens reject stale writes from slow or split-brain workers.' },
  { id: '05', title: 'Deterministic Replay', desc: 'Workflow state reconstructs cleanly from the append-only event history.' },
  { id: '06', title: 'Durable Timers', desc: 'Sleep timers and cron schedules persist in PostgreSQL across restarts.' },
  { id: '07', title: 'Dead Letter Queue', desc: 'Exhausted tasks move cleanly to the DLQ with one-click redrive support.' },
];

export function LandingPage({
  workflows,
  workers,
  dlq,
  healthy,
  postgresOk,
  lastUpdated,
  onRefresh,
  onReplayIntro,
}: LandingPageProps) {
  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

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

  return (
    <div className="min-h-screen w-full bg-[#080808] text-[#F5F5F5]">
      {/* Minimal Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-white/[0.08] bg-[#080808]/90 backdrop-blur-md">
        <div className="flex h-16 w-full items-center justify-between px-6 lg:px-12 xl:px-16">
          <button
            type="button"
            onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
            className="flex items-center gap-2.5 text-left"
          >
            <span className="relative flex h-4 w-4 items-center justify-center rounded-full border border-[#B59A62]/60">
              <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62]" />
              {healthy && (
                <span className="absolute inset-0 animate-ping rounded-full border border-[#B59A62]/30 [animation-duration:3s]" />
              )}
            </span>
            <span className="text-[13.5px] font-semibold tracking-[0.2em] text-[#F5F5F5]">
              PULSE
            </span>
          </button>

          <nav className="flex items-center gap-7">
            <button
              type="button"
              onClick={() => scrollToSection('product')}
              className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#929292] transition hover:text-[#F5F5F5]"
            >
              Product
            </button>
            <button
              type="button"
              onClick={() => scrollToSection('architecture')}
              className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#929292] transition hover:text-[#F5F5F5]"
            >
              Architecture
            </button>
          </nav>
        </div>
      </header>

      {/* Section 1 — Hero */}
      <section className="grid w-full grid-cols-1 items-center gap-10 px-6 pb-20 pt-14 lg:min-h-[calc(100vh-14.5rem)] lg:grid-cols-[minmax(0,1.12fr)_minmax(0,0.96fr)] lg:gap-6 lg:px-12 lg:pb-24 lg:pt-20 xl:gap-8 xl:px-16">
        {/* Left Editorial Column */}
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, ease: 'easeOut' }}
          className="min-w-0"
        >
          <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-white/[0.08] bg-[#171717] px-3.5 py-1.5">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                healthy === true
                  ? 'bg-[#B59A62]'
                  : healthy === false
                    ? 'bg-[#B84A4A]'
                    : 'bg-[#929292]'
              }`}
            />
            <span className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-[#929292]">
              {healthy === true
                ? 'Engine operational · Postgres synced'
                : healthy === false
                  ? 'Engine offline · Check API :8001'
                  : 'Durable Workflow Engine'}
            </span>
          </div>

          <h1 className="text-[52px] font-semibold leading-[1.02] tracking-[-0.04em] text-[#F5F5F5] sm:text-[68px] lg:text-[78px] xl:text-[88px]">
            Workflows.
            <br />
            Never lost.
          </h1>
          <p className="mt-4 text-[22px] font-normal tracking-[-0.015em] text-[#929292] sm:text-[26px] xl:text-[28px]">
            Execution that survives failure.
          </p>
          <p className="mt-4 max-w-[680px] text-[16px] leading-relaxed text-[#929292] xl:text-[17px]">
            A durable workflow engine built for distributed execution, deterministic replay
            and reliable recovery.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-4">
            <button
              type="button"
              onClick={() => scrollToSection('product')}
              className="inline-flex items-center gap-2 rounded-md border border-[#B59A62]/60 bg-[#B59A62]/15 px-6 py-3 text-[13.5px] font-medium text-[#F5F5F5] transition hover:bg-[#B59A62]/25"
            >
              Live metrics
              <ArrowDown className="h-4 w-4 text-[#B59A62]" />
            </button>
            <button
              type="button"
              onClick={() => scrollToSection('architecture')}
              className="inline-flex items-center gap-2 rounded-md border border-white/[0.1] bg-transparent px-6 py-3 text-[13.5px] text-[#D8D8D8] transition hover:border-white/25 hover:text-[#F5F5F5]"
            >
              View architecture
              <ArrowRight className="h-4 w-4 text-[#929292]" />
            </button>
          </div>

          <div className="mt-7">
            <button
              type="button"
              onClick={onReplayIntro}
              className="inline-flex items-center gap-1.5 font-mono text-[10.5px] uppercase tracking-[0.12em] text-[#929292]/80 transition hover:text-[#F5F5F5]"
            >
              <RotateCcw className="h-3 w-3" />
              Replay Intro
            </button>
          </div>
        </motion.div>

        {/* Right Framed Interface Preview */}
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.08, ease: 'easeOut' }}
          className="min-w-0 lg:justify-self-stretch"
        >
          <div className="overflow-hidden rounded-lg border border-white/[0.1] bg-[#101010]">
            {/* Window Chrome */}
            <div className="flex items-center justify-between border-b border-white/[0.08] bg-[#171717] px-5 py-3">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-white/15" />
                <span className="h-2 w-2 rounded-full bg-white/15" />
                <span className="h-2 w-2 rounded-full bg-[#B59A62]/70" />
                <span className="ml-2 font-mono text-[10.5px] uppercase tracking-[0.1em] text-[#929292]">
                  pulse / execution-stream
                </span>
              </div>
              <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#D4BE8A]">
                live replay
              </span>
            </div>

            {/* Preview Body */}
            <div className="p-6 sm:p-7">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-5">
                <div>
                  <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-[#929292]">
                    Execution Pipeline
                  </div>
                  <div className="mt-0.5 font-mono text-[13.5px] text-[#F5F5F5]">
                    order_workflow
                  </div>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-[#B59A62]/40 bg-[#B59A62]/10 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.08em] text-[#D4BE8A]">
                  <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62] animate-pulse" />
                  ACTIVE
                </span>
              </div>

              {/* Mini SVG Execution Pipeline with traveling pulse */}
              <div className="rounded-md border border-white/[0.08] bg-[#080808] p-5">
                <svg viewBox="0 0 560 172" className="h-auto w-full" aria-hidden="true">
                  <path
                    d="M 70 86 L 490 86"
                    stroke="rgba(255,255,255,0.14)"
                    strokeWidth="1.25"
                    fill="none"
                  />
                  <path
                    d="M 70 86 L 490 86"
                    stroke="rgba(181,154,98,0.55)"
                    strokeWidth="1.25"
                    strokeDasharray="6 10"
                    fill="none"
                    className="pulse-flow-dash"
                  />

                  <circle r="3.5" fill="#B59A62">
                    <animateMotion dur="3.4s" repeatCount="indefinite" path="M 70 86 L 490 86" />
                  </circle>

                  <g>
                    <rect x="18" y="52" width="112" height="68" rx="5" fill="#171717" stroke="rgba(255,255,255,0.14)" />
                    <text x="30" y="73" fill="#929292" fontSize="8.5" fontFamily="JetBrains Mono, monospace">SEQ 01</text>
                    <text x="30" y="92" fill="#F5F5F5" fontSize="11" fontFamily="Inter, sans-serif" fontWeight="500">Started</text>
                    <text x="30" y="108" fill="#929292" fontSize="8.5" fontFamily="JetBrains Mono, monospace">idempotent</text>
                  </g>

                  <g>
                    <rect x="158" y="52" width="112" height="68" rx="5" fill="#171717" stroke="rgba(181,154,98,0.55)" />
                    <text x="170" y="73" fill="#D4BE8A" fontSize="8.5" fontFamily="JetBrains Mono, monospace">SEQ 02</text>
                    <text x="170" y="92" fill="#F5F5F5" fontSize="11" fontFamily="Inter, sans-serif" fontWeight="500">charge_card</text>
                    <text x="170" y="108" fill="#929292" fontSize="8.5" fontFamily="JetBrains Mono, monospace">leased · 10s</text>
                  </g>

                  <g>
                    <rect x="298" y="52" width="112" height="68" rx="5" fill="#171717" stroke="rgba(255,255,255,0.12)" />
                    <text x="310" y="73" fill="#929292" fontSize="8.5" fontFamily="JetBrains Mono, monospace">SEQ 03</text>
                    <text x="310" y="92" fill="#F5F5F5" fontSize="11" fontFamily="Inter, sans-serif" fontWeight="500">reserve_inv</text>
                    <text x="310" y="108" fill="#929292" fontSize="8.5" fontFamily="JetBrains Mono, monospace">scheduled</text>
                  </g>

                  <g>
                    <rect x="438" y="52" width="104" height="68" rx="5" fill="#171717" stroke="rgba(255,255,255,0.22)" />
                    <text x="450" y="73" fill="#929292" fontSize="8.5" fontFamily="JetBrains Mono, monospace">SEQ 04</text>
                    <text x="450" y="92" fill="#F5F5F5" fontSize="11" fontFamily="Inter, sans-serif" fontWeight="500">ship_order</text>
                    <text x="450" y="108" fill="#929292" fontSize="8.5" fontFamily="JetBrains Mono, monospace">durable</text>
                  </g>
                </svg>
              </div>

              <div className="mt-5 grid grid-cols-3 gap-3.5">
                <div className="rounded-md border border-white/[0.08] bg-[#171717] p-3.5">
                  <div className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-[#929292]">
                    Truth Store
                  </div>
                  <div className="mt-1 font-mono text-[12.5px] text-[#F5F5F5]">PostgreSQL</div>
                </div>
                <div className="rounded-md border border-white/[0.08] bg-[#171717] p-3.5">
                  <div className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-[#929292]">
                    Event Seq
                  </div>
                  <div className="mt-1 font-mono text-[12.5px] text-[#F5F5F5]">Gapless</div>
                </div>
                <div className="rounded-md border border-white/[0.08] bg-[#171717] p-3.5">
                  <div className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-[#929292]">
                    Isolation
                  </div>
                  <div className="mt-1 font-mono text-[12.5px] text-[#D4BE8A]">Fenced</div>
                </div>
              </div>
            </div>
          </div>
        </motion.div>
      </section>

      {/* 4-Column Capability Strip */}
      <section className="w-full border-y border-white/[0.08]">
        <div className="grid w-full grid-cols-1 divide-y divide-white/[0.08] sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4 lg:divide-x">
          {CAPABILITIES.map((cap, idx) => (
            <motion.div
              key={cap.label}
              initial={{ opacity: 0, y: 18 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.25 }}
              transition={{ duration: 0.45, delay: idx * 0.08, ease: 'easeOut' }}
              whileHover={{ y: -3, backgroundColor: 'rgba(255,255,255,0.02)' }}
              className={`group relative overflow-hidden px-8 py-11 transition-colors lg:px-10 lg:py-14 xl:px-12 ${
                idx >= 2 ? 'sm:border-t sm:border-white/[0.08] lg:border-t-0' : ''
              } ${idx % 2 === 1 ? 'sm:border-l sm:border-white/[0.08] lg:border-l-0' : ''}`}
            >
              <span className="absolute inset-x-0 top-0 h-[1px] origin-left scale-x-0 bg-[#B59A62]/70 transition-transform duration-300 ease-out group-hover:scale-x-100" />
              <div className="flex items-center gap-2.5 font-mono text-[14px] font-medium uppercase tracking-[0.18em] text-[#B59A62] lg:text-[15px]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62]/70 transition-transform duration-300 group-hover:scale-125" />
                {cap.label}
              </div>
              <p className="mt-3.5 text-[16px] leading-relaxed text-[#E0E0E0] lg:text-[17px]">
                {cap.description}
              </p>
            </motion.div>
          ))}
        </div>
      </section>

      {/* Section 2 — Live Metrics & Charts (NO execution table) */}
      <section
        id="product"
        className="w-full scroll-mt-16 px-6 py-20 lg:px-12 lg:py-24 xl:px-16"
      >
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-6">
          <div>
            <div className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-[#929292]">
              Live Telemetry
            </div>
            <h2 className="mt-2 text-[30px] font-medium tracking-[-0.025em] text-[#F5F5F5] sm:text-[34px]">
              Engine state in real time
            </h2>
            <div className="mt-2 flex flex-wrap items-center gap-2.5 text-[13px] text-[#929292]">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  healthy === true
                    ? 'bg-[#B59A62]'
                    : healthy === false
                      ? 'bg-[#B84A4A]'
                      : 'bg-[#929292]'
                }`}
              />
              <span className="text-[#F5F5F5]">
                {healthy === true
                  ? 'Engine operational'
                  : healthy === false
                    ? 'Engine offline'
                    : 'Connecting…'}
              </span>
              <span className="text-[#5A5A5A]">·</span>
              <span className="font-mono text-[11.5px]">
                {healthy === true
                  ? `Postgres ${postgresOk ? 'connected' : 'degraded'}`
                  : 'Check API at :8001'}
              </span>
            </div>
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

        {/* 4 Large Animated Metric Cards */}
        <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div className="rounded-md border border-white/[0.08] bg-[#171717] p-6">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                Active Workflows
              </span>
              {stats.active > 0 && (
                <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62] animate-pulse" />
              )}
            </div>
            <div className="mt-4 font-mono text-[38px] font-normal leading-none tracking-[-0.03em] text-[#F5F5F5]">
              <AnimatedNumber value={stats.active} />
            </div>
            <div className="mt-3 text-[12px] text-[#929292]">
              Running or pending execution
            </div>
          </div>

          <div className="rounded-md border border-white/[0.08] bg-[#171717] p-6">
            <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              Completed Workflows
            </div>
            <div className="mt-4 font-mono text-[38px] font-normal leading-none tracking-[-0.03em] text-[#F5F5F5]">
              <AnimatedNumber value={stats.completed} />
            </div>
            <div className="mt-3 text-[12px] text-[#929292]">
              Out of {workflows.length} sampled records
            </div>
          </div>

          <div className="rounded-md border border-white/[0.08] bg-[#171717] p-6">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                Running Workers
              </span>
              {stats.workersDisplayed > 0 && (
                <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62]" />
              )}
            </div>
            <div className="mt-4 font-mono text-[38px] font-normal leading-none tracking-[-0.03em] text-[#F5F5F5]">
              <AnimatedNumber value={stats.workersDisplayed} />
            </div>
            <div className="mt-3 text-[12px] text-[#929292]">
              {stats.activeWorkers > 0
                ? `${stats.activeWorkers} holding active lease`
                : `${workers.length} reported via /workers`}
            </div>
          </div>

          <div
            className={`rounded-md border bg-[#171717] p-6 ${
              stats.dlqOrFailed > 0 ? 'border-[#B84A4A]/35' : 'border-white/[0.08]'
            }`}
          >
            <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              DLQ / Failed
            </div>
            <div
              className={`mt-4 font-mono text-[38px] font-normal leading-none tracking-[-0.03em] ${
                stats.dlqOrFailed > 0 ? 'text-[#D97C7C]' : 'text-[#F5F5F5]'
              }`}
            >
              <AnimatedNumber value={stats.dlqOrFailed} />
            </div>
            <div className="mt-3 text-[12px] text-[#929292]">
              {dlq.length} dead letter · {stats.failed} failed
            </div>
          </div>
        </div>

        {/* Recharts Breakdown + Type Distribution */}
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="rounded-md border border-white/[0.08] bg-[#171717] p-6 lg:col-span-2">
            <div className="mb-5 flex items-center justify-between">
              <div>
                <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                  Distribution
                </div>
                <h3 className="mt-0.5 text-[14.5px] font-medium text-[#F5F5F5]">
                  Workflow &amp; DLQ Status Breakdown
                </h3>
              </div>
              <span className="font-mono text-[11px] text-[#929292]">Live snapshot</span>
            </div>
            <div className="h-[240px] w-full">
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
                  <Bar dataKey="count" radius={[3, 3, 0, 0]} maxBarSize={52}>
                    {stats.statusData.map((entry) => (
                      <Cell key={entry.name} fill={entry.color} fillOpacity={0.9} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-md border border-white/[0.08] bg-[#171717] p-6">
            <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              By Type
            </div>
            <h3 className="mt-0.5 text-[14.5px] font-medium text-[#F5F5F5]">
              Workflow Definitions
            </h3>
            <div className="mt-5 space-y-4">
              {stats.typeBreakdown.length === 0 ? (
                <div className="py-10 text-center text-[12.5px] text-[#929292]">
                  No workflow types reported yet.
                </div>
              ) : (
                stats.typeBreakdown.map((item) => {
                  const pct =
                    workflows.length > 0 ? Math.round((item.count / workflows.length) * 100) : 0;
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
      </section>

      {/* Section 3 — Architecture */}
      <section
        id="architecture"
        className="w-full scroll-mt-16 border-t border-white/[0.08] px-6 py-20 lg:px-12 lg:py-24 xl:px-16"
      >
        <div>
          <div className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-[#929292]">
            System Architecture
          </div>
          <h2 className="mt-2 text-[30px] font-medium tracking-[-0.025em] text-[#F5F5F5] sm:text-[34px]">
            One source of truth. Zero silent loss.
          </h2>
          <p className="mt-2.5 max-w-[600px] text-[14px] leading-relaxed text-[#929292]">
            PostgreSQL persists every workflow transition, lease, timer, and dead letter in
            atomic transactions. Redis provides low-latency wake-ups only — never authoritative
            state.
          </p>
        </div>

        {/* Minimal Monochrome Architecture SVG */}
        <div className="mt-10 overflow-hidden rounded-lg border border-white/[0.08] bg-[#101010] p-6 sm:p-10">
          <svg viewBox="0 0 1100 320" className="h-auto w-full" aria-label="PULSE Architecture Diagram">
            <defs>
              <marker
                id="arch-arrow"
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="rgba(255,255,255,0.3)" />
              </marker>
              <marker
                id="arch-arrow-gold"
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="rgba(181,154,98,0.75)" />
              </marker>
            </defs>

            <line
              x1="178"
              y1="120"
              x2="274"
              y2="120"
              stroke="rgba(255,255,255,0.22)"
              strokeWidth="1.25"
              markerEnd="url(#arch-arrow)"
            />
            <line
              x1="444"
              y1="120"
              x2="540"
              y2="120"
              stroke="rgba(181,154,98,0.65)"
              strokeWidth="1.35"
              markerEnd="url(#arch-arrow-gold)"
            />

            <path
              d="M 736 102 C 788 102, 800 68, 846 68"
              fill="none"
              stroke="rgba(255,255,255,0.22)"
              strokeWidth="1.25"
              markerEnd="url(#arch-arrow)"
              markerStart="url(#arch-arrow)"
            />
            <path
              d="M 736 138 C 788 138, 800 172, 846 172"
              fill="none"
              stroke="rgba(255,255,255,0.22)"
              strokeWidth="1.25"
              markerEnd="url(#arch-arrow)"
              markerStart="url(#arch-arrow)"
            />

            <path
              d="M 638 250 L 359 250 L 359 162"
              fill="none"
              stroke="rgba(255,255,255,0.16)"
              strokeWidth="1"
              strokeDasharray="4 6"
              markerEnd="url(#arch-arrow)"
            />
            <path
              d="M 736 250 L 948 250 L 948 214"
              fill="none"
              stroke="rgba(255,255,255,0.16)"
              strokeWidth="1"
              strokeDasharray="4 6"
              markerEnd="url(#arch-arrow)"
            />

            <circle r="3" fill="#B59A62">
              <animateMotion dur="4s" repeatCount="indefinite" path="M 178 120 L 540 120" />
            </circle>

            <g>
              <rect x="28" y="82" width="150" height="76" rx="6" fill="#171717" stroke="rgba(255,255,255,0.14)" />
              <text x="103" y="114" textAnchor="middle" fill="#F5F5F5" fontSize="13" fontWeight="500" fontFamily="Inter, sans-serif">Client / SDK</text>
              <text x="103" y="135" textAnchor="middle" fill="#929292" fontSize="10" fontFamily="JetBrains Mono, monospace">REST + idempotency</text>
            </g>

            <g>
              <rect x="274" y="82" width="170" height="76" rx="6" fill="#171717" stroke="rgba(255,255,255,0.16)" />
              <text x="359" y="114" textAnchor="middle" fill="#F5F5F5" fontSize="13" fontWeight="500" fontFamily="Inter, sans-serif">FastAPI Control Plane</text>
              <text x="359" y="135" textAnchor="middle" fill="#929292" fontSize="10" fontFamily="JetBrains Mono, monospace">POST /workflows · /signal</text>
            </g>

            <g>
              <rect x="540" y="72" width="196" height="96" rx="6" fill="#171717" stroke="rgba(181,154,98,0.6)" strokeWidth="1.25" />
              <text x="638" y="106" textAnchor="middle" fill="#D4BE8A" fontSize="9.5" fontFamily="JetBrains Mono, monospace" letterSpacing="1.6">SOURCE OF TRUTH</text>
              <text x="638" y="128" textAnchor="middle" fill="#F5F5F5" fontSize="14.5" fontWeight="600" fontFamily="Inter, sans-serif">PostgreSQL</text>
              <text x="638" y="149" textAnchor="middle" fill="#929292" fontSize="10" fontFamily="JetBrains Mono, monospace">events · tasks · leases · dlq</text>
            </g>

            <g>
              <rect x="846" y="30" width="204" height="76" rx="6" fill="#171717" stroke="rgba(255,255,255,0.14)" />
              <text x="948" y="62" textAnchor="middle" fill="#F5F5F5" fontSize="13" fontWeight="500" fontFamily="Inter, sans-serif">Scheduler</text>
              <text x="948" y="83" textAnchor="middle" fill="#929292" fontSize="10" fontFamily="JetBrains Mono, monospace">timers · cron · lease reap</text>
            </g>

            <g>
              <rect x="846" y="134" width="204" height="76" rx="6" fill="#171717" stroke="rgba(255,255,255,0.14)" />
              <text x="948" y="166" textAnchor="middle" fill="#F5F5F5" fontSize="13" fontWeight="500" fontFamily="Inter, sans-serif">Workers (N replicas)</text>
              <text x="948" y="187" textAnchor="middle" fill="#929292" fontSize="10" fontFamily="JetBrains Mono, monospace">fenced claims · replay</text>
            </g>

            <g>
              <rect x="540" y="224" width="196" height="52" rx="6" fill="#0B0B0B" stroke="rgba(255,255,255,0.12)" strokeDasharray="4 4" />
              <text x="638" y="247" textAnchor="middle" fill="#D8D8D8" fontSize="12" fontWeight="500" fontFamily="Inter, sans-serif">Redis</text>
              <text x="638" y="264" textAnchor="middle" fill="#929292" fontSize="9.5" fontFamily="JetBrains Mono, monospace">wake-ups &amp; liveness only</text>
            </g>

            <text x="455" y="242" textAnchor="middle" fill="#929292" fontSize="9" fontFamily="JetBrains Mono, monospace">pub/sub nudge</text>
            <text x="845" y="242" textAnchor="middle" fill="#929292" fontSize="9" fontFamily="JetBrains Mono, monospace">wake signal</text>
          </svg>
        </div>

        {/* Core Properties Grid */}
        <div className="mt-12">
          <div className="mb-5 font-mono text-[11px] uppercase tracking-[0.16em] text-[#929292]">
            Core Properties
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {GUARANTEES.map((g, idx) => (
              <motion.div
                key={g.id}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={{ duration: 0.42, delay: idx * 0.06, ease: 'easeOut' }}
                whileHover={{ y: -4 }}
                className="group relative overflow-hidden rounded-md border border-white/[0.08] bg-[#171717] p-6 transition-colors hover:border-[#B59A62]/45"
              >
                <span className="absolute inset-x-0 top-0 h-[1px] origin-left scale-x-0 bg-[#B59A62]/75 transition-transform duration-300 ease-out group-hover:scale-x-100" />
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[11px] font-medium tracking-[0.16em] text-[#B59A62]">
                    {g.id}
                  </span>
                  <span className="h-1.5 w-1.5 rounded-full bg-white/15 transition-colors duration-300 group-hover:bg-[#B59A62]" />
                </div>
                <div className="mt-2.5 text-[16.5px] font-medium text-[#F5F5F5]">{g.title}</div>
                <div className="mt-2 text-[14px] leading-relaxed text-[#A8A8A8]">{g.desc}</div>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-white/[0.08]">
        <div className="flex w-full flex-wrap items-center justify-between gap-4 px-6 py-8 text-[12px] text-[#929292] lg:px-12 xl:px-16">
          <div className="flex items-center gap-2.5">
            <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62]" />
            <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-[#F5F5F5]">
              PULSE
            </span>
            <span className="text-[#5A5A5A]">·</span>
            <span>Durable Workflow Orchestration</span>
          </div>
          <button
            type="button"
            onClick={onReplayIntro}
            className="font-mono text-[10.5px] uppercase tracking-[0.12em] transition hover:text-[#F5F5F5]"
          >
            Replay Intro
          </button>
        </div>
      </footer>
    </div>
  );
}
