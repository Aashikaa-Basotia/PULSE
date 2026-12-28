import { Handle, Position, type NodeProps } from 'reactflow';
import {
  Activity,
  Ban,
  CheckCircle2,
  Clock,
  Play,
  Radio,
  XCircle,
  CircleDot,
} from 'lucide-react';
import type { EventNodeData } from '../utils/graph';
import { formatTimeOnly } from '../utils/format';

function NodeIcon({ category }: { category: EventNodeData['category'] }) {
  const cls = 'h-3.5 w-3.5 shrink-0';
  switch (category) {
    case 'start':
      return <Play className={`${cls} text-[#B59A62]`} />;
    case 'activity':
      return <Activity className={`${cls} text-[#D8D8D8]`} />;
    case 'timer':
      return <Clock className={`${cls} text-[#929292]`} />;
    case 'signal':
      return <Radio className={`${cls} text-[#B59A62]`} />;
    case 'complete':
      return <CheckCircle2 className={`${cls} text-[#F5F5F5]`} />;
    case 'fail':
      return <XCircle className={`${cls} text-[#D97C7C]`} />;
    case 'cancel':
      return <Ban className={`${cls} text-[#929292]`} />;
    default:
      return <CircleDot className={`${cls} text-[#929292]`} />;
  }
}

export function EventNode({ data }: NodeProps<EventNodeData>) {
  const { event, subtitle, category, selected } = data;
  const isFail = category === 'fail';
  const isComplete = category === 'complete';

  const borderClass = selected
    ? isFail
      ? 'border-[#B84A4A] ring-1 ring-[#B84A4A]/40'
      : 'border-[#B59A62] ring-1 ring-[#B59A62]/30'
    : isFail
      ? 'border-[#B84A4A]/45 hover:border-[#B84A4A]/80'
      : isComplete
        ? 'border-white/20 hover:border-white/35'
        : 'border-white/[0.08] hover:border-white/25';

  return (
    <div
      className={`w-[228px] rounded-md border bg-[#171717] px-3.5 py-2.5 text-left transition-colors ${borderClass}`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!h-1.5 !w-1.5 !border-0 !bg-white/25"
      />
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#929292]">
          SEQ {String(event.seq).padStart(2, '0')}
        </span>
        <span className="font-mono text-[10px] text-[#929292]">
          {formatTimeOnly(event.created_at)}
        </span>
      </div>
      <div className="mt-1.5 flex items-center gap-2">
        <NodeIcon category={category} />
        <span className="truncate text-[12.5px] font-medium tracking-[-0.01em] text-[#F5F5F5]">
          {event.type}
        </span>
      </div>
      <div className="mt-1 truncate font-mono text-[10.5px] text-[#929292]">
        {subtitle}
      </div>
      <Handle
        type="source"
        position={Position.Right}
        className="!h-1.5 !w-1.5 !border-0 !bg-white/25"
      />
    </div>
  );
}
