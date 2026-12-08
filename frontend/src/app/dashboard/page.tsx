"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Clock3,
  Database,
  FileCheck2,
  FlaskConical,
  Lock,
  Plus,
  Sparkles,
  Upload,
  Workflow,
} from "lucide-react";

import { useAuth } from "@/components/auth/auth-provider";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type {
  Dataset,
  EvaluationRun,
  SynthesisRun,
} from "@/lib/types";
import {
  formatBytes,
  formatDate,
  statusBadgeClass,
} from "@/lib/utils";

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
  icon: React.ElementType;
  accent: string;
}) {
  return (
    <div className="group rounded-2xl border border-slate-200 bg-white p-5 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-blue-200 hover:shadow-md">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm font-medium text-slate-500">{label}</p>
          <p className="mt-3 text-3xl font-semibold tracking-tight text-slate-900">
            {value}
          </p>
        </div>

        <div className={`rounded-xl p-3 ${accent}`}>
          <Icon className="h-5 w-5" />
        </div>
      </div>

      <p className="mt-4 text-xs text-slate-500">{description}</p>
    </div>
  );
}

function SectionHeading({
  title,
  description,
  href,
  linkLabel,
}: {
  title: string;
  description?: string;
  href?: string;
  linkLabel?: string;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 className="text-base font-semibold text-slate-900">
          {title}
        </h2>
        {description && (
          <p className="mt-1 text-xs text-slate-500">{description}</p>
        )}
      </div>

      {href && linkLabel && (
        <Link
          href={href}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-blue-600 transition-colors hover:text-blue-700"
        >
          {linkLabel}
          <ArrowRight className="h-4 w-4" />
        </Link>
      )}
    </div>
  );
}

function QuickAction({
  href,
  title,
  description,
  icon: Icon,
}: {
  href: string;
  title: string;
  description: string;
  icon: React.ElementType;
}) {
  return (
    <Link
      href={href}
      className="group flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-4 transition-all hover:border-blue-200 hover:bg-blue-50/40"
    >
      <div className="rounded-xl bg-blue-50 p-3 text-blue-600 transition-colors group-hover:bg-blue-100">
        <Icon className="h-5 w-5" />
      </div>

      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-slate-900">
          {title}
        </p>
        <p className="mt-1 text-xs text-slate-500">
          {description}
        </p>
      </div>

      <ArrowRight className="h-4 w-4 shrink-0 text-slate-400 transition-transform group-hover:translate-x-1 group-hover:text-blue-600" />
    </Link>
  );
}

