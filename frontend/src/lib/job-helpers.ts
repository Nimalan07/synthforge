import type { BackgroundJob } from "./types";

export function isActiveJobStatus(status: string): boolean {
  return status === "queued" || status === "running";
}

export function formatJobStage(stage: string | null | undefined): string {
  if (!stage) return "—";
  const mapping: Record<string, string> = {
    queued: "Queued",
    dispatch_pending: "Dispatch Pending (Retained)",
    loading_dataset: "Loading dataset",
    training: "Training",
    saving_artifact: "Saving artifact",
    logging_metrics: "Logging metrics",
    finalizing: "Finalizing",
    evaluating_fidelity: "Evaluating fidelity",
    evaluating_utility: "Evaluating utility",
    evaluating_privacy: "Evaluating privacy",
    completed: "Completed",
    failed: "Failed",
  };
  return mapping[stage] ?? stage.replace(/_/g, " ");
}

export interface JobProgressDisplay {
  percentage: number | null;
  indeterminate: boolean;
  label: string;
}

export function getJobProgressDisplay(
  job: Pick<BackgroundJob, "status" | "progress">
): JobProgressDisplay {
  if (typeof job.progress === "number" && Number.isFinite(job.progress)) {
    const clamped = Math.max(0, Math.min(100, Math.round(job.progress)));
    return {
      percentage: clamped,
      indeterminate: false,
      label: `${clamped}%`,
    };
  }
  if (isActiveJobStatus(job.status)) {
    return {
      percentage: null,
      indeterminate: true,
      label: "In progress",
    };
  }
  return {
    percentage: null,
    indeterminate: false,
    label: "N/A",
  };
}

export interface JobNavLink {
  label: string;
  href: string;
}

export function resolveJobNavigationLinks(job: BackgroundJob): JobNavLink[] {
  const links: JobNavLink[] = [
    { label: "View Dataset", href: `/datasets/${job.dataset_id}` },
  ];
  if (job.job_type === "dp_synthesis" || job.dp_synthesis_run_id) {
    links.push({ label: "Open DP Studio", href: "/dp" });
  }
  if (job.synthesis_run_id) {
    links.push({ label: "View Synthesis Runs", href: "/synthesis" });
  }
  if (job.evaluation_run_id) {
    links.push({
      label: "View Fidelity Report",
      href: `/evaluations/${job.evaluation_run_id}`,
    });
  }
  if (job.utility_evaluation_run_id) {
    links.push({
      label: "View Utility Report",
      href: `/utility/${job.utility_evaluation_run_id}`,
    });
  }
  if (job.privacy_evaluation_run_id) {
    links.push({
      label: "View Privacy Report",
      href: `/privacy/${job.privacy_evaluation_run_id}`,
    });
  }
  return links;
}
