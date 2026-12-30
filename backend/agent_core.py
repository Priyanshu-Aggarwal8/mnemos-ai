import json
import logging
import re
import redis
import psycopg
from dotenv import load_dotenv

load_dotenv()

from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.postgres import PostgresSaver
from langchain_core.tools import tool, StructuredTool
from auth_utils import decrypt_api_key
from config import settings
from embedding_client import embed_query, rerank_documents, route_prompt
from llm_provider import DEFAULT_MODEL, DEFAULT_PROVIDER, build_chat_model
from mcp_client import McpClientError, build_mcp_client
from tool_sandbox import execute_tool_safely
from tool_approval import request_tool_approval

logger = logging.getLogger(__name__)
redis_client = redis.from_url(settings.redis_url)
sync_db_url = settings.database_url.replace("+asyncpg", "")
_checkpointer_initialized = False


def _load_agent_config(org_id: str, agent_id: str | None) -> tuple[str, str, str, str, str | None]:
    """Returns (system_prompt, model_name, agent_purpose, provider, base_url)."""
    default_system = (
        "You are a helpful enterprise AI assistant. Use available tools and "
        "company documents to answer questions accurately and concisely."
    )
    default_model = DEFAULT_MODEL
    default_purpose = "General assistant"
    default_provider = DEFAULT_PROVIDER

    if not agent_id:
        return default_system, default_model, default_purpose, default_provider, None

    with psycopg.connect(sync_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT system_prompt, model_name, purpose, provider, base_url
                FROM agent_definitions
                WHERE id = %s AND org_id = %s
                """,
                (agent_id, org_id),
            )
            row = cur.fetchone()
            if row:
                return (
                    row[0] or default_system,
                    row[1] or default_model,
                    row[2] or default_purpose,
                    (row[3] or default_provider).lower().strip(),
                    row[4],
                )

    return default_system, default_model, default_purpose, default_provider, None


def reciprocal_rank_fusion(
    dense_rows: list[tuple[str, str, str]],
    lexical_rows: list[tuple[str, str, str]],
    *,
    k: int = 60,
) -> list[dict[str, object]]:
    """Merge dense and BM25/FTS candidate lists via Reciprocal Rank Fusion.

    Each row tuple is `(chunk_id, filename, content)`.
    """
    fused: dict[str, dict[str, object]] = {}
    for rank, (chunk_id, filename, content) in enumerate(dense_rows, start=1):
        entry = fused.setdefault(
            str(chunk_id),
            {"id": str(chunk_id), "filename": filename, "content": content, "rrf": 0.0},
        )
        entry["rrf"] = float(entry["rrf"]) + 1.0 / (k + rank)

    for rank, (chunk_id, filename, content) in enumerate(lexical_rows, start=1):
        entry = fused.setdefault(
            str(chunk_id),
            {"id": str(chunk_id), "filename": filename, "content": content, "rrf": 0.0},
        )
        entry["rrf"] = float(entry["rrf"]) + 1.0 / (k + rank)

    return sorted(fused.values(), key=lambda item: float(item["rrf"]), reverse=True)


def _requires_approval_flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").lower() in {"true", "1", "yes"}


def run_agent_workflow(
    prompt: str,
    task_id: str,
    api_key: str | None,
    session_id: str,
    org_id: str,
    agent_id: str | None = None,
):
    system_prompt, model_name, agent_purpose, provider, base_url = _load_agent_config(org_id, agent_id)
    full_system = f"{system_prompt}\n\nAgent purpose: {agent_purpose}"

    llm = build_chat_model(
        provider=provider,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        temperature=0,
    )
    channel_name = f"channel_{task_id}"

    @tool
    def search_company_documents(query: str) -> str:
        """Search the company's private uploaded documents using hybrid dense + lexical RAG. Use this whenever the user asks about specific company knowledge, files, or reports."""
        if settings.require_rag_approval:
            _, approved = request_tool_approval(
                task_id=task_id,
                channel_name=channel_name,
                tool_name="search_company_documents",
                tool_id="builtin:search_company_documents",
                risk_tier="sensitive",
                args_preview=f"query={query[:200]}",
                org_id=org_id,
            )
            if not approved:
                return "Error: Document search denied by user."

        query_vector = embed_query(query, tenant_id=org_id)
        vector_str = f"[{','.join(map(str, query_vector))}]"
        use_rerank = bool(settings.embedroute_url and settings.embedroute_rerank_enabled)
        candidate_limit = max(6, settings.embedroute_rerank_candidates) if use_rerank else 6
        top_n = max(1, settings.embedroute_rerank_top_n)

        with psycopg.connect(sync_db_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text, filename, content
                    FROM document_chunks
                    WHERE org_id = %s
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (org_id, vector_str, candidate_limit),
                )
                dense_rows = cur.fetchall()

                cur.execute(
                    """
                    SELECT id::text, filename, content
                    FROM document_chunks
                    WHERE org_id = %s
                      AND to_tsvector('english', content) @@ plainto_tsquery('english', %s)
                    ORDER BY ts_rank_cd(to_tsvector('english', content), plainto_tsquery('english', %s)) DESC
                    LIMIT %s
                    """,
                    (org_id, query, query, candidate_limit),
                )
                lexical_rows = cur.fetchall()

        fused = reciprocal_rank_fusion(dense_rows, lexical_rows)
        if not fused:
            return "No relevant documents found for this query."

        docs = [str(item["content"]) for item in fused]
        if use_rerank and len(docs) > 1:
            ranked = rerank_documents(query, docs, top_n=top_n, tenant_id=org_id)
            selected = [(fused[idx], score) for idx, score in ranked]
        else:
            selected = [(item, float(item["rrf"])) for item in fused[:top_n]]

        citations = [
            {
                "chunk_id": item["id"],
                "filename": item["filename"],
                "score": round(score, 4),
            }
            for item, score in selected
        ]
        redis_client.publish(
            channel_name,
            json.dumps(
                {
                    "status": "processing",
                    "step": "citations",
                    "message": f"Retrieved {len(citations)} cited chunk(s).",
                    "citations": citations,
                }
            ),
        )

        formatted_chunks = [
            f"[Source: {item['filename']} | chunk={str(item['id'])[:8]} | score={score:.4f}]\n{item['content']}"
            for item, score in selected
        ]
        return "\n\n---\n\n".join(formatted_chunks)

    tools = [search_company_documents]

    with psycopg.connect(sync_db_url) as conn:
        with conn.cursor() as cur:
            if agent_id:
                cur.execute(
                    """
                    SELECT ct.id, ct.name, ct.description, ct.python_code,
                           ct.risk_tier, ct.requires_approval, ct.sandbox_status
                    FROM custom_tools ct
                    INNER JOIN agent_tool_bindings atb ON atb.tool_id = ct.id
                    WHERE atb.agent_id = %s AND ct.org_id = %s
                    """,
                    (agent_id, org_id),
                )
            else:
                cur.execute(
                    "SELECT id, name, description, python_code, risk_tier, requires_approval, sandbox_status "
                    "FROM custom_tools WHERE org_id = %s AND 1=0",
                    (org_id,),
                )
            custom_db_tools = cur.fetchall()

            for t_id, t_name, t_desc, t_code, risk_tier, requires_approval, sandbox_status in custom_db_tools:
                if sandbox_status != "passed":
                    logger.warning("Skipping unvalidated custom tool: %s", t_name)
                    continue

                needs_approval = _requires_approval_flag(requires_approval) or risk_tier in {
                    "sensitive",
                    "dangerous",
                }

                def make_tool_runner(
                    code_string: str,
                    tool_name: str,
                    tool_uuid: str,
                    tier: str,
                    approval_required: bool,
                ):
                    def sandboxed_tool(input_string: str) -> str:
                        if approval_required:
                            _, approved = request_tool_approval(
                                task_id=task_id,
                                channel_name=channel_name,
                                tool_name=tool_name,
                                tool_id=str(tool_uuid),
                                risk_tier=tier,
                                args_preview=f"input={str(input_string)[:200]}",
                                org_id=org_id,
                            )
                            if not approved:
                                return f"Error: Execution of '{tool_name}' denied by user."
                        return execute_tool_safely(code_string, str(input_string))

                    return sandboxed_tool

                runner = make_tool_runner(
                    t_code,
                    t_name,
                    str(t_id),
                    risk_tier or "safe",
                    needs_approval,
                )

                dynamic_tool = StructuredTool.from_function(
                    func=runner,
                    name=t_name,
                    description=t_desc,
                )
                tools.append(dynamic_tool)
                logger.info("Loaded sandboxed custom tool: %s (%s)", t_name, risk_tier)

            if agent_id:
                cur.execute(
                    """
                    SELECT ms.id, ms.name, ms.transport, ms.endpoint_url,
                           ms.auth_header_encrypted, ms.command, ms.args_json,
                           ms.discovered_tools_json, ms.requires_approval, ms.status
                    FROM mcp_servers ms
                    INNER JOIN agent_mcp_bindings amb ON amb.server_id = ms.id
                    WHERE amb.agent_id = %s AND ms.org_id = %s
                    """,
                    (agent_id, org_id),
                )
                mcp_rows = cur.fetchall()
            else:
                mcp_rows = []

            for (
                ms_id,
                ms_name,
                ms_transport,
                ms_url,
                ms_auth_enc,
                ms_cmd,
                ms_args_json,
                ms_tools_json,
                ms_req_approval,
                ms_status,
            ) in mcp_rows:
                if ms_status != "active":
                    logger.warning("Skipping inactive MCP server: %s", ms_name)
                    continue
                try:
                    discovered = json.loads(ms_tools_json or "[]")
                    ms_args = json.loads(ms_args_json or "[]")
                    ms_auth = decrypt_api_key(ms_auth_enc) if ms_auth_enc else None
                except Exception as exc:
                    logger.warning("Could not load MCP server %s config: %s", ms_name, exc)
                    continue

                server_slug = re.sub(r"[^a-zA-Z0-9_]+", "_", ms_name.lower()).strip("_") or "mcp"
                needs_approval = _requires_approval_flag(ms_req_approval)

                for spec in discovered:
                    raw_tool_name = str(spec.get("name", "")).strip()
                    if not raw_tool_name:
                        continue
                    safe_tool_name = f"mcp_{server_slug}_{re.sub(r'[^a-zA-Z0-9_]+', '_', raw_tool_name)}"
                    tool_desc = str(spec.get("description") or f"MCP tool '{raw_tool_name}' on {ms_name}.")

                    def make_mcp_runner(
                        _server_id=str(ms_id),
                        _transport=ms_transport,
                        _url=ms_url,
                        _auth=ms_auth,
                        _cmd=ms_cmd,
                        _args=ms_args,
                        _remote_name=raw_tool_name,
                        _display_name=safe_tool_name,
                        _approval=needs_approval,
                    ):
                        def mcp_tool_runner(arguments_json: str = "{}") -> str:
                            try:
                                parsed_args = json.loads(arguments_json) if isinstance(arguments_json, str) else arguments_json
                                if not isinstance(parsed_args, dict):
                                    parsed_args = {"input": parsed_args}
                            except (json.JSONDecodeError, TypeError):
                                parsed_args = {"input": arguments_json}

                            if _approval:
                                _, approved = request_tool_approval(
                                    task_id=task_id,
                                    channel_name=channel_name,
                                    tool_name=_display_name,
                                    tool_id=f"mcp:{_server_id}:{_remote_name}",
                                    risk_tier="sensitive",
                                    args_preview=f"arguments={json.dumps(parsed_args)[:200]}",
                                    org_id=org_id,
                                )
                                if not approved:
                                    return f"Error: Execution of MCP tool '{_display_name}' denied by user."

                            try:
                                client = build_mcp_client(
                                    transport=_transport,
                                    endpoint_url=_url,
                                    auth_header=_auth,
                                    command=_cmd,
                                    args=_args,
                                    timeout_seconds=settings.mcp_timeout_seconds,
                                    allow_stdio=settings.allow_mcp_stdio,
                                    allow_private_urls=settings.allow_mcp_private_urls,
                                )
                                return client.call_tool(_remote_name, parsed_args)
                            except McpClientError as exc:
                                return f"Error: {exc}"

                        return mcp_tool_runner

                    tools.append(
                        StructuredTool.from_function(
                            func=make_mcp_runner(),
                            name=safe_tool_name,
                            description=f"{tool_desc} Pass arguments as a JSON object string.",
                        )
                    )
                    logger.info("Loaded MCP tool: %s from %s", safe_tool_name, ms_name)

    route_decision = route_prompt(prompt, tenant_id=org_id)
    if route_decision:
        redis_client.publish(
            channel_name,
            json.dumps(
                {
                    "status": "processing",
                    "step": "route",
                    "message": f"Routed intent: {route_decision.get('route') or 'default'}",
                    "route": route_decision,
                }
            ),
        )

    redis_client.publish(channel_name, json.dumps({"status": "started", "message": "Agent initialized..."}))

    final_message = ""

    global _checkpointer_initialized
    with psycopg.connect(sync_db_url, autocommit=True) as conn:
        checkpointer = PostgresSaver(conn)
        if not _checkpointer_initialized:
            checkpointer.setup()
            _checkpointer_initialized = True

        agent_executor = create_react_agent(
            llm,
            tools,
            prompt=full_system,
            checkpointer=checkpointer,
        )
        config = {"configurable": {"thread_id": session_id}}

        for event in agent_executor.stream(
            {"messages": [("user", prompt)]},
            config=config,
        ):
            for node_name, node_data in event.items():
                if node_name == "agent":
                    msg = "Agent is reasoning..."
                    if "messages" in node_data and len(node_data["messages"]) > 0:
                        raw_content = node_data["messages"][-1].content
                        if isinstance(raw_content, list):
                            text_parts = [
                                part.get("text", "") if isinstance(part, dict) else str(part)
                                for part in raw_content
                            ]
                            final_message = "".join(text_parts) or final_message
                        elif raw_content:
                            final_message = raw_content

                elif node_name == "tools":
                    msg = "Agent is executing an approved tool..."
                else:
                    msg = f"Agent is at step: {node_name}"

                redis_client.publish(
                    channel_name,
                    json.dumps({"status": "processing", "step": node_name, "message": msg}),
                )

    redis_client.publish(channel_name, json.dumps({"status": "completed", "result": final_message}))
    return final_message
