import { Activity, ExternalLink, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { API_BASE_URL, GRAFANA_URL, PROMETHEUS_URL, api } from '../api/client';

interface ObservabilityPageProps {
  healthy: boolean | null;
  postgresOk: boolean;
}

export function ObservabilityPage({ healthy, postgresOk }: ObservabilityPageProps) {
  const [metricsText, setMetricsText] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadMetrics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const raw = await api.getMetricsText();
      // Keep only Pulse-relevant lines first so the preview stays crisp, then fallback to raw.
      const lines = raw.split('\n');
      const pulseLines = lines.filter(
        (l) => l.includes('pulse_') || l.startsWith('# HELP pulse_') || l.startsWith('# TYPE pulse_'),
      );
      setMetricsText((pulseLines.length > 0 ? pulseLines : lines.slice(0, 80)).join('\n'));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMetrics();
  }, [loadMetrics]);

  const endpoints = [
    {
      label: 'Metrics Endpoint',
      url: `${API_BASE_URL}/metrics`,
      description: 'Live Prometheus exposition format served directly by FastAPI.',
      status: healthy === true ? 'ONLINE' : 'OFFLINE',
    },
    {
      label: 'Prometheus',
      url: PROMETHEUS_URL,
      description: 'Time-series metrics scraping and PromQL query explorer.',
      status: 'EXTERNAL',
    },
    {
      label: 'Grafana',
      url: GRAFANA_URL,
      description: 'Pre-provisioned Pulse dashboards (default admin / admin).',
      status: 'EXTERNAL',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.08] pb-5">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-[#929292]">
            Telemetry &amp; Health
          </div>
          <h1 className="mt-1 text-[24px] font-medium tracking-[-0.02em] text-[#F5F5F5]">
            Observability
          </h1>
          <p className="mt-1 text-[13px] text-[#929292]">
            Direct links to the real Prometheus, Grafana, and <code className="font-mono text-[#D8D8D8]">/metrics</code> endpoints.
          </p>
        </div>

        <button
          type="button"
          onClick={loadMetrics}
          className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#171717] px-3 py-1.5 text-[12px] text-[#F5F5F5] transition hover:border-white/20"
        >
          <RefreshCw className="h-3.5 w-3.5 text-[#929292]" />
          Scrape /metrics
        </button>
      </div>

      {/* Status Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {endpoints.map((ep) => (
          <a
            key={ep.label}
            href={ep.url}
            target="_blank"
            rel="noreferrer"
            className="group flex flex-col justify-between rounded-md border border-white/[0.08] bg-[#171717] p-5 transition hover:border-white/25"
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
                  {ep.status}
                </span>
                <ExternalLink className="h-3.5 w-3.5 text-[#929292] transition group-hover:text-[#B59A62]" />
              </div>
              <h2 className="mt-2.5 text-[15px] font-medium text-[#F5F5F5]">{ep.label}</h2>
              <p className="mt-1.5 text-[12.5px] leading-relaxed text-[#929292]">
                {ep.description}
              </p>
            </div>
            <div className="mt-4 truncate border-t border-white/[0.06] pt-3 font-mono text-[11px] text-[#D4BE8A]">
              {ep.url}
            </div>
          </a>
        ))}
      </div>

      {/* Health Summary */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-white/[0.08] bg-[#171717] px-5 py-4">
        <div className="flex items-center gap-3">
          <Activity className={`h-4 w-4 ${healthy ? 'text-[#B59A62]' : 'text-[#D97C7C]'}`} />
          <div>
            <div className="text-[13px] font-medium text-[#F5F5F5]">
              GET /health — {healthy === true ? '200 OK' : healthy === false ? 'Unavailable' : 'Checking…'}
            </div>
            <div className="font-mono text-[11px] text-[#929292]">
              postgres: {postgresOk ? 'ok' : 'unavailable'} · endpoint: {API_BASE_URL}/health
            </div>
          </div>
        </div>
      </div>

      {/* Live /metrics Preview */}
      <div className="rounded-md border border-white/[0.08] bg-[#171717]">
        <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-3.5">
          <div>
            <div className="text-[10px] font-medium uppercase tracking-[0.12em] text-[#929292]">
              Live Scrape Preview
            </div>
            <h2 className="mt-0.5 text-[13.5px] font-medium text-[#F5F5F5]">
              Pulse Metrics (GET /metrics)
            </h2>
          </div>
          {loading && <span className="font-mono text-[11px] text-[#929292]">Refreshing…</span>}
        </div>
        {error ? (
          <div className="p-5 text-[12.5px] text-[#D97C7C]">
            Failed to scrape /metrics: {error}
          </div>
        ) : (
          <pre className="max-h-[420px] overflow-auto bg-[#0B0B0B] p-4 font-mono text-[11.5px] leading-relaxed text-[#D8D8D8]">
            {metricsText || 'No metrics loaded.'}
          </pre>
        )}
      </div>
    </div>
  );
}
