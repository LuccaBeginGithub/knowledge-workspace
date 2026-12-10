"use client";

import { useRef, useState, type FormEvent } from "react";
import { api, apiUrl, errorText, isPending, postJson, readResponse, useResource, type Job, type Product, type Source } from "../lib/workspace";
import { Button } from "./ui/button";
import { Dialog, ReadError } from "./workspace-controls";

const duplicateMessages: Record<string, string> = {
  same_name_and_hash: "This exact file is already stored.",
  duplicate_hash: "The same file is stored under a different name.",
  possible_new_version: "This filename matches a source with different contents.",
  possible_version_name: "This filename looks like a version of an existing source.",
  source_exists: "This URL is already in the workspace.",
};

function ProductPicker({ products, selected, onChange }: {
  products: Product[];
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  return <fieldset className="product-picker"><legend>Products</legend>
    {products.length ? products.map(product =>
      <label key={product.product_id}><input type="checkbox" checked={selected.includes(product.product_id)}
        onChange={event => onChange(event.target.checked
          ? [...selected, product.product_id]
          : selected.filter(id => id !== product.product_id))} /> {product.name}</label>)
      : <small>Create a product in Settings to assign it here.</small>}
  </fieldset>;
}

type Props = {
  sources: Source[];
  selected: string | null;
  jobs: Job[];
  reloadJobs: () => void;
  onOpen: (id: string) => void;
};

export function Sources({ sources, selected, jobs, reloadJobs, onOpen }: Props) {
  const registry = useResource<Product[]>(apiUrl("products"));
  const [mode, setMode] = useState<"file" | "url">("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [version, setVersion] = useState("v1");
  const [products, setProducts] = useState<string[]>([]);
  const [target, setTarget] = useState<Source | null>(null);
  const [deleting, setDeleting] = useState<Source | null>(null);
  const [conflict, setConflict] = useState<Job | null>(null);
  const [conflictProducts, setConflictProducts] = useState<string[]>([]);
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
        await postJson("documents/url", { url: url.trim(), version, product_ids: products.length ? products : null });
        setUrl("");
      } else if (file) {
        const form = new FormData();
        form.set("file", file);
        form.set("version", version);
        products.forEach(id => form.append("product_ids", id));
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

  function handleConflict(job: Job) {
    setConflictProducts(job.result?.product_ids ?? []);
    setConflict(job);
  }

  return <div className="pane-scroll source-body">
    <div className="switcher" aria-label="Source format">
      <button type="button" aria-pressed={mode === "file"} onClick={() => setUploadMode("file")}>Upload</button>
      <button type="button" aria-pressed={mode === "url"} onClick={() => setUploadMode("url")}>URL</button>
    </div>
    <form className="stack source-form" onSubmit={submit}>
      {target && <div className="inline-between notice"><strong>New version of {target.name}</strong>
        <Button size="sm" variant="outline" type="button" onClick={() => setUploadMode("file")}>Cancel</Button></div>}
      {mode === "file" ? <label className={over ? "dropzone is-over" : "dropzone"}
        onDragOver={event => { event.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={event => { event.preventDefault(); setOver(false); setFile(event.dataTransfer.files[0] ?? null); }}>
        <span className="drop-icon" aria-hidden="true">↑</span>
        <span>{file?.name ?? "Drop a file or choose one"}</span>
        <input ref={input} type="file" aria-label="Choose source file" onChange={event => setFile(event.target.files?.[0] ?? null)} />
      </label> : <label className="field">Source URL<input type="url" value={url} onChange={event => setUrl(event.target.value)}
        placeholder="https://…" required /></label>}
      <label className="field version-field">Version<input value={version} onChange={event => setVersion(event.target.value)}
        required pattern="v[1-9][0-9]*" placeholder="v2" /></label>
      {registry.loading && <p role="status">Loading products…</p>}
      {registry.error && <ReadError message={registry.error} retry={registry.reload} />}
      {registry.data && <details><summary>Product selection{products.length ? ` (${products.length})` : ""}</summary>
        <ProductPicker products={registry.data} selected={products} onChange={setProducts} />
      </details>}
      <Button type="submit" disabled={busy || !version || !(mode === "file" ? file : url.trim())}>
        {target ? "Confirm new version" : mode === "file" ? "Upload source" : "Add URL"}
      </Button>
    </form>
    {error && <ReadError message={error} />}
    <div className="source-list stack">
      {sources.length === 0 && <p className="muted">No sources yet.</p>}
      {sources.map(source => <div key={source.document_id} className="source-row" data-selected={source.document_id === selected}>
        <button className="source-name" type="button" onClick={() => onOpen(source.document_id)}
          aria-current={source.document_id === selected ? "true" : undefined}>
          <strong>{source.name}</strong><small>{source.source_type.toUpperCase()} · {source.active_version ?? "Pending"}</small>
        </button>
        <div className="source-actions">
          {source.active_version_id && <button type="button" onClick={() => startVersion(source)}>New version</button>}
          <button type="button" onClick={() => setDeleting(source)}>Delete</button>
        </div>
      </div>)}
    </div>
    {jobs.length > 0 && <section aria-label="Source jobs" className="stack jobs">
      <h3>Jobs</h3>
      {jobs.map(job => {
        const existing = sources.find(source => source.document_id === job.result?.document_id);
        const source = sources.find(item => item.document_id === job.document_id);
        return <div className="job-row" key={job.job_id}>
          <div className="inline-between"><span>{source?.name ?? ({ ingest: "Import", reindex: "Reindex", delete: "Delete" }[job.operation] ?? job.operation)}</span>
            <strong>{job.state}</strong></div>
          {isPending(job) && <progress aria-label="Job progress" max={100} value={job.progress || 0} />}
          {job.error && <p className="error">{job.error}</p>}
          {job.state === "Failed" && <Button variant="outline" size="sm" disabled={busy} onClick={() =>
            job.result?.requires_confirmation ? handleConflict(job) : void act(() => postJson(`jobs/${job.job_id}/retry`))}>
            {job.result?.requires_confirmation ? "Confirm products" : "Retry job"}
          </Button>}
          {job.state === "Skipped" && job.result?.reason && <div className="stack">
            <p>{duplicateMessages[job.result.reason]}</p>
            {existing && <Button size="sm" variant="outline" onClick={() => onOpen(existing.document_id)}>Open existing</Button>}
            {existing && job.result.requires_confirmation && <Button size="sm" variant="outline"
              onClick={() => startVersion(existing, submitted.current.get(job.job_id))}>Upload as a new version</Button>}
          </div>}
        </div>;
      })}
    </section>}
    {deleting && <Dialog title="Delete source" onClose={() => setDeleting(null)}>
      <p>Delete {deleting.name} and all its versions?</p>
      <div className="dialog-actions"><Button variant="outline" onClick={() => setDeleting(null)}>Cancel</Button>
        <Button disabled={busy} onClick={() => void act(async () => {
          await fetch(apiUrl(`documents/${deleting.document_id}`, { confirmed: "true" }), { method: "DELETE" }).then(readResponse);
          setDeleting(null);
        })}>Delete source</Button></div>
      {error && <ReadError message={error} />}
    </Dialog>}
    {conflict && <Dialog title="Confirm products" onClose={() => setConflict(null)}>
      <p>Confirm or change the products for this source, then retry the import.</p>
      <ProductPicker products={registry.data ?? []} selected={conflictProducts} onChange={setConflictProducts} />
      <div className="dialog-actions"><Button variant="outline" onClick={() => setConflict(null)}>Cancel</Button>
        <Button disabled={busy || conflictProducts.length === 0} onClick={() => void act(async () => {
          await postJson(`jobs/${conflict.job_id}/retry`, { product_ids: conflictProducts });
          setConflict(null);
        })}>Confirm and retry</Button></div>
      {error && <ReadError message={error} />}
    </Dialog>}
  </div>;
}
