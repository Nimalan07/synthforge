"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { ShieldAlert } from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type { UtilityEvaluationRun } from "@/lib/types";
import { statusBadgeClass } from "@/lib/utils";

export default function UtilityDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-slate-950 p-8 text-sm text-slate-400">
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
          setError(err instanceof Error ? err.message : "Failed to load utility report");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [params.id]);

  const res = run?.results;
  const metricKeys = res ? Object.keys(res.trtr) : [];

  return (
    <DashboardLayout
      title="Downstream ML Utility Report (TSTR vs TRTR)"
      subtitle={`Utility Run ID: ${params.id}`}
    >
      {error && (
        <div className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading utility report...</p>
      ) : !run ? (
        <p className="text-sm text-slate-400">Utility run not found.</p>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-200">
            <div className="flex items-center gap-2.5">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span>{run.privacy_notice}</span>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                run.status
              )}`}
            >
              {run.status}
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-5">
              <div className="text-xs font-medium uppercase text-emerald-300">
                Utility Score
              </div>
              <div className="mt-2 text-3xl font-bold text-white">
                {run.utility_score !== null ? `${run.utility_score} / 100` : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="text-xs uppercase text-slate-400">
                TSTR / TRTR Ratio
              </div>
              <div className="mt-2 text-2xl font-semibold text-white">
                {run.tstr_to_trtr_ratio !== null
                  ? `${(run.tstr_to_trtr_ratio * 100).toFixed(1)}%`
                  : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="text-xs uppercase text-slate-400">
                Target &amp; Task
              </div>
              <div className="mt-2 text-lg font-semibold text-white">
                {run.target_column} ({run.task_type})
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="text-xs uppercase text-slate-400">
                Model Family
              </div>
              <div className="mt-2 text-lg font-semibold text-white">
                {run.model_family}
              </div>
            </div>
          </div>

          {res && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-sm font-semibold text-white">
                TRTR (Baseline) vs. TSTR (Synthetic) on Held-Out Real Test Set (
                {res.real_test_rows} rows)
              </h2>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400 uppercase">
                    <tr>
                      <th className="py-2 pr-4">Metric</th>
                      <th className="py-2 pr-4">TRTR (Train Real)</th>
                      <th className="py-2 pr-4">TSTR (Train Synthetic)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {metricKeys.map((k) => (
                      <tr key={k}>
                        <td className="py-2.5 pr-4 font-medium uppercase text-white">
                          {k}
                        </td>
                        <td className="py-2.5 pr-4 text-emerald-300">
                          {res.trtr[k] !== null && res.trtr[k] !== undefined
                            ? Number(res.trtr[k]).toFixed(4)
                            : "N/A"}
                        </td>
                        <td className="py-2.5 pr-4 text-cyan-300">
                          {res.tstr[k] !== null && res.tstr[k] !== undefined
                            ? Number(res.tstr[k]).toFixed(4)
                            : "N/A"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </div>
      )}
    </DashboardLayout>
  );
}
