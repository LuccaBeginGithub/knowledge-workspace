"use client";

import { useLanguage } from "../../lib/language";

import { useState } from "react";
import { Button } from "../../components/ui/button";
import { Dialog, ReadError } from "../../components/workspace-controls";
import { apiUrl, errorText, isPending, postJson, useJobs, useResource, type Job } from "../../lib/workspace";

type IndexSettings = {
  index_config_id: string | null;
  chunk_size: number;
  chunk_overlap: number;
  embedding_model: string;
  chunk_sizes: number[];
  chunk_overlaps: number[];
};

function IndexEditor({ index, current, reloadJobs, onTracked }: {
  index: IndexSettings; current: Job | undefined; reloadJobs: () => void; onTracked: (id: string) => void;
}) {
  const { t } = useLanguage();
  const [size, setSize] = useState(index.chunk_size);
  const [overlap, setOverlap] = useState(index.chunk_overlap);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = current && isPending(current);
  async function queue() {
    setError("");
    setBusy(true);
    try {
      const job = await postJson<Job>("indexes/reindex", { chunk_size: size, chunk_overlap: overlap });
      onTracked(job.job_id);
      reloadJobs();
      setConfirming(false);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return <form className="stack" onSubmit={event => { event.preventDefault(); setConfirming(true); }}>
    <p className="muted">{t(index.index_config_id ? "Active settings" : "Defaults for the first index")} · {index.chunk_size} {t("tokens,")} {index.chunk_overlap} {t("overlap")}</p>
    <label className="field">{t("Embedding model")}<input value={index.embedding_model} readOnly /></label>
    <div className="settings-options">
      <label className="field">{t("Chunk size")}<select value={size} onChange={event => setSize(Number(event.target.value))} disabled={pending}>
        {index.chunk_sizes.map(value => <option key={value}>{value}</option>)}
      </select></label>
      <label className="field">{t("Chunk overlap")}<select value={overlap} onChange={event => setOverlap(Number(event.target.value))} disabled={pending}>
        {index.chunk_overlaps.map(value => <option key={value}>{value}</option>)}
      </select></label>
    </div>
    <Button type="submit" disabled={pending || busy || (size === index.chunk_size && overlap === index.chunk_overlap)}>{t("Review reindex")}</Button>
    {confirming && <Dialog title={t("Rebuild production index?")} onClose={() => setConfirming(false)}>
      <p>{t("Reindex rebuilds the production index from existing Markdown with the selected chunk settings.")}</p>
      {error && <ReadError message={error} />}
      <div className="dialog-actions"><Button type="button" variant="outline" onClick={() => setConfirming(false)}>{t("Cancel")}</Button>
        <Button type="button" disabled={busy} onClick={() => void queue()}>{t("Confirm reindex")}</Button></div>
    </Dialog>}
  </form>;
}

export default function Settings() {
  const { t, errorLabel } = useLanguage();
  const tracked = useJobs();
  const [jobId, setJobId] = useState<string>();
  const current = tracked.jobs?.find(job => job.job_id === jobId)
    ?? tracked.jobs?.find(job => job.operation === "reindex");
  const index = useResource<IndexSettings>(apiUrl("indexes/production"), current?.state === "Ready" ? current.job_id : "");
  return <main className="settings">
    <h1>{t("Settings")}</h1>
    <div className="settings-grid">
      <section className="settings-panel stack"><h2>{t("Production index")}</h2>
        {index.loading && <p role="status">{t("Loading index settings…")}</p>}
        {index.error && <ReadError message={index.error} retry={index.reload} />}
        {tracked.error && <ReadError message={tracked.error} retry={tracked.reload} />}
        {index.data && <IndexEditor key={index.data.index_config_id ?? "default"} index={index.data} current={current}
          reloadJobs={tracked.reload} onTracked={setJobId} />}
        {current && <div className="job-row"><p role="status">{t("Reindex ·")} {t(current.state)}</p>
          {isPending(current) && <progress aria-label={t("Reindex progress")} max={100} value={current.progress} />}
          {current.error && <p role="alert" className="error">{errorLabel(current.error)}</p>}
        </div>}
      </section>
    </div>
  </main>;
}
