"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Cpu,
  ExternalLink,
  Loader2,
  Play,
  RefreshCw,
} from "lucide-react";
import { DemoModeNotice } from "@/components/layout/demo-mode-notice";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { useDatasets } from "@/hooks/use-datasets";
import { api, isDemoUnsupportedError } from "@/lib/api";
import {
  formatJobStage,
  getJobProgressDisplay,
  isActiveJobStatus,
  resolveJobNavigationLinks,
} from "@/lib/job-helpers";
import type { BackgroundJob, DatasetVersion, SynthesisRun } from "@/lib/types";
import { formatDate } from "@/lib/utils";

const JOB_POLL_INTERVAL_MS = 2500;

function statusBadgeClass(status: string): string {
  switch (status) {
    case "completed":
      return "bg-emerald-500/15 text-emerald-400 border-emerald-500/30";
    case "running":
      return "bg-cyan-500/15 text-cyan-400 border-cyan-500/30";
    case "queued":
      return "bg-amber-500/15 text-amber-400 border-amber-500/30";
    case "failed":
      return "bg-rose-500/15 text-rose-400 border-rose-500/30";
    default:
      return "bg-slate-800 text-slate-300 border-slate-700";
  }
}

export default function BackgroundJobsPage() {
  const { datasets } = useDatasets();
  const [jobs, setJobs] = useState<BackgroundJob[]>([]);
  const [selectedJob, setSelectedJob] = useState<BackgroundJob | null>(null);
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [demoUnavailable, setDemoUnavailable] = useState(false);
  const pollInFlightRef = useRef(false);
  const selectedJobIdRef = useRef<string | null>(null);

  useEffect(() => {
    selectedJobIdRef.current = selectedJob?.job_id ?? null;
  }, [selectedJob]);

  const datasetNamesById = useMemo(() => {
    const map = new Map<string, string>();
    for (const d of datasets) {
      map.set(d.id, d.name);
    }
    return map;
  }, [datasets]);

  // Synthesis job form
  const [synDatasetId, setSynDatasetId] = useState("");
  const activeSynDatasetId = synDatasetId || datasets[0]?.id || "";
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [synVersion, setSynVersion] = useState(1);
  const [synAlgorithm, setSynAlgorithm] = useState("gaussian_copula");
  const [synRows, setSynRows] = useState(100);
  const [submittingSyn, setSubmittingSyn] = useState(false);

  // Evaluation job form
  const [synthesisRuns, setSynthesisRuns] = useState<SynthesisRun[]>([]);
  const [evalSynRunId, setEvalSynRunId] = useState("");
  const [evalType, setEvalType] = useState<"fidelity" | "utility" | "privacy">("fidelity");
  const [utilityTarget, setUtilityTarget] = useState("");
  const [submittingEval, setSubmittingEval] = useState(false);

  const loadJobs = useCallback(async () => {
    if (pollInFlightRef.current) return;
    pollInFlightRef.current = true;
    try {
      const data = await api.listJobs({
        job_type: typeFilter || undefined,
        status: statusFilter || undefined,
        limit: 100,
      });
      setJobs(data);
      setError(null);

      const targetId =
        selectedJobIdRef.current ||
        (typeof window !== "undefined"
          ? new URLSearchParams(window.location.search).get("jobId")
          : null);
      if (targetId) {
        const matched = data.find((j) => j.job_id === targetId);
        if (matched) {
          setSelectedJob(matched);
        } else if (selectedJobIdRef.current === targetId) {
          try {
            const detail = await api.getJobStatus(targetId);
            setSelectedJob(detail);
          } catch {
            // ignore transient detail fetch error
          }
        }
      }
    } catch (err) {
      if (isDemoUnsupportedError(err)) {
        setDemoUnavailable(true);
        setError(null);
      } else {
        setError(err instanceof Error ? err.message : "Failed to load background jobs");
      }
    } finally {
      pollInFlightRef.current = false;
      setLoading(false);
    }
  }, [typeFilter, statusFilter]);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) {
        return loadJobs();
      }
      return undefined;
    });
    return () => {
      active = false;
    };
  }, [loadJobs]);

  useEffect(() => {
    if (!activeSynDatasetId) return;
    let active = true;
    api
      .listDatasetVersions(activeSynDatasetId)
      .then((vers) => {
        if (!active) return;
        setVersions(vers);
        if (vers.length > 0) setSynVersion(vers[vers.length - 1].version_number);
      })
      .catch(() => {
        if (active) setVersions([]);
      });
    return () => {
      active = false;
    };
  }, [activeSynDatasetId]);

  useEffect(() => {
    let active = true;
    api
      .listAllSynthesisRuns()
      .then((runs) => {
        if (!active) return;
        const succeeded = runs.filter((r) => r.status === "succeeded");
        setSynthesisRuns(succeeded);
        if (succeeded.length > 0) {
          setEvalSynRunId((prev) => prev || succeeded[0].id);
        }
      })
      .catch(() => {
        if (active) setSynthesisRuns([]);
      });
    return () => {
      active = false;
    };
  }, []);

  const hasActiveJobs = useMemo(
    () =>
      jobs.some((j) => isActiveJobStatus(j.status)) ||
      (selectedJob !== null && isActiveJobStatus(selectedJob.status)),
    [jobs, selectedJob]
  );

  // Poll at fixed interval only while any job is active, preventing overlapping requests
  useEffect(() => {
    if (!hasActiveJobs) return;
    let mounted = true;
    const timer = setInterval(() => {
      if (mounted) {
        void loadJobs();
      }
    }, JOB_POLL_INTERVAL_MS);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [hasActiveJobs, loadJobs]);

  const counts = useMemo(() => {
    return {
      total: jobs.length,
      running: jobs.filter((j) => j.status === "running" || j.status === "queued").length,
      completed: jobs.filter((j) => j.status === "completed").length,
      failed: jobs.filter((j) => j.status === "failed").length,
    };
  }, [jobs]);

  async function handleSubmitSynthesis(e: React.FormEvent) {
    e.preventDefault();
    if (!activeSynDatasetId) return;
    setSubmittingSyn(true);
    setError(null);
    try {
      const res = await api.submitSynthesisJob({
        dataset_id: activeSynDatasetId,
        version_number: synVersion,
        algorithm: synAlgorithm,
        num_rows: synRows,
        output_format: "parquet",
      });
      await loadJobs();
      const detail = await api.getJobStatus(res.job_id);
      setSelectedJob(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit synthesis job");
    } finally {
      setSubmittingSyn(false);
    }
  }

  async function handleSubmitEvaluation(e: React.FormEvent) {
    e.preventDefault();
    if (!evalSynRunId) return;
    setSubmittingEval(true);
    setError(null);
    try {
      const config =
        evalType === "utility" && utilityTarget.trim()
          ? { target_column: utilityTarget.trim(), task_type: "auto" }
          : {};
      const res = await api.submitEvaluationJob({
        synthesis_run_id: evalSynRunId,
        evaluation_type: evalType,
        configuration: config,
      });
      await loadJobs();
      const detail = await api.getJobStatus(res.job_id);
      setSelectedJob(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit evaluation job");
    } finally {
      setSubmittingEval(false);
    }
  }

  return (
    <DashboardLayout title="Background Jobs">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-white">Background Jobs</h1>
            <p className="mt-1 text-sm text-slate-400">
              Asynchronous Celery + Redis job execution with PostgreSQL state persistence and automatic polling.
            </p>
          </div>
          <button
            onClick={loadJobs}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
          >
            <RefreshCw className={`h-4 w-4 ${hasActiveJobs ? "animate-spin text-cyan-400" : ""}`} />
            Refresh
          </button>
        </div>

        {demoUnavailable && (
          <DemoModeNotice
            title="Background Jobs"
            badge="Full deployment"
            message="Asynchronous Celery workers are unavailable in the serverless demo. Supported lightweight ML workflows run synchronously."
            detail="Use Synthetic Data Studio, Profiling, Fidelity, Utility v3, and Privacy Evaluation directly — they execute synchronously in the public demo."
          />
        )}

        {error && !demoUnavailable && (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
            <span>{error}</span>
            <button
              type="button"
              onClick={() => void loadJobs()}
              className="rounded border border-rose-400/40 px-2.5 py-1 text-xs font-medium text-rose-200 hover:bg-rose-500/20"
            >
              Retry
            </button>
          </div>
        )}

        {/* Summary Cards */}
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="text-xs text-slate-400">All Jobs</div>
            <div className="mt-1 text-2xl font-semibold text-white">{counts.total}</div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="text-xs text-slate-400">Queued / Running</div>
            <div className="mt-1 text-2xl font-semibold text-cyan-400">{counts.running}</div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="text-xs text-slate-400">Completed</div>
            <div className="mt-1 text-2xl font-semibold text-emerald-400">{counts.completed}</div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="text-xs text-slate-400">Failed</div>
            <div className="mt-1 text-2xl font-semibold text-rose-400">{counts.failed}</div>
          </div>
        </div>

        {/* Submission Forms */}
        <div className="grid gap-6 lg:grid-cols-2">
          <form
            onSubmit={handleSubmitSynthesis}
            className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5"
          >
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Cpu className="h-4 w-4 text-emerald-400" />
              Submit Synthesis Job
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-slate-400">Dataset</label>
                <select
                  value={activeSynDatasetId}
                  onChange={(e) => setSynDatasetId(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  {datasets.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Version</label>
                <select
                  value={synVersion}
                  onChange={(e) => setSynVersion(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  {versions.map((v) => (
                    <option key={v.id} value={v.version_number}>
                      v{v.version_number} ({v.row_count} rows)
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Algorithm</label>
                <select
                  value={synAlgorithm}
                  onChange={(e) => setSynAlgorithm(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  <option value="gaussian_copula">Gaussian Copula</option>
                  <option value="ctgan">CTGAN</option>
                  <option value="tvae">TVAE</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Rows</label>
                <input
                  type="number"
                  min={1}
                  max={1000000}
                  value={synRows}
                  onChange={(e) => setSynRows(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={submittingSyn || !activeSynDatasetId}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-2 text-sm font-medium text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              {submittingSyn ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              Queue Synthesis Job
            </button>
          </form>

          <form
            onSubmit={handleSubmitEvaluation}
            className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5"
          >
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <CheckCircle2 className="h-4 w-4 text-cyan-400" />
              Submit Evaluation Job
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs text-slate-400">Synthesis Run</label>
                <select
                  value={evalSynRunId}
                  onChange={(e) => setEvalSynRunId(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  {synthesisRuns.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.algorithm} · {r.generated_rows ?? r.requested_rows} rows ({r.id.slice(0, 8)})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Evaluation Type</label>
                <select
                  value={evalType}
                  onChange={(e) =>
                    setEvalType(e.target.value as "fidelity" | "utility" | "privacy")
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  <option value="fidelity">Statistical Fidelity</option>
                  <option value="utility">Downstream ML Utility (TSTR)</option>
                  <option value="privacy">Privacy Attack Evaluation</option>
                </select>
              </div>
              {evalType === "utility" && (
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Target Column</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. approved"
                    value={utilityTarget}
                    onChange={(e) => setUtilityTarget(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>
              )}
            </div>
            <button
              type="submit"
              disabled={submittingEval || !evalSynRunId}
              className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              {submittingEval ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              Queue Evaluation Job
            </button>
          </form>
        </div>

        {/* Filters + Job Table + Detail Panel */}
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5 lg:col-span-2">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-sm font-semibold text-white">Job Queue</h2>
              <div className="flex gap-2">
                <select
                  aria-label="Filter by job type"
                  value={typeFilter}
                  onChange={(e) => setTypeFilter(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
                >
                  <option value="">All Types</option>
                  <option value="synthesis">Synthesis</option>
                  <option value="dp_synthesis">DP Synthesis</option>
                  <option value="evaluation">Evaluation</option>
                </select>
                <select
                  aria-label="Filter by job status"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
                >
                  <option value="">All Statuses</option>
                  <option value="queued">Queued</option>
                  <option value="running">Running</option>
                  <option value="completed">Completed</option>
                  <option value="failed">Failed</option>
                </select>
              </div>
            </div>

            {loading ? (
              <div className="space-y-2 py-4">
                <div className="h-14 animate-pulse rounded-lg bg-slate-800/60" />
                <div className="h-14 animate-pulse rounded-lg bg-slate-800/40" />
              </div>
            ) : jobs.length === 0 ? (
              <div className="py-8 text-center text-sm text-slate-400">
                No background jobs found. Submit a synthesis or evaluation job above.
              </div>
            ) : (
              <div className="space-y-2">
                {jobs.map((job) => {
                  const prog = getJobProgressDisplay(job);
                  const dsName =
                    datasetNamesById.get(job.dataset_id) ||
                    `${job.dataset_id.slice(0, 8)}…`;
                  return (
                    <button
                      key={job.job_id}
                      type="button"
                      onClick={() => setSelectedJob(job)}
                      className={`w-full rounded-lg border px-4 py-3 text-left transition-colors ${
                        selectedJob?.job_id === job.job_id
                          ? "border-emerald-500/40 bg-emerald-500/10"
                          : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-white">
                            <span className="capitalize">
                              {job.job_type.replace("_", " ")}
                              {job.evaluation_type ? ` (${job.evaluation_type})` : ""}
                            </span>
                            <span className="font-mono text-xs text-slate-500">
                              · {job.job_id.slice(0, 8)}
                            </span>
                            {job.retry_count > 0 && (
                              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-300">
                                retries: {job.retry_count}
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 text-xs text-slate-400">
                            {dsName} · Stage: {formatJobStage(job.current_stage)} · Created{" "}
                            {formatDate(job.created_at)}
                          </div>
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <span className="text-xs font-mono text-slate-300">
                            {prog.label}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${statusBadgeClass(
                              job.status
                            )}`}
                          >
                            {isActiveJobStatus(job.status) && (
                              <Clock className="h-3 w-3" />
                            )}
                            {job.status === "failed" && (
                              <AlertCircle className="h-3 w-3" />
                            )}
                            {job.status}
                          </span>
                        </div>
                      </div>
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                        {prog.indeterminate ? (
                          <div className="h-full w-1/3 animate-pulse rounded-full bg-cyan-400" />
                        ) : (
                          <div
                            className={`h-full rounded-full transition-all ${
                              job.status === "failed"
                                ? "bg-rose-500"
                                : job.status === "completed"
                                  ? "bg-emerald-500"
                                  : "bg-cyan-400"
                            }`}
                            style={{ width: `${prog.percentage ?? 0}%` }}
                          />
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
            <h2 className="text-sm font-semibold text-white">Job Details</h2>
            {!selectedJob ? (
              <p className="mt-3 text-xs text-slate-400">
                Select a job from the queue to inspect its status, stage, timestamps, and result links.
              </p>
            ) : (
              <div className="mt-4 space-y-3 text-xs">
                <div>
                  <span className="text-slate-400">Job ID:</span>
                  <div className="mt-0.5 break-all font-mono text-slate-200">
                    {selectedJob.job_id}
                  </div>
                </div>
                <div>
                  <span className="text-slate-400">Celery Task ID:</span>
                  <div className="mt-0.5 break-all font-mono text-slate-200">
                    {selectedJob.celery_task_id ?? "—"}
                  </div>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Status:</span>
                  <span className="font-medium capitalize text-white">
                    {selectedJob.status}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Stage:</span>
                  <span className="font-medium text-slate-200">
                    {formatJobStage(selectedJob.current_stage)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Progress:</span>
                  <span className="font-mono text-slate-200">
                    {getJobProgressDisplay(selectedJob).label}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Retry Count:</span>
                  <span className="font-mono text-slate-200">
                    {selectedJob.retry_count}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Dataset:</span>
                  <span className="text-slate-200">
                    {datasetNamesById.get(selectedJob.dataset_id) ||
                      selectedJob.dataset_id.slice(0, 8)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Created:</span>
                  <span className="text-slate-300">
                    {formatDate(selectedJob.created_at)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Started:</span>
                  <span className="text-slate-300">
                    {selectedJob.started_at ? formatDate(selectedJob.started_at) : "—"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Completed:</span>
                  <span className="text-slate-300">
                    {selectedJob.completed_at
                      ? formatDate(selectedJob.completed_at)
                      : "—"}
                  </span>
                </div>
                {(selectedJob.synthesis_run_id ||
                  selectedJob.dp_synthesis_run_id ||
                  selectedJob.evaluation_run_id ||
                  selectedJob.utility_evaluation_run_id ||
                  selectedJob.privacy_evaluation_run_id) && (
                  <div>
                    <span className="text-slate-400">Linked Run ID:</span>
                    <div className="mt-0.5 break-all font-mono text-slate-200">
                      {selectedJob.dp_synthesis_run_id ||
                        selectedJob.synthesis_run_id ||
                        selectedJob.evaluation_run_id ||
                        selectedJob.utility_evaluation_run_id ||
                        selectedJob.privacy_evaluation_run_id}
                    </div>
                  </div>
                )}
                {selectedJob.error_message && (
                  <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-rose-300">
                    {selectedJob.error_message}
                  </div>
                )}
                {selectedJob.result && (
                  <div>
                    <span className="text-slate-400">Result:</span>
                    <pre className="mt-1 overflow-x-auto rounded-lg bg-slate-950 p-2.5 text-[11px] text-emerald-300">
                      {JSON.stringify(selectedJob.result, null, 2)}
                    </pre>
                  </div>
                )}
                <div className="flex flex-wrap gap-2 pt-2">
                  {resolveJobNavigationLinks(selectedJob).map((link) => (
                    <Link
                      key={link.href + link.label}
                      href={link.href}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-[11px] font-medium text-slate-100 hover:bg-slate-700"
                    >
                      <span>{link.label}</span>
                      <ExternalLink className="h-3 w-3" />
                    </Link>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
