import { backendUrl } from "../../../lib/runtime";

export async function GET() {
  try {
    const response = await fetch(`${backendUrl}/health`, { cache: "no-store", signal: AbortSignal.timeout(3000) });
    const { chat_configured } = await response.json();
    if (typeof chat_configured === "boolean") return Response.json({ chat_configured });
  } catch {
    // The status check is safe to retry in the workspace.
  }
  return Response.json({ error: "Workspace backend unavailable." }, { status: 503 });
}
