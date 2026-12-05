"use client";

import { ShieldAlert, Sparkles } from "lucide-react";
import type { CopilotChatResponse, CopilotHealth } from "@/lib/copilot-api";

interface ContextPanelProps {
  health: CopilotHealth | null;
  lastResponse: CopilotChatResponse | null;
}

export function ContextPanel({ health, lastResponse }: ContextPanelProps) {
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Local LLM Status
          </span>
          <span
            className={`rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
              health?.status === "healthy"
                ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-400"
                : "border-amber-500/30 bg-amber-500/15 text-amber-300"
            }`}
          >
            {health?.status ?? "Checking"}
          </span>
        </div>
        <div className="mt-2 space-y-1 text-xs text-slate-400">
          <div>Model: <span className="font-mono text-slate-200">{health?.model ?? "qwen3.5:4b"}</span></div>
          <div>Ollama: <span className="text-slate-200">{health?.ollama ?? "—"}</span></div>
          <div>LangGraph: <span className="text-slate-200">{health?.graph_ready ? "Ready" : "Unavailable"}</span></div>
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
          <Sparkles className="h-3.5 w-3.5 text-emerald-400" />
          Analyzed Provenance
        </div>
        {!lastResponse?.context_used ? (
          <p className="mt-2 text-xs text-slate-400">
            No experiment context attached to the latest message.
          </p>
        ) : (
          <div className="mt-2 space-y-1.5 text-xs text-slate-300">
            <div>Dataset: <span className="text-white">{lastResponse.sources.dataset_name ?? "—"}</span></div>
            <div>Version: <span className="text-white">v{lastResponse.sources.dataset_version ?? "—"}</span></div>
            <div>Algorithm: <span className="text-white">{lastResponse.sources.algorithm ?? "—"}</span></div>
            {lastResponse.sources.synthesis_run_id && (
              <div className="break-all font-mono text-[11px] text-slate-400">
                Run: {lastResponse.sources.synthesis_run_id}
              </div>
            )}
            {lastResponse.sources.dp_run_id && (
              <div className="break-all font-mono text-[11px] text-violet-300">
                DP Run: {lastResponse.sources.dp_run_id}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-amber-500/25 bg-amber-500/10 p-4 text-xs text-amber-200">
        <div className="flex items-center gap-1.5 font-semibold text-amber-300">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          Privacy &amp; Grounding Notice
        </div>
        <p className="mt-1.5 leading-relaxed text-amber-200/90">
          Only computed metadata and aggregate evaluation scores are sent to the local Ollama model.
          Raw dataset rows are never transmitted, and empirical attack metrics do not establish formal Differential Privacy.
        </p>
      </div>
    </div>
  );
}
