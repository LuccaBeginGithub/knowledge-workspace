"use client";

import { useLanguage } from "../lib/language";

import { useState } from "react";
import { api, apiUrl, jobOperation, isPending, postJson, useJobs, useResource, type Job } from "../lib/workspace";
import { displaySettings, indexLabel, modes, type Catalog, type ComparisonResult, type LabIndex, type Preview, type Recipe,
  type Run, type RunMode, type SavedComparison, type SearchResult, type SearchSettings, type Trial } from "../lib/lab";
import { Button } from "./ui/button";
import { Dialog, ReadError } from "./workspace-controls";
import { Metrics, PassageList, RecipeControls, RunNotes, SearchControls, useLabRequest } from "./lab-controls";

const tabs = ["Chunking Preview", "Index Builder", "Search Test", "Comparison"] as const;
type Tab = typeof tabs[number];

function defaultSearch(catalog: Catalog, position = 0): SearchSettings {
  const ready = catalog.indexes.filter(item => item.status === "ready");
  return { index_config_id: ready[position]?.index_config_id ?? catalog.active_index_config_id,
    mode: "hybrid", top_k: Math.min(5, catalog.choices.max_top_k), score_threshold: null,
    document_ids: null, version_ids: null };
}

function IndexManager({ catalog, jobs, reloadJobs }: { catalog: Catalog; jobs: Job[]; reloadJobs: () => void }) {
  const { t, errorLabel } = useLanguage();
  const [action, setAction] = useState<{ kind: "delete" | "activate"; index: LabIndex }>();
  const request = useLabRequest<Job>();
  const retry = useLabRequest<Job>();
  const labJobs = jobs.filter(job => job.operation.startsWith("experiment_"));
  async function confirm() {
    if (!action) return;
    const path = `indexes/${action.index.index_config_id}`;
    const value = await request.request(() => action.kind === "delete" ? api<Job>(path, { method: "DELETE" })
      : postJson<Job>(`${path}/activate`, { confirmed: true }));
    if (value) {
      setAction(undefined);
      reloadJobs();
    }
  }
  return <section className="lab-panel stack" aria-label={t("Index management")}>
    <h2>{t("Indexes")}</h2>
    {!catalog.indexes.length && <p className="muted">{t("No indexes yet.")}</p>}
    {catalog.indexes.map(index => <article className="lab-index-row stack" key={index.index_config_id}>
      <div className="inline-between">
        <strong>{indexLabel(index, t)}</strong>
        <span className="tag">{t(index.index_config_id === catalog.active_index_config_id ? "Active production" : index.purpose)}
          {" · "}{t(index.status)}</span>
      </div>
      <p className="muted">{t(index.chunking_strategy.replaceAll("_", " "))} · {index.chunk_size} {t("tokens ·")} {index.chunk_overlap} {t("overlap")}
        {" · "}{index.chunk_count} {t("chunks ·")} {index.document_version_ids.length} {t("versions")}</p>
      <p className="muted">{index.embedding_model} · {index.sparse_model}</p>
      {index.status_reason && <p className="notice error">{errorLabel(index.status_reason)}</p>}
      {index.purpose === "experiment" && index.status !== "deleted" && <div className="inline">
        {index.status === "ready" && <Button size="sm" variant="outline" onClick={() =>
          setAction({ kind: "activate", index })}>{t("Promote settings")}</Button>}
        <Button size="sm" variant="outline" disabled={index.status === "building"} onClick={() =>
          setAction({ kind: "delete", index })}>{t("Delete experiment")}</Button>
      </div>}
    </article>)}
    {labJobs.length > 0 && <div className="stack" aria-label={t("Lab jobs")}><h3>{t("Index jobs")}</h3>
      {labJobs.map(job => <div key={job.job_id} className="job-row">
        <span>{t(jobOperation(job.operation))} · {t(job.state)}</span>
        {isPending(job) && <progress aria-label={t("Index job progress")} max={100} value={job.progress} />}
        {job.error && <p role="alert" className="error">{errorLabel(job.error)}</p>}
        {job.state === "Failed" && <Button size="sm" variant="outline" disabled={retry.busy} onClick={() => void retry
          .request(() => postJson<Job>(`jobs/${job.job_id}/retry`)).then(value => { if (value) reloadJobs(); })}>{t("Retry job")}</Button>}
      </div>)}
    </div>}
    {retry.error && <ReadError message={retry.error} />}
    {action && <Dialog title={t(action.kind === "delete" ? "Delete experiment index?" : "Rebuild production with these settings?")}
      onClose={() => setAction(undefined)}>
      {action.kind === "delete"
        ? <p>{t("Remove")} {indexLabel(action.index, t)} {t("from Qdrant. Sources and saved runs stay available.")}</p>
        : <p>{t("Build a new production index using this recipe and all current ready and archived files. The experiment remains available.")}</p>}
      {request.error && <ReadError message={request.error} />}
      <div className="dialog-actions"><Button type="button" variant="outline" onClick={() => setAction(undefined)}>{t("Cancel")}</Button>
        <Button type="button" disabled={request.busy} onClick={() => void confirm()}>
          {t(action.kind === "delete" ? "Confirm deletion" : "Confirm promotion")}</Button></div>
    </Dialog>}
  </section>;
}

