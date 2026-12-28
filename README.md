# PULSE

A durable workflow engine with event-sourced history, deterministic replay, lease-based task distribution with fencing tokens, idempotent activities, retries with backoff, dead-letter queues, and a chaos test suite that proves its guarantees.

## Architecture

```mermaid
flowchart LR
  Client[Client / SDK] -->|HTTP| API[FastAPI API]
  API -->|ACID SQL| PG[(PostgreSQL\nSource of Truth)]
  Scheduler[Scheduler / Reaper\nTimers, Leases, Cron] -->|SKIP LOCKED| PG
  Workers[Workers xN\nHeartbeat + Replay] -->|SKIP LOCKED + Fencing| PG
  Workers -->|Idempotency-Key| External[External Services\nPayment / Inventory]
  API -.->|/metrics| Prom[Prometheus]
  Prom --> Grafana[Grafana Dashboard]
  API -.->|Optional liveness| Redis[(Redis)]
```

## Guarantees

| # | Guarantee | Proven By |
| --- | --- | --- |
| G1 | No task is executed by two workers at once while a valid lease exists | `tests/integration/test_step2_workers.py` (concurrent claim & complete 1,000 tasks) |
| G2 | A stale worker (frozen, then resumed) cannot overwrite newer state | `tests/integration/test_step2_workers.py` & `test_step3_reliability.py` (fencing tokens) |
| G3 | A crash at any point loses no workflow | `tests/chaos/test_chaos.py` (100 order sagas, 5 worker containers, random `SIGKILL`s + payment faults) |
| G4 | External side effects are applied at most once per logical activity | `tests/integration/test_step3_reliability.py` & `tests/chaos/test_chaos.py` (`activity_results` + `Idempotency-Key`) |
| G5 | Retries follow configured backoff and end in the DLQ | `tests/unit/test_retry.py` & `tests/integration/test_step3_reliability.py` |
| G6 | Replaying the history reproduces the same workflow state | `tests/unit/test_replay.py` & `tests/integration/test_step4_replay.py` |
| G7 | Duplicate API requests do not create duplicate workflows | `tests/integration/test_step1_api.py` (`ON CONFLICT (client_key) DO NOTHING`) |

## Benchmarks

Measured on Windows 11 (16 logical cores), Python `3.12.14`, PostgreSQL `16.14` — full report and reproduction steps in [docs/benchmarks.md](docs/benchmarks.md).

- **Task claim throughput (`FOR UPDATE SKIP LOCKED`):** 1 worker = **397.0 tasks/s** | 4 workers = **1,361.9 tasks/s** | 8 workers = **2,209.7 tasks/s**
- **Activity-to-workflow latency:** p50 = **10.68 ms** | p99 = **16.64 ms** | mean = **10.11 ms**
- **Event append latency (`append_event`):**
  - Single workflow (200 sequential): p50 = **5.12 ms** | p99 = **8.95 ms**
  - 8 concurrent workflows (200 total): p50 = **5.36 ms** | p99 = **16.22 ms**
- **Crash recovery time (reaper interval `0.2s`):** lease `1.0s` → **1.09s** | `3.0s` → **3.05s** | `5.0s` → **5.22s**
- **`FOR UPDATE SKIP LOCKED` vs. naive `FOR UPDATE` (8 claimers, 300 tasks):** **2,515.5** vs. **702.8 tasks/s** (**3.58x speedup**)

## Quick Start

```bash
docker compose up -d --build --wait --scale worker=5
```

- **API:** `http://localhost:8000` (health: `/health`, metrics: `/metrics`)
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3000` (default `admin` / `admin`, dashboard: **PULSE Durable Workflow Engine**)

> **Windows / occupied-port note:** If host ports `5432` or `8000` are already in use, override them via environment variables:
> ```powershell
> $env:POSTGRES_PORT="5433"; $env:API_PORT="8001"; $env:PAYMENT_PORT="8002"; $env:INVENTORY_PORT="8003"
> docker compose up -d --build --wait --scale worker=5
> ```

## Running Tests & Chaos Suite

Stop live `worker`/`scheduler` containers before running local integration tests against the same Postgres instance:

```powershell
docker compose stop worker scheduler
$env:DATABASE_URL="postgresql://pulse:pulse@localhost:5433/pulse"
.venv\Scripts\pytest.exe tests/unit tests/integration -v
docker compose start scheduler worker
```

Run the one-command **G3 chaos suite** (100 order sagas, 5 worker containers, random `SIGKILL`s, injected HTTP 500s + latency):

```powershell
# Windows
.\scripts\run_chaos.ps1

# Linux / macOS
./scripts/run_chaos.sh
```

Run the reproducible benchmarks:

```powershell
$env:DATABASE_URL="postgresql://pulse:pulse@localhost:5433/pulse"
.venv\Scripts\python.exe -m tests.load.benchmarks
```

## Example Workflows

- [examples/order_saga.py](examples/order_saga.py) — reserve inventory, charge payment (retries), sleep, ship; compensates with release on failure.
- [examples/payment_settlement.py](examples/payment_settlement.py) — batch settlement with timer window, retries, and DLQ isolation.
- [examples/report_generation.py](examples/report_generation.py) — slow multi-step job protected by background lease heartbeats.
- [examples/data_pipeline.py](examples/data_pipeline.py) — extract → transform → load with distinct per-step `RetryPolicy`.

## Future Work

- History table partitioning and `continue-as-new` to bound `O(history)` replay cost.
- `LISTEN/NOTIFY` or Redis wake-up streams to eliminate idle polling load.
- Parallel activity fan-out (`gather`) and per-activity rate limiting.
- Multi-region replication and sharded task queues.
- Dev web UI and LangGraph activity adapter.
