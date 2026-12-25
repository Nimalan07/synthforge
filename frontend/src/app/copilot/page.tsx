"use client";

import { useEffect, useState } from "react";
import { ChatWindow } from "@/components/copilot/chat-window";
import { ContextPanel } from "@/components/copilot/context-panel";
import {
  ExperimentSelector,
  type SelectorDpRun,
  type SelectorOrganization,
  type SelectorSynthesisRun,
} from "@/components/copilot/experiment-selector";
import type { CopilotChatMessage } from "@/components/copilot/message-bubble";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import {
  copilotApi,
  type CopilotCapability,
  type CopilotChatResponse,
  type CopilotHealth,
} from "@/lib/copilot-api";

export default function CopilotPage() {
  const [health, setHealth] = useState<CopilotHealth | null>(null);
  const [capabilities, setCapabilities] = useState<CopilotCapability[]>([]);
  const [organizations, setOrganizations] = useState<SelectorOrganization[]>([]);
  const [synthesisRuns, setSynthesisRuns] = useState<SelectorSynthesisRun[]>(
    []
  );
  const [dpRuns, setDpRuns] = useState<SelectorDpRun[]>([]);
  const [selectedOrgId, setSelectedOrgId] = useState<string>("");
  const [selectedRunType, setSelectedRunType] = useState<
    "none" | "synthesis" | "dp"
  >("none");
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [messages, setMessages] = useState<CopilotChatMessage[]>([]);
  const [input, setInput] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [lastResponse, setLastResponse] =
    useState<CopilotChatResponse | null>(null);

  useEffect(() => {
    let active = true;
    async function loadInitial() {
      try {
        const [healthRes, capRes, orgsRes] = await Promise.all([
          copilotApi.getHealth(),
          copilotApi.getCapabilities(),
          api.listOrganizations(),
        ]);
        if (!active) return;
        setHealth(healthRes);
        setCapabilities(capRes);
        setOrganizations(orgsRes);
        if (orgsRes.length > 0) {
          setSelectedOrgId(orgsRes[0].id);
        }
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : "Failed to initialize Copilot workspace."
        );
      }
    }
    loadInitial();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedOrgId) return;
    let active = true;
    async function loadRuns() {
      try {
        const [synRes, dpRes] = await Promise.all([
          api.listAllSynthesisRuns(),
          api.listDPRuns(),
        ]);
        if (!active) return;
        setSynthesisRuns(synRes);
        setDpRuns(dpRes);
        if (synRes.length > 0) {
          setSelectedRunType("synthesis");
          setSelectedRunId(synRes[0].id);
        } else if (dpRes.length > 0) {
          setSelectedRunType("dp");
          setSelectedRunId(dpRes[0].id);
        } else {
          setSelectedRunType("none");
          setSelectedRunId("");
        }
      } catch {
        if (!active) return;
        setSynthesisRuns([]);
        setDpRuns([]);
      }
    }
    loadRuns();
    return () => {
      active = false;
    };
  }, [selectedOrgId]);

  const isDemoMode = Boolean(
    health?.demo_mode || health?.status === "demo_unavailable"
  );

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || loading || isDemoMode) return;

    setError(null);
    const userMsg: CopilotChatMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const response = await copilotApi.chat({
        question: trimmed,
        organization_id: selectedOrgId || undefined,
        synthesis_run_id:
          selectedRunType === "synthesis" && selectedRunId
            ? selectedRunId
            : undefined,
        dp_run_id:
          selectedRunType === "dp" && selectedRunId ? selectedRunId : undefined,
      });

      setLastResponse(response);
      const assistantMsg: CopilotChatMessage = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: response.answer,
        agent: response.agent,
        timestamp: new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
        }),
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to get Copilot response."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <DashboardLayout
      title="AI Copilot"
      subtitle="Synthetic Data Intelligence & Multi-Agent Analysis"
    >
      <div className="space-y-4">
        <ExperimentSelector
          organizations={organizations}
          selectedOrgId={selectedOrgId}
          onOrgChange={(orgId) => setSelectedOrgId(orgId)}
          synthesisRuns={synthesisRuns}
          dpRuns={dpRuns}
          selectedRunType={selectedRunType}
          selectedRunId={selectedRunId}
          onRunChange={(runType, runId) => {
            setSelectedRunType(runType);
            setSelectedRunId(runId);
          }}
        />

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <ChatWindow
              messages={messages}
              input={input}
              onInputChange={setInput}
              onSend={handleSend}
              onSelectSuggestion={(prompt) => setInput(prompt)}
              capabilities={capabilities}
              loading={loading}
              error={error}
              isDemoMode={isDemoMode}
            />
          </div>

          <div className="lg:col-span-4">
            <ContextPanel health={health} lastResponse={lastResponse} />
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
