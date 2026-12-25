"use client";

import {
  AlertTriangle,
  Cpu,
  Database,
  Lock,
  ShieldCheck,
} from "lucide-react";
import type {
  CopilotChatResponse,
  CopilotHealth,
} from "@/lib/copilot-api";

interface ContextPanelProps {
  health: CopilotHealth | null;
  lastResponse: CopilotChatResponse | null;
}

export function ContextPanel({ health, lastResponse }: ContextPanelProps) {
  const isDemoMode = Boolean(
    health?.demo_mode || health?.status === "demo_unavailable"
  );
  const isHealthy = health?.status === "healthy";

  return (
    <div className="space-y-4">
      {/* Runtime Status Card */}
      <div className="rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#F8FAFC] text-[#087F6B] border border-[#E2E8F0]">
              <Cpu className="h-4 w-4" />
            </span>
            <h3 className="text-sm font-semibold text-[#0F172A]">
              Local AI runtime
            </h3>
          </div>

          <span
            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
              isDemoMode
                ? "border-amber-200 bg-amber-50 text-amber-800"
                : isHealthy
                  ? "border-[#087F6B]/25 bg-[#087F6B]/10 text-[#087F6B]"
                  : "border-rose-200 bg-rose-50 text-rose-700"
            }`}
          >
            {isDemoMode
              ? "Unavailable in demo"
              : isHealthy
                ? "Connected"
                : health
                  ? "Degraded"
                  : "Checking..."}
          </span>
        </div>

        {isDemoMode ? (
          <div className="mt-3.5 space-y-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3.5">
            <p className="text-xs font-semibold text-[#0F172A]">
              Local AI runtime unavailable in public demo
            </p>
            <p className="text-xs leading-relaxed text-[#64748B]">
              Ollama and LangGraph are not connected to the serverless demo.
              Deploy SYNTHFORGE locally with Docker to enable multi-agent LLM
              analysis.
            </p>
          </div>
        ) : (
          <dl className="mt-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <dt className="text-[#64748B]">Ollama service</dt>
              <dd className="font-medium text-[#0F172A]">
                {health?.ollama ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#64748B]">Model</dt>
              <dd className="font-mono text-[11px] font-medium text-[#0F172A]">
                {health?.model ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#64748B]">Model available</dt>
              <dd className="font-medium text-[#0F172A]">
                {health ? (health.model_available ? "Yes" : "No") : "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#64748B]">LangGraph pipeline</dt>
              <dd className="font-medium text-[#0F172A]">
                {health ? (health.graph_ready ? "Ready" : "Unavailable") : "—"}
              </dd>
            </div>
          </dl>
        )}
      </div>

      {/* Data Protection & Grounding Notice */}
      <div className="rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#087F6B]/10 text-[#087F6B]">
            <Lock className="h-4 w-4" />
          </span>
          <div>
            <h3 className="text-sm font-semibold text-[#0F172A]">
              Data protection
            </h3>
            <p className="text-[11px] text-[#64748B]">Metadata only</p>
          </div>
        </div>
        <p className="mt-3 text-xs leading-relaxed text-[#475569]">
          Only computed metadata and aggregate evaluation metrics are used for
          AI analysis. Raw dataset rows are not transmitted to external LLM
          providers. Evaluation metrics alone do not establish formal
          Differential Privacy.
        </p>
      </div>

      {/* Response Provenance */}
      <div className="rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#F8FAFC] text-[#087F6B] border border-[#E2E8F0]">
            <Database className="h-4 w-4" />
          </span>
          <h3 className="text-sm font-semibold text-[#0F172A]">
            Analysis provenance
          </h3>
        </div>

        {lastResponse ? (
          <div className="mt-3.5 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[#64748B]">Routed agent</span>
              <span className="font-semibold capitalize text-[#087F6B]">
                {lastResponse.agent}
              </span>
            </div>

            {lastResponse.sources && (
              <div>
                <p className="mb-1.5 font-medium text-[#0F172A]">Sources</p>
                <ul className="space-y-1 text-[#64748B]">
                  {lastResponse.sources.dataset_name && (
                    <li className="flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                      <span className="truncate">
                        Dataset: {lastResponse.sources.dataset_name}
                        {lastResponse.sources.dataset_version != null
                          ? ` (v${lastResponse.sources.dataset_version})`
                          : ""}
                      </span>
                    </li>
                  )}
                  {lastResponse.sources.algorithm && (
                    <li className="flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                      <span className="truncate">
                        Algorithm: {lastResponse.sources.algorithm}
                      </span>
                    </li>
                  )}
                  {lastResponse.sources.synthesis_run_id && (
                    <li className="flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                      <span className="truncate font-mono text-[11px]">
                        Synthesis: {lastResponse.sources.synthesis_run_id.slice(0, 8)}
                      </span>
                    </li>
                  )}
                  {lastResponse.sources.dp_run_id && (
                    <li className="flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                      <span className="truncate font-mono text-[11px]">
                        DP Run: {lastResponse.sources.dp_run_id.slice(0, 8)}
                      </span>
                    </li>
                  )}
                  {lastResponse.sources.fidelity_run_id && (
                    <li className="flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                      <span className="truncate font-mono text-[11px]">
                        Fidelity: {lastResponse.sources.fidelity_run_id.slice(0, 8)}
                      </span>
                    </li>
                  )}
                  {lastResponse.sources.utility_run_id && (
                    <li className="flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                      <span className="truncate font-mono text-[11px]">
                        Utility: {lastResponse.sources.utility_run_id.slice(0, 8)}
                      </span>
                    </li>
                  )}
                  {lastResponse.sources.privacy_run_id && (
                    <li className="flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                      <span className="truncate font-mono text-[11px]">
                        Privacy: {lastResponse.sources.privacy_run_id.slice(0, 8)}
                      </span>
                    </li>
                  )}
                </ul>
              </div>
            )}

            {lastResponse.warnings && lastResponse.warnings.length > 0 && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-800">
                <div className="mb-1 flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  <span>Warnings</span>
                </div>
                <ul className="list-disc space-y-1 pl-4">
                  {lastResponse.warnings.map((w, idx) => (
                    <li key={`${w}-${idx}`}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <p className="mt-3 text-xs leading-relaxed text-[#64748B]">
            Grounded metric sources and agent routing details will appear here
            after an analysis response.
          </p>
        )}
      </div>
    </div>
  );
}
