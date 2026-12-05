"use client";

interface AgentBadgeProps {
  agent: string;
}

const AGENT_STYLES: Record<string, { label: string; cls: string }> = {
  fidelity: {
    label: "Fidelity Agent",
    cls: "border-emerald-500/30 bg-emerald-500/15 text-emerald-300",
  },
  privacy: {
    label: "Privacy Agent",
    cls: "border-violet-500/30 bg-violet-500/15 text-violet-300",
  },
  utility: {
    label: "Utility Agent",
    cls: "border-cyan-500/30 bg-cyan-500/15 text-cyan-300",
  },
  recommendation: {
    label: "Recommendation Agent",
    cls: "border-amber-500/30 bg-amber-500/15 text-amber-300",
  },
  general: {
    label: "SYNTHFORGE Copilot",
    cls: "border-slate-700 bg-slate-800 text-slate-300",
  },
};

export function AgentBadge({ agent }: AgentBadgeProps) {
  const cfg = AGENT_STYLES[agent] ?? AGENT_STYLES.general;
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${cfg.cls}`}
    >
      {cfg.label}
    </span>
  );
}
