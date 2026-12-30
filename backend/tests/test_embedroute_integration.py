"""Integration tests for the EmbedRoute HTTP adapter (`/v1/embeddings`, `/v1/rerank`, `/v1/route`)."""
import importlib
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class _MockEmbedRouteHandler(BaseHTTPRequestHandler):
    seen_headers: list[dict[str, str]] = []
    fail_rerank = False

    def log_message(self, format: str, *args) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        self.__class__.seen_headers.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization", ""),
                "x-tenant-id": self.headers.get("X-Tenant-Id", ""),
            }
        )

        if self.path == "/v1/embeddings":
            texts = body["input"]
            dims = body.get("dimensions", 384)
            data = [
                {"object": "embedding", "index": i, "embedding": [float(i + 1) / dims] * dims}
                for i in range(len(texts))
            ]
            # Deliberately reverse order to verify index sorting
            data.reverse()
            resp = {
                "object": "list",
                "model": body.get("model", "bge-small-en-v1.5"),
                "data": data,
                "usage": {"prompt_tokens": len(texts), "total_tokens": len(texts)},
            }
            self._send_json(200, resp)
            return

        if self.path == "/v1/rerank":
            if self.__class__.fail_rerank:
                self._send_json(500, {"error": "backend down"})
                return
            docs = body["documents"]
            top_n = body.get("top_n", len(docs))
            # Score reversed so index len(docs)-1 wins
            results = [
                {"index": i, "relevance_score": float(i + 1) / len(docs)}
                for i in range(len(docs))
            ]
            results.sort(key=lambda r: r["relevance_score"], reverse=True)
            self._send_json(
                200,
                {
                    "model": "bge-reranker",
                    "results": results[:top_n],
                    "usage": {"prompt_tokens": 10, "total_tokens": 10},
                },
            )
            return

        if self.path == "/v1/route":
            self._send_json(
                200,
                {
                    "matched": True,
                    "route": "needs_rag",
                    "score": 0.91,
                    "cache_hit": True,
                    "latency_ms": 0.01,
                    "top_k": [{"route": "needs_rag", "score": 0.91}],
                },
            )
            return

        self._send_json(404, {"error": "not found"})

    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)


class EmbedRouteClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _MockEmbedRouteHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _load_client(self, extra_env: dict[str, str]):
        base_env = {
            "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
            "MASTER_ENCRYPTION_KEY": "test-key",
            "REDIS_URL": "redis://localhost:6379/0",
            "EMBEDROUTE_URL": f"http://127.0.0.1:{self.port}",
            "EMBEDROUTE_API_KEY": "er-secret",
            "EMBEDROUTE_DIMENSIONS": "384",
            "EMBEDROUTE_RERANK_ENABLED": "true",
            "EMBEDROUTE_ROUTING_ENABLED": "true",
        }
        base_env.update(extra_env)
        with patch.dict("os.environ", base_env, clear=False):
            import config
            importlib.reload(config)
            import embedding_client
            return importlib.reload(embedding_client)

    def setUp(self) -> None:
        _MockEmbedRouteHandler.seen_headers.clear()
        _MockEmbedRouteHandler.fail_rerank = False

    def test_embeddings_sorts_by_index_and_forwards_tenant_headers(self) -> None:
        ec = self._load_client({})
        vecs = ec.embed_documents(["first", "second"], tenant_id="org-42")
        self.assertEqual(len(vecs), 2)
        self.assertEqual(len(vecs[0]), 384)
        self.assertLess(vecs[0][0], vecs[1][0])
        header = _MockEmbedRouteHandler.seen_headers[-1]
        self.assertEqual(header["authorization"], "Bearer er-secret")
        self.assertEqual(header["x-tenant-id"], "org-42")

    def test_rerank_orders_results_and_falls_back_on_error(self) -> None:
        ec = self._load_client({})
        ranked = ec.rerank_documents("q", ["a", "b", "c"], top_n=2, tenant_id="org-7")
        self.assertEqual([idx for idx, _ in ranked], [2, 1])

        _MockEmbedRouteHandler.fail_rerank = True
        fallback = ec.rerank_documents("q", ["a", "b", "c"], top_n=2, tenant_id="org-7")
        self.assertEqual([idx for idx, _ in fallback], [0, 1])

    def test_route_prompt_returns_decision(self) -> None:
        ec = self._load_client({})
        decision = ec.route_prompt("What is our Q3 policy?", tenant_id="org-9")
        self.assertIsNotNone(decision)
        self.assertEqual(decision["route"], "needs_rag")
        self.assertTrue(decision["matched"])

    def test_disabled_when_url_unset(self) -> None:
        ec = self._load_client({"EMBEDROUTE_URL": ""})
        self.assertFalse(ec.is_embedroute_enabled())
        self.assertIsNone(ec.route_prompt("hello"))


if __name__ == "__main__":
    unittest.main()
