"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { EvaluationRun } from "@/lib/types";

export function useEvaluation(evaluationId?: string) {
  const [evaluation, setEvaluation] = useState<EvaluationRun | null>(null);
  const [evaluations, setEvaluations] = useState<EvaluationRun[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (evaluationId) {
        const data = await api.getEvaluationRun(evaluationId);
        setEvaluation(data);
      } else {
        const list = await api.listAllEvaluationRuns();
        setEvaluations(list);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluation");
    } finally {
      setLoading(false);
    }
  }, [evaluationId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { evaluation, evaluations, loading, error, refresh };
}
