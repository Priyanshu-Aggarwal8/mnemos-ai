"""Comprehensive E2E smoke tests covering all 6 newly implemented Mnemos AI features."""
from __future__ import annotations

import hashlib
import hmac
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from harness import (
    AuditChainRecorder,
    LoopGuard,
    LoopGuardTripped,
    compile_graph_json,
    verify_chain,
)
from llm_provider import OpenAICompatibleChatModel
from langchain_core.messages import HumanMessage
from routers.harness_api import _verify_webhook_signature


class SmokeFeatureTests(unittest.TestCase):
    def test_graph_compiler_extracts_order_rag_branches_and_loop_overrides(self) -> None:
        graph = {
            "nodes": [
                {"id": "n_hook", "type": "hook", "label": "PII Hook"},
                {"id": "n_rag", "type": "rag", "label": "Hybrid RAG"},
                {"id": "n_llm", "type": "llm", "label": "Local Qwen"},
                {"id": "n_mcp", "type": "mcp", "label": "MCP Call"},
                {
                    "id": "n_loop",
                    "type": "loop",
                    "label": "Loop Guard",
                    "config": {"max_iterations": 5, "loop_mode": "reflect"},
                },
            ],
            "edges": [
                {"source": "n_hook", "target": "n_rag"},
                {"source": "n_rag", "target": "n_llm"},
                {"source": "n_llm", "target": "n_mcp", "condition": "needs_external"},
                {"source": "n_llm", "target": "n_loop"},
            ],
        }
        plan = compile_graph_json(json.dumps(graph))
        self.assertTrue(plan.use_rag)
        self.assertEqual(plan.ordered_node_ids[0], "n_hook")
        self.assertEqual(plan.node_ids_for_kind("hook"), ["n_hook"])
        self.assertEqual(plan.node_ids_for_kind("llm"), ["n_llm"])
        self.assertEqual(plan.node_ids_for_kind("mcp"), ["n_mcp"])
        self.assertEqual(plan.loop_overrides["max_iterations"], 5)
        self.assertEqual(plan.loop_overrides["loop_mode"], "reflect")
        self.assertEqual(len(plan.branches), 1)
        self.assertEqual(plan.branches[0]["condition"], "needs_external")

    def test_graph_compiler_disables_rag_when_llm_only_graph(self) -> None:
        graph = {
            "nodes": [{"id": "a1", "type": "llm", "label": "Direct LLM"}],
            "edges": [],
        }
        plan = compile_graph_json(graph)
        self.assertFalse(plan.use_rag)
        self.assertEqual(plan.llm_node_ids, ["a1"])

    def test_loop_guard_cancel_flag_halts_immediately(self) -> None:
        cancelled = {"flag": False}
        guard = LoopGuard(max_iterations=10, cancel_check=lambda: cancelled["flag"])
        guard.check_step()
        cancelled["flag"] = True
        with self.assertRaises(LoopGuardTripped) as ctx:
            guard.check_step()
        self.assertEqual(ctx.exception.code, "cancelled")

    def test_loop_guard_cancel_flag_halts_before_tool_call(self) -> None:
        guard = LoopGuard(max_iterations=10, cancel_check=lambda: True)
        with self.assertRaises(LoopGuardTripped) as ctx:
            guard.check_tool_call("search_docs", {"q": "test"})
        self.assertEqual(ctx.exception.code, "cancelled")

    def test_streaming_token_callback_sse_and_json_fallback(self) -> None:
        received: list[str] = []

        class _FakeStreamResp:
            status_code = 200
            headers = {"content-type": "text/event-stream"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_lines(self):
                yield 'data: {"choices":[{"delta":{"content":"Hel"}}]}'
                yield 'data: {"choices":[{"delta":{"content":"lo!"}}]}'
                yield "data: [DONE]"

            def read(self):
                return b""

        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.__exit__.return_value = False
        fake_client.stream.return_value = _FakeStreamResp()

        with patch("llm_provider.httpx.Client", return_value=fake_client):
            model = OpenAICompatibleChatModel(
                model_name="qwen2.5:1.5b",
                base_url="http://127.0.0.1:11434/v1",
                token_callback=received.append,
            )
            res = model._generate([HumanMessage(content="hi")])

        self.assertEqual(res.generations[0].message.content, "Hello!")
        self.assertEqual(received, ["Hel", "lo!"])

    def test_webhook_hmac_verification_valid_and_invalid(self) -> None:
        secret = "test_secret_hex_1234"
        body = b'{"prompt":"summarize latest alerts"}'
        good_hex = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

        self.assertTrue(_verify_webhook_signature(secret, body, good_hex))
        self.assertTrue(_verify_webhook_signature(secret, body, f"sha256={good_hex}"))
        self.assertFalse(_verify_webhook_signature(secret, body, "sha256=deadbeef"))
        self.assertFalse(_verify_webhook_signature(secret, body, None))
        self.assertFalse(_verify_webhook_signature(secret, b"tampered", good_hex))

    def test_audit_chain_end_to_end_integrity(self) -> None:
        emitted = []
        rec = AuditChainRecorder(run_id="run-smoke", org_id="org-smoke", emit_fn=emitted.append)
        rec.record(span_type="graph_plan", name="compile_visual_graph", input_data={"nodes": 3}, output_data={"use_rag": True})
        rec.record(span_type="hook", name="before_agent", input_data={"len": 12}, output_data={"blocked": False})
        rec.record(span_type="llm_call", name="embedroute:Qwen2.5-0.5B-Instruct", input_data={"step": 1}, output_data={"chars": 42})
        rec.record(span_type="hook", name="after_agent", input_data={"step": 1}, output_data={"reply_chars": 42})

        spans = [s.to_dict() for s in rec.spans]
        self.assertEqual(len(emitted), 4)
        integrity = verify_chain(spans)
        self.assertTrue(integrity["valid"])
        self.assertEqual(integrity["verified_spans"], 4)

        # Tamper detection
        tampered = [dict(s) for s in spans]
        tampered[2]["output_json"] = '{"chars":9999}'
        bad = verify_chain(tampered)
        self.assertFalse(bad["valid"])

    def test_local_dev_auth_flag_in_config_and_security(self) -> None:
        from config import Settings
        s = Settings(
            database_url="postgresql+asyncpg://u:p@localhost/db",
            master_encryption_key="x" * 32,
            redis_url="redis://localhost:6379/0",
            local_dev_auth=True,
        )
        self.assertTrue(s.local_dev_auth)
        self.assertEqual(s.local_dev_email, "dev@mnemos.local")

    def test_context_packer_preserves_system_and_drops_orphan_tools(self) -> None:
        from llm_provider import _pack_messages_to_budget, _normalize_stop_reason, _strip_echo_prefix, _trim_incomplete_tail

        msgs = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "old question " * 40},
            {"role": "assistant", "content": "old answer " * 40},
            {"role": "tool", "content": "orphan result"},
            {"role": "user", "content": "latest question"},
        ]
        packed = _pack_messages_to_budget(msgs, max_chars=200, keep_system=True)
        self.assertEqual(packed[0]["role"], "system")
        self.assertEqual(packed[-1]["content"], "latest question")
        self.assertTrue(all(m["role"] != "tool" for m in packed))

        self.assertEqual(_normalize_stop_reason("length", False), "max_tokens")
        self.assertEqual(_normalize_stop_reason("tool_calls", False), "tool_use")
        self.assertEqual(_normalize_stop_reason("stop", False), "end_turn")
        self.assertEqual(_strip_echo_prefix("user: 2+2 is 4.", "What is 2+2?"), "2+2 is 4.")
        self.assertEqual(
            _trim_incomplete_tail("The monthly EMI is 879.16. Where:\nF"),
            "The monthly EMI is 879.16.",
        )


if __name__ == "__main__":
    unittest.main()
