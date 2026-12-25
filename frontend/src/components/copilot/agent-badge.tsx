"use client";

interface AgentBadgeProps {
  agent: string;
}

const AGENT_STYLES: Record<string, { label: string; cls: string }> = {
  fidelity: {
    label: "Fidelity Agent",
    cls: "border-[#087F6B]/25 bg-[#087F6B]/10 text-[#087F6B]",
  },
  privacy: {
    label: "Privacy Agent",
    cls: "border-violet-200 bg-violet-50 text-violet-700",
  },
  utility: {
    label: "Utility Agent",
    cls: "border-[#20C9B0]/40 bg-[#20C9B0]/15 text-[#065F50]",
  },
  recommendation: {
    label: "Recommendation Agent",
    cls: "border-amber-200 bg-amber-50 text-amber-700",
  },
  general: {
    label: "SYNTHFORGE Copilot",
    cls: "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]",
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
