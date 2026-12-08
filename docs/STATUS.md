# Status

Phase 0 has resumed. The dependency lock, installed spike environment, and pinned Qdrant server have been verified. Later phases are pending.

## Phase 0, step 1, 2026-12-08

State: blocked

Commands:

| Command | Result |
| --- | --- |
| `uv --version` | Exit 0. uv 0.13.8 on arm64 macOS. |
| `UV_NO_CACHE=1 uv run --no-project --offline --python 3.12.16 python --version` | Exit 0. CPython 3.12.16. |
| `UV_NO_CACHE=1 uv lock --project spikes --python 3.12.16 --no-python-downloads` | Exit 2. DNS lookup for PyPI failed while fetching metadata for `llama-index-llms-openrouter`. |
| `UV_CACHE_DIR="$phase_cache" uv lock --offline --project spikes --python 3.12.16 --no-python-downloads` | Exit 1. The temporary copy of the local package cache lacks `llama-index-core`. |
| `docker image inspect qdrant/qdrant:v1.20.3 --format '{{.Id}}'` and `docker version --format '{{.Server.Version}}'` | Docker socket access denied by the execution environment. Image digest and server version remain unverified. |
| `node --version` and `pnpm --version` | Exit 0. Node v22.14.0 and pnpm 10.6.4 are installed. Client compatibility remains unverified. |
| `du -sh /Users/lucca/.cache/huggingface/hub/models--Qwen--Qwen3-Embedding-0.6B` | Exit 0. Existing 1.4 GiB cache with a snapshot directory for the candidate revision. |
| `git rev-parse --show-toplevel` | Exit 128. The workspace has no Git metadata. |

Result: Added the dependency manifest at `spikes/pyproject.toml`. Verified the installed CPython and uv pins and recorded them in `TECH_STACK.md`. Dependency compatibility and the Qdrant image digest still need local verification. [Docling 2.156.0 release files](https://pypi.org/project/docling/2.156.0/#files), [Qdrant v1.20.3 release](https://github.com/qdrant/qdrant/releases/tag/v1.20.3).

Expected cache growth on a cold download is about 1.2 GB for Qwen and a few hundred MB for Docling. This attempt downloaded no models.

Open issues: The lock could not be generated with available network and package cache access. A usable Docker daemon and Git checkout are also required. Phase 0 stopped at this step as required by the brief.

## Phase 0, step 1 resumed, 2026-12-08

State: in progress

| Command | Result |
| --- | --- |
| `UV_NO_CACHE=1 uv lock --project spikes --python 3.12.16 --no-python-downloads` | Exit 0 with approved registry access. 241 packages resolved. uv warned that `huggingface-hub==1.33.0` has no extra named `inference`. |
| `UV_NO_CACHE=1 uv sync --locked --project spikes --no-python-downloads` | Exit 0. 218 packages installed for arm64 macOS with CPython 3.12.16. Resolved versions are in `TECH_STACK.md` and `spikes/uv.lock`. |
| `docker version --format '{{.Server.Version}}'` | Exit 0. Docker server 27.5.1. |
| `docker pull qdrant/qdrant:v1.20.3` | Exit 0. Digest `sha256:688a2aad51c5d5321b475f797ba54d706c712988b80a20d4a56bc70b321f3649`. |
| `docker run --detach --rm --name knowledge-workspace-phase0-qdrant --publish 127.0.0.1::6333 qdrant/qdrant:v1.20.3` | Exit 0. Container `45ee841a99a4`. |
| `docker port knowledge-workspace-phase0-qdrant 6333/tcp` and `curl -fsS http://127.0.0.1:51294/` | Both exit 0. Qdrant reports version `1.20.3` and commit `0e7061a7ad2e0660ca7507ad154eb2e95e6f51c6`. |
| `git rev-parse --show-toplevel` | Exit 0. Git is initialized. The hooks directory contains sample hooks. |

Result: All Python package pins and the Qdrant image resolve. The Qwen snapshot directory matches the candidate revision and occupies 1.4 GiB before any load. The existing Docling Hub caches occupy 164 MiB for layout and 139 MiB for table models. The cold-download estimate recorded at the checkpoint still applies. This step fetched no model weights.

Open issues: The Qwen revision still needs to be confirmed during model load. Post-load cache sizes and client compatibility remain pending.

Needs owner: None for stack verification.

## Phase 0 verification results

| Brief item | Result |
| --- | --- |
| 1. Pins | Python lock and installation succeeded, and the pinned Qdrant server responded. Qwen model loading and the client check are pending. |
| 2. Web reader | Pending. Owner supplied the Matrice 4 Series and Dock 2 Chinese spec URLs. |
| 3. PDF to Markdown | Pending. Owner supplied the Matrice 4 Series Known Issues PDF URL. |
| 4. Qdrant hybrid search | Pending. The locked spike environment and disposable Docker server are available. |
| 5. Node relationships | Pending. The locked LlamaIndex environment is available. |
| 6. Tokenizer | Pending. The candidate snapshot exists locally. The Qwen3 tokenizer and splitter have yet to be exercised together. |
| 7. Embedding | Pending. The existing cache was measured. Model load, normalization and retrieval rank remain unverified. |
| 8. OpenRouter tool calling | Pending. Both required settings are present in `.env`. No API request was made. |
| 9. CopilotKit, AG-UI and LlamaIndex | Pending. The local Node and pnpm versions were observed. The integration and endpoint still need a live check. |
| 10. Markdown sections | Pending. The fixture probe still needs to run. |

Needs owner: None at the current checkpoint.
