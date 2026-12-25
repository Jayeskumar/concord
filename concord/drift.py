"""Rules-file drift: where per-agent rules files disagree with the canonical sources.

Teams that use several coding agents accumulate CLAUDE.md, AGENTS.md,
.cursorrules, copilot-instructions.md... and they drift. This module compares
what those files claim against the canonical sources Concord compiles
(lint configs and accepted ADRs, including their executable checks):

* style facts: line length, indent size, quote style, minimum Python version;
* code the rules file recommends (inline `code`) that an accepted ADR forbids;
* references to ADRs that are superseded or deprecated;
* two rules files contradicting each other on the same fact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from concord.globs import match
from concord.model import Check, Fact
from concord.sources.adr import Adr
from concord.textutil import iter_repo_files, read_text

RULES_FILE_GLOBS = (
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    "CONVENTIONS.md",
    ".cursorrules",
    ".windsurfrules",
    ".clinerules",
    ".github/copilot-instructions.md",
    ".cursor/rules/*.mdc",
    ".cursor/rules/*.md",
)
FACT_PATTERNS: dict[str, tuple[str, ...]] = {
    "line_length": (
        r"line[- ]length\D{0,15}?(\d{2,3})\b",
        r"\blines?\b\D{0,20}?(\d{2,3})\s*(?:-\s*)?(?:chars?|characters|columns|cols)\b",
    ),
    "indent_size": (
        r"\b(\d)[- ]space(?:s)?\s+indent",
        r"indent(?:ation)?\D{0,15}?(\d)\s*spaces?",
    ),
    "quote_style": (r"\b(single|double)[- ]quot",),
    "python_version": (r"\bpython\s*(?:version\s*)?(?:>=\s*)?(3\.\d{1,2})\b",),
}
_ADR_REF = re.compile(r"\bADR[-\s]?0*(\d{1,4})\b", re.I)
_INLINE_CODE = re.compile(r"`([^`\n]+)`")


@dataclass
class Conflict:
    kind: str  # fact | forbidden-code | superseded-ref | cross-file
    file: str
    line: int
    claim: str
    canonical: str
    canonical_source: str
    rule_id: str = ""

    def describe(self) -> str:
        if self.kind == "fact":
            return f"says {self.claim}, but {self.canonical_source} says {self.canonical}"
        if self.kind == "forbidden-code":
            return f"recommends `{self.claim}`, which {self.rule_id} forbids ({self.canonical})"
        if self.kind == "superseded-ref":
            return f"follows {self.claim}, which is {self.canonical}"
        return f"says {self.claim}, but {self.canonical_source} says {self.canonical}"


def find_rules_files(repo: Path) -> list[str]:
    out = []
    for rel in iter_repo_files(repo, skip_dirs={".git", "node_modules", ".venv", "venv"}):
        if any(match(rel, g) if "/" in g else rel == g for g in RULES_FILE_GLOBS):
            out.append(rel)
    return out


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def _fact_conflicts(topic: str, claimed: str, canon: list[Fact]) -> Fact | None:
    if not canon:
        return None
    values = {f.value.lower() for f in canon}
    if topic == "python_version":
        minimum = max(_version_tuple(v) for v in values)
        if _version_tuple(claimed) < minimum:
            return max(canon, key=lambda f: _version_tuple(f.value))
        return None
    if claimed.lower() in values:
        return None
    return canon[0]


def claims_in_line(line: str) -> list[tuple[str, str]]:
    found = []
    low = line.lower()
    for topic, patterns in FACT_PATTERNS.items():
        for pat in patterns:
            m = re.search(pat, low)
            if m:
                found.append((topic, m.group(1)))
                break
    return found


def detect_drift(repo: Path, facts: list[Fact], adrs: list[Adr], checks: list[Check]) -> list[Conflict]:
    by_topic: dict[str, list[Fact]] = {}
    for f in facts:
        by_topic.setdefault(f.topic, []).append(f)
    adr_by_num = {a.number: a for a in adrs}
    forbid_checks = [c for c in checks if c.type == "forbid" and c.pattern and c.rule_id.startswith("ADR-")]
    conflicts: list[Conflict] = []
    seen_claims: dict[str, tuple[str, str, int]] = {}  # topic -> (value, file, line)

    for rel in find_rules_files(repo):
        text = read_text(repo / rel) or ""
        for lineno, line in enumerate(text.splitlines(), start=1):
            for topic, value in claims_in_line(line):
                bad = _fact_conflicts(topic, value, by_topic.get(topic, []))
                label = topic.replace("_", " ")
                if bad is not None:
                    conflicts.append(Conflict(
                        kind="fact", file=rel, line=lineno, claim=f"{label} {value}",
                        canonical=f"{label} {bad.value}", canonical_source=bad.source,
                    ))
                elif topic not in by_topic:
                    prev = seen_claims.get(topic)
                    if prev and prev[0] != value and prev[1] != rel:
                        conflicts.append(Conflict(
                            kind="cross-file", file=rel, line=lineno, claim=f"{label} {value}",
                            canonical=f"{label} {prev[0]}", canonical_source=f"{prev[1]}:{prev[2]}",
                        ))
                    seen_claims.setdefault(topic, (value, rel, lineno))
            for code in _INLINE_CODE.findall(line):
                for chk in forbid_checks:
                    if re.search(chk.pattern or "", code):
                        conflicts.append(Conflict(
                            kind="forbidden-code", file=rel, line=lineno, claim=code,
                            canonical=chk.message or f"pattern {chk.pattern}",
                            canonical_source=chk.source, rule_id=chk.rule_id,
                        ))
            for m in _ADR_REF.finditer(line):
                adr = adr_by_num.get(int(m.group(1)))
                if adr and adr.status in ("superseded", "deprecated", "rejected"):
                    status = adr.status + (f" by {adr.superseded_by}" if adr.superseded_by else "")
                    conflicts.append(Conflict(
                        kind="superseded-ref", file=rel, line=lineno, claim=adr.id,
                        canonical=status, canonical_source=adr.path, rule_id=adr.id,
                    ))
    return conflicts


def render_drift(conflicts: list[Conflict], rules_files: list[str]) -> str:
    lines = ["# Rules-file drift report", ""]
    if not rules_files:
        lines.append("No agent rules files found.")
        return "\n".join(lines) + "\n"
    lines.append("Rules files scanned: " + ", ".join(f"`{f}`" for f in rules_files))
    lines.append("")
    if not conflicts:
        lines.append("No conflicts with the canonical sources.")
        return "\n".join(lines) + "\n"
    lines.append(f"**{len(conflicts)} conflict(s)** between agent rules files and the canonical sources:")
    lines.append("")
    lines.append("| Where | Problem | Canonical source |")
    lines.append("|---|---|---|")
    for c in conflicts:
        problem = c.describe().replace("|", "\\|")
        lines.append(f"| `{c.file}:{c.line}` | {problem} | `{c.canonical_source}` |")
    lines.append("")
    lines.append(
        "Fix: delete the stale rule from the rules file. The datapack is the single source; "
        "rules files should only point agents at Meko (see AGENTS.md)."
    )
    return "\n".join(lines) + "\n"
