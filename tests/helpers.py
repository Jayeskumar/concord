"""Shared helpers for the offline test suite."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo-repo"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
HIDDEN = ROOT / "eval" / "hidden_checks.json"
GIT_NAME = "Concord Test"
GIT_EMAIL = "concord-test@example.invalid"
HAVE_GIT = shutil.which("git") is not None


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="concord-test-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return p


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), "-c", f"user.name={GIT_NAME}", "-c", f"user.email={GIT_EMAIL}",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        capture_output=True, text=True, check=True,
    )
    return out.stdout


def demo_workspace(dest: Path, baseline: bool = False) -> Path:
    from concord.scaffold import demo_init

    demo_init(dest, baseline=baseline, git_name=GIT_NAME, git_email=GIT_EMAIL)
    git(dest, "config", "commit.gpgsign", "false")
    return dest


class FakeHTTPServer:
    """Run a handler function on 127.0.0.1 in a background thread."""

    def __init__(self, handle: Callable[[BaseHTTPRequestHandler, bytes], None]):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _dispatch(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append({
                    "method": self.command, "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body,
                })
                handle(self, body)

            do_GET = do_POST = do_DELETE = do_PATCH = _dispatch

            def log_message(self, *args: Any) -> None:  # keep test output clean
                pass

        self.requests: list[dict] = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> "FakeHTTPServer":
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def send_json(h: BaseHTTPRequestHandler, status: int, payload: Any, headers: dict[str, str] | None = None) -> None:
    data = json.dumps(payload).encode("utf-8")
    h.send_response(status)
    h.send_header("Content-Type", "application/json")
    h.send_header("Content-Length", str(len(data)))
    for k, v in (headers or {}).items():
        h.send_header(k, v)
    h.end_headers()
    h.wfile.write(data)


class FakeToolResult:
    def __init__(self, data: Any = None, text: str = ""):
        self.data = data
        self.text = text if text else (json.dumps(data) if data is not None else "")


class FakeMCP:
    """In-memory stand-in for MCPClient.call_tool, modelling Meko's memory tools."""

    def __init__(self, return_ids: bool = True):
        self.calls: list[tuple[str, dict]] = []
        self.memories: dict[str, dict] = {}
        self.return_ids = return_ids
        self._n = 0

    def call_tool(self, name: str, args: dict) -> FakeToolResult:
        self.calls.append((name, dict(args)))
        if name == "memory_add":
            self._n += 1
            mid = f"mem-{self._n:03d}"
            self.memories[mid] = {"id": mid, "memory": args["text"], "agent_id": args.get("agent_id")}
            return FakeToolResult({"results": [{"id": mid, "memory": args["text"], "event": "ADD"}]}
                                  if self.return_ids else {"status": "ok"})
        if name == "memory_update":
            self.memories[args["memory_id"]]["memory"] = args["text"]
            return FakeToolResult({"id": args["memory_id"], "updated": True})
        if name == "memory_delete_by_id":
            self.memories.pop(args["memory_id"], None)
            return FakeToolResult({"deleted": True})
        if name == "memory_get_all":
            items = list(self.memories.values())
            size = args.get("page_size", 50)
            page = args.get("page", 1)
            chunk = items[(page - 1) * size: page * size]
            total = max(1, -(-len(items) // size))
            return FakeToolResult({"memories": chunk, "page": page, "total_pages": total})
        if name == "context_search":
            return FakeToolResult({"memory": [m["memory"] for m in self.memories.values()][:3],
                                   "knowledge_base": [], "conversation": []})
        if name == "conversation_create":
            return FakeToolResult({"conversation_id": "conv-1"})
        if name == "conversation_add_message":
            return FakeToolResult({"message_id": "msg-1"})
        raise AssertionError(f"unexpected tool {name}")


class FakeREST:
    def __init__(self) -> None:
        self.uploads: list[tuple[str, str, bytes]] = []
        self.artifacts: list[tuple[str, str]] = []

    def upload_document(self, datapack_id: str, filename: str, content: bytes) -> dict:
        self.uploads.append((datapack_id, filename, content))
        return {"state": "completed", "key": f"kb/{datapack_id}/{filename}"}

    def put_artifact(self, datapack_id: str, filename: str, content: bytes, content_type: str) -> dict:
        self.artifacts.append((datapack_id, filename))
        return {"content_hash": "h-" + filename}
