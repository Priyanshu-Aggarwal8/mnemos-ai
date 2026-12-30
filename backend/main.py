from contextlib import asynccontextmanager
from fastapi import FastAPI
from database import engine, Base
import models
from routers import organizations, agents, documents, tools, users, chats, mcp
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

    yield

app = FastAPI(
    title="Mnemos",
    lifespan=lifespan
)

origins = [
    "http://localhost:4200",
    "http://127.0.0.1:4200",
    "https://project-dd94ff34-4f30-4abf-bdc.web.app",
    "https://project-dd94ff34-4f30-4abf-bdc.firebaseapp.com"
]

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

@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "message": "API Gateway and Database connected."
    }