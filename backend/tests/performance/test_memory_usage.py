import tracemalloc

import numpy as np
import pandas as pd
from synthforge_engine.evaluation import evaluate_files
from synthforge_engine.synthesis import SynthesisRequest, run_synthesis_file


def test_memory_usage_1k_and_10k_tracemalloc(tmp_path):
    rng = np.random.default_rng(7)
    for n_rows in (1000, 10000):
        real_csv = tmp_path / f"mem_real_{n_rows}.csv"
        syn_parquet = tmp_path / f"mem_syn_{n_rows}.parquet"
        pd.DataFrame(
            {
                "x1": rng.normal(0, 1, size=n_rows),
                "x2": rng.integers(0, 100, size=n_rows),
                "cat": rng.choice(["A", "B", "C", "D"], size=n_rows),
            }
        ).to_csv(real_csv, index=False)

        tracemalloc.start()
        run_synthesis_file(
            input_path=real_csv,
            output_path=syn_parquet,
            request=SynthesisRequest(algorithm="gaussian_copula", num_rows=n_rows, random_seed=7),
            input_format="csv",
        )
        evaluate_files(
            real_path=real_csv,
            synthetic_path=syn_parquet,
            real_format="csv",
            synthetic_format="parquet",
        )
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        peak_mb = peak_bytes / (1024.0 * 1024.0)
        print(f"\n[PERF] Memory Peak ({n_rows} rows synthesis + fidelity): {peak_mb:.2f} MB")
        assert peak_mb < 512.0
