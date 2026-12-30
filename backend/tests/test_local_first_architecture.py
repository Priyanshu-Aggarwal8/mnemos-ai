"""Tests for multi-provider LLM adapter (NVIDIA NIM / EmbedRoute / Ollama) and hybrid RRF fusion."""
import importlib
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class _MockOpenAIChatHandler(BaseHTTPRequestHandler):
    last_request: dict = {}

    def log_message(self, format: str, *args) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        self.__class__.last_request = body
        if self.path != "/v1/chat/completions":
            self.send_response(404)
            self.end_headers()
            return

        has_tools = bool(body.get("tools"))
        resp = {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": "" if has_tools else "local-gpu-ok",
                        "tool_calls": (
                            [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "ping_tool",
                                        "arguments": json.dumps({"value": "ok"}),
                                    },
                                }
                            ]
                            if has_tools
                            else []
                        ),
                    },
                    "finish_reason": "tool_calls" if has_tools else "stop",
                }
            ],
        }
        raw = json.dumps(resp).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)


class MultiProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _MockOpenAIChatHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _load_llm_module(self):
        with patch.dict(
            "os.environ",
            {
                "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
                "MASTER_ENCRYPTION_KEY": "test-key",
                "REDIS_URL": "redis://localhost:6379/0",
                "EMBEDROUTE_URL": f"http://127.0.0.1:{self.port}",
            },
            clear=False,
        ):
            import config
            importlib.reload(config)
            import llm_provider
            return importlib.reload(llm_provider)

    def test_proprietary_byok_providers_rejected(self) -> None:
        lp = self._load_llm_module()
        with self.assertRaises(ValueError):
            lp.build_chat_model(provider="google", model_name="gemini-2.5-flash", api_key="fake")
        with self.assertRaises(ValueError):
            lp.build_chat_model(provider="nvidia", model_name="meta/llama-3.1-8b-instruct", api_key="fake")

    def test_ollama_provider_resolution_is_keyless(self) -> None:
        lp = self._load_llm_module()
        self.assertEqual(
            lp.resolve_provider_base_url("ollama"),
            "http://127.0.0.1:11434/v1",
        )
        model = lp.build_chat_model(provider="ollama", model_name="qwen2.5:1.5b")
        self.assertEqual(model.model_name, "qwen2.5:1.5b")

    def test_embedroute_chat_model_invoke_and_tool_binding(self) -> None:
        lp = self._load_llm_module()
        model = lp.build_chat_model(
            provider="embedroute",
            model_name="Qwen2.5-0.5B-Instruct",
        )
        reply = model.invoke([HumanMessage(content="ping")])
        self.assertEqual(reply.content, "local-gpu-ok")

        @tool
        def ping_tool(value: str) -> str:
            """Return ping value."""
            return value

        bound = model.bind_tools([ping_tool])
        tool_reply = bound.invoke([HumanMessage(content="call ping")])
        self.assertEqual(len(tool_reply.tool_calls), 1)
        self.assertEqual(tool_reply.tool_calls[0]["name"], "ping_tool")
        self.assertEqual(tool_reply.tool_calls[0]["args"], {"value": "ok"})

    def test_tool_message_serialization(self) -> None:
        lp = self._load_llm_module()
        converted = lp._messages_to_openai(
            [ToolMessage(content="42", tool_call_id="call_1")]
        )
        self.assertEqual(converted[0]["role"], "tool")
        self.assertEqual(converted[0]["tool_call_id"], "call_1")
        self.assertEqual(converted[0]["content"], "42")

    def test_flattens_list_content_blocks_to_string(self) -> None:
        from langchain_core.messages import AIMessage
        lp = self._load_llm_module()
        converted = lp._messages_to_openai(
            [
                AIMessage(content=[{"type": "text", "text": "hello"}, "world"]),
                HumanMessage(content=[{"type": "text", "text": "ping"}]),
            ]
        )
        self.assertEqual(converted[0]["content"], "hello\nworld")
        self.assertIsInstance(converted[0]["content"], str)
        self.assertEqual(converted[1]["content"], "ping")


class HybridRagFusionTests(unittest.TestCase):
    def test_rrf_boosts_chunk_present_in_both_dense_and_lexical(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
                "MASTER_ENCRYPTION_KEY": Fernet.generate_key().decode(),
                "REDIS_URL": "redis://localhost:6379/0",
            },
            clear=False,
        ):
            import config
            importlib.reload(config)
            import agent_core
            importlib.reload(agent_core)

            dense = [("c1", "a.pdf", "only dense"), ("c2", "b.pdf", "both hit")]
            lexical = [("c3", "c.pdf", "only lex"), ("c2", "b.pdf", "both hit")]
            fused = agent_core.reciprocal_rank_fusion(dense, lexical)
            self.assertEqual(fused[0]["id"], "c2")
            self.assertEqual(fused[0]["filename"], "b.pdf")


if __name__ == "__main__":
    unittest.main()
