import { motion } from 'framer-motion';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  CalendarClock,
  Cpu,
  GitBranch,
  History,
  LayoutDashboard,
  RotateCcw,
} from 'lucide-react';
import type { NavRoute } from '../types/api';

interface SidebarProps {
  activeRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  onGoHome: () => void;
  onReplayIntro: () => void;
  healthy: boolean | null;
  postgresOk: boolean;
  dlqCount: number;
  activeWorkerCount: number;
}

interface NavItem {
  id: NavRoute;
  label: string;
  icon: typeof LayoutDashboard;
  badge?: number;
  badgeDanger?: boolean;
}

export function Sidebar({
  activeRoute,
  onNavigate,
  onGoHome,
  onReplayIntro,
  healthy,
  postgresOk,
  dlqCount,
  activeWorkerCount,
}: SidebarProps) {
  const workspaceItems: NavItem[] = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'workflows', label: 'Workflows', icon: GitBranch },
    { id: 'events', label: 'Event History', icon: History },
    {
      id: 'workers',
      label: 'Workers',
      icon: Cpu,
      badge: activeWorkerCount > 0 ? activeWorkerCount : undefined,
    },
    {
      id: 'dlq',
      label: 'Dead Letter Queue',
      icon: AlertTriangle,
      badge: dlqCount > 0 ? dlqCount : undefined,
      badgeDanger: dlqCount > 0,
    },
  ];

  const engineeringItems: NavItem[] = [
    { id: 'schedules', label: 'Schedules', icon: CalendarClock },
    { id: 'observability', label: 'Observability', icon: Activity },
  ];

  const renderGroup = (title: string, items: NavItem[]) => (
    <div className="mb-7">
      <div className="mb-2 px-3 text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
        {title}
      </div>
      <nav className="flex flex-col gap-0.5">
        {items.map((item) => {
          const Icon = item.icon;
          const isActive = activeRoute === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onNavigate(item.id)}
              className={`group relative flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-[13px] transition-colors ${
                isActive
                  ? 'text-[#F5F5F5]'
                  : 'text-[#929292] hover:bg-white/[0.03] hover:text-[#F5F5F5]'
              }`}
            >
              {isActive && (
                <motion.span
                  layoutId="pulse-nav-active"
                  transition={{ type: 'spring', stiffness: 420, damping: 36 }}
                  className="absolute inset-0 rounded-md border border-white/[0.08] bg-[#171717]"
                />
              )}
              {isActive && (
                <motion.span
                  layoutId="pulse-nav-rail"
                  transition={{ type: 'spring', stiffness: 420, damping: 36 }}
                  className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-full bg-[#B59A62]"
                />
              )}
              <span className="relative z-10 flex items-center gap-2.5">
                <Icon
                  className={`h-4 w-4 transition-colors ${
                    isActive ? 'text-[#B59A62]' : 'text-[#929292] group-hover:text-[#F5F5F5]'
                  }`}
                />
                <span className="font-medium tracking-[-0.01em]">{item.label}</span>
              </span>
              {item.badge !== undefined && (
                <span
                  className={`relative z-10 rounded-full border px-1.5 py-0 font-mono text-[10px] leading-4 ${
                    item.badgeDanger
                      ? 'border-[#B84A4A]/40 bg-[#B84A4A]/15 text-[#D97C7C]'
                      : 'border-white/10 bg-white/[0.04] text-[#929292]'
                  }`}
                >
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );

  return (
    <aside className="flex h-screen w-[248px] shrink-0 flex-col border-r border-white/[0.08] bg-[#080808]">
      <div className="flex h-16 items-center border-b border-white/[0.08] px-5">
        <button
          type="button"
          onClick={() => onNavigate('overview')}
          className="flex items-center gap-2.5 text-left"
        >
          <span className="relative flex h-4 w-4 items-center justify-center rounded-full border border-[#B59A62]/60">
            <span className="h-1.5 w-1.5 rounded-full bg-[#B59A62]" />
            {healthy && (
              <span className="absolute inset-0 animate-ping rounded-full border border-[#B59A62]/30 [animation-duration:3s]" />
            )}
          </span>
          <span className="text-[14px] font-semibold tracking-[0.18em] text-[#F5F5F5]">
            PULSE
          </span>
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-3 py-6">
        {renderGroup('Workspace', workspaceItems)}
        {renderGroup('Engineering', engineeringItems)}
      </div>

      <div className="border-t border-white/[0.08] px-3 py-2.5">
        <div className="flex items-center justify-between gap-1">
          <button
            type="button"
            onClick={onGoHome}
            className="inline-flex items-center gap-1.5 rounded px-2 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-[#929292] transition hover:bg-white/[0.04] hover:text-[#F5F5F5]"
          >
            <ArrowLeft className="h-3 w-3" />
            Landing
          </button>
          <button
            type="button"
            onClick={onReplayIntro}
            className="inline-flex items-center gap-1 rounded px-2 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-[#929292] transition hover:bg-white/[0.04] hover:text-[#F5F5F5]"
            title="Replay opening animation"
          >
            <RotateCcw className="h-3 w-3" />
            Intro
          </button>
        </div>
      </div>

      <div className="border-t border-white/[0.08] px-4 py-3.5">
        <div className="flex items-center gap-2">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              healthy === true
                ? 'bg-[#B59A62]'
                : healthy === false
                  ? 'bg-[#B84A4A]'
                  : 'bg-[#929292]'
            }`}
          />
          <span className="text-[12px] text-[#F5F5F5]">
            {healthy === true
              ? 'Engine operational'
              : healthy === false
                ? 'Engine offline'
                : 'Connecting…'}
          </span>
        </div>
        <div className="mt-1 pl-3.5 font-mono text-[10px] uppercase tracking-[0.08em] text-[#929292]">
          {healthy === true
            ? `Postgres ${postgresOk ? 'connected' : 'degraded'}`
            : 'Check API at :8001'}
        </div>
      </div>
    </aside>
  );
}
