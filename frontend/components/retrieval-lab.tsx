"use client";

import { useState } from "react";
import { api, apiUrl, isPending, postJson, useJobs, useResource, type Job } from "../lib/workspace";
import { modes, type Catalog, type ComparisonResult, type LabIndex, type Preview, type Recipe,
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
    product_ids: null, document_ids: null, version_ids: null };
}

function IndexManager({ catalog, jobs, reloadJobs }: { catalog: Catalog; jobs: Job[]; reloadJobs: () => void }) {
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
  return <section className="lab-panel stack" aria-label="Index management">
    <h2>Indexes</h2>
    {!catalog.indexes.length && <p className="muted">No indexes yet.</p>}
    {catalog.indexes.map(index => <article className="lab-index-row stack" key={index.index_config_id}>
      <div className="inline-between">
        <strong>{index.collection_name}</strong>
        <span className="tag">{index.index_config_id === catalog.active_index_config_id ? "Active production" : index.purpose}
          {" · "}{index.status}</span>
      </div>
      <p className="muted">{index.chunking_strategy.replaceAll("_", " ")} · {index.chunk_size} tokens · {index.chunk_overlap} overlap
        {" · "}{index.chunk_count} chunks · {index.document_version_ids.length} versions</p>
      <p className="muted">{index.embedding_model} · {index.sparse_model}</p>
      {index.status_reason && <p className="notice error">{index.status_reason}</p>}
      {index.purpose === "experiment" && index.status !== "deleted" && <div className="inline">
        {index.status === "ready" && <Button size="sm" variant="outline" onClick={() =>
          setAction({ kind: "activate", index })}>Promote settings</Button>}
        <Button size="sm" variant="outline" disabled={index.status === "building"} onClick={() =>
          setAction({ kind: "delete", index })}>Delete experiment</Button>
      </div>}
    </article>)}
    {labJobs.length > 0 && <div className="stack" aria-label="Lab jobs"><h3>Index jobs</h3>
      {labJobs.map(job => <div key={job.job_id} className="job-row">
        <span>{({ experiment_build: "Build", experiment_activate: "Promotion", experiment_delete: "Delete" })[
          job.operation as "experiment_build" | "experiment_activate" | "experiment_delete"
        ]} · {job.state}</span>
        {isPending(job) && <progress aria-label="Index job progress" max={100} value={job.progress} />}
        {job.error && <p role="alert" className="error">{job.error}</p>}
        {job.state === "Failed" && <Button size="sm" variant="outline" disabled={retry.busy} onClick={() => void retry
          .request(() => postJson<Job>(`jobs/${job.job_id}/retry`)).then(value => { if (value) reloadJobs(); })}>Retry job</Button>}
      </div>)}
    </div>}
    {retry.error && <ReadError message={retry.error} />}
    {action && <Dialog title={action.kind === "delete" ? "Delete experiment index?" : "Rebuild production with these settings?"}
      onClose={() => setAction(undefined)}>
      {action.kind === "delete"
        ? <p>Remove {action.index.collection_name} from Qdrant. Sources and saved runs stay available.</p>
        : <p>Build a new production index using this recipe and all current ready and archived files. The experiment remains available.</p>}
      {request.error && <ReadError message={request.error} />}
      <div className="dialog-actions"><Button type="button" variant="outline" onClick={() => setAction(undefined)}>Cancel</Button>
        <Button type="button" disabled={request.busy} onClick={() => void confirm()}>
          {action.kind === "delete" ? "Confirm deletion" : "Confirm promotion"}</Button></div>
    </Dialog>}
  </section>;
}

function SearchPanel({ catalog }: { catalog: Catalog }) {
  const [settings, setSettings] = useState(() => defaultSearch(catalog));
  const [query, setQuery] = useState("");
  const run = useLabRequest<SearchResult>();
  return <div className="stack">
    <form className="lab-panel stack" onSubmit={event => {
      event.preventDefault();
      void run.request(() => postJson<SearchResult>("retrieval/test", { ...settings, query: query.trim() }));
    }}>
      <h2>Search Test</h2>
      <label className="field">Query<input value={query} onChange={event => setQuery(event.target.value)} required /></label>
      <SearchControls catalog={catalog} value={settings} onChange={setSettings} />
      <div><Button type="submit" disabled={run.busy || !query.trim() || !settings.index_config_id}>Run search</Button></div>
      {run.error && <ReadError message={run.error} />}
      {run.busy && <p role="status">Searching…</p>}
    </form>
    {run.data && <section className="lab-panel stack" aria-label="Search results">
      <Metrics count={run.data.chunks.length} latency={run.data.retrieval_latency_ms} tokens={run.data.context_tokens} />
      <PassageList passages={run.data.chunks} catalog={catalog} />
    </section>}
  </div>;
}

