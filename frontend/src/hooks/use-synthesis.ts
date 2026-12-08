"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { AlgorithmInfo, SynthesisRun } from "@/lib/types";

export function useSynthesis() {
  const [algorithms, setAlgorithms] = useState<AlgorithmInfo[]>([]);
  const [runs, setRuns] = useState<SynthesisRun[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [algos, allRuns] = await Promise.all([
        api.listAlgorithms(),
        api.listAllSynthesisRuns(),
      ]);
      setAlgorithms(algos);
      setRuns(allRuns);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load synthesis data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function loadInitial() {
      try {
        const [algos, allRuns] = await Promise.all([
          api.listAlgorithms(),
          api.listAllSynthesisRuns(),
        ]);
        if (active) {
          setAlgorithms(algos);
          setRuns(allRuns);
          setError(null);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load synthesis data");
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadInitial();
    return () => {
      active = false;
    };
  }, []);

  return { algorithms, runs, loading, error, refresh };
}
