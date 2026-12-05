# SYNTHFORGE

**Enterprise Synthetic Tabular Data Generation, Privacy Evaluation, MLOps & AI Copilot Platform**

## Capabilities

- **Synthetic Data Generators**: Gaussian Copula, CTGAN, TVAE, and experimental DP-VAE (Opacus `1.6.0` DP-SGD).
- **3-Dimensional Evaluation**:
  - **Statistical Fidelity**: KS, Wasserstein, TVD, category coverage, correlation & missingness similarity.
  - **Downstream ML Utility**: TSTR vs TRTR for classification and regression.
  - **Empirical Privacy Risk**: Membership Inference Attack (MIA), Nearest-Neighbor DCR, and Attribute Inference.
- **Trade-off Lab**: Multi-run comparison and Pareto frontier analysis on immutable dataset versions.
- **MLOps & Monitoring**: MLflow experiment tracking (`:5000`), Celery + Redis persistent background jobs (`BackgroundJob` in PostgreSQL), Prometheus (`:9090`), and Grafana 8-panel dashboard (`:3001`).
- **AI Copilot**: LangGraph + local Ollama (`qwen3.5:4b`) with specialized Fidelity, Privacy, Utility, and Recommendation agents grounded in PostgreSQL experiment context.
- **Security**: Argon2 password hashing, JWT + `HttpOnly` cookie sessions, 4-role RBAC (`owner`, `admin`, `member`, `viewer`), and strict tenant isolation.

## Documentation

- **Architecture**: [System Architecture](docs/architecture/system-architecture.md) · [Database Design](docs/architecture/database-design.md) · [Data Flow](docs/architecture/data-flow.md) · [ML Pipeline](docs/architecture/ml-pipeline.md) · [Security Architecture](docs/architecture/security-architecture.md)
- **Deployment**: [Local Setup](docs/deployment/local-setup.md) · [Docker Deployment](docs/deployment/docker-deployment.md) · [Environment Variables](docs/deployment/environment-variables.md) · [Troubleshooting](docs/deployment/troubleshooting.md)
- **Security**: [Authentication & RBAC](docs/security/authentication-and-rbac.md) · [Tenant Isolation](docs/security/tenant-isolation.md) · [Differential Privacy](docs/security/differential-privacy.md) · [Copilot Security](docs/security/copilot-security.md)
- **Performance**: [System Baseline](docs/performance/system-baseline.md) · [API Benchmarks](docs/performance/api-benchmarks.md) · [ML Engine Benchmarks](docs/performance/ml-engine-benchmarks.md) · [Memory Analysis](docs/performance/memory-analysis.md)
- **Release**: [Test Report](docs/release/test-report.md) · [Known Limitations](docs/release/known-limitations.md) · [Release Checklist](docs/release/release-checklist.md)
