"use client";

import { useLanguage } from "../lib/language";

import { CopilotKitProvider, useAgent, useCopilotKit } from "@copilotkit/react-core/v2";
import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import { agentId } from "../lib/runtime";
import { api, apiUrl, errorText, kbId, useResource, type Activity, type Citation, type Target } from "../lib/workspace";
import { ActivitySummaries, AgentActivity, type ActivityReference } from "./agent-activity";
import { Button } from "./ui/button";
import { ReadError } from "./workspace-controls";

type Props = {
  target: Target | null;
  selectedText: string;
  onNavigate: (target: Target) => void;
  onCitation: (citation: Citation, section?: boolean) => void;
};
type Conversation = { thread_id: string; title: string | null };
type Saved = {
  message_id: string; role: "user" | "assistant"; content: string | null; error: string | null;
  citations: Citation[]; tool_calls: Activity[]; has_agent_trace: 0 | 1; model_requested: string | null;
};

const savedThreadKey = "workspace-conversation";
const savedModelKey = "document-centric-model";
const views: Target["tab"][] = ["Original", "Markdown", "Chunks", "Versions"];

const suggestedQuestions = [
  "What is the rated output of [model], and under what conditions?",
  "How do [model A] and [model B] compare for this application?",
  "Does [model] support [capability], and what limits apply?",
  "What changed between [version A] and [version B] of [document]?",
];

function readCitations(value: unknown): Citation[] {
  if (!Array.isArray(value)) return [];
  return value.filter((entry): entry is Citation => entry && typeof entry.citation_id === "string" && /^[CE]\d+$/.test(entry.citation_id));
}

function verified(citation: Citation | undefined): citation is Citation & {link: string} {
  return Boolean(citation?.status === "verified" && citation.link?.startsWith("/api/source/")
    && citation.document_id && citation.version_id);
}

function Answer({ content, citations, onCitation }: {
  content: string; citations?: Citation[]; onCitation: Props["onCitation"];
}) {
  const { t } = useLanguage();
  return <div className="assistant-message"><p>{content.split(/(\[[CE]\d+\]|【[CE]\d+】)/).map((part, index) => {
    if (index % 2 === 0 || !citations) return <Fragment key={index}>{part}</Fragment>;
    const citation = citations.find(item => item.citation_id === part.slice(1, -1));
    if (!verified(citation)) return <span key={index} className="citation-unsupported" title={t("Unsupported citation")}>
      {part}<span className="citation-warning"> {t("Unsupported citation")}</span>
    </span>;
    return <a key={index} className="citation" href={citation.link} onClick={event => {
      event.preventDefault();
      onCitation(citation);
    }}>{part}</a>;
  })}</p>
  {citations?.filter(citation => verified(citation) && citation.page_start && citation.section_id).map(citation =>
    <button type="button" className="text-action" key={citation.citation_id} onClick={() => onCitation(citation, true)}>
      {t("Open cited section")} [{citation.citation_id}]
    </button>)}</div>;
}

function restoredTurns(history: Saved[]) {
  const messages: { id: string; role: Saved["role"]; content: string }[] = [];
  const traces: Record<string, ActivityReference> = {};
  const failures: Record<string, ActivityReference[]> = {};
  let question: { id: string; content: string } | undefined;
  let lastFailed = false;
  for (const item of history) {
    if (item.role === "user" && item.content) {
      if (!lastFailed || question?.content !== item.content) {
        question = { id: item.message_id, content: item.content };
        messages.push({ ...question, role: "user" });
      }
      lastFailed = false;
    } else if (item.role === "assistant") {
      const reference = { messageId: item.message_id, hasTrace: Boolean(item.has_agent_trace),
        summaries: item.tool_calls, model: item.model_requested };
      lastFailed = Boolean(item.error);
      if (lastFailed && question) {
        (failures[question.id] ??= []).push(reference);
      } else if (item.content) {
        messages.push({ id: item.message_id, role: item.role, content: item.content });
        traces[item.message_id] = reference;
      }
    }
  }
  return { messages, traces, failures, retry: lastFailed ? question : undefined };
}

