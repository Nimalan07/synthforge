"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  LogOut,
  Menu,
  ChevronDown,
  Building2,
} from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { api } from "@/lib/api";

interface HeaderProps {
  title: string;
  subtitle?: string;
  onMenuClick: () => void;
}

export function Header({
  title,
  subtitle,
  onMenuClick,
}: HeaderProps) {
  const router = useRouter();
  const {
    user,
    organizations,
    selectedOrgId,
    setSelectedOrgId,
    currentRole,
    logout,
  } = useAuth();

  const [apiStatus, setApiStatus] = useState<
    "checking" | "online" | "offline"
  >("checking");
  const [demoMode, setDemoMode] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getDatabaseHealth()
      .then(() => {
        if (active) {
          setApiStatus("online");
        }
      })
      .catch(() => {
        if (active) {
          setApiStatus("offline");
        }
      });

    api
      .getHealth()
      .then((res) => {
        if (active) {
          setDemoMode(Boolean(res.demo_mode));
        }
      })
      .catch(() => {
        // ignore health metadata failure
      });

    return () => {
      active = false;
    };
  }, []);

  async function handleLogout() {
    await logout();
    router.push("/login");
  }

  const initials =
    user?.display_name
      ?.trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part.charAt(0))
      .join("")
      .toUpperCase() || "U";

  const statusConfig = {
    checking: {
      label: "Checking API",
      dot: "bg-amber-500",
      badge: "bg-amber-50 text-amber-700 border-amber-100",
    },
    online: {
      label: "API Connected",
      dot: "bg-emerald-500",
      badge: "bg-emerald-50 text-emerald-700 border-emerald-100",
    },
    offline: {
      label: "API Offline",
      dot: "bg-rose-500",
      badge: "bg-rose-50 text-rose-700 border-rose-100",
    },
  };

  const status = statusConfig[apiStatus];

  return (
    <header className="sticky top-0 z-20 flex min-h-[68px] items-center justify-between gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur-xl sm:px-6 lg:px-8">
      {/* Left: Mobile menu and page title */}
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onMenuClick}
          aria-label="Open navigation"
          className="rounded-xl p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 lg:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>

        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-[15px] font-bold tracking-tight text-slate-900 sm:text-lg">
              {title}
            </h1>
            {demoMode && (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                Demo Mode
              </span>
            )}
          </div>
          {subtitle && (
            <p className="mt-0.5 hidden max-w-xl truncate text-[11px] text-slate-500 sm:block">
              {subtitle}
            </p>
          )}
        </div>
      </div>

      {/* Right: Organization, API, role and account */}
      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        {/* Organization selector */}
        {organizations.length > 0 && (
          <div className="relative hidden sm:block">
            <div className="pointer-events-none absolute inset-y-0 left-3 flex items-center">
              <Building2 className="h-3.5 w-3.5 text-slate-400" />
            </div>
            <select
              aria-label="Active Organization"
              value={selectedOrgId}
              onChange={(e) => setSelectedOrgId(e.target.value)}
              className="h-9 max-w-[180px] appearance-none rounded-xl border border-slate-200 bg-slate-50 py-1.5 pl-9 pr-8 text-xs font-medium text-slate-700 outline-none transition hover:border-slate-300 focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
            >
              {organizations.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name}
                </option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          </div>
        )}

        {/* Role */}
        {currentRole && (
          <span className="hidden items-center rounded-full border border-blue-100 bg-blue-50 px-3 py-1.5 text-[10px] font-semibold capitalize text-blue-700 md:inline-flex">
            {currentRole}
          </span>
        )}

        {/* API status */}
        <div
          aria-live="polite"
          title={status.label}
          className={`hidden items-center gap-2 rounded-full border px-3 py-1.5 lg:inline-flex ${status.badge}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${status.dot}`} />
          <span className="text-[10px] font-semibold">
            {status.label}
          </span>
        </div>

        {/* User account */}
        {user && (
          <div className="flex items-center gap-2 border-l border-slate-200 pl-2 sm:pl-3">
            <div className="hidden text-right sm:block">
              <p className="max-w-[130px] truncate text-xs font-semibold text-slate-800">
                {user.display_name}
              </p>
              <p className="max-w-[130px] truncate text-[10px] text-slate-400">
                {user.email}
              </p>
            </div>

            <div
              title={user.display_name}
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-blue-100 text-[11px] font-bold text-blue-700"
            >
              {initials}
            </div>

            <button
              type="button"
              onClick={handleLogout}
              title={`Sign out (${user.email})`}
              aria-label="Sign out"
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-600 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 sm:px-3"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">
                Logout
              </span>
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
