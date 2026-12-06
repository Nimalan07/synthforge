"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  FolderKanban,
  HardDrive,
  Info,
  Loader2,
  Plus,
  Upload,
  XCircle,
} from "lucide-react";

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
  const [fileInputKey, setFileInputKey] = useState(0);

  async function handleUpload(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    if (!selectedProjectId || !file) return;

    setUploading(true);
    setUploadError(null);
    setUploadSuccess(null);

    try {
      const created = await api.uploadDataset(selectedProjectId, file);

      setUploadSuccess(
        `Successfully uploaded "${created.original_filename}" (${created.row_count} rows).`
      );

      setFile(null);
      setFileInputKey((previous) => previous + 1);

      await refresh();
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : "Upload failed"
      );
    } finally {
      setUploading(false);
    }
  }

  return (
    <DashboardLayout
      title="Datasets"
      subtitle="Upload, inspect, profile, and manage your datasets."
    >
      <div className="space-y-6">
        {/* Project selection */}
        <section className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:flex-row sm:items-center">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
              <FolderKanban className="h-5 w-5" />
            </div>

            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Active Project
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                Select the project where your datasets will be stored.
              </p>
            </div>
          </div>

          {projects.length === 0 ? (
            <Link
              href="/settings"
              className="inline-flex items-center gap-2 rounded-lg bg-blue-50 px-4 py-2.5 text-sm font-medium text-blue-700 transition-colors hover:bg-blue-100"
            >
              Create a project
              <ArrowRight className="h-4 w-4" />
            </Link>
          ) : (
            <select
              value={selectedProjectId ?? ""}
              onChange={(e) => void selectProject(e.target.value)}
              disabled={uploading}
              aria-label="Select active project"
              className="w-full rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 outline-none transition focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:opacity-60 sm:w-64"
            >
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          )}
        </section>

        {/* Upload section */}
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-100 px-5 py-4 sm:px-6">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                <Upload className="h-5 w-5" />
              </div>

              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Upload Dataset
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  Add a CSV or Parquet file to your selected project.
                </p>
              </div>
            </div>
          </div>

          <form onSubmit={handleUpload} className="p-5 sm:p-6">
            <label
              htmlFor="dataset-file"
              className={`group flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-5 py-9 text-center transition-colors ${
                file
                  ? "border-blue-300 bg-blue-50/50"
                  : "border-slate-300 bg-slate-50/60 hover:border-blue-300 hover:bg-blue-50/40"
              }`}
            >
              <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-white text-blue-600 shadow-sm ring-1 ring-slate-200 transition-transform group-hover:scale-105">
                <FileSpreadsheet className="h-7 w-7" />
              </div>

              {file ? (
                <>
                  <p className="mt-4 max-w-full truncate text-sm font-semibold text-slate-900">
                    {file.name}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    {formatBytes(file.size)} · Ready to upload
                  </p>
                  <span className="mt-3 text-xs font-medium text-blue-600">
                    Choose a different file
                  </span>
                </>
              ) : (
                <>
                  <p className="mt-4 text-sm font-semibold text-slate-900">
                    Choose a file to upload
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Click here to browse your files
                  </p>
                  <span className="mt-3 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600">
                    Browse files
                  </span>
                </>
              )}

              <input
                key={fileInputKey}
                id="dataset-file"
                type="file"
                accept=".csv,.parquet"
                disabled={uploading}
                onChange={(e) =>
                  setFile(e.target.files?.[0] ?? null)
                }
                className="sr-only"
              />
            </label>

            <div className="mt-4 flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
              <div className="flex items-start gap-2 text-xs text-slate-500">
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                <p>
                  Supported formats: CSV and Parquet. Select a project
                  before uploading.
                </p>
              </div>

              <button
                type="submit"
                disabled={
                  !file ||
                  !selectedProjectId ||
                  uploading ||
                  projects.length === 0
                }
                className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {uploading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Uploading...
                  </>
                ) : (
                  <>
                    <Upload className="h-4 w-4" />
                    Upload Dataset
                  </>
                )}
              </button>
            </div>

            {uploadError && (
              <div
                role="alert"
                className="mt-4 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700"
              >
                <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <p>{uploadError}</p>
              </div>
            )}

            {uploadSuccess && (
              <div
                role="status"
                className="mt-4 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700"
              >
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <p>{uploadSuccess}</p>
              </div>
            )}
          </form>
        </section>

        {/* Dataset loading error */}
        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
          >
            <p className="font-semibold">Unable to load datasets</p>
            <p className="mt-1">{error}</p>
          </div>
        )}

        {/* Dataset list */}
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="flex flex-col justify-between gap-3 border-b border-slate-100 px-5 py-4 sm:flex-row sm:items-center sm:px-6">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Uploaded Datasets
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                Browse and inspect datasets in your selected project.
              </p>
            </div>

            <div className="inline-flex w-fit items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-600">
              <Database className="h-3.5 w-3.5" />
              {loading ? "Loading..." : `${datasets.length} datasets`}
            </div>
          </div>

          {loading ? (
            <div className="space-y-4 p-6">
              {[1, 2, 3, 4].map((item) => (
                <div
                  key={item}
                  className="flex animate-pulse items-center gap-4"
                >
                  <div className="h-10 w-10 rounded-xl bg-slate-100" />
                  <div className="flex-1 space-y-2">
                    <div className="h-3 w-1/3 rounded bg-slate-100" />
                    <div className="h-2.5 w-1/2 rounded bg-slate-100" />
                  </div>
                  <div className="h-8 w-16 rounded-lg bg-slate-100" />
                </div>
              ))}
            </div>
          ) : projects.length === 0 ? (
            <div className="px-5 py-12 text-center">
              <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-blue-50 text-blue-600">
                <FolderKanban className="h-7 w-7" />
              </div>

              <h3 className="mt-4 text-sm font-semibold text-slate-900">
                No project selected
              </h3>

              <p className="mx-auto mt-1 max-w-sm text-xs leading-5 text-slate-500">
                Create a workspace and project in Settings before
                uploading datasets.
              </p>

              <Link
                href="/settings"
                className="mt-4 inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
              >
                <Plus className="h-3.5 w-3.5" />
                Go to Settings
              </Link>
            </div>
          ) : datasets.length === 0 ? (
            <div className="px-5 py-12 text-center">
              <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-100 text-slate-500">
                <Database className="h-7 w-7" />
              </div>

              <h3 className="mt-4 text-sm font-semibold text-slate-900">
                No datasets found
              </h3>

              <p className="mx-auto mt-1 max-w-sm text-xs leading-5 text-slate-500">
                This project does not have any datasets yet. Upload
                your first CSV or Parquet file to get started.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[850px] text-left text-sm">
                <thead className="border-b border-slate-100 bg-slate-50/80">
                  <tr className="text-xs font-medium uppercase tracking-wide text-slate-500">
                    <th className="px-6 py-4">Dataset</th>
                    <th className="px-4 py-4">Format</th>
                    <th className="px-4 py-4">Rows</th>
                    <th className="px-4 py-4">Columns</th>
                    <th className="px-4 py-4">File Size</th>
                    <th className="px-4 py-4">Uploaded</th>
                    <th className="px-6 py-4 text-right">Action</th>
                  </tr>
                </thead>

                <tbody className="divide-y divide-slate-100">
                  {datasets.map((dataset) => (
                    <tr
                      key={dataset.id}
                      className="transition-colors hover:bg-slate-50/80"
                    >
                      <td className="px-6 py-4">
                        <div className="flex min-w-0 items-center gap-3">
                          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
                            <FileSpreadsheet className="h-5 w-5" />
                          </div>

                          <div className="min-w-0">
                            <p className="max-w-[240px] truncate text-sm font-semibold text-slate-900">
                              {dataset.name}
                            </p>
                            <p className="mt-1 text-xs text-slate-400">
                              Dataset
                            </p>
                          </div>
                        </div>
                      </td>

                      <td className="px-4 py-4">
                        <span className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold uppercase text-slate-600">
                          {dataset.file_format}
                        </span>
                      </td>

                      <td className="px-4 py-4 tabular-nums text-slate-600">
                        {dataset.row_count ?? "—"}
                      </td>

                      <td className="px-4 py-4 tabular-nums text-slate-600">
                        {dataset.column_count ?? "—"}
                      </td>

                      <td className="px-4 py-4 whitespace-nowrap text-slate-600">
                        <span className="inline-flex items-center gap-1.5">
                          <HardDrive className="h-3.5 w-3.5 text-slate-400" />
                          {formatBytes(dataset.file_size_bytes)}
                        </span>
                      </td>

                      <td className="px-4 py-4 whitespace-nowrap text-xs text-slate-500">
                        {formatDate(dataset.created_at)}
                      </td>

                      <td className="px-6 py-4 text-right">
                        <Link
                          href={`/datasets/${dataset.id}`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                        >
                          Inspect
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {!loading && datasets.length > 0 && (
            <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50/50 px-5 py-3">
              <p className="text-xs text-slate-500">
                Showing {datasets.length} dataset
                {datasets.length !== 1 ? "s" : ""}
              </p>
              <span className="inline-flex items-center gap-1.5 text-xs text-slate-500">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                Data loaded
              </span>
            </div>
          )}
        </section>
      </div>
    </DashboardLayout>
  );
}
