"use client";

import { useState } from "react";
import { Button } from "./ui/button";
import { ReadError } from "./workspace-controls";
import { errorText, postJson } from "../lib/workspace";
import { type Catalog, type Passage, type Recipe, type SearchSettings } from "../lib/lab";

const strategyNames: Record<string, string> = { sentence: "Sentence", markdown_then_sentence: "Markdown, then sentence" };

export function useLabRequest<T>() {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function request(operation: () => Promise<T>) {
    setError("");
    setBusy(true);
    try {
      const value = await operation();
      setData(value);
      return value;
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  return { data, error, busy, request, setData };
}

export function RecipeControls({ catalog, value, onChange }: {
  catalog: Catalog; value: Recipe; onChange: (value: Recipe) => void;
}) {
  const choices = catalog.choices;
  return <>
    <div className="lab-fields">
      <label className="field">Strategy<select value={value.strategy} onChange={event => onChange({ ...value, strategy: event.target.value })}>
        {choices.strategies.map(item => <option key={item} value={item}>{strategyNames[item]}</option>)}</select></label>
      <label className="field">Chunk size<select value={value.chunk_size}
        onChange={event => onChange({ ...value, chunk_size: Number(event.target.value) })}>
        {choices.chunk_sizes.map(item => <option key={item}>{item}</option>)}</select></label>
      <label className="field">Chunk overlap<select value={value.chunk_overlap}
        onChange={event => onChange({ ...value, chunk_overlap: Number(event.target.value) })}>
        {choices.chunk_overlaps.map(item => <option key={item}>{item}</option>)}</select></label>
      <label className="field">Embedding model<select value={value.embedding_model}
        onChange={event => onChange({ ...value, embedding_model: event.target.value })}>
        {choices.embedding_models.map(item => <option key={item}>{item}</option>)}</select></label>
      <label className="field">Sparse model<select value={value.sparse_model}
        onChange={event => onChange({ ...value, sparse_model: event.target.value })}>
        {choices.sparse_models.map(item => <option key={item}>{item}</option>)}</select></label>
    </div>
    <fieldset className="lab-versions stack"><legend>Document versions</legend>
      {catalog.versions.length ? <>
        <span className="inline">
          <Button type="button" size="sm" variant="outline" onClick={() => onChange({ ...value,
            version_ids: catalog.versions.filter(item => item.status === "ready").map(item => item.version_id),
          })}>Select active versions</Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => onChange({ ...value, version_ids: [] })}>Clear</Button>
        </span>
        {catalog.versions.map(item => <label key={item.version_id} className="inline">
          <input type="checkbox" checked={value.version_ids.includes(item.version_id)} onChange={event =>
            onChange({ ...value, version_ids: event.target.checked
              ? [...value.version_ids, item.version_id] : value.version_ids.filter(id => id !== item.version_id) })} />
          <span>{item.title || item.name} · {item.version}{item.status === "archived" && " (archived)"}</span>
        </label>)}
      </> : <p className="muted">Add a ready source in Workspace to build an index.</p>}
    </fieldset>
  </>;
}

export function SearchControls({ catalog, value, onChange }: {
  catalog: Catalog; value: SearchSettings; onChange: (value: SearchSettings) => void;
}) {
  const indexes = catalog.indexes.filter(item => item.status === "ready");
  const versionIds = indexes.find(item => item.index_config_id === value.index_config_id)?.document_version_ids ?? [];
  const versions = catalog.versions.filter(item => versionIds.includes(item.version_id));
  const documents = [...new Map(versions.map(item => [item.document_id, item.name])).entries()];
  return <div className="lab-fields">
    <label className="field lab-span">Index<select aria-label="Index" required value={value.index_config_id ?? ""}
      onChange={event => onChange({ ...value, index_config_id: event.target.value || null, version_ids: null, document_ids: null })}>
      <option value="">Select a ready index</option>
      {indexes.map(index => <option key={index.index_config_id} value={index.index_config_id}>
        {index.index_config_id === catalog.active_index_config_id ? "Active production · " : ""}{index.collection_name}
      </option>)}</select></label>
    <label className="field">Search mode<select aria-label="Search mode" value={value.mode}
      onChange={event => onChange({ ...value, mode: event.target.value as SearchSettings["mode"] })}>
      <option value="hybrid">Hybrid</option><option value="semantic">Semantic</option><option value="keyword">Keyword</option>
    </select></label>
    <label className="field">Top-k<input type="number" required min={1} max={catalog.choices.max_top_k} value={value.top_k}
      onChange={event => onChange({ ...value, top_k: Number(event.target.value) })} /></label>
    <label className="field">Score threshold<input type="number" step="any" placeholder="Any score" value={value.score_threshold ?? ""}
      onChange={event => onChange({ ...value, score_threshold: event.target.value === "" ? null : Number(event.target.value) })} /></label>
    <label className="field">Product<select value={value.product_ids?.[0] ?? ""}
      onChange={event => onChange({ ...value, product_ids: event.target.value ? [event.target.value] : null })}>
      <option value="">All products</option>
      {catalog.products.map(product => <option key={product.product_id} value={product.product_id}>{product.name}</option>)}
    </select></label>
    <label className="field">Document<select value={value.document_ids?.[0] ?? ""}
      onChange={event => onChange({ ...value, document_ids: event.target.value ? [event.target.value] : null, version_ids: null })}>
      <option value="">All documents</option>
      {documents.map(([id, name]) => <option value={id} key={id}>{name}</option>)}
    </select></label>
    <label className="field">File version<select value={value.version_ids?.[0] ?? ""}
      onChange={event => onChange({ ...value, version_ids: event.target.value ? [event.target.value] : null })}>
      <option value="">All eligible versions</option>
      {versions.filter(item => !value.document_ids || value.document_ids.includes(item.document_id)).map(item =>
        <option value={item.version_id} key={item.version_id}>{item.name} · {item.version}</option>)}
    </select></label>
  </div>;
}

export function PassageList({ passages, catalog }: { passages: Passage[]; catalog: Catalog }) {
  if (!passages.length) return <p className="muted">No passages returned.</p>;
  return <ol className="lab-passages stack">{passages.map((passage, ordinal) => {
    const version = catalog.versions.find(item => item.version_id === passage.version_id);
    return <li key={`${passage.node_id ?? passage.version_id}-${ordinal}`} className="lab-passage">
      <div className="inline-between">
        <strong>{passage.rank ? `Rank ${passage.rank}` : passage.token_count !== undefined
          ? `Chunk ${(passage.chunk_index ?? ordinal) + 1}` : "Evidence passage"}</strong>
        {passage.score != null && <span className="lab-mono">Score {passage.score.toPrecision(6)}</span>}
        {passage.token_count !== undefined && <span>{passage.token_count} tokens</span>}
      </div>
      <p className="muted">{version ? `${version.name} · ${version.version}` : passage.version_id}
        {passage.page_start !== null && ` · Page ${passage.page_start}${passage.page_end !== passage.page_start ? `–${passage.page_end}` : ""}`}
      </p>
      {passage.heading_path.length > 0 && <p className="muted">{passage.heading_path.join(" / ")}</p>}
      <p className="lab-passage-text">{passage.content}</p>
      {passage.used_as_context === false && <p className="muted">Outside the generation context budget.</p>}
      <details><summary>Metadata</summary><pre className="metadata">{JSON.stringify(
        Object.fromEntries(Object.entries(passage).filter(([key]) => key !== "content")), null, 2)}</pre></details>
    </li>;
  })}</ol>;
}

export function Metrics({ count, latency, tokens }: { count: number; latency: number | null; tokens: number | null }) {
  return <dl className="lab-metrics">
    <div><dt>Retrieved chunks</dt><dd>{count}</dd></div>
    <div><dt>Search latency</dt><dd>{latency === null ? "—" : `${latency.toFixed(1)} ms`}</dd></div>
    <div><dt>Context tokens</dt><dd>{tokens ?? "—"}</dd></div>
  </dl>;
}

export function RunNotes({ id, initial }: { id: string; initial: string }) {
  const [notes, setNotes] = useState(initial);
  const save = useLabRequest<{notes: string}>();
  return <form className="stack" onSubmit={event => {
    event.preventDefault();
    void save.request(() => postJson(`experiments/${id}`, { notes }, "PATCH"));
  }}>
    <label className="field">Notes<textarea aria-label="Notes" value={notes} maxLength={4000} rows={3}
      onChange={event => setNotes(event.target.value)} /></label>
    <div className="inline"><Button type="submit" size="sm" variant="outline" disabled={save.busy}>Save notes</Button>
      {save.data?.notes === notes && <span role="status" className="muted">Saved</span>}</div>
    {save.error && <ReadError message={save.error} />}
  </form>;
}
