"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  BarChart3,
  Database,
  FileCheck2,
  Sparkles,
} from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type { Dataset, EvaluationRun, SynthesisRun } from "@/lib/types";
import { formatBytes, formatDate, statusBadgeClass } from "@/lib/utils";

export default function DashboardPage() {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [synthesisRuns, setSynthesisRuns] = useState<SynthesisRun[]>([]);
  const [evaluationRuns, setEvaluationRuns] = useState<EvaluationRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [orgs, synRuns, evalRuns] = await Promise.all([
          api.listOrganizations(),
          api.listAllSynthesisRuns(),
          api.listAllEvaluationRuns(),
        ]);

        const allDatasets: Dataset[] = [];
        for (const org of orgs) {
          const projects = await api.listProjects(org.id);
          for (const proj of projects) {
            const ds = await api.listDatasets(proj.id);
            allDatasets.push(...ds);
          }
        }

        if (!active) return;
        allDatasets.sort(
          (a, b) =>
            new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
        );
        setDatasets(allDatasets);
        setSynthesisRuns(synRuns);
        setEvaluationRuns(evalRuns);
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Failed to load dashboard data"
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, []);

  const completedEvals = evaluationRuns.filter(
    (e) => e.status === "succeeded" && e.overall_score !== null
  );
  const avgFidelity =
    completedEvals.length > 0
      ? (
          completedEvals.reduce((acc, e) => acc + (e.overall_score ?? 0), 0) /
          completedEvals.length
        ).toFixed(1)
      : null;

  return (
    <DashboardLayout
      title="Dashboard"
      subtitle="Real-time overview of datasets, synthesis runs, and statistical fidelity"
    >
      {error && (
        <div className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {/* Metric cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-xs font-medium uppercase tracking-wider">
              Total Datasets
            </span>
            <Database className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-3 text-3xl font-semibold text-white">
            {loading ? "—" : datasets.length}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Across all workspace projects
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-xs font-medium uppercase tracking-wider">
              Synthesis Runs
            </span>
            <Sparkles className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-3 text-3xl font-semibold text-white">
            {loading ? "—" : synthesisRuns.length}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            {synthesisRuns.filter((r) => r.status === "succeeded").length} succeeded
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-xs font-medium uppercase tracking-wider">
              Evaluation Runs
            </span>
            <FileCheck2 className="h-4 w-4 text-violet-400" />
          </div>
          <div className="mt-3 text-3xl font-semibold text-white">
            {loading ? "—" : completedEvals.length}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Completed fidelity evaluations
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-xs font-medium uppercase tracking-wider">
              Average Fidelity
            </span>
            <BarChart3 className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-3 text-3xl font-semibold text-white">
            {loading ? "—" : avgFidelity !== null ? `${avgFidelity} / 100` : "No data"}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Mean score across evaluated runs
          </p>
        </div>
      </div>

      {/* Recent datasets and activity */}
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Recent Datasets</h2>
            <Link
              href="/datasets"
              className="inline-flex items-center gap-1 text-xs font-medium text-emerald-400 hover:text-emerald-300"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {loading ? (
            <p className="mt-6 text-sm text-slate-400">Loading datasets...</p>
          ) : datasets.length === 0 ? (
            <div className="mt-6 rounded-lg border border-dashed border-slate-800 p-6 text-center">
              <p className="text-sm text-slate-400">No datasets uploaded yet.</p>
              <Link
                href="/datasets"
                className="mt-3 inline-block rounded-lg bg-emerald-500/20 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/30"
              >
                Upload your first dataset
              </Link>
            </div>
          ) : (
            <div className="mt-4 divide-y divide-slate-800/80">
              {datasets.slice(0, 5).map((ds) => (
                <Link
                  key={ds.id}
                  href={`/datasets/${ds.id}`}
                  className="flex items-center justify-between py-3 hover:bg-slate-800/40 px-2 rounded-lg transition-colors"
                >
                  <div>
                    <div className="text-sm font-medium text-slate-100">
                      {ds.name}
                    </div>
                    <div className="text-xs text-slate-400">
                      {ds.file_format.toUpperCase()} · {ds.row_count ?? 0} rows ·{" "}
                      {ds.column_count ?? 0} cols · {formatBytes(ds.file_size_bytes)}
                    </div>
                  </div>
                  <span className="text-xs text-slate-500">
                    {formatDate(ds.created_at)}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Recent Synthesis &amp; Evaluation Activity
            </h2>
            <Link
              href="/synthesis"
              className="inline-flex items-center gap-1 text-xs font-medium text-emerald-400 hover:text-emerald-300"
            >
              Open studio <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {loading ? (
            <p className="mt-6 text-sm text-slate-400">Loading activity...</p>
          ) : synthesisRuns.length === 0 && evaluationRuns.length === 0 ? (
            <div className="mt-6 rounded-lg border border-dashed border-slate-800 p-6 text-center">
              <p className="text-sm text-slate-400">
                No synthesis or evaluation runs recorded yet.
              </p>
            </div>
          ) : (
            <div className="mt-4 space-y-3">
              {evaluationRuns.slice(0, 4).map((ev) => (
                <Link
                  key={ev.id}
                  href={`/evaluations/${ev.id}`}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2.5 hover:border-slate-700"
                >
                  <div>
                    <div className="text-xs font-medium text-slate-200">
                      Fidelity Evaluation
                    </div>
                    <div className="text-xs text-slate-400">
                      Score:{" "}
                      {ev.overall_score !== null ? `${ev.overall_score} / 100` : "—"}
                    </div>
                  </div>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                      ev.status
                    )}`}
                  >
                    {ev.status}
                  </span>
                </Link>
              ))}
              {synthesisRuns.slice(0, 4).map((run) => (
                <div
                  key={run.id}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2.5"
                >
                  <div>
                    <div className="text-xs font-medium text-slate-200">
                      Synthesis ({run.algorithm})
                    </div>
                    <div className="text-xs text-slate-400">
                      {run.generated_rows ?? run.requested_rows} rows ·{" "}
                      {formatDate(run.created_at)}
                    </div>
                  </div>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                      run.status
                    )}`}
                  >
                    {run.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </DashboardLayout>
  );
}
