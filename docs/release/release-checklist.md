# Release Checklist

- [x] Authentication (Argon2 + JWT + HttpOnly cookie) and 4-role RBAC implemented
- [x] Tenant isolation enforced across all organization, project, dataset, run, job, and Copilot endpoints
- [x] Differential Privacy audit completed (`delta < 1/N`, bounds validation, server-only metadata)
- [x] AI Copilot prompt-injection, secret-isolation, and output-sanitization tests passing
- [x] Infrastructure resilience (`SQLAlchemyError -> 503`, worker-lost recovery, MLflow/Ollama/Prometheus outage tolerance) verified
- [x] Clean Docker Compose restart and persistent volume verification completed
- [x] Performance and memory benchmarks documented under `docs/performance/`
- [x] No `.env` or production secrets committed
- [x] Full backend `pytest` suite and Next.js production build passing
