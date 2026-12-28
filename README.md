# PULSE

**Durable Workflow Engine** — *Workflows. Never lost.*

A general-purpose, Temporal-inspired durable workflow orchestration platform built with **Python 3.12**, **FastAPI**, **PostgreSQL** (`asyncpg`, raw SQL only — no ORM), **Redis**, **OpenTelemetry**, **Prometheus**, **Grafana**, and a **React + TypeScript + Vite** live web interface.

PULSE executes multi-step Python workflows reliably across multiple workers even when workers crash (`SIGKILL`), networks drop, requests are duplicated, or external services fail.

---

## Highlights

- **Event-sourced execution & deterministic replay:** Workflows are plain `async` Python functions; state is reconstructed from an append-only, gapless `workflow_events` log (`SELECT ... FOR UPDATE` parent locking).
- **Non-blocking concurrent workers:** Tasks are claimed safely across `N` workers using `FOR UPDATE SKIP LOCKED` with configurable leases and background heartbeats.
- **Split-brain protection via fencing tokens:** Every lease increments `fencing_seq`; stale workers that freeze past lease expiry have their writes rejected conditionally.
- **Effectively-once side effects:** Combines at-least-once execution with deterministic idempotency keys (`workflow_id:command_id`), cached `activity_results`, and downstream `Idempotency-Key` propagation.
- **Retries, backoff & DLQ:** Per-activity `RetryPolicy` with full-jitter exponential backoff, durable dead-letter queue (`dead_letters`), and one-click redrive API.
- **Timers, signals, cancellation & cron:** Durable `ctx.sleep()`, external signals, cancellation, and advisory-safe cron scheduling (`schedule_id:run_time` idempotency).
- **Chaos-tested & benchmarked:** Verified under random worker `SIGKILL`s and injected payment faults, with reproducible throughput and latency benchmarks.
- **Full-stack observability & live UI:** Structured JSON logs, OpenTelemetry traces, Prometheus metrics, Grafana dashboards, and a monochrome React web interface with an SVG/GSAP heartbeat intro and live API telemetry.

---

## Architecture

```mermaid
flowchart LR
  User[Browser] --> Web[React + Vite UI]
  Web -->|REST / Polling| API[FastAPI Control Plane]
  Client[Client / SDK] -->|HTTP + client_key| API
  API -->|ACID SQL| PG[(PostgreSQL\nSingle Source of Truth)]
  Scheduler[Scheduler / Reaper\nTimers, Leases, Cron] -->|SKIP LOCKED| PG
  Workers[Workers xN\nHeartbeat + Replay] -->|SKIP LOCKED + Fencing| PG
  Workers -->|Idempotency-Key| External[External Services\nPayment / Inventory]
  API -.->|/metrics| Prom[Prometheus]
  Prom --> Grafana[Grafana Dashboard]
  API -.->|Optional liveness / wake-ups| Redis[(Redis)]
```

> **Correctness rule:** PostgreSQL is the single source of truth for workflows, event history, tasks, leases, fencing tokens, timers, schedules, and dead letters. Redis is used solely for optional liveness/wake-ups—losing all Redis data never breaks correctness.

---

## Core Guarantees (G1–G7)

Every guarantee is backed by automated tests in `tests/`.

| # | Guarantee | Proven By |
| --- | --- | --- |
| **G1** | No task is executed by two workers at once while a valid lease exists | `tests/integration/test_step2_workers.py` (concurrent claim & complete) |
| **G2** | A stale worker (frozen past lease expiry, then resumed) cannot overwrite newer state | `tests/integration/test_step2_workers.py`, `tests/integration/test_step3_reliability.py` (fencing tokens) |
| **G3** | A crash at any point loses no workflow | `tests/chaos/test_chaos.py` (100 order sagas, 5 worker containers, random `SIGKILL`s + payment faults) |
| **G4** | External side effects are applied at most once per logical activity | `tests/integration/test_step3_reliability.py`, `tests/chaos/test_chaos.py` (`activity_results` + `Idempotency-Key`) |
| **G5** | Retries follow configured exponential backoff with jitter and end in the DLQ | `tests/unit/test_retry.py`, `tests/integration/test_step3_reliability.py` |
| **G6** | Replaying the event history reproduces the same workflow state and commands | `tests/unit/test_replay.py`, `tests/integration/test_step4_replay.py` |
| **G7** | Duplicate API requests with the same `client_key` do not create duplicate workflows | `tests/integration/test_step1_api.py` (`ON CONFLICT (client_key) DO NOTHING`) |

