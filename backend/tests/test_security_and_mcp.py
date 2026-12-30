"""Unit and integration tests for sandbox security, MCP client, and tenant approval isolation."""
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

import mcp_client
import tool_sandbox


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}
        self.published: list[tuple[str, str]] = []

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.store[key] = value

    def get(self, key: str):
        return self.store.get(key)

    def delete(self, key: str) -> None:
        self.store.pop(key, None)

    def lpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).insert(0, value)

    def expire(self, key: str, seconds: int) -> None:
        return None

    def publish(self, channel: str, message: str) -> None:
        self.published.append((channel, message))


class _MockMcpHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        req = json.loads(raw)
        method = req.get("method")
        req_id = req.get("id")

        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return

        if method == "initialize":
            body = json.dumps({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "serverInfo": {"name": "mock-mcp", "version": "1.0.0"},
                    "capabilities": {"tools": {}},
                },
            })
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Mcp-Session-Id", "sess-123")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))
            return

        if method == "tools/list":
            payload = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [
                        {
                            "name": "echo",
                            "description": "Echo input text.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"text": {"type": "string"}},
                            },
                        }
                    ]
                },
            }
            sse = f"event: message\ndata: {json.dumps(payload)}\n\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(sse.encode("utf-8"))
            return

        if method == "tools/call":
            args = req.get("params", {}).get("arguments", {})
            payload = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"echo:{args.get('text', '')}"}],
                    "isError": False,
                },
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        self.send_response(400)
        self.end_headers()


class ToolSandboxTests(unittest.TestCase):
    def test_print_does_not_break_ipc(self) -> None:
        code = 'def run(x):\n    print("debug output")\n    return f"ok:{x}"\n'
        report = tool_sandbox.validate_tool_for_save(code, "prints debug")
        self.assertTrue(report.passed)
        self.assertEqual(report.test_output, "ok:sandbox-test")

    def test_blocks_dunder_escape(self) -> None:
        code = "def run(x):\n    return str(().__class__.__bases__[0].__subclasses__())\n"
        report = tool_sandbox.validate_tool_for_save(code, "escape attempt")
        self.assertFalse(report.passed)
        self.assertEqual(report.risk_tier, "dangerous")

    def test_blocks_builtins_name(self) -> None:
        code = 'def run(x):\n    return __builtins__["eval"]("1+1")\n'
        report = tool_sandbox.validate_tool_for_save(code, "builtins attempt")
        self.assertFalse(report.passed)

    def test_allows_safe_math_import(self) -> None:
        code = "import math\ndef run(x):\n    return str(int(math.sqrt(25)))\n"
        report = tool_sandbox.validate_tool_for_save(code, "square root")
        self.assertTrue(report.passed)
        self.assertEqual(report.test_output, "5")

    def test_custom_test_input_multi_param(self) -> None:
        code = "def run(a: int, b: int):\n    return a + b\n"
        report = tool_sandbox.validate_tool_for_save(code, "sum", '{"a": 7, "b": 8}')
        self.assertTrue(report.passed)
        self.assertEqual(report.test_output, "15")


class McpClientTests(unittest.TestCase):
    def test_url_validation_blocks_metadata_and_loopback(self) -> None:
        with self.assertRaises(mcp_client.McpClientError):
            mcp_client.validate_mcp_url("ftp://example.com/mcp")
        with self.assertRaises(mcp_client.McpClientError):
            mcp_client.validate_mcp_url("http://169.254.169.254/latest/meta-data", allow_private=True)
        with self.assertRaises(mcp_client.McpClientError):
            mcp_client.validate_mcp_url("http://127.0.0.1:8080/mcp", allow_private=False)

    def test_streamable_http_discover_and_call(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _MockMcpHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = mcp_client.HttpMcpClient(
                f"http://127.0.0.1:{port}/mcp",
                timeout_seconds=5.0,
                allow_private_urls=True,
            )
            info, tools = client.discover_tools()
            self.assertEqual(info["serverInfo"]["name"], "mock-mcp")
            self.assertEqual(len(tools), 1)
            self.assertEqual(tools[0].name, "echo")

            output = client.call_tool("echo", {"text": "hello"})
            self.assertEqual(output, "echo:hello")
        finally:
            server.shutdown()
            server.server_close()


class ToolApprovalIsolationTests(unittest.TestCase):
    def test_cross_tenant_approval_rejected(self) -> None:
        fake = _FakeRedis()
        # Import tool_approval lazily with patched env so tests run without .env
        with patch.dict("os.environ", {
            "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
            "MASTER_ENCRYPTION_KEY": "test-key",
            "REDIS_URL": "redis://localhost:6379/0",
        }):
            import importlib
            import config
            importlib.reload(config)
            import tool_approval
            importlib.reload(tool_approval)
            tool_approval.redis_client = fake

            fake.set(tool_approval._owner_key("apr-1"), "org-a", ex=60)
            self.assertFalse(tool_approval.submit_approval_decision("apr-1", True, "u2", "org-b"))
            self.assertIn(tool_approval._owner_key("apr-1"), fake.store)

            self.assertTrue(tool_approval.submit_approval_decision("apr-1", True, "u1", "org-a"))
            self.assertNotIn(tool_approval._owner_key("apr-1"), fake.store)
            self.assertEqual(len(fake.lists[tool_approval._queue_key("apr-1")]), 1)


if __name__ == "__main__":
    unittest.main()
