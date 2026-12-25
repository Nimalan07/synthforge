import type {
  AlgorithmInfo,
  BackgroundJob,
  ComparisonResponse,
  DPSynthesisRun,
  DPDatasetVersionBudget,
  Dataset,
  DatasetVersion,
  EvaluationRun,
  JobSubmitResponse,
  MLOpsStatus,
  MLflowExperimentsResponse,
  Organization,
  PreprocessingRun,
  PrivacyEvaluationRun,
  ProfilingRunDetail,
  ProfilingRunSummary,
  Project,
  SynthesisRun,
  User,
  UtilityEvaluationRun,
} from "./types";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function isDemoUnsupportedError(err: unknown): boolean {
  if (err instanceof ApiError) {
    return (
      err.status === 501 ||
      err.code === "demo_mode_unsupported" ||
      err.message.includes("demo_mode_unsupported")
    );
  }
  return false;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const res = await fetch(url, {
    ...init,
    credentials: "include",
    headers: {
      "X-Requested-With": "XMLHttpRequest",
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });

  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("synthforge:unauthorized"));
    }
    let detail = `Request failed with status ${res.status}`;
    let errorCode: string | undefined;
    try {
      const data = await res.json();
      if (data?.detail) {
        if (typeof data.detail === "string") {
          detail = data.detail;
        } else if (typeof data.detail === "object" && data.detail !== null) {
          errorCode =
            typeof data.detail.code === "string" ? data.detail.code : undefined;
          detail =
            typeof data.detail.message === "string"
              ? data.detail.message
              : JSON.stringify(data.detail);
        }
      }
    } catch {
      // ignore non-JSON error bodies
    }
    throw new ApiError(res.status, detail, errorCode);
  }

  return (await res.json()) as T;
}

