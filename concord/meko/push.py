"""Push a compiled bundle into a Meko datapack, idempotently.

``memory_add`` stores text as written with no duplicate check
(https://docs.mekodata.ai/concepts/memory/), so Concord keeps a push ledger
(``BUILD/.concord-push.json``) mapping each rule ID to the Meko memory ID and
the fingerprint it pushed. Re-running push then:

* adds rules that are new            -> ``memory_add``
* rewrites rules whose text changed  -> ``memory_update`` (same writer agent_id)
* deletes rules removed from the repo -> ``memory_delete_by_id``, only with ``prune=True``
* uploads knowledge docs whose sha256 changed (Datapack REST API; Meko also dedupes)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from concord.compile import load_docs, load_entries
from concord.meko.mcp_client import find_value
from concord.model import Entry, KnowledgeDoc

LEDGER_NAME = ".concord-push.json"
DEFAULT_AGENT_ID = "concord"


@dataclass
class PushPlan:
    datapack_id: str
    add: list[Entry] = field(default_factory=list)
    update: list[tuple[Entry, str]] = field(default_factory=list)  # (entry, memory_id)
    delete: list[tuple[str, str | None]] = field(default_factory=list)  # (rule id, memory_id)
    unchanged: list[str] = field(default_factory=list)
    docs: list[KnowledgeDoc] = field(default_factory=list)
    docs_unchanged: list[str] = field(default_factory=list)
    artifacts: list[Path] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"datapack {self.datapack_id}: memories +{len(self.add)} ~{len(self.update)} "
            f"-{len(self.delete)} ={len(self.unchanged)}; knowledge docs {len(self.docs)} to upload, "
            f"{len(self.docs_unchanged)} unchanged; artifacts {len(self.artifacts)}"
        )


def load_ledger(build: Path) -> dict:
    path = build / LEDGER_NAME
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"memories": {}, "documents": {}}


def save_ledger(build: Path, ledger: dict) -> None:
    with open(build / LEDGER_NAME, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(ledger, fh, indent=2, sort_keys=True)
        fh.write("\n")


def plan_push(build: Path, datapack_id: str, with_artifacts: bool = True) -> PushPlan:
    ledger = load_ledger(build)
    if ledger.get("datapack_id") not in (None, datapack_id):
        ledger = {"memories": {}, "documents": {}}  # different datapack: start fresh
    plan = PushPlan(datapack_id=datapack_id)
    entries = load_entries(build)
    current = {e.id for e in entries}
    for e in entries:
        prev = ledger["memories"].get(e.id)
        if prev is None:
            plan.add.append(e)
        elif prev.get("fingerprint") == e.fingerprint():
            plan.unchanged.append(e.id)
        elif prev.get("memory_id"):
            plan.update.append((e, prev["memory_id"]))
        else:
            plan.add.append(e)  # memory id unknown: cannot update in place
    for rid, prev in sorted(ledger["memories"].items()):
        if rid not in current:
            plan.delete.append((rid, prev.get("memory_id")))
    for d in load_docs(build):
        if ledger["documents"].get(d.name, {}).get("sha256") == d.sha256:
            plan.docs_unchanged.append(d.name)
        else:
            plan.docs.append(d)
    if with_artifacts:
        plan.artifacts = [p for p in (build / "manifest.json", build / "drift.md") if p.is_file()]
    return plan


def extract_memory_id(result: Any) -> str | None:
    """memory_add's result shape is undocumented; look for an id in common places."""
    data = getattr(result, "data", result)
    found = find_value(data, ("memory_id", "id"))
    if isinstance(found, (str, int)):
        return str(found)
    text = getattr(result, "text", "")
    m = re.search(r"\b(?:memory[_ ]id|id)\b[\"':\s=]+([A-Za-z0-9-]{6,})", text or "")
    return m.group(1) if m else None


def execute_push(
    plan: PushPlan,
    build: Path,
    mcp: Any,
    rest: Any,
    agent_id: str = DEFAULT_AGENT_ID,
    prune: bool = False,
    log: Callable[[str], None] = print,
) -> dict:
    ledger = load_ledger(build)
    if ledger.get("datapack_id") not in (None, plan.datapack_id):
        ledger = {"memories": {}, "documents": {}}
    ledger["datapack_id"] = plan.datapack_id
    ledger.setdefault("memories", {})
    ledger.setdefault("documents", {})
    stats = {"added": 0, "updated": 0, "deleted": 0, "docs": 0, "artifacts": 0, "missing_ids": 0}
    try:
        for e in plan.add:
            res = mcp.call_tool("memory_add", {
                "text": e.text, "agent_id": agent_id, "datapack_id": plan.datapack_id, "metadata": e.metadata(),
            })
            mid = extract_memory_id(res)
            if mid is None:
                stats["missing_ids"] += 1
            ledger["memories"][e.id] = {"memory_id": mid, "fingerprint": e.fingerprint()}
            stats["added"] += 1
            log(f"memory_add {e.id} -> {mid or '(id not returned)'}")
        for e, mid in plan.update:
            mcp.call_tool("memory_update", {
                "memory_id": mid, "text": e.text, "agent_id": agent_id, "datapack_id": plan.datapack_id,
            })
            ledger["memories"][e.id] = {"memory_id": mid, "fingerprint": e.fingerprint()}
            stats["updated"] += 1
            log(f"memory_update {e.id} ({mid})")
        if prune:
            for rid, mid in plan.delete:
                if mid:
                    mcp.call_tool("memory_delete_by_id", {
                        "memory_id": mid, "agent_id": agent_id, "datapack_id": plan.datapack_id,
                    })
                    log(f"memory_delete_by_id {rid} ({mid})")
                ledger["memories"].pop(rid, None)
                stats["deleted"] += 1
        for d in plan.docs:
            status = rest.upload_document(plan.datapack_id, d.name, d.data)
            state = status.get("state")
            log(f"knowledge {d.name}: {state}")
            if state in ("completed", "already_uploaded", "uploaded"):
                ledger["documents"][d.name] = {"sha256": d.sha256, "key": status.get("key")}
                stats["docs"] += 1
        for p in plan.artifacts:
            ctype = "application/json" if p.suffix == ".json" else "text/markdown"
            res = rest.put_artifact(plan.datapack_id, p.name, p.read_bytes(), ctype) or {}
            log(f"artifact {p.name}: {res.get('content_hash', '(stored)')}")
            stats["artifacts"] += 1
    finally:
        save_ledger(build, ledger)
    return stats
