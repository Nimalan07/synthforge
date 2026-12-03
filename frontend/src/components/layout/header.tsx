"use client";

import { useEffect, useState } from "react";
import { Menu } from "lucide-react";
import { api } from "@/lib/api";

interface HeaderProps {
  title: string;
  subtitle?: string;
  onMenuClick: () => void;
}

export function Header({ title, subtitle, onMenuClick }: HeaderProps) {
  const [apiStatus, setApiStatus] = useState<"checking" | "online" | "offline">(
    "checking"
  );

  useEffect(() => {
    let active = true;
    api
      .getDatabaseHealth()
      .then(() => {
        if (active) setApiStatus("online");
      })
      .catch(() => {
        if (active) setApiStatus("offline");
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <header className="flex h-16 items-center justify-between border-b border-slate-800 bg-slate-950/80 px-4 backdrop-blur sm:px-6">
      <div className="flex items-center gap-3">
        <button
          onClick={onMenuClick}
          className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="h-5 w-5" />
        </button>
        <div>
          <h1 className="text-base font-semibold text-white sm:text-lg">
            {title}
          </h1>
          {subtitle && (
            <p className="hidden text-xs text-slate-400 sm:block">{subtitle}</p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900 px-3 py-1 text-xs">
        <span
          className={`h-2 w-2 rounded-full ${
            apiStatus === "online"
              ? "bg-emerald-400"
              : apiStatus === "offline"
              ? "bg-rose-400"
              : "bg-amber-400"
          }`}
        />
        <span className="text-slate-300">
          Backend:{" "}
          {apiStatus === "online"
            ? "Connected"
            : apiStatus === "offline"
            ? "Offline"
            : "Checking..."}
        </span>
      </div>
    </header>
  );
}
