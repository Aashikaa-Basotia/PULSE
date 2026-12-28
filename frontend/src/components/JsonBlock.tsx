import { Check, Copy } from 'lucide-react';
import { useState } from 'react';
import { prettyJson } from '../utils/format';

interface JsonBlockProps {
  data: unknown;
  maxHeightClass?: string;
}

export function JsonBlock({ data, maxHeightClass = 'max-h-72' }: JsonBlockProps) {
  const [copied, setCopied] = useState(false);
  const text = prettyJson(data);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="relative rounded-md border border-white/[0.08] bg-[#0B0B0B]">
      <button
        type="button"
        onClick={handleCopy}
        className="absolute right-2 top-2 inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#171717] px-2 py-1 font-mono text-[10px] uppercase tracking-[0.06em] text-[#929292] transition hover:border-white/20 hover:text-[#F5F5F5]"
      >
        {copied ? <Check className="h-3 w-3 text-[#B59A62]" /> : <Copy className="h-3 w-3" />}
        {copied ? 'Copied' : 'Copy'}
      </button>
      <pre
        className={`overflow-auto p-3.5 pr-20 font-mono text-[11.5px] leading-relaxed text-[#D8D8D8] ${maxHeightClass}`}
      >
        {text}
      </pre>
    </div>
  );
}
