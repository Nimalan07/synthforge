"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/components/auth/auth-provider";
import {
  Activity,
  Bot,
  Cpu,
  Database,
  FlaskConical,
  GitCompare,
  LayoutDashboard,
  Lock,
  MonitorCheck,
  Settings,
  Sparkles,
  X,
  ChevronRight,
  ShieldCheck,
} from "lucide-react";

const NAV_GROUPS = [
  {
    label: "WORKSPACE",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { href: "/datasets", label: "Datasets", icon: Database },
      { href: "/synthesis", label: "Synthetic Data Studio", icon: Sparkles },
    ],
  },
  {
    label: "PRIVACY & ANALYSIS",
    items: [
      { href: "/dp", label: "DP Studio", icon: Lock },
      { href: "/comparison", label: "Trade-off Lab", icon: GitCompare },
      { href: "/experiments", label: "Experiments", icon: FlaskConical },
    ],
  },
  {
    label: "OPERATIONS",
    items: [
      { href: "/copilot", label: "AI Copilot", icon: Bot },
      { href: "/jobs", label: "Background Jobs", icon: Cpu },
      { href: "/monitoring", label: "Monitoring", icon: MonitorCheck },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const pathname = usePathname();
  const { user, currentRole, canWrite } = useAuth();

  const displayName = user?.display_name || "Unauthenticated";
  const initials = displayName
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0))
    .join("")
    .toUpperCase();

  return (
    <>
      {/* Mobile backdrop */}
      {open && (
        <button
          type="button"
          aria-label="Close navigation menu"
          onClick={onClose}
          className="fixed inset-0 z-40 bg-slate-950/30 backdrop-blur-sm lg:hidden"
        />
      )}

      {/* Sidebar */}
      <aside
        aria-label="Main navigation"
        className={`fixed inset-y-0 left-0 z-50 flex h-screen w-[260px] shrink-0 flex-col border-r border-slate-200 bg-white transition-transform duration-300 ease-in-out lg:sticky lg:top-0 lg:z-30 lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        {/* Brand */}
        <div className="flex h-[68px] shrink-0 items-center justify-between border-b border-slate-100 px-5">
          <Link
            href="/dashboard"
            onClick={onClose}
            className="flex min-w-0 items-center gap-3"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-600 text-white shadow-lg shadow-blue-600/20">
              <Activity className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="text-[14px] font-extrabold tracking-[0.08em] text-slate-900">
                SYNTHFORGE
              </div>
              <div className="mt-0.5 text-[10px] font-medium tracking-wide text-slate-400">
                SYNTHETIC DATA PLATFORM
              </div>
            </div>
          </Link>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Navigation */}
        <nav className="flex-1 space-y-7 overflow-y-auto px-3 py-6">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              <p className="mb-3 px-3 text-[10px] font-bold tracking-[0.14em] text-slate-400">
                {group.label}
              </p>

              <div className="space-y-1">
                {group.items.map((item) => {
                  const active =
                    pathname === item.href ||
                    pathname.startsWith(`${item.href}/`);
                  const Icon = item.icon;

                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={onClose}
                      aria-current={active ? "page" : undefined}
                      className={`group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition-all duration-200 ${
                        active
                          ? "bg-blue-50 text-blue-700 shadow-sm"
                          : "text-slate-500 hover:bg-slate-50 hover:text-slate-900"
                      }`}
                    >
                      {active && (
                        <span className="absolute bottom-2 left-0 top-2 w-[3px] rounded-r-full bg-blue-600" />
                      )}

                      <Icon
                        className={`h-[17px] w-[17px] shrink-0 transition-colors ${
                          active
                            ? "text-blue-600"
                            : "text-slate-400 group-hover:text-slate-600"
                        }`}
                      />

                      <span className="min-w-0 flex-1 truncate">
                        {item.label}
                      </span>

                      {active && (
                        <ChevronRight className="h-3.5 w-3.5 text-blue-500" />
                      )}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {/* Platform information */}
        <div className="shrink-0 border-t border-slate-100 p-4">
          <div className="mb-4 flex items-center gap-2 rounded-xl bg-emerald-50 px-3 py-2.5">
            <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" />
            <div className="min-w-0">
              <p className="text-[11px] font-semibold text-emerald-800">
                Privacy-first platform
              </p>
              <p className="text-[10px] text-emerald-700">
                Synthetic data workspace
              </p>
            </div>
          </div>

          {/* User information */}
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-blue-100 text-xs font-bold text-blue-700">
              {initials || "U"}
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-semibold text-slate-800">
                {displayName}
              </p>
              <p className="mt-0.5 truncate text-[10px] text-slate-500">
                {currentRole
                  ? `${currentRole}${!canWrite ? " · Read-only" : ""}`
                  : "No organization"}
              </p>
            </div>
            {currentRole && (
              <span
                className="h-2 w-2 shrink-0 rounded-full bg-emerald-500"
                title="Organization role assigned"
              />
            )}
          </div>

          <p className="mt-4 text-center text-[9px] tracking-wide text-slate-400">
            SYNTHFORGE · ENTERPRISE EDITION
          </p>
        </div>
      </aside>
    </>
  );
}