function TrialResult({ run, catalog, number }: { run: Run; catalog: Catalog; number: number }) {
  const recipe = run.parameters.index_recipe as { collection_name?: string } | undefined;
  return <section className="lab-panel lab-result stack" aria-label={`Result ${number}`}>
    <h3>{modes[run.mode]}</h3>
    {recipe?.collection_name && <p className="muted lab-index-label">{recipe.collection_name}</p>}
    {run.error && <ReadError message={run.error} />}
    <Metrics count={run.results.length} latency={run.retrieval_latency_ms} tokens={run.context_tokens} />
    <p className="muted">Total {run.latency.toFixed(1)} ms · Input {run.token_usage?.prompt_tokens ?? "—"} · Output {run.token_usage?.completion_tokens ?? "—"}</p>
    {run.answer && <div className="lab-answer"><h4>Answer</h4><p>{run.answer}</p></div>}
    {run.citations.length > 0 && <ul className="stack" aria-label="Answer citations">{run.citations.map(citation =>
      <li key={citation.citation_id}>{citation.status === "verified" && citation.link?.startsWith("/api/source/")
        ? <a className="citation" href={citation.link}>[{citation.citation_id}]{citation.page_start ? ` Page ${citation.page_start}` : ""}</a>
        : <span className="error">[{citation.citation_id}] Unsupported citation</span>}</li>)}</ul>}
    <details open={run.mode === "retrieval_only"}><summary>Retrieved passages</summary>
      <PassageList passages={run.results} catalog={catalog} />
    </details>
    {run.tool_calls.length > 0 && <details><summary>Tool calls</summary>
      {run.tool_calls.map((call, index) => <pre className="metadata" key={index}>{call.name}{"\n"}{
        JSON.stringify(call.effective_parameters ?? call.arguments ?? {}, null, 2)}</pre>)}
    </details>}
    <details><summary>Run settings</summary><pre className="metadata">{JSON.stringify(run.parameters, null, 2)}</pre></details>
    <RunNotes key={run.run_id} id={run.run_id} initial={run.notes ?? ""} />
  </section>;
}

