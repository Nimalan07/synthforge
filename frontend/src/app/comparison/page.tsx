"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Award, ShieldAlert } from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { useDatasets } from "@/hooks/use-datasets";
import { api } from "@/lib/api";
import type {
  ComparisonResponse,
  DatasetVersion,
  ExperimentComparisonItem,
} from "@/lib/types";

const PRIVACY_AXES = [
  { value: "mia_roc_auc", label: "MIA ROC-AUC (lower = lower risk)" },
  { value: "nn_close_match_rate", label: "NN Close-Match Rate (lower = lower risk)" },
  { value: "nn_exact_match_rate", label: "NN Exact-Match Rate (lower = lower risk)" },
  { value: "attr_max_advantage", label: "Max Attribute Inference Advantage" },
];

function algoColor(algorithm: string): string {
  switch (algorithm) {
    case "gaussian_copula":
      return "#34d399";
    case "ctgan":
      return "#22d3ee";
    case "tvae":
      return "#a78bfa";
    default:
      return "#94a3b8";
  }
}

export default function ComparisonPage() {
  const { datasets } = useDatasets();
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const activeDatasetId = selectedDatasetId || datasets[0]?.id || "";
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<number>(1);
  const [privacyAxis, setPrivacyAxis] = useState("mia_roc_auc");
  const [algorithmFilter, setAlgorithmFilter] = useState("");

  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [hovered, setHovered] = useState<ExperimentComparisonItem | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeDatasetId) return;
    let active = true;
    api
      .listDatasetVersions(activeDatasetId)
      .then((vers) => {
        if (!active) return;
        setVersions(vers);
        if (vers.length > 0) setSelectedVersion(vers[0].version_number);
      })
      .catch(() => {
        if (active) setVersions([]);
      });
    return () => {
      active = false;
    };
  }, [activeDatasetId]);

  useEffect(() => {
    if (!activeDatasetId || !selectedVersion) return;
    let active = true;
    void Promise.resolve()
      .then(() => {
        if (!active) return null;
        setLoading(true);
        setError(null);
        return api.compareExperiments(activeDatasetId, selectedVersion, {
          privacy_axis: privacyAxis,
          algorithm: algorithmFilter || undefined,
        });
      })
      .then((res) => {
        if (active && res) {
          setComparison(res);
          setHovered(null);
        }
      })
      .catch((err) => {
        if (active)
          setError(err instanceof Error ? err.message : "Comparison failed");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeDatasetId, selectedVersion, privacyAxis, algorithmFilter]);

  const plotPoints = useMemo(() => {
    if (!comparison) return [];
    return comparison.items.filter(
      (i) => i.is_complete_for_tradeoff && i.selected_privacy_risk !== null && i.utility?.utility_score !== null
    );
  }, [comparison]);

  const frontierPoints = useMemo(() => {
    return plotPoints
      .filter((p) => p.is_pareto_optimal)
      .sort((a, b) => (a.selected_privacy_risk ?? 0) - (b.selected_privacy_risk ?? 0));
  }, [plotPoints]);

  // SVG coordinate helpers
  const W = 640;
  const H = 300;
  const PAD = 44;
  const mapX = (risk: number) => {
    const clamped = Math.max(0, Math.min(1, risk));
    return PAD + clamped * (W - 2 * PAD);
  };
  const mapY = (util: number) => {
    const clamped = Math.max(0, Math.min(100, util));
    return H - PAD - (clamped / 100) * (H - 2 * PAD);
  };

  return (
    <DashboardLayout
      title="Privacy–Utility Trade-off Lab"
      subtitle="Compare Gaussian Copula, CTGAN, and TVAE on the exact same dataset version"
    >
      {/* Controls */}
      <div className="mb-6 grid gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label className="block text-xs text-slate-400">Dataset</label>
          <select
            value={activeDatasetId}
            onChange={(e) => setSelectedDatasetId(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
          >
            {datasets.map((ds) => (
              <option key={ds.id} value={ds.id}>
                {ds.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs text-slate-400">Version</label>
          <select
            value={selectedVersion}
            onChange={(e) => setSelectedVersion(Number(e.target.value))}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
          >
            {versions.map((v) => (
              <option key={v.id} value={v.version_number}>
                v{v.version_number} ({v.row_count} rows)
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs text-slate-400">Privacy Risk Axis</label>
          <select
            value={privacyAxis}
            onChange={(e) => setPrivacyAxis(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
          >
            {PRIVACY_AXES.map((a) => (
              <option key={a.value} value={a.value}>
                {a.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs text-slate-400">Algorithm Filter</label>
          <select
            value={algorithmFilter}
            onChange={(e) => setAlgorithmFilter(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
          >
            <option value="">All Algorithms</option>
            <option value="gaussian_copula">Gaussian Copula</option>
            <option value="ctgan">CTGAN</option>
            <option value="tvae">TVAE</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {comparison && (
        <div className="space-y-6">
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3.5 text-xs text-amber-200 flex items-center gap-2.5">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{comparison.privacy_notice}</span>
          </div>

          {comparison.warnings.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5 text-xs text-amber-300 flex items-start gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <div className="space-y-0.5">
                {comparison.warnings.map((w, i) => (
                  <div key={i}>{w}</div>
                ))}
              </div>
            </div>
          )}

          {/* Scatter Plot + Hover Details */}
          <div className="grid gap-6 lg:grid-cols-3">
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 lg:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <h2 className="text-sm font-semibold text-white">
                  Privacy–Utility Trade-off Scatter Plot
                </h2>
                <div className="flex gap-3 text-[11px] text-slate-300">
                  <span className="flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" /> Gaussian Copula
                  </span>
                  <span className="flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-full bg-cyan-400" /> CTGAN
                  </span>
                  <span className="flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-full bg-violet-400" /> TVAE
                  </span>
                </div>
              </div>

              {loading ? (
                <p className="py-12 text-center text-sm text-slate-400">
                  Loading comparison...
                </p>
              ) : plotPoints.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-800 p-10 text-center text-sm text-slate-400">
                  No runs have both ML utility and {privacyAxis} evaluations for this version yet.
                </div>
              ) : (
                <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto">
                  {/* Grid lines */}
                  {[0, 25, 50, 75, 100].map((u) => (
                    <g key={u}>
                      <line
                        x1={PAD}
                        y1={mapY(u)}
                        x2={W - PAD}
                        y2={mapY(u)}
                        stroke="#1e293b"
                        strokeDasharray="3 3"
                      />
                      <text
                        x={PAD - 8}
                        y={mapY(u) + 3}
                        textAnchor="end"
                        fill="#64748b"
                        fontSize="10"
                      >
                        {u}
                      </text>
                    </g>
                  ))}
                  {[0, 0.25, 0.5, 0.75, 1.0].map((r) => (
                    <text
                      key={r}
                      x={mapX(r)}
                      y={H - PAD + 16}
                      textAnchor="middle"
                      fill="#64748b"
                      fontSize="10"
                    >
                      {r.toFixed(2)}
                    </text>
                  ))}
                  {/* Axis labels */}
                  <text
                    x={W / 2}
                    y={H - 6}
                    textAnchor="middle"
                    fill="#94a3b8"
                    fontSize="11"
                  >
                    {comparison.privacy_axis_label}
                  </text>
                  <text
                    x={14}
                    y={H / 2}
                    textAnchor="middle"
                    fill="#94a3b8"
                    fontSize="11"
                    transform={`rotate(-90 14 ${H / 2})`}
                  >
                    ML Utility Score (0–100)
                  </text>

                  {/* Pareto Frontier Line */}
                  {frontierPoints.length > 1 && (
                    <polyline
                      fill="none"
                      stroke="#fbbf24"
                      strokeWidth="2"
                      strokeDasharray="5 3"
                      points={frontierPoints
                        .map(
                          (p) =>
                            `${mapX(p.selected_privacy_risk ?? 0)},${mapY(
                              p.utility?.utility_score ?? 0
                            )}`
                        )
                        .join(" ")}
                    />
                  )}

                  {/* Experiment Points */}
                  {plotPoints.map((pt) => {
                    const cx = mapX(pt.selected_privacy_risk ?? 0);
                    const cy = mapY(pt.utility?.utility_score ?? 0);
                    const color = algoColor(pt.algorithm);
                    return (
                      <g
                        key={pt.synthesis_run_id}
                        className="cursor-pointer"
                        onMouseEnter={() => setHovered(pt)}
                        onClick={() => setHovered(pt)}
                      >
                        {pt.is_pareto_optimal && (
                          <circle
                            cx={cx}
                            cy={cy}
                            r={10}
                            fill="none"
                            stroke="#fbbf24"
                            strokeWidth="1.5"
                          />
                        )}
                        <circle cx={cx} cy={cy} r={6} fill={color} />
                      </g>
                    );
                  })}
                </svg>
              )}
            </section>

            {/* Selected / Hovered Experiment Inspector */}
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-sm font-semibold text-white">
                Experiment Inspector
              </h2>
              {!hovered ? (
                <p className="mt-4 text-xs text-slate-400">
                  Hover or click a point on the scatter plot to inspect its fidelity, utility, and privacy metrics.
                </p>
              ) : (
                <div className="mt-4 space-y-2.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">
                      {hovered.algorithm}
                    </span>
                    {hovered.is_pareto_optimal && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-300">
                        <Award className="h-3 w-3" /> Pareto Optimal
                      </span>
                    )}
                  </div>
                  <div className="text-slate-400">
                    Run: {hovered.synthesis_run_id.slice(0, 8)}...
                  </div>
                  <div className="text-slate-300">
                    Fidelity:{" "}
                    {hovered.fidelity?.overall_score !== null &&
                    hovered.fidelity?.overall_score !== undefined
                      ? `${hovered.fidelity.overall_score} / 100`
                      : "N/A"}
                  </div>
                  <div className="text-slate-300">
                    ML Utility:{" "}
                    {hovered.utility?.utility_score !== null &&
                    hovered.utility?.utility_score !== undefined
                      ? `${hovered.utility.utility_score} / 100`
                      : "N/A"}
                  </div>
                  <div className="text-slate-300">
                    {privacyAxis}:{" "}
                    {hovered.selected_privacy_risk !== null
                      ? hovered.selected_privacy_risk.toFixed(4)
                      : "N/A"}
                  </div>
                </div>
              )}
            </section>
          </div>

          {/* Comparison Table */}
          <section className="rounded-xl border border-slate-800 bg-slate-900/60 overflow-hidden">
            <div className="border-b border-slate-800 px-5 py-3.5">
              <h2 className="text-sm font-semibold text-white">
                Unified Experiment Comparison ({comparison.total_runs} runs)
              </h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 bg-slate-950/60 text-slate-400 uppercase">
                  <tr>
                    <th className="px-4 py-3">Algorithm</th>
                    <th className="px-4 py-3">Rows</th>
                    <th className="px-4 py-3">Fidelity</th>
                    <th className="px-4 py-3">ML Utility</th>
                    <th className="px-4 py-3">MIA AUC</th>
                    <th className="px-4 py-3">NN Close</th>
                    <th className="px-4 py-3">Frontier</th>
                    <th className="px-4 py-3">Reports</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {comparison.items.map((item) => (
                    <tr key={item.synthesis_run_id} className="hover:bg-slate-800/30">
                      <td className="px-4 py-3 font-medium text-white">
                        {item.algorithm}
                      </td>
                      <td className="px-4 py-3 text-slate-300">
                        {item.generated_rows ?? item.requested_rows}
                      </td>
                      <td className="px-4 py-3 text-slate-200">
                        {item.fidelity?.overall_score ?? "—"}
                      </td>
                      <td className="px-4 py-3 text-cyan-300">
                        {item.utility?.utility_score ?? "—"}
                      </td>
                      <td className="px-4 py-3 text-slate-300">
                        {item.privacy?.mia_roc_auc?.toFixed(3) ?? "—"}
                      </td>
                      <td className="px-4 py-3 text-slate-300">
                        {item.privacy?.nn_close_match_rate !== null &&
                        item.privacy?.nn_close_match_rate !== undefined
                          ? `${(item.privacy.nn_close_match_rate * 100).toFixed(1)}%`
                          : "—"}
                      </td>
                      <td className="px-4 py-3">
                        {!item.is_complete_for_tradeoff ? (
                          <span className="text-slate-500">Incomplete</span>
                        ) : item.is_pareto_optimal ? (
                          <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-300">
                            Pareto Optimal
                          </span>
                        ) : (
                          <span className="text-slate-400">Dominated</span>
                        )}
                      </td>
                      <td className="px-4 py-3 space-x-2">
                        {item.fidelity && (
                          <Link
                            href={`/evaluations/${item.fidelity.evaluation_id}`}
                            className="text-violet-400 hover:underline"
                          >
                            Fidelity
                          </Link>
                        )}
                        {item.utility && (
                          <Link
                            href={`/utility/${item.utility.utility_id}`}
                            className="text-cyan-400 hover:underline"
                          >
                            Utility
                          </Link>
                        )}
                        {item.privacy && (
                          <Link
                            href={`/privacy/${item.privacy.privacy_id}`}
                            className="text-amber-400 hover:underline"
                          >
                            Privacy
                          </Link>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </DashboardLayout>
  );
}
