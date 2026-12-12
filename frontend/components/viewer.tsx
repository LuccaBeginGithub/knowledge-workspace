"use client";

import { useLanguage } from "../lib/language";

import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { documentUrl, useResource, type Source, type Target, type Version } from "../lib/workspace";
import { Button } from "./ui/button";
import { ReadError } from "./workspace-controls";

type View = { kind: string; page_count: number | null; filename: string; version_id: string };
type Section = { section_id: string; title: string; level: number; start_line: number };
type Outline = { version_id: string; html: string; sections: Section[] };
type Chunk = {
  id: string; text: string; heading_path: string[]; chunk_index: number;
  page_start: number | null; page_end: number | null;
  previous_node_id: string | null; next_node_id: string | null;
  [key: string]: unknown;
};

const tabs = ["Original", "Markdown", "Chunks", "Versions"] as const;

function PageImage({ url, page }: { url: string; page: number }) {
  const { t } = useLanguage();
  const [state, setState] = useState("loading");
  const [attempt, setAttempt] = useState(0);
  return <div className="pdf-page" data-page={page}>
    {state === "loading" && <p role="status">{t("Loading page")} {page}…</p>}
    {state === "error" && <ReadError message={t("The page could not be loaded.")} retry={() => {
      setState("loading");
      setAttempt(value => value + 1);
    }} />}
    {state !== "error" && <Image key={attempt} src={url} unoptimized
      alt={t("PDF page {page}", { page })} width={800} height={1000}
      onLoad={() => setState("ready")} onError={() => setState("error")} />}
  </div>;
}

function MarkdownView({ target, version, revision, onTarget }: {
  target: Target; version: string; revision: string; onTarget: (target: Target) => void;
}) {
  const { t } = useLanguage();
  const root = useRef<HTMLDivElement>(null);
  const outline = useResource<Outline>(documentUrl(target.document_id, "outline", version), revision);
  useEffect(() => {
    if (!outline.data || !target.section_id) return;
    const heading = document.getElementById(target.section_id);
    const container = root.current;
    if (heading && container?.contains(heading)) {
      container.scrollTop += heading.getBoundingClientRect().top - container.getBoundingClientRect().top - 12;
    }
  }, [outline.data, target.section_id]);

  if (outline.loading) return <p className="viewer-status" role="status">{t("Loading Markdown…")}</p>;
  if (outline.error) return <div className="viewer-status"><ReadError message={outline.error} retry={outline.reload} /></div>;
  return <div className="markdown-layout">
    <nav aria-label={t("Document outline")} className="outline">
      <h3>{t("Outline")}</h3>
      {outline.data?.sections.length ? outline.data.sections.map(section =>
        <button type="button" key={section.section_id} aria-current={section.section_id === target.section_id ? "location" : undefined}
          style={{ paddingInlineStart: `${Math.max(0, section.level - 1) * 0.55 + 0.4}rem` }}
          onClick={() => onTarget({ ...target, version_id: version, section_id: section.section_id })}>
          {section.title}
        </button>) : <p className="muted">{t("No headings.")}</p>}
    </nav>
    <div ref={root} className="markdown-scroll" data-section={target.section_id ?? undefined}>
      {outline.data?.html ? <article className="markdown" dangerouslySetInnerHTML={{ __html: outline.data.html }} />
        : <p className="muted">{t("No parsed content.")}</p>}
    </div>
  </div>;
}

function ChunksView({ target, version, revision }: { target: Target; version: string; revision: string }) {
  const { t } = useLanguage();
  const chunks = useResource<Chunk[]>(documentUrl(target.document_id, "chunks", version), revision);
  const [focused, setFocused] = useState<string>();
  const current = chunks.data?.find(chunk => chunk.id === focused) ?? chunks.data?.[0];
  if (chunks.loading) return <p className="viewer-status" role="status">{t("Loading chunks…")}</p>;
  if (chunks.error) return <div className="viewer-status"><ReadError message={chunks.error} retry={chunks.reload} /></div>;
  if (!current) return <p className="viewer-status muted">{t("No indexed chunks for this version.")}</p>;
  return <div className="pane-scroll viewer-status stack" data-chunk={current.id}>
    <div className="inline-between chunk-navigation">
      <Button size="sm" variant="outline" disabled={!chunks.data?.some(chunk => chunk.id === current.previous_node_id)}
        onClick={() => setFocused(current.previous_node_id ?? undefined)}>{t("Previous chunk")}</Button>
      <span>{t("Chunk")} {current.chunk_index + 1} {t("of")} {chunks.data?.length}</span>
      <Button size="sm" variant="outline" disabled={!chunks.data?.some(chunk => chunk.id === current.next_node_id)}
        onClick={() => setFocused(current.next_node_id ?? undefined)}>{t("Next chunk")}</Button>
    </div>
    {current.heading_path.length > 0 && <p className="muted">{current.heading_path.join(" / ")}</p>}
    {current.page_start && <p className="muted">{t("Page")} {current.page_start}{current.page_end !== current.page_start ? `–${current.page_end}` : ""}</p>}
    <pre className="chunk-text">{current.text}</pre>
    <details><summary>{t("Chunk metadata")}</summary>
      <pre className="metadata">{JSON.stringify(Object.fromEntries(Object.entries(current).filter(([name]) => ["start_offset", "end_offset", "page_start", "page_end", "lang"].includes(name)).map(([name, value]) => [t(name), value])), null, 2)}</pre>
    </details>
  </div>;
}

