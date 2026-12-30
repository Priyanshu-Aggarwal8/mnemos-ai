# Mnemos AI

Multi-tenant AI agent workspace built with FastAPI, Celery, Redis, PostgreSQL (`pgvector`), LangGraph, Angular 17, and Firebase Authentication. Repository: [Priyanshu-Aggarwal8/mnemos-ai](https://github.com/Priyanshu-Aggarwal8/mnemos-ai).

## Features

- Organization-scoped workspaces with invite-code joining and Fernet-encrypted BYOK Gemini API keys.
- Custom agents backed by LangGraph `create_react_agent` with PostgreSQL checkpointed memory.
- Custom Python tools validated in an isolated subprocess sandbox (AST checks blocking forbidden modules, calls, dunder traversal, and `__builtins__`, plus stdout isolation and risk classification).
- Human-in-the-loop approval for sensitive custom tools and MCP tools, bound to `org_id` in Redis.
- Model Context Protocol (MCP) client supporting Streamable HTTP (`application/json` and `text/event-stream` SSE) with optional guarded `stdio` transport.
- PDF RAG ingestion with batched `all-MiniLM-L6-v2` embeddings and PostgreSQL `pgvector` HNSW cosine search.
- Real-time task streaming over WebSockets authenticated with single-use Redis tickets (`ws_ticket`).
- Angular 17 frontend with Tailwind CSS, dark/light/system themes, resizable workspace panels, saved chat management, and tool/agent builders.

## Architecture

- `backend/main.py` — FastAPI app, startup schema setup, CORS, and routers (`/organizations`, `/agents`, `/documents`, `/tools`, `/users`, `/chats`, `/mcp`, `/health`).
- `backend/worker.py` — Celery worker executing agent runs and publishing updates to Redis Pub/Sub.
- `backend/agent_core.py` — LangGraph ReAct agent runner, lazy-cached embeddings, sandboxed custom tools, and MCP tool binding.
- `backend/embedding_client.py` — EmbedRoute HTTP adapter (`/v1/embeddings`, `/v1/rerank`, `/v1/route`) with lazy local `HuggingFaceEmbeddings` fallback.
- `backend/mcp_client.py` — Zero-extra-dependency JSON-RPC 2.0 MCP client (Streamable HTTP + optional `stdio`).
- `backend/tool_sandbox.py` & `tool_sandbox_runner.py` — AST static checks and subprocess runner.
- `backend/tool_approval.py` — Org-scoped Redis approval queue.
- `frontend/` — Angular 17 application targeting `environment.apiUrl`.
- `infrastructure/docker-compose.yml` — Redis, PostgreSQL (`pgvector`), FastAPI backend, and Celery worker.

## Backend Environment (`backend/.env`)

```env
DATABASE_URL=postgresql+asyncpg://admin:change-me-in-env@localhost:5432/agent_platform
MASTER_ENCRYPTION_KEY=<generate with Fernet.generate_key()>
REDIS_URL=redis://localhost:6379/0
REQUIRE_RAG_APPROVAL=false
MCP_TIMEOUT_SECONDS=30
ALLOW_MCP_STDIO=false
ALLOW_MCP_PRIVATE_URLS=false
SANDBOX_TIMEOUT_SECONDS=5

# Optional EmbedRoute accelerated sidecar
EMBEDROUTE_URL=
EMBEDROUTE_API_KEY=
EMBEDROUTE_MODEL=bge-small-en-v1.5
EMBEDROUTE_DIMENSIONS=384
EMBEDROUTE_RERANK_ENABLED=false
EMBEDROUTE_RERANK_CANDIDATES=20
EMBEDROUTE_RERANK_TOP_N=3
EMBEDROUTE_ROUTING_ENABLED=false
```

Place your Firebase service account JSON at `backend/firebase-adminsdk.json` or set `GOOGLE_APPLICATION_CREDENTIALS`.

## Running Locally

### Option 1: Docker Compose

```bash
cd infrastructure
docker compose up -d --build

# Optional: include EmbedRoute sidecar
docker compose --profile embedroute up -d --build
```

Services start on `localhost:8000` (API), `localhost:5432` (PostgreSQL), and `localhost:6379` (Redis).

### Option 2: Manual Development

```bash
# Backend API
cd backend
python -m venv venv
venv\Scripts\activate  # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Celery worker (second terminal)
cd backend
celery -A worker.celery_app worker --loglevel=info

# Frontend (third terminal)
cd frontend
npm install
npm start
```

Configure `frontend/src/environments/environment.ts` and `environment.prod.ts` with `apiUrl` and Firebase web config.

## Running Tests and Checks

```bash
# Backend unit and MCP integration tests
python -m unittest discover -s backend/tests -v

# Frontend type-check and build
cd frontend
npx tsc -p tsconfig.app.json --noEmit
npm run build
```

## Security Notes

- API keys and MCP authorization headers are encrypted at rest with `cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256).
- `POST /agents/run` returns a single-use `ws_ticket` required by `GET /agents/ws/{task_id}?ticket=...`.
- `POST /organizations/{org_id}/join` requires a matching `invite_code`, rotatable by org members.
- The Python subprocess sandbox blocks common static escapes and isolates stdout, but it is not a replacement for OS-level isolation (containers, `nsjail`, gVisor, or Wasmtime) in hostile multi-tenant environments.
- Set `ALLOW_MCP_STDIO=false` and `ALLOW_MCP_PRIVATE_URLS=false` in production cloud deployments.

## Accelerated Runtime

Mnemos AI supports [EmbedRoute](https://github.com/Priyanshu-Aggarwal8/EmbedRoute) as an optional Rust + `wgpu` sidecar for Vulkan/Metal/DX12/CPU-Lavapipe embeddings (`POST /v1/embeddings`), reranking (`POST /v1/rerank`), and semantic routing (`POST /v1/route`) with `X-Tenant-Id` cache isolation. When `EMBEDROUTE_URL` is set, PyTorch local embedding dependencies in `backend/requirements-local-embeddings.txt` are not required.

## License

MIT
