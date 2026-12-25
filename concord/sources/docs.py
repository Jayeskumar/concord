"""Markdown docs -> knowledge-base documents, plus imperative bullets -> standard entries."""

from __future__ import annotations

import re
from pathlib import Path

from concord.globs import match_any
from concord.model import Entry, KnowledgeDoc, sha256_text
from concord.textutil import collapse, iter_repo_files, read_text, slug, strip_markdown

ROOT_DOCS = {
    "README.md",
    "CONTRIBUTING.md",
    "ARCHITECTURE.md",
    "STYLEGUIDE.md",
    "STYLE.md",
    "STANDARDS.md",
    "SECURITY.md",
}
DOC_GLOBS = ("docs/**/*.md", "doc/**/*.md")
# Agent bootstrap files are not knowledge: they point at Meko, and legacy ones drift.
RULES_FILE_NAMES = {"AGENTS.md", "CLAUDE.md", "GEMINI.md", "MEKO.md", "CONVENTIONS.md"}
STANDARD_SKIP = ("README.md",)
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_DIRECTIVE = re.compile(
    r"\b(must|must not|never|always|do not|don't|avoid|prefer|should|required|only|forbidden)\b", re.I
)
_STRONG = re.compile(r"\b(must|never|always|do not|don't|required|forbidden)\b", re.I)


def find_docs(repo: Path) -> list[str]:
    out = []
    for rel in iter_repo_files(repo):
        if Path(rel).name in RULES_FILE_NAMES:
            continue
        if rel in ROOT_DOCS or (rel.lower().endswith(".md") and match_any(rel, DOC_GLOBS)):
            out.append(rel)
    return out


def knowledge_name(rel: str) -> str:
    return "kb__" + rel.replace("/", "__")


def knowledge_doc(repo: Path, rel: str) -> KnowledgeDoc | None:
    text = read_text(repo / rel)
    if text is None:
        return None
    header = f"<!-- concord source: {rel} sha256: {sha256_text(text)[:16]} -->\n"
    return KnowledgeDoc(name=knowledge_name(rel), source=rel, content=header + text)


def extract_standards(rel: str, text: str) -> list[Entry]:
    """Imperative bullets ("must", "never", "prefer"...) become standard entries."""
    if Path(rel).name in STANDARD_SKIP:
        return []
    doc_title = ""
    heading = ""
    entries: list[Entry] = []
    seen: set[str] = set()
    in_fence = False
    sha = sha256_text(text)
    doc_slug = slug(Path(rel).stem, 18)
    for line in text.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        h = re.match(r"^(#{1,4})\s+(.*\S)\s*$", line)
        if h:
            if len(h.group(1)) == 1 and not doc_title:
                doc_title = strip_markdown(h.group(2)).strip()
            else:
                heading = strip_markdown(h.group(2)).strip()
            continue
        b = _BULLET.match(line)
        if not b or not _DIRECTIVE.search(b.group(1)):
            continue
        rule = collapse(strip_markdown(b.group(1)))
        if len(rule) < 12:
            continue
        key = rule.lower()
        if key in seen:
            continue
        seen.add(key)
        context = " > ".join(x for x in (doc_title, heading) if x)
        statement = f"{context}: {rule}" if context else rule
        rid = f"STD-{doc_slug}-{sha256_text(key)[:4]}"
        entries.append(Entry(
            id=rid, kind="standard", statement=statement, source=rel, source_sha256=sha,
            severity="major" if _STRONG.search(rule) else "minor",
        ))
    return entries
