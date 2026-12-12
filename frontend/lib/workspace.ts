"use client";

import { useCallback, useEffect, useState } from "react";

export type Source = {
  document_id: string;
  name: string;
  canonical_url: string | null;
  original_filename: string | null;
  created_at: string;
  source_type: string;
  active_version: string | null;
  active_version_id: string | null;
};

export type Version = {
  version_id: string;
  version: string;
  title: string | null;
  filename: string;
  status: string;
  created_at: string;
};

export type Job = {
  job_id: string;
  document_id: string | null;
  version_id: string | null;
  operation: string;
  state: string;
  progress: number;
  error: string | null;
  result: { reason?: string; document_id?: string; requires_confirmation?: boolean } | null;
};

export type Target = {
  document_id: string;
  version_id: string | null;
  tab: "Original" | "Markdown" | "Chunks" | "Versions";
  page: number | null;
  section_id: string | null;
};

export type Citation = {
  citation_id: string;
  status: string;
  link?: string | null;
  document_id?: string;
  version_id?: string;
  section_id?: string | null;
  page_start?: number | null;
  quoted_text?: string;
  node_id?: string | null;
  document_title?: string;
  version_label?: string;
  chunk_text?: string;
};

export type Activity = {
  name: string;
  arguments: Record<string, unknown>;
  result_chars?: number;
  summary?: string;
  latency_ms?: number;
};

export const kbId = "default";

export function apiUrl(path: string, query: Record<string, string> = {}) {
  return `/api/workspace/${path}?${new URLSearchParams({ kb_id: kbId, ...query })}`;
}

export function documentUrl(documentId: string, resource: string, versionId?: string | null, query = {}) {
  return apiUrl(`documents/${encodeURIComponent(documentId)}/${resource}`,
    { ...query, ...(versionId ? { version_id: versionId } : {}) });
}

export async function readResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(typeof payload?.detail === "string" ? payload.detail : `Request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export function api<T>(path: string, options?: RequestInit) {
  return fetch(apiUrl(path), options).then(readResponse<T>);
}

export function postJson<T>(path: string, data?: object, method = "POST") {
  return api<T>(path, { method, headers: { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data) });
}

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : "The request could not be completed.";
}

export function useResource<T>(url: string | null, revision: string | number = 0) {
  const [result, setResult] = useState<{ url: string; data?: T; error?: string }>();
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => setAttempt(count => count + 1), []);
  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    fetch(url, { signal: controller.signal }).then(readResponse<T>).then(data => {
      if (!controller.signal.aborted) setResult({ url, data });
    }).catch(error => {
      if (!controller.signal.aborted) setResult({ url, error: errorText(error) });
    });
    return () => controller.abort();
  }, [url, attempt, revision]);
  const current = result?.url === url ? result : undefined;
  return { ...current, loading: Boolean(url && !current), reload };
}

export function isPending(job: Job) {
  return !["Ready", "Failed", "Skipped"].includes(job.state);
}

export function useJobs() {
  const { data, error, loading, reload } = useResource<Job[]>(apiUrl("jobs"));
  const pending = data?.some(isPending);
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(reload, 1250);
    return () => clearInterval(timer);
  }, [pending, reload]);
  return { jobs: data, error, loading, reload };
}

export function jobOperation(operation: string) {
  const labels: Record<string, string> = { ingest: "Import", delete: "Delete", reindex: "Reindex",
    experiment_build: "Build", experiment_activate: "Promotion", experiment_delete: "Delete experiment" };
  return labels[operation] ?? operation;
}
