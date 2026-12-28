import type { Edge, Node } from 'reactflow';
import type { WorkflowEvent } from '../types/api';
import { isFailureEvent } from './format';

export interface EventNodeData {
  event: WorkflowEvent;
  subtitle: string;
  category: 'start' | 'activity' | 'timer' | 'signal' | 'complete' | 'fail' | 'cancel' | 'other';
  selected?: boolean;
}

function getCategory(type: string): EventNodeData['category'] {
  if (type === 'WorkflowStarted') return 'start';
  if (type.startsWith('Activity')) return isFailureEvent(type) ? 'fail' : 'activity';
  if (type.startsWith('Timer')) return 'timer';
  if (type.startsWith('Signal')) return 'signal';
  if (type === 'WorkflowCompleted') return 'complete';
  if (type === 'WorkflowFailed' || isFailureEvent(type)) return 'fail';
  if (type === 'WorkflowCancelled') return 'cancel';
  return 'other';
}

function getSubtitle(event: WorkflowEvent): string {
  const p = event.payload ?? {};
  if (typeof p.activity_name === 'string') return p.activity_name;
  if (typeof p.name === 'string') return p.name;
  if (typeof p.workflow_type === 'string') return p.workflow_type;
  if (typeof p.type === 'string') return p.type;
  if (typeof p.timer_id === 'string') return `timer: ${p.timer_id}`;
  if (typeof p.error === 'string') return p.error.slice(0, 42);
  if (typeof p.delay_seconds === 'number') return `delay ${p.delay_seconds}s`;
  if (typeof p.status === 'string') return p.status;
  return `seq ${event.seq}`;
}

export function buildExecutionGraph(
  events: WorkflowEvent[],
  selectedSeq: number | null,
): { nodes: Node<EventNodeData>[]; edges: Edge[] } {
  const sorted = [...events].sort((a, b) => a.seq - b.seq);
  const cols = 4;
  const xSpacing = 270;
  const ySpacing = 132;

  const nodes: Node<EventNodeData>[] = sorted.map((event, idx) => {
    const row = Math.floor(idx / cols);
    const colInRow = idx % cols;
    // Serpentine layout so edges flow naturally across rows without long crossovers.
    const col = row % 2 === 0 ? colInRow : cols - 1 - colInRow;
    const category = getCategory(event.type);

    return {
      id: `evt-${event.seq}`,
      type: 'eventNode',
      position: {
        x: col * xSpacing + 40,
        y: row * ySpacing + 40,
      },
      data: {
        event,
        subtitle: getSubtitle(event),
        category,
        selected: selectedSeq === event.seq,
      },
    };
  });

  const edges: Edge[] = [];
  for (let i = 0; i < sorted.length - 1; i += 1) {
    const src = sorted[i];
    const dst = sorted[i + 1];
    const failedEdge = isFailureEvent(dst.type);
    const completedEdge = dst.type === 'WorkflowCompleted';
    edges.push({
      id: `edge-${src.seq}-${dst.seq}`,
      source: `evt-${src.seq}`,
      target: `evt-${dst.seq}`,
      type: 'smoothstep',
      animated: dst.type === 'ActivityScheduled' || dst.type === 'TimerStarted',
      style: {
        stroke: failedEdge
          ? 'rgba(184, 74, 74, 0.7)'
          : completedEdge
            ? 'rgba(181, 154, 98, 0.7)'
            : 'rgba(255, 255, 255, 0.16)',
        strokeWidth: 1.25,
      },
    });
  }

  return { nodes, edges };
}
