"""Meko Datapack REST API client (standard library only).

Endpoints, headers, envelope and limits follow
https://docs.mekodata.ai/reference/datapack-api/ :

* base ``https://api.mekodata.ai/api/v1``; ``Authorization: Bearer mko_tkn_...`` and a
  ``User-Agent`` on every call;
* success bodies carry ``data``; errors carry ``data: null`` plus ``error.code``/``error.message``;
* 60 requests/minute per key (burst 10), ``429`` with ``Retry-After``;
* knowledge upload = POST upload-url -> multipart POST to storage (fields first, file last,
  no Authorization) -> poll document status.
"""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable

from concord.meko import API_URL, USER_AGENT
from concord.model import sha256_bytes

TERMINAL_STATES = ("completed", "failed", "abandoned", "oversized")
CONTENT_TYPES = {
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".json": "application/json",
    ".csv": "text/csv",
    ".xml": "application/xml",
    ".html": "text/html",
    ".htm": "text/html",
    ".pdf": "application/pdf",
}


class MekoAPIError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


def encode_multipart(fields: dict[str, str], filename: str, content: bytes, content_type: str) -> tuple[bytes, str]:
    """multipart/form-data with every field first and the file part last."""
    boundary = "----concord" + uuid.uuid4().hex
    out = bytearray()
    for name, value in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode()
        out += str(value).encode("utf-8") + b"\r\n"
    out += (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode()
    out += content + b"\r\n" + f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


class MekoREST:
    def __init__(
        self,
        token: str,
        base_url: str = API_URL,
        user_agent: str = USER_AGENT,
        timeout: float = 60.0,
        opener: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int = 3,
    ):
        if not token:
            raise ValueError("a Meko API key is required (set MEKO_API_KEY)")
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.timeout = timeout
        self._open = opener or urllib.request.urlopen
        self._sleep = sleep
        self.max_retries = max_retries

    def _url(self, path_or_url: str, query: dict | None = None) -> str:
        if path_or_url.startswith(("http://", "https://")):
            url = path_or_url
        elif path_or_url.startswith("/api/"):
            parts = urllib.parse.urlsplit(self.base_url)
            url = f"{parts.scheme}://{parts.netloc}{path_or_url}"
        else:
            url = self.base_url + "/" + path_or_url.lstrip("/")
        if query:
            q = urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
            url += ("&" if "?" in url else "?") + q
        return url

    def request(self, method: str, path: str, body: Any = None, query: dict | None = None) -> Any:
        url = self._url(path, query)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Authorization": f"Bearer {self.token}", "User-Agent": self.user_agent, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with self._open(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8")
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                if exc.code == 429 and attempt < self.max_retries:
                    retry = exc.headers.get("Retry-After", "60") if exc.headers else "60"
                    self._sleep(float(retry) if str(retry).replace(".", "", 1).isdigit() else 60.0)
                    continue
                raise self._error(exc.code, raw) from None
            except urllib.error.URLError as exc:
                raise MekoAPIError(f"cannot reach {url}: {exc.reason}") from None
            if not raw.strip():
                return None
            payload = json.loads(raw)
            if isinstance(payload, dict) and payload.get("error"):
                raise self._error(200, raw)
            return payload.get("data", payload) if isinstance(payload, dict) else payload
        raise MekoAPIError("rate limited: retries exhausted", status=429)

    def _error(self, status: int, raw: str) -> MekoAPIError:
        code = message = None
        try:
            err = (json.loads(raw) or {}).get("error") or {}
            code, message = err.get("code"), err.get("message")
        except (json.JSONDecodeError, AttributeError):
            pass
        text = message or raw[:300]
        return MekoAPIError(f"Meko API {status} {code or ''}: {text}".replace(self.token, "***"), status, code)

    # -- datapacks -----------------------------------------------------
    def create_datapack(self, name: str, description: str | None = None) -> dict:
        if not 3 <= len(name) <= 60:
            raise ValueError("datapack name must be 3-60 characters")
        return self.request("POST", "/datapacks", {"name": name, "description": description} if description else {"name": name})

    def list_datapacks(self, q: str | None = None, limit: int = 100) -> dict:
        return self.request("GET", "/datapacks", query={"q": q, "limit": limit})

    def get_datapack(self, datapack_id: str) -> dict:
        return self.request("GET", f"/datapacks/{urllib.parse.quote(datapack_id)}")

    # -- knowledge base ------------------------------------------------
    def kb_upload_url(self, datapack_id: str, filename: str, size: int, content_hash: str) -> dict:
        return self.request(
            "POST",
            f"/datapacks/{urllib.parse.quote(datapack_id)}/knowledge-bases/upload-url",
            {"filename": filename, "size": size, "content_hash": content_hash, "client": "concord"},
        )

    def upload_to_storage(self, url: str, fields: dict[str, str], filename: str, content: bytes, content_type: str) -> None:
        body, ctype = encode_multipart(fields or {}, filename, content, content_type)
        # Presigned storage POST: no API key and no Authorization header.
        req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype, "User-Agent": self.user_agent}, method="POST")
        try:
            with self._open(req, timeout=self.timeout) as resp:
                resp.read()
        except urllib.error.HTTPError as exc:
            raise MekoAPIError(f"storage upload failed: HTTP {exc.code}: {exc.read()[:300]!r}", exc.code) from None

    def kb_document_status(self, datapack_id: str, document_key: str | None = None, status_url: str | None = None) -> dict:
        if status_url:
            return self.request("GET", status_url)
        return self.request(
            "GET", f"/datapacks/{urllib.parse.quote(datapack_id)}/knowledge-bases/document-status",
            query={"document_key": document_key},
        )

    def upload_document(
        self, datapack_id: str, filename: str, content: bytes,
        wait: bool = True, poll_interval: float = 5.0, timeout: float = 600.0,
    ) -> dict:
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in CONTENT_TYPES:
            raise ValueError(f"{filename}: Meko accepts {', '.join(sorted(CONTENT_TYPES))}")
        info = self.kb_upload_url(datapack_id, filename, len(content), sha256_bytes(content)) or {}
        key = info.get("key")
        if info.get("already_uploaded"):
            return {"state": "already_uploaded", "key": key}
        self.upload_to_storage(info["url"], info.get("fields") or {}, filename, content, CONTENT_TYPES[ext])
        if not wait:
            return {"state": "uploaded", "key": key}
        deadline = time.monotonic() + timeout
        while True:
            status = self.kb_document_status(datapack_id, document_key=key, status_url=info.get("status_url")) or {}
            state = status.get("state")
            if state in TERMINAL_STATES:
                status.setdefault("key", key)
                return status
            if time.monotonic() > deadline:
                return {"state": state or "unknown", "key": key, "timed_out": True}
            self._sleep(poll_interval)

    # -- memories and artifacts ----------------------------------------
    def promote_memories(self, datapack_id: str, memory_ids: list[str]) -> Any:
        return self.request("POST", "/promote-memories", {"datapack_id": datapack_id, "memory_ids": memory_ids})

    def put_artifact(self, datapack_id: str, filename: str, content: bytes, content_type: str) -> dict:
        return self.request(
            "POST", f"/datapacks/{urllib.parse.quote(datapack_id)}/artifacts",
            {"filename": filename, "content_type": content_type, "content_base64": base64.b64encode(content).decode("ascii")},
        )
