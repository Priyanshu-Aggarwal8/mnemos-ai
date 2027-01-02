import json
import logging
import re
import time
import uuid
import redis
import psycopg
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.postgres import PostgresSaver
from langchain_core.tools import tool, StructuredTool
from auth_utils import decrypt_api_key
from config import settings
from embedding_client import embed_query, rerank_documents, route_prompt
from harness import (
    AuditChainRecorder,
    HookContext,
    LoopGuard,
    LoopGuardTripped,
    compile_graph_json,
    format_skills_block,
    match_skills,
    run_hook_pipeline,
)
from llm_provider import DEFAULT_MODEL, DEFAULT_PROVIDER, build_chat_model
from mcp_client import McpClientError, build_mcp_client
from tool_sandbox import execute_tool_safely
from tool_approval import request_tool_approval

logger = logging.getLogger(__name__)
redis_client = redis.from_url(settings.normalized_redis_url)
sync_db_url = settings.sync_database_url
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


def _load_harness_state(org_id: str, agent_id: str | None) -> tuple[dict, str | None, list[dict], list[dict]]:
    harness_cfg: dict = {}
    graph_json: str | None = None
    skills: list[dict] = []
    hooks: list[dict] = []
    try:
        with psycopg.connect(sync_db_url) as conn:
            with conn.cursor() as cur:
                if agent_id:
                    cur.execute(
                        "SELECT harness_config_json, graph_json FROM agent_definitions WHERE id = %s AND org_id = %s",
                        (agent_id, org_id),
                    )
                    row = cur.fetchone()
                    if row:
                        if row[0]:
                            harness_cfg = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                        if row[1]:
                            graph_json = row[1] if isinstance(row[1], str) else json.dumps(row[1])

                cur.execute(
                    "SELECT name, description, trigger_keywords, instructions_md, enabled "
                    "FROM agent_skills WHERE org_id = %s AND enabled = TRUE",
                    (org_id,),
                )
                skills = [
                    {
                        "name": r[0],
                        "description": r[1],
                        "trigger_keywords": r[2],
                        "instructions_md": r[3],
                        "enabled": bool(r[4]),
                    }
                    for r in cur.fetchall()
                ]

                cur.execute(
                    "SELECT name, event, hook_type, config_json, priority, enabled "
                    "FROM agent_hooks WHERE org_id = %s AND enabled = TRUE ORDER BY priority",
                    (org_id,),
                )
                hooks = [
                    {
                        "name": r[0],
                        "event": r[1],
                        "hook_type": r[2],
                        "config_json": r[3],
                        "priority": r[4],
                        "enabled": bool(r[5]),
                    }
                    for r in cur.fetchall()
                ]
    except Exception as exc:
        logger.warning("Harness state load skipped: %s", exc)
    return harness_cfg, graph_json, skills, hooks


