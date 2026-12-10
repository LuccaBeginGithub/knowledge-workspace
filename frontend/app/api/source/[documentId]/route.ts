import { backendUrl } from "../../../../lib/runtime";

const identifier = /^[A-Za-z0-9_-]{1,128}$/;

export async function GET(request: Request, context: { params: Promise<{ documentId: string }> }) {
  const { documentId } = await context.params;
  const search = new URL(request.url).searchParams;
  const kb = search.get("kb_id") ?? "default";
  const version = search.get("version_id") ?? "";
  if (![documentId, kb, version].every((part) => identifier.test(part))) {
    return new Response("Invalid source reference", { status: 400 });
  }
  const scope = new URLSearchParams({ kb_id: kb, version_id: version });
  try {
    const response = await fetch(`${backendUrl}/documents/${documentId}/parsed?${scope}`, { cache: "no-store" });
    if (!response.ok) return new Response("Source unavailable", { status: response.status });
    return new Response(response.body, {
      headers: { "Content-Type": "text/plain; charset=utf-8", "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return new Response("Source unavailable", { status: 503 });
  }
}
