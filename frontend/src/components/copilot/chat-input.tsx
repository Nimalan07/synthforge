"use client";

import { ArrowUp, Loader2, Lock } from "lucide-react";
import type { KeyboardEvent } from "react";

interface ChatInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  loading: boolean;
  disabled?: boolean;
  isDemoMode?: boolean;
}

export function ChatInput({
  value,
  onChange,
  onSend,
  loading,
  disabled = false,
  isDemoMode = false,
}: ChatInputProps) {
  const isSendDisabled =
    loading || disabled || isDemoMode || value.trim().length === 0;

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!isSendDisabled) {
        onSend();
      }
    }
  };

  return (
    <div className="border-t border-[#E2E8F0] bg-[#F8FAFC]/70 p-4">
      {isDemoMode && (
        <div className="mb-2.5 flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          <Lock className="h-3.5 w-3.5 shrink-0 text-amber-600" />
          <span>
            Local AI runtime unavailable in public demo — live chat is disabled
            because Ollama and LangGraph are not connected to the serverless
            deployment.
          </span>
        </div>
      )}

      <div className="flex items-end gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-2.5 shadow-sm transition focus-within:border-[#087F6B] focus-within:ring-2 focus-within:ring-[#087F6B]/15">
        <textarea
          rows={2}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={loading || disabled}
          placeholder={
            isDemoMode
              ? "Select an agent card above to preview prompts (AI runtime unavailable in public demo)..."
              : "Ask about fidelity, privacy, utility, or next-run recommendations..."
          }
          className="max-h-36 min-h-[48px] w-full resize-none bg-transparent px-2 py-1 text-sm text-[#0F172A] placeholder:text-[#64748B] focus:outline-none disabled:cursor-not-allowed disabled:opacity-70"
        />
        <button
          type="button"
          onClick={onSend}
          disabled={isSendDisabled}
          aria-label="Send message"
          className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-[#087F6B] px-4 text-xs font-semibold text-white shadow-sm transition hover:bg-[#066656] disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
        >
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Analyzing</span>
            </>
          ) : (
            <>
              <span>Send</span>
              <ArrowUp className="h-3.5 w-3.5" />
            </>
          )}
        </button>
      </div>

      <div className="mt-2 flex items-center justify-between px-1 text-[11px] text-[#64748B]">
        <span>Context-aware analysis grounded in aggregate metrics</span>
        <span>Enter to send · Shift+Enter for new line</span>
      </div>
    </div>
  );
}
