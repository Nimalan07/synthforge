# Known Limitations

1. **DP-VAE Prototype Status**: `dp_vae` runs with `secure_mode=False` (`dp_status="experimental"`) unless `torchcsprng` is installed and enabled. `detect_schema(df)` inspects input column types prior to DP-SGD; strict end-to-end DP requires pre-specified column bounds and vocabularies plus independent privacy review.
2. **Local Storage Backend**: `STORAGE_BACKEND=local` stores dataset and synthetic artifacts on local disk rather than S3/object storage.
3. **Celery Windows Pool**: On Windows, Celery runs with `--pool=solo` (single-process execution). Linux production deployments can use prefork/gevent workers while keeping deep-learning concurrency bounded.
4. **Memory Measurement Scope**: `tracemalloc` benchmarks measure Python-traced heap allocations, not full native PyTorch/NumPy RSS.
5. **Copilot Output Rendering**: Frontend renders Copilot responses as plain escaped text (`whitespace-pre-wrap`) without arbitrary HTML execution.
