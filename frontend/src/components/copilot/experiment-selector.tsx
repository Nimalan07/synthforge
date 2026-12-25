"use client";

import { Building2, FlaskConical, Info } from "lucide-react";

export interface SelectorOrganization {
  id: string;
  name: string;
}

export interface SelectorSynthesisRun {
  id: string;
  method?: string;
  status?: string;
  created_at?: string;
}

export interface SelectorDpRun {
  id: string;
  epsilon?: number;
  status?: string;
  created_at?: string;
}

interface ExperimentSelectorProps {
  organizations: SelectorOrganization[];
  selectedOrgId: string;
  onOrgChange: (orgId: string) => void;
  synthesisRuns: SelectorSynthesisRun[];
  dpRuns: SelectorDpRun[];
  selectedRunType: "none" | "synthesis" | "dp";
  selectedRunId: string;
  onRunChange: (runType: "none" | "synthesis" | "dp", runId: string) => void;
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
  const selectValue =
    selectedRunType !== "none" && selectedRunId
      ? `${selectedRunType}:${selectedRunId}`
      : "none";

  const hasAnyRuns = synthesisRuns.length > 0 || dpRuns.length > 0;

  const handleRunSelect = (val: string) => {
    if (val === "none") {
      onRunChange("none", "");
      return;
    }
    const [type, id] = val.split(":");
    if ((type === "synthesis" || type === "dp") && id) {
      onRunChange(type, id);
    }
  };

  return (
    <div className="rounded-2xl border border-[#E2E8F0] bg-white px-4 py-3.5 shadow-sm">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#F8FAFC] text-[#087F6B] border border-[#E2E8F0]">
              <Building2 className="h-4 w-4" />
            </span>
            <div className="min-w-[180px]">
              <label
                htmlFor="copilot-org-select"
                className="block text-[11px] font-medium uppercase tracking-wider text-[#64748B]"
              >
                Selected organization
              </label>
              <select
                id="copilot-org-select"
                value={selectedOrgId}
                onChange={(e) => onOrgChange(e.target.value)}
                className="mt-0.5 w-full rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] focus:border-[#087F6B] focus:outline-none"
              >
                {organizations.length === 0 ? (
                  <option value="">No organizations</option>
                ) : (
                  organizations.map((org) => (
                    <option key={org.id} value={org.id}>
                      {org.name}
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>

          <div className="hidden h-8 w-px bg-[#E2E8F0] sm:block" />

          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#F8FAFC] text-[#087F6B] border border-[#E2E8F0]">
              <FlaskConical className="h-4 w-4" />
            </span>
            <div className="min-w-[230px]">
              <label
                htmlFor="copilot-run-select"
                className="block text-[11px] font-medium uppercase tracking-wider text-[#64748B]"
              >
                Experiment context
              </label>
              <select
                id="copilot-run-select"
                value={selectValue}
                onChange={(e) => handleRunSelect(e.target.value)}
                className="mt-0.5 w-full rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] focus:border-[#087F6B] focus:outline-none"
              >
                <option value="none">General workspace (no run selected)</option>
                {synthesisRuns.length > 0 && (
                  <optgroup label="Synthesis Runs">
                    {synthesisRuns.map((run) => (
                      <option key={run.id} value={`synthesis:${run.id}`}>
                        Synthesis • {run.method ?? "model"} ({run.id.slice(0, 8)})
                      </option>
                    ))}
                  </optgroup>
                )}
                {dpRuns.length > 0 && (
                  <optgroup label="Differential Privacy Runs">
                    {dpRuns.map((run) => (
                      <option key={run.id} value={`dp:${run.id}`}>
                        DP-VAE •{" "}
                        {run.epsilon !== undefined ? `ε=${run.epsilon}` : "DP"} (
                        {run.id.slice(0, 8)})
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {hasAnyRuns ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#087F6B]/20 bg-[#087F6B]/10 px-3 py-1 text-xs font-medium text-[#087F6B]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#20C9B0]" />
              {selectedRunType === "none"
                ? "Workspace-level context"
                : selectedRunType === "synthesis"
                  ? "Synthesis run grounded"
                  : "DP run grounded"}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-xs text-[#64748B]">
              <Info className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
              No runs yet — upload a dataset and run synthesis to ground metrics.
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
