"use client";

import { Bot, Sparkles } from "lucide-react";
import { ChatInput } from "@/components/copilot/chat-input";
import { MessageBubble, type ChatMessage } from "@/components/copilot/message-bubble";
import type { CopilotCapability } from "@/lib/copilot-api";

interface ChatWindowProps {
  messages: ChatMessage[];
  input: string;
  onInputChange: (val: string) => void;
  onSend: () => void;
  onSelectSuggestion: (q: string) => void;
  capabilities: CopilotCapability[];
  loading: boolean;
  error: string | null;
}

export function ChatWindow({
  messages,
  input,
  onInputChange,
  onSend,
  onSelectSuggestion,
  capabilities,
  loading,
  error,
}: ChatWindowProps) {
  return (
    <div className="flex h-[680px] flex-col overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
      <div className="flex-1 space-y-4 overflow-y-auto p-5">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center space-y-6 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-emerald-500/30 bg-emerald-500/15 text-emerald-400">
              <Bot className="h-6 w-6" />
            </div>
            <div className="max-w-md space-y-1.5">
              <h2 className="text-base font-semibold text-white">
                SYNTHFORGE AI Copilot
              </h2>
              <p className="text-xs text-slate-400">
                Select an experiment on the right to ground explanations in PostgreSQL metrics,
                or ask a general synthetic-data question.
              </p>
            </div>
            <div className="grid w-full max-w-2xl gap-2.5 sm:grid-cols-2">
              {capabilities.map((cap) => (
                <button
                  key={cap.agent}
                  type="button"
                  onClick={() => onSelectSuggestion(cap.example_question)}
                  className="flex flex-col items-start gap-1 rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-left transition-colors hover:border-emerald-500/40 hover:bg-slate-900"
                >
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-400">
                    <Sparkles className="h-3 w-3" />
                    {cap.name}
                  </span>
                  <span className="text-xs text-slate-300">{cap.example_question}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => <MessageBubble key={m.id} message={m} />)
        )}

        {loading && (
          <div className="text-xs text-cyan-400">
            Copilot is retrieving context and generating a grounded response...
          </div>
        )}
      </div>

      {error && (
        <div className="border-t border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {error}
        </div>
      )}

      <ChatInput
        value={input}
        onChange={onInputChange}
        onSend={onSend}
        disabled={loading}
      />
    </div>
  );
}
