"""Architecture Decision Records (Nygard and MADR styles) -> entries and executable checks.

An ADR may carry one or more machine checks in a fenced block::

    ```concord-check
    forbid: \\bfloat\\(
    in: src/**/*.py
    message: Amounts are Money (integer minor units), never float.
    ```

Accepted ADRs become active rules; superseded ones become "do not follow"
entries so an agent that finds the old ADR also learns it is dead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from concord.model import Check, Entry, sha256_text
from concord.protocol import parse_list
from concord.textutil import collapse, read_text, remove_code_fences, strip_markdown, truncate_sentences

ADR_DIRS = (
    "docs/adr",
    "docs/adrs",
    "docs/decisions",
    "docs/architecture/decisions",
    "doc/adr",
    "adr",
    "architecture/decisions",
)
STATUSES = ("proposed", "accepted", "deprecated", "superseded", "rejected")
_FILE_NUM = re.compile(r"^(?:adr[-_]?)?(\d{1,4})[-_ ]", re.I)
_TITLE_NUM = re.compile(r"^(?:ADR[-\s]?)?(\d{1,4})\s*[.:)\-]\s*(.*)$", re.I)
_SUPERSEDED = re.compile(r"superseded\s+by\s+\[?\s*(?:ADR[-\s]?)?0*(\d{1,4})", re.I)
_STATUS_LINE = re.compile(r"^\s*[-*]?\s*\**status\**\s*:\s*(.+)$", re.I | re.M)
_SCOPE_LINE = re.compile(r"^\s*[-*]?\s*\**scope\**\s*:\s*(.+)$", re.I | re.M)
_FENCE = re.compile(r"^```concord-check[ \t]*\r?\n(.*?)^```[ \t]*$", re.M | re.S)
_CHECK_KEYS = ("forbid", "require-any", "require", "max-line")


@dataclass
class Adr:
    id: str
    number: int
    title: str
    status: str
    path: str
    sha256: str
    decision: str = ""
    superseded_by: str | None = None
    scope: list[str] = field(default_factory=list)
    severity: str = "major"
    checks: list[Check] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.status == "accepted"


def find_adr_files(repo: Path) -> list[Path]:
    files: list[Path] = []
    for d in ADR_DIRS:
        folder = repo / d
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.md")):
            if _FILE_NUM.match(p.name) and "template" not in p.name.lower():
                files.append(p)
    return files


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    meta: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip("\"'")
    rest = text[end + 4 :]
    return meta, rest.lstrip("\r\n")


def _sections(body: str) -> tuple[str, dict[str, str]]:
    title = ""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    in_fence = False
    for line in body.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if not in_fence and line.startswith("## "):
            current = line[3:].strip().lower().rstrip(":")
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    return title, {k: "\n".join(v).strip() for k, v in sections.items()}


def _normalize_status(raw: str) -> str:
    low = raw.lower()
    if "supersed" in low:
        return "superseded"
    for s in STATUSES:
        if s in low:
            return s
    return low.split()[0] if low.split() else "unknown"


def _parse_check_block(block: str, rule_id: str, index: int, source: str, severity: str) -> Check:
    values: dict[str, str] = {}
    for line in block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise ValueError(f"{source}: bad concord-check line {line!r}")
        values[key.strip().lower()] = value.strip()
    ctype = next((k for k in _CHECK_KEYS if k in values), None)
    if ctype is None:
        raise ValueError(f"{source}: concord-check block needs one of {', '.join(_CHECK_KEYS)}")
    globs = parse_list(values.get("in", "**/*"))
    exclude = parse_list(values.get("except", ""))
    message = values.get("message", "")
    sev = values.get("severity", severity)
    if ctype == "max-line":
        return Check(
            id=f"{rule_id}#{index}", rule_id=rule_id, type="max-line", pattern=None,
            limit=int(values["max-line"]), globs=globs, exclude=exclude,
            message=message, source=source, severity=sev,
        )
    pattern = values[ctype]
    if len(pattern) >= 2 and pattern[0] == pattern[-1] == "`":
        pattern = pattern[1:-1]
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"{source}: invalid regex {pattern!r}: {exc}") from exc
    return Check(
        id=f"{rule_id}#{index}", rule_id=rule_id, type=ctype, pattern=pattern,
        globs=globs, exclude=exclude, message=message, source=source, severity=sev,
    )


def parse_adr(path: Path, repo: Path) -> Adr:
    text = read_text(path) or ""
    rel = path.resolve().relative_to(repo.resolve()).as_posix()
    meta, body = _front_matter(text)
    title, sections = _sections(body)

    number = None
    fm = _FILE_NUM.match(path.name)
    if fm:
        number = int(fm.group(1))
    tm = _TITLE_NUM.match(title)
    if tm:
        if number is None:
            number = int(tm.group(1))
        title = tm.group(2).strip() or title
    if number is None:
        number = 0
    adr_id = f"ADR-{number:04d}"

    raw_status = meta.get("status") or sections.get("status", "")
    if not raw_status:
        sm = _STATUS_LINE.search(body)
        raw_status = sm.group(1) if sm else ""
    status_text = collapse(strip_markdown(raw_status))
    status = _normalize_status(status_text) if status_text else "unknown"
    sup = _SUPERSEDED.search(status_text) or _SUPERSEDED.search(body)
    superseded_by = f"ADR-{int(sup.group(1)):04d}" if sup and status == "superseded" else None

    scope_raw = meta.get("scope", "")
    if not scope_raw:
        sc = _SCOPE_LINE.search(body)
        scope_raw = sc.group(1) if sc else ""
    scope = parse_list(scope_raw)

    decision_raw = (
        sections.get("decision")
        or sections.get("decision outcome")
        or sections.get("decision outcome and rationale")
        or ""
    )
    decision_raw = remove_code_fences(decision_raw)
    decision_raw = _SCOPE_LINE.sub("", decision_raw)
    lines = []
    for line in decision_raw.splitlines():
        line = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line)
        if line.strip():
            lines.append(line.strip())
    decision = truncate_sentences(strip_markdown(" ".join(lines)))
    severity = meta.get("severity", "major")

    adr = Adr(
        id=adr_id, number=number, title=title, status=status, path=rel,
        sha256=sha256_text(text), decision=decision, superseded_by=superseded_by,
        scope=scope, severity=severity,
    )
    if adr.active:
        for i, block in enumerate(_FENCE.findall(text), start=1):
            adr.checks.append(_parse_check_block(block, adr_id, i, rel, severity))
    return adr


def adr_entries(adrs: list[Adr]) -> list[Entry]:
    entries: list[Entry] = []
    for adr in adrs:
        if adr.active:
            statement = f"{adr.title}. {adr.decision}" if adr.decision else adr.title
            entries.append(Entry(
                id=adr.id, kind="adr", statement=statement, source=adr.path,
                source_sha256=adr.sha256, scope=adr.scope, severity=adr.severity,
            ))
        elif adr.status in ("superseded", "deprecated", "rejected"):
            replaced = f" It was replaced by {adr.superseded_by}." if adr.superseded_by else ""
            entries.append(Entry(
                id=adr.id, kind="adr",
                statement=f"Do not follow {adr.id} ({adr.title}); its status is {adr.status}.{replaced}",
                source=adr.path, source_sha256=adr.sha256, scope=adr.scope,
                severity="minor", status=adr.status,
            ))
        else:
            entries.append(Entry(
                id=adr.id, kind="adr",
                statement=f"{adr.title} is {adr.status}, not yet binding. {adr.decision}".strip(),
                source=adr.path, source_sha256=adr.sha256, scope=adr.scope,
                severity="minor", status=adr.status,
            ))
    return entries


def load_adrs(repo: Path) -> list[Adr]:
    return [parse_adr(p, repo) for p in find_adr_files(repo)]
