"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Cpu,
  Database,
  ExternalLink,
  RefreshCw,
  Server,
} from "lucide-react";
import { DemoModeNotice } from "@/components/layout/demo-mode-notice";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api, isDemoUnsupportedError } from "@/lib/api";
import type { MLOpsStatus } from "@/lib/types";

function StatusPill({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${
        ok
          ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-400"
          : "border-rose-500/30 bg-rose-500/15 text-rose-400"
      }`}
    >
      {label}
    </span>
  );
}

export default function MonitoringPage() {
  const [status, setStatus] = useState<MLOpsStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [demoUnavailable, setDemoUnavailable] = useState(false);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getMLOpsStatus();
      setStatus(data);
      setDemoUnavailable(false);
      setError(null);
    } catch (err) {
      if (isDemoUnsupportedError(err)) {
        setDemoUnavailable(true);
        setError(null);
      } else {
        setError(err instanceof Error ? err.message : "Failed to fetch MLOps status");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .getMLOpsStatus()
      .then((data) => {
        if (!active) return;
        setStatus(data);
        setDemoUnavailable(false);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        if (isDemoUnsupportedError(err)) {
          setDemoUnavailable(true);
          setError(null);
        } else {
          setError(err instanceof Error ? err.message : "Failed to fetch MLOps status");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <DashboardLayout title="Platform Monitoring">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-white">Platform Monitoring</h1>
            <p className="mt-1 text-sm text-slate-400">
              Live infrastructure health for FastAPI, PostgreSQL, Redis, Celery, Prometheus, Grafana, and MLflow.
            </p>
          </div>
          <button
            onClick={loadStatus}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>

        {demoUnavailable && (
          <DemoModeNotice
            title="MLOps & Platform Monitoring"
            badge="Full deployment"
            message="Full MLOps monitoring functionality is disabled in this public demo."
            detail="Prometheus, Grafana, MLflow, and Celery worker health checks are available in the self-hosted Docker deployment."
          />
        )}

        {error && !demoUnavailable && (
          <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
            {error}
          </div>
        )}

        {status && (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-sm font-medium text-white">
                    <Server className="h-4 w-4 text-emerald-400" />
                    FastAPI Backend
                  </div>
                  <StatusPill ok={status.api === "healthy"} label={status.api} />
                </div>
                <p className="mt-2 text-xs text-slate-400">
                  Exposes REST endpoints and Prometheus metrics at <code>/metrics</code>.
                </p>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-sm font-medium text-white">
                    <Database className="h-4 w-4 text-cyan-400" />
                    PostgreSQL &amp; Redis
                  </div>
                  <StatusPill
                    ok={status.database === "connected" && status.redis === "connected"}
                    label={
                      status.database === "connected" && status.redis === "connected"
                        ? "Connected"
                        : "Degraded"
                    }
                  />
                </div>
                <div className="mt-2 space-y-1 text-xs text-slate-400">
                  <div>PostgreSQL: {status.database}</div>
                  <div>Redis Broker: {status.redis}</div>
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-sm font-medium text-white">
                    <Cpu className="h-4 w-4 text-violet-400" />
                    Celery Workers
                  </div>
                  <StatusPill
                    ok={status.celery_workers > 0}
                    label={`${status.celery_workers} Responsive`}
                  />
                </div>
                <p className="mt-2 text-xs text-slate-400">
                  Consumes <code>synthesis</code> and <code>evaluation</code> queues.
                </p>
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <div>
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-white">Prometheus</span>
                    <StatusPill
                      ok={status.prometheus === "reachable"}
                      label={status.prometheus}
                    />
                  </div>
                  <p className="mt-2 text-xs text-slate-400">
                    Time-series metrics for API RPS, latency, job throughput, and worker health.
                  </p>
                </div>
                <a
                  href={status.links.prometheus}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium text-emerald-400 hover:text-emerald-300"
                >
                  Open Prometheus <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </div>

              <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <div>
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-white">Grafana Dashboards</span>
                    <StatusPill
                      ok={status.grafana === "reachable"}
                      label={status.grafana}
                    />
                  </div>
                  <p className="mt-2 text-xs text-slate-400">
                    8-panel operational dashboard for API latency, active jobs, and algorithm durations.
                  </p>
                </div>
                <a
                  href={status.links.grafana_dashboard}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium text-emerald-400 hover:text-emerald-300"
                >
                  Open Grafana Dashboard <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </div>

              <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <div>
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-white">MLflow Tracking</span>
                    <StatusPill
                      ok={status.mlflow === "reachable"}
                      label={status.mlflow}
                    />
                  </div>
                  <p className="mt-2 text-xs text-slate-400">
                    Experiment tracking for generator configs, fidelity/utility/privacy metrics, and DP accounting.
                  </p>
                </div>
                <Link
                  href={status.links.mlflow}
                  className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium text-emerald-400 hover:text-emerald-300"
                >
                  Open Experiments View <ExternalLink className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-4 text-xs text-slate-400">
              <div className="flex items-center gap-2 font-medium text-slate-300">
                <Activity className="h-4 w-4 text-emerald-400" />
                Separation of Concerns
              </div>
              <p className="mt-1">
                Prometheus &amp; Grafana monitor operational platform health (latency, throughput, worker availability), while MLflow tracks model experiment parameters, evaluation metrics, and DP privacy accounting.
              </p>
            </div>
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