export const api = {
  baseUrl: API_BASE_URL,

  // Auth
  register: (body: { email: string; display_name: string; password: string }) =>
    request<User>("/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: { email: string; password: string }) =>
    request<{ access_token: string; token_type: string; user: User }>("/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),
  getMe: () =>
    request<
      User & {
        memberships: { organization_id: string; role: string }[];
      }
    >("/auth/me"),

  // Health
  getHealth: () =>
    request<{
      status: string;
      application: string;
      version: string;
      demo_mode?: boolean;
    }>("/health"),
  getDatabaseHealth: () => request<{ status: string; database: string }>("/health/database"),

  // Workspace entities
  listUsers: () => request<User[]>("/users/"),

  listOrganizations: () => request<Organization[]>("/organizations/"),
  createOrganization: (body: {
    name: string;
    description?: string;
    owner_user_id: string;
  }) =>
    request<Organization>("/organizations/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listProjects: (orgId: string) =>
    request<Project[]>(`/organizations/${orgId}/projects/`),
  createProject: (orgId: string, body: { name: string; description?: string }) =>
    request<Project>(`/organizations/${orgId}/projects/`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // Datasets & Versions
  listDatasets: (projectId: string) =>
    request<Dataset[]>(`/projects/${projectId}/datasets`),
  getDataset: (datasetId: string) =>
    request<Dataset>(`/datasets/${datasetId}`),
  uploadDataset: (projectId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Dataset>(`/projects/${projectId}/datasets`, {
      method: "POST",
      body: form,
    });
  },
  listDatasetVersions: (datasetId: string) =>
    request<DatasetVersion[]>(`/datasets/${datasetId}/versions`),
  uploadDatasetVersion: (datasetId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<DatasetVersion>(`/datasets/${datasetId}/versions`, {
      method: "POST",
      body: form,
    });
  },
  getDatasetDownloadUrl: (datasetId: string, versionNumber: number) =>
    `${API_BASE_URL}/datasets/${datasetId}/versions/${versionNumber}/download`,

  // Profiling
  runProfiling: (datasetId: string, versionNumber: number) =>
    request<ProfilingRunDetail>(
      `/datasets/${datasetId}/versions/${versionNumber}/profile`,
      { method: "POST" }
    ),
  listProfilingRuns: (datasetId: string, versionNumber: number) =>
    request<ProfilingRunSummary[]>(
      `/datasets/${datasetId}/versions/${versionNumber}/profiles`
    ),
  getProfilingRun: (runId: string) =>
    request<ProfilingRunDetail>(`/profiling-runs/${runId}`),

  // Preprocessing
  runPreprocessing: (
    datasetId: string,
    versionNumber: number,
    config: Record<string, unknown>
  ) =>
    request<PreprocessingRun>(
      `/datasets/${datasetId}/versions/${versionNumber}/preprocess`,
      { method: "POST", body: JSON.stringify(config) }
    ),
  listPreprocessingRuns: (datasetId: string, versionNumber: number) =>
    request<PreprocessingRun[]>(
      `/datasets/${datasetId}/versions/${versionNumber}/preprocessing-runs`
    ),
  getPreprocessingDownloadUrl: (runId: string) =>
    `${API_BASE_URL}/preprocessing-runs/${runId}/download`,

  // Synthesis
  listAlgorithms: () => request<AlgorithmInfo[]>("/synthesis/algorithms"),
  runSynthesis: (
    datasetId: string,
    versionNumber: number,
    payload: {
      algorithm: string;
      num_rows: number;
      random_seed?: number | null;
      parameters: Record<string, unknown>;
      output_format: "parquet" | "csv";
    }
  ) =>
    request<SynthesisRun>(
      `/datasets/${datasetId}/versions/${versionNumber}/synthesize`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  listAllSynthesisRuns: () => request<SynthesisRun[]>("/synthesis-runs"),
  listVersionSynthesisRuns: (datasetId: string, versionNumber: number) =>
    request<SynthesisRun[]>(
      `/datasets/${datasetId}/versions/${versionNumber}/synthesis-runs`
    ),
  getSynthesisRun: (runId: string) =>
    request<SynthesisRun>(`/synthesis-runs/${runId}`),
  getSynthesisDownloadUrl: (runId: string) =>
    `${API_BASE_URL}/synthesis-runs/${runId}/download`,

  // Evaluation
  runEvaluation: (synthesisRunId: string) =>
    request<EvaluationRun>(`/synthesis-runs/${synthesisRunId}/evaluate`, {
      method: "POST",
    }),
  listAllEvaluationRuns: () => request<EvaluationRun[]>("/evaluation-runs"),
  listSynthesisEvaluations: (synthesisRunId: string) =>
    request<EvaluationRun[]>(`/synthesis-runs/${synthesisRunId}/evaluations`),
  getEvaluationRun: (evaluationId: string) =>
    request<EvaluationRun>(`/evaluation-runs/${evaluationId}`),

  // Downstream ML Utility (TSTR vs TRTR)
  runUtilityEvaluation: (
    synthesisRunId: string,
    payload: {
      target_column: string;
      task_type?: "auto" | "classification" | "regression";
      model_family?: "random_forest" | "linear";
      test_size?: number;
      random_seed?: number;
      n_splits?: number;
      seeds?: number[] | null;
    }
  ) =>
    request<UtilityEvaluationRun>(
      `/synthesis-runs/${synthesisRunId}/evaluate-utility`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  listAllUtilityRuns: () => request<UtilityEvaluationRun[]>("/utility-runs"),
  getUtilityRun: (utilityId: string) =>
    request<UtilityEvaluationRun>(`/utility-runs/${utilityId}`),

  // Privacy Attacks & Leakage Evaluation
  runPrivacyEvaluation: (
    synthesisRunId: string,
    payload: {
      sensitive_columns?: string[] | null;
      quasi_identifier_columns?: string[] | null;
      holdout_ratio?: number;
      nn_distance_threshold?: number;
      random_seed?: number;
    }
  ) =>
    request<PrivacyEvaluationRun>(
      `/synthesis-runs/${synthesisRunId}/evaluate-privacy`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  listAllPrivacyRuns: () => request<PrivacyEvaluationRun[]>("/privacy-runs"),
  getPrivacyRun: (privacyId: string) =>
    request<PrivacyEvaluationRun>(`/privacy-runs/${privacyId}`),

  // Experiment Comparison & Pareto Trade-off
  compareExperiments: (
    datasetId: string,
    versionNumber: number,
    params?: { privacy_axis?: string; algorithm?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.privacy_axis) qs.set("privacy_axis", params.privacy_axis);
    if (params?.algorithm) qs.set("algorithm", params.algorithm);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ComparisonResponse>(
      `/datasets/${datasetId}/versions/${versionNumber}/compare${suffix}`
    );
  },

  // Differential Privacy Studio
  runDPSynthesis: (
    datasetId: string,
    versionNumber: number,
    payload: {
      num_rows: number;
      target_epsilon: number;
      delta: number;
      max_grad_norm: number;
      epochs: number;
      batch_size: number;
      numerical_bounds: Record<string, [number, number]>;
      categorical_vocabularies: Record<string, string[]>;
      output_format: "parquet" | "csv";
      max_cumulative_epsilon?: number | null;
      idempotency_key?: string | null;
    }
  ) =>
    request<DPSynthesisRun>(
      `/datasets/${datasetId}/versions/${versionNumber}/synthesize-dp`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  getDPBudget: (datasetId: string, versionNumber: number) =>
    request<DPDatasetVersionBudget>(
      `/datasets/${datasetId}/versions/${versionNumber}/dp-budget`
    ),
  listDPRuns: () => request<DPSynthesisRun[]>("/dp-runs"),
  getDPDownloadUrl: (runId: string) => `${API_BASE_URL}/dp-runs/${runId}/download`,

  // Background Jobs
  submitSynthesisJob: (
    payload: {
      dataset_id: string;
      version_number: number;
      organization_id?: string;
      algorithm: string;
      num_rows: number;
      random_seed?: number | null;
      parameters?: Record<string, unknown>;
      output_format?: "parquet" | "csv";
    },
    idempotencyKey?: string | null
  ) =>
    request<JobSubmitResponse>("/jobs/synthesis", {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),
  submitDPSynthesisJob: (
    payload: {
      dataset_id: string;
      version_number: number;
      organization_id?: string;
      num_rows: number;
      target_epsilon: number;
      delta: number;
      max_grad_norm: number;
      epochs: number;
      batch_size: number;
      learning_rate?: number;
      latent_dim?: number;
      random_seed?: number;
      secure_mode?: boolean;
      numerical_bounds: Record<string, [number, number]>;
      categorical_vocabularies: Record<string, string[]>;
      exclude_identifiers?: boolean;
      output_format: "parquet" | "csv";
      max_cumulative_epsilon?: number | null;
      idempotency_key?: string | null;
    },
    idempotencyKey?: string | null
  ) =>
    request<JobSubmitResponse>("/jobs/dp-synthesis", {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),
  submitEvaluationJob: (
    payload: {
      synthesis_run_id: string;
      evaluation_type: "fidelity" | "utility" | "privacy";
      organization_id?: string;
      configuration?: Record<string, unknown>;
    },
    idempotencyKey?: string | null
  ) =>
    request<JobSubmitResponse>("/jobs/evaluation", {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),
  listJobs: (params?: {
    job_type?: string;
    status?: string;
    dataset_id?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.job_type) qs.set("job_type", params.job_type);
    if (params?.status) qs.set("status", params.status);
    if (params?.dataset_id) qs.set("dataset_id", params.dataset_id);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<BackgroundJob[]>(`/jobs${suffix}`);
  },
  getJobStatus: (jobId: string) => request<BackgroundJob>(`/jobs/${jobId}`),

  // MLOps Monitoring & Experiments
  getMLOpsStatus: () => request<MLOpsStatus>("/mlops/status"),
  listMLflowExperiments: (limit = 50) =>
    request<MLflowExperimentsResponse>(`/mlops/experiments?limit=${limit}`),
};
