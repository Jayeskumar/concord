"""Past PR review comments -> recurring-feedback ("gotcha") entries.

Input is the JSON GitHub returns for review comments, saved under
``.concord/reviews/*.json``, for example::

    gh api --paginate repos/OWNER/REPO/pulls/comments > .concord/reviews/pr-comments.json

Only feedback that recurs (``min_count`` or more similar comments) becomes an
entry. Reviewer logins, @mentions and URLs are dropped: the entry keeps the
lesson, the count and the paths, not who said it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from concord.model import Entry, sha256_text
from concord.textutil import collapse, read_text, strip_markdown, tokens

REVIEW_DIR = ".concord/reviews"
_TRIVIAL = re.compile(
    r"^(lgtm|looks good( to me)?|thanks?( you)?|thx|\+1|ship it|nice|done|fixed|ack|approved?)[.! ]*$", re.I
)
_MENTION = re.compile(r"(?<![\w@])@[A-Za-z0-9-]{1,39}\b")
_URL = re.compile(r"https?://\S+")
_SUGGESTION = re.compile(r"```.*?```", re.S)
_NIT = re.compile(r"^\s*(nit|nitpick|minor)\s*[:\-]\s*", re.I)


@dataclass
class Comment:
    body: str
    path: str
    nit: bool
    toks: frozenset[str]
    created_at: str = ""


@dataclass
class Cluster:
    members: list[Comment] = field(default_factory=list)

    @property
    def toks(self) -> frozenset[str]:
        return self.members[0].toks


def clean_body(body: str) -> tuple[str, bool]:
    body = _SUGGESTION.sub(" ", body or "")
    body = _URL.sub("", body)
    body = _MENTION.sub("", body)
    first = next((p for p in re.split(r"\n\s*\n", body) if p.strip()), "")
    first = collapse(strip_markdown(first))
    nit = bool(_NIT.match(first))
    first = _NIT.sub("", first).strip()
    return first, nit


def _similar(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter < 2:
        return 0.0
    return inter / min(len(a), len(b))


def load_comments(repo: Path) -> list[Comment]:
    folder = repo / REVIEW_DIR
    if not folder.is_dir():
        return []
    raw: list[dict] = []
    for path in sorted(folder.glob("*.json")):
        text = read_text(path)
        if not text:
            continue
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            data = data.get("comments") or data.get("items") or []
        if isinstance(data, list):
            raw.extend(d for d in data if isinstance(d, dict))
    comments: list[Comment] = []
    for item in raw:
        body, nit = clean_body(str(item.get("body", "")))
        if not body or _TRIVIAL.match(body):
            continue
        toks = frozenset(tokens(body))
        if len(toks) < 3:
            continue
        comments.append(Comment(
            body=body, path=str(item.get("path") or ""), nit=nit, toks=toks,
            created_at=str(item.get("created_at") or ""),
        ))
    comments.sort(key=lambda c: (c.created_at, c.body))
    return comments


def cluster_comments(comments: list[Comment], threshold: float = 0.5) -> list[Cluster]:
    clusters: list[Cluster] = []
    for c in comments:
        best, best_score = None, 0.0
        for cl in clusters:
            score = max(_similar(c.toks, m.toks) for m in cl.members)
            if score > best_score:
                best, best_score = cl, score
        if best is not None and best_score >= threshold:
            best.members.append(c)
        else:
            clusters.append(Cluster(members=[c]))
    return clusters


def _representative(cl: Cluster) -> Comment:
    """The first time the feedback was given: later repeats tend to say "again..." and less."""
    return cl.members[0]


def review_entries(repo: Path, min_count: int = 2) -> list[Entry]:
    comments = load_comments(repo)
    if not comments:
        return []
    source_files = sorted(p.relative_to(repo).as_posix() for p in (repo / REVIEW_DIR).glob("*.json"))
    source = ", ".join(source_files)
    sha = sha256_text("".join(c.body for c in comments))
    entries = []
    for cl in cluster_comments(comments):
        if len(cl.members) < min_count:
            continue
        rep = _representative(cl)
        key = " ".join(sorted(rep.toks))
        paths = sorted({m.path for m in cl.members if m.path})
        dirs = sorted({p.rsplit("/", 1)[0] + "/**" if "/" in p else p for p in paths})
        where = f" Seen on: {', '.join(paths[:4])}." if paths else ""
        statement = f"Recurring review feedback ({len(cl.members)} times): {rep.body.rstrip('.')}.{where}"
        entries.append(Entry(
            id=f"REV-{sha256_text(key)[:6]}", kind="review", statement=statement,
            source=source, source_sha256=sha, scope=dirs,
            severity="minor" if all(m.nit for m in cl.members) else "major",
        ))
    entries.sort(key=lambda e: e.id)
    return entries
