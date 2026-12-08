"use client";

import { CopilotKitProvider, useAgent, useCopilotKit } from "@copilotkit/react-core/v2";
import { useEffect, useState } from "react";

function Probe() {
  const { agent, isReady } = useAgent({ agentId: "phase0" });
  const { copilotkit } = useCopilotKit();
  const [events, setEvents] = useState<string[]>([]);

  useEffect(() => {
    if (!isReady) return;
    const append = (event: string) => setEvents((items) => [...items, event]);
    const { unsubscribe } = agent.subscribe({
      onRunStartedEvent: () => { append("RUN_STARTED"); },
      onToolCallStartEvent: ({ event }) => { append(`TOOL_CALL_START ${event.toolCallId} ${event.toolCallName}`); },
      onToolCallArgsEvent: ({ event }) => { append(`TOOL_CALL_ARGS ${event.toolCallId} ${event.delta}`); },
      onToolCallEndEvent: ({ event }) => { append(`TOOL_CALL_END ${event.toolCallId}`); },
      onMessagesSnapshotEvent: ({ event }) => {
        const result = event.messages.find((message) => message.role === "tool");
        if (result?.role === "tool") append(`TOOL_SNAPSHOT ${result.toolCallId} ${result.content}`);
      },
      onRunFinishedEvent: () => { append("RUN_FINISHED"); },
    });
    return unsubscribe;
  }, [agent, isReady]);

  async function run() {
    setEvents([]);
    agent.setMessages([{ id: crypto.randomUUID(), role: "user", content: "Double 21." }]);
    try {
      await copilotkit.runAgent({ agent });
    } catch {
      setEvents((items) => [...items, "RUN_FAILED"]);
    }
  }

  return <main><h1>AG-UI tool streaming probe</h1>
    <button disabled={!isReady || agent.isRunning} onClick={run}>Run deterministic tool</button>
    <pre data-testid="events">{events.join("\n")}</pre>
  </main>;
}

export default function Page() {
  return <CopilotKitProvider runtimeUrl="/api/copilotkit"><Probe /></CopilotKitProvider>;
}
