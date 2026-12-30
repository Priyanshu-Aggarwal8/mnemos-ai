"""Model Context Protocol (MCP) JSON-RPC 2.0 client (Streamable HTTP + guarded stdio)."""
from __future__ import annotations

import ipaddress
import json
import socket
import subprocess
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

MCP_PROTOCOL_VERSION = "2025-03-26"
MAX_RESPONSE_BYTES = 2_000_000
BLOCKED_METADATA_HOSTS = {"169.254.169.254", "metadata.google.internal"}


class McpClientError(RuntimeError):
    """Raised when an MCP handshake, discovery, or tool call fails."""


@dataclass
class McpToolSpec:
    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


def validate_mcp_url(url: str, *, allow_private: bool = False) -> str:
    """Validate an MCP HTTP endpoint URL and reject SSRF metadata targets."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise McpClientError("MCP endpoint URL must be a valid http:// or https:// URL.")

    host = parsed.hostname.lower()
    if host in BLOCKED_METADATA_HOSTS:
        raise McpClientError("MCP endpoint host is blocked.")

    if not allow_private:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror as exc:
            raise McpClientError(f"Could not resolve MCP host '{host}': {exc}") from exc
        for info in infos:
            ip_str = info[4][0]
            ip = ipaddress.ip_address(ip_str)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise McpClientError(f"MCP endpoint resolves to blocked address {ip_str}.")

    return url.strip()


def _parse_jsonrpc_body(content_type: str, text: str) -> dict[str, Any]:
    """Parse either plain JSON or SSE (`data: ...`) MCP Streamable HTTP response."""
    if len(text.encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise McpClientError("MCP server response exceeded maximum allowed size.")

    body = text.strip()
    if not body:
        return {}

    if "text/event-stream" in (content_type or "").lower() or body.startswith("event:") or body.startswith("data:"):
        last_payload: dict[str, Any] | None = None
        for line in body.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if not chunk or chunk == "[DONE]":
                continue
            try:
                parsed = json.loads(chunk)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and ("result" in parsed or "error" in parsed):
                last_payload = parsed
        if last_payload is None:
            raise McpClientError("MCP SSE response did not contain a valid JSON-RPC payload.")
        return last_payload

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise McpClientError(f"Invalid JSON response from MCP server: {exc}") from exc
    if not isinstance(parsed, dict):
        raise McpClientError("MCP response must be a JSON object.")
    return parsed


def _extract_result(payload: dict[str, Any]) -> Any:
    if "error" in payload and payload["error"]:
        err = payload["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise McpClientError(f"MCP error: {msg}")
    return payload.get("result")


def _extract_tool_content(result: Any) -> str:
    if isinstance(result, str):
        return result
    if not isinstance(result, dict):
        return json.dumps(result)
    content = result.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                else:
                    parts.append(json.dumps(item))
            else:
                parts.append(str(item))
        text = "\n".join(p for p in parts if p)
        if result.get("isError"):
            return f"Error: {text or 'MCP tool returned an error.'}"
        return text or json.dumps(result)
    return json.dumps(result)


class HttpMcpClient:
    """Synchronous Streamable HTTP MCP client usable in workers and threads."""

    def __init__(
        self,
        endpoint_url: str,
        *,
        auth_header: str | None = None,
        timeout_seconds: float = 30.0,
        allow_private_urls: bool = False,
    ) -> None:
        self.endpoint_url = validate_mcp_url(endpoint_url, allow_private=allow_private_urls)
        self.auth_header = auth_header
        self.timeout_seconds = timeout_seconds
        self._session_id: str | None = None
        self._next_id = 1

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _rpc(self, client: httpx.Client, method: str, params: dict[str, Any] | None = None) -> Any:
        req_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        try:
            resp = client.post(self.endpoint_url, json=payload, headers=self._headers())
        except httpx.HTTPError as exc:
            raise McpClientError(f"MCP HTTP request failed: {exc}") from exc

        sid = resp.headers.get("mcp-session-id") or resp.headers.get("Mcp-Session-Id")
        if sid:
            self._session_id = sid

        if resp.status_code >= 400:
            raise McpClientError(f"MCP server returned HTTP {resp.status_code}: {resp.text[:300]}")

        parsed = _parse_jsonrpc_body(resp.headers.get("content-type", ""), resp.text)
        return _extract_result(parsed)

    def _notify(self, client: httpx.Client, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        try:
            client.post(self.endpoint_url, json=payload, headers=self._headers())
        except httpx.HTTPError:
            pass

    def _initialize(self, client: httpx.Client) -> dict[str, Any]:
        result = self._rpc(
            client,
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "mnemos", "version": "1.0.0"},
            },
        )
        self._notify(client, "notifications/initialized")
        return result if isinstance(result, dict) else {}

    def discover_tools(self) -> tuple[dict[str, Any], list[McpToolSpec]]:
        with httpx.Client(timeout=self.timeout_seconds) as client:
            server_info = self._initialize(client)
            result = self._rpc(client, "tools/list", {})
        raw_tools = result.get("tools", []) if isinstance(result, dict) else []
        specs = [
            McpToolSpec(
                name=str(t.get("name", "")).strip(),
                description=str(t.get("description", "")).strip(),
                input_schema=t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object", "properties": {}},
            )
            for t in raw_tools
            if isinstance(t, dict) and t.get("name")
        ]
        return server_info, specs

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
        with httpx.Client(timeout=self.timeout_seconds) as client:
            self._initialize(client)
            result = self._rpc(
                client,
                "tools/call",
                {"name": tool_name, "arguments": arguments or {}},
            )
        return _extract_tool_content(result)


class StdioMcpClient:
    """Optional local stdio MCP client (disabled unless explicitly enabled)."""

    def __init__(self, command: str, args: list[str] | None = None, timeout_seconds: float = 30.0) -> None:
        if not command or not command.strip():
            raise McpClientError("MCP stdio command is required.")
        self.command = command.strip()
        self.args = list(args or [])
        self.timeout_seconds = timeout_seconds

    def _run_session(self, requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
        stdin_data = "\n".join(json.dumps(r) for r in requests) + "\n"
        try:
            completed = subprocess.run(
                [self.command, *self.args],
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise McpClientError(f"MCP stdio process failed: {exc}") from exc

        responses: list[dict[str, Any]] = []
        for line in completed.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and ("id" in parsed or "result" in parsed or "error" in parsed):
                responses.append(parsed)
        if not responses:
            err = completed.stderr.strip()[:300]
            raise McpClientError(f"No JSON-RPC response from MCP stdio server. {err}".strip())
        return responses

    def discover_tools(self) -> tuple[dict[str, Any], list[McpToolSpec]]:
        reqs = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "mnemos", "version": "1.0.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ]
        resps = {r.get("id"): r for r in self._run_session(reqs)}
        init_res = _extract_result(resps.get(1, {})) if 1 in resps else {}
        list_res = _extract_result(resps.get(2, {})) if 2 in resps else {}
        raw_tools = list_res.get("tools", []) if isinstance(list_res, dict) else []
        specs = [
            McpToolSpec(
                name=str(t.get("name", "")).strip(),
                description=str(t.get("description", "")).strip(),
                input_schema=t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object", "properties": {}},
            )
            for t in raw_tools
            if isinstance(t, dict) and t.get("name")
        ]
        return init_res if isinstance(init_res, dict) else {}, specs

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
        reqs = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "mnemos", "version": "1.0.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments or {}},
            },
        ]
        resps = {r.get("id"): r for r in self._run_session(reqs)}
        if 2 not in resps:
            raise McpClientError("MCP stdio server did not respond to tools/call.")
        return _extract_tool_content(_extract_result(resps[2]))


def build_mcp_client(
    *,
    transport: str,
    endpoint_url: str | None = None,
    auth_header: str | None = None,
    command: str | None = None,
    args: list[str] | None = None,
    timeout_seconds: float = 30.0,
    allow_stdio: bool = False,
    allow_private_urls: bool = False,
) -> HttpMcpClient | StdioMcpClient:
    mode = (transport or "http").lower().strip()
    if mode == "http":
        if not endpoint_url:
            raise McpClientError("endpoint_url is required for HTTP MCP servers.")
        return HttpMcpClient(
            endpoint_url,
            auth_header=auth_header,
            timeout_seconds=timeout_seconds,
            allow_private_urls=allow_private_urls,
        )
    if mode == "stdio":
        if not allow_stdio:
            raise McpClientError("stdio MCP transport is disabled on this server (set ALLOW_MCP_STDIO=true to enable).")
        return StdioMcpClient(command or "", args=args, timeout_seconds=timeout_seconds)
    raise McpClientError(f"Unsupported MCP transport: {transport}")
