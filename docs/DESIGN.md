# PULSE Design Decisions

This document records the core architectural decisions, trade-offs, and rejected alternatives in PULSE.

## 1. PostgreSQL as the Single Source of Truth (over Kafka or Redis)

**Decision:** All workflow state, event history, task queues, leases, timers, cron schedules, idempotency caches, and dead-letter records live in PostgreSQL. Redis is reserved strictly for non-authoritative liveness/wake-ups.

**Why:**
- Atomic cross-table state transitions (`tasks`, `workflow_events`, `activity_results`, `timers`, `workflows`) execute inside a single ACID transaction.
- Eliminates dual-write consistency bugs between a broker (Kafka/RabbitMQ) and a database.
- Operational simplicity for single-cluster deployments while still handling >2,200 task claims/sec on a single Postgres 16 container (see [benchmarks.md](benchmarks.md)).

**Rejected alternatives:**
- *Redis as the primary queue:* A crash or eviction can lose tasks or break lease correctness.
- *Kafka for event/task transport:* Strong throughput at massive scale, but introduces consumer-group rebalancing complexity and requires an outbox pattern to stay consistent with Postgres.

## 2. Task Claiming with `FOR UPDATE SKIP LOCKED`

**Decision:** Workers claim tasks using:
```sql
UPDATE tasks SET
  status = 'LEASED',
  lease_owner = $1,
  lease_expires_at = now() + make_interval(secs => $2),
  fencing_token = nextval('fencing_seq'),
  attempt = attempt + 1
WHERE id = (
  SELECT id FROM tasks
  WHERE status = 'PENDING' AND run_at <= now()
  ORDER BY run_at
  FOR UPDATE SKIP LOCKED
  LIMIT 1
)
RETURNING *;
```

**Why:** Allows `N` concurrent workers to poll the same table without blocking behind another worker's row lock or double-claiming a task. Measured **3.58x faster** than naive `FOR UPDATE` at 8 concurrent claimers (2,515.5 vs. 702.8 tasks/sec).

**Rejected alternatives:**
- *Naive `FOR UPDATE`:* Contenders serialize on the head-of-line row lock.
- *Global advisory lock:* Completely eliminates concurrency across workers.

## 3. Monotonic Fencing Tokens Against Split-Brain Writes

**Decision:** Every task claim assigns a monotonically increasing `fencing_token` from `fencing_seq`. Every lease renewal, completion, failure, and workflow task commit verifies `WHERE id = $1 AND fencing_token = $2 AND status = 'LEASED'` inside the transaction.

**Why:** A worker that stalls (GC pause, VM freeze, network hiccup) past its lease expiry can wake up and still think it owns the task. Leases alone cannot stop the late write; the fencing token guarantees its write matches 0 rows and is discarded.

## 4. Lease Duration Trade-off

**Decision:** Configurable via `WORKER_LEASE_SECONDS` (default `30s` in library code, `10s` in `docker-compose.yml`), with heartbeats running every `lease_seconds / 3`.

**Trade-off:**
- Shorter leases recover faster from `SIGKILL` (measured: `1.0s` lease → `1.09s` recovery, `5.0s` lease → `5.22s` recovery), but increase heartbeat write traffic and the risk of false expiries during transient pauses.
- Longer leases reduce DB write load at the cost of slower crash recovery.

## 5. Parent Workflow Row Lock for Gapless Event `seq`

**Decision:** `append_event` always runs inside a transaction that first executes `SELECT id FROM workflows WHERE id = $1 FOR UPDATE`, then computes `COALESCE(MAX(seq), 0) + 1`.

**Why:** Concurrent signals, cancellations, timer firings, and activity completions serialize cleanly per workflow so `seq` stays strictly gapless (`1..N`) with `PRIMARY KEY (workflow_id, seq)` as the final backstop.

**Trade-off:** Serializes writes within a *single* workflow (~5.12 ms p50 sequential) while allowing full parallelism across *different* workflows (5.36 ms p50 across 8 concurrent workflows).

## 6. Effectively-Once vs. Exactly-Once Side Effects

**Decision:** Provide at-least-once task execution combined with deterministic idempotency keys (`{workflow_id}:{command_id}`), a Postgres `activity_results` cache, and forwarding the key as an `Idempotency-Key` HTTP header to downstream services.

**Why:** True exactly-once execution across a network boundary is impossible (a worker can crash after the remote service commits but before the local DB records the result). Caching + downstream `Idempotency-Key` deduplication delivers effectively-once side effects.

## 7. `O(history)` Deterministic Replay & Future Continue-As-New

**Decision:** On each `WORKFLOW` task, PULSE loads the ordered `workflow_events` and re-executes the Python workflow function from the top, returning recorded results for completed commands and raising `NonDeterminismError` if a command diverges.

**Trade-off:** Simple, bug-resistant, and easy to reason about for MVP workflows. Cost grows `O(history)` per step.

**Future evolution:** Add history length limits and `continue-as-new` (checkpointing state into a fresh workflow execution), plus optional history table partitioning and `LISTEN/NOTIFY` wake-ups to reduce polling load at millions of workflows.
