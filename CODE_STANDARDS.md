# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. Write modular functions. Don't put a bunch in one function.
7. Use LlamaIndex or Qdrant features before writing your own. Custom code is for SQLite logic, file storage, Markdown sections, product metadata, citation validation and the agent tools.
8. Plain functions and small modules. No class hierarchies, plugin systems or options the spec does not ask for.
9. Parameters come from `config.yaml`, never hard-coded. Only `backend/config.py` reads settings.
10. Never invent data. If a page number, offset or product ID is unknown, store null.
11. Frontend: TypeScript strict, pnpm, shadcn/ui components, every page handles empty, loading and error states, no secrets in the browser.
