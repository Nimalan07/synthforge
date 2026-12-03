"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { ShieldAlert } from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type { PrivacyEvaluationRun } from "@/lib/types";
import { statusBadgeClass } from "@/lib/utils";

function riskBadge(risk?: string): string {
  switch (risk) {
    case "high":
      return "bg-rose-500/15 text-rose-400 border-rose-500/30";
    case "moderate":
      return "bg-amber-500/15 text-amber-400 border-amber-500/30";
    case "low":
      return "bg-emerald-500/15 text-emerald-400 border-emerald-500/30";
    default:
      return "bg-slate-500/15 text-slate-300 border-slate-500/30";
  }
}

export default function PrivacyDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-slate-950 p-8 text-sm text-slate-400">
          Loading privacy risk report...
        </div>
      }
    >
      <PrivacyDetailContent />
    </Suspense>
  );
}

function PrivacyDetailContent() {
  const params = useParams<{ id: string }>();
  const [run, setRun] = useState<PrivacyEvaluationRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getPrivacyRun(params.id)
      .then((data) => {
        if (active) setRun(data);
      })
      .catch((err) => {
        if (active)
          setError(
            err instanceof Error ? err.message : "Failed to load privacy report"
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
  const mia = res?.membership_inference;
  const nn = res?.nearest_neighbor;
  const attr = res?.attribute_inference;

  return (
    <DashboardLayout
      title="Privacy Attack & Leakage Report"
      subtitle={`Privacy Run ID: ${params.id}`}
    >
      {error && (
        <div className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading privacy report...</p>
      ) : !run ? (
        <p className="text-sm text-slate-400">Privacy run not found.</p>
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

          <div className="grid gap-4 md:grid-cols-3">
            {/* MIA Card */}
            <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">
                  Membership Inference (MIA)
                </h2>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[11px] uppercase ${riskBadge(
                    mia?.risk_indicator
                  )}`}
                >
                  {mia?.risk_indicator ?? "N/A"}
                </span>
              </div>
              {mia?.applicable ? (
                <div className="space-y-1.5 text-xs text-slate-300">
                  <div>ROC-AUC: {mia.roc_auc?.toFixed(4)}</div>
                  <div>Attack Accuracy: {((mia.attack_accuracy ?? 0) * 100).toFixed(1)}%</div>
                  <div>Advantage: {((mia.attack_advantage ?? 0) * 100).toFixed(1)}%</div>
                  <div className="text-slate-400">
                    Eval Members / Non-members: {mia.sample_sizes?.eval_members} /{" "}
                    {mia.sample_sizes?.eval_nonmembers}
                  </div>
                </div>
              ) : (
                <p className="text-xs text-slate-400">{mia?.reason}</p>
              )}
            </section>

            {/* Nearest Neighbor Card */}
            <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">
                  Nearest Neighbour Risk
                </h2>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[11px] uppercase ${riskBadge(
                    nn?.risk_indicator
                  )}`}
                >
                  {nn?.risk_indicator ?? "N/A"}
                </span>
              </div>
              {nn?.applicable ? (
                <div className="space-y-1.5 text-xs text-slate-300">
                  <div>
                    Exact Matches: {nn.exact_match_count} (
                    {((nn.exact_match_rate ?? 0) * 100).toFixed(1)}%)
                  </div>
                  <div>
                    Close Matches: {nn.close_match_count} (
                    {((nn.close_match_rate ?? 0) * 100).toFixed(1)}%)
                  </div>
                  <div>Min / Median DCR: {nn.min_dcr?.toFixed(4)} / {nn.median_dcr?.toFixed(4)}</div>
                  <div className="text-slate-400">{nn.note}</div>
                </div>
              ) : (
                <p className="text-xs text-slate-400">{nn?.reason}</p>
              )}
            </section>

            {/* Attribute Inference Card */}
            <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">
                  Attribute Inference Risk
                </h2>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[11px] uppercase ${riskBadge(
                    run.risk_indicators?.attribute_inference
                  )}`}
                >
                  {run.risk_indicators?.attribute_inference ?? "N/A"}
                </span>
              </div>
              {attr?.applicable ? (
                <div className="space-y-2 text-xs text-slate-300">
                  {Object.entries(attr.attributes).map(([col, info]) => (
                    <div key={col} className="rounded border border-slate-800 bg-slate-950/60 p-2">
                      <div className="font-medium text-white">{col}</div>
                      {info.applicable ? (
                        <div className="text-slate-400">
                          {info.metric}: {info.attack_score?.toFixed(3)} (baseline{" "}
                          {info.baseline_score?.toFixed(3)}, advantage{" "}
                          {info.inference_advantage?.toFixed(3)})
                        </div>
                      ) : (
                        <div className="text-slate-500">{info.reason}</div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-400">{attr?.reason}</p>
              )}
            </section>
          </div>

          {res?.limitations && res.limitations.length > 0 && (
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-sm font-semibold text-white">
                Methodology &amp; Limitations
              </h2>
              <ul className="mt-2 list-disc pl-5 text-xs text-slate-400 space-y-1">
                {res.limitations.map((lim, i) => (
                  <li key={i}>{lim}</li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </DashboardLayout>
  );
}
