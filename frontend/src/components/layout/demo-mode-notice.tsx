"use client";

import { Info, Lock } from "lucide-react";

interface DemoModeNoticeProps {
  title: string;
  badge?: string;
  message: string;
  detail?: string;
  note?: string;
}

export function DemoModeNotice({
  title,
  badge = "Full deployment",
  message,
  detail,
  note,
}: DemoModeNoticeProps) {
  return (
    <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-amber-200 bg-white text-amber-700">
            <Lock className="h-4 w-4" />
          </span>
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-[#0F172A]">{title}</h2>
              <span className="inline-flex items-center rounded-full border border-amber-200 bg-white px-2.5 py-0.5 text-[11px] font-medium text-amber-800">
                {badge}
              </span>
            </div>
            <p className="text-sm font-medium text-[#1E293B]">{message}</p>
            {detail && (
              <p className="text-xs leading-relaxed text-[#475569]">{detail}</p>
            )}
            {note && (
              <p className="mt-2 flex items-start gap-1.5 text-xs text-[#64748B]">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#087F6B]" />
                <span>{note}</span>
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
