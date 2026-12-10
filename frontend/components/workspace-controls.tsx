"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { Button } from "./ui/button";

export function ReadError({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="status-panel"><p className="notice error" role="alert">{message}</p>
    {retry && <Button variant="outline" size="sm" onClick={retry}>Retry</Button>}</div>;
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return <dialog ref={ref} className="workspace-dialog" aria-label={title} onCancel={onClose}>
    <h2>{title}</h2>{children}
  </dialog>;
}
