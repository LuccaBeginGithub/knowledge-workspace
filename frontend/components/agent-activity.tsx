"use client";

import { useState } from "react";
import { apiUrl, useResource, type Activity } from "../lib/workspace";
import { ReadError } from "./workspace-controls";

export type ActivityReference = {
  messageId: string;
  hasTrace: boolean;
  model?: string | null;
  summaries?: Activity[];
};

type ToolResult = { id: string; name: string; content: string };
type ModelCall = {
  model_requested: string;
  model_returned: string | null;
  provider_id: string | null;
  http_status: number | null;
  finish_reason: string | null;
  complete: boolean;
  messages: { role: string; content?: unknown; [field: string]: unknown }[];
  output: string;
  reasoning: string;
  reasoning_details: unknown[];
  tool_calls: { id: string | null; name: string; arguments: string }[];
  usage: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number; reasoning_tokens?: number } | null;
};
type Trace = { run_id: string; calls: ModelCall[]; tool_results: ToolResult[]; error: string | null };

function TraceText({ value }: { value: unknown }) {
  return <pre className="trace-text">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</pre>;
}

function Usage({ counts }: { counts: ModelCall["usage"] }) {
  return counts ? <dl className="trace-usage">
    <div><dt>Input tokens</dt><dd>{counts.prompt_tokens ?? "—"}</dd></div>
    <div><dt>Output tokens</dt><dd>{counts.completion_tokens ?? "—"}</dd></div>
    <div><dt>Total tokens</dt><dd>{counts.total_tokens ?? "—"}</dd></div>
    {counts.reasoning_tokens !== undefined && <div><dt>Reasoning tokens</dt><dd>{counts.reasoning_tokens}</dd></div>}
  </dl> : <p className="muted">Token usage unavailable for this call.</p>;
}

function Call({ call, number, results }: { call: ModelCall; number: number; results: Map<string, ToolResult> }) {
  return <details className="trace-call">
    <summary>LLM call {number} · {call.finish_reason ?? (call.complete ? "Finished" : "Incomplete")}
      {call.http_status !== null && call.http_status >= 400 && ` · HTTP ${call.http_status}`}</summary>
    <p className="muted">{call.model_returned ?? call.model_requested}{call.provider_id && ` · ${call.provider_id}`}</p>
    <Usage counts={call.usage} />
    <details>
      <summary>Input messages ({call.messages.length})</summary>
      {call.messages.map(({ role, content, ...fields }, index) =>
        <div className="trace-message" key={index}>
          <strong>{role === "system" ? "System prompt" : role}</strong>
          {content != null && <TraceText value={content} />}
          {Object.keys(fields).length > 0 && <TraceText value={fields} />}
        </div>)}
    </details>
    <details>
      <summary>Provider reasoning</summary>
      {call.reasoning && <TraceText value={call.reasoning} />}
      {call.reasoning_details.length > 0 && <details>
        <summary>Provider reasoning details ({call.reasoning_details.length})</summary>
        <TraceText value={call.reasoning_details} />
      </details>}
      {!call.reasoning && call.reasoning_details.length === 0 &&
        <p className="muted">The provider returned no reasoning for this call.</p>}
    </details>
    <details>
      <summary>Model output</summary>
      {call.output ? <TraceText value={call.output} /> : <p className="muted">No text output.</p>}
    </details>
    {call.tool_calls.length > 0 && <details>
      <summary>Selected tool calls ({call.tool_calls.length})</summary>
      {call.tool_calls.map((tool, index) => {
        const result = tool.id ? results.get(tool.id) : undefined;
        return <div className="trace-message" key={index}>
          <strong>{tool.name || "Tool name unavailable"}</strong>
          {tool.id && <p className="muted">{tool.id}</p>}
          {tool.arguments && <TraceText value={tool.arguments} />}
          {result ? <details><summary>Full tool result</summary><TraceText value={result.content} /></details>
            : <p className="muted">No result captured for this tool call.</p>}
        </div>;
      })}
    </details>}
  </details>;
}

export function ActivitySummaries({ items }: { items: Activity[] }) {
  return items.map((item, index) =>
    <div className="tool-call" key={index}>
      <div className="inline-between"><strong>{item.name}</strong>
        {item.latency_ms !== undefined && <span>{item.latency_ms} ms</span>}</div>
      <code>{JSON.stringify(item.arguments)}</code>
      <span>{item.summary ?? (item.result_chars !== undefined ? `${item.result_chars} characters` : "Running…")}</span>
    </div>);
}

export function AgentActivity({ reference, thread }: { reference: ActivityReference; thread: string }) {
  const [requested, setRequested] = useState(false);
  const path = `conversations/${encodeURIComponent(thread)}/messages/${encodeURIComponent(reference.messageId)}/trace`;
  const resource = useResource<Trace>(requested && reference.hasTrace ? apiUrl(path) : null);
  const trace = resource.data;
  const results = new Map(trace?.tool_results.map(result => [result.id, result]));
  const selectedIds = new Set(trace?.calls.flatMap(call => call.tool_calls.map(tool => tool.id)));
  const unmatchedResults = trace?.tool_results.filter(result => !selectedIds.has(result.id)) ?? [];
  return <details className="agent-activity" onToggle={event => {
    if (event.currentTarget.open) setRequested(true);
  }}>
    <summary>Agent activity{reference.model && ` · ${reference.model}`}{trace && ` · ${trace.calls.length} LLM ${trace.calls.length === 1 ? "call" : "calls"}`}</summary>
    {resource.loading && <p role="status">Loading agent trace…</p>}
    {resource.error && <ReadError message={resource.error} retry={resource.reload} />}
    {!reference.hasTrace && <>
      <p className="muted">A model trace was unavailable for this run.</p>
      <ActivitySummaries items={reference.summaries ?? []} />
    </>}
    {trace && <>
      <p className="muted">Run ID {trace.run_id}</p>
      {trace.error && <p className="chat-error">{trace.error}</p>}
      {trace.calls.length === 0 && <p className="muted">No LLM calls were captured.</p>}
      {trace.calls.map((call, index) => <Call key={index} call={call} number={index + 1} results={results} />)}
      {unmatchedResults.length > 0 && <details>
        <summary>Additional tool results</summary>
        {unmatchedResults.map(result => <details key={result.id}>
          <summary>{result.name}</summary><TraceText value={result.content} />
        </details>)}
      </details>}
    </>}
  </details>;
}
