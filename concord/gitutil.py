"""Thin wrappers around the git CLI."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class GitError(RuntimeError):
    pass


def git(repo: Path, *args: str, check: bool = True) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "-c", "core.quotepath=off", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GitError(f"git {' '.join(args)}: {exc}") from exc
    if check and out.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {out.stderr.strip()[:400]}")
    return out.stdout


def changed_files(repo: Path, base: str, head: str = "HEAD") -> list[str]:
    out = git(repo, "diff", "--name-only", "--diff-filter=ACMR", f"{base}...{head}")
    return sorted(l.strip() for l in out.splitlines() if l.strip())


def added_lines(repo: Path, base: str, head: str = "HEAD") -> dict[str, set[int]]:
    out = git(repo, "diff", "-U0", "--no-color", "--diff-filter=ACMR", f"{base}...{head}")
    result: dict[str, set[int]] = {}
    current: str | None = None
    for line in out.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            current = path[2:] if path.startswith("b/") else (None if path == "/dev/null" else path)
            if current:
                result.setdefault(current, set())
        elif line.startswith("@@") and current:
            m = _HUNK.match(line)
            if m:
                start = int(m.group(1))
                count = int(m.group(2)) if m.group(2) is not None else 1
                result[current].update(range(start, start + count))
    return result


def diff_text(repo: Path, base: str, head: str = "HEAD") -> str:
    return git(repo, "diff", "--no-color", f"{base}...{head}")


@dataclass
class Commit:
    sha: str
    subject: str
    body: str


def commits(repo: Path, rev_range: str) -> list[Commit]:
    out = git(repo, "log", "--reverse", "--format=%H%x1f%s%x1f%b%x1e", rev_range)
    result = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec.strip():
            continue
        parts = rec.split("\x1f")
        if len(parts) >= 3:
            result.append(Commit(parts[0].strip(), parts[1], parts[2]))
    return result