function SearchPanel({ catalog }: { catalog: Catalog }) {
  const { t } = useLanguage();
  const [settings, setSettings] = useState(() => defaultSearch(catalog));
  const [query, setQuery] = useState("");
  const run = useLabRequest<SearchResult>();
  return <div className="stack">
    <form className="lab-panel stack" onSubmit={event => {
      event.preventDefault();
      void run.request(() => postJson<SearchResult>("retrieval/test", { ...settings, query: query.trim() }));
    }}>
      <h2>{t("Search Test")}</h2>
      <label className="field">{t("Query")}<input value={query} onChange={event => setQuery(event.target.value)} required /></label>
      <SearchControls catalog={catalog} value={settings} onChange={setSettings} />
      <div><Button type="submit" disabled={run.busy || !query.trim() || !settings.index_config_id}>{t("Run search")}</Button></div>
      {run.error && <ReadError message={run.error} />}
      {run.busy && <p role="status">{t("Searching…")}</p>}
    </form>
    {run.data && <section className="lab-panel stack" aria-label={t("Search results")}>
      <Metrics count={run.data.chunks.length} latency={run.data.retrieval_latency_ms} tokens={run.data.context_tokens} />
      <PassageList passages={run.data.chunks} catalog={catalog} />
    </section>}
  </div>;
}

function TrialResult({ run, catalog, number }: { run: Run; catalog: Catalog; number: number }) {
  const { t } = useLanguage();
  const index = catalog.indexes.find(item => item.index_config_id === run.index_config_id);
  return <section className="lab-panel lab-result stack" aria-label={`${t("Result")} ${number}`}>
    <h3>{t(modes[run.mode])}</h3>
    {index && <p className="muted lab-index-label">{indexLabel(index, t)}</p>}
    {run.error && <ReadError message={run.error} />}
    <Metrics count={run.results.length} latency={run.retrieval_latency_ms} tokens={run.context_tokens} />
    <p className="muted">{t("Total")} {run.latency.toFixed(1)} {t("ms · Input")} {run.token_usage?.prompt_tokens ?? "—"} {t("· Output")} {run.token_usage?.completion_tokens ?? "—"}</p>
    {run.answer && <div className="lab-answer"><h4>{t("Answer")}</h4><p>{run.answer}</p></div>}
    {run.citations.length > 0 && <ul className="stack" aria-label={t("Answer citations")}>{run.citations.map(citation =>
      <li key={citation.citation_id}>{citation.status === "verified" && citation.link?.startsWith("/api/source/")
        ? <a className="citation" href={citation.link}>[{citation.citation_id}]{citation.page_start ? ` ${t("Page")} ${citation.page_start}` : ""}</a>
        : <span className="error">[{citation.citation_id}] {t("Unsupported citation")}</span>}</li>)}</ul>}
    <details open={run.mode === "retrieval_only"}><summary>{t("Retrieved passages")}</summary>
      <PassageList passages={run.results} catalog={catalog} />
    </details>
    {run.tool_calls.length > 0 && <details><summary>{t("Tool calls")}</summary>
      {run.tool_calls.map((call, index) => <pre className="metadata" key={index}>{call.name}{"\n"}{
        displaySettings(call.effective_parameters ?? call.arguments ?? {}, catalog, t)}</pre>)}
    </details>}
    <details><summary>{t("Run settings")}</summary><pre className="metadata">{displaySettings(run.parameters, catalog, t)}</pre></details>
    <RunNotes key={run.run_id} id={run.run_id} initial={run.notes ?? ""} />
  </section>;
}

