"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { BarChart3, Download, ShieldAlert, Sparkles } from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { useDatasets } from "@/hooks/use-datasets";
import { useSynthesis } from "@/hooks/use-synthesis";
import { api } from "@/lib/api";
import type { DatasetVersion } from "@/lib/types";
import { formatDate, statusBadgeClass } from "@/lib/utils";

export default function SynthesisPage() {
  const router = useRouter();
  const { datasets } = useDatasets();
  const { algorithms, runs, loading, error, refresh } = useSynthesis();

  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<number>(1);
  const [algorithm, setAlgorithm] = useState("gaussian_copula");
  const [numRows, setNumRows] = useState(500);
  const [randomSeed, setRandomSeed] = useState<string>("42");
  const [excludeIdentifiers, setExcludeIdentifiers] = useState(true);
  const [preserveMissingness, setPreserveMissingness] = useState(true);
  const [epochs, setEpochs] = useState(100);
  const [batchSize, setBatchSize] = useState(100);
  const [pac, setPac] = useState(10);
  const [lossFactor, setLossFactor] = useState(2);
  const [enableGpu, setEnableGpu] = useState(false);
  const [outputFormat, setOutputFormat] = useState<"parquet" | "csv">("parquet");

  const [submitting, setSubmitting] = useState(false);
  const [evaluatingId, setEvaluatingId] = useState<string | null>(null);
  const [utilityTarget, setUtilityTarget] = useState("purchased");
  const [utilitySplits, setUtilitySplits] = useState<number>(1);
  const [utilitySeedsInput, setUtilitySeedsInput] = useState<string>("");
  const [utilityRunId, setUtilityRunId] = useState<string | null>(null);
  const [privacyRunId, setPrivacyRunId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedDatasetId && datasets.length > 0) {
      setSelectedDatasetId(datasets[0].id);
    }
  }, [datasets, selectedDatasetId]);

  useEffect(() => {
    if (!selectedDatasetId) {
      setVersions([]);
      return;
    }
    let active = true;
    api
      .listDatasetVersions(selectedDatasetId)
      .then((vers) => {
        if (!active) return;
        setVersions(vers);
        if (vers.length > 0) setSelectedVersion(vers[0].version_number);
      })
      .catch(() => {
        if (active) setVersions([]);
      });
    return () => {
      active = false;
    };
  }, [selectedDatasetId]);

  async function handleGenerate(e: FormEvent) {
    e.preventDefault();
    if (!selectedDatasetId) return;
    setSubmitting(true);
    setFormError(null);
    try {
      const baseParams: Record<string, unknown> = {
        exclude_identifiers: excludeIdentifiers,
        preserve_missingness: preserveMissingness,
      };
      if (algorithm === "ctgan") {
        baseParams.epochs = epochs;
        baseParams.batch_size = batchSize;
        baseParams.pac = pac;
        baseParams.enable_gpu = enableGpu;
      } else if (algorithm === "tvae") {
        baseParams.epochs = epochs;
        baseParams.batch_size = batchSize;
        baseParams.loss_factor = lossFactor;
        baseParams.enable_gpu = enableGpu;
      }
      await api.runSynthesis(selectedDatasetId, selectedVersion, {
        algorithm,
        num_rows: numRows,
        random_seed: randomSeed.trim() === "" ? null : Number(randomSeed),
        parameters: baseParams,
        output_format: outputFormat,
      });
      await refresh();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Synthesis failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleEvaluate(runId: string) {
    setEvaluatingId(runId);
    setFormError(null);
    try {
      const ev = await api.runEvaluation(runId);
      router.push(`/evaluations/${ev.id}`);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Evaluation failed");
    } finally {
      setEvaluatingId(null);
    }
  }

  async function handleEvaluateUtility(runId: string) {
    if (!utilityTarget.trim()) {
      setFormError("Enter a target column name for ML utility evaluation");
      return;
    }
    if (!Number.isInteger(utilitySplits) || utilitySplits < 1 || utilitySplits > 30) {
      setFormError("Utility splits must be an integer between 1 and 30");
      return;
    }

    let parsedSeeds: number[] | null = null;
    const rawSeeds = utilitySeedsInput.trim();
    if (rawSeeds.length > 0) {
      const parts = rawSeeds.split(",").map((s) => s.trim()).filter(Boolean);
      if (parts.length === 0) {
        setFormError("Explicit seeds cannot be empty");
        return;
      }
      const nums = parts.map((p) => Number(p));
      if (nums.some((n) => !Number.isInteger(n))) {
        setFormError("Explicit seeds must be comma-separated integers");
        return;
      }
      if (nums.length !== utilitySplits) {
        setFormError(
          `Seed count (${nums.length}) must match number of splits (${utilitySplits})`
        );
        return;
      }
      if (new Set(nums).size !== nums.length) {
        setFormError("Explicit seeds must not contain duplicates");
        return;
      }
      parsedSeeds = nums;
    }

    setUtilityRunId(runId);
    setFormError(null);
    try {
      const payload: {
        target_column: string;
        task_type: "auto";
        model_family: "random_forest";
        n_splits?: number;
        seeds?: number[] | null;
      } = {
        target_column: utilityTarget.trim(),
        task_type: "auto",
        model_family: "random_forest",
      };
      if (utilitySplits > 1 || parsedSeeds !== null) {
        payload.n_splits = utilitySplits;
        if (parsedSeeds !== null) {
          payload.seeds = parsedSeeds;
        }
      }
      const u = await api.runUtilityEvaluation(runId, payload);
      router.push(`/utility/${u.id}`);
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Utility evaluation failed"
      );
    } finally {
      setUtilityRunId(null);
    }
  }

  async function handleEvaluatePrivacy(runId: string) {
    setPrivacyRunId(runId);
    setFormError(null);
    try {
      const p = await api.runPrivacyEvaluation(runId, {
        sensitive_columns: utilityTarget.trim() ? [utilityTarget.trim()] : null,
      });
      router.push(`/privacy/${p.id}`);
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Privacy evaluation failed"
      );
    } finally {
      setPrivacyRunId(null);
    }
  }

  return (
    <DashboardLayout
      title="Synthetic Data Studio"
      subtitle="Configure and run synthetic data generation against immutable dataset versions"
    >
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handleGenerate}
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4"
        >
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Sparkles className="h-4 w-4 text-emerald-400" />
            <span>Generate Synthetic Data</span>
          </div>

          <div>
            <label className="block text-xs text-slate-400">Dataset</label>
            {datasets.length === 0 ? (
              <p className="mt-1 text-xs text-amber-300">
                No datasets available.{" "}
                <Link href="/datasets" className="underline">
                  Upload one first
                </Link>
                .
              </p>
            ) : (
              <select
                value={selectedDatasetId}
                onChange={(e) => setSelectedDatasetId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                {datasets.map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name} ({ds.file_format.toUpperCase()})
                  </option>
                ))}
              </select>
            )}
          </div>

          <div>
            <label className="block text-xs text-slate-400">Version</label>
            <select
              value={selectedVersion}
              onChange={(e) => setSelectedVersion(Number(e.target.value))}
              disabled={versions.length === 0}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            >
              {versions.map((v) => (
                <option key={v.id} value={v.version_number}>
                  v{v.version_number} ({v.row_count} rows)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs text-slate-400">Algorithm</label>
            <div className="mt-1.5 space-y-2">
              {algorithms.map((alg) => {
                const disabled = alg.status !== "available";
                return (
                  <label
                    key={alg.name}
                    className={`flex items-start gap-2.5 rounded-lg border p-2.5 text-xs ${
                      disabled
                        ? "border-slate-800 bg-slate-950/30 opacity-50 cursor-not-allowed"
                        : algorithm === alg.name
                        ? "border-emerald-500/40 bg-emerald-500/10 cursor-pointer"
                        : "border-slate-800 bg-slate-950/60 cursor-pointer"
                    }`}
                  >
                    <input
                      type="radio"
                      name="algorithm"
                      value={alg.name}
                      disabled={disabled}
                      checked={algorithm === alg.name}
                      onChange={() => setAlgorithm(alg.name)}
                      className="mt-0.5"
                    />
                    <div className="flex-1">
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-white">
                          {alg.display_name}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] uppercase ${statusBadgeClass(
                            alg.status
                          )}`}
                        >
                          {alg.status}
                        </span>
                      </div>
                      <p className="mt-0.5 text-slate-400">{alg.description}</p>
                    </div>
                  </label>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-400">Rows</label>
              <input
                type="number"
                min={1}
                max={1000000}
                value={numRows}
                onChange={(e) => setNumRows(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400">
                Random Seed
              </label>
              <input
                type="number"
                value={randomSeed}
                onChange={(e) => setRandomSeed(e.target.value)}
                placeholder="Optional"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs text-slate-400">
              Output Format
            </label>
            <select
              value={outputFormat}
              onChange={(e) =>
                setOutputFormat(e.target.value as "parquet" | "csv")
              }
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              <option value="parquet">Parquet</option>
              <option value="csv">CSV</option>
            </select>
          </div>

          <div className="space-y-2 text-xs text-slate-300">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={excludeIdentifiers}
                onChange={(e) => setExcludeIdentifiers(e.target.checked)}
              />
              Exclude identifier columns
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={preserveMissingness}
                onChange={(e) => setPreserveMissingness(e.target.checked)}
              />
              Preserve missingness rates
            </label>
          </div>

          {(algorithm === "ctgan" || algorithm === "tvae") && (
            <div className="space-y-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="text-xs font-semibold text-cyan-300">
                {algorithm === "ctgan"
                  ? "CTGAN Hyperparameters"
                  : "TVAE Hyperparameters"}
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-[11px] text-slate-400">
                    Epochs
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={2000}
                    value={epochs}
                    onChange={(e) => setEpochs(Number(e.target.value))}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-white"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-slate-400">
                    Batch Size
                  </label>
                  <input
                    type="number"
                    min={2}
                    step={algorithm === "ctgan" ? 2 : 1}
                    value={batchSize}
                    onChange={(e) => setBatchSize(Number(e.target.value))}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-white"
                  />
                </div>
                {algorithm === "ctgan" ? (
                  <div>
                    <label className="block text-[11px] text-slate-400">
                      PAC
                    </label>
                    <input
                      type="number"
                      min={1}
                      value={pac}
                      onChange={(e) => setPac(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-white"
                    />
                  </div>
                ) : (
                  <div>
                    <label className="block text-[11px] text-slate-400">
                      Loss Factor
                    </label>
                    <input
                      type="number"
                      min={1}
                      value={lossFactor}
                      onChange={(e) => setLossFactor(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-white"
                    />
                  </div>
                )}
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={enableGpu}
                  onChange={(e) => setEnableGpu(e.target.checked)}
                />
                Enable GPU acceleration (off by default)
              </label>
            </div>
          )}

          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-[11px] text-amber-200 flex gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
            <span>
              Gaussian Copula, CTGAN, and TVAE do not provide differential privacy. Evaluate privacy before external release.
            </span>
          </div>

          {formError && <p className="text-xs text-rose-400">{formError}</p>}

          <button
            type="submit"
            disabled={!selectedDatasetId || submitting}
            className="w-full rounded-lg bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {submitting
              ? algorithm === "ctgan"
                ? "Training CTGAN & Generating..."
                : algorithm === "tvae"
                ? "Training TVAE & Generating..."
                : "Generating Synthetic Data..."
              : "Generate Synthetic Data"}
          </button>
        </form>

        {/* Synthesis Runs History */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-white">
              Synthesis Run History
            </h2>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <label className="text-slate-400">ML Utility Target:</label>
              <input
                type="text"
                value={utilityTarget}
                onChange={(e) => setUtilityTarget(e.target.value)}
                placeholder="target column"
                className="w-32 rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-white"
              />
              <label className="text-slate-400">Splits:</label>
              <input
                type="number"
                min={1}
                max={30}
                value={utilitySplits}
                onChange={(e) => setUtilitySplits(Number(e.target.value) || 1)}
                title="Number of repeated holdout splits (1-30). Repeated splits measure sensitivity to real-data partitioning."
                className="w-16 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
              />
              <label className="text-slate-400">Seeds (opt):</label>
              <input
                type="text"
                value={utilitySeedsInput}
                onChange={(e) => setUtilitySeedsInput(e.target.value)}
                placeholder="e.g. 42,43,44"
                title="Optional comma-separated seeds matching split count. Repeated splits measure sensitivity to real-data partitioning."
                className="w-28 rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-white"
              />
            </div>
          </div>
          {(utilitySplits > 1 || utilitySeedsInput.trim().length > 0) && (
            <p className="mt-2 text-[11px] text-slate-400">
              Repeated evaluation ({utilitySplits} split{utilitySplits !== 1 ? "s" : ""}) measures sensitivity to real-data partitioning for a fixed synthetic dataset.
            </p>
          )}

          {error && <p className="mt-3 text-xs text-rose-400">{error}</p>}

          {loading ? (
            <p className="mt-6 text-sm text-slate-400">Loading runs...</p>
          ) : runs.length === 0 ? (
            <div className="mt-6 rounded-lg border border-dashed border-slate-800 p-8 text-center text-sm text-slate-400">
              No synthesis runs yet. Configure a generator on the left to create your first synthetic dataset.
            </div>
          ) : (
            <div className="mt-4 space-y-3">
              {runs.map((run) => (
                <div
                  key={run.id}
                  className="rounded-lg border border-slate-800 bg-slate-950/60 p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <span className="text-sm font-semibold text-white">
                        {run.algorithm}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                          run.status
                        )}`}
                      >
                        {run.status}
                      </span>
                    </div>
                    <span className="text-xs text-slate-500">
                      {formatDate(run.created_at)}
                    </span>
                  </div>

                  <div className="mt-2 text-xs text-slate-400">
                    Rows: {run.generated_rows ?? run.requested_rows} · Format:{" "}
                    {run.artifact_format?.toUpperCase() ?? "—"}
                  </div>

                  {run.error_message && (
                    <p className="mt-2 text-xs text-rose-400">
                      {run.error_message}
                    </p>
                  )}

                  {run.status === "succeeded" && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      <a
                        href={api.getSynthesisDownloadUrl(run.id)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Download {run.artifact_format?.toUpperCase()}
                      </a>
                      <button
                        onClick={() => void handleEvaluate(run.id)}
                        disabled={evaluatingId === run.id}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-violet-500 disabled:opacity-50"
                      >
                        <BarChart3 className="h-3.5 w-3.5" />
                        {evaluatingId === run.id
                          ? "Evaluating..."
                          : "Evaluate Fidelity"}
                      </button>
                      <button
                        onClick={() => void handleEvaluateUtility(run.id)}
                        disabled={utilityRunId === run.id}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
                      >
                        {utilityRunId === run.id
                          ? "Running TSTR..."
                          : "Evaluate ML Utility"}
                      </button>
                      <button
                        onClick={() => void handleEvaluatePrivacy(run.id)}
                        disabled={privacyRunId === run.id}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
                      >
                        {privacyRunId === run.id
                          ? "Running Attacks..."
                          : "Evaluate Privacy"}
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </DashboardLayout>
  );
}