function Original({ target, version, revision, onTarget }: {
  target: Target; version: string; revision: string; onTarget: (target: Target) => void;
}) {
  const { t } = useLanguage();
  const view = useResource<View>(documentUrl(target.document_id, "view", version), revision);
  const count = view.data?.page_count;
  const page = count ? Math.min(count, Math.max(1, target.page ?? 1)) : 1;
  useEffect(() => {
    if (count && target.page !== page) onTarget({ ...target, page });
  }, [count, onTarget, page, target]);
  if (view.loading) return <p className="viewer-status" role="status">{t("Opening original…")}</p>;
  if (view.error) return <div className="viewer-status"><ReadError message={view.error} retry={view.reload} /></div>;
  if (!view.data) return null;
  const download = documentUrl(target.document_id, "original", version);
  const pageUrl = documentUrl(target.document_id, `pages/${page}`, version);
  function openPage(value: number) {
    if (count && Number.isInteger(value) && value >= 1 && value <= count) {
      onTarget({ ...target, version_id: version, page: value, section_id: null });
    }
  }
  return <>
    <div className="viewer-toolbar inline-between">
      {count ? <div className="inline page-controls">
        <Button variant="outline" size="sm" aria-label={t("Previous page")} disabled={page === 1} onClick={() => openPage(page - 1)}>‹</Button>
        <form key={page} onSubmit={event => {
          event.preventDefault();
          openPage(Number(new FormData(event.currentTarget).get("page")));
        }}>
          <label>{t("Page")} <input type="number" name="page" aria-label={t("PDF page number")} min={1} max={count} defaultValue={page} /> {t("of")} {count}</label>
          <Button size="sm" variant="ghost" type="submit">{t("Go")}</Button>
        </form>
        <Button variant="outline" size="sm" aria-label={t("Next page")} disabled={page === count} onClick={() => openPage(page + 1)}>›</Button>
      </div> : <span className="muted">{view.data.kind.toUpperCase()}</span>}
      <div className="inline">
        {count && <a href={`${documentUrl(target.document_id, "original", version, { inline: "true" })}#page=${page}`}
          target="_blank" rel="noreferrer">{t("Open PDF")}</a>}
        <a href={download}>{t("Download")}</a>
      </div>
    </div>
    {count ? <div className="pane-scroll pdf-stage"><PageImage key={pageUrl} url={pageUrl} page={page} /></div>
      : view.data.kind === "html" ? <iframe className="snapshot" title={t("HTML snapshot")} sandbox=""
        src={documentUrl(target.document_id, "snapshot", version)} />
        : <p className="viewer-status muted">{t("Download the original or open the parsed Markdown.")}</p>}
  </>;
}

export function Viewer({ target, source, revision, onTarget, onSelection }: {
  target: Target | null;
  source: Source | undefined;
  revision: string;
  onTarget: (target: Target) => void;
  onSelection: (text: string) => void;
}) {
  const { t } = useLanguage();
  const versions = useResource<Version[]>(target ? documentUrl(target.document_id, "versions") : null, revision);
  const version = target?.version_id ?? source?.active_version_id;
  const label = versions.data?.find(row => row.version_id === version)?.version ?? source?.active_version;
  const body = useRef<HTMLDivElement>(null);
  function captureSelection() {
    const selection = window.getSelection();
    onSelection(selection?.anchorNode && selection.focusNode && body.current?.contains(selection.anchorNode)
      && body.current.contains(selection.focusNode) ? selection.toString().slice(0, 2000) : "");
  }
  return <section className="pane viewer" aria-labelledby="viewer-title">
    <header className="pane-header">
      <h2 id="viewer-title">{t("Document viewer")}</h2>
      {source && <div className="viewer-title"><strong>{source.name}</strong>{label && <span className="tag">{label}</span>}</div>}
    </header>
    {!target ? <div className="viewer-empty"><p className="empty-title">{t("No source selected")}</p><p>{t("Select a source to open it here.")}</p></div>
      : <>
        <nav className="viewer-tabs" aria-label={t("Document views")}>
          {tabs.map(tab => <button key={tab} type="button" aria-pressed={tab === target.tab}
            onClick={() => onTarget({ ...target, tab, page: null, section_id: null })}>{t(tab)}</button>)}
        </nav>
        <div ref={body} className="viewer-body" onPointerUp={captureSelection} onKeyUp={captureSelection}>
          {target.tab === "Versions" ? <div className="pane-scroll viewer-status stack">
            {versions.loading && <p role="status">{t("Loading versions…")}</p>}
            {versions.error && <ReadError message={versions.error} retry={versions.reload} />}
            {versions.data?.length === 0 && <p className="muted">{t("No versions yet.")}</p>}
            {versions.data?.map(row => <div className="version-row inline-between" key={row.version_id}>
              <div><strong>{row.version}</strong> <span className="tag">{t(row.version_id === source?.active_version_id ? "Active" : row.status === "archived" ? "Archived" : row.status)}</span>
                <p className="muted">{row.filename ?? row.title}</p></div>
              <Button variant="outline" size="sm" disabled={!["archived", "ready"].includes(row.status)}
                onClick={() => onTarget({ ...target, version_id: row.version_id, tab: "Original", page: null, section_id: null })}>
                {t("Open")} {row.version}
              </Button>
            </div>)}
          </div> : !version ? <p className="viewer-status muted">{t("This source has no ready version yet.")}</p>
            : target.tab === "Original" ? <Original target={target} version={version} revision={revision} onTarget={onTarget} />
              : target.tab === "Markdown" ? <MarkdownView target={target} version={version} revision={revision} onTarget={onTarget} />
                : <ChunksView key={version} target={target} version={version} revision={revision} />}
        </div>
      </>}
  </section>;
}
