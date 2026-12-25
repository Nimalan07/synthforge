"use client";

import { useCallback, useEffect, useState } from "react";
import { FlaskConical, RefreshCw, Shield } from "lucide-react";
import { DemoModeNotice } from "@/components/layout/demo-mode-notice";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api, isDemoUnsupportedError } from "@/lib/api";
import type { MLflowExperimentRun } from "@/lib/types";

function fmt(val: number | null | undefined, digits = 3): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return val.toFixed(digits);
}

export default function ExperimentsPage() {
  const [runs, setRuns] = useState<MLflowExperimentRun[]>([]);
  const [experimentName, setExperimentName] = useState("synthforge");
  const [available, setAvailable] = useState(true);
  const [demoUnavailable, setDemoUnavailable] = useState(false);
  const [loading, setLoading] = useState(true);
  const [selectedRun, setSelectedRun] = useState<MLflowExperimentRun | null>(null);

  const loadExperiments = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listMLflowExperiments(50);
      setAvailable(res.available);
      setDemoUnavailable(false);
      setExperimentName(res.experiment_name);
      setRuns(res.runs);
    } catch (err) {
      if (isDemoUnsupportedError(err)) {
        setDemoUnavailable(true);
      } else {
        setAvailable(false);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .listMLflowExperiments(50)
      .then((res) => {
        if (!active) return;
        setAvailable(res.available);
        setDemoUnavailable(false);
        setExperimentName(res.experiment_name);
        setRuns(res.runs);
      })
      .catch((err) => {
        if (!active) return;
        if (isDemoUnsupportedError(err)) {
          setDemoUnavailable(true);
        } else {
          setAvailable(false);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <DashboardLayout title="MLflow Experiments">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-white">MLflow Experiments</h1>
            <p className="mt-1 text-sm text-slate-400">
              Experiment <span className="font-mono text-slate-200">{experimentName}</span> · Read-only metadata view without exposing server credentials.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-400">
              Authenticated API View
            </span>
            <button
              onClick={loadExperiments}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        {demoUnavailable ? (
          <DemoModeNotice
            title="MLflow Experiments"
            badge="Full deployment"
            message="MLflow experiment tracking is unavailable in this public demo."
            detail="MLflow server and tracking integration are disabled in the serverless demo. Synthesis, fidelity, utility, and privacy records remain persisted in your workspace."
          />
        ) : (
          !available && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-300">
              MLflow tracking server is currently unreachable through the authenticated backend MLOps API.
            </div>
          )
        )}

        <div className="grid gap-6 lg:grid-cols-3">
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/60 lg:col-span-2">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="px-4 py-3 font-medium">Run Name</th>
                  <th className="px-4 py-3 font-medium">Algorithm</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Fidelity</th>
                  <th className="px-4 py-3 font-medium">Utility</th>
                  <th className="px-4 py-3 font-medium">MIA AUC</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {runs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                      {loading ? "Loading MLflow runs..." : "No tracked experiment runs found."}
                    </td>
                  </tr>
                ) : (
                  runs.map((run) => (
                    <tr
                      key={run.run_id}
                      onClick={() => setSelectedRun(run)}
                      className={`cursor-pointer transition-colors hover:bg-slate-800/40 ${
                        selectedRun?.run_id === run.run_id ? "bg-emerald-500/10" : ""
                      }`}
                    >
                      <td className="px-4 py-3 font-medium text-white">
                        <div className="flex items-center gap-1.5">
                          <FlaskConical className="h-3.5 w-3.5 text-emerald-400" />
                          <span>{run.run_name}</span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-300">{run.algorithm}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                            run.status === "FINISHED"
                              ? "bg-emerald-500/15 text-emerald-400"
                              : run.status === "FAILED"
                              ? "bg-rose-500/15 text-rose-400"
                              : "bg-cyan-500/15 text-cyan-400"
                          }`}
                        >
                          {run.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-slate-200">
                        {fmt(run.fidelity_metrics?.fidelity_score)}
                      </td>
                      <td className="px-4 py-3 text-slate-200">
                        {fmt(run.utility_metrics?.utility_score)}
                      </td>
                      <td className="px-4 py-3 text-slate-200">
                        {fmt(run.privacy_metrics?.mia_roc_auc)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
            <h2 className="text-sm font-semibold text-white">Run Inspector</h2>
            {!selectedRun ? (
              <p className="mt-3 text-xs text-slate-400">
                Select an MLflow run to inspect parameters, evaluation metrics, and DP accountant metadata.
              </p>
            ) : (
              <div className="mt-4 space-y-4 text-xs">
                <div>
                  <div className="text-slate-400">Run ID</div>
                  <div className="mt-0.5 break-all font-mono text-slate-200">{selectedRun.run_id}</div>
                </div>

                {selectedRun.dp_accountant && (
                  <div className="space-y-1.5 rounded-lg border border-violet-500/30 bg-violet-500/10 p-3">
                    <div className="flex items-center gap-1.5 font-semibold text-violet-300">
                      <Shield className="h-3.5 w-3.5" />
                      DP Accountant Metadata ({selectedRun.dp_accountant.dp_status ?? "experimental"})
                    </div>
                    <div className="flex justify-between text-slate-300">
                      <span>Requested ε:</span>
                      <span>{selectedRun.dp_accountant.requested_epsilon ?? "—"}</span>
                    </div>
                    <div className="flex justify-between text-emerald-300">
                      <span>Achieved ε:</span>
                      <span>{fmt(selectedRun.dp_accountant.achieved_epsilon, 4)}</span>
                    </div>
                    <div className="flex justify-between text-slate-300">
                      <span>Delta (δ):</span>
                      <span>{selectedRun.dp_accountant.delta ?? "—"}</span>
                    </div>
                    <div className="flex justify-between text-slate-300">
                      <span>Noise Multiplier:</span>
                      <span>{fmt(selectedRun.dp_accountant.noise_multiplier, 4)}</span>
                    </div>
                    <div className="flex justify-between text-slate-300">
                      <span>Max Grad Norm:</span>
                      <span>{selectedRun.dp_accountant.max_grad_norm ?? "—"}</span>
                    </div>
                    <div className="flex justify-between text-slate-300">
                      <span>Accountant:</span>
                      <span>{selectedRun.dp_accountant.accountant_type ?? "—"}</span>
                    </div>
                  </div>
                )}

                <div>
                  <div className="mb-1 text-slate-400">Parameters</div>
                  <pre className="max-h-48 overflow-auto rounded-lg bg-slate-950 p-2.5 text-[11px] text-slate-300">
                    {JSON.stringify(selectedRun.parameters, null, 2)}
                  </pre>
                </div>

                <div>
                  <div className="mb-1 text-slate-400">Privacy Metrics</div>
                  <pre className="overflow-auto rounded-lg bg-slate-950 p-2.5 text-[11px] text-cyan-300">
                    {JSON.stringify(selectedRun.privacy_metrics, null, 2)}
                  </pre>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
