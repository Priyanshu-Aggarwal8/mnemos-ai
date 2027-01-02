from contextlib import asynccontextmanager
import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI
from config import settings
from database import engine, Base
import models
from routers import organizations, agents, documents, tools, users, chats, mcp, governance, harness_api
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)

        await conn.execute(text(
            "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS invite_code VARCHAR"
        ))

        await conn.execute(text(
            "UPDATE organizations SET invite_code = replace(gen_random_uuid()::text, '-', '') "
            "WHERE invite_code IS NULL"
        ))

        await conn.execute(text(
            "ALTER TABLE custom_tools ADD COLUMN IF NOT EXISTS risk_tier VARCHAR DEFAULT 'unknown'"
        ))

        await conn.execute(text(
            "ALTER TABLE custom_tools ADD COLUMN IF NOT EXISTS sandbox_status VARCHAR DEFAULT 'pending'"
        ))

        await conn.execute(text(
            "ALTER TABLE custom_tools ADD COLUMN IF NOT EXISTS sandbox_report TEXT"
        ))

        # Create column correctly as BOOLEAN for new databases
        await conn.execute(text(
            "ALTER TABLE custom_tools ADD COLUMN IF NOT EXISTS requires_approval BOOLEAN DEFAULT FALSE"
        ))

        # One-time migration for older deployments where the column was created as VARCHAR
        await conn.execute(text("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'custom_tools'
                AND column_name = 'requires_approval'
                AND data_type = 'character varying'
            ) THEN
                ALTER TABLE custom_tools
                ALTER COLUMN requires_approval DROP DEFAULT;

                ALTER TABLE custom_tools
                ALTER COLUMN requires_approval TYPE BOOLEAN
                USING (
                    CASE
                        WHEN lower(requires_approval) IN ('true', '1', 'yes')
                        THEN TRUE
                        ELSE FALSE
                    END
                );

                ALTER TABLE custom_tools
                ALTER COLUMN requires_approval SET DEFAULT FALSE;
            END IF;
        END $$;
        """))

        # HNSW index works properly even when created before bulk document inserts
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw "
            "ON document_chunks USING hnsw (embedding vector_cosine_ops)"
        ))

        # Full-text GIN index for hybrid BM25 + dense vector RAG
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS idx_document_chunks_fts "
            "ON document_chunks USING gin (to_tsvector('english', content))"
        ))

        # Local-first multi-provider & governance columns for existing DBs
        await conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR NOT NULL DEFAULT 'owner'"
        ))
        await conn.execute(text(
            "ALTER TABLE custom_tools ADD COLUMN IF NOT EXISTS runtime VARCHAR NOT NULL DEFAULT 'cpu_sandbox'"
        ))
        await conn.execute(text(
            "ALTER TABLE agent_definitions ADD COLUMN IF NOT EXISTS provider VARCHAR NOT NULL DEFAULT 'google'"
        ))
        await conn.execute(text(
            "ALTER TABLE agent_definitions ADD COLUMN IF NOT EXISTS base_url VARCHAR"
        ))
        await conn.execute(text(
            "ALTER TABLE agent_definitions ADD COLUMN IF NOT EXISTS graph_json TEXT"
        ))
        await conn.execute(text(
            "ALTER TABLE agent_definitions ADD COLUMN IF NOT EXISTS harness_config_json TEXT DEFAULT '{}'"
        ))

        # Allow one secret per (org_id, provider) instead of single secret per org
        await conn.execute(text(
            "ALTER TABLE organization_secrets DROP CONSTRAINT IF EXISTS organization_secrets_org_id_key"
        ))
        await conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_org_secrets_org_provider "
            "ON organization_secrets (org_id, provider)"
        ))

    yield

app = FastAPI(
    title="Mnemos",
    lifespan=lifespan
)

origins = [
    "http://localhost:4200",
    "http://127.0.0.1:4200",
    "https://project-dd94ff34-4f30-4abf-bdc.web.app",
    "https://project-dd94ff34-4f30-4abf-bdc.firebaseapp.com",
    "https://enterprise-ai-498317.web.app",
    "https://enterprise-ai-498317.firebaseapp.com",
]
if settings.extra_cors_origins:
    origins.extend(
        [o.strip().rstrip("/") for o in settings.extra_cors_origins.split(",") if o.strip()]
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(organizations.router)
app.include_router(agents.router)
app.include_router(documents.router)
app.include_router(tools.router)
app.include_router(users.router)
app.include_router(chats.router)
app.include_router(mcp.router)
app.include_router(governance.router)
app.include_router(harness_api.router)

@app.get("/health")
async def health_check():
    db_status = "ok"
    redis_status = "ok"
    embedroute_status = "disabled"

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"error: {type(exc).__name__}"

    try:
        r = aioredis.from_url(settings.normalized_redis_url)
        try:
            await r.ping()
        finally:
            await r.aclose()
    except Exception as exc:
        redis_status = f"error: {type(exc).__name__}"

    if settings.embedroute_url:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(f"{settings.embedroute_url.rstrip('/')}/v1/models")
                embedroute_status = "online" if resp.status_code == 200 else f"http_{resp.status_code}"
        except Exception as exc:
            embedroute_status = f"offline: {type(exc).__name__}"

    overall = "ok" if db_status == "ok" and redis_status == "ok" else "degraded"
    import security as _security

    return {
        "status": overall,
        "database": db_status,
        "redis": redis_status,
        "embedroute": embedroute_status,
        "firebase_project_id": _security._firebase_project_id,
        "local_dev_auth": bool(settings.local_dev_auth),
        "message": "API Gateway health check complete.",
    }