export default function DashboardPage() {
  const { user, loading: authLoading } = useAuth();
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [synthesisRuns, setSynthesisRuns] = useState<SynthesisRun[]>([]);
  const [evaluationRuns, setEvaluationRuns] = useState<EvaluationRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (authLoading || !user) return;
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

        const projectGroups = await Promise.all(
          orgs.map((org) => api.listProjects(org.id))
        );

        const projectLists = projectGroups.flat();

        const datasetGroups = await Promise.all(
          projectLists.map((project) => api.listDatasets(project.id))
        );

        const allDatasets = datasetGroups.flat();

        if (!active) return;

        allDatasets.sort(
          (a, b) =>
            new Date(b.created_at).getTime() -
            new Date(a.created_at).getTime()
        );

        setDatasets(allDatasets);
        setSynthesisRuns(synRuns);
        setEvaluationRuns(evalRuns);
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : "Failed to load dashboard data"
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
  }, [authLoading, user]);

  const completedEvals = evaluationRuns.filter(
    (evaluation) =>
      evaluation.status === "succeeded" &&
      evaluation.overall_score !== null
  );

  const successfulSynthesisRuns = synthesisRuns.filter(
    (run) => run.status === "succeeded"
  );

  const avgFidelity =
    completedEvals.length > 0
      ? (
          completedEvals.reduce(
            (total, evaluation) =>
              total + (evaluation.overall_score ?? 0),
            0
          ) / completedEvals.length
        ).toFixed(1)
      : null;

  return (
    <DashboardLayout
      title="Dashboard"
      subtitle="Monitor your datasets, synthetic data generation, and privacy evaluation workflows."
    >
      <div className="space-y-7">
        {/* Welcome section */}
        <section className="relative overflow-hidden rounded-2xl border border-blue-100 bg-gradient-to-r from-blue-50 via-white to-indigo-50 p-6 sm:p-8">
          <div className="pointer-events-none absolute -right-10 -top-16 h-48 w-48 rounded-full bg-blue-100/60 blur-3xl" />

          <div className="relative flex flex-col justify-between gap-5 sm:flex-row sm:items-center">
            <div className="max-w-2xl">
              <div className="inline-flex items-center gap-2 rounded-full border border-blue-100 bg-white/80 px-3 py-1 text-xs font-medium text-blue-700">
                <Sparkles className="h-3.5 w-3.5" />
                Synthetic Data Workspace
              </div>

              <h2 className="mt-4 text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">
                Welcome to SYNTHFORGE
              </h2>

              <p className="mt-2 max-w-xl text-sm leading-6 text-slate-600">
                Generate high-quality synthetic datasets, evaluate
                statistical fidelity, and explore privacy-aware data
                workflows from one workspace.
              </p>
            </div>

            <Link
              href="/datasets"
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700"
            >
              <Plus className="h-4 w-4" />
              Add Dataset
            </Link>
          </div>
        </section>

        {/* Error state */}
        {error && (
          <div
            role="alert"
            className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
          >
            <div className="mt-0.5">
              <Clock3 className="h-4 w-4" />
            </div>
            <div>
              <p className="font-semibold">Unable to load dashboard data</p>
              <p className="mt-1">{error}</p>
            </div>
          </div>
        )}

        {/* KPI cards */}
        <section>
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Workspace Overview
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                A snapshot of your workspace activity
              </p>
            </div>
            <span className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs text-slate-500">
              All workspaces
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="Total Datasets"
              value={loading ? "—" : datasets.length}
              description="Across all workspace projects"
              icon={Database}
              accent="bg-emerald-50 text-emerald-600"
            />

            <MetricCard
              label="Synthesis Runs"
              value={loading ? "—" : synthesisRuns.length}
              description={`${successfulSynthesisRuns.length} successful runs`}
              icon={Sparkles}
              accent="bg-blue-50 text-blue-600"
            />

            <MetricCard
              label="Completed Evaluations"
              value={loading ? "—" : completedEvals.length}
              description="Successful fidelity evaluations"
              icon={FileCheck2}
              accent="bg-violet-50 text-violet-600"
            />

            <MetricCard
              label="Average Fidelity"
              value={
                loading
                  ? "—"
                  : avgFidelity !== null
                    ? `${avgFidelity}%`
                    : "No data"
              }
              description="Mean score across completed evaluations"
              icon={BarChart3}
              accent="bg-amber-50 text-amber-600"
            />
          </div>
        </section>

        {/* Quick actions */}
        <section>
          <SectionHeading
            title="Quick Actions"
            description="Jump straight into your most-used workflows"
          />

          <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <QuickAction
              href="/datasets"
              title="Manage Datasets"
              description="Upload and inspect your data"
              icon={Upload}
            />

            <QuickAction
              href="/synthesis"
              title="Generate Synthetic Data"
              description="Configure a synthesis run"
              icon={Sparkles}
            />

            <QuickAction
              href="/dp"
              title="Privacy Studio"
              description="Explore differential privacy"
              icon={Lock}
            />

            <QuickAction
              href="/comparison"
              title="Compare Results"
              description="Analyze utility and privacy trade-offs"
              icon={Workflow}
            />
          </div>
        </section>

        {/* Recent datasets and activity */}
        <section className="grid gap-6 xl:grid-cols-2">
          {/* Recent datasets */}
          <div className="min-w-0 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <SectionHeading
              title="Recent Datasets"
              description="Your latest uploaded datasets"
              href="/datasets"
              linkLabel="View all"
            />

            {loading ? (
              <div className="mt-6 space-y-4">
                {[1, 2, 3].map((item) => (
                  <div
                    key={item}
                    className="flex animate-pulse items-center gap-3"
                  >
                    <div className="h-10 w-10 rounded-xl bg-slate-100" />
                    <div className="flex-1 space-y-2">
                      <div className="h-3 w-2/5 rounded bg-slate-100" />
                      <div className="h-2.5 w-3/5 rounded bg-slate-100" />
                    </div>
                  </div>
                ))}
              </div>
            ) : datasets.length === 0 ? (
              <div className="mt-6 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 px-5 py-10 text-center">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                  <Database className="h-6 w-6" />
                </div>

                <h3 className="mt-3 text-sm font-semibold text-slate-900">
                  No datasets yet
                </h3>

                <p className="mt-1 text-xs text-slate-500">
                  Upload your first dataset to get started.
                </p>

                <Link
                  href="/datasets"
                  className="mt-4 inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  <Upload className="h-3.5 w-3.5" />
                  Upload Dataset
                </Link>
              </div>
            ) : (
              <div className="mt-4 divide-y divide-slate-100">
                {datasets.slice(0, 5).map((dataset) => (
                  <Link
                    key={dataset.id}
                    href={`/datasets/${dataset.id}`}
                    className="group flex items-center gap-3 rounded-lg px-2 py-3 transition-colors hover:bg-slate-50"
                  >
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                      <Database className="h-5 w-5" />
                    </div>

                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-900 group-hover:text-blue-700">
                        {dataset.name}
                      </p>

                      <p className="mt-1 truncate text-xs text-slate-500">
                        {dataset.file_format.toUpperCase()} ·{" "}
                        {dataset.row_count ?? 0} rows ·{" "}
                        {dataset.column_count ?? 0} columns ·{" "}
                        {formatBytes(dataset.file_size_bytes)}
                      </p>
                    </div>

                    <div className="shrink-0 text-right">
                      <p className="text-xs text-slate-500">
                        {formatDate(dataset.created_at)}
                      </p>
                      <ArrowRight className="ml-auto mt-1 h-3.5 w-3.5 text-slate-300 transition-colors group-hover:text-blue-600" />
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </div>

          {/* Recent activity */}
          <div className="min-w-0 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <SectionHeading
              title="Recent Activity"
              description="Your latest synthesis and evaluation runs"
              href="/synthesis"
              linkLabel="Open Studio"
            />

            {loading ? (
              <div className="mt-6 space-y-4">
                {[1, 2, 3].map((item) => (
                  <div
                    key={item}
                    className="flex animate-pulse items-center gap-3"
                  >
                    <div className="h-10 w-10 rounded-xl bg-slate-100" />
                    <div className="flex-1 space-y-2">
                      <div className="h-3 w-2/5 rounded bg-slate-100" />
                      <div className="h-2.5 w-3/5 rounded bg-slate-100" />
                    </div>
                  </div>
                ))}
              </div>
            ) : synthesisRuns.length === 0 &&
              evaluationRuns.length === 0 ? (
              <div className="mt-6 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 px-5 py-10 text-center">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                  <FlaskConical className="h-6 w-6" />
                </div>

                <h3 className="mt-3 text-sm font-semibold text-slate-900">
                  No activity recorded
                </h3>

                <p className="mt-1 text-xs text-slate-500">
                  Your synthesis and evaluation runs will appear here.
                </p>

                <Link
                  href="/synthesis"
                  className="mt-4 inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Start Synthesis
                </Link>
              </div>
            ) : (
              <div className="mt-4 space-y-3">
                {evaluationRuns.slice(0, 4).map((evaluation) => (
                  <Link
                    key={evaluation.id}
                    href={`/evaluations/${evaluation.id}`}
                    className="flex items-center gap-3 rounded-xl border border-slate-100 p-3 transition-colors hover:border-blue-200 hover:bg-blue-50/30"
                  >
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                      <BarChart3 className="h-5 w-5" />
                    </div>

                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-slate-900">
                        Fidelity Evaluation
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        Score:{" "}
                        {evaluation.overall_score !== null
                          ? `${evaluation.overall_score} / 100`
                          : "Not available"}
                      </p>
                    </div>

                    <span
                      className={`shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-medium ${statusBadgeClass(
                        evaluation.status
                      )}`}
                    >
                      {evaluation.status}
                    </span>
                  </Link>
                ))}

                {synthesisRuns.slice(0, 4).map((run) => (
                  <div
                    key={run.id}
                    className="flex items-center gap-3 rounded-xl border border-slate-100 p-3"
                  >
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                      <Sparkles className="h-5 w-5" />
                    </div>

                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-900">
                        Synthesis · {run.algorithm}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {run.generated_rows ?? run.requested_rows} rows
                        {" · "}
                        {formatDate(run.created_at)}
                      </p>
                    </div>

                    <span
                      className={`shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-medium ${statusBadgeClass(
                        run.status
                      )}`}
                    >
                      {run.status}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        {/* Bottom information strip */}
        <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
              <CheckCircle2 className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-medium text-slate-900">
                Your workspace at a glance
              </p>
              <p className="text-xs text-slate-500">
                Dashboard metrics are based on the data returned by your backend.
              </p>
            </div>
          </div>

          <Link
            href="/experiments"
            className="inline-flex items-center gap-2 text-sm font-medium text-blue-600 hover:text-blue-700"
          >
            Explore Experiments
            <ArrowRight className="h-4 w-4" />
          </Link>
        </section>
      </div>
    </DashboardLayout>
  );
}
