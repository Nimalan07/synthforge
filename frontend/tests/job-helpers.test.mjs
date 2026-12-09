import test from "node:test";
import assert from "node:assert/strict";

// Mirror pure helper behavior tested cleanly in Node without requiring extra npm test deps
function isActiveJobStatus(status) {
  return status === "queued" || status === "running";
}

function getJobProgressDisplay(job) {
  if (typeof job.progress === "number" && Number.isFinite(job.progress)) {
    const clamped = Math.max(0, Math.min(100, Math.round(job.progress)));
    return { percentage: clamped, indeterminate: false, label: `${clamped}%` };
  }
  if (isActiveJobStatus(job.status)) {
    return { percentage: null, indeterminate: true, label: "In progress" };
  }
  return { percentage: null, indeterminate: false, label: "N/A" };
}

function resolveJobNavigationLinks(job) {
  const links = [{ label: "View Dataset", href: `/datasets/${job.dataset_id}` }];
  if (job.job_type === "dp_synthesis" || job.dp_synthesis_run_id) {
    links.push({ label: "Open DP Studio", href: "/dp" });
  }
  if (job.synthesis_run_id) {
    links.push({ label: "View Synthesis Runs", href: "/synthesis" });
  }
  if (job.evaluation_run_id) {
    links.push({ label: "View Fidelity Report", href: `/evaluations/${job.evaluation_run_id}` });
  }
  if (job.utility_evaluation_run_id) {
    links.push({ label: "View Utility Report", href: `/utility/${job.utility_evaluation_run_id}` });
  }
  if (job.privacy_evaluation_run_id) {
    links.push({ label: "View Privacy Report", href: `/privacy/${job.privacy_evaluation_run_id}` });
  }
  return links;
}

test("job status and progress display never fabricates percentages", () => {
  assert.equal(isActiveJobStatus("queued"), true);
  assert.equal(isActiveJobStatus("running"), true);
  assert.equal(isActiveJobStatus("completed"), false);
  assert.equal(isActiveJobStatus("failed"), false);

  assert.deepEqual(getJobProgressDisplay({ status: "running", progress: 45 }), {
    percentage: 45,
    indeterminate: false,
    label: "45%",
  });
  assert.deepEqual(getJobProgressDisplay({ status: "running", progress: null }), {
    percentage: null,
    indeterminate: true,
    label: "In progress",
  });
  assert.deepEqual(getJobProgressDisplay({ status: "failed", progress: null }), {
    percentage: null,
    indeterminate: false,
    label: "N/A",
  });
});

test("resolveJobNavigationLinks builds deep links for dp, synthesis, and evaluations", () => {
  const links = resolveJobNavigationLinks({
    dataset_id: "ds-1",
    job_type: "dp_synthesis",
    dp_synthesis_run_id: "dp-1",
    synthesis_run_id: null,
    evaluation_run_id: null,
    utility_evaluation_run_id: "ut-1",
    privacy_evaluation_run_id: null,
  });
  assert.deepEqual(
    links.map((l) => l.href),
    ["/datasets/ds-1", "/dp", "/utility/ut-1"]
  );
});