> **On G4 (Honesty Note):** True exactly-once execution across a network boundary is impossible. PULSE provides **at-least-once execution + stable idempotency keys + persisted `activity_results`**, achieving *effectively-once* side effects when downstream services honor `Idempotency-Key`.

---

## Benchmarks

Measured on Windows 11 (16 logical cores), Python `3.12.14`, PostgreSQL `16.14` — full methodology and reproduction steps in [docs/benchmarks.md](docs/benchmarks.md).

| Benchmark | Result |
| --- | --- |
| **Task claim throughput (`FOR UPDATE SKIP LOCKED`)** | 1 worker: **397.0 tasks/s** · 4 workers: **1,361.9 tasks/s** · 8 workers: **2,209.7 tasks/s** |
| **Activity-to-workflow latency** | p50: **10.68 ms** · p99: **16.64 ms** · mean: **10.11 ms** |
| **Event append latency (200 sequential, 1 workflow)** | p50: **5.12 ms** · p99: **8.95 ms** |
| **Event append latency (200 total, 8 concurrent workflows)** | p50: **5.36 ms** · p99: **16.22 ms** |
| **Crash recovery time (`0.2s` reaper interval)** | Lease `1.0s` → **1.09s** · `3.0s` → **3.05s** · `5.0s` → **5.22s** |
| **`SKIP LOCKED` vs. naive `FOR UPDATE` (8 claimers, 300 tasks)** | **2,515.5** vs. **702.8 tasks/s** (**3.58x speedup**) |

---

## Quick Start

### 1. Start the Backend Stack

```bash
docker compose up -d --build --wait --scale worker=5
```

- **FastAPI API:** `http://localhost:8000` (health: `/health`, metrics: `/metrics`)
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3000` (default `admin` / `admin`, dashboard: **PULSE Durable Workflow Engine**)

> **Windows / occupied-port override:** If host ports `5432` or `8000` are already in use:
> ```powershell
> $env:POSTGRES_PORT="5433"; $env:API_PORT="8001"; $env:PAYMENT_PORT="8002"; $env:INVENTORY_PORT="8003"
> docker compose up -d --build --wait --scale worker=5
> ```

### 2. Start the Frontend (`frontend/`)

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173/`. Set `VITE_API_URL` if your API runs on a different host/port (defaults to `http://localhost:8001`).

- Plays the pure SVG + GSAP **heartbeat opening sequence** (`SKIP INTRO` button top-right, `Replay Intro` link in hero/footer).
- Reveals the full-width monochrome landing page with:
  - Editorial hero (`Workflows. Never lost.`) + live animated execution pipeline preview
  - Capability strip (`DURABLE`, `REPLAY`, `DISTRIBUTED`, `RESILIENT`)
  - Live telemetry section powered by real API calls (`GET /health`, `GET /workflows`, `GET /workers`, `GET /dlq`) with animated KPI cards and Recharts visualizations
  - Interactive architecture diagram & core engine properties (`01`–`07`)

---

## API Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Engine & PostgreSQL health check |
| `GET` | `/metrics` | Prometheus exposition metrics (refreshes DB gauges on scrape) |
| `POST` | `/workflows` | Start a workflow (supports idempotent `client_key`) |
| `GET` | `/workflows` | List workflows (filter by `status`, `limit`) |
| `GET` | `/workflows/{id}` | Fetch a workflow by UUID |
| `GET` | `/workflows/{id}/events` | Fetch ordered event history (`seq`) |
| `POST` | `/workflows/{id}/signal` | Send a named signal with JSON payload |
| `POST` | `/workflows/{id}/cancel` | Cancel a running workflow |
| `GET` | `/workers` | List worker lease & fencing telemetry |
| `GET` | `/dlq` | List dead-lettered tasks |
| `POST` | `/dlq/{task_id}/redrive` | Re-queue a dead-lettered task for retry |
| `GET` | `/schedules` | List cron schedules |
| `POST` | `/schedules` | Create a new cron schedule |

---

## Testing, Chaos Suite & Benchmarks

Stop live `worker` and `scheduler` containers before running local integration tests against the same PostgreSQL instance:

