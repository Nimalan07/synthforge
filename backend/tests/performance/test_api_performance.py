import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import app


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round((pct / 100.0) * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def test_api_sequential_and_concurrent_baseline():
    client = TestClient(app)

    # 1. 100 sequential requests
    seq_latencies: list[float] = []
    seq_errors = 0
    t0 = time.perf_counter()
    for _ in range(100):
        s = time.perf_counter()
        r = client.get("/api/v1/health")
        seq_latencies.append((time.perf_counter() - s) * 1000.0)
        if r.status_code != 200:
            seq_errors += 1
    total_seq = time.perf_counter() - t0
    seq_sorted = sorted(seq_latencies)
    print(
        f"\n[PERF] API Sequential 100 reqs: avg={statistics.mean(seq_latencies):.2f}ms "
        f"p50={_percentile(seq_sorted, 50):.2f}ms p95={_percentile(seq_sorted, 95):.2f}ms "
        f"rps={100.0 / total_seq:.1f} errors={seq_errors}"
    )
    assert seq_errors == 0

    # 2. Concurrent requests: 10, 25, 50
    for concurrency in (10, 25, 50):
        def _hit(_i: int) -> tuple[int, float]:
            c = TestClient(app)
            s = time.perf_counter()
            resp = c.get("/api/v1/health/database")
            return resp.status_code, (time.perf_counter() - s) * 1000.0

        t_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            results = list(pool.map(_hit, range(concurrency)))
        elapsed = time.perf_counter() - t_start
        latencies = sorted(lat for _, lat in results)
        errors = sum(1 for code, _ in results if code != 200)
        print(
            f"[PERF] API Concurrency={concurrency}: avg={statistics.mean(latencies):.2f}ms "
            f"p50={_percentile(latencies, 50):.2f}ms p95={_percentile(latencies, 95):.2f}ms "
            f"rps={concurrency / elapsed:.1f} errors={errors}"
        )
        assert errors == 0
