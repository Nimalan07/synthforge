import time
from pathlib import Path

import numpy as np
import pandas as pd
from synthforge_engine.evaluation import evaluate_files
from synthforge_engine.synthesis import SynthesisRequest, run_synthesis_file
from synthforge_engine.utility import UtilityConfig, evaluate_utility_files


def _build_synthetic_csv(path: Path, n_rows: int) -> None:
    rng = np.random.default_rng(42)
    df = pd.DataFrame(
        {
            "age": rng.integers(18, 75, size=n_rows),
            "income": rng.normal(60000, 15000, size=n_rows).round(2),
            "segment": rng.choice(["A", "B", "C"], size=n_rows),
            "approved": rng.integers(0, 2, size=n_rows),
        }
    )
    df.to_csv(path, index=False)


def test_ml_engine_1k_and_10k_benchmarks(tmp_path):
    for n_rows in (1000, 10000):
        real_csv = tmp_path / f"real_{n_rows}.csv"
        syn_parquet = tmp_path / f"syn_{n_rows}.parquet"
        _build_synthetic_csv(real_csv, n_rows)

        # Gaussian Copula
        t0 = time.perf_counter()
        meta = run_synthesis_file(
            input_path=real_csv,
            output_path=syn_parquet,
            request=SynthesisRequest(
                algorithm="gaussian_copula",
                num_rows=n_rows,
                random_seed=42,
                output_format="parquet",
            ),
            input_format="csv",
        )
        gc_sec = time.perf_counter() - t0
        assert meta["rows_generated"] == n_rows

        # Fidelity evaluation
        t1 = time.perf_counter()
        fid = evaluate_files(
            real_path=real_csv,
            synthetic_path=syn_parquet,
            real_format="csv",
            synthetic_format="parquet",
        )
        fid_sec = time.perf_counter() - t1
        assert 0.0 <= fid["overall_score"] <= 100.0

        # Utility evaluation
        t2 = time.perf_counter()
        util = evaluate_utility_files(
            real_path=real_csv,
            synthetic_path=syn_parquet,
            config=UtilityConfig(target_column="approved", task_type="classification"),
            real_format="csv",
            synthetic_format="parquet",
        )
        util_sec = time.perf_counter() - t2
        assert util["utility_score"] >= 0.0

        print(
            f"\n[PERF] ML Engine {n_rows} rows: "
            f"gaussian_copula={gc_sec:.3f}s fidelity={fid_sec:.3f}s utility={util_sec:.3f}s"
        )

    # 1K CTGAN & TVAE (light epoch count for benchmark)
    real_1k = tmp_path / "real_1000.csv"
    for algo in ("ctgan", "tvae"):
        out_p = tmp_path / f"{algo}_1k.parquet"
        t0 = time.perf_counter()
        meta = run_synthesis_file(
            input_path=real_1k,
            output_path=out_p,
            request=SynthesisRequest(
                algorithm=algo,
                num_rows=1000,
                random_seed=42,
                parameters={"epochs": 2},
                output_format="parquet",
            ),
            input_format="csv",
        )
        elapsed = time.perf_counter() - t0
        assert meta["rows_generated"] == 1000
        print(f"[PERF] ML Engine 1000 rows {algo} (epochs=2): {elapsed:.3f}s")