```powershell
docker compose stop worker scheduler
$env:DATABASE_URL="postgresql://pulse:pulse@localhost:5433/pulse"
.venv\Scripts\pytest.exe tests/unit tests/integration -v
docker compose start scheduler worker
```

Run the one-command **G3 Chaos Suite** (100 order sagas, 5 worker containers, random `SIGKILL`s, injected HTTP 500s + slow responses):

```powershell
# Windows
.\scripts\run_chaos.ps1

# Linux / macOS
./scripts/run_chaos.sh
```

Run the reproducible benchmark suite:

```powershell
$env:DATABASE_URL="postgresql://pulse:pulse@localhost:5433/pulse"
.venv\Scripts\python.exe -m tests.load.benchmarks
```

---

## Example Workflows

- [examples/order_saga.py](examples/order_saga.py) — Reserve inventory, charge payment (retries), sleep, ship; compensates by releasing inventory on payment failure.
- [examples/payment_settlement.py](examples/payment_settlement.py) — Batch settlement with a timer window, retries, and DLQ isolation.
- [examples/report_generation.py](examples/report_generation.py) — Slow multi-step job protected by background lease heartbeats.
- [examples/data_pipeline.py](examples/data_pipeline.py) — Extract → transform → load pipeline with distinct per-step `RetryPolicy`.

---

## Repository Layout

```text
PULSE/
  README.md                 # Overview, architecture, guarantees, benchmarks, quick start
  docker-compose.yml        # Full stack: Postgres, Redis, API, Scheduler, N Workers, Fakes, Prometheus, Grafana
  docs/
    DESIGN.md               # Architecture decisions, trade-offs, and rejected alternatives
    benchmarks.md           # Full benchmark methodology and measured results
  engine/
    api/                    # FastAPI routes and Pydantic schemas
    core/                   # Replay engine, workflow context, commands, determinism checks
    store/                  # Raw SQL queries, transactions, and numbered migrations
    worker/                 # Task claiming, lease heartbeats, dispatcher, activity runner
    scheduler/              # Durable timers, expired-lease reaper, cron scheduler
    observability/          # Structured JSON logging, Prometheus metrics, OpenTelemetry tracing
  sdk/                      # @workflow, @activity, RetryPolicy, client helpers
  examples/                 # order_saga, payment_settlement, report_generation, data_pipeline
  fakes/                    # Fault-injectable fake payment and inventory services
  frontend/                 # React + TypeScript + Vite + Tailwind + GSAP + Recharts UI
  prometheus/ & grafana/    # Scrape config and pre-provisioned PULSE dashboard
  scripts/                  # One-command chaos test scripts (run_chaos.ps1 / run_chaos.sh)
  tests/
    unit/                   # Replay and retry/backoff unit tests
    integration/            # G1–G7, scheduler, examples, and observability integration tests
    chaos/                  # SIGKILL + fault-injection chaos suite
    load/                   # Throughput, latency, recovery, and SKIP LOCKED benchmarks
```

---

## Observability

- **Metrics (`/metrics`):** Queue depth, task claim rate, lease expirations, retries, DLQ size, and workflow/event gauges refreshed from PostgreSQL.
- **Grafana:** Pre-provisioned **PULSE Durable Workflow Engine** dashboard at `http://localhost:3000`.
- **Tracing:** OpenTelemetry trace/span instrumentation in `engine/observability/tracing.py`.
- **Logging:** Structured JSON logs via `engine/observability/logging.py`.

---

## Design Decisions & Future Work

See [docs/DESIGN.md](docs/DESIGN.md) for trade-offs and rejected alternatives.

**Planned / Future Work:**
- History table partitioning and `continue-as-new` to bound `O(history)` replay cost on long-lived workflows.
- `LISTEN/NOTIFY` or Redis Streams wake-ups to eliminate idle polling load at very high worker counts.
- Parallel activity fan-out (`gather`) and per-activity rate limiting.
- Multi-region replication and sharded task queues.
- Multi-language SDKs and a thin LangGraph adapter running graph nodes as durable activities.
- Re-exposing the dedicated interactive sub-views already present under `frontend/src/pages/` (`WorkflowsPage`, `EventHistoryPage`, `WorkersPage`, `DeadLetterQueuePage`, `SchedulesPage`, `ObservabilityPage`) alongside the streamlined single-page showcase.
