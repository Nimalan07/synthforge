"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import {
  Suspense,
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  CheckCircle2,
  Clock3,
  Database,
  Download,
  FileCheck2,
  FileSpreadsheet,
  HardDrive,
  Loader2,
  Play,
  RefreshCw,
  ShieldAlert,
  SlidersHorizontal,
  Upload,
  XCircle,
} from "lucide-react";

import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type {
  Dataset,
  DatasetVersion,
  PreprocessingRun,
  ProfilingRunDetail,
} from "@/lib/types";
import {
  formatBytes,
  formatDate,
  statusBadgeClass,
} from "@/lib/utils";

function LoadingFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50">
      <div className="flex items-center gap-3 text-sm text-slate-500">
        <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
        Loading dataset inspector...
      </div>
    </div>
  );
}

function MetricCard({
  label,
  value,
  description,
  icon: Icon,
  accent,
}: {
  label: string;
  value: string | number;
  description: string;
  icon: typeof Database;
  accent: string;
}) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-slate-500">{label}</p>
          <p className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
            {value}
          </p>
        </div>

        <div className={`rounded-xl p-3 ${accent}`}>
          <Icon className="h-5 w-5" />
        </div>
      </div>

      <p className="mt-3 text-xs text-slate-500">{description}</p>
    </div>
  );
}

function SectionHeading({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 className="text-base font-semibold text-slate-900">
          {title}
        </h2>
        {description && (
          <p className="mt-1 text-xs leading-5 text-slate-500">
            {description}
          </p>
        )}
      </div>

      {action}
    </div>
  );
}

