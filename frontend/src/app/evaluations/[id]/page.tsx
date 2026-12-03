"use client";

import { Suspense } from "react";
import { useParams } from "next/navigation";
import { AlertTriangle, ShieldAlert } from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { useEvaluation } from "@/hooks/use-evaluation";
import { formatPercent, statusBadgeClass } from "@/lib/utils";

export default function EvaluationDetailPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-950 p-8 text-sm text-slate-400">Loading evaluation report...</div>}>
      <EvaluationDetailContent />
    </Suspense>
  );
}

function EvaluationDetailContent() {
  const params = useParams<{ id: string }>();
  const { evaluation, loading, error } = useEvaluation(params.id);

  const metrics = evaluation?.metrics;
  const details = evaluation?.results?.details;
  const warnings = evaluation?.results?.warnings ?? [];

  return (
    <DashboardLayout
      title="Statistical Fidelity Report"
      subtitle={`Evaluation ID: ${params.id}`}
    >
      {error && (
        <div className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading evaluation report...</p>
      ) : !evaluation ? (
        <p className="text-sm text-slate-400">Evaluation not found.</p>
      ) : (
        <div className="space-y-6">
          {/* Top disclaimer & status */}
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-200">
            <div className="flex items-center gap-2.5">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span>{evaluation.privacy_notice}</span>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                evaluation.status
              )}`}
            >
              {evaluation.status}
            </span>
          </div>

          {/* Score cards */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-5">
              <div className="text-xs font-medium uppercase text-emerald-300">
                Overall Fidelity
              </div>
              <div className="mt-2 text-3xl font-bold text-white">
                {evaluation.overall_score !== null
                  ? `${evaluation.overall_score} / 100`
                  : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="text-xs uppercase text-slate-400">Numerical</div>
              <div className="mt-2 text-2xl font-semibold text-white">
                {formatPercent(metrics?.numerical_similarity)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="text-xs uppercase text-slate-400">Categorical</div>
              <div className="mt-2 text-2xl font-semibold text-white">
                {formatPercent(metrics?.categorical_similarity)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="text-xs uppercase text-slate-400">Correlation</div>
              <div className="mt-2 text-2xl font-semibold text-white">
                {formatPercent(metrics?.correlation_similarity)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="text-xs uppercase text-slate-400">Missingness</div>
              <div className="mt-2 text-2xl font-semibold text-white">
                {formatPercent(metrics?.missingness_similarity)}
              </div>
            </div>
          </div>

          {warnings.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs text-amber-300">
              <div className="flex items-center gap-2 font-semibold">
                <AlertTriangle className="h-4 w-4" /> Schema &amp; Sample Warnings
              </div>
              <ul className="mt-2 list-disc pl-5 space-y-1">
                {warnings.map((w, idx) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Original vs Synthetic Numerical Comparison */}
          {details?.numerical?.applicable && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-sm font-semibold text-white">
                Numerical Distribution Comparison (Original vs. Synthetic)
              </h2>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400 uppercase">
                    <tr>
                      <th className="py-2 pr-4">Column</th>
                      <th className="py-2 pr-4">Real Mean</th>
                      <th className="py-2 pr-4">Synthetic Mean</th>
                      <th className="py-2 pr-4">KS Stat</th>
                      <th className="py-2 pr-4">Wasserstein</th>
                      <th className="py-2 pr-4">Column Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {Object.entries(details.numerical.columns).map(([col, c]) => (
                      <tr key={col}>
                        <td className="py-2.5 pr-4 font-medium text-white">
                          {col}
                        </td>
                        <td className="py-2.5 pr-4 text-slate-300">
                          {c.real_mean.toFixed(2)}
                        </td>
                        <td className="py-2.5 pr-4 text-cyan-300">
                          {c.synthetic_mean.toFixed(2)}
                        </td>
                        <td className="py-2.5 pr-4 text-slate-300">
                          {c.ks_statistic.toFixed(4)}
                        </td>
                        <td className="py-2.5 pr-4 text-slate-300">
                          {c.wasserstein_distance.toFixed(2)}
                        </td>
                        <td className="py-2.5 pr-4 font-semibold text-emerald-400">
                          {(c.score * 100).toFixed(1)}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* Original vs Synthetic Categorical Distribution Bars */}
          {details?.categorical?.applicable && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-sm font-semibold text-white">
                Categorical Distribution Comparison (Original vs. Synthetic)
              </h2>
              <div className="mt-4 grid gap-5 md:grid-cols-2">
                {Object.entries(details.categorical.columns).map(([col, c]) => {
                  const categories = Array.from(
                    new Set([
                      ...Object.keys(c.real_frequencies),
                      ...Object.keys(c.synthetic_frequencies),
                    ])
                  ).slice(0, 8);
                  return (
                    <div
                      key={col}
                      className="rounded-lg border border-slate-800 bg-slate-950/60 p-4"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-medium text-white">
                          {col}
                        </span>
                        <span className="text-xs text-emerald-400">
                          TVD Similarity: {(c.tvd_similarity * 100).toFixed(1)}%
                        </span>
                      </div>
                      <div className="mt-3 space-y-2.5">
                        {categories.map((cat) => {
                          const rPct = (c.real_frequencies[cat] ?? 0) * 100;
                          const sPct = (c.synthetic_frequencies[cat] ?? 0) * 100;
                          return (
                            <div key={cat} className="space-y-1 text-[11px]">
                              <div className="flex justify-between text-slate-300">
                                <span>{cat}</span>
                                <span>
                                  Real {rPct.toFixed(1)}% · Syn {sPct.toFixed(1)}%
                                </span>
                              </div>
                              <div className="space-y-1">
                                <div className="h-1.5 w-full rounded bg-slate-800">
                                  <div
                                    className="h-1.5 rounded bg-emerald-400"
                                    style={{ width: `${Math.min(100, rPct)}%` }}
                                  />
                                </div>
                                <div className="h-1.5 w-full rounded bg-slate-800">
                                  <div
                                    className="h-1.5 rounded bg-cyan-400"
                                    style={{ width: `${Math.min(100, sPct)}%` }}
                                  />
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                      <div className="mt-3 flex gap-4 text-[10px] text-slate-400">
                        <span className="flex items-center gap-1">
                          <span className="inline-block h-2 w-2 rounded bg-emerald-400" />
                          Original
                        </span>
                        <span className="flex items-center gap-1">
                          <span className="inline-block h-2 w-2 rounded bg-cyan-400" />
                          Synthetic
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}
        </div>
      )}
    </DashboardLayout>
  );
}
