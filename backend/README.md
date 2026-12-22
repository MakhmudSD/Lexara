# Lexara backend

The FastAPI API handles authentication, workspace access, file ingestion, document chat, and legal and web-assisted research. PostgreSQL stores workspace records, passages, and pgvector embeddings.

See the [root README](../README.md#run-locally) for local setup and test commands. The current public API is hosted on [Render](https://lexara-api-ijbt.onrender.com/health).

## Configuration

Copy [`.env.example`](.env.example) to `.env` and configure the services you use.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string. Alembic enables pgvector. |
| `JWT_SECRET_KEY` | Secret used to sign authentication tokens. |
| `OPENAI_API_KEY` | Credentials for embeddings and chat completions. |
| `OPENAI_BASE_URL` | Optional OpenAI-compatible API URL. |
| `EMBEDDING_MODEL` | Defaults to `text-embedding-3-small`. Stored and query vectors must use the same model. |
| `EMBEDDING_DIMENSION` | Defaults to 1536, which matches the pgvector column. |
| `CHAT_MODEL` | Defaults to `gpt-4o-mini`. |
| `ENABLE_RERANKING` | Enables the optional cross-encoder reranker. |
| `TAVILY_API_KEY` | Enables web search for research. |
| `LEXARA_LEGAL_ORG_ID` | Identifies the organization hosting the legal corpus. |
| `PADDLE_WEBHOOK_SECRET` | Required to receive Paddle billing events. |

## Main endpoints

| Endpoint | Purpose |
| --- | --- |
| `POST /auth/register`, `POST /auth/login` | Create an account or sign in and receive a JWT. |
| `GET /workspaces` | List accessible workspaces. |
| `POST /documents/upload` | Accept a PDF, DOCX, or TXT file and queue indexing. |
| `GET /documents/{document_id}/status` | Check indexing status. |
| `POST /chat/query`, `POST /chat/stream` | Retrieve relevant passages and answer with sources. |
| `GET /legal/workspaces` | List available legal corpus workspaces. |
| `POST /research/stream` | Stream a web-assisted research report. |
| `GET /health` | Check API/database availability and report the Render Git revision when known. |

## Pinned runtime and offline evaluation profiles

On Linux x86_64 with CPython 3.11.15, install `requirements-runtime-linux-x86_64.txt` for the core API and tests. The CI backend job uses this profile; it doesn't install PyTorch or download model weights. For local offline embeddings or opt-in cross-encoder reranking, use `requirements-eval-linux-x86_64.txt` instead. It adds the pinned official CPU-only PyTorch wheel. The benchmark requires an existing local MiniLM snapshot; pass its directory explicitly and use `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1`. On other platforms retain the existing install guidance; the Linux CPU wheel is not portable.

Docker/Render and Railway keep their existing dependency install in this change. Before migrating production, separately verify the runtime setting for reranking and test the intended image. Lean installs do not supply the optional reranker.
