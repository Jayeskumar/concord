"""Deterministic review agent: check a branch against the datapack before merge.

1. Which rules apply? Entries whose scope matches a changed file, ranked by
   overlap with the added code (offline), plus whatever Meko's
   ``context_search`` returns for the change (online, optional).
2. What is broken? Executable checks run on the *added* lines only, so old
   debt does not block a new PR.
3. Is the change citing its context? Commit trailers ``Follows:`` are listed.

Optionally the review is stored as a Meko conversation turn with
``reasoning``, which Meko shows as a decision trace.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from concord.gitutil import added_lines, changed_files, commits
from concord.globs import match_any
from concord.guard import Violation, run_checks
from concord.model import Check, Entry
from concord.score import cited_ids
from concord.textutil import read_text, tokens

BLOCKING = ("blocker", "major")


@dataclass
class ReviewReport:
    base: str
    head: str
    files: list[str]
    relevant: list[Entry] = field(default_factory=list)
    violations: list[Violation] = field(default_factory=list)
    cited: list[str] = field(default_factory=list)
    meko_context: str = ""

    @property
    def blocking(self) -> list[Violation]:
        return [v for v in self.violations if v.severity in BLOCKING]

    @property
    def verdict(self) -> str:
        return "changes requested" if self.blocking else "approve"


def rank_entries(entries: list[Entry], files: list[str], added_code: str, k: int = 10) -> list[Entry]:
    candidates = []
    for e in entries:
        if e.status != "active":
            continue
        if e.scope and not any(match_any(f, e.scope) for f in files):
            continue
        candidates.append(e)
    if not candidates:
        return []
    docs = [Counter(tokens(e.statement)) for e in candidates]
    df: Counter[str] = Counter()
    for d in docs:
        df.update(d.keys())
    n = len(docs)
    query = Counter(tokens(added_code + " " + " ".join(files)))
    scored = []
    for e, d in zip(candidates, docs):
        score = sum(math.log(1 + n / df[t]) * min(query[t], 3) for t in d if t in query)
        if e.scope:
            score += 1.0  # explicitly scoped to these files
        if e.severity == "major":
            score += 0.25
        scored.append((score, e.id, e))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [e for s, _, e in scored[:k] if s > 0]


def run_review(
    repo: Path,
    entries: list[Entry],
    checks: list[Check],
    base: str,
    head: str = "HEAD",
    mcp: Any = None,
    datapack_id: str | None = None,
    agent_id: str = "concord-review",
) -> ReviewReport:
    files = changed_files(repo, base, head)
    added = added_lines(repo, base, head)
    added_code_parts = []
    for rel, nums in added.items():
        lines = (read_text(repo / rel) or "").splitlines()
        added_code_parts.extend(lines[i - 1] for i in sorted(nums) if 0 < i <= len(lines))
    added_code = "\n".join(added_code_parts)
    report = ReviewReport(base=base, head=head, files=files)
    report.relevant = rank_entries(entries, files, added_code)
    line_checks = [c for c in checks if c.type in ("forbid", "max-line")]
    report.violations = run_checks(repo, line_checks, files=files, added_lines=added)
    # require-style checks only matter when this change touches a file they cover
    touched = [
        c for c in checks
        if c.type in ("require", "require-any")
        and any(match_any(f, c.globs) and not match_any(f, c.exclude) for f in files)
    ]
    report.violations += run_checks(repo, [c for c in touched if c.type == "require"], files=files)
    report.violations += run_checks(repo, [c for c in touched if c.type == "require-any"])
    ids: set[str] = set()
    for c in commits(repo, f"{base}..{head}"):
        ids.update(cited_ids(c.body + "\n" + c.subject))
    report.cited = sorted(ids)
    if mcp is not None:
        query = "Rules, decisions and gotchas for changes to: " + ", ".join(files[:12])
        res = mcp.call_tool("context_search", {
            "query": query, "datapack_id": datapack_id, "agent_id": agent_id, "limit": 8,
        })
        report.meko_context = res.text.strip()
    return report


def render_review(report: ReviewReport) -> str:
    out = [f"# Concord review: `{report.base}...{report.head}`", ""]
    out.append(f"**Verdict: {report.verdict}** ({len(report.blocking)} blocking, "
               f"{len(report.violations) - len(report.blocking)} minor finding(s); {len(report.files)} file(s) changed)")
    out.append("")
    if report.violations:
        out += ["## Findings", ""]
        for v in report.violations:
            where = f"{v.path}:{v.line}" if v.line else v.path
            out.append(f"- [{v.severity}] **{v.rule_id}** `{where}`: {v.message}")
            if v.excerpt:
                out.append(f"  - `{v.excerpt}`")
        out.append("")
    if report.relevant:
        out += ["## Rules that apply to this change", ""]
        for e in report.relevant:
            out.append(f"- **{e.id}** ({e.severity}): {e.statement}")
        out.append("")
    out += ["## Context citations", ""]
    if report.cited:
        out.append("Commits cite: " + ", ".join(f"`{c}`" for c in report.cited))
    else:
        out.append("No commit cites a rule or decision. Add a trailer such as `Follows: ADR-0003, DEC-0001`.")
    out.append("")
    if report.meko_context:
        out += ["## Context from Meko (`context_search`)", "", "```text", report.meko_context[:4000], "```", ""]
    return "\n".join(out)


def record_trace(mcp: Any, report: ReviewReport, markdown: str, datapack_id: str | None,
                 agent_id: str = "concord-review") -> str | None:
    """Store the review as a conversation turn with reasoning (shown as a decision trace)."""
    from concord.meko.mcp_client import find_value

    conv = mcp.call_tool("conversation_create", {
        "agent_id": agent_id, "datapack_id": datapack_id,
        "title": f"Concord review {report.base}...{report.head}",
        "session_id": f"concord-review-{report.base}-{report.head}",
    })
    cid = find_value(conv.data, ("conversation_id", "id"))
    if not cid:
        return None
    reasoning = "; ".join(
        f"{v.rule_id} at {v.path}:{v.line} ({v.severity})" for v in report.violations
    ) or "No executable check failed on the added lines."
    rules = ", ".join(e.id for e in report.relevant) or "none"
    mcp.call_tool("conversation_add_message", {
        "conversation_id": cid, "agent_id": agent_id, "datapack_id": datapack_id,
        "input": f"Review {report.base}...{report.head}: files {', '.join(report.files)}",
        "output": markdown[:8000],
        "reasoning": f"Verdict {report.verdict}. Applicable rules: {rules}. Findings: {reasoning}",
    })
    return str(cid)
