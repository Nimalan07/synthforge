"use client";

import { Bot, User } from "lucide-react";
import { AgentBadge } from "@/components/copilot/agent-badge";
import type { CopilotChatResponse } from "@/lib/copilot-api";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  meta?: CopilotChatResponse;
}

export function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";

  return (
    <div className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}>
      {!isUser && (
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-emerald-500/30 bg-emerald-500/15 text-emerald-400">
          <Bot className="h-4 w-4" />
        </div>
      )}
      <div
        className={`max-w-3xl space-y-2 rounded-xl border px-4 py-3 text-sm ${
          isUser
            ? "border-emerald-500/30 bg-emerald-500/15 text-white"
            : "border-slate-800 bg-slate-900/80 text-slate-200"
        }`}
      >
        {!isUser && message.meta && (
          <div className="flex flex-wrap items-center gap-2">
            <AgentBadge agent={message.meta.agent} />
            {message.meta.context_used && message.meta.sources?.algorithm && (
              <span className="text-[11px] text-slate-400">
                {message.meta.sources.algorithm} · v{message.meta.sources.dataset_version ?? "?"}
              </span>
            )}
          </div>
        )}

        <div className="whitespace-pre-wrap leading-relaxed">{message.content}</div>

        {!isUser && message.meta?.warnings && message.meta.warnings.length > 0 && (
          <div className="rounded-lg border border-amber-500/25 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
            {message.meta.warnings.join(" ")}
          </div>
        )}
      </div>
      {isUser && (
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-slate-800 text-slate-300">
          <User className="h-4 w-4" />
        </div>
      )}
    </div>
  );
}
