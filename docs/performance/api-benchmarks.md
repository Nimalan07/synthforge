# API & Job Submission Benchmarks

Measured via `pytest tests/performance/test_api_performance.py` and `pytest tests/performance/test_job_throughput.py` against FastAPI `TestClient`.

## HTTP Endpoint Latency & Concurrency

| Workload | Avg Latency | P50 Latency | P95 Latency | Throughput (RPS) | Errors |
| --- | --- | --- | --- | --- | --- |
| 100 Sequential (`/api/v1/health`) | `14.39 ms` | `13.22 ms` | `20.79 ms` | `69.5 req/s` | `0` |
| 10 Concurrent (`/api/v1/health/database`) | `184.48 ms` | `185.08 ms` | `221.51 ms` | `42.4 req/s` | `0` |
| 25 Concurrent (`/api/v1/health/database`) | `253.73 ms` | `261.82 ms` | `306.22 ms` | `73.6 req/s` | `0` |
| 50 Concurrent (`/api/v1/health/database`) | `355.79 ms` | `372.75 ms` | `431.56 ms` | `84.5 req/s` | `0` |

## Background Job Submission Throughput (`POST /api/v1/jobs/synthesis`)

| Batch Size | Total Elapsed | Throughput |
| --- | --- | --- |
| 5 queued jobs | `0.455 s` | `11.0 jobs/s` |
| 10 queued jobs | `0.533 s` | `18.8 jobs/s` |
| 20 queued jobs | `1.084 s` | `18.4 jobs/s` |
