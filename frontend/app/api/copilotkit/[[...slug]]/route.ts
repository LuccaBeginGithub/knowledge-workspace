import { LlamaIndexAgent } from "@ag-ui/llamaindex";
import { CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";
import { backendUrl } from "../../../../lib/backend";
import { agentId } from "../../../../lib/runtime";

const runtime = new CopilotRuntime({
  agents: { [agentId]: new LlamaIndexAgent({ url: `${backendUrl}/agent/run` }) },
});

const handler = createCopilotRuntimeHandler({ runtime, basePath: "/api/copilotkit" });
export const GET = handler;
export const POST = handler;
