"use client";

import {
  Activity,
  ArrowRight,
  BarChart3,
  Lightbulb,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import type { CopilotCapability } from "@/lib/copilot-api";
import { ChatInput } from "./chat-input";
import { MessageBubble, type CopilotChatMessage } from "./message-bubble";

interface ChatWindowProps {
  messages: CopilotChatMessage[];
  input: string;
  onInputChange: (val: string) => void;
  onSend: () => void;
  onSelectSuggestion: (prompt: string) => void;
  capabilities: CopilotCapability[];
  loading: boolean;
  error: string | null;
  isDemoMode?: boolean;
}

const EXPERT_AGENTS = [
  {
    agent: "fidelity",
    title: "Fidelity Analyst",
    description: "Explain statistical differences and fidelity scores.",
    actionLabel: "Analyze fidelity",
    defaultPrompt:
      "Why is my fidelity score low and which columns differ most?",
    icon: BarChart3,
    iconCls: "bg-[#087F6B]/10 text-[#087F6B]",
  },
  {
    agent: "privacy",
    title: "Privacy Analyst",
    description: "Interpret privacy risks and attack metrics.",
    actionLabel: "Analyze privacy",
    defaultPrompt:
      "Explain my MIA, DCR, and attribute inference privacy metrics.",
    icon: ShieldCheck,
    iconCls: "bg-violet-50 text-violet-700",
  },
  {
    agent: "utility",
    title: "Utility Analyst",
    description: "Understand TSTR versus TRTR performance.",
    actionLabel: "Analyze utility",
    defaultPrompt:
      "Compare TSTR and TRTR downstream model utility for this run.",
    icon: Activity,
    iconCls: "bg-[#20C9B0]/15 text-[#065F50]",
  },
  {
    agent: "recommendation",
    title: "Recommendation Agent",
    description: "Find actionable improvements for your next run.",
    actionLabel: "Get recommendations",
    defaultPrompt:
      "What hyperparameter or preprocessing changes should I try next?",
    icon: Lightbulb,
    iconCls: "bg-amber-50 text-amber-700",
  },
];

export function ChatWindow({
  messages,
  input,
  onInputChange,
  onSend,
  onSelectSuggestion,
  capabilities,
  loading,
  error,
  isDemoMode = false,
}: ChatWindowProps) {
  const capabilityPromptMap = new Map(
    capabilities.map((cap) => [cap.agent, cap.example_question])
  );

  return (
    <div className="flex min-h-[620px] flex-col overflow-hidden rounded-2xl border border-[#E2E8F0] bg-white shadow-sm">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-5 py-4">
        <div className="flex items-center gap-3">
          <img
            src="/logo.jpg"
            alt="SYNTHFORGE logo"
            className="h-10 w-10 rounded-xl object-cover shadow-sm"
          />
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold text-[#0F172A]">
                AI Copilot
              </h2>
              <span className="inline-flex items-center gap-1 rounded-full border border-[#20C9B0]/40 bg-[#20C9B0]/15 px-2.5 py-0.5 text-[11px] font-medium text-[#065F50]">
                <Sparkles className="h-3 w-3" />
                4 Specialized Agents
              </span>
            </div>
            <p className="text-xs text-[#64748B]">
              Synthetic Data Intelligence
            </p>
          </div>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${
            isDemoMode
              ? "border-amber-200 bg-amber-50 text-amber-800"
              : "border-[#087F6B]/25 bg-[#087F6B]/10 text-[#087F6B]"
          }`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              isDemoMode ? "bg-amber-500" : "bg-[#20C9B0]"
            }`}
          />
          {isDemoMode ? "Demo mode" : "Full mode · Ollama + LangGraph"}
        </span>
      </div>

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto bg-[#F8FAFC]/40 p-5">
        {messages.length === 0 ? (
          <div className="mx-auto max-w-3xl space-y-6 py-3">
            <div className="space-y-1.5">
              <h3 className="text-xl font-semibold tracking-tight text-[#0F172A]">
                Your AI data analyst
              </h3>
              <p className="text-sm text-[#64748B]">
                Understand synthetic data quality, privacy and utility through
                specialized AI agents.
              </p>
            </div>

            <div>
              <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                Choose an expert agent
              </p>
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                {EXPERT_AGENTS.map((card) => {
                  const Icon = card.icon;
                  const prompt =
                    capabilityPromptMap.get(card.agent) ?? card.defaultPrompt;
                  return (
                    <button
                      key={card.agent}
                      type="button"
                      onClick={() => onSelectSuggestion(prompt)}
                      className="group flex flex-col justify-between rounded-2xl border border-[#E2E8F0] bg-white p-4 text-left shadow-sm transition hover:border-[#087F6B]/40 hover:shadow-md"
                    >
                      <div className="space-y-2.5">
                        <div
                          className={`inline-flex h-9 w-9 items-center justify-center rounded-xl ${card.iconCls}`}
                        >
                          <Icon className="h-4 w-4" />
                        </div>
                        <div>
                          <h4 className="text-sm font-semibold text-[#0F172A]">
                            {card.title}
                          </h4>
                          <p className="mt-1 text-xs leading-relaxed text-[#64748B]">
                            {card.description}
                          </p>
                        </div>
                      </div>
                      <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-[#087F6B] transition group-hover:translate-x-0.5">
                        {card.actionLabel}
                        <ArrowRight className="h-3.5 w-3.5" />
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            {messages.map((msg) => (
              <MessageBubble key={msg.id} message={msg} />
            ))}
            {loading && (
              <div className="flex justify-start">
                <div className="inline-flex items-center gap-2 rounded-2xl border border-[#E2E8F0] bg-white px-4 py-3 text-xs font-medium text-[#64748B] shadow-sm">
                  <span className="h-2 w-2 animate-pulse rounded-full bg-[#20C9B0]" />
                  Routing question through LangGraph agents...
                </div>
              </div>
            )}
          </div>
        )}

        {error && (
          <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
            {error}
          </div>
        )}
      </div>

      {/* Prompt Input */}
      <ChatInput
        value={input}
        onChange={onInputChange}
        onSend={onSend}
        loading={loading}
        isDemoMode={isDemoMode}
      />
    </div>
  );
}
