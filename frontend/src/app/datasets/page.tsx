"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { FileSpreadsheet, Upload } from "lucide-react";
import { DashboardLayout } from "@/components/layout/dashboard-layout";
import { useDatasets } from "@/hooks/use-datasets";
import { api } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/utils";

export default function DatasetsPage() {
  const {
    projects,
    selectedProjectId,
    selectProject,
    datasets,
    loading,
    error,
    refresh,
  } = useDatasets();

  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!selectedProjectId || !file) return;
    setUploading(true);
    setUploadError(null);
    setUploadSuccess(null);
    try {
      const created = await api.uploadDataset(selectedProjectId, file);
      setUploadSuccess(`Uploaded "${created.original_filename}" (${created.row_count} rows).`);
      setFile(null);
      await refresh();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  return (
    <DashboardLayout
      title="Datasets"
      subtitle="Upload CSV or Parquet datasets, inspect versions, profile, and preprocess"
    >
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex items-center gap-3">
          <label className="text-xs font-medium uppercase tracking-wider text-slate-400">
            Active Project
          </label>
          {projects.length === 0 ? (
            <Link
              href="/settings"
              className="text-xs font-medium text-emerald-400 underline"
            >
              Create a workspace &amp; project in Settings first
            </Link>
          ) : (
            <select
              value={selectedProjectId}
              onChange={(e) => void selectProject(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {/* Upload card */}
      <form
        onSubmit={handleUpload}
        className="mb-6 rounded-xl border border-slate-800 bg-slate-900/70 p-5"
      >
        <h2 className="text-sm font-semibold text-white">
          Upload New Dataset (CSV / Parquet)
        </h2>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <input
            type="file"
            accept=".csv,.parquet"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            className="block text-sm text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-slate-200 hover:file:bg-slate-700"
          />
          <button
            type="submit"
            disabled={!file || !selectedProjectId || uploading}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            {uploading ? "Uploading..." : "Upload Dataset"}
          </button>
        </div>
        {uploadError && (
          <p className="mt-3 text-xs text-rose-400">{uploadError}</p>
        )}
        {uploadSuccess && (
          <p className="mt-3 text-xs text-emerald-400">{uploadSuccess}</p>
        )}
      </form>

      {error && (
        <div className="mb-6 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {/* Dataset table */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-white">Uploaded Datasets</h2>
        </div>

        {loading ? (
          <p className="p-6 text-sm text-slate-400">Loading datasets...</p>
        ) : datasets.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">
            No datasets found in this project.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 bg-slate-950/60 text-xs uppercase text-slate-400">
                <tr>
                  <th className="px-5 py-3">Name</th>
                  <th className="px-5 py-3">Format</th>
                  <th className="px-5 py-3">Rows</th>
                  <th className="px-5 py-3">Columns</th>
                  <th className="px-5 py-3">Size</th>
                  <th className="px-5 py-3">Uploaded</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {datasets.map((ds) => (
                  <tr key={ds.id} className="hover:bg-slate-800/30">
                    <td className="px-5 py-3 font-medium text-white">
                      <div className="flex items-center gap-2">
                        <FileSpreadsheet className="h-4 w-4 text-emerald-400" />
                        <span>{ds.name}</span>
                      </div>
                    </td>
                    <td className="px-5 py-3 uppercase text-xs text-slate-300">
                      {ds.file_format}
                    </td>
                    <td className="px-5 py-3 text-slate-300">
                      {ds.row_count ?? "—"}
                    </td>
                    <td className="px-5 py-3 text-slate-300">
                      {ds.column_count ?? "—"}
                    </td>
                    <td className="px-5 py-3 text-slate-300">
                      {formatBytes(ds.file_size_bytes)}
                    </td>
                    <td className="px-5 py-3 text-xs text-slate-400">
                      {formatDate(ds.created_at)}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <Link
                        href={`/datasets/${ds.id}`}
                        className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1 text-xs font-medium text-slate-100 hover:bg-slate-700"
                      >
                        Inspect
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