function ComparisonPanel({ catalog }: { catalog: Catalog }) {
  const { t } = useLanguage();
  const [query, setQuery] = useState("");
  const newTrial = (position: number): Trial => ({ ...defaultSearch(catalog, position),
    run_mode: "retrieval_only", prompt: "", llm_model: catalog.choices.llm_models[0] ?? null });
  const [trials, setTrials] = useState(() => [newTrial(0), newTrial(1)]);
  const history = useResource<SavedComparison[]>(apiUrl("experiments"));
  const run = useLabRequest<ComparisonResult>();
  function update(index: number, trial: Trial) {
    setTrials(previous => previous.map((item, position) => position === index ? trial : item));
  }
  async function compare() {
    const value = await run.request(() => postJson<ComparisonResult>("experiments/run", {
      query: query.trim(),
      trials: trials.map(trial => trial.run_mode === "direct_llm"
        ? { run_mode: trial.run_mode, prompt: trial.prompt, llm_model: trial.llm_model }
        : trial),
    }));
    if (value) history.reload();
  }
  return <div className="stack">
    <form className="lab-panel stack" onSubmit={event => { event.preventDefault(); void compare(); }}>
      <h2>{t("Comparison")}</h2>
      <label className="field">{t("Shared query")}<input required value={query} onChange={event => setQuery(event.target.value)} /></label>
      <div className="lab-comparison" data-columns={trials.length}>
        {trials.map((trial, index) => <fieldset className="lab-trial stack" key={index}>
          <legend>{t("Configuration")} {index + 1}</legend>
          <label className="field">{t("Run mode")}<select aria-label={`${t("Run mode")} ${index + 1}`} value={trial.run_mode}
            onChange={event => update(index, { ...trial, run_mode: event.target.value as RunMode })}>
            {Object.entries(modes).map(([key, label]) => <option value={key} key={key}>{t(label)}</option>)}
          </select></label>
          {trial.run_mode !== "direct_llm" && <SearchControls catalog={catalog} value={trial}
            onChange={value => update(index, { ...trial, ...value })} />}
          {trial.run_mode !== "retrieval_only" && <>
            <label className="field">{t("LLM")}<select value={trial.llm_model ?? ""}
              onChange={event => update(index, { ...trial, llm_model: event.target.value || null })}>
              {!catalog.choices.llm_models.length && <option value="">{t("No model configured")}</option>}
              {catalog.choices.llm_models.map(model => <option key={model}>{model}</option>)}
            </select></label>
            <label className="field">{t("Prompt guidance")}<textarea value={trial.prompt} rows={2} maxLength={4000}
              onChange={event => update(index, { ...trial, prompt: event.target.value })} /></label>
          </>}
          {index === 2 && <Button type="button" size="sm" variant="outline"
            onClick={() => setTrials(previous => previous.slice(0, 2))}>{t("Remove configuration")}</Button>}
        </fieldset>)}
      </div>
      <div className="inline">
        <Button type="submit" disabled={run.busy || !query.trim() || trials.some(trial => trial.run_mode !== "direct_llm" && !trial.index_config_id)}>
          {t("Run comparison")}</Button>
        {trials.length === 2 && <Button type="button" variant="outline" onClick={() =>
          setTrials(previous => [...previous, newTrial(2)])}>{t("Add third configuration")}</Button>}
      </div>
      {run.busy && <p role="status">{t("Running comparison…")}</p>}
      {run.error && <ReadError message={run.error} />}
    </form>
    {run.data && <section className="stack" aria-label={t("Comparison results")}>
      <h2 className="lab-result-title">{run.data.query}</h2>
      <div className="lab-comparison" data-columns={run.data.trials.length}>
        {run.data.trials.map((item, index) => <TrialResult key={item.run_id} run={item} catalog={catalog} number={index + 1} />)}
      </div>
    </section>}
    <section className="lab-panel stack" aria-label={t("Saved comparisons")}><h2>{t("Saved comparisons")}</h2>
      {history.loading && <p role="status">{t("Loading comparisons…")}</p>}
      {history.error && <ReadError message={history.error} retry={history.reload} />}
      {history.data?.length === 0 && <p className="muted">{t("No saved comparisons yet.")}</p>}
      {history.data?.map(item => <button type="button" className="lab-history inline-between" key={item.comparison_id}
        onClick={() => void run.request(() => api<ComparisonResult>(`experiments/${item.comparison_id}`))}>
        <strong>{item.query}</strong><span>{item.trial_count} {t("trials ·")} {item.created_at}</span>
      </button>)}
    </section>
  </div>;
}