function Chat({ target, selectedText, onNavigate, onCitation, thread, restore, onThread }: Props & {
  thread: string; restore: boolean; onThread: (id: string) => void;
}) {
  const { t } = useLanguage();
  const { agent, isReady } = useAgent({ agentId: `workspace-${thread}`, runtimeAgentId: agentId, threadId: thread });
  const { copilotkit } = useCopilotKit();
  const list = useResource<Conversation[]>(apiUrl("conversations"));
  const models = useResource<string[]>(apiUrl("agent/models"));
  const [preference, setPreference] = useState(() => localStorage.getItem(savedModelKey) ?? "");
  const model = models.data?.includes(preference) ? preference : models.data?.[0];
  const [input, setInput] = useState("");
  const [error, setError] = useState("");
  const [load, setLoad] = useState<{ id: string; pending?: boolean; error?: string }>({ id: thread, pending: restore });
  const [running, setRunning] = useState(false);
  const [retryQuestion, setRetryQuestion] = useState<{ id: string; content: string }>();
  const [messages, setMessages] = useState(() => agent.messages);
  const [citations, setCitations] = useState<Record<string, Citation[]>>({});
  const [activity, setActivity] = useState<Record<string, Activity>>({});
  const [traces, setTraces] = useState<Record<string, ActivityReference>>({});
  const [failures, setFailures] = useState<Record<string, ActivityReference[]>>({});
  const log = useRef<HTMLDivElement>(null);
  const activeRun = useRef("");
  const composing = useRef(false);
  const composerInput = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!isReady) return;
    const { unsubscribe } = agent.subscribe({
      onMessagesChanged: ({ messages }) => setMessages([...messages]),
      onRunStartedEvent: ({ event }) => { activeRun.current = event.runId; },
      onRunErrorEvent: ({ event }) => setError(event.message),
      onToolCallStartEvent: ({ event }) => setActivity(current => ({
        ...current, [`${activeRun.current}:${event.toolCallId}`]: { name: event.toolCallName, arguments: {} },
      })),
      onCustomEvent: ({ event }) => {
        if (event.name === "workspace.trace" && typeof event.value?.messageId === "string") {
          const { messageId, questionId, error, model } = event.value;
          const reference = { messageId, hasTrace: true, model };
          if (typeof questionId === "string" && typeof error === "string") {
            setFailures(current => ({ ...current, [questionId]: [...(current[questionId] ?? []), reference] }));
          } else {
            setTraces(current => ({ ...current, [messageId]: reference }));
          }
        }
        if (event.name === "workspace.activity" && typeof event.value?.toolCallId === "string") {
          const { toolCallId, ...item } = event.value;
          setActivity(current => ({ ...current, [`${activeRun.current}:${toolCallId}`]: item as Activity }));
        }
        if (event.name === "workspace.navigation") {
          const view = event.value;
          if (view && typeof view.document_id === "string" && typeof view.version_id === "string" && views.includes(view.tab)) {
            onNavigate(view as Target);
          }
        }
      },
      onStateSnapshotEvent: ({ event }) => {
        const snapshot = event.snapshot;
        if (typeof snapshot?.citation_message_id === "string") {
          const messageId = snapshot.citation_message_id;
          setCitations(current => ({ ...current, [messageId]: readCitations(snapshot.citations) }));
        }
      },
    });
    return unsubscribe;
  }, [agent, isReady, onNavigate]);

  async function openThread(id: string) {
    setError("");
    setRetryQuestion(undefined);
    setLoad({ id, pending: true });
    try {
      const history = id ? await api<Saved[]>(`conversations/${encodeURIComponent(id)}`) : [];
      const restored = restoredTurns(history);
      agent.setMessages(restored.messages);
      setMessages(restored.messages);
      if (id) localStorage.setItem(savedThreadKey, id);
      else localStorage.removeItem(savedThreadKey);
      setCitations(Object.fromEntries(history.map(item => [item.message_id, readCitations(item.citations)])));
      setTraces(restored.traces);
      setFailures(restored.failures);
      if (restored.retry) {
        setError("The last request failed.");
        setRetryQuestion(restored.retry);
      }
      setLoad({ id });
    } catch (failure) {
      setLoad({ id, error: errorText(failure) });
    }
  }

  const initial = useRef(false);
  useEffect(() => {
    if (!isReady || initial.current) return;
    initial.current = true;
    if (restore) queueMicrotask(() => void openThread(thread));
    // The saved thread is restored once, after the agent connects.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isReady, restore, thread]);

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages, error]);

  const ready = Boolean(model) && isReady && !load.pending;

  async function run(question: { id: string; content: string }, retry = false) {
    if (!ready || running || !question.content.trim()) return;
    setError("");
    setActivity({});
    setRetryQuestion(question);
    setRunning(true);
    setInput("");
    localStorage.setItem(savedThreadKey, thread);
    const failedIndex = agent.messages.findIndex(message => message.id === question.id);
    const previous = retry && failedIndex >= 0 ? agent.messages.slice(0, failedIndex) : agent.messages;
    const next = [...previous, { ...question, role: "user" as const }];
    agent.setMessages(next);
    setMessages(next);
    try {
      const hasDocument = Boolean(target?.version_id);
      await copilotkit.runAgent({ agent, forwardedProps: { model, workspaceState: {
        knowledge_base_id: kbId, thread_id: thread,
        active_document_id: hasDocument ? target?.document_id : null,
        active_version_id: target?.version_id ?? null,
        active_page: hasDocument && target?.tab === "Original" ? target.page : null,
        active_section_id: hasDocument && target?.tab === "Markdown" ? target.section_id : null,
        selected_sources: target?.version_id ? [target.document_id] : [],
        selected_text: hasDocument ? selectedText.slice(0, 2000) : "",
      } } });
    } catch {
      setError(current => current || "The chat connection failed. Try again.");
    } finally {
      setRunning(false);
      list.reload();
    }
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run({ id: crypto.randomUUID(), content: input.trim() });
  }

  return <>
    <div className="conversation-toolbar">
      <label className="sr-only" htmlFor="conversation-picker">{t("Conversation")}</label>
      <select id="conversation-picker" value={thread} disabled={running || load.pending || !isReady}
        onChange={event => onThread(event.target.value)}>
        {!list.data?.some(chat => chat.thread_id === thread) && <option value={thread}>{t("New conversation")}</option>}
        {list.data?.map(chat => <option value={chat.thread_id} key={chat.thread_id}>{chat.title ?? t("Untitled conversation")}</option>)}
      </select>
      <Button size="sm" disabled={running || load.pending || !isReady} onClick={() => onThread("")}><span aria-hidden="true">＋</span> {t("New Chat")}</Button>
    </div>
    <div ref={log} className="chat-content" role="log" aria-label={t("Technical Copilot conversation")}>
      {load.pending && <p role="status">{t("Loading conversation…")}</p>}
      {load.error && <ReadError message={load.error} retry={() => void openThread(load.id)} />}
      {model && list.error && <ReadError message={list.error} retry={list.reload} />}
      {(models.loading || (model && !isReady)) && <p role="status">{t("Connecting to Technical Copilot…")}</p>}
      {models.data?.length === 0 && <p>{t("Chat is disabled. Set a model and key in the backend’s .env file.")}</p>}
      {models.error && <ReadError message={models.error} retry={models.reload} />}
      {!load.pending && !load.error && messages.length === 0 && <div className="stack">
        <p className="muted">{t("Add product documents to check a customer’s technical question against the source. Select a question below to customize it.")}</p>
        {suggestedQuestions.map(question => <Button key={question} type="button" size="sm" variant="outline"
          className="justify-start text-left" disabled={!ready || running} onClick={() => {
            setInput(t(question));
            composerInput.current?.focus();
          }}>{t(question)}</Button>)}
      </div>}
      {messages.map(message => {
        if (message.role !== "user" && message.role !== "assistant") return null;
        const content = typeof message.content === "string" ? message.content
          : message.content?.flatMap(part => part.type === "text" ? [part.text] : []).join("");
        if (!content) return null;
        if (message.role === "user") return <div key={message.id}>
          <p className="user-message">{content}</p>
          {failures[message.id]?.map(reference => <div className="failed-turn" key={reference.messageId}>
            <p className="chat-error">{t("Agent run failed.")}</p>
            <AgentActivity reference={reference} thread={thread} />
          </div>)}
        </div>;
        const reference = traces[message.id];
        return <div className="assistant-turn" key={message.id}>
          <Answer content={content} citations={citations[message.id]} onCitation={onCitation} />
          {reference && <AgentActivity reference={reference} thread={thread} />}
        </div>;
      })}
      {running && <div>
        <p role="status">{t("Technical Copilot is responding…")}</p>
        {Object.keys(activity).length > 0 && <details className="agent-activity">
          <summary>{t("Agent Activity")}</summary>
          <ActivitySummaries items={Object.values(activity)} />
        </details>}
      </div>}
      {error && <ReadError message={error} retry={retryQuestion && !running ? () => void run(retryQuestion, true) : undefined} />}
    </div>
    <form className="composer" onSubmit={send}>
      <label htmlFor="chat-input" className="sr-only">{t("Message Technical Copilot")}</label>
      <textarea ref={composerInput} id="chat-input" value={input} onChange={event => setInput(event.target.value)}
        onCompositionStart={() => { composing.current = true; }}
        onCompositionEnd={() => { composing.current = false; }}
        onKeyDown={event => {
          if (event.key !== "Enter" || event.shiftKey || composing.current ||
              event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
          event.preventDefault();
          if (!event.repeat) event.currentTarget.form?.requestSubmit();
        }}
        rows={2} placeholder={t("Ask about a specification, model or operating limit…")} disabled={!ready || running} />
      <div className="composer-actions">
        <label className="field">{t("Model")}
          <select value={model ?? ""} disabled={!model || running} onChange={event => {
            setPreference(event.target.value);
            localStorage.setItem(savedModelKey, event.target.value);
          }}>
            {!model && <option value="">—</option>}
            {models.data?.map(id => <option key={id} value={id}>{id}</option>)}
          </select>
        </label>
        <Button type="submit" disabled={!ready || running || !input.trim()}>{t("Send")}</Button>
      </div>
    </form>
  </>;
}

export function Copilot(props: Props) {
  const { t } = useLanguage();
  const [session, setSession] = useState<{ id: string; restore: boolean }>();
  useEffect(() => {
    const saved = localStorage.getItem(savedThreadKey);
    queueMicrotask(() => setSession({ id: saved || crypto.randomUUID(), restore: Boolean(saved) }));
  }, []);
  function switchThread(id: string) {
    if (id) localStorage.setItem(savedThreadKey, id);
    else localStorage.removeItem(savedThreadKey);
    setSession({ id: id || crypto.randomUUID(), restore: Boolean(id) });
  }
  if (!session) return <p className="source-empty" role="status">{t("Loading conversation…")}</p>;
  return <CopilotKitProvider runtimeUrl="/api/copilotkit" showDevConsole={false}>
    <Chat {...props} key={session.id} thread={session.id} restore={session.restore} onThread={switchThread} />
  </CopilotKitProvider>;
}
