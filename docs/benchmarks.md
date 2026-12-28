# PULSE Benchmark Report

Generated: `2026-12-28T14:28:25.822816+00:00`

## Environment

- **OS:** `Windows-11-10.0.26300-SP0`
- **CPU:** `Intel64 Family 6 Model 183 Stepping 1, GenuineIntel` (16 logical cores)
- **Python:** `3.12.14`
- **PostgreSQL:** `16.14 (Debian 16.14-1.pgdg13+1)`

## Reproducing

```powershell
$env:DATABASE_URL="postgresql://pulse:pulse@localhost:5433/pulse"
.venv\Scripts\python.exe -m tests.load.benchmarks
```

*(Ensure live `worker`/`scheduler` containers are stopped so they do not compete with the benchmark tables.)*

## 1. Task Claim Throughput (`FOR UPDATE SKIP LOCKED`)

| Workers | Tasks Claimed | Elapsed | Throughput (tasks/sec) |
| ---: | ---: | ---: | ---: |
| 1 | 400 | 1.008s | 397.0 |
| 4 | 400 | 0.294s | 1361.9 |
| 8 | 400 | 0.181s | 2209.7 |

## 2. Activity-to-Workflow Latency

Measured from `complete_task_atomic` (marking activity `DONE` and enqueuing next `WORKFLOW` task) to `claim_task` acquiring that `WORKFLOW` task (`n=100`).

| Metric | Latency (ms) |
| --- | ---: |
| p50 | 10.68 |
| p99 | 16.64 |
| mean | 10.11 |

## 3. Event Append Latency (`append_event` with `FOR UPDATE` parent lock)

| Scenario | Appends | p50 (ms) | p99 (ms) | mean (ms) |
| --- | ---: | ---: | ---: | ---: |
| Single workflow (sequential) | 200 | 5.12 | 8.95 | 5.04 |
| 8 concurrent workflows | 200 | 5.36 | 16.22 | 6.45 |

## 4. Crash Recovery Time vs. Lease Length

Simulated worker crash (stops heartbeating immediately after claim) with reaper polling every `0.2s`.

| Lease Length | Recovery Time |
| ---: | ---: |
| 1.0s | 1.09s |
| 3.0s | 3.05s |
| 5.0s | 5.22s |

## 5. `FOR UPDATE SKIP LOCKED` vs. Naive `FOR UPDATE` (8 Concurrent Claimers)

| Strategy | Tasks Claimed | Elapsed | Throughput (tasks/sec) |
| --- | ---: | ---: | ---: |
| `FOR UPDATE SKIP LOCKED` | 300 | 0.119s | 2515.5 |
| Naive `FOR UPDATE` | 300 | 0.427s | 702.8 |

`SKIP LOCKED` vs naive speedup: **3.58x**
