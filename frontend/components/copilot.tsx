"use client";

import { CopilotKitProvider, useAgent, useCopilotKit } from "@copilotkit/react-core/v2";
import { useEffect, useState, type FormEvent } from "react";
import { agentId } from "../lib/runtime";
import { Button } from "./ui/button";

type Availability = "loading" | "ready" | "disabled" | "error";

type Citation = { citation_id: string; status: string; link: string | null };

function readCitations(value: unknown): Citation[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry) => {
    if (!entry || typeof entry.citation_id !== "string" || !/^C\d+$/.test(entry.citation_id)) return [];
    const link = entry.status === "verified" && typeof entry.link === "string" && entry.link.startsWith("/api/source/")
      ? entry.link : null;
    return [{ citation_id: entry.citation_id, status: entry.status, link }];
  });
}

function Chat() {
  const { agent, isReady } = useAgent({ agentId });
  const { copilotkit } = useCopilotKit();
  const [availability, setAvailability] = useState<Availability>("loading");
  const [attempt, setAttempt] = useState(0);
  const [input, setInput] = useState("");
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [messages, setMessages] = useState(() => agent.messages);
  const [citations, setCitations] = useState<Record<string, Citation[]>>({});

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/health", { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const health = await response.json();
        setAvailability(health.chat_configured ? "ready" : "disabled");
      })
      .catch(() => {
        if (!controller.signal.aborted) setAvailability("error");
      });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    if (!isReady) return;
    const { unsubscribe } = agent.subscribe({
      onMessagesChanged: ({ messages }) => { setMessages([...messages]); },
      onRunErrorEvent: ({ event }) => { setError(event.message); },
      onStateSnapshotEvent: ({ event }) => {
        const snapshot = event.snapshot;
        if (typeof snapshot?.citation_message_id === "string") {
          const messageId = snapshot.citation_message_id;
          setCitations((current) => ({ ...current, [messageId]: readCitations(snapshot.citations) }));
        }
      },
    });
    return unsubscribe;
  }, [agent, isReady]);

  const ready = availability === "ready" && isReady;
  const results = new Map(messages.flatMap((message) => (
    message.role === "tool" && typeof message.content === "string"
      ? [[message.toolCallId, message.content]] : []
  )));

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = input.trim();
    if (!ready || running || !content) return;
    setError("");
    setInput("");
    setRunning(true);
    const messages = [...agent.messages, { id: crypto.randomUUID(), role: "user" as const, content }];
    agent.setMessages(messages);
    setMessages(messages);
    try {
      const historyVersionIds = new URLSearchParams(window.location.search).getAll("historyVersionId");
      await copilotkit.runAgent({
        agent, forwardedProps: historyVersionIds.length ? { retrievalScope: { historyVersionIds } } : undefined,
      });
    } catch {
      setError((current) => current || "The chat connection failed. Try again.");
    } finally {
      setRunning(false);
    }
  }

  return (
    <>
      <div className="chat-content" role="log" aria-label="Copilot conversation">
        {availability === "loading" || (availability === "ready" && !isReady)
          ? <p role="status">Connecting to Copilot…</p> : null}
        {availability === "disabled" ? <p>Chat is disabled. Set a model and key in the backend’s .env file.</p> : null}
        {availability === "error" ? (
          <div className="status-panel">
            <p role="alert">Workspace backend unavailable.</p>
            <Button variant="outline" onClick={() => { setAvailability("loading"); setAttempt((count) => count + 1); }}>
              Retry
            </Button>
          </div>
        ) : null}
        {ready && messages.length === 0 ? <p>Ask a question about your documents.</p> : null}
        {messages.map((message) => {
          if (message.role !== "user" && message.role !== "assistant") return null;
          const content = typeof message.content === "string"
            ? message.content
            : message.content?.flatMap((part) => part.type === "text" ? [part.text] : []).join("");
          if (message.role === "user") return <p className="user-message" key={message.id}>{content}</p>;
          return (
            <div className="assistant-message" key={message.id}>
              {message.toolCalls?.map((call) => (
                <div key={call.id} className="tool-call">
                  <strong>{call.function.name}</strong>
                  <code>{call.function.arguments}</code>
                  {results.has(call.id) ? <span>Result <strong>{results.get(call.id)}</strong></span> : null}
                </div>
              ))}
              {content ? <p>{content}</p> : null}
              {citations[message.id]?.length ? (
                <ul aria-label="Citations" className="mt-2 flex flex-wrap gap-3">
                  {citations[message.id].map((citation) => (
                    <li key={citation.citation_id}>
                      {citation.link ? <a className="underline" href={citation.link}>{citation.citation_id}</a>
                        : <span>{citation.citation_id} · unsupported</span>}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          );
        })}
        {running ? <p role="status">Copilot is responding…</p> : null}
        {error ? <p className="chat-error" role="alert">{error}</p> : null}
      </div>
      <form className="composer" onSubmit={send}>
        <label htmlFor="chat-input" className="sr-only">Message Copilot</label>
        <textarea id="chat-input" value={input} onChange={(event) => setInput(event.target.value)}
          rows={2} placeholder="Message Copilot" disabled={!ready || running} />
        <Button type="submit" disabled={!ready || running || !input.trim()}>Send</Button>
      </form>
    </>
  );
}

export function Copilot() {
  return <CopilotKitProvider runtimeUrl="/api/copilotkit" showDevConsole={false}><Chat /></CopilotKitProvider>;
}