function DatasetDetailContent() {
  const params = useParams<{ id: string }>();
  const datasetId = params.id;

  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<number>(1);
  const [latestProfile, setLatestProfile] =
    useState<ProfilingRunDetail | null>(null);
  const [prepRuns, setPrepRuns] = useState<PreprocessingRun[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Version upload state
  const [newVersionFile, setNewVersionFile] = useState<File | null>(null);
  const [versionInputKey, setVersionInputKey] = useState(0);

  // Action state
  const [busyAction, setBusyAction] = useState<string | null>(null);

  // Preprocessing configuration
  const [missingStrategy, setMissingStrategy] = useState("median");
  const [removeDuplicates, setRemoveDuplicates] = useState(true);
  const [encodingStrategy, setEncodingStrategy] = useState("none");
  const [scalingStrategy, setScalingStrategy] = useState("none");
  const [prepOutputFormat, setPrepOutputFormat] = useState<
    "parquet" | "csv"
  >("parquet");

  const loadVersionArtifacts = useCallback(
    async (dsId: string, version: number) => {
      const [profiles, preps] = await Promise.all([
        api.listProfilingRuns(dsId, version),
        api.listPreprocessingRuns(dsId, version),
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

      const versionNumber = vers[0]?.version_number ?? 1;
      setSelectedVersion(versionNumber);

      if (vers.length > 0) {
        await loadVersionArtifacts(datasetId, versionNumber);
      } else {
        setLatestProfile(null);
        setPrepRuns([]);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load dataset"
      );
    } finally {
      setLoading(false);
    }
  }, [datasetId, loadVersionArtifacts]);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) {
        return loadAll();
      }
      return undefined;
    });
    return () => {
      active = false;
    };
  }, [loadAll]);

  async function handleSelectVersion(version: number) {
    setSelectedVersion(version);
    setError(null);
    setBusyAction("version-select");

    try {
      await loadVersionArtifacts(datasetId, version);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load version"
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleUploadVersion(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    if (!newVersionFile) return;

    setBusyAction("version");
    setError(null);

    try {
      const created = await api.uploadDatasetVersion(
        datasetId,
        newVersionFile
      );

      setNewVersionFile(null);
      setVersionInputKey((previous) => previous + 1);

      await loadAll();
      setSelectedVersion(created.version_number);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Version upload failed"
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunProfile() {
    setBusyAction("profile");
    setError(null);

    try {
      const result = await api.runProfiling(
        datasetId,
        selectedVersion
      );

      setLatestProfile(result);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Profiling failed"
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunPreprocess(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    setBusyAction("preprocess");
    setError(null);

    try {
      await api.runPreprocessing(datasetId, selectedVersion, {
        missing_values: {
          strategy: missingStrategy,
        },
        duplicates: {
          remove_duplicates: removeDuplicates,
        },
        encoding: {
          strategy: encodingStrategy,
        },
        scaling: {
          strategy: scalingStrategy,
        },
        output_format: prepOutputFormat,
      });

      await loadVersionArtifacts(datasetId, selectedVersion);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Preprocessing failed"
      );
    } finally {
      setBusyAction(null);
    }
  }

  const report = latestProfile?.report ?? null;

  const selectedVersionData = versions.find(
    (version) => version.version_number === selectedVersion
  );

  const successfulPrepRuns = prepRuns.filter(
    (run) => run.status === "succeeded"
  );

  return (
    <DashboardLayout
      title={dataset?.name ?? "Dataset Inspector"}
      subtitle="Inspect dataset versions, profile data quality, and configure preprocessing."
    >
      <div className="space-y-7">
        {/* Back navigation and dataset identity */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            href="/datasets"
            className="inline-flex items-center gap-2 text-sm font-medium text-slate-500 transition-colors hover:text-blue-600"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Datasets
          </Link>

          {selectedVersionData && (
            <span className="inline-flex items-center gap-2 rounded-full border border-blue-100 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700">
              <FileCheck2 className="h-3.5 w-3.5" />
              Version {selectedVersion}
            </span>
          )}
        </div>

        {/* Error state */}
        {error && (
          <div
            role="alert"
            className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
          >
            <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <div className="min-w-0 flex-1">
              <p className="font-semibold">Something went wrong</p>
              <p className="mt-1 break-words">{error}</p>
            </div>
            <button
              type="button"
              onClick={() => setError(null)}
              aria-label="Dismiss error"
              className="rounded-md p-1 hover:bg-rose-100"
            >
              <XCircle className="h-4 w-4" />
            </button>
          </div>
        )}

        {loading ? (
          <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center">
            <Loader2 className="mx-auto h-6 w-6 animate-spin text-blue-600" />
            <p className="mt-3 text-sm text-slate-500">
              Loading dataset details...
            </p>
          </div>
        ) : !dataset ? (
          <div className="rounded-2xl border border-slate-200 bg-white px-5 py-12 text-center">
            <Database className="mx-auto h-10 w-10 text-slate-300" />
            <h2 className="mt-4 text-base font-semibold text-slate-900">
              Dataset unavailable
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              The dataset could not be loaded. Check your connection or return to the dataset list.
            </p>
            <Link
              href="/datasets"
              className="mt-4 inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to Datasets
            </Link>
          </div>
        ) : (
          <>
            {/* Dataset overview */}
            <section className="overflow-hidden rounded-2xl border border-blue-100 bg-gradient-to-r from-blue-50 via-white to-indigo-50 p-6">
              <div className="flex flex-col justify-between gap-5 sm:flex-row sm:items-center">
                <div className="flex min-w-0 items-start gap-4">
                  <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-white text-blue-600 shadow-sm ring-1 ring-blue-100">
                    <FileSpreadsheet className="h-7 w-7" />
                  </div>

                  <div className="min-w-0">
                    <p className="text-xs font-semibold uppercase tracking-wider text-blue-600">
                      Dataset Inspector
                    </p>

                    <h2 className="mt-1 break-words text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">
                      {dataset.name}
                    </h2>

                    <p className="mt-2 text-xs text-slate-500">
                      Dataset ID: {datasetId}
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3 sm:min-w-[250px]">
                  <div className="rounded-xl border border-white bg-white/80 p-3">
                    <p className="text-xs text-slate-500">Rows</p>
                    <p className="mt-1 text-lg font-semibold text-slate-900">
                      {selectedVersionData?.row_count ?? dataset.row_count ?? "—"}
                    </p>
                  </div>

                  <div className="rounded-xl border border-white bg-white/80 p-3">
                    <p className="text-xs text-slate-500">Columns</p>
                    <p className="mt-1 text-lg font-semibold text-slate-900">
                      {selectedVersionData?.column_count ?? dataset.column_count ?? "—"}
                    </p>
                  </div>
                </div>
              </div>
            </section>

            {/* Version history */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
              <SectionHeading
                title="Version Management"
                description="Immutable dataset snapshots. Earlier versions remain available when you upload a new one."
                action={
                  <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600">
                    {versions.length} versions
                  </span>
                }
              />

              <div className="mt-5 grid gap-5 xl:grid-cols-3">
                <div className="space-y-3 xl:col-span-2">
                  {versions.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center">
                      <Database className="mx-auto h-7 w-7 text-slate-400" />
                      <p className="mt-2 text-sm font-medium text-slate-800">
                        No version history available
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        Upload a new version to create a dataset snapshot.
                      </p>
                    </div>
                  ) : (
                    versions.map((version) => {
                      const active =
                        version.version_number === selectedVersion;

                      return (
                        <div
                          key={version.id}
                          className={`flex flex-col justify-between gap-4 rounded-xl border p-4 transition-colors sm:flex-row sm:items-center ${
                            active
                              ? "border-blue-200 bg-blue-50/50"
                              : "border-slate-200 bg-white hover:bg-slate-50"
                          }`}
                        >
                          <div className="flex min-w-0 items-start gap-3">
                            <div
                              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                                active
                                  ? "bg-blue-100 text-blue-700"
                                  : "bg-slate-100 text-slate-500"
                              }`}
                            >
                              <FileSpreadsheet className="h-5 w-5" />
                            </div>

                            <div className="min-w-0">
                              <button
                                type="button"
                                disabled={busyAction !== null}
                                onClick={() =>
                                  void handleSelectVersion(
                                    version.version_number
                                  )
                                }
                                className="text-left text-sm font-semibold text-slate-900 hover:text-blue-700 disabled:opacity-60"
                              >
                                Version {version.version_number}
                                {active && (
                                  <span className="ml-2 rounded-full bg-blue-100 px-2 py-0.5 text-[10px] font-semibold text-blue-700">
                                    Selected
                                  </span>
                                )}
                              </button>

                              <p className="mt-1 max-w-full truncate text-xs text-slate-600">
                                {version.original_filename}
                              </p>

                              <p className="mt-1 text-xs text-slate-400">
                                {version.row_count} rows ·{" "}
                                {version.column_count} columns ·{" "}
                                {formatBytes(version.file_size_bytes)}
                              </p>

                              <p className="mt-1 break-all text-[10px] text-slate-400">
                                SHA-256: {version.sha256_hash.slice(0, 16)}...
                              </p>
                            </div>
                          </div>

                          <div className="flex shrink-0 items-center gap-2">
                            <a
                              href={api.getDatasetDownloadUrl(
                                datasetId,
                                version.version_number
                              )}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                            >
                              <Download className="h-3.5 w-3.5" />
                              Download
                            </a>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>

                {/* Upload version */}
                <form
                  onSubmit={handleUploadVersion}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-5"
                >
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-100 text-blue-600">
                    <Upload className="h-5 w-5" />
                  </div>

                  <h3 className="mt-3 text-sm font-semibold text-slate-900">
                    Upload New Version
                  </h3>

                  <p className="mt-1 text-xs leading-5 text-slate-500">
                    Create a new immutable snapshot without modifying previous versions.
                  </p>

                  <label
                    htmlFor="new-version-file"
                    className="mt-4 block cursor-pointer rounded-xl border border-dashed border-slate-300 bg-white p-4 text-center transition-colors hover:border-blue-300 hover:bg-blue-50/40"
                  >
                    <FileSpreadsheet className="mx-auto h-6 w-6 text-blue-600" />
                    <p className="mt-2 break-all text-xs font-medium text-slate-800">
                      {newVersionFile?.name ?? "Choose CSV or Parquet"}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      {newVersionFile
                        ? formatBytes(newVersionFile.size)
                        : "Select a file from your device"}
                    </p>

                    <input
                      key={versionInputKey}
                      id="new-version-file"
                      type="file"
                      accept=".csv,.parquet"
                      disabled={busyAction !== null}
                      onChange={(e) =>
                        setNewVersionFile(
                          e.target.files?.[0] ?? null
                        )
                      }
                      className="sr-only"
                    />
                  </label>

                  <button
                    type="submit"
                    disabled={!newVersionFile || busyAction !== null}
                    className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {busyAction === "version" ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Uploading...
                      </>
                    ) : (
                      <>
                        <Upload className="h-4 w-4" />
                        Create Version
                      </>
                    )}
                  </button>
                </form>
              </div>
            </section>

            {/* Automated profiling */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
              <SectionHeading
                title="Automated Data Profiling"
                description={`Schema detection, missingness analysis, duplicate detection, and heuristic PII screening for version ${selectedVersion}.`}
                action={
                  <button
                    type="button"
                    onClick={() => void handleRunProfile()}
                    disabled={busyAction !== null}
                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {busyAction === "profile" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Play className="h-4 w-4" />
                    )}
                    {busyAction === "profile"
                      ? "Profiling..."
                      : "Run Profiling"}
                  </button>
                }
              />

              {!report ? (
                <div className="mt-5 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-5 py-10 text-center">
                  <BarChart3 className="mx-auto h-8 w-8 text-slate-400" />

                  <h3 className="mt-3 text-sm font-semibold text-slate-900">
                    No profiling results yet
                  </h3>

                  <p className="mt-1 text-xs text-slate-500">
                    Run automated profiling to understand the quality and structure of this dataset version.
                  </p>
                </div>
              ) : (
                <div className="mt-6 space-y-6">
                  {/* Profile metrics */}
                  <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                    <MetricCard
                      label="Completeness"
                      value={`${report.quality.completeness_score.toFixed(1)}%`}
                      description="Overall data completeness"
                      icon={CheckCircle2}
                      accent="bg-emerald-50 text-emerald-600"
                    />

                    <MetricCard
                      label="Missing Cells"
                      value={report.missing.missing_cells}
                      description="Total missing values"
                      icon={AlertTriangle}
                      accent="bg-amber-50 text-amber-600"
                    />

                    <MetricCard
                      label="Duplicate Rows"
                      value={report.duplicates.duplicate_rows}
                      description="Detected duplicate records"
                      icon={Database}
                      accent="bg-violet-50 text-violet-600"
                    />

                    <MetricCard
                      label="PII Flags"
                      value={report.pii_warnings.length}
                      description="Heuristic screening warnings"
                      icon={ShieldAlert}
                      accent="bg-rose-50 text-rose-600"
                    />
                  </div>

                  {/* PII warnings */}
                  {report.pii_warnings.length > 0 && (
                    <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
                      <div className="flex items-start gap-3">
                        <div className="rounded-lg bg-amber-100 p-2 text-amber-700">
                          <AlertTriangle className="h-5 w-5" />
                        </div>

                        <div className="min-w-0 flex-1">
                          <h3 className="text-sm font-semibold text-amber-900">
                            Potential PII Detected
                          </h3>
                          <p className="mt-1 text-xs leading-5 text-amber-800">
                            Heuristic screening identified columns that may contain personally identifiable information. Review these results before sharing or generating synthetic data.
                          </p>

                          <div className="mt-4 space-y-2">
                            {report.pii_warnings.map((warning) => (
                              <div
                                key={warning.column}
                                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-white/70 px-3 py-2"
                              >
                                <div className="min-w-0">
                                  <code className="break-all text-xs font-semibold text-slate-800">
                                    {warning.column}
                                  </code>
                                  <p className="mt-1 text-xs text-slate-500">
                                    {warning.pii_types.join(", ")}
                                  </p>
                                </div>

                                <span className="rounded-full bg-amber-100 px-2.5 py-1 text-[10px] font-semibold text-amber-800">
                                  {warning.confidence} confidence
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  {report.pii_warnings.length === 0 && (
                    <div className="flex items-center gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
                      <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
                      <div>
                        <p className="text-sm font-semibold text-emerald-800">
                          No PII warnings detected
                        </p>
                        <p className="mt-1 text-xs text-emerald-700">
                          Heuristic screening did not flag any columns. This is not a guarantee that the dataset contains no sensitive information.
                        </p>
                      </div>
                    </div>
                  )}

                  {/* Schema table */}
                  <div>
                    <SectionHeading
                      title="Schema & Column Statistics"
                      description="Inferred data types, missing values, and statistical summaries."
                    />

                    <div className="mt-4 overflow-hidden rounded-xl border border-slate-200">
                      <div className="overflow-x-auto">
                        <table className="w-full min-w-[720px] text-left text-sm">
                          <thead className="bg-slate-50">
                            <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
                              <th className="px-4 py-3">Column</th>
                              <th className="px-4 py-3">Inferred Type</th>
                              <th className="px-4 py-3">Missing</th>
                              <th className="px-4 py-3">Statistics / Details</th>
                            </tr>
                          </thead>

                          <tbody className="divide-y divide-slate-100">
                            {Object.entries(report.schema).map(
                              ([column, meta]) => {
                                const numerical = report.numerical[column];
                                const categorical =
                                  report.categorical[column];
                                const missing =
                                  report.missing.columns[column];

                                return (
                                  <tr
                                    key={column}
                                    className="transition-colors hover:bg-slate-50"
                                  >
                                    <td className="px-4 py-3">
                                      <code className="break-all text-xs font-semibold text-slate-800">
                                        {column}
                                      </code>
                                    </td>

                                    <td className="px-4 py-3">
                                      <span className="rounded-md bg-blue-50 px-2 py-1 text-xs font-medium text-blue-700">
                                        {meta.inferred_type}
                                      </span>
                                    </td>

                                    <td className="px-4 py-3 tabular-nums text-slate-600">
                                      {missing
                                        ? `${missing.missing_percentage.toFixed(1)}%`
                                        : "0.0%"}
                                    </td>

                                    <td className="max-w-md px-4 py-3 text-xs leading-5 text-slate-500">
                                      {numerical
                                        ? `Mean: ${numerical.mean ?? "—"} · Std: ${numerical.std ?? "—"} · Min: ${numerical.min ?? "—"} · Max: ${numerical.max ?? "—"}`
                                        : categorical
                                          ? `${categorical.unique_count} unique values · Top: ${categorical.most_frequent?.value ?? "—"}`
                                          : meta.dtype}
                                    </td>
                                  </tr>
                                );
                              }
                            )}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </section>

            {/* Preprocessing and history */}
            <section className="grid gap-6 xl:grid-cols-2">
              {/* Preprocessing form */}
              <form
                onSubmit={handleRunPreprocess}
                className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6"
              >
                <SectionHeading
                  title="Preprocessing Pipeline"
                  description={`Configure transformations for dataset version ${selectedVersion}.`}
                />

                <div className="mt-5 space-y-4">
                  {/* Missing values */}
                  <div>
                    <label
                      htmlFor="missing-strategy"
                      className="mb-1.5 block text-sm font-medium text-slate-700"
                    >
                      Missing Value Handling
                    </label>

                    <select
                      id="missing-strategy"
                      value={missingStrategy}
                      onChange={(e) =>
                        setMissingStrategy(e.target.value)
                      }
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 outline-none transition focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                    >
                      <option value="none">None</option>
                      <option value="mean">Mean Imputation</option>
                      <option value="median">Median Imputation</option>
                      <option value="mode">Mode Imputation</option>
                      <option value="drop_rows">Drop Rows</option>
                    </select>
                  </div>

                  {/* Encoding */}
                  <div>
                    <label
                      htmlFor="encoding-strategy"
                      className="mb-1.5 block text-sm font-medium text-slate-700"
                    >
                      Categorical Encoding
                    </label>

                    <select
                      id="encoding-strategy"
                      value={encodingStrategy}
                      onChange={(e) =>
                        setEncodingStrategy(e.target.value)
                      }
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 outline-none transition focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                    >
                      <option value="none">None</option>
                      <option value="label">Label Encoding</option>
                      <option value="onehot">One-Hot Encoding</option>
                    </select>
                  </div>

                  {/* Scaling */}
                  <div>
                    <label
                      htmlFor="scaling-strategy"
                      className="mb-1.5 block text-sm font-medium text-slate-700"
                    >
                      Numerical Scaling
                    </label>

                    <select
                      id="scaling-strategy"
                      value={scalingStrategy}
                      onChange={(e) =>
                        setScalingStrategy(e.target.value)
                      }
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 outline-none transition focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                    >
                      <option value="none">None</option>
                      <option value="standard">StandardScaler</option>
                      <option value="minmax">MinMaxScaler</option>
                      <option value="robust">RobustScaler</option>
                    </select>
                  </div>

                  {/* Output format */}
                  <div>
                    <label
                      htmlFor="output-format"
                      className="mb-1.5 block text-sm font-medium text-slate-700"
                    >
                      Output Format
                    </label>

                    <select
                      id="output-format"
                      value={prepOutputFormat}
                      onChange={(e) =>
                        setPrepOutputFormat(
                          e.target.value as "parquet" | "csv"
                        )
                      }
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 outline-none transition focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                    >
                      <option value="parquet">Parquet</option>
                      <option value="csv">CSV</option>
                    </select>
                  </div>

                  {/* Duplicates */}
                  <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
                    <input
                      type="checkbox"
                      checked={removeDuplicates}
                      onChange={(e) =>
                        setRemoveDuplicates(e.target.checked)
                      }
                      className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    />

                    <div>
                      <p className="text-sm font-medium text-slate-800">
                        Remove duplicate rows
                      </p>
                      <p className="mt-0.5 text-xs text-slate-500">
                        Remove duplicate records during preprocessing.
                      </p>
                    </div>
                  </label>
                </div>

                <div className="mt-5 border-t border-slate-100 pt-5">
                  <button
                    type="submit"
                    disabled={busyAction !== null}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-3 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {busyAction === "preprocess" ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Running Preprocessing...
                      </>
                    ) : (
                      <>
                        <Play className="h-4 w-4" />
                        Run Preprocessing
                      </>
                    )}
                  </button>
                </div>
              </form>

              {/* Preprocessing history */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
                <SectionHeading
                  title="Preprocessing History"
                  description={`Previous preprocessing runs for version ${selectedVersion}.`}
                  action={
                    <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600">
                      {prepRuns.length} runs
                    </span>
                  }
                />

                <div className="mt-5">
                  {prepRuns.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-5 py-10 text-center">
                      <SlidersHorizontal className="mx-auto h-8 w-8 text-slate-400" />

                      <h3 className="mt-3 text-sm font-semibold text-slate-900">
                        No preprocessing runs
                      </h3>

                      <p className="mt-1 text-xs text-slate-500">
                        Your preprocessing history will appear here after you run the pipeline.
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {prepRuns.map((run) => (
                        <div
                          key={run.id}
                          className="rounded-xl border border-slate-200 p-4 transition-colors hover:bg-slate-50/70"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div className="flex min-w-0 items-center gap-3">
                              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                                <SlidersHorizontal className="h-5 w-5" />
                              </div>

                              <div className="min-w-0">
                                <span
                                  className={`inline-flex rounded-full border px-2.5 py-1 text-[11px] font-medium ${statusBadgeClass(
                                    run.status
                                  )}`}
                                >
                                  {run.status}
                                </span>

                                <p className="mt-1 text-xs text-slate-500">
                                  {run.row_count ?? "—"} rows ·{" "}
                                  {run.column_count ?? "—"} columns
                                </p>
                              </div>
                            </div>

                            {run.status === "succeeded" && (
                              <a
                                href={api.getPreprocessingDownloadUrl(
                                  run.id
                                )}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                              >
                                <Download className="h-3.5 w-3.5" />
                                {run.output_format?.toUpperCase() ??
                                  "Download"}
                              </a>
                            )}
                          </div>

                          <div className="mt-3 flex items-center gap-2 border-t border-slate-100 pt-3 text-xs text-slate-400">
                            <Clock3 className="h-3.5 w-3.5" />
                            {formatDate(run.created_at)}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {successfulPrepRuns.length > 0 && (
                  <div className="mt-4 flex items-center gap-2 rounded-lg bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-700">
                    <CheckCircle2 className="h-4 w-4" />
                    {successfulPrepRuns.length} successful preprocessing run
                    {successfulPrepRuns.length !== 1 ? "s" : ""}
                  </div>
                )}
              </div>
            </section>

            {/* Footer information */}
            <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-3">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                  <HardDrive className="h-4 w-4" />
                </div>

                <div>
                  <p className="text-sm font-medium text-slate-900">
                    Dataset version integrity
                  </p>
                  <p className="text-xs text-slate-500">
                    Version history retains the original file snapshots and SHA-256 hashes.
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => void loadAll()}
                disabled={busyAction !== null || loading}
                className="inline-flex items-center gap-2 text-sm font-medium text-blue-600 hover:text-blue-700 disabled:opacity-50"
              >
                <RefreshCw className="h-4 w-4" />
                Refresh dataset
              </button>
            </div>
          </>
        )}
      </div>
    </DashboardLayout>
  );
}

export default function DatasetDetailPage() {
  return (
    <Suspense fallback={<LoadingFallback />}>
      <DatasetDetailContent />
    </Suspense>
  );
}
