import { LlamaIndexAgent } from "@ag-ui/llamaindex";
import { CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";

const runtime = new CopilotRuntime({
  agents: { phase0: new LlamaIndexAgent({ url: "http://127.0.0.1:8430/agent/run" }) },
});

const handler = createCopilotRuntimeHandler({ runtime, basePath: "/api/copilotkit" });
export const GET = handler;
export const POST = handler;
