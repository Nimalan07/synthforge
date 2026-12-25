"use client";

import { AgentBadge } from "./agent-badge";

export interface CopilotChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  agent?: string;
  timestamp?: string;
}

interface MessageBubbleProps {
  message: CopilotChatMessage;
}

export function MessageBubble({ message }: MessageBubbleProps) {
  const isUser = message.role === "user";

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[82%] rounded-2xl rounded-br-md bg-[#087F6B] px-4 py-3 text-sm leading-relaxed text-white shadow-sm">
          <p className="whitespace-pre-wrap">{message.content}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-start">
      <div className="max-w-[88%] space-y-2 rounded-2xl rounded-bl-md border border-[#E2E8F0] bg-white px-4 py-3.5 text-sm leading-relaxed text-[#0F172A] shadow-sm">
        <div className="flex items-center justify-between gap-3">
          <AgentBadge agent={message.agent ?? "general"} />
          {message.timestamp && (
            <span className="text-[11px] text-[#64748B]">
              {message.timestamp}
            </span>
          )}
        </div>
        <div className="whitespace-pre-wrap text-[13.5px] text-[#1E293B]">
          {message.content}
        </div>
      </div>
    </div>
  );
}