function ComparisonPanel({ catalog }: { catalog: Catalog }) {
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
      <h2>Comparison</h2>
      <label className="field">Shared query<input required value={query} onChange={event => setQuery(event.target.value)} /></label>
      <div className="lab-comparison" data-columns={trials.length}>
        {trials.map((trial, index) => <fieldset className="lab-trial stack" key={index}>
          <legend>Configuration {index + 1}</legend>
          <label className="field">Run mode<select aria-label={`Run mode ${index + 1}`} value={trial.run_mode}
            onChange={event => update(index, { ...trial, run_mode: event.target.value as RunMode })}>
            {Object.entries(modes).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
          </select></label>
          {trial.run_mode !== "direct_llm" && <SearchControls catalog={catalog} value={trial}
            onChange={value => update(index, { ...trial, ...value })} />}
          {trial.run_mode !== "retrieval_only" && <>
            <label className="field">LLM<select value={trial.llm_model ?? ""}
              onChange={event => update(index, { ...trial, llm_model: event.target.value || null })}>
              {!catalog.choices.llm_models.length && <option value="">No model configured</option>}
              {catalog.choices.llm_models.map(model => <option key={model}>{model}</option>)}
            </select></label>
            <label className="field">Prompt guidance<textarea value={trial.prompt} rows={2} maxLength={4000}
              onChange={event => update(index, { ...trial, prompt: event.target.value })} /></label>
          </>}
          {index === 2 && <Button type="button" size="sm" variant="outline"
            onClick={() => setTrials(previous => previous.slice(0, 2))}>Remove configuration</Button>}
        </fieldset>)}
      </div>
      <div className="inline">
        <Button type="submit" disabled={run.busy || !query.trim() || trials.some(trial => trial.run_mode !== "direct_llm" && !trial.index_config_id)}>
          Run comparison</Button>
        {trials.length === 2 && <Button type="button" variant="outline" onClick={() =>
          setTrials(previous => [...previous, newTrial(2)])}>Add third configuration</Button>}
      </div>
      {run.busy && <p role="status">Running comparison…</p>}
      {run.error && <ReadError message={run.error} />}
    </form>
    {run.data && <section className="stack" aria-label="Comparison results">
      <h2 className="lab-result-title">{run.data.query}</h2>
      <div className="lab-comparison" data-columns={run.data.trials.length}>
        {run.data.trials.map((item, index) => <TrialResult key={item.run_id} run={item} catalog={catalog} number={index + 1} />)}
      </div>
    </section>}
    <section className="lab-panel stack" aria-label="Saved comparisons"><h2>Saved comparisons</h2>
      {history.loading && <p role="status">Loading comparisons…</p>}
      {history.error && <ReadError message={history.error} retry={history.reload} />}
      {history.data?.length === 0 && <p className="muted">No saved comparisons yet.</p>}
      {history.data?.map(item => <button type="button" className="lab-history inline-between" key={item.comparison_id}
        onClick={() => void run.request(() => api<ComparisonResult>(`experiments/${item.comparison_id}`))}>
        <strong>{item.query}</strong><span>{item.trial_count} trials · {item.created_at}</span>
      </button>)}
    </section>
  </div>;
}

function Lab({ catalog, jobs, reloadJobs }: { catalog: Catalog; jobs: Job[]; reloadJobs: () => void }) {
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
    <nav className="lab-tabs viewer-tabs" aria-label="Retrieval Lab views">{tabs.map(item =>
      <button key={item} type="button" aria-pressed={tab === item} onClick={() => setTab(item)}>{item}</button>)}</nav>
    {chunking && <div className="lab-builder-grid">
      <section className="lab-panel stack">
        <h2>{tab}</h2>
        <RecipeControls catalog={catalog} value={recipe} onChange={setRecipe} />
        <div className="inline">
          {tab === "Chunking Preview" ? <Button disabled={!recipe.version_ids.length || preview.busy} onClick={() =>
            void preview.request(() => postJson<Preview>("chunking/preview", recipe))}>Preview chunks</Button>
            : <Button disabled={!recipe.version_ids.length || build.busy} onClick={() => void build
              .request(() => postJson<Job>("indexes/build", recipe)).then(value => { if (value) reloadJobs(); })}>Build experiment index</Button>}
        </div>
        {preview.error && tab === "Chunking Preview" && <ReadError message={preview.error} />}
        {build.error && tab === "Index Builder" && <ReadError message={build.error} />}
        {(preview.busy || build.busy) && <p role="status">{preview.busy ? "Preparing chunks…" : "Queuing build…"}</p>}
        {build.data && tab === "Index Builder" && <p role="status" className="muted">
          {jobs.find(job => job.job_id === build.data?.job_id)?.state ?? build.data.state}
        </p>}
      </section>
      {tab === "Index Builder" ? <IndexManager catalog={catalog} jobs={jobs} reloadJobs={reloadJobs} />
        : preview.data ? <section className="lab-panel stack" aria-label="Chunk preview results">
          <h2>{preview.data.chunk_count} chunks</h2>
          <dl className="lab-distribution" aria-label="Token length distribution">{preview.data.token_distribution.map(item =>
            <div key={item.tokens}><dt>{item.tokens} tokens</dt><dd>{item.count} chunks</dd></div>)}</dl>
          {preview.data.table_warnings.length ? <ul className="notice error">{preview.data.table_warnings.map(item =>
            <li key={`${item.version_id}-${item.chunk_index}-${item.table_line}`}>Chunk {item.chunk_index + 1}: {item.message}</li>)}</ul>
            : <p className="muted">Table headers preserved.</p>}
          <PassageList passages={preview.data.chunks} catalog={catalog} />
        </section> : <section className="lab-panel lab-empty"><p className="muted">Preview chunks to inspect token lengths and source metadata.</p></section>}
    </div>}
    {tab === "Search Test" && <SearchPanel catalog={catalog} />}
    {tab === "Comparison" && <ComparisonPanel catalog={catalog} />}
  </>;
}

export function RetrievalLab() {
  const tracked = useJobs();
  const revision = tracked.jobs?.map(job => `${job.job_id}:${job.state}`).join(",") ?? "";
  const catalog = useResource<Catalog>(apiUrl("indexes"), revision);
  return <main className="lab">
    <h1>Retrieval Lab</h1>
    {catalog.loading && <p role="status">Loading indexes and source versions…</p>}
    {catalog.error && <ReadError message={catalog.error} retry={catalog.reload} />}
    {tracked.error && <ReadError message={tracked.error} retry={tracked.reload} />}
    {catalog.data && <Lab catalog={catalog.data} jobs={tracked.jobs ?? []} reloadJobs={tracked.reload} />}
  </main>;
}
