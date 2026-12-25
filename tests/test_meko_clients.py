"""MCP (Streamable HTTP) and Datapack REST clients against local fake servers."""

import json
import unittest
from http.server import BaseHTTPRequestHandler

from concord.meko.mcp_client import MCPClient, MCPError
from concord.meko.rest import MekoAPIError, MekoREST, encode_multipart

from tests.helpers import FakeHTTPServer, send_json

KEY = "test-key-not-real"


def mcp_handler(sse: bool):
    state = {"n": 0}

    def handle(h: BaseHTTPRequestHandler, body: bytes) -> None:
        if h.command == "DELETE":
            h.send_response(200)
            h.end_headers()
            return
        if h.headers.get("Authorization") != f"Bearer {KEY}":
            send_json(h, 401, {"error": "unauthorized"})
            return
        if not h.headers.get("User-Agent"):
            send_json(h, 400, {"error": "User-Agent required"})
            return
        msg = json.loads(body)
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:  # notification
            h.send_response(202)
            h.end_headers()
            return
        if method == "initialize":
            send_json(h, 200, {"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                "serverInfo": {"name": "fake-meko", "version": "0"}}}, {"Mcp-Session-Id": "sess-1"})
            return
        if h.headers.get("Mcp-Session-Id") != "sess-1":
            send_json(h, 400, {"error": "missing session"})
            return
        if method == "tools/list":
            cursor = (msg.get("params") or {}).get("cursor")
            tools = [{"name": "memory_add"}] if not cursor else [{"name": "context_search"}]
            result = {"tools": tools, **({} if cursor else {"nextCursor": "p2"})}
        elif method == "tools/call":
            name = msg["params"]["name"]
            if name == "boom":
                send_json(h, 200, {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "bad args"}})
                return
            if name == "fails":
                result = {"content": [{"type": "text", "text": "datapack not found"}], "isError": True}
            else:
                state["n"] += 1
                result = {"content": [{"type": "text", "text": json.dumps(
                    {"id": f"mem-{state['n']}", "args": msg["params"]["arguments"]})}]}
        else:
            send_json(h, 200, {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no method"}})
            return
        response = {"jsonrpc": "2.0", "id": mid, "result": result}
        if sse:
            events = (
                'event: message\ndata: {"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}\n\n'
                f"event: message\ndata: {json.dumps(response)}\n\n"
            ).encode("utf-8")
            h.send_response(200)
            h.send_header("Content-Type", "text/event-stream")
            h.send_header("Content-Length", str(len(events)))
            h.end_headers()
            h.wfile.write(events)
        else:
            send_json(h, 200, response)

    return handle


class MCPClientTest(unittest.TestCase):
    def run_session(self, sse: bool) -> None:
        with FakeHTTPServer(mcp_handler(sse)) as srv:
            with MCPClient(KEY, url=srv.url + "/mcp") as client:
                self.assertEqual(client.server_info["name"], "fake-meko")
                self.assertEqual([t["name"] for t in client.list_tools()], ["memory_add", "context_search"])
                res = client.call_tool("memory_add", {"text": "x", "agent_id": "codex", "metadata": None})
                self.assertEqual(res.data["id"], "mem-1")
                self.assertEqual(res.data["args"], {"text": "x", "agent_id": "codex"})  # None dropped
                with self.assertRaises(MCPError):
                    client.call_tool("boom", {})
                with self.assertRaises(MCPError) as ctx:
                    client.call_tool("fails", {})
                self.assertIn("datapack not found", str(ctx.exception))
            posts = [r for r in srv.requests if r["method"] == "POST"]
            self.assertTrue(all(r["headers"]["accept"] == "application/json, text/event-stream" for r in posts))
            self.assertTrue(all(r["headers"]["user-agent"].startswith("concord/") for r in posts))
            self.assertEqual(posts[1]["headers"].get("mcp-session-id"), "sess-1")
            self.assertEqual(posts[2]["headers"].get("mcp-protocol-version"), "2025-06-18")
            self.assertEqual(srv.requests[-1]["method"], "DELETE")

    def test_json_responses(self) -> None:
        self.run_session(sse=False)

    def test_sse_responses(self) -> None:
        self.run_session(sse=True)

    def test_http_error_never_leaks_the_key(self) -> None:
        def handle(h: BaseHTTPRequestHandler, body: bytes) -> None:
            send_json(h, 401, {"error": f"bad key Bearer {KEY}"})

        with FakeHTTPServer(handle) as srv:
            client = MCPClient(KEY, url=srv.url)
            with self.assertRaises(MCPError) as ctx:
                client.initialize()
        self.assertEqual(ctx.exception.status, 401)
        self.assertNotIn(KEY, str(ctx.exception))


def rest_handler(base_holder: dict):
    state = {"status_polls": 0, "list_calls": 0}

    def handle(h: BaseHTTPRequestHandler, body: bytes) -> None:
        path = h.path
        if path == "/storage":
            if h.headers.get("Authorization") is not None:  # storage POST must not carry the API key
                send_json(h, 403, {"error": "unexpected Authorization header"})
                return
            h.send_response(204)
            h.end_headers()
            return
        if h.headers.get("Authorization") != f"Bearer {KEY}" or not h.headers.get("User-Agent"):
            send_json(h, 401, {"data": None, "error": {"code": "UNAUTHORIZED", "message": "no"}})
            return
        if h.command == "POST" and path == "/api/v1/datapacks":
            req = json.loads(body)
            send_json(h, 201, {"data": {"datapack_id": "dp-1", "agent_id": "a-1", "name": req["name"]}})
        elif h.command == "GET" and path.startswith("/api/v1/datapacks?"):
            state["list_calls"] += 1
            if state["list_calls"] == 1:
                send_json(h, 429, {"data": None, "error": {"code": "PAT_RATE_LIMITED", "message": "slow"}},
                          {"Retry-After": "2"})
            else:
                send_json(h, 200, {"data": {"items": [{"datapack_id": "dp-1"}], "has_more": False}})
        elif path == "/api/v1/datapacks/dp-1/knowledge-bases/upload-url":
            req = json.loads(body)
            dupe = req["filename"] == "dupe.md"
            send_json(h, 200, {"data": {
                "url": base_holder["url"] + "/storage", "fields": {"key": "kb/x", "policy": "p"},
                "key": "kb/x", "already_uploaded": dupe,
                "status_url": "/api/v1/datapacks/dp-1/knowledge-bases/document-status?document_key=kb%2Fx",
            }})
        elif path.startswith("/api/v1/datapacks/dp-1/knowledge-bases/document-status"):
            state["status_polls"] += 1
            send_json(h, 200, {"data": {"state": "indexing" if state["status_polls"] < 2 else "completed"}})
        elif path == "/api/v1/datapacks/dp-1/artifacts":
            req = json.loads(body)
            send_json(h, 201, {"data": {"content_hash": "sha-" + req["filename"]}})
        else:
            send_json(h, 404, {"data": None, "error": {"code": "NOT_FOUND", "message": "no such datapack"}})

    return handle


class CLIPushApplyTest(unittest.TestCase):
    """`concord push --create-datapack --apply` end to end against one fake Meko (MCP + REST)."""

    def test_push_apply(self) -> None:
        import contextlib
        import io
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock

        from concord.cli import main
        from tests.helpers import DEMO

        holder: dict = {}
        mcp = mcp_handler(sse=False)

        def handle(h: BaseHTTPRequestHandler, body: bytes) -> None:
            if h.path.startswith("/mcp"):
                mcp(h, body)
            elif h.path == "/storage":
                h.send_response(204)
                h.end_headers()
            elif h.path == "/api/v1/datapacks":
                send_json(h, 201, {"data": {"datapack_id": "dp-9", "name": json.loads(body)["name"]}})
            elif h.path.endswith("/knowledge-bases/upload-url"):
                send_json(h, 200, {"data": {"url": holder["url"] + "/storage", "fields": {"key": "k"},
                                            "key": "k", "already_uploaded": False}})
            elif "document-status" in h.path:
                send_json(h, 200, {"data": {"state": "completed"}})
            elif h.path.endswith("/artifacts"):
                send_json(h, 201, {"data": {"content_hash": "abc"}})
            else:
                send_json(h, 404, {"data": None, "error": {"code": "NOT_FOUND", "message": h.path}})

        with tempfile.TemporaryDirectory() as tmp, FakeHTTPServer(handle) as srv:
            holder["url"] = srv.url
            build = Path(tmp) / "b"
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["compile", str(DEMO), "-o", str(build)]), 0)
                with mock.patch.dict(os.environ, {"MEKO_API_KEY": KEY}):
                    code = main(["push", str(build), "--create-datapack", "ledgerlite", "--apply",
                                 "--mcp-url", srv.url + "/mcp", "--api-url", srv.url + "/api/v1"])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("created datapack ledgerlite: dp-9", out.getvalue())
            stats = json.loads(out.getvalue().strip().splitlines()[-1])
            self.assertEqual(stats, {"added": 26, "updated": 0, "deleted": 0, "docs": 8,
                                     "artifacts": 2, "missing_ids": 0})
            calls = [json.loads(r["body"]) for r in srv.requests
                     if r["path"].startswith("/mcp") and r["method"] == "POST" and r["body"]]
            adds = [c for c in calls if c.get("method") == "tools/call"]
            self.assertTrue(all(c["params"]["arguments"]["datapack_id"] == "dp-9" for c in adds))
            ledger = json.loads((build / ".concord-push.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["datapack_id"], "dp-9")
            self.assertEqual(len(ledger["memories"]), 26)


class RESTClientTest(unittest.TestCase):
    def test_full_flow(self) -> None:
        holder: dict = {}
        sleeps: list[float] = []
        with FakeHTTPServer(rest_handler(holder)) as srv:
            holder["url"] = srv.url
            api = MekoREST(KEY, base_url=srv.url + "/api/v1", sleep=sleeps.append)
            self.assertEqual(api.create_datapack("ledgerlite")["datapack_id"], "dp-1")
            self.assertEqual(api.list_datapacks()["items"][0]["datapack_id"], "dp-1")
            self.assertEqual(sleeps[0], 2.0)  # honoured Retry-After
            status = api.upload_document("dp-1", "rules.md", b"# rules\n", poll_interval=0.01)
            self.assertEqual(status["state"], "completed")
            self.assertEqual(api.upload_document("dp-1", "dupe.md", b"x")["state"], "already_uploaded")
            self.assertEqual(api.put_artifact("dp-1", "m.json", b"{}", "application/json")["content_hash"], "sha-m.json")
            with self.assertRaises(MekoAPIError) as ctx:
                api.get_datapack("missing")
            self.assertEqual((ctx.exception.status, ctx.exception.code), (404, "NOT_FOUND"))
            storage = [r for r in srv.requests if r["path"] == "/storage"]
            self.assertEqual(len(storage), 1)
            body = storage[0]["body"]
            self.assertLess(body.index(b'name="policy"'), body.index(b'name="file"'))  # file last
            upload_req = json.loads([r for r in srv.requests if r["path"].endswith("upload-url")][0]["body"])
            self.assertEqual(len(upload_req["content_hash"]), 64)
        with self.assertRaises(ValueError):
            api.upload_document("dp-1", "image.png", b"x")
        with self.assertRaises(ValueError):
            MekoREST("")

    def test_multipart_shape(self) -> None:
        body, ctype = encode_multipart({"a": "1"}, "f.md", b"hello", "text/markdown")
        boundary = ctype.split("boundary=")[1]
        self.assertTrue(body.endswith(f"--{boundary}--\r\n".encode()))
        self.assertIn(b'filename="f.md"', body)


if __name__ == "__main__":
    unittest.main()
