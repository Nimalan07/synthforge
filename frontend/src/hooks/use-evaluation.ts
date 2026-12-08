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
    let active = true;
    async function loadInitial() {
      try {
        if (evaluationId) {
          const data = await api.getEvaluationRun(evaluationId);
          if (active) {
            setEvaluation(data);
            setError(null);
          }
        } else {
          const list = await api.listAllEvaluationRuns();
          if (active) {
            setEvaluations(list);
            setError(null);
          }
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load evaluation");
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadInitial();
    return () => {
      active = false;
    };
  }, [evaluationId]);

  return { evaluation, evaluations, loading, error, refresh };
}
