"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AlertTriangle, Download, Lock, ShieldAlert } from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { useDatasets } from "@/hooks/use-datasets";
import { api } from "@/lib/api";
import type {
  DPDatasetVersionBudget,
  DPSynthesisRun,
  DatasetVersion,
} from "@/lib/types";
import { formatDate, statusBadgeClass } from "@/lib/utils";

function dpBadge(dpStatus: string): string {
  switch (dpStatus) {
    case "experimental":
    case "secure_rng_unaudited":
      return "bg-amber-500/15 text-amber-400 border-amber-500/30";
    default:
      return "bg-rose-500/15 text-rose-400 border-rose-500/30";
  }
}

function formatCompositionMethod(
  method: DPDatasetVersionBudget["composition_method"]
): string {
  switch (method) {
    case "opacus_rdp_replay":
      return "Opacus RDP Replay";
    case "sequential_basic_fallback":
      return "Sequential Basic Fallback";
    case "unavailable":
      return "Unavailable";
    case "none":
    default:
      return "None (0 releases)";
  }
}

export default function DPStudioPage() {
  const { datasets } = useDatasets();
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const activeDatasetId = selectedDatasetId || datasets[0]?.id || "";
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [selectedVersion, setSelectedVersion] = useState(1);

  const [numRows, setNumRows] = useState(100);
  const [targetEpsilon, setTargetEpsilon] = useState(5.0);
  const [maxCumulativeEpsilon, setMaxCumulativeEpsilon] = useState("");
  const [delta, setDelta] = useState(1e-5);
  const [maxGradNorm, setMaxGradNorm] = useState(1.0);
  const [epochs, setEpochs] = useState(20);
  const [batchSize, setBatchSize] = useState(64);
  const [boundsJson, setBoundsJson] = useState("{}");
  const [vocabJson, setVocabJson] = useState("{}");
  const [outputFormat, setOutputFormat] = useState<"parquet" | "csv">("parquet");

  const [runs, setRuns] = useState<DPSynthesisRun[]>([]);
  const [budget, setBudget] = useState<DPDatasetVersionBudget | null>(null);
  const [budgetLoading, setBudgetLoading] = useState(false);
  const [budgetError, setBudgetError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refreshRuns = useCallback(async () => {
    try {
      setRuns(await api.listDPRuns());
    } catch {
      // ignore
    }
  }, []);

  const refreshBudget = useCallback(async () => {
    if (!activeDatasetId) return;
    setBudgetLoading(true);
    setBudgetError(null);
    try {
      const data = await api.getDPBudget(activeDatasetId, selectedVersion);
      setBudget(data);
    } catch (err) {
      setBudget(null);
      setBudgetError(
        err instanceof Error ? err.message : "Failed to load DP budget"
      );
    } finally {
      setBudgetLoading(false);
    }
  }, [activeDatasetId, selectedVersion]);

  useEffect(() => {
    let active = true;
    api
      .listDPRuns()
      .then((data) => {
        if (active) setRuns(data);
      })
      .catch(() => {
        // ignore
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!activeDatasetId) return;
    let active = true;
    api
      .listDatasetVersions(activeDatasetId)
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
  }, [activeDatasetId]);

  useEffect(() => {
    if (!activeDatasetId) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) {
        setBudgetLoading(true);
        setBudgetError(null);
      }
    });
    api
      .getDPBudget(activeDatasetId, selectedVersion)
      .then((data) => {
        if (active) setBudget(data);
      })
      .catch((err) => {
        if (active) {
          setBudget(null);
          setBudgetError(
            err instanceof Error ? err.message : "Failed to load DP budget"
          );
        }
      })
      .finally(() => {
        if (active) setBudgetLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeDatasetId, selectedVersion]);

  const parsedCap =
    maxCumulativeEpsilon.trim() !== "" &&
    Number.isFinite(Number(maxCumulativeEpsilon))
      ? Number(maxCumulativeEpsilon)
      : null;

  const projectedWouldExceedCap =
    parsedCap !== null &&
    budget !== null &&
    budget.cumulative_epsilon !== null &&
    budget.cumulative_epsilon + budget.reserved_epsilon + targetEpsilon >
      parsedCap;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!activeDatasetId) return;
    setSubmitting(true);
    setError(null);

    try {
      const numerical_bounds = JSON.parse(boundsJson) as Record<
        string,
        [number, number]
      >;
      const categorical_vocabularies = JSON.parse(vocabJson) as Record<
        string,
        string[]
      >;

      await api.runDPSynthesis(activeDatasetId, selectedVersion, {
        num_rows: numRows,
        target_epsilon: targetEpsilon,
        delta,
        max_grad_norm: maxGradNorm,
        epochs,
        batch_size: batchSize,
        numerical_bounds,
        categorical_vocabularies,
        output_format: outputFormat,
        ...(parsedCap !== null ? { max_cumulative_epsilon: parsedCap } : {}),
      });
      await Promise.all([refreshRuns(), refreshBudget()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "DP synthesis failed");
      await Promise.all([refreshRuns(), refreshBudget()]);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DashboardLayout
      title="Differential Privacy Studio (Experimental)"
      subtitle="DP-SGD Tabular VAE powered by Opacus with explicit privacy accounting"
    >
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handleSubmit}
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3.5"
        >
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Lock className="h-4 w-4 text-amber-400" />
            <span>Train DP-VAE</span>
          </div>

          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-[11px] text-amber-200 flex gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
            <span>
              Experimental DP-SGD (secure_mode=False when torchcsprng is absent). Public bounds and vocabularies must be supplied independently of private records.
            </span>
          </div>

          <div>
            <label className="block text-xs text-slate-400">Dataset</label>
            <select
              value={activeDatasetId}
              onChange={(e) => setSelectedDatasetId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              {datasets.map((ds) => (
                <option key={ds.id} value={ds.id}>
                  {ds.name}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-xs text-slate-400">Version</label>
              <select
                value={selectedVersion}
                onChange={(e) => setSelectedVersion(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.version_number}>
                    v{v.version_number}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400">Rows</label>
              <input
                type="number"
                min={1}
                value={numRows}
                onChange={(e) => setNumRows(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block text-[11px] text-slate-400">
                Target ε
              </label>
              <input
                type="number"
                step="0.1"
                min="0.1"
                value={targetEpsilon}
                onChange={(e) => setTargetEpsilon(Number(e.target.value))}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">Delta δ</label>
              <input
                type="number"
                step="0.00001"
                value={delta}
                onChange={(e) => setDelta(Number(e.target.value))}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">
                Clip Norm
              </label>
              <input
                type="number"
                step="0.1"
                min="0.1"
                value={maxGradNorm}
                onChange={(e) => setMaxGradNorm(Number(e.target.value))}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block text-[11px] text-slate-400">Epochs</label>
              <input
                type="number"
                min={1}
                max={500}
                value={epochs}
                onChange={(e) => setEpochs(Number(e.target.value))}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">
                Batch Size
              </label>
              <input
                type="number"
                min={1}
                value={batchSize}
                onChange={(e) => setBatchSize(Number(e.target.value))}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">Format</label>
              <select
                value={outputFormat}
                onChange={(e) =>
                  setOutputFormat(e.target.value as "parquet" | "csv")
                }
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
              >
                <option value="parquet">Parquet</option>
                <option value="csv">CSV</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-[11px] text-slate-400">
              Public Numerical Bounds (JSON)
            </label>
            <input
              type="text"
              value={boundsJson}
              onChange={(e) => setBoundsJson(e.target.value)}
              placeholder='{"age": [18, 80]}'
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs font-mono text-white"
            />
          </div>

          <div>
            <label className="block text-[11px] text-slate-400">
              Public Categorical Vocabularies (JSON)
            </label>
            <input
              type="text"
              value={vocabJson}
              onChange={(e) => setVocabJson(e.target.value)}
              placeholder='{"dept": ["IT", "HR"]}'
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs font-mono text-white"
            />
          </div>

          <div>
            <label className="block text-[11px] text-slate-400">
              Max Cumulative ε Cap (optional)
            </label>
            <input
              type="number"
              step="0.1"
              min="0.1"
              value={maxCumulativeEpsilon}
              onChange={(e) => setMaxCumulativeEpsilon(e.target.value)}
              placeholder="No cumulative cap"
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
            />
          </div>

          {projectedWouldExceedCap && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-[11px] text-rose-200 flex gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
              <span>
                Projected cumulative expenditure (
                {(
                  (budget?.cumulative_epsilon ?? 0) +
                  (budget?.reserved_epsilon ?? 0) +
                  targetEpsilon
                ).toFixed(4)}
                ) exceeds configured cap ({parsedCap}). The backend will reject this release.
              </span>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={!activeDatasetId || submitting}
            className="w-full rounded-lg bg-amber-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
          >
            {submitting ? "Training DP-VAE..." : "Start DP-SGD Training"}
          </button>
        </form>

        {/* Right column: Cumulative Budget + DP Runs */}
        <div className="space-y-6 lg:col-span-2">
          <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-white">
                  Dataset Version Cumulative Privacy Budget
                </h2>
                <p className="text-xs text-slate-400">
                  Tracks cumulative expenditure across all released artifacts for v{selectedVersion}
                </p>
              </div>
              {budget && (
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[10px] font-medium uppercase ${
                    budget.accountant_compatible && budget.reliable
                      ? "border-amber-500/30 bg-amber-500/15 text-amber-300"
                      : "border-rose-500/30 bg-rose-500/15 text-rose-300"
                  }`}
                >
                  {budget.accountant_compatible && budget.reliable
                    ? "Experimental · Accountant Compatible"
                    : "Incompatible / Unreliable"}
                </span>
              )}
            </div>

            {budgetLoading ? (
              <p className="text-xs text-slate-400">
                Loading cumulative privacy budget...
              </p>
            ) : budgetError ? (
              <p className="text-xs text-rose-400">{budgetError}</p>
            ) : !budget ? (
              <p className="text-xs text-slate-400">
                Select a dataset version to inspect its cumulative privacy budget.
              </p>
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-[11px] text-slate-400">
                      Cumulative ε
                    </div>
                    <div className="mt-1 text-base font-semibold text-white">
                      {budget.cumulative_epsilon !== null
                        ? budget.cumulative_epsilon.toFixed(4)
                        : "Unavailable"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-[11px] text-slate-400">
                      Cumulative δ
                    </div>
                    <div className="mt-1 text-base font-semibold text-white">
                      {budget.cumulative_delta !== null
                        ? budget.cumulative_delta.toExponential(2)
                        : "—"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-[11px] text-slate-400">
                      Reserved ε
                    </div>
                    <div className="mt-1 text-base font-semibold text-white">
                      {budget.reserved_epsilon.toFixed(4)}
                      <span className="ml-1 text-[11px] font-normal text-slate-400">
                        ({budget.pending_reservations} pending)
                      </span>
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-[11px] text-slate-400">
                      Successful Releases
                    </div>
                    <div className="mt-1 text-base font-semibold text-white">
                      {budget.successful_releases}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-[11px] text-slate-400">
                      Max Allowed ε
                    </div>
                    <div className="mt-1 text-base font-semibold text-white">
                      {parsedCap !== null ? parsedCap.toFixed(2) : "Uncapped"}
                    </div>
                  </div>
                </div>

                <div className="grid gap-2 text-xs text-slate-300 sm:grid-cols-3">
                  <div>
                    <span className="text-slate-400">Composition Method: </span>
                    <span className="font-medium text-white">
                      {formatCompositionMethod(budget.composition_method)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">Accountant Match: </span>
                    <span className="font-medium text-white">
                      {budget.accountant_compatible ? "Compatible" : "Incompatible"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">Reliability: </span>
                    <span className="font-medium text-white">
                      {budget.reliable ? "Reliable (Replay)" : "Unreliable / Fallback"}
                    </span>
                  </div>
                </div>

                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-[11px] text-amber-200 space-y-1">
                  <div className="font-semibold text-amber-100">
                    Experimental Randomness &amp; Certification Notice
                  </div>
                  <p>
                    DP-VAE runs in this environment use experimental non-CSPRNG PyTorch randomness (secure_mode=False) and are not formally DP-certified, even when RDP replay succeeds.
                  </p>
                  {budget.warnings.map((w, idx) => (
                    <p key={idx} className="text-amber-200/90">
                      • {w}
                    </p>
                  ))}
                </div>

                {budget.assumptions.length > 0 && (
                  <ul className="list-disc pl-5 text-[11px] text-slate-400 space-y-0.5">
                    {budget.assumptions.map((a, idx) => (
                      <li key={idx}>{a}</li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </section>

          <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <h2 className="text-sm font-semibold text-white">
            DP Synthesis Runs &amp; Privacy Accountant Logs
          </h2>
          {runs.length === 0 ? (
            <p className="mt-6 text-sm text-slate-400">
              No DP synthesis runs yet.
            </p>
          ) : (
            <div className="mt-4 space-y-3">
              {runs.map((r) => (
                <div
                  key={r.id}
                  className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-white">
                        {r.algorithm}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] uppercase ${statusBadgeClass(
                          r.status
                        )}`}
                      >
                        {r.status}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] uppercase ${dpBadge(
                          r.dp_status
                        )}`}
                      >
                        {r.dp_status}
                      </span>
                    </div>
                    <span className="text-xs text-slate-500">
                      {formatDate(r.created_at)}
                    </span>
                  </div>

                  <div className="grid gap-2 text-xs text-slate-300 sm:grid-cols-4">
                    <div>Target ε: {r.requested_epsilon}</div>
                    <div>
                      Achieved ε:{" "}
                      {r.achieved_epsilon !== null
                        ? r.achieved_epsilon.toFixed(3)
                        : "—"}
                    </div>
                    <div>
                      Noise σ:{" "}
                      {r.noise_multiplier !== null
                        ? r.noise_multiplier.toFixed(3)
                        : "—"}
                    </div>
                    <div>Steps: {r.training_steps ?? "—"}</div>
                  </div>

                  {r.assumptions && r.assumptions.length > 0 && (
                    <ul className="list-disc pl-5 text-[11px] text-slate-400">
                      {r.assumptions.map((a, idx) => (
                        <li key={idx}>{a}</li>
                      ))}
                    </ul>
                  )}

                  {r.status === "succeeded" && (
                    <a
                      href={api.getDPDownloadUrl(r.id)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download {r.artifact_format?.toUpperCase()}
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
        </div>
      </div>
    </DashboardLayout>
  );
}
