"use client";

import type { DPSynthesisRun, Organization, SynthesisRun } from "@/lib/types";

interface ExperimentSelectorProps {
  organizations: Organization[];
  selectedOrgId: string;
  onOrgChange: (id: string) => void;
  synthesisRuns: SynthesisRun[];
  dpRuns: DPSynthesisRun[];
  selectedRunType: "none" | "synthesis" | "dp";
  selectedRunId: string;
  onRunChange: (type: "none" | "synthesis" | "dp", id: string) => void;
}

export function ExperimentSelector({
  organizations,
  selectedOrgId,
  onOrgChange,
  synthesisRuns,
  dpRuns,
  selectedRunType,
  selectedRunId,
  onRunChange,
}: ExperimentSelectorProps) {
  const combinedValue =
    selectedRunType === "none" || !selectedRunId
      ? ""
      : `${selectedRunType}:${selectedRunId}`;

  function handleSelect(val: string) {
    if (!val) {
      onRunChange("none", "");
      return;
    }
    const [kind, id] = val.split(":");
    if (kind === "synthesis" || kind === "dp") {
      onRunChange(kind, id);
    }
  }

  return (
    <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
      <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
        Experiment Scope
      </div>
      <div>
        <label className="mb-1 block text-xs text-slate-400">Organization</label>
        <select
          value={selectedOrgId}
          onChange={(e) => onOrgChange(e.target.value)}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
        >
          <option value="">General Q&amp;A (No organization scope)</option>
          {organizations.map((org) => (
            <option key={org.id} value={org.id}>
              {org.name}
            </option>
          ))}
        </select>
      </div>

      {selectedOrgId && (
        <div>
          <label className="mb-1 block text-xs text-slate-400">
            Synthesis / DP Run
          </label>
          <select
            value={combinedValue}
            onChange={(e) => handleSelect(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          >
            <option value="">Latest organization synthesis run</option>
            {synthesisRuns.map((r) => (
              <option key={r.id} value={`synthesis:${r.id}`}>
                {r.algorithm} · {r.generated_rows ?? r.requested_rows} rows ({r.id.slice(0, 8)})
              </option>
            ))}
            {dpRuns.map((r) => (
              <option key={r.id} value={`dp:${r.id}`}>
                DP-VAE ({r.dp_status}) · ε={r.achieved_epsilon?.toFixed(2) ?? "?"} ({r.id.slice(0, 8)})
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  );
}
