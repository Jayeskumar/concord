"""Pull memories back out of Meko and turn recorded DECISIONs into executable checks.

This closes the loop: a decision a human makes in a Claude Code session is
saved with ``memory_add`` in the DECISION format; ``concord pull`` reads it
back (``memory_get_all``), and ``concord guard`` then enforces its ``check:``
for every agent and in CI.
"""

from __future__ import annotations

from typing import Any

from concord.model import Check
from concord.protocol import Record, checks_from_record, parse_record

TEXT_KEYS = ("memory", "text", "content", "data")
LIST_KEYS = ("memories", "results", "items", "data")


def _items(data: Any) -> list[dict]:
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for k in LIST_KEYS:
            v = data.get(k)
            if isinstance(v, list):
                return [d for d in v if isinstance(d, dict)]
            if isinstance(v, dict):
                nested = _items(v)
                if nested:
                    return nested
    return []


def memory_text(item: dict) -> str:
    for k in TEXT_KEYS:
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return ""


def pull_memories(mcp: Any, datapack_id: str, agent_id: str = "concord", promoted: bool | None = None,
                  page_size: int = 50, max_pages: int = 100) -> list[dict]:
    """Page through memory_get_all until total_pages (Meko skills say: never stop at page 1)."""
    out: list[dict] = []
    page = 1
    while page <= max_pages:
        args: dict[str, Any] = {"datapack_id": datapack_id, "agent_id": agent_id, "page": page, "page_size": page_size}
        if promoted is not None:
            args["promoted"] = promoted
        res = mcp.call_tool("memory_get_all", args)
        data = res.data
        items = _items(data)
        if not items and data is None and res.text.strip():
            items = [{"memory": line} for line in res.text.splitlines() if line.strip()]
        out.extend(items)
        total = data.get("total_pages") if isinstance(data, dict) else None
        if not items or (isinstance(total, int) and page >= total) or (total is None and len(items) < page_size):
            break
        page += 1
    return out


def records_from_memories(memories: list[dict]) -> list[Record]:
    recs = []
    for m in memories:
        r = parse_record(memory_text(m))
        if r is not None:
            recs.append(r)
    return recs


def decision_checks(records: list[Record]) -> tuple[list[Check], list[str]]:
    checks: list[Check] = []
    errors: list[str] = []
    for r in records:
        if r.head != "DECISION":
            continue
        try:
            checks.extend(checks_from_record(r))
        except ValueError as exc:
            errors.append(str(exc))
    return checks, errors
