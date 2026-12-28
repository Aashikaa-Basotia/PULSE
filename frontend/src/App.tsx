import { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import { IntroSequence } from './components/IntroSequence';
import { LandingPage } from './pages/LandingPage';
import type { DeadLetter, WorkerInfo, Workflow } from './types/api';

const POLL_INTERVAL_MS = 4000;

export function App() {
  const [showIntro, setShowIntro] = useState(true);
  const [healthy, setHealthy] = useState<boolean | null>(null);
  const [postgresOk, setPostgresOk] = useState(false);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [workers, setWorkers] = useState<WorkerInfo[]>([]);
  const [dlq, setDlq] = useState<DeadLetter[]>([]);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  const handleIntroComplete = useCallback(() => {
    setShowIntro(false);
  }, []);

  const handleReplayIntro = useCallback(() => {
    setShowIntro(true);
  }, []);

  const refreshAll = useCallback(async () => {
    const [healthRes, wfRes, workerRes, dlqRes] = await Promise.allSettled([
      api.getHealth(),
      api.getWorkflows({ limit: 100 }),
      api.getWorkers(100),
      api.getDeadLetters(100),
    ]);

    if (healthRes.status === 'fulfilled') {
      setHealthy(healthRes.value.status === 'ok');
      setPostgresOk(healthRes.value.postgres === 'ok');
    } else {
      setHealthy(false);
      setPostgresOk(false);
    }

    if (wfRes.status === 'fulfilled') {
      setWorkflows(wfRes.value);
    }
    if (workerRes.status === 'fulfilled') {
      setWorkers(workerRes.value);
    }
    if (dlqRes.status === 'fulfilled') {
      setDlq(dlqRes.value);
    }

    setLastUpdated(new Date());
  }, []);

  useEffect(() => {
    refreshAll();
    const id = window.setInterval(refreshAll, POLL_INTERVAL_MS);
    return () => window.clearInterval(id);
  }, [refreshAll]);

  return (
    <div className="min-h-screen bg-[#080808] text-[#F5F5F5]">
      <LandingPage
        workflows={workflows}
        workers={workers}
        dlq={dlq}
        healthy={healthy}
        postgresOk={postgresOk}
        lastUpdated={lastUpdated}
        onRefresh={refreshAll}
        onReplayIntro={handleReplayIntro}
      />

      {showIntro && <IntroSequence onComplete={handleIntroComplete} />}
    </div>
  );
}

export default App;
