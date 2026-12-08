"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { api } from "@/lib/api";
import type { Organization, Project, User } from "@/lib/types";

export default function SettingsPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [ownerUserId, setOwnerUserId] = useState("");
  const [projectName, setProjectName] = useState("");
  const [projectOrgId, setProjectOrgId] = useState("");

  const refresh = useCallback(async () => {
    setError(null);
    try {
      const [u, o] = await Promise.all([
        api.listUsers(),
        api.listOrganizations(),
      ]);
      setUsers(u);
      setOrgs(o);
      if (u.length > 0) setOwnerUserId((prev) => prev || u[0].id);
      if (o.length > 0) setProjectOrgId((prev) => prev || o[0].id);

      const allProjs: Project[] = [];
      for (const org of o) {
        const ps = await api.listProjects(org.id);
        allProjs.push(...ps);
      }
      setProjects(allProjs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workspace");
    }
  }, []);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) {
        return refresh();
      }
      return undefined;
    });
    return () => {
      active = false;
    };
  }, [refresh]);

  async function handleCreateUser(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    try {
      const u = await api.createUser({ email, display_name: displayName });
      setEmail("");
      setDisplayName("");
      setOwnerUserId(u.id);
      setMessage(`Created user ${u.email}`);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    }
  }

  async function handleCreateOrg(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    try {
      const o = await api.createOrganization({
        name: orgName,
        owner_user_id: ownerUserId,
      });
      setOrgName("");
      setProjectOrgId(o.id);
      setMessage(`Created organization ${o.name}`);
      await refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create organization"
      );
    }
  }

  async function handleCreateProject(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    try {
      const p = await api.createProject(projectOrgId, { name: projectName });
      setProjectName("");
      setMessage(`Created project ${p.name}`);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project");
    }
  }

  return (
    <DashboardLayout
      title="Workspace & Settings"
      subtitle={`API Endpoint: ${api.baseUrl}`}
    >
      {error && (
        <div className="mb-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}
      {message && (
        <div className="mb-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-300">
          {message}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handleCreateUser}
          className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3"
        >
          <h2 className="text-sm font-semibold text-white">1. Create User</h2>
          <input
            type="email"
            required
            placeholder="admin@synthforge.dev"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <input
            type="text"
            required
            placeholder="Display Name"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <button
            type="submit"
            className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
          >
            Create User
          </button>
          <div className="pt-2 text-xs text-slate-400">
            Users: {users.length}
          </div>
        </form>

        <form
          onSubmit={handleCreateOrg}
          className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3"
        >
          <h2 className="text-sm font-semibold text-white">
            2. Create Organization
          </h2>
          <input
            type="text"
            required
            placeholder="Organization Name"
            value={orgName}
            onChange={(e) => setOrgName(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <select
            value={ownerUserId}
            onChange={(e) => setOwnerUserId(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            {users.map((u) => (
              <option key={u.id} value={u.id}>
                {u.display_name} ({u.email})
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={!ownerUserId}
            className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            Create Organization
          </button>
          <div className="pt-2 text-xs text-slate-400">
            Organizations: {orgs.length}
          </div>
        </form>

        <form
          onSubmit={handleCreateProject}
          className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3"
        >
          <h2 className="text-sm font-semibold text-white">3. Create Project</h2>
          <input
            type="text"
            required
            placeholder="Project Name"
            value={projectName}
            onChange={(e) => setProjectName(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <select
            value={projectOrgId}
            onChange={(e) => setProjectOrgId(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            {orgs.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={!projectOrgId}
            className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            Create Project
          </button>
          <div className="pt-2 text-xs text-slate-400">
            Projects: {projects.length}
          </div>
        </form>
      </div>
    </DashboardLayout>
  );
}
