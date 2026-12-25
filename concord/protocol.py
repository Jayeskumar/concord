"""The one-line record format shared by compiled rules and agent-recorded decisions.

Every memory Concord writes, and every decision an agent records under the
AGENTS.md protocol, is one line that people can read and tools can parse::

    RULE ADR-0003 | Money is integer minor units ... | scope: `src/**` | source: docs/adr/0003-money.md
    DECISION DEC-0001 | The ledger is append-only ... | why: audit trail | check: forbid `\\.status\\s*=` in `src/**/*.py` | by: claude-code

Fields are separated by ``|``; a ``|`` inside backticks (a regex alternation,
say) does not split. The ``check:`` field is a tiny spec that turns a decision
into an executable guard (see :func:`parse_check_spec`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from concord.model import Check

HEADS = ("RULE", "DECISION")
_HEAD_RE = re.compile(r"^\s*(RULE|DECISION)\s+([A-Z][A-Z0-9]*(?:-[A-Za-z0-9]+)+)\s*\|\s*(.*)$", re.S)
_FIELD_RE = re.compile(r"^([a-z][a-z_-]{0,30})\s*:\s*(.*)$", re.S)
_CHECK_RE = re.compile(
    r"^(forbid|require-any|require)\s+`([^`]+)`\s+in\s+(.+?)(?:\s+except\s+(.+))?$", re.S
)
_MAXLINE_RE = re.compile(r"^max-line\s+(\d{1,4})\s+in\s+(.+?)(?:\s+except\s+(.+))?$", re.S)
CHECK_TYPES = ("forbid", "require", "require-any", "max-line")


@dataclass
class Record:
    head: str
    id: str
    statement: str
    fields: dict[str, str] = field(default_factory=dict)

    def get(self, key: str, default: str | None = None) -> str | None:
        return self.fields.get(key, default)

    @property
    def scope(self) -> list[str]:
        return parse_list(self.fields.get("scope", ""))


def split_fields(text: str) -> list[str]:
    """Split on ``|`` except inside backtick spans."""
    parts: list[str] = []
    buf: list[str] = []
    in_tick = False
    for ch in text:
        if ch == "`":
            in_tick = not in_tick
            buf.append(ch)
        elif ch == "|" and not in_tick:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf).strip())
    return [p for p in parts if p]


def _clean(value: str) -> str:
    """Make free text safe to embed: one line, and no bare ``|`` outside backticks."""
    value = " ".join(value.split())
    out: list[str] = []
    in_tick = False
    for ch in value:
        if ch == "`":
            in_tick = not in_tick
        if ch == "|" and not in_tick:
            ch = "/"
        out.append(ch)
    if in_tick:  # unbalanced backtick would swallow later separators
        out = [c if c != "`" else "'" for c in out]
    return "".join(out).strip()


def format_list(items: Iterable[str]) -> str:
    return ", ".join(f"`{i}`" for i in items)


def parse_list(value: str) -> list[str]:
    value = value.strip()
    if not value:
        return []
    ticked = re.findall(r"`([^`]+)`", value)
    if ticked:
        return [t.strip() for t in ticked if t.strip()]
    return [v.strip() for v in value.split(",") if v.strip()]


def format_record(head: str, rid: str, statement: str, fields: dict[str, object] | None = None) -> str:
    if head not in HEADS:
        raise ValueError(f"unknown record head {head!r}")
    parts = [f"{head} {rid}", _clean(statement)]
    for key, value in (fields or {}).items():
        if value is None or value == "" or value == []:
            continue
        if isinstance(value, (list, tuple)):
            rendered = format_list(value)
        else:
            rendered = _clean(str(value))
        parts.append(f"{key}: {rendered}")
    return " | ".join(parts)


def parse_record(text: str) -> Record | None:
    """Parse a RULE/DECISION line; returns None for free-form memories."""
    if not text:
        return None
    m = _HEAD_RE.match(text.strip())
    if not m:
        return None
    head, rid, rest = m.group(1), m.group(2), m.group(3)
    parts = split_fields(rest)
    if not parts:
        return None
    statement_parts = [parts[0]]
    fields: dict[str, str] = {}
    for part in parts[1:]:
        fm = _FIELD_RE.match(part)
        if fm:
            fields[fm.group(1)] = fm.group(2).strip()
        else:
            statement_parts.append(part)
    return Record(head=head, id=rid, statement=" | ".join(statement_parts), fields=fields)


def parse_check_spec(
    spec: str,
    rule_id: str,
    *,
    index: int = 1,
    source: str = "",
    message: str = "",
    severity: str = "major",
) -> Check:
    """Parse ``forbid `REGEX` in `GLOB`[, `GLOB`] [except `GLOB`]`` or ``max-line N in `GLOB```."""
    spec = spec.strip()
    m = _CHECK_RE.match(spec)
    if m:
        ctype, pattern, globs, excl = m.groups()
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"{rule_id}: invalid regex {pattern!r}: {exc}") from exc
        return Check(
            id=f"{rule_id}#{index}",
            rule_id=rule_id,
            type=ctype,
            pattern=pattern,
            globs=parse_list(globs),
            exclude=parse_list(excl or ""),
            message=message,
            source=source,
            severity=severity,
        )
    m = _MAXLINE_RE.match(spec)
    if m:
        limit, globs, excl = m.groups()
        return Check(
            id=f"{rule_id}#{index}",
            rule_id=rule_id,
            type="max-line",
            pattern=None,
            limit=int(limit),
            globs=parse_list(globs),
            exclude=parse_list(excl or ""),
            message=message,
            source=source,
            severity=severity,
        )
    raise ValueError(f"{rule_id}: cannot parse check spec {spec!r}")


def checks_from_record(record: Record, source: str = "meko") -> list[Check]:
    spec = record.get("check")
    if not spec:
        return []
    message = f"{record.id}: {record.statement}"
    return [parse_check_spec(spec, record.id, source=source, message=message)]
