export interface User {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
}

export interface Organization {
  id: string;
  name: string;
  description: string | null;
  created_by_user_id: string;
}

export interface Project {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  status: string;
}

export interface Dataset {
  id: string;
  project_id: string;
  name: string;
  original_filename: string;
  file_format: string;
  file_size_bytes: number;
  row_count: number | null;
  column_count: number | null;
  created_at: string;
}

export interface DatasetVersion {
  id: string;
  dataset_id: string;
  version_number: number;
  original_filename: string;
  file_format: string;
  file_size_bytes: number;
  sha256_hash: string;
  row_count: number;
  column_count: number;
  created_at: string;
}

export interface ProfilingRunSummary {
  id: string;
  dataset_version_id: string;
  status: string;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ProfileReport {
  dimensions: { row_count: number; column_count: number };
  schema: Record<
    string,
    {
      dtype: string;
      inferred_type: string;
      nullable: boolean;
      is_mixed_type: boolean;
    }
  >;
  numerical: Record<
    string,
    {
      count: number;
      mean: number | null;
      median: number | null;
      std: number | null;
      min: number | null;
      max: number | null;
      q1: number | null;
      q3: number | null;
      skewness: number | null;
      kurtosis: number | null;
    }
  >;
  categorical: Record<
    string,
    {
      count: number;
      unique_count: number;
      cardinality_ratio: number;
      most_frequent: { value: string; count: number; percentage: number } | null;
      top_categories: Array<{ value: string; count: number; percentage: number }>;
    }
  >;
  missing: {
    total_cells: number;
    missing_cells: number;
    missing_percentage: number;
    columns: Record<
      string,
      { missing_count: number; missing_percentage: number; non_null_count: number }
    >;
  };
  duplicates: {
    total_rows: number;
    duplicate_rows: number;
    unique_rows: number;
    duplicate_percentage: number;
  };
  pii_warnings: Array<{
    column: string;
    pii_types: string[];
    confidence: string;
    match_ratio: number;
  }>;
  quality: {
    completeness_score: number;
    empty_columns: string[];
    constant_columns: string[];
    mixed_type_columns: string[];
    high_missing_columns: string[];
    duplicate_row_count: number;
    warnings: string[];
  };
}

export interface ProfilingRunDetail extends ProfilingRunSummary {
  report: ProfileReport | null;
}

export interface PreprocessingRun {
  id: string;
  dataset_version_id: string;
  status: string;
  config: Record<string, unknown>;
  report: {
    row_count_before: number;
    row_count_after: number;
    column_count_before: number;
    column_count_after: number;
    output_format: string;
    output_file_size_bytes: number;
    steps: Record<string, unknown>;
  } | null;
  output_format: string | null;
  output_file_size_bytes: number | null;
  row_count: number | null;
  column_count: number | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface AlgorithmInfo {
  name: string;
  display_name: string;
  status: string;
  description: string;
  privacy_notice: string;
}

export interface SynthesisRun {
  id: string;
  dataset_version_id: string;
  algorithm: string;
  status: string;
  configuration: Record<string, unknown>;
  requested_rows: number;
  generated_rows: number | null;
  artifact_format: string | null;
  privacy_notice: string | null;
  run_metadata: Record<string, unknown> | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface EvaluationRun {
  id: string;
  synthesis_run_id: string;
  status: string;
  overall_score: number | null;
  metrics: {
    numerical_similarity: number | null;
    categorical_similarity: number | null;
    correlation_similarity: number | null;
    missingness_similarity: number | null;
  } | null;
  results: {
    overall_score: number;
    applied_weights: Record<string, number>;
    excluded_components: string[];
    warnings: string[];
    privacy_notice: string;
    details: {
      numerical: {
        applicable: boolean;
        score: number | null;
        columns: Record<
          string,
          {
            ks_statistic: number;
            ks_similarity: number;
            wasserstein_distance: number;
            wasserstein_similarity: number;
            real_mean: number;
            synthetic_mean: number;
            real_std: number;
            synthetic_std: number;
            score: number;
          }
        >;
      };
      categorical: {
        applicable: boolean;
        score: number | null;
        columns: Record<
          string,
          {
            tvd: number;
            tvd_similarity: number;
            category_coverage: number;
            missing_categories: string[];
            unseen_categories: string[];
            real_frequencies: Record<string, number>;
            synthetic_frequencies: Record<string, number>;
            score: number;
          }
        >;
      };
      correlation: {
        applicable: boolean;
        score: number | null;
        compared_pairs: number;
        mean_absolute_difference: number | null;
      };
      missingness: {
        applicable: boolean;
        score: number | null;
        columns: Record<
          string,
          {
            real_missing_pct: number;
            synthetic_missing_pct: number;
            abs_difference_pct: number;
          }
        >;
      };
    };
  } | null;
  privacy_notice: string;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}


export interface UtilityMetricStats {
  mean: number;
  std: number | null;
  min: number;
  max: number;
  iqr: number;
  valid_splits: number;
}

export interface UtilityPairedDiffStats extends UtilityMetricStats {
  metric: string;
  definition: string;
}

export interface UtilitySplitRun {
  seed: number;
  trtr_primary: number;
  tstr_primary: number;
  paired_diff: number;
  tstr_to_trtr_ratio: number;
  utility_score: number;
  real_test_rows: number;
  trtr: Record<string, number | Record<string, number> | null>;
  tstr: Record<string, number | Record<string, number> | null>;
  missing_synthetic_classes?: string[];
}

export interface UtilityFailedSplit {
  seed: number;
  error: string;
}

export interface UtilityRepeatedEvaluation {
  n_splits_requested: number;
  n_splits_succeeded: number;
  n_splits_failed: number;
  seeds_requested: number[];
  seeds_succeeded: number[];
  stability_label: string;
  stability_methodology?: string;
  win_rate: number;
  near_parity_rate: number;
  utility_score_stats: UtilityMetricStats;
  ratio_stats: UtilityMetricStats;
  paired_diff_stats: UtilityPairedDiffStats;
  r2_diff_stats?: UtilityMetricStats | null;
  trtr_stats: Record<string, UtilityMetricStats>;
  tstr_stats: Record<string, UtilityMetricStats>;
  missing_synthetic_classes_union?: string[];
  splits_with_missing_classes?: number;
  per_split_runs: UtilitySplitRun[];
  failed_splits: UtilityFailedSplit[];
  statistical_limitations: string[];
}

export interface UtilityEvaluationRun {
  id: string;
  synthesis_run_id: string;
  target_column: string;
  task_type: string;
  model_family: string;
  status: string;
  utility_score: number | null;
  tstr_to_trtr_ratio: number | null;
  results: {
    target_column: string;
    task_type: string;
    model_family: string;
    feature_columns: string[];
    real_train_rows: number;
    real_test_rows: number;
    synthetic_train_rows: number;
    real_test_class_distribution?: Record<string, number> | null;
    class_balance_summary?: {
      num_classes: number;
      min_class_count: number;
      max_class_proportion: number;
      all_classes_in_test: boolean;
      all_test_classes_in_train: boolean;
      missing_synthetic_classes: string[];
    } | null;
    evaluation_confidence?: string;
    reliability_warning?: string | null;
    trtr: Record<string, number | Record<string, number> | null>;
    tstr: Record<string, number | Record<string, number> | null>;
    primary_metric: string;
    tstr_to_trtr_ratio: number;
    utility_score: number;
    privacy_notice: string;
    repeated_evaluation?: UtilityRepeatedEvaluation;
  } | null;
  privacy_notice: string;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}


export interface PrivacyEvaluationRun {
  id: string;
  synthesis_run_id: string;
  status: string;
  configuration: Record<string, unknown>;
  risk_indicators: Record<string, string> | null;
  results: {
    common_columns: string[];
    risk_indicators: Record<string, string>;
    membership_inference: {
      applicable: boolean;
      risk_indicator?: string;
      attack_accuracy?: number;
      roc_auc?: number;
      attack_advantage?: number;
      calibrated_threshold?: number;
      sample_sizes?: Record<string, number>;
      assumptions?: string;
      reason?: string;
    };
    nearest_neighbor: {
      applicable: boolean;
      risk_indicator?: string;
      exact_match_count?: number;
      exact_match_rate?: number;
      close_match_count?: number;
      close_match_rate?: number;
      min_dcr?: number;
      median_dcr?: number;
      dcr_split_ratio?: number;
      note?: string;
      reason?: string;
    };
    attribute_inference: {
      applicable: boolean;
      reason?: string;
      attributes: Record<
        string,
        {
          applicable: boolean;
          task_type?: string;
          metric?: string;
          attack_score?: number;
          baseline_score?: number;
          inference_advantage?: number;
          risk_indicator?: string;
          reason?: string;
        }
      >;
    };
    limitations: string[];
    privacy_notice: string;
  } | null;
  privacy_notice: string;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}


export interface ExperimentComparisonItem {
  synthesis_run_id: string;
  dataset_version_id: string;
  algorithm: string;
  requested_rows: number;
  generated_rows: number | null;
  configuration: Record<string, unknown>;
  created_at: string;
  fidelity: {
    evaluation_id: string;
    overall_score: number | null;
    numerical_similarity: number | null;
    categorical_similarity: number | null;
    correlation_similarity: number | null;
    missingness_similarity: number | null;
  } | null;
  utility: {
    utility_id: string;
    utility_score: number | null;
    tstr_to_trtr_ratio: number | null;
    task_type: string;
    target_column: string;
    model_family: string;
  } | null;
  privacy: {
    privacy_id: string;
    risk_indicators: Record<string, string> | null;
    mia_roc_auc: number | null;
    mia_advantage: number | null;
    nn_exact_match_rate: number | null;
    nn_close_match_rate: number | null;
    nn_min_dcr: number | null;
    attr_max_advantage: number | null;
  } | null;
  selected_privacy_risk: number | null;
  is_complete_for_tradeoff: boolean;
  is_pareto_optimal: boolean;
  dominated_by: string[];
}

export interface ComparisonResponse {
  dataset_id: string;
  version_number: number;
  dataset_version_id: string;
  privacy_axis: string;
  privacy_axis_label: string;
  supported_privacy_axes: Record<string, string>;
  total_runs: number;
  comparable_runs: number;
  pareto_frontier_ids: string[];
  items: ExperimentComparisonItem[];
  warnings: string[];
  privacy_notice: string;
}


export interface DPSynthesisRun {
  id: string;
  dataset_version_id: string;
  algorithm: string;
  status: string;
  dp_status: string;
  configuration: Record<string, unknown>;
  requested_epsilon: number;
  achieved_epsilon: number | null;
  delta: number;
  noise_multiplier: number | null;
  max_grad_norm: number;
  training_steps: number | null;
  requested_rows: number;
  generated_rows: number | null;
  artifact_format: string | null;
  accountant_metadata: Record<string, unknown> | null;
  assumptions: string[] | null;
  error_message: string | null;
  idempotency_key?: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}


export interface DPDatasetVersionBudget {
  dataset_id: string;
  dataset_version_id: string;
  version_number: number;
  successful_releases: number;
  pending_reservations: number;
  reserved_epsilon: number;
  cumulative_epsilon: number | null;
  cumulative_delta: number | null;
  composition_method:
    | "none"
    | "opacus_rdp_replay"
    | "sequential_basic_fallback"
    | "unavailable";
  accountant_compatible: boolean;
  reliable: boolean;
  assumptions: string[];
  warnings: string[];
}


export interface BackgroundJob {
  job_id: string;
  celery_task_id: string | null;
  job_type: "synthesis" | "dp_synthesis" | "evaluation" | string;
  evaluation_type: "fidelity" | "utility" | "privacy" | null;
  status: "queued" | "running" | "completed" | "failed" | string;
  progress: number | null;
  current_stage: string | null;
  retry_count: number;
  idempotency_key: string | null;
  result: Record<string, unknown> | null;
  error_message: string | null;
  user_id: string | null;
  organization_id: string | null;
  project_id: string | null;
  dataset_id: string;
  dataset_version_id: string;
  synthesis_run_id: string | null;
  dp_synthesis_run_id: string | null;
  evaluation_run_id: string | null;
  utility_evaluation_run_id: string | null;
  privacy_evaluation_run_id: string | null;
  created_at: string;
  started_at: string | null;
  last_heartbeat_at: string | null;
  completed_at: string | null;
}

export interface JobSubmitResponse {
  job_id: string;
  celery_task_id: string | null;
  job_type: string;
  evaluation_type: string | null;
  dp_synthesis_run_id?: string | null;
  status: string;
}

export interface MLOpsStatus {
  api: string;
  database: string;
  redis: string;
  celery_workers: number;
  prometheus: string;
  grafana: string;
  mlflow: string;
  links: {
    grafana_dashboard: string;
    prometheus: string;
    mlflow: string;
  };
}

export interface MLflowExperimentRun {
  run_id: string;
  run_name: string;
  algorithm: string;
  status: string;
  is_differentially_private: boolean;
  dp_status: string | null;
  parameters: Record<string, string>;
  fidelity_metrics: Record<string, number | null>;
  utility_metrics: Record<string, number | null>;
  privacy_metrics: Record<string, number | null>;
  dp_accountant: {
    dp_status: string | null;
    requested_epsilon: string | null;
    achieved_epsilon: number | null;
    delta: string | null;
    max_grad_norm: string | null;
    noise_multiplier: number | null;
    sample_rate: number | null;
    training_steps: number | null;
    accountant_type: string | null;
    secure_rng: string | null;
  } | null;
  duration_seconds: number | null;
  start_time: number | null;
  end_time: number | null;
}

export interface MLflowExperimentsResponse {
  available: boolean;
  experiment_name: string;
  runs: MLflowExperimentRun[];
}
