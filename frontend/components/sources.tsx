"use client";

import { useLanguage } from "../lib/language";

import { useRef, useState, type FormEvent } from "react";
import { api, apiUrl, jobOperation, errorText, isPending, postJson, readResponse, type Job, type Source } from "../lib/workspace";
import { Button } from "./ui/button";
import { Dialog, ReadError } from "./workspace-controls";

const duplicateMessages: Record<string, string> = {
  same_name_and_hash: "This exact file is already stored.",
  duplicate_hash: "The same file is stored under a different name.",
  possible_new_version: "This filename matches a source with different contents.",
  possible_version_name: "This filename looks like a version of an existing source.",
  source_exists: "This URL is already in the workspace.",
};

type Props = {
  sources: Source[];
  selected: string | null;
  jobs: Job[];
  reloadJobs: () => void;
  onOpen: (id: string) => void;
};

export function Sources({ sources, selected, jobs, reloadJobs, onOpen }: Props) {
  const { t, errorLabel } = useLanguage();
  const [mode, setMode] = useState<"file" | "url">("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [version, setVersion] = useState("v1");
  const [target, setTarget] = useState<Source | null>(null);
  const [deleting, setDeleting] = useState<Source | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const submitted = useRef(new Map<string, File>());

  function startVersion(source: Source, original?: File) {
    setMode("file");
    setTarget(source);
    setVersion("");
    setFile(original ?? null);
    input.current?.focus();
  }

  function setUploadMode(value: "file" | "url") {
    setMode(value);
    setTarget(null);
    setVersion("v1");
    setError("");
  }

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      reloadJobs();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      if (mode === "url") {
        await postJson("documents/url", { url: url.trim(), version });
        setUrl("");
      } else if (file) {
        const form = new FormData();
        form.set("file", file);
        form.set("version", version);
        if (target) form.set("confirmed", "true");
        const path = target ? `documents/${target.document_id}/versions` : "documents/upload";
        const queued = await api<Job>(path, { method: "POST", body: form });
        if (submitted.current.size >= 20) {
          const oldest = submitted.current.keys().next().value;
          if (oldest) submitted.current.delete(oldest);
        }
        submitted.current.set(queued.job_id, file);
        setFile(null);
        if (input.current) input.current.value = "";
        setTarget(null);
        setVersion("v1");
      }
    });
  }


  return <div className="pane-scroll source-body">
    <details className="current-sources" open>
      <summary>{t("Current Documents")} ({sources.length})</summary>
      <div className="source-list stack">
        {!sources.length && <p className="muted">{t("No product documents yet.")}</p>}
        {sources.map(source => <article key={source.document_id} className="source-row" data-selected={source.document_id === selected}>
          <div className="inline-between">
            <button className="source-name" type="button" onClick={() => onOpen(source.document_id)}
              aria-current={source.document_id === selected ? "true" : undefined}>{source.name}</button>
            <details className="source-menu">
              <summary aria-label={t("Source actions")}>⋯</summary>
              <div className="source-actions" onClick={event => { event.currentTarget.closest("details")?.removeAttribute("open"); }}>
                {source.active_version_id && <button type="button" onClick={() => startVersion(source)}>{t("New version")}</button>}
                <button type="button" onClick={() => setDeleting(source)}>{t("Delete")}</button>
              </div>
            </details>
          </div>
          <div className="source-origin">{source.canonical_url ? <>
            {t("Source:")} <a href={source.canonical_url} title={source.canonical_url} target="_blank" rel="noreferrer">{source.canonical_url}</a>
          </> : <>{t("File:")} <span title={source.original_filename ?? undefined}>{source.original_filename ?? "—"}</span></>}</div>
          <p className="source-date">{t("Uploaded:")} <time dateTime={source.created_at}>{source.created_at.slice(0, 10)}</time></p>
        </article>)}
      </div>
    </details>
    <section className="stack upload-sources">
      <h3>{t("Add Product Documents")}</h3>
      <div className="switcher" aria-label={t("Source format")}>
        <button type="button" aria-pressed={mode === "file"} onClick={() => setUploadMode("file")}>{t("Upload")}</button>
        <button type="button" aria-pressed={mode === "url"} onClick={() => setUploadMode("url")}>{t("URL")}</button>
      </div>
      <form className="stack source-form" onSubmit={submit}>
        {target && <div className="inline-between notice"><strong>{t("New version of")} {target.name}</strong>
          <Button size="sm" variant="outline" type="button" onClick={() => setUploadMode("file")}>{t("Cancel")}</Button></div>}
        {mode === "file" ? <label className={over ? "dropzone is-over" : "dropzone"}
          onDragOver={event => { event.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={event => { event.preventDefault(); setOver(false); setFile(event.dataTransfer.files[0] ?? null); }}>
          <span className="drop-icon" aria-hidden="true">↑</span>
          <span>{file?.name ?? t("Drop a file or choose one")}</span>
          <input className="sr-only" ref={input} type="file" aria-label={t("Choose source file")} onChange={event => setFile(event.target.files?.[0] ?? null)} />
        </label> : <label className="field">{t("Source URL")}<input type="url" value={url} onChange={event => setUrl(event.target.value)}
          placeholder="https://…" required /></label>}
        <label className="field version-field">{t("Version")}<input value={version} onChange={event => setVersion(event.target.value)}
          required pattern="v[1-9][0-9]*" placeholder="v2" /></label>
        <Button type="submit" disabled={busy || !version || !(mode === "file" ? file : url.trim())}>
          {t(target ? "Confirm new version" : mode === "file" ? "Upload document" : "Add URL")}
        </Button>
      </form>
      {error && <ReadError message={error} />}
    </section>
    <section aria-label={t("Import Progress")} className="stack jobs">
      <h3>{t("Import Progress")}</h3>
      {!jobs.length && <p className="muted">{t("No uploads yet.")}</p>}
      {jobs.map(job => {
        const existing = sources.find(source => source.document_id === job.result?.document_id);
        const source = sources.find(item => item.document_id === job.document_id);
        return <div className="job-row" key={job.job_id}>
          <div className="inline-between"><span>{source?.name ?? t(jobOperation(job.operation))}</span>
            <strong>{t(job.state)}</strong></div>
          {isPending(job) && <progress aria-label={t("Job progress")} max={100} value={job.progress || 0} />}
          {job.error && <p className="error">{errorLabel(job.error)}</p>}
          {job.state === "Failed" && <Button variant="outline" size="sm" disabled={busy} onClick={() =>
            void act(() => postJson(`jobs/${job.job_id}/retry`))}>
            {t("Retry job")}
          </Button>}
          {job.state === "Skipped" && job.result?.reason && <div className="stack">
            <p>{t(duplicateMessages[job.result.reason])}</p>
            {existing && <Button size="sm" variant="outline" onClick={() => onOpen(existing.document_id)}>{t("Open existing")}</Button>}
            {existing && job.result.requires_confirmation && <Button size="sm" variant="outline"
              onClick={() => startVersion(existing, submitted.current.get(job.job_id))}>{t("Upload as a new version")}</Button>}
          </div>}
        </div>;
      })}
    </section>
    {deleting && <Dialog title={t("Delete source")} onClose={() => setDeleting(null)}>
      <p>{t("Delete {name} and all its versions?", { name: deleting.name })}</p>
      <div className="dialog-actions"><Button variant="outline" onClick={() => setDeleting(null)}>{t("Cancel")}</Button>
        <Button disabled={busy} onClick={() => void act(async () => {
          await fetch(apiUrl(`documents/${deleting.document_id}`, { confirmed: "true" }), { method: "DELETE" }).then(readResponse);
          setDeleting(null);
        })}>{t("Delete source")}</Button></div>
      {error && <ReadError message={error} />}
    </Dialog>}
  </div>;
}
