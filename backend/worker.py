import json
import logging
import time
import uuid

import psycopg
import redis
from celery import Celery

import agent_core
from config import settings
from llm_provider import DEFAULT_MODEL, DEFAULT_PROVIDER
from tool_sandbox import execute_tool_safely

logger = logging.getLogger(__name__)

celery_app = Celery(
    "agent_worker",
    broker=settings.normalized_redis_url,
    backend=settings.normalized_redis_url,
)

celery_app.conf.update(
    task_routes={
        "worker.execute_gpu_tool": {"queue": "gpu"},
    },
    result_expires=300,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600},
)

sync_db_url = settings.sync_database_url
redis_client = redis.from_url(settings.normalized_redis_url)


def _record_usage(
    *,
    org_id: str,
    agent_id: str | None,
    task_id: str | None,
    provider: str,
    model_name: str,
    latency_ms: float,
    prompt_chars: int,
    completion_chars: int,
    status: str,
) -> None:
    try:
        with psycopg.connect(sync_db_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO usage_ledger
                        (id, org_id, agent_id, task_id, provider, model_name,
                         latency_ms, prompt_chars, completion_chars, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        str(uuid.uuid4()),
                        org_id,
                        agent_id,
                        task_id,
                        provider,
                        model_name,
                        str(round(latency_ms, 1)),
                        str(prompt_chars),
                        str(completion_chars),
                        status,
                    ),
                )
    except Exception as exc:
        logger.warning("Failed to record usage_ledger entry: %s", exc)


@celery_app.task(name="worker.execute_agent")
def execute_agent(prompt: str, org_id: str, session_id: str, agent_id: str | None = None):
    task_id = execute_agent.request.id
    channel_name = f"channel_{task_id}"
    started_at = time.perf_counter()
    provider = DEFAULT_PROVIDER
    model_name = DEFAULT_MODEL

    try:
        with psycopg.connect(sync_db_url) as conn:
            with conn.cursor() as cur:
                if agent_id:
                    cur.execute(
                        "SELECT provider, model_name FROM agent_definitions WHERE id = %s AND org_id = %s",
                        (agent_id, org_id),
                    )
                    agent_row = cur.fetchone()
                    if agent_row:
                        provider = (agent_row[0] or DEFAULT_PROVIDER).lower().strip()
                        model_name = agent_row[1] or model_name

        final_answer = agent_core.run_agent_workflow(
            prompt,
            task_id,
            None,
            session_id,
            org_id,
            agent_id=agent_id,
        )
        _record_usage(
            org_id=org_id,
            agent_id=agent_id,
            task_id=task_id,
            provider=provider,
            model_name=model_name,
            latency_ms=(time.perf_counter() - started_at) * 1000,
            prompt_chars=len(prompt or ""),
            completion_chars=len(final_answer or ""),
            status="completed",
        )
        return {"status": "completed", "result": final_answer}

    except Exception as e:
        error_msg = str(e)
        logger.exception("Worker execution error for task %s", task_id)
        fail_payload = json.dumps({"status": "failed", "error": error_msg, "result": f"Error: {error_msg}"})
        redis_client.set(f"task_last_event:{task_id}", fail_payload, ex=300)
        redis_client.publish(channel_name, fail_payload)
        _record_usage(
            org_id=org_id,
            agent_id=agent_id,
            task_id=task_id,
            provider=provider,
            model_name=model_name,
            latency_ms=(time.perf_counter() - started_at) * 1000,
            prompt_chars=len(prompt or ""),
            completion_chars=0,
            status="failed",
        )
        return {"status": "failed", "error": error_msg}


@celery_app.task(name="worker.execute_gpu_tool")
def execute_gpu_tool(tool_code: str, tool_input: str, org_id: str, task_id: str | None = None):
    """Dedicated GPU queue task (run with `-Q gpu --concurrency=1` to protect VRAM)."""
    logger.info("Executing gpu_worker tool for org=%s task=%s", org_id, task_id)
    result = execute_tool_safely(tool_code, tool_input)
    return {"status": "completed", "output": result}
