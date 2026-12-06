"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  CheckCircle2,
  Info,
  Loader2,
  ShieldAlert,
  TrendingUp,
} from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type { UtilityEvaluationRun } from "@/lib/types";
import { statusBadgeClass } from "@/lib/utils";

const STABILITY_LABELS: Record<string, { label: string; badge: string }> = {
  stable: {
    label: "Stable",
    badge: "border-emerald-200 bg-emerald-50 text-emerald-700",
  },
  moderate_variance: {
    label: "Moderate variance",
    badge: "border-amber-200 bg-amber-50 text-amber-800",
  },
  unstable: {
    label: "Unstable",
    badge: "border-rose-200 bg-rose-50 text-rose-700",
  },
  insufficient_splits: {
    label: "Insufficient splits",
    badge: "border-slate-200 bg-slate-100 text-slate-700",
  },
};

export default function UtilityDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin text-blue-600" />
          Loading utility evaluation...
        </div>
      }
    >
      <UtilityDetailContent />
    </Suspense>
  );
}

function UtilityDetailContent() {
  const params = useParams<{ id: string }>();
  const [run, setRun] = useState<UtilityEvaluationRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getUtilityRun(params.id)
      .then((data) => {
        if (active) setRun(data);
      })
      .catch((err) => {
        if (active)
          setError(
            err instanceof Error ? err.message : "Failed to load utility report"
          );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [params.id]);

  const res = run?.results;
  const rep = res?.repeated_evaluation;
  const isRegression = (res?.task_type ?? run?.task_type) === "regression";

  // Keep only scalar metrics for the TRTR vs TSTR table (exclude nested objects like per_class_f1)
  const scalarMetricKeys = res
    ? Object.keys(res.trtr).filter(
        (k) => res.trtr[k] === null || typeof res.trtr[k] === "number"
      )
    : [];

  const stabilityInfo = rep
    ? STABILITY_LABELS[rep.stability_label] ?? {
        label: rep.stability_label,
        badge: "border-slate-200 bg-slate-100 text-slate-700",
      }
    : null;

  return (
    <DashboardLayout
      title="Downstream ML Utility Report (TSTR vs TRTR)"
      subtitle={`Utility Run ID: ${params.id}`}
    >
      <div className="space-y-6">
        <div>
          <Link
            href="/synthesis"
            className="inline-flex items-center gap-2 text-sm font-medium text-slate-500 transition-colors hover:text-blue-600"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Synthetic Data Studio
          </Link>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
          >
            {error}
          </div>
        )}

        {loading ? (
          <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center">
            <Loader2 className="mx-auto h-6 w-6 animate-spin text-blue-600" />
            <p className="mt-3 text-sm text-slate-500">
              Loading utility report...
            </p>
          </div>
        ) : !run ? (
          <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
            Utility run not found.
          </div>
        ) : (
          <>
            {/* Privacy notice & status */}
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
              <div className="flex items-center gap-2.5">
                <ShieldAlert className="h-4 w-4 shrink-0 text-amber-700" />
                <span>{run.privacy_notice}</span>
              </div>
              <span
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${statusBadgeClass(
                  run.status
                )}`}
              >
                {run.status}
              </span>
            </div>

            {/* Reliability warning */}
            {res?.reliability_warning && (
              <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                <div>
                  <p className="font-semibold">Reliability &amp; Sample-Size Notice</p>
                  <p className="mt-1 leading-5">{res.reliability_warning}</p>
                </div>
              </div>
            )}

            {/* Top KPI cards */}
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-5 shadow-sm">
                <div className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
                  {rep ? "Mean Utility Score" : "Utility Score"}
                </div>
                <div className="mt-2 text-3xl font-bold text-slate-900">
                  {run.utility_score !== null ? `${run.utility_score} / 100` : "—"}
                </div>
                {rep && (
                  <p className="mt-2 text-xs text-slate-600">
                    {rep.utility_score_stats.std !== null
                      ? `± ${rep.utility_score_stats.std} pts (sample std)`
                      : "Standard deviation unavailable (1 split)"}
                  </p>
                )}
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  TSTR / TRTR Ratio
                </div>
                <div className="mt-2 text-2xl font-bold text-slate-900">
                  {run.tstr_to_trtr_ratio !== null
                    ? `${(run.tstr_to_trtr_ratio * 100).toFixed(1)}%`
                    : "—"}
                </div>
                <p className="mt-2 text-xs text-slate-500">
                  Primary metric:{" "}
                  <span className="font-medium text-slate-700">
                    {res?.primary_metric ?? "—"}
                  </span>
                </p>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Target &amp; Task
                </div>
                <div className="mt-2 text-lg font-semibold text-slate-900">
                  {run.target_column} ({run.task_type})
                </div>
                {res?.evaluation_confidence && (
                  <p className="mt-2 text-xs text-slate-500">
                    Sample indicator:{" "}
                    <span className="font-medium text-slate-700">
                      {res.evaluation_confidence}
                    </span>
                  </p>
                )}
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Model Family
                </div>
                <div className="mt-2 text-lg font-semibold text-slate-900">
                  {run.model_family}
                </div>
                {res && (
                  <p className="mt-2 text-xs text-slate-500">
                    Real test set: {res.real_test_rows} rows
                  </p>
                )}
              </div>
            </div>

            {/* Repeated Evaluation Section (v3) */}
            {rep && (
              <div className="space-y-6">
                <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h2 className="text-base font-semibold text-slate-900">
                        Repeated Holdout Evaluation Summary
                      </h2>
                      <p className="mt-1 text-xs text-slate-500">
                        Measures sensitivity to real-data partitioning across{" "}
                        {rep.n_splits_requested} requested split
                        {rep.n_splits_requested !== 1 ? "s" : ""}.
                      </p>
                    </div>
                    {stabilityInfo && (
                      <span
                        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${stabilityInfo.badge}`}
                      >
                        <TrendingUp className="h-3.5 w-3.5" />
                        Stability: {stabilityInfo.label} (heuristic)
                      </span>
                    )}
                  </div>

                  <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                      <p className="text-xs font-medium text-slate-500">
                        Successful / Failed Splits
                      </p>
                      <p className="mt-2 text-xl font-semibold text-slate-900">
                        {rep.n_splits_succeeded} / {rep.n_splits_requested}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {rep.n_splits_failed} failed
                      </p>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                      <p className="text-xs font-medium text-slate-500">
                        Score Range (Min / Max / IQR)
                      </p>
                      <p className="mt-2 text-xl font-semibold text-slate-900">
                        {rep.utility_score_stats.min} – {rep.utility_score_stats.max}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        IQR: {rep.utility_score_stats.iqr} pts
                      </p>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                      <p className="text-xs font-medium text-slate-500">
                        Win Rate (TSTR ≥ TRTR)
                      </p>
                      <p className="mt-2 text-xl font-semibold text-slate-900">
                        {rep.win_rate}%
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {isRegression
                          ? "Splits with TSTR MAE ≤ TRTR MAE"
                          : "Splits with TSTR macro-F1 ≥ TRTR macro-F1"}
                      </p>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                      <p className="text-xs font-medium text-slate-500">
                        Near-Parity Rate (Ratio ≥ 0.9)
                      </p>
                      <p className="mt-2 text-xl font-semibold text-slate-900">
                        {rep.near_parity_rate}%
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        Splits achieving ≥ 90% baseline utility
                      </p>
                    </div>
                  </div>

                  {/* Paired Differences */}
                  <div className="mt-5 grid gap-4 md:grid-cols-2">
                    <div className="rounded-xl border border-blue-100 bg-blue-50/50 p-4">
                      <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">
                        Paired Difference ({isRegression ? "TRTR MAE − TSTR MAE" : "TSTR macro-F1 − TRTR macro-F1"})
                      </p>
                      <div className="mt-2 flex items-baseline gap-3">
                        <span className="text-2xl font-bold text-slate-900">
                          {rep.paired_diff_stats.mean >= 0 ? "+" : ""}
                          {rep.paired_diff_stats.mean.toFixed(4)}
                        </span>
                        <span className="text-xs text-slate-600">
                          {rep.paired_diff_stats.std !== null
                            ? `± ${rep.paired_diff_stats.std.toFixed(4)} (sample std)`
                            : "std unavailable (1 split)"}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        Positive values indicate TSTR outperformed TRTR ({rep.paired_diff_stats.definition}).
                      </p>
                    </div>

                    {isRegression && rep.r2_diff_stats && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                        <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                          Separate R² Difference (TSTR R² − TRTR R²)
                        </p>
                        <div className="mt-2 flex items-baseline gap-3">
                          <span className="text-2xl font-bold text-slate-900">
                            {rep.r2_diff_stats.mean >= 0 ? "+" : ""}
                            {rep.r2_diff_stats.mean.toFixed(4)}
                          </span>
                          <span className="text-xs text-slate-600">
                            {rep.r2_diff_stats.std !== null
                              ? `± ${rep.r2_diff_stats.std.toFixed(4)} (sample std)`
                              : "std unavailable (1 split)"}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-slate-500">
                          Reported separately from MAE ratio and paired MAE difference.
                        </p>
                      </div>
                    )}
                  </div>

                  {/* Missing synthetic classes across splits */}
                  {rep.missing_synthetic_classes_union &&
                    rep.missing_synthetic_classes_union.length > 0 && (
                      <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-800">
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                        <div>
                          <span className="font-semibold">
                            Missing synthetic classes ({rep.splits_with_missing_classes ?? 0}{" "}
                            split{rep.splits_with_missing_classes === 1 ? "" : "s"} affected):
                          </span>{" "}
                          {rep.missing_synthetic_classes_union.join(", ")}. Missing classes receive
                          0.0 F1 in TSTR evaluation.
                        </div>
                      </div>
                    )}

                  {rep.stability_methodology && (
                    <p className="mt-4 text-[11px] text-slate-500">
                      {rep.stability_methodology}
                    </p>
                  )}
                </section>

                {/* Per-split results table */}
                <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
                  <div className="flex items-center justify-between gap-3">
                    <h2 className="text-base font-semibold text-slate-900">
                      Per-Split Evaluation Results
                    </h2>
                    <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600">
                      {rep.per_split_runs.length} split{rep.per_split_runs.length !== 1 ? "s" : ""}
                    </span>
                  </div>

                  <div className="mt-4 overflow-x-auto">
                    <table className="w-full min-w-[680px] text-left text-xs">
                      <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 uppercase">
                        <tr>
                          <th className="px-4 py-3">Seed</th>
                          <th className="px-4 py-3">
                            TRTR ({isRegression ? "MAE" : "Macro-F1"})
                          </th>
                          <th className="px-4 py-3">
                            TSTR ({isRegression ? "MAE" : "Macro-F1"})
                          </th>
                          <th className="px-4 py-3">Paired Diff</th>
                          <th className="px-4 py-3">Ratio</th>
                          <th className="px-4 py-3">Utility Score</th>
                          <th className="px-4 py-3">Test Rows</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {rep.per_split_runs.map((split) => (
                          <tr key={split.seed} className="hover:bg-slate-50">
                            <td className="px-4 py-2.5 font-semibold text-slate-900">
                              {split.seed}
                            </td>
                            <td className="px-4 py-2.5 tabular-nums text-emerald-700">
                              {split.trtr_primary.toFixed(4)}
                            </td>
                            <td className="px-4 py-2.5 tabular-nums text-blue-700">
                              {split.tstr_primary.toFixed(4)}
                            </td>
                            <td
                              className={`px-4 py-2.5 tabular-nums font-medium ${
                                split.paired_diff >= 0 ? "text-emerald-700" : "text-rose-700"
                              }`}
                            >
                              {split.paired_diff >= 0 ? "+" : ""}
                              {split.paired_diff.toFixed(4)}
                            </td>
                            <td className="px-4 py-2.5 tabular-nums text-slate-700">
                              {split.tstr_to_trtr_ratio.toFixed(4)}
                            </td>
                            <td className="px-4 py-2.5 tabular-nums font-semibold text-slate-900">
                              {split.utility_score.toFixed(2)} / 100
                            </td>
                            <td className="px-4 py-2.5 tabular-nums text-slate-500">
                              {split.real_test_rows}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {rep.failed_splits.length > 0 && (
                    <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 p-4">
                      <p className="text-xs font-semibold text-rose-900">
                        Failed Splits ({rep.failed_splits.length})
                      </p>
                      <ul className="mt-2 space-y-1 text-xs text-rose-800">
                        {rep.failed_splits.map((f) => (
                          <li key={f.seed}>
                            <span className="font-semibold">Seed {f.seed}:</span> {f.error}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </section>

                {/* Statistical limitations */}
                {rep.statistical_limitations.length > 0 && (
                  <section className="rounded-2xl border border-slate-200 bg-slate-50 p-5">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <Info className="h-4 w-4 text-blue-600" />
                      Statistical Assumptions &amp; Limitations
                    </div>
                    <ul className="mt-3 list-disc space-y-1.5 pl-5 text-xs leading-5 text-slate-600">
                      {rep.statistical_limitations.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  </section>
                )}
              </div>
            )}

            {/* Existing v2 / Mean TRTR vs TSTR Metrics Table */}
            {res && (
              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
                <div className="flex items-center gap-2">
                  <BarChart3 className="h-4 w-4 text-blue-600" />
                  <h2 className="text-base font-semibold text-slate-900">
                    {rep ? "Mean TRTR vs TSTR Metrics Across Splits" : "TRTR (Baseline) vs. TSTR (Synthetic)"}{" "}
                    on Held-Out Real Test Set ({res.real_test_rows} rows)
                  </h2>
                </div>

                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 uppercase">
                      <tr>
                        <th className="px-4 py-3">Metric</th>
                        <th className="px-4 py-3">TRTR (Train Real)</th>
                        <th className="px-4 py-3">TSTR (Train Synthetic)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {scalarMetricKeys.map((k) => (
                        <tr key={k} className="hover:bg-slate-50">
                          <td className="px-4 py-2.5 font-semibold uppercase text-slate-800">
                            {k}
                          </td>
                          <td className="px-4 py-2.5 tabular-nums font-medium text-emerald-700">
                            {res.trtr[k] !== null && res.trtr[k] !== undefined
                              ? Number(res.trtr[k]).toFixed(4)
                              : "N/A"}
                          </td>
                          <td className="px-4 py-2.5 tabular-nums font-medium text-blue-700">
                            {res.tstr[k] !== null && res.tstr[k] !== undefined
                              ? Number(res.tstr[k]).toFixed(4)
                              : "N/A"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {res.real_test_class_distribution && (
                  <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4 text-xs text-slate-600">
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    <span className="font-medium text-slate-700">
                      Held-out test class distribution:
                    </span>
                    {Object.entries(res.real_test_class_distribution).map(([cls, count]) => (
                      <span
                        key={cls}
                        className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                      >
                        {cls}: {count}
                      </span>
                    ))}
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
