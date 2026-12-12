"use client";

import { useLanguage } from "../lib/language";

import { useEffect, useRef, type ReactNode } from "react";
import { Button } from "./ui/button";

export function ReadError({ message, retry }: { message: string; retry?: () => void }) {
  const { t, errorLabel } = useLanguage();
  return <div className="status-panel"><p className="notice error" role="alert">{errorLabel(message)}</p>
    {retry && <Button variant="outline" size="sm" onClick={retry}>{t("Retry")}</Button>}</div>;
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return <dialog ref={ref} className="workspace-dialog" aria-label={title} onCancel={onClose}>
    <h2>{title}</h2>{children}
  </dialog>;
}

export function ChunkMetadata({ chunk }: { chunk: Record<string, unknown> }) {
  const { t } = useLanguage();
  const fields = ["start_offset", "end_offset", "page_start", "page_end", "lang", "token_count"];
  return <details><summary>{t("Chunk metadata")}</summary>
    <dl className="chunk-metadata">{fields.filter(key => chunk[key] != null).map(key =>
      <div key={key}><dt>{t(key)}</dt><dd>{String(chunk[key])}</dd></div>
    )}</dl>
  </details>;
}
