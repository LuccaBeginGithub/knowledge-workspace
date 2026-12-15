"use client";

import { useLanguage } from "../lib/language";

import { useCallback, useState } from "react";
import { apiUrl, documentUrl, useJobs, useResource, type Version, type Citation, type Source, type Target } from "../lib/workspace";
import { Copilot } from "./copilot";
import { Sources } from "./sources";
import { Viewer } from "./viewer";
import { Button } from "./ui/button";
import { Dialog, ReadError } from "./workspace-controls";

function CitationExcerpt({ citation, source, close }: { citation: Citation; source?: Source; close: () => void }) {
  const { t } = useLanguage();
  const doc = citation.document_id!;
  const version = citation.version_id!;
  const versions = useResource<Version[]>(citation.version_label ? null : documentUrl(doc, "versions"));
  const chunks = useResource<{id: string; text: string}[]>(citation.node_id
    ? documentUrl(doc, "chunks", version, { node_id: citation.node_id }) : null);
  const title = citation.document_title ?? source?.name ?? t("Source unavailable");
  const label = citation.version_label ?? versions.data?.find(item => item.version_id === version)?.version;
  const text = chunks.data?.find(item => item.id === citation.node_id)?.text;
  return <Dialog title={t("Citation excerpt")} onClose={close}>
    <p className="muted">{[title, label].filter(Boolean).join(" · ")}</p>
    {chunks.loading ? <p role="status">{t("Loading chunk…")}</p> : <>
      {citation.node_id && !text && <p className="muted">{t("Original chunk unavailable. Showing the saved quotation.")}</p>}
      <pre className="quote">{text ?? citation.quoted_text}</pre>
    </>}
    {chunks.error && <ReadError message={chunks.error} retry={chunks.reload} />}
    {versions.error && <ReadError message={versions.error} retry={versions.reload} />}
    <Button variant="outline" onClick={close}>{t("Close")}</Button>
  </Dialog>;
}

export function Workspace() {
  const { t } = useLanguage();
  const feed = useJobs();
  const jobs = feed.jobs ?? [];
  const revision = jobs.filter(job => job.state === "Ready").map(job => job.job_id).sort().join(",");
  const sources = useResource<Source[]>(apiUrl("documents"), revision);
  const [location, setLocation] = useState<Target | null>(null);
  const [selectedText, setSelectedText] = useState("");
  const [quotation, setQuotation] = useState<Citation | null>(null);
  const source = sources.data?.find(doc => doc.document_id === location?.document_id);
  const target = location && source ? location : null;

  const navigate = useCallback((destination: Target) => {
    setSelectedText("");
    setLocation(destination);
  }, []);

  function open(id: string) {
    navigate({ document_id: id, version_id: null, tab: "Original", page: null, section_id: null });
  }

  async function cite(citation: Citation, forceSection = false) {
    const { document_id, version_id, page_start, section_id } = citation;
    if (!document_id || !version_id) return;
    const destination = { document_id, version_id, tab: "Markdown", page: null, section_id } as Target;
    if (citation.node_id && !forceSection) setQuotation(citation);
    if (!forceSection && page_start) {
      try {
        const response = await fetch(documentUrl(document_id, "view", version_id), { cache: "no-store" });
        if (response.ok) {
          const view = await response.json();
          if (view.kind === "pdf" && page_start <= view.page_count) {
            navigate({ ...destination, tab: "Original", page: page_start, section_id: null });
            return;
          }
        }
      } catch {
        // The quotation stays available if the original cannot be opened.
      }
    }
    if (section_id) navigate(destination);
    else setQuotation(citation);
  }

  const activeVersion = target?.version_id ?? source?.active_version_id ?? null;
  const context = target && activeVersion ? {
    ...target, version_id: activeVersion, page: target.tab === "Original"
      ? (target.page ?? (source?.source_type === "pdf" ? 1 : null)) : null,
  } : null;
  return <main className="workspace" aria-label={t("Sales Workspace")}>
    <section className="pane sources" aria-labelledby="sources-title">
      <header className="pane-header"><h1 id="sources-title">{t("Product Knowledge")}</h1></header>
      {sources.loading && <p className="source-empty" role="status">{t("Loading product documents…")}</p>}
      {sources.error && <div className="source-empty"><ReadError message={sources.error} retry={sources.reload} /></div>}
      {sources.data && feed.error && <div className="source-empty"><ReadError message={feed.error} retry={feed.reload} /></div>}
      {sources.data && <Sources sources={sources.data} selected={target?.document_id ?? null} jobs={jobs}
        reloadJobs={feed.reload} onOpen={open} />}
    </section>
    <Viewer target={target} source={source} revision={revision} onTarget={navigate} onSelection={setSelectedText} />
    <section className="pane copilot" aria-labelledby="copilot-title">
      <header className="pane-header"><h2 id="copilot-title">{t("Technical Copilot")}</h2></header>
      <Copilot target={context} selectedText={selectedText} onNavigate={navigate} onCitation={cite} />
    </section>
    {quotation && <CitationExcerpt citation={quotation} source={sources.data?.find(doc => doc.document_id === quotation.document_id)}
      close={() => setQuotation(null)} />}
  </main>;
}