def _persist_run_and_messages(
    *,
    run_id: str,
    org_id: str,
    session_id: str,
    agent_id: str | None,
    task_id: str,
    user_prompt: str,
    assistant_reply: str,
    citations: list[dict],
    status: str,
    loop_mode: str,
    step_count: int,
    tool_call_count: int,
    latency_ms: float,
    root_hash: str,
    error_message: str | None,
    spans: list[dict],
) -> None:
    try:
        with psycopg.connect(sync_db_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                title = (user_prompt.strip().replace("\n", " ")[:48] or "New Session")
                cur.execute(
                    """
                    INSERT INTO chat_sessions (id, org_id, agent_id, title)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE
                      SET updated_at = NOW(),
                          agent_id = COALESCE(EXCLUDED.agent_id, chat_sessions.agent_id)
                      WHERE chat_sessions.org_id = EXCLUDED.org_id
                    """,
                    (session_id, org_id, agent_id, title),
                )
                cur.execute(
                    """
                    INSERT INTO agent_runs
                        (id, org_id, session_id, agent_id, task_id, status, loop_mode,
                         step_count, tool_call_count, latency_ms, root_hash, error_message, finished_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                    """,
                    (
                        run_id, org_id, session_id, agent_id, task_id, status, loop_mode,
                        step_count, tool_call_count, str(round(latency_ms, 1)), root_hash, error_message,
                    ),
                )
                for sp in spans:
                    cur.execute(
                        """
                        INSERT INTO run_spans
                            (id, run_id, org_id, parent_span_id, seq, span_type, name, status,
                             input_json, output_json, metadata_json, latency_ms, prev_hash, span_hash,
                             started_at, finished_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            sp["id"], sp["run_id"], sp["org_id"], sp["parent_span_id"], sp["seq"],
                            sp["span_type"], sp["name"], sp["status"], sp["input_json"], sp["output_json"],
                            sp["metadata_json"], str(sp["latency_ms"]), sp["prev_hash"], sp["span_hash"],
                            sp["started_at"], sp["finished_at"],
                        ),
                    )
                cur.execute(
                    """
                    INSERT INTO chat_messages (id, session_id, org_id, role, content, citations_json, run_id, created_at)
                    VALUES (%s, %s, %s, 'user', %s, '[]', %s, NOW())
                    """,
                    (str(uuid.uuid4()), session_id, org_id, user_prompt, run_id),
                )
                cur.execute(
                    """
                    INSERT INTO chat_messages (id, session_id, org_id, role, content, citations_json, run_id, created_at)
                    VALUES (%s, %s, %s, 'agent', %s, %s, %s, NOW() + interval '1 millisecond')
                    """,
                    (str(uuid.uuid4()), session_id, org_id, assistant_reply, json.dumps(citations), run_id),
                )
    except Exception as exc:
        logger.warning("Failed to persist harness run/messages: %s", exc)


def run_agent_workflow(
    prompt: str,
    task_id: str,
    api_key: str | None,
    session_id: str,
    org_id: str,
    agent_id: str | None = None,
):
    run_id = str(uuid.uuid4())
    run_started = time.perf_counter()
    channel_name = f"channel_{task_id}"
    collected_citations: list[dict] = []

    def _emit_span(sp_dict: dict) -> None:
        redis_client.publish(
            channel_name,
            json.dumps({"status": "processing", "step": "span", "span": sp_dict}),
        )

    recorder = AuditChainRecorder(run_id=run_id, org_id=org_id, emit_fn=_emit_span)
    system_prompt, model_name, agent_purpose, provider, base_url = _load_agent_config(org_id, agent_id)
    harness_cfg, graph_json, org_skills, org_hooks = _load_harness_state(org_id, agent_id)
    graph_plan = compile_graph_json(graph_json)

    def _emit_node(kind: str, node_status: str) -> None:
        for nid in graph_plan.node_ids_for_kind(kind):
            redis_client.publish(
                channel_name,
                json.dumps(
                    {
                        "status": "processing",
                        "step": "node",
                        "node_id": nid,
                        "node_status": node_status,
                    }
                ),
            )

    def _is_cancelled() -> bool:
        try:
            return bool(redis_client.exists(f"cancel_{task_id}"))
        except Exception:
            return False

    loop_overrides = graph_plan.loop_overrides or {}
    loop_guard = LoopGuard(
        loop_mode=str(loop_overrides.get("loop_mode") or harness_cfg.get("loop_mode") or "react"),
        max_iterations=int(loop_overrides.get("max_iterations") or harness_cfg.get("max_iterations") or 8),
        max_tool_calls=int(loop_overrides.get("max_tool_calls") or harness_cfg.get("max_tool_calls") or 12),
        max_wall_time_s=float(loop_overrides.get("max_wall_time_s") or harness_cfg.get("max_wall_time_s") or 90.0),
        doom_loop_threshold=int(loop_overrides.get("doom_loop_threshold") or harness_cfg.get("doom_loop_threshold") or 2),
        cancel_check=_is_cancelled,
    )

    if graph_plan.node_map:
        recorder.record(
            span_type="graph_plan",
            name="compile_visual_graph",
            input_data={"nodes": len(graph_plan.node_map)},
            output_data=graph_plan.summary(),
        )

    # Hook: before_agent
    _emit_node("hook", "active")
    pre_ctx = run_hook_pipeline(HookContext(event="before_agent", text=prompt), org_hooks)
    recorder.record(
        span_type="hook",
        name="before_agent",
        status="blocked" if pre_ctx.blocked else "ok",
        input_data={"prompt_len": len(prompt)},
        output_data={"modifications": pre_ctx.modifications, "blocked": pre_ctx.blocked},
    )
    _emit_node("hook", "error" if pre_ctx.blocked else "done")
    if pre_ctx.blocked:
        msg = pre_ctx.block_reason or "Request blocked by before_agent hook."
        _persist_run_and_messages(
            run_id=run_id, org_id=org_id, session_id=session_id, agent_id=agent_id,
            task_id=task_id, user_prompt=prompt, assistant_reply=msg, citations=[],
            status="halted", loop_mode=loop_guard.loop_mode, step_count=0,
            tool_call_count=0, latency_ms=(time.perf_counter() - run_started) * 1000,
            root_hash=recorder.root_hash, error_message=msg,
            spans=[s.to_dict() for s in recorder.spans],
        )
        redis_client.publish(channel_name, json.dumps({"status": "completed", "result": msg, "run_id": run_id}))
        return msg

    # Progressive Skills Injection
    active_skills = match_skills(pre_ctx.text, org_skills)
    skills_block = format_skills_block(active_skills)
    if active_skills:
        recorder.record(
            span_type="skill_load",
            name="progressive_skills",
            input_data={"available": len(org_skills)},
            output_data={"loaded": [s["name"] for s in active_skills]},
        )

    # Hook: before_model (redact PII / prompt policy)
    bm_ctx = run_hook_pipeline(HookContext(event="before_model", text=pre_ctx.text), org_hooks)
    effective_prompt = bm_ctx.text
    recorder.record(
        span_type="hook",
        name="before_model",
        status="blocked" if bm_ctx.blocked else "ok",
        input_data={"prompt_len": len(pre_ctx.text)},
        output_data={"modifications": bm_ctx.modifications, "blocked": bm_ctx.blocked},
    )
    if bm_ctx.blocked:
        msg = bm_ctx.block_reason or "Request blocked by before_model hook."
        _persist_run_and_messages(
            run_id=run_id, org_id=org_id, session_id=session_id, agent_id=agent_id,
            task_id=task_id, user_prompt=prompt, assistant_reply=msg, citations=[],
            status="halted", loop_mode=loop_guard.loop_mode, step_count=0,
            tool_call_count=0, latency_ms=(time.perf_counter() - run_started) * 1000,
            root_hash=recorder.root_hash, error_message=msg,
            spans=[s.to_dict() for s in recorder.spans],
        )
        redis_client.publish(channel_name, json.dumps({"status": "completed", "result": msg, "run_id": run_id}))
        return msg

    full_system = f"{system_prompt}\n\nAgent purpose: {agent_purpose}"
    if skills_block:
        full_system = f"{full_system}\n\n{skills_block}"

    def _emit_token(delta: str) -> None:
        if delta:
            redis_client.publish(
                channel_name,
                json.dumps({"status": "token", "delta": delta}),
            )

    try:
        llm = build_chat_model(
            provider=provider,
            model_name=model_name,
            api_key=api_key,
            base_url=base_url,
            temperature=0,
            token_callback=_emit_token,
        )
    except Exception as exc:
        err_msg = str(exc)
        recorder.record(
            span_type="error",
            name=type(exc).__name__,
            status="error",
            output_data={"error": err_msg},
        )
        _persist_run_and_messages(
            run_id=run_id,
            org_id=org_id,
            session_id=session_id,
            agent_id=agent_id,
            task_id=task_id,
            user_prompt=prompt,
            assistant_reply=f"Error: {err_msg}",
            citations=[],
            status="failed",
            loop_mode=loop_guard.loop_mode,
            step_count=0,
            tool_call_count=0,
            latency_ms=(time.perf_counter() - run_started) * 1000,
            root_hash=recorder.root_hash,
            error_message=err_msg,
            spans=[s.to_dict() for s in recorder.spans],
        )
        terminal_payload = json.dumps(
            {
                "status": "failed",
                "error": err_msg,
                "result": f"Error: {err_msg}",
                "run_id": run_id,
                "root_hash": recorder.root_hash,
            }
        )
        redis_client.set(f"task_last_event:{task_id}", terminal_payload, ex=300)
        redis_client.publish(channel_name, terminal_payload)
        return f"Error: {err_msg}"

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
        collected_citations.extend(citations)
        recorder.record(
            span_type="rag_retrieve",
            name="hybrid_rrf_search",
            input_data={"query": query, "candidate_limit": candidate_limit},
            output_data={"hits": len(citations), "top_files": [c["filename"] for c in citations]},
        )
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

    tools = [search_company_documents] if graph_plan.use_rag else []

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

    route_decision = route_prompt(effective_prompt, tenant_id=org_id)
    if route_decision:
        recorder.record(
            span_type="route",
            name="embedroute_router",
            input_data={"prompt_len": len(effective_prompt)},
            output_data=route_decision,
        )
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

    redis_client.publish(
        channel_name,
        json.dumps({"status": "started", "message": "Harness initialized…", "run_id": run_id}),
    )

    final_message = ""
    run_status = "completed"
    run_error: str | None = None

    global _checkpointer_initialized
    try:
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

            step_start = time.perf_counter()
            for event in agent_executor.stream(
                {"messages": [("user", effective_prompt)]},
                config=config,
            ):
                loop_guard.check_step()
                for node_name, node_data in event.items():
                    if node_name == "agent":
                        _emit_node("llm", "active")
                        msg = "Agent is reasoning..."
                        if "messages" in node_data and len(node_data["messages"]) > 0:
                            last_m = node_data["messages"][-1]
                            raw_content = last_m.content
                            if isinstance(raw_content, list):
                                text_parts = [
                                    part.get("text", "") if isinstance(part, dict) else str(part)
                                    for part in raw_content
                                ]
                                final_message = "".join(text_parts) or final_message
                            elif raw_content:
                                final_message = raw_content
                            tcalls = getattr(last_m, "tool_calls", None) or []
                            meta = getattr(last_m, "response_metadata", None) or {}
                            for tc in tcalls:
                                loop_guard.check_tool_call(str(tc.get("name")), tc.get("args"))
                            recorder.record(
                                span_type="llm_call",
                                name=f"{provider}:{model_name}",
                                input_data={
                                    "step": loop_guard.iterations,
                                    "packed_messages": meta.get("packed_messages"),
                                },
                                output_data={
                                    "chars": len(final_message),
                                    "tool_calls": len(tcalls),
                                    "stop_reason": meta.get("stop_reason", "end_turn"),
                                    "finish_reason": meta.get("finish_reason", "stop"),
                                },
                                latency_ms=(time.perf_counter() - step_start) * 1000,
                            )
                        _emit_node("llm", "done")
                    elif node_name == "tools":
                        _emit_node("tool", "active")
                        _emit_node("mcp", "active")
                        msg = "Agent is executing an approved tool..."
                        recorder.record(
                            span_type="tool_call",
                            name="tool_node",
                            input_data={"step": loop_guard.iterations},
                            output_data={"tool_calls_total": loop_guard.tool_calls},
                            latency_ms=(time.perf_counter() - step_start) * 1000,
                        )
                        _emit_node("tool", "done")
                        _emit_node("mcp", "done")
                    else:
                        msg = f"Agent is at step: {node_name}"

                    redis_client.publish(
                        channel_name,
                        json.dumps({"status": "processing", "step": node_name, "message": msg}),
                    )
                    step_start = time.perf_counter()
    except LoopGuardTripped as exc:
        run_status = "cancelled" if exc.code == "cancelled" else "halted"
        run_error = exc.reason
        label = "Cancelled" if exc.code == "cancelled" else "Harness halted"
        final_message = f"{final_message}\n\n[{label}: {exc.reason}]".strip()
        recorder.record(
            span_type="loop_decision",
            name=exc.code,
            status=run_status,
            input_data=loop_guard.snapshot(),
            output_data={"reason": exc.reason},
        )
    except Exception as exc:
        run_status = "failed"
        run_error = str(exc)
        recorder.record(
            span_type="error",
            name=type(exc).__name__,
            status="error",
            input_data=loop_guard.snapshot(),
            output_data={"error": str(exc)},
        )
        raise
    finally:
        # Hook: after_model / after_agent
        post_ctx = run_hook_pipeline(HookContext(event="after_model", text=final_message), org_hooks)
        final_message = post_ctx.text
        recorder.record(
            span_type="hook",
            name="after_agent",
            status=run_status,
            input_data=loop_guard.snapshot(),
            output_data={"modifications": post_ctx.modifications, "reply_chars": len(final_message)},
        )
        _persist_run_and_messages(
            run_id=run_id,
            org_id=org_id,
            session_id=session_id,
            agent_id=agent_id,
            task_id=task_id,
            user_prompt=prompt,
            assistant_reply=final_message or (f"Error: {run_error}" if run_error else ""),
            citations=collected_citations,
            status=run_status,
            loop_mode=loop_guard.loop_mode,
            step_count=loop_guard.iterations,
            tool_call_count=loop_guard.tool_calls,
            latency_ms=(time.perf_counter() - run_started) * 1000,
            root_hash=recorder.root_hash,
            error_message=run_error,
            spans=[s.to_dict() for s in recorder.spans],
        )

    final_event_status = (
        "cancelled" if run_status == "cancelled" else ("failed" if run_status == "failed" else "completed")
    )
    terminal_payload = json.dumps(
        {
            "status": final_event_status,
            "result": final_message or (f"Error: {run_error}" if run_error else ""),
            "error": run_error,
            "run_id": run_id,
            "root_hash": recorder.root_hash,
            "citations": collected_citations,
        }
    )
    redis_client.set(f"task_last_event:{task_id}", terminal_payload, ex=300)
    redis_client.publish(channel_name, terminal_payload)
    return final_message
