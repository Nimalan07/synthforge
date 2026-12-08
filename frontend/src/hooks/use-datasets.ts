"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Dataset, Organization, Project } from "@/lib/types";

export function useDatasets() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const orgs = await api.listOrganizations();
      setOrganizations(orgs);
      const allProjects: Project[] = [];
      for (const org of orgs) {
        const orgProjects = await api.listProjects(org.id);
        allProjects.push(...orgProjects);
      }
      setProjects(allProjects);

      const targetProjectId =
        selectedProjectId && allProjects.some((p) => p.id === selectedProjectId)
          ? selectedProjectId
          : allProjects[0]?.id || "";
      setSelectedProjectId(targetProjectId);

      if (targetProjectId) {
        const ds = await api.listDatasets(targetProjectId);
        setDatasets(ds);
      } else {
        setDatasets([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load datasets");
    } finally {
      setLoading(false);
    }
  }, [selectedProjectId]);

  useEffect(() => {
    let active = true;
    async function loadInitial() {
      try {
        const orgs = await api.listOrganizations();
        if (!active) return;
        setOrganizations(orgs);
        const allProjects: Project[] = [];
        for (const org of orgs) {
          const orgProjects = await api.listProjects(org.id);
          allProjects.push(...orgProjects);
        }
        if (!active) return;
        setProjects(allProjects);

        const targetProjectId = allProjects[0]?.id || "";
        setSelectedProjectId(targetProjectId);

        if (targetProjectId) {
          const ds = await api.listDatasets(targetProjectId);
          if (active) setDatasets(ds);
        } else {
          setDatasets([]);
        }
        if (active) setError(null);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load datasets");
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

  const selectProject = useCallback(async (projectId: string) => {
    setSelectedProjectId(projectId);
    setLoading(true);
    setError(null);
    try {
      const ds = await api.listDatasets(projectId);
      setDatasets(ds);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load datasets");
    } finally {
      setLoading(false);
    }
  }, []);

  return {
    organizations,
    projects,
    selectedProjectId,
    selectProject,
    datasets,
    loading,
    error,
    refresh: loadWorkspace,
  };
}
