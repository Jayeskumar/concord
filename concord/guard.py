"""Run executable checks (from ADRs, lint configs and recorded decisions) over a repo.

Suppress one line with a trailing comment naming the rule, e.g.
``x = float(raw)  # concord: ignore ADR-0003``.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from concord.globs import match_any
from concord.model import Check
from concord.textutil import iter_repo_files, read_text

_IGNORE = re.compile(r"concord:\s*ignore\s+([A-Za-z0-9#,\s-]+)")


@dataclass
class Violation:
    check_id: str
    rule_id: str
    severity: str
    path: str
    line: int
    message: str
    excerpt: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def load_checks(path: Path) -> list[Check]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("checks", [])
    return [Check.from_dict(d) for d in data]


def _ignored(line: str, check: Check) -> bool:
    m = _IGNORE.search(line)
    if not m:
        return False
    ids = {x.strip() for x in re.split(r"[,\s]+", m.group(1)) if x.strip()}
    return check.rule_id in ids or check.id in ids


def _applies(path: str, check: Check) -> bool:
    return match_any(path, check.globs) and not match_any(path, check.exclude)


def run_checks(
    repo: Path,
    checks: Iterable[Check],
    files: Iterable[str] | None = None,
    added_lines: dict[str, set[int]] | None = None,
) -> list[Violation]:
    """Run checks. With ``added_lines``, line-level findings are limited to those lines."""
    repo = repo.resolve()
    all_files = list(files) if files is not None else list(iter_repo_files(repo))
    cache: dict[str, list[str] | None] = {}

    def lines_of(rel: str) -> list[str] | None:
        if rel not in cache:
            text = read_text(repo / rel)
            cache[rel] = None if text is None else text.splitlines()
        return cache[rel]

    out: list[Violation] = []
    for check in checks:
        targets = [f for f in all_files if _applies(f, check)]
        regex = re.compile(check.pattern) if check.pattern else None
        if check.type in ("forbid", "max-line"):
            for rel in targets:
                lines = lines_of(rel)
                if lines is None:
                    continue
                allowed = added_lines.get(rel) if added_lines is not None else None
                if added_lines is not None and not allowed:
                    continue
                for no, line in enumerate(lines, start=1):
                    if allowed is not None and no not in allowed:
                        continue
                    if check.type == "forbid":
                        hit = regex is not None and regex.search(line)
                    else:
                        hit = check.limit is not None and len(line) > check.limit and "noqa: E501" not in line
                    if hit and not _ignored(line, check):
                        out.append(Violation(
                            check.id, check.rule_id, check.severity, rel, no,
                            check.message or f"matches forbidden pattern {check.pattern}",
                            line.strip()[:160],
                        ))
        elif check.type == "require":
            for rel in targets:
                lines = lines_of(rel)
                if lines is not None and not any(regex.search(l) for l in lines):  # type: ignore[union-attr]
                    out.append(Violation(
                        check.id, check.rule_id, check.severity, rel, 0,
                        check.message or f"missing required pattern {check.pattern}",
                    ))
        elif check.type == "require-any":
            texts = [lines_of(rel) for rel in targets]
            if not any(l is not None and any(regex.search(x) for x in l) for l in texts):  # type: ignore[union-attr]
                out.append(Violation(
                    check.id, check.rule_id, check.severity, ", ".join(check.globs), 0,
                    check.message or f"no file matching {check.globs} contains {check.pattern}",
                ))
        else:
            raise ValueError(f"unknown check type {check.type!r} in {check.id}")
    out.sort(key=lambda v: (v.path, v.line, v.check_id))
    return out


def render_violations(violations: list[Violation]) -> str:
    if not violations:
        return "concord guard: no violations"
    lines = []
    for v in violations:
        where = f"{v.path}:{v.line}" if v.line else v.path
        lines.append(f"{where}: [{v.severity}] {v.rule_id}: {v.message}")
        if v.excerpt:
            lines.append(f"    {v.excerpt}")
    lines.append(f"concord guard: {len(violations)} violation(s)")
    return "\n".join(lines)
