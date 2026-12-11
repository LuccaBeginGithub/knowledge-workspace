# Phase 6: Hardening and packaging

**Start only after the owner accepts Phase 5.**

**Goal:** make the app safe to keep running, recoverable, and easy to start from a fresh clone. Use the code from earlier phases and `docs/STATUS.md`.

## Requirements

1. **Input safety.** Re-run the SSRF tests (private, loopback, link-local and metadata addresses, also via redirect), file size limit, and content-type checks by content, not extension. Add parser resource limits (a timeout and a page cap). Ask the owner whether virus scanning is needed if anyone else will upload.
2. **Backup and restore.** A script that backs up `data/app.db`, `data/original`, `data/parsed` and a Qdrant snapshot, and a restore procedure that is tested once. Document that any index can be rebuilt from Markdown and originals.
3. **Reindex check.** Delete the production collection, reindex from Markdown, and compare chunk counts per document version with the earlier counts.
4. **Local start.** A short README with one documented way to start Qdrant (Compose), the backend and the frontend, the model download size, and first-run time.
5. **Cost limits.** A daily token cap for agent runs, and token usage visible per conversation.
6. **Exposure.** If the app will be reachable beyond localhost, stop and ask. Authentication, HTTPS and multi-user isolation are not part of this project.

## The plan must prove

- A backup restores into a clean directory and the app answers a known question.
- Deleting the production collection and running Reindex restores identical chunk counts.
- README commands work from a fresh clone.
- The token cap stops a mocked run with a clear message.
- The full test suite passes.

## Stop and ask if

The owner wants other people to use the app. That needs a new spec.
