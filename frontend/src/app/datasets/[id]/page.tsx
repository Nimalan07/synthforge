"use client";

import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Download,
  Play,
  Sliders,
  Upload,
} from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type {
  Dataset,
  DatasetVersion,
  PreprocessingRun,
  ProfilingRunDetail,
} from "@/lib/types";
import { formatBytes, formatDate, statusBadgeClass } from "@/lib/utils";

export default function DatasetDetailPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-950 p-8 text-sm text-slate-400">Loading dataset...</div>}>
      <DatasetDetailContent />
    </Suspense>
  );
}

function DatasetDetailContent() {
  const params = useParams<{ id: string }>();
  const datasetId = params.id;

  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<number>(1);
  const [latestProfile, setLatestProfile] = useState<ProfilingRunDetail | null>(
    null
  );
  const [prepRuns, setPrepRuns] = useState<PreprocessingRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Actions state
  const [newVersionFile, setNewVersionFile] = useState<File | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  // Preprocessing config
  const [missingStrategy, setMissingStrategy] = useState("median");
  const [removeDuplicates, setRemoveDuplicates] = useState(true);
  const [encodingStrategy, setEncodingStrategy] = useState("none");
  const [scalingStrategy, setScalingStrategy] = useState("none");
  const [prepOutputFormat, setPrepOutputFormat] = useState<"parquet" | "csv">(
    "parquet"
  );

  const loadVersionArtifacts = useCallback(
    async (dsId: string, ver: number) => {
      const [profiles, preps] = await Promise.all([
        api.listProfilingRuns(dsId, ver),
        api.listPreprocessingRuns(dsId, ver),
      ]);
      setPrepRuns(preps);
      if (profiles.length > 0) {
        const detail = await api.getProfilingRun(profiles[0].id);
        setLatestProfile(detail);
      } else {
        setLatestProfile(null);
      }
    },
    []
  );

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ds, vers] = await Promise.all([
        api.getDataset(datasetId),
        api.listDatasetVersions(datasetId),
      ]);
      setDataset(ds);
      setVersions(vers);
      const vNum = vers[0]?.version_number ?? 1;
      setSelectedVersion(vNum);
      if (vers.length > 0) {
        await loadVersionArtifacts(datasetId, vNum);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dataset");
    } finally {
      setLoading(false);
    }
  }, [datasetId, loadVersionArtifacts]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSelectVersion(ver: number) {
    setSelectedVersion(ver);
    try {
      await loadVersionArtifacts(datasetId, ver);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load version");
    }
  }

  async function handleUploadVersion(e: FormEvent) {
    e.preventDefault();
    if (!newVersionFile) return;
    setBusyAction("version");
    setError(null);
    try {
      const created = await api.uploadDatasetVersion(datasetId, newVersionFile);
      setNewVersionFile(null);
      await loadAll();
      setSelectedVersion(created.version_number);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Version upload failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunProfile() {
    setBusyAction("profile");
    setError(null);
    try {
      const res = await api.runProfiling(datasetId, selectedVersion);
      setLatestProfile(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Profiling failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunPreprocess(e: FormEvent) {
    e.preventDefault();
    setBusyAction("preprocess");
    setError(null);
    try {
      await api.runPreprocessing(datasetId, selectedVersion, {
        missing_values: { strategy: missingStrategy },
        duplicates: { remove_duplicates: removeDuplicates },
        encoding: { strategy: encodingStrategy },
        scaling: { strategy: scalingStrategy },
        output_format: prepOutputFormat,
      });
      await loadVersionArtifacts(datasetId, selectedVersion);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preprocessing failed");
    } finally {
      setBusyAction(null);
    }
  }

  const report = latestProfile?.report ?? null;

  return (
    <DashboardLayout
      title={dataset ? dataset.name : "Dataset Inspector"}
      subtitle={`Dataset ID: ${datasetId}`}
    >
      {error && (
        <div className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading dataset details...</p>
      ) : (
        <div className="space-y-6">
          {/* Version history + New version upload */}
          <div className="grid gap-6 lg:grid-cols-3">
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 lg:col-span-2">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">
                  Immutable Version History
                </h2>
                <span className="text-xs text-slate-400">
                  Selected: v{selectedVersion}
                </span>
              </div>
              <div className="mt-4 space-y-2">
                {versions.map((v) => (
                  <div
                    key={v.id}
                    className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 ${
                      v.version_number === selectedVersion
                        ? "border-emerald-500/40 bg-emerald-500/10"
                        : "border-slate-800 bg-slate-950/50"
                    }`}
                  >
                    <div>
                      <button
                        onClick={() => void handleSelectVersion(v.version_number)}
                        className="text-left text-sm font-medium text-white hover:underline"
                      >
                        Version {v.version_number} — {v.original_filename}
                      </button>
                      <div className="text-xs text-slate-400">
                        {v.row_count} rows · {v.column_count} cols ·{" "}
                        {formatBytes(v.file_size_bytes)} · SHA-256:{" "}
                        {v.sha256_hash.slice(0, 12)}...
                      </div>
                    </div>
                    <a
                      href={api.getDatasetDownloadUrl(datasetId, v.version_number)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
                    >
                      <Download className="h-3.5 w-3.5" /> Download
                    </a>
                  </div>
                ))}
              </div>
            </section>

            <form
              onSubmit={handleUploadVersion}
              className="rounded-xl border border-slate-800 bg-slate-900/60 p-5"
            >
              <h2 className="text-sm font-semibold text-white">
                Upload New Version
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                Creates a new immutable snapshot without modifying earlier versions.
              </p>
              <input
                type="file"
                accept=".csv,.parquet"
                onChange={(e) => setNewVersionFile(e.target.files?.[0] || null)}
                className="mt-4 block w-full text-xs text-slate-300 file:mr-2 file:rounded-lg file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-xs file:text-slate-200"
              />
              <button
                type="submit"
                disabled={!newVersionFile || busyAction === "version"}
                className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                <Upload className="h-3.5 w-3.5" />
                {busyAction === "version" ? "Uploading..." : "Create Version"}
              </button>
            </form>
          </div>

          {/* Profiling section */}
          <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-white">
                  Automated Data Profile (v{selectedVersion})
                </h2>
                <p className="text-xs text-slate-400">
                  Deterministic schema detection, missingness, duplicates, and heuristic PII screening.
                </p>
              </div>
              <button
                onClick={() => void handleRunProfile()}
                disabled={busyAction === "profile"}
                className="inline-flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {busyAction === "profile" ? "Profiling..." : "Run Profiling"}
              </button>
            </div>

            {!report ? (
              <p className="mt-4 text-sm text-slate-400">
                No profiling run recorded for version {selectedVersion} yet.
              </p>
            ) : (
              <div className="mt-5 space-y-4">
                <div className="grid gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-xs text-slate-400">Completeness</div>
                    <div className="mt-1 text-xl font-semibold text-white">
                      {report.quality.completeness_score.toFixed(1)}%
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-xs text-slate-400">Missing Cells</div>
                    <div className="mt-1 text-xl font-semibold text-white">
                      {report.missing.missing_cells}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-xs text-slate-400">Duplicate Rows</div>
                    <div className="mt-1 text-xl font-semibold text-white">
                      {report.duplicates.duplicate_rows}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                    <div className="text-xs text-slate-400">PII Flags</div>
                    <div className="mt-1 text-xl font-semibold text-amber-400">
                      {report.pii_warnings.length}
                    </div>
                  </div>
                </div>

                {report.pii_warnings.length > 0 && (
                  <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                    <div className="flex items-center gap-2 font-semibold">
                      <AlertTriangle className="h-4 w-4" /> Heuristic PII Screening Warnings
                    </div>
                    <ul className="mt-1.5 list-disc pl-5 space-y-0.5">
                      {report.pii_warnings.map((w) => (
                        <li key={w.column}>
                          <code>{w.column}</code>: {w.pii_types.join(", ")} ({w.confidence} confidence)
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-800 text-slate-400 uppercase">
                      <tr>
                        <th className="py-2 pr-4">Column</th>
                        <th className="py-2 pr-4">Inferred Type</th>
                        <th className="py-2 pr-4">Missing %</th>
                        <th className="py-2 pr-4">Details</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {Object.entries(report.schema).map(([col, meta]) => {
                        const num = report.numerical[col];
                        const cat = report.categorical[col];
                        const miss = report.missing.columns[col];
                        return (
                          <tr key={col}>
                            <td className="py-2 pr-4 font-medium text-white">
                              {col}
                            </td>
                            <td className="py-2 pr-4 text-cyan-300">
                              {meta.inferred_type}
                            </td>
                            <td className="py-2 pr-4 text-slate-300">
                              {miss ? `${miss.missing_percentage.toFixed(1)}%` : "0.0%"}
                            </td>
                            <td className="py-2 pr-4 text-slate-400">
                              {num
                                ? `mean=${num.mean ?? "—"}, std=${num.std ?? "—"}, min=${num.min ?? "—"}, max=${num.max ?? "—"}`
                                : cat
                                ? `${cat.unique_count} unique (top: ${cat.most_frequent?.value ?? "—"})`
                                : meta.dtype}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </section>

          {/* Preprocessing configuration & history */}
          <div className="grid gap-6 lg:grid-cols-2">
            <form
              onSubmit={handleRunPreprocess}
              className="rounded-xl border border-slate-800 bg-slate-900/60 p-5"
            >
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <Sliders className="h-4 w-4 text-emerald-400" />
                <span>Preprocessing Pipeline (v{selectedVersion})</span>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs text-slate-400">
                    Missing Values
                  </label>
                  <select
                    value={missingStrategy}
                    onChange={(e) => setMissingStrategy(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                  >
                    <option value="none">None</option>
                    <option value="mean">Mean</option>
                    <option value="median">Median</option>
                    <option value="mode">Mode</option>
                    <option value="drop_rows">Drop Rows</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400">
                    Categorical Encoding
                  </label>
                  <select
                    value={encodingStrategy}
                    onChange={(e) => setEncodingStrategy(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                  >
                    <option value="none">None</option>
                    <option value="label">Label Encoding</option>
                    <option value="onehot">One-Hot Encoding</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400">
                    Numerical Scaling
                  </label>
                  <select
                    value={scalingStrategy}
                    onChange={(e) => setScalingStrategy(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                  >
                    <option value="none">None</option>
                    <option value="standard">StandardScaler</option>
                    <option value="minmax">MinMaxScaler</option>
                    <option value="robust">RobustScaler</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400">
                    Output Format
                  </label>
                  <select
                    value={prepOutputFormat}
                    onChange={(e) =>
                      setPrepOutputFormat(e.target.value as "parquet" | "csv")
                    }
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                  >
                    <option value="parquet">Parquet</option>
                    <option value="csv">CSV</option>
                  </select>
                </div>
              </div>
              <label className="mt-3 flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={removeDuplicates}
                  onChange={(e) => setRemoveDuplicates(e.target.checked)}
                />
                Remove duplicate rows
              </label>
              <button
                type="submit"
                disabled={busyAction === "preprocess"}
                className="mt-4 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                {busyAction === "preprocess"
                  ? "Running Preprocessing..."
                  : "Run Preprocessing"}
              </button>
            </form>

            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-sm font-semibold text-white">
                Preprocessing History (v{selectedVersion})
              </h2>
              {prepRuns.length === 0 ? (
                <p className="mt-4 text-sm text-slate-400">
                  No preprocessing runs yet for this version.
                </p>
              ) : (
                <div className="mt-4 space-y-2.5">
                  {prepRuns.map((pr) => (
                    <div
                      key={pr.id}
                      className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 p-3"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                              pr.status
                            )}`}
                          >
                            {pr.status}
                          </span>
                          <span className="text-xs text-slate-300">
                            {pr.row_count ?? "—"} rows · {pr.column_count ?? "—"} cols
                          </span>
                        </div>
                        <div className="mt-1 text-[11px] text-slate-500">
                          {formatDate(pr.created_at)}
                        </div>
                      </div>
                      {pr.status === "succeeded" && (
                        <a
                          href={api.getPreprocessingDownloadUrl(pr.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                        >
                          <Download className="h-3.5 w-3.5" />
                          {pr.output_format?.toUpperCase()}
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}
