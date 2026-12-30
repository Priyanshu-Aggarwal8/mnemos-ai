"""Embedding, reranking, and semantic routing adapter with EmbedRoute support.

When `EMBEDROUTE_URL` is configured, requests are sent to EmbedRoute's
OpenAI-compatible HTTP endpoints (`/v1/embeddings`, `/v1/rerank`, `/v1/route`).
When unset, embeddings fall back to lazy local `HuggingFaceEmbeddings`.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from config import settings

logger = logging.getLogger(__name__)
_local_embeddings_model = None


def _get_local_embeddings_model():
    global _local_embeddings_model
    if _local_embeddings_model is None:
        from langchain_huggingface import HuggingFaceEmbeddings
        _local_embeddings_model = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    return _local_embeddings_model


def is_embedroute_enabled() -> bool:
    return bool((settings.embedroute_url or "").strip())


def _base_url() -> str:
    return (settings.embedroute_url or "").strip().rstrip("/")


def _headers(tenant_id: str | None = None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if settings.embedroute_api_key:
        headers["Authorization"] = f"Bearer {settings.embedroute_api_key}"
    if tenant_id:
        headers["X-Tenant-Id"] = str(tenant_id)
    return headers


def embed_documents(
    texts: list[str],
    *,
    tenant_id: str | None = None,
) -> list[list[float]]:
    if not texts:
        return []

    if not is_embedroute_enabled():
        return _get_local_embeddings_model().embed_documents(texts)

    payload: dict[str, Any] = {
        "input": texts,
        "model": settings.embedroute_model,
        "dimensions": settings.embedroute_dimensions,
        "encoding_format": "float",
    }
    url = f"{_base_url()}/v1/embeddings"
    with httpx.Client(timeout=settings.embedroute_timeout_seconds) as client:
        resp = client.post(url, json=payload, headers=_headers(tenant_id))
        resp.raise_for_status()
        body = resp.json()

    items = sorted(body.get("data", []), key=lambda item: item.get("index", 0))
    vectors = [item.get("embedding") for item in items]
    if len(vectors) != len(texts):
        raise ValueError(
            f"EmbedRoute returned {len(vectors)} embeddings for {len(texts)} inputs."
        )
    for idx, vec in enumerate(vectors):
        if not isinstance(vec, list) or len(vec) != settings.embedroute_dimensions:
            actual = len(vec) if isinstance(vec, list) else type(vec).__name__
            raise ValueError(
                f"EmbedRoute embedding[{idx}] has dimension {actual}; "
                f"expected {settings.embedroute_dimensions}."
            )
    return vectors


def embed_query(text: str, *, tenant_id: str | None = None) -> list[float]:
    return embed_documents([text], tenant_id=tenant_id)[0]


def rerank_documents(
    query: str,
    documents: list[str],
    *,
    top_n: int | None = None,
    tenant_id: str | None = None,
) -> list[tuple[int, float]]:
    """Return `(original_index, relevance_score)` pairs sorted by relevance.

    Falls back gracefully to original ordering on HTTP/connection errors.
    """
    if not documents:
        return []

    limit = top_n if top_n is not None else settings.embedroute_rerank_top_n
    limit = max(1, min(limit, len(documents)))

    if not is_embedroute_enabled() or not settings.embedroute_rerank_enabled:
        return [(idx, 0.0) for idx in range(limit)]

    payload: dict[str, Any] = {
        "query": query,
        "documents": documents,
        "top_n": limit,
        "return_documents": False,
    }
    url = f"{_base_url()}/v1/rerank"
    try:
        with httpx.Client(timeout=settings.embedroute_timeout_seconds) as client:
            resp = client.post(url, json=payload, headers=_headers(tenant_id))
            resp.raise_for_status()
            body = resp.json()
        results = body.get("results", [])
        ranked: list[tuple[int, float]] = []
        for item in results:
            idx = item.get("index")
            score = item.get("relevance_score", 0.0)
            if isinstance(idx, int) and 0 <= idx < len(documents):
                ranked.append((idx, float(score)))
        if ranked:
            return ranked[:limit]
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.warning("EmbedRoute rerank failed, using pgvector order: %s", exc)

    return [(idx, 0.0) for idx in range(limit)]


def route_prompt(
    prompt: str,
    *,
    top_k: int = 3,
    tenant_id: str | None = None,
) -> dict[str, Any] | None:
    """Query EmbedRoute `/v1/route` for semantic intent/agent routing.

    Returns the parsed route decision dict or `None` when disabled/unavailable.
    """
    if not is_embedroute_enabled() or not settings.embedroute_routing_enabled:
        return None

    payload = {"input": prompt, "top_k": top_k}
    url = f"{_base_url()}/v1/route"
    try:
        with httpx.Client(timeout=min(settings.embedroute_timeout_seconds, 5.0)) as client:
            resp = client.post(url, json=payload, headers=_headers(tenant_id))
            resp.raise_for_status()
            decision = resp.json()
        return decision if isinstance(decision, dict) else None
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.warning("EmbedRoute route lookup failed: %s", exc)
        return None
