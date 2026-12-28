import { X } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import type { Workflow } from '../types/api';

interface StartWorkflowModalProps {
  open: boolean;
  onClose: () => void;
  onStarted: (workflow: Workflow) => void;
}

const DEFAULT_INPUT = `{
  "order_id": "ord-ui-001",
  "amount": 4999,
  "items": [{ "sku": "widget", "qty": 1 }]
}`;

export function StartWorkflowModal({ open, onClose, onStarted }: StartWorkflowModalProps) {
  const [workflowType, setWorkflowType] = useState('order_workflow');
  const [clientKey, setClientKey] = useState('');
  const [inputJson, setInputJson] = useState(DEFAULT_INPUT);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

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
      const wf = await api.startWorkflow({
        type: workflowType.trim(),
        input: parsed,
        client_key: clientKey.trim() || undefined,
      });
      onStarted(wf);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : (err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-[2px]">
      <div className="w-full max-w-lg rounded-md border border-white/[0.1] bg-[#171717] p-6">
        <div className="flex items-start justify-between">
          <div>
            <h2 className="text-[15px] font-medium text-[#F5F5F5]">Start Workflow</h2>
            <p className="mt-1 text-[12px] text-[#929292]">
              Dispatch a new execution via <code className="font-mono text-[#D4BE8A]">POST /workflows</code>
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-[#929292] transition hover:bg-white/5 hover:text-[#F5F5F5]"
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
              Client Key (optional idempotency key)
            </label>
            <input
              type="text"
              value={clientKey}
              onChange={(e) => setClientKey(e.target.value)}
              className="w-full rounded-md border border-white/[0.1] bg-[#080808] px-3 py-2 font-mono text-[12.5px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
              placeholder="e.g. order-req-123"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              Input JSON
            </label>
            <textarea
              rows={6}
              value={inputJson}
              onChange={(e) => setInputJson(e.target.value)}
              className="w-full rounded-md border border-white/[0.1] bg-[#080808] px-3 py-2 font-mono text-[12px] text-[#F5F5F5] outline-none focus:border-[#B59A62]"
            />
          </div>

          {error && (
            <div className="rounded border border-[#B84A4A]/40 bg-[#B84A4A]/10 px-3 py-2 text-[12px] text-[#D97C7C]">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-white/[0.1] px-3.5 py-2 text-[12px] text-[#929292] transition hover:text-[#F5F5F5]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-md border border-[#B59A62]/60 bg-[#B59A62]/15 px-4 py-2 text-[12px] font-medium text-[#F5F5F5] transition hover:bg-[#B59A62]/25 disabled:opacity-50"
            >
              {submitting ? 'Starting…' : 'Start Execution'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
