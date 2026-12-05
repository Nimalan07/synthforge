"use client";

import { useEffect, useState } from "react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { ChatWindow } from "@/components/copilot/chat-window";
import { ContextPanel } from "@/components/copilot/context-panel";
import { ExperimentSelector } from "@/components/copilot/experiment-selector";
import type { ChatMessage } from "@/components/copilot/message-bubble";
import { api } from "@/lib/api";
import {
  copilotApi,
  type CopilotCapability,
  type CopilotChatResponse,
  type CopilotHealth,
} from "@/lib/copilot-api";
import type { DPSynthesisRun, Organization, SynthesisRun } from "@/lib/types";

export default function CopilotPage() {
  const [health, setHealth] = useState<CopilotHealth | null>(null);
  const [capabilities, setCapabilities] = useState<CopilotCapability[]>([]);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [synthesisRuns, setSynthesisRuns] = useState<SynthesisRun[]>([]);
  const [dpRuns, setDpRuns] = useState<DPSynthesisRun[]>([]);

  const [selectedOrgId, setSelectedOrgId] = useState("");
  const [selectedRunType, setSelectedRunType] = useState<"none" | "synthesis" | "dp">("none");
  const [selectedRunId, setSelectedRunId] = useState("");

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastResponse, setLastResponse] = useState<CopilotChatResponse | null>(null);

  useEffect(() => {
    copilotApi.getHealth().then(setHealth).catch(() => {});
    copilotApi.getCapabilities().then(setCapabilities).catch(() => {});
    api
      .listOrganizations()
      .then((orgs) => {
        setOrganizations(orgs);
        if (orgs.length > 0) setSelectedOrgId(orgs[0].id);
      })
      .catch(() => {});
    api.listAllSynthesisRuns().then(setSynthesisRuns).catch(() => {});
    api.listDPRuns().then(setDpRuns).catch(() => {});
  }, []);

  async function sendQuestion(questionText: string) {
    const trimmed = questionText.trim();
    if (!trimmed || loading) return;

    const userMsg: ChatMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setError(null);
    setLoading(true);

    try {
      const res = await copilotApi.chat({
        question: trimmed,
        organization_id: selectedOrgId || undefined,
        synthesis_run_id:
          selectedRunType === "synthesis" && selectedRunId ? selectedRunId : undefined,
        dp_run_id:
          selectedRunType === "dp" && selectedRunId ? selectedRunId : undefined,
      });
      setLastResponse(res);
      setMessages((prev) => [
        ...prev,
        {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: res.answer,
          meta: res,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach AI Copilot");
    } finally {
      setLoading(false);
    }
  }

  return (
    <DashboardLayout
      title="AI Copilot"
      subtitle="LangGraph + Local Ollama assistant grounded in SYNTHFORGE experiment metrics"
    >
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ChatWindow
            messages={messages}
            input={input}
            onInputChange={setInput}
            onSend={() => sendQuestion(input)}
            onSelectSuggestion={(q) => sendQuestion(q)}
            capabilities={capabilities}
            loading={loading}
            error={error}
          />
        </div>

        <div className="space-y-4">
          <ExperimentSelector
            organizations={organizations}
            selectedOrgId={selectedOrgId}
            onOrgChange={(id) => {
              setSelectedOrgId(id);
              setSelectedRunType("none");
              setSelectedRunId("");
            }}
            synthesisRuns={synthesisRuns}
            dpRuns={dpRuns}
            selectedRunType={selectedRunType}
            selectedRunId={selectedRunId}
            onRunChange={(t, id) => {
              setSelectedRunType(t);
              setSelectedRunId(id);
            }}
          />
          <ContextPanel health={health} lastResponse={lastResponse} />
        </div>
      </div>
    </DashboardLayout>
  );
}