function Lab({ catalog, jobs, reloadJobs }: { catalog: Catalog; jobs: Job[]; reloadJobs: () => void }) {
  const { t } = useLanguage();
  const [tab, setTab] = useState<Tab>("Chunking Preview");
  const defaults = catalog.choices.defaults;
  const [recipe, setRecipe] = useState<Recipe>(() => ({
    version_ids: [], strategy: defaults.chunking_strategy, chunk_size: defaults.chunk_size,
    chunk_overlap: defaults.chunk_overlap, embedding_model: defaults.embedding_model, sparse_model: defaults.sparse_model,
  }));
  const preview = useLabRequest<Preview>();
  const build = useLabRequest<Job>();
  const chunking = tab === "Chunking Preview" || tab === "Index Builder";
  return <>
    <nav className="lab-tabs viewer-tabs" aria-label={t("Retrieval Lab views")}>{tabs.map(item =>
      <button key={item} type="button" aria-pressed={tab === item} onClick={() => setTab(item)}>{t(item)}</button>)}</nav>
    {chunking && <div className="lab-builder-grid">
      <section className="lab-panel stack">
        <h2>{t(tab)}</h2>
        <RecipeControls catalog={catalog} value={recipe} onChange={setRecipe} />
        <div className="inline">
          {tab === "Chunking Preview" ? <Button disabled={!recipe.version_ids.length || preview.busy} onClick={() =>
            void preview.request(() => postJson<Preview>("chunking/preview", recipe))}>{t("Preview chunks")}</Button>
            : <Button disabled={!recipe.version_ids.length || build.busy} onClick={() => void build
              .request(() => postJson<Job>("indexes/build", recipe)).then(value => { if (value) reloadJobs(); })}>{t("Build experiment index")}</Button>}
        </div>
        {preview.error && tab === "Chunking Preview" && <ReadError message={preview.error} />}
        {build.error && tab === "Index Builder" && <ReadError message={build.error} />}
        {(preview.busy || build.busy) && <p role="status">{t(preview.busy ? "Preparing chunks…" : "Queuing build…")}</p>}
        {build.data && tab === "Index Builder" && <p role="status" className="muted">
          {t(jobs.find(job => job.job_id === build.data?.job_id)?.state ?? build.data.state)}
        </p>}
      </section>
      {tab === "Index Builder" ? <IndexManager catalog={catalog} jobs={jobs} reloadJobs={reloadJobs} />
        : preview.data ? <section className="lab-panel stack" aria-label={t("Chunk preview results")}>
          <h2>{preview.data.chunk_count} {t("chunks")}</h2>
          <dl className="lab-distribution" aria-label={t("Token length distribution")}>{preview.data.token_distribution.map(item =>
            <div key={item.tokens}><dt>{item.tokens} {t("tokens")}</dt><dd>{item.count} {t("chunks")}</dd></div>)}</dl>
          {preview.data.table_warnings.length ? <ul className="notice error">{preview.data.table_warnings.map(item =>
            <li key={`${item.version_id}-${item.chunk_index}-${item.table_line}`}>{t("Chunk")} {item.chunk_index + 1}: {t(item.message)}</li>)}</ul>
            : <p className="muted">{t("Table headers preserved.")}</p>}
          <PassageList passages={preview.data.chunks} catalog={catalog} />
        </section> : <section className="lab-panel lab-empty"><p className="muted">{t("Preview chunks to inspect token lengths and source metadata.")}</p></section>}
    </div>}
    {tab === "Search Test" && <SearchPanel catalog={catalog} />}
    {tab === "Comparison" && <ComparisonPanel catalog={catalog} />}
  </>;
}

export function RetrievalLab() {
  const { t } = useLanguage();
  const tracked = useJobs();
  const revision = tracked.jobs?.map(job => `${job.job_id}:${t(job.state)}`).join(",") ?? "";
  const catalog = useResource<Catalog>(apiUrl("indexes"), revision);
  return <main className="lab">
    <h1>{t("Retrieval Lab")}</h1>
    {catalog.loading && <p role="status">{t("Loading indexes and source versions…")}</p>}
    {catalog.error && <ReadError message={catalog.error} retry={catalog.reload} />}
    {tracked.error && <ReadError message={tracked.error} retry={tracked.reload} />}
    {catalog.data && <Lab catalog={catalog.data} jobs={tracked.jobs ?? []} reloadJobs={tracked.reload} />}
  </main>;
}
