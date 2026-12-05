# Data Flow & Synthesis Pipeline

```mermaid
flowchart TD
  Upload["Upload CSV / Parquet"] --> Validate["Validate Size, Extension, Schema & SHA-256"]
  Validate --> StoreRaw["Persist Immutable DatasetVersion"]
  StoreRaw --> Profile["ProfilingRun (Column Types, Missingness, Stats)"]
  StoreRaw --> Preprocess["PreprocessingRun (Optional Clean/Encode)"]
  StoreRaw --> SynJob["BackgroundJob (queued -> running)"]
  SynJob --> Gen["Generator: Gaussian Copula / CTGAN / TVAE / DP-VAE"]
  Gen --> SynArt["Save Synthetic Parquet/CSV + SynthesisRun"]
  SynArt --> MLflowLog["Log Config & Metrics to MLflow (No Raw Rows)"]
  SynArt --> Fid["Fidelity EvaluationRun"]
  SynArt --> Util["Utility EvaluationRun (TSTR vs TRTR)"]
  SynArt --> Priv["Privacy EvaluationRun (MIA, NN/DCR, Attribute Inference)"]
  Fid & Util & Priv --> Tradeoff["Trade-off Lab & Pareto Frontier"]
  Fid & Util & Priv --> Copilot["LangGraph AI Copilot (Grounded Explanations)"]
```
