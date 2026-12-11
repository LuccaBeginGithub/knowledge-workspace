import { backendUrl } from "../../../../lib/backend";

const id = "[A-Za-z0-9_-]{1,128}";
const routes: Record<string, RegExp> = {
  GET: new RegExp(`^(documents|documents/${id}/(?:versions|original|parsed|chunks|outline|view|snapshot|pages/[1-9][0-9]{0,8})|products|jobs(?:/${id})?|indexes(?:/production)?|conversations(?:/${id}(?:/messages/${id}/trace)?)?|experiments(?:/${id})?)$`),
  POST: new RegExp(`^(documents/(?:upload|url|${id}/versions)|products|jobs/${id}/retry|indexes/(?:reindex|build|${id}/activate)|chunking/preview|retrieval/test|experiments/run)$`),
  PATCH: new RegExp(`^(?:products|experiments)/${id}$`),
  DELETE: new RegExp(`^(?:documents|indexes)/${id}$`),
};
const query = new Set(["kb_id", "version_id", "limit", "inline", "confirmed"]);

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const path = (await context.params).path.join("/");
  if (!routes[request.method]?.test(path)) {
    return Response.json({ detail: "Unknown workspace resource." }, { status: 404 });
  }
  const params = new URL(request.url).searchParams;
  if ([...params.keys()].some(key => !query.has(key))) {
    return Response.json({ detail: "Invalid workspace parameters." }, { status: 400 });
  }
  const headers = new Headers();
  for (const key of ["content-type", "range", "if-range"]) {
    const value = request.headers.get(key);
    if (value) headers.set(key, value);
  }
  try {
    const options: RequestInit & { duplex: "half" } = {
      method: request.method, headers, body: request.body, duplex: "half",
      cache: "no-store", redirect: "error", signal: request.signal,
    };
    const upstream = await fetch(`${backendUrl}/${path}?${params}`, options);
    const outgoing = new Headers({ "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" });
    for (const key of ["content-type", "content-disposition", "content-security-policy", "content-range", "accept-ranges"]) {
      const value = upstream.headers.get(key);
      if (value) outgoing.set(key, value);
    }
    if (upstream.status >= 500) {
      return Response.json({ detail: "The workspace backend could not complete the request." }, { status: upstream.status });
    }
    return new Response(upstream.body, { status: upstream.status, headers: outgoing });
  } catch {
    return Response.json({ detail: "Workspace backend unavailable." }, { status: 503 });
  }
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
