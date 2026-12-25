"""A minimal MCP client for the Streamable HTTP transport (standard library only).

Sends JSON-RPC over POST with ``Accept: application/json, text/event-stream``,
handles both plain JSON and SSE responses, and carries ``Mcp-Session-Id``.
Meko requires ``Authorization: Bearer <key>`` and a ``User-Agent`` header
(https://docs.mekodata.ai/use-meko/api-keys/).
"""

from __future__ import annotations

import itertools
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from concord import __version__
from concord.meko import MCP_URL, USER_AGENT

PROTOCOL_VERSION = "2025-06-18"


class MCPError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, code: int | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass
class ToolResult:
    content: list[dict] = field(default_factory=list)
    structured: Any = None
    is_error: bool = False

    @property
    def text(self) -> str:
        return "\n".join(c.get("text", "") for c in self.content if c.get("type") == "text")

    @property
    def data(self) -> Any:
        """structuredContent if present, else the text parsed as JSON, else None."""
        if self.structured is not None:
            return self.structured
        txt = self.text.strip()
        if txt[:1] in ("{", "["):
            try:
                return json.loads(txt)
            except json.JSONDecodeError:
                return None
        return None


def _redact(text: str, token: str | None) -> str:
    return text.replace(token, "***") if token else text


class MCPClient:
    def __init__(
        self,
        token: str | None,
        url: str = MCP_URL,
        user_agent: str = USER_AGENT,
        timeout: float = 60.0,
        opener: Callable[..., Any] | None = None,
    ):
        self.url = url
        self.token = token
        self.user_agent = user_agent
        self.timeout = timeout
        self._open = opener or urllib.request.urlopen
        self._ids = itertools.count(1)
        self.session_id: str | None = None
        self.protocol_version: str | None = None
        self.server_info: dict = {}

    # -- transport -----------------------------------------------------
    def _headers(self) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": self.user_agent,
        }
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        if self.protocol_version:
            h["MCP-Protocol-Version"] = self.protocol_version
        return h

    def _post(self, message: dict) -> dict | None:
        body = json.dumps(message).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, headers=self._headers(), method="POST")
        try:
            resp = self._open(req, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise MCPError(f"HTTP {exc.code} from MCP server: {_redact(detail, self.token)}", status=exc.code) from None
        except urllib.error.URLError as exc:
            raise MCPError(f"cannot reach MCP server {self.url}: {exc.reason}") from None
        with resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self.session_id = sid
            status = getattr(resp, "status", 200)
            if "id" not in message:  # notification
                return None
            if status == 202:
                raise MCPError("server accepted a request without returning a response", status=status)
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/event-stream" in ctype:
                return self._read_sse(resp, message["id"])
            raw = resp.read().decode("utf-8")
            if not raw.strip():
                raise MCPError("empty response from MCP server", status=status)
            data = json.loads(raw)
            if isinstance(data, list):  # batched
                data = next((d for d in data if d.get("id") == message["id"]), None)
            return data

    @staticmethod
    def _read_sse(resp: Any, want_id: int) -> dict:
        data_lines: list[str] = []
        while True:
            raw = resp.readline()
            if not raw:
                break
            line = raw.decode("utf-8").rstrip("\r\n")
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif line == "":
                if data_lines:
                    payload = "\n".join(data_lines)
                    data_lines = []
                    try:
                        msg = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(msg, dict) and msg.get("id") == want_id and ("result" in msg or "error" in msg):
                        return msg
        if data_lines:
            msg = json.loads("\n".join(data_lines))
            if msg.get("id") == want_id:
                return msg
        raise MCPError("SSE stream ended without a response")

    def request(self, method: str, params: dict | None = None) -> Any:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": next(self._ids), "method": method}
        if params is not None:
            msg["params"] = params
        resp = self._post(msg)
        if resp is None:
            raise MCPError(f"no response to {method}")
        if "error" in resp:
            err = resp["error"] or {}
            raise MCPError(f"{method} failed: {err.get('message', err)}", code=err.get("code"))
        return resp.get("result")

    def notify(self, method: str, params: dict | None = None) -> None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._post(msg)

    # -- MCP -----------------------------------------------------------
    def initialize(self) -> dict:
        result = self.request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "concord", "version": __version__},
        })
        self.protocol_version = result.get("protocolVersion", PROTOCOL_VERSION)
        self.server_info = result.get("serverInfo", {})
        self.notify("notifications/initialized")
        return result

    def list_tools(self) -> list[dict]:
        tools: list[dict] = []
        cursor = None
        while True:
            result = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools.extend(result.get("tools", []))
            cursor = result.get("nextCursor")
            if not cursor:
                return tools

    def call_tool(self, name: str, arguments: dict | None = None) -> ToolResult:
        args = {k: v for k, v in (arguments or {}).items() if v is not None}
        result = self.request("tools/call", {"name": name, "arguments": args})
        tr = ToolResult(
            content=list(result.get("content") or []),
            structured=result.get("structuredContent"),
            is_error=bool(result.get("isError")),
        )
        if tr.is_error:
            raise MCPError(f"tool {name} returned an error: {tr.text[:500]}")
        return tr

    def close(self) -> None:
        if not self.session_id:
            return
        req = urllib.request.Request(self.url, headers=self._headers(), method="DELETE")
        try:
            self._open(req, timeout=self.timeout).close()
        except (urllib.error.URLError, OSError):
            pass  # servers may not support explicit session termination
        self.session_id = None

    def __enter__(self) -> "MCPClient":
        self.initialize()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def find_value(data: Any, keys: tuple[str, ...]) -> Any:
    """Depth-first search for the first non-empty value under any of ``keys``."""
    if isinstance(data, dict):
        for k in keys:
            if data.get(k) not in (None, "", []):
                return data[k]
        for v in data.values():
            found = find_value(v, keys)
            if found not in (None, "", []):
                return found
    elif isinstance(data, list):
        for v in data:
            found = find_value(v, keys)
            if found not in (None, "", []):
                return found
    return None
