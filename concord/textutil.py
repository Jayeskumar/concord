"""Small text and filesystem helpers (standard library only)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    ".tox",
    "build",
    "dist",
    ".concord",
    ".idea",
    ".vscode",
}

_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_EMPH_RE = re.compile(r"(?<!\w)(\*\*|__|\*|_)(?=\S)(.+?)(?<=\S)\1(?!\w)")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_WORD_RE = re.compile(r"[a-z0-9_]+")
STOPWORDS = frozenset(
    """a an and are as at be but by can do does for from has have here i if in into is it its
    me my no not of on or our please so that the their them then there these this to too use
    using was we were what when where which while will with you your just also should would could
    instead again don dont""".split()
)


def read_text(path: Path) -> str | None:
    """Read UTF-8 text with LF newlines (CRLF checkouts hash and parse the same);
    returns None for binary or undecodable files."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:4096]:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def rel_posix(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def iter_repo_files(root: Path, skip_dirs: set[str] | None = None) -> Iterator[str]:
    """Yield repo-relative POSIX paths, sorted, skipping VCS/build/vendor folders."""
    skip = SKIP_DIRS if skip_dirs is None else skip_dirs
    root = root.resolve()
    stack = [root]
    found: list[str] = []
    while stack:
        current = stack.pop()
        try:
            children = list(current.iterdir())
        except OSError:
            continue
        for child in children:
            if child.is_dir():
                if child.name not in skip:
                    stack.append(child)
            elif child.is_file():
                found.append(child.relative_to(root).as_posix())
    yield from sorted(found)


def strip_markdown(text: str) -> str:
    """Drop links, emphasis, headings and quotes; inline `code` is kept verbatim."""
    text = _HTML_COMMENT_RE.sub("", text)
    parts = re.split(r"(`[^`\n]*`)", text)
    for i in range(0, len(parts), 2):  # even indexes are outside code spans
        chunk = _LINK_RE.sub(r"\1", parts[i])
        parts[i] = _EMPH_RE.sub(r"\2", chunk)
    text = "".join(parts)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*>\s?", "", text, flags=re.M)
    return text


def collapse(text: str) -> str:
    return " ".join(text.split())


def truncate_sentences(text: str, limit: int = 420) -> str:
    text = collapse(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("; "))
    if end > limit // 2:
        return cut[: end + 1].rstrip(";").rstrip()
    return cut.rstrip() + "..."


def tokens(text: str) -> list[str]:
    return [t for t in _WORD_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


def slug(text: str, limit: int = 24) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:limit].rstrip("-")) or "doc"


def remove_code_fences(text: str) -> str:
    return re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.M | re.S)
