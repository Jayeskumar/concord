"""Create fresh demo workspaces, and draft ADRs from recorded decisions."""

from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path

from concord.gitutil import git
from concord.protocol import Record

TEMPLATE = Path(__file__).resolve().parent.parent / "demo-repo"
MEKO_BLOCK = re.compile(r"<!-- meko:start -->.*?<!-- meko:end -->\n?", re.S)
MEKO_ONLY_FILES = (".mcp.json", ".codex", "MEKO.md")


def demo_init(
    dest: Path,
    template: Path = TEMPLATE,
    baseline: bool = False,
    git_name: str | None = None,
    git_email: str | None = None,
) -> list[str]:
    """Copy the demo repo to ``dest`` and make it a git repo on branch ``main``.

    ``baseline=True`` builds the "before Meko" workspace: no MCP configs, no
    MEKO.md, and the Meko protocol section removed from AGENTS.md/CLAUDE.md.
    """
    if not template.is_dir():
        raise FileNotFoundError(f"demo template not found: {template}")
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"destination is not empty: {dest}")
    shutil.copytree(template, dest, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", ".concord-push.json", "build"))
    notes = []
    if baseline:
        for name in MEKO_ONLY_FILES:
            p = dest / name
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
        for name in ("AGENTS.md", "CLAUDE.md"):
            p = dest / name
            if p.is_file():
                text = MEKO_BLOCK.sub("", p.read_text(encoding="utf-8"))
                with open(p, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
        notes.append("baseline workspace: Meko configs and protocol removed")
    git(dest, "init", "-q")
    git(dest, "symbolic-ref", "HEAD", "refs/heads/main")
    git(dest, "config", "core.autocrlf", "false")
    if git_name and git_email:
        git(dest, "config", "user.name", git_name)
        git(dest, "config", "user.email", git_email)
        git(dest, "add", "-A")
        git(dest, "commit", "-q", "-m", "Initial ledgerlite demo state")
        notes.append("committed initial state on main")
    else:
        notes.append("git initialised; set user.name/user.email in this repo, then commit the initial state")
    return notes


def next_adr_number(repo: Path) -> int:
    nums = [int(m.group(1)) for p in (repo / "docs" / "adr").glob("*.md")
            if (m := re.match(r"^(\d{1,4})-", p.name))]
    return max(nums, default=0) + 1


def draft_adr(record: Record, number: int, today: date | None = None) -> tuple[str, str]:
    """Render a Nygard-style ADR from a DECISION record; returns (filename, markdown)."""
    today = today or date.today()
    title = record.statement.split(";")[0].split(". ")[0].strip().rstrip(".")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50].rstrip("-")
    scope = ", ".join(f"`{s}`" for s in record.scope)
    lines = [
        f"# ADR-{number:04d}: {title}",
        "",
        "## Status",
        "",
        f"Accepted ({today.isoformat()}). Recorded first in Meko as {record.id}"
        + (f" by {record.get('by')}" if record.get("by") else "") + ".",
        "",
        "## Context",
        "",
        record.get("why") or "See the Meko conversation where this decision was made.",
        "",
        "## Decision",
        "",
        record.statement,
        "",
    ]
    if scope:
        lines += [f"Scope: {scope}", ""]
    if record.get("check"):
        from concord.protocol import parse_check_spec

        chk = parse_check_spec(record.get("check") or "", f"ADR-{number:04d}")
        key = chk.type
        value = str(chk.limit) if chk.type == "max-line" else chk.pattern
        lines += [
            "```concord-check",
            f"{key}: {value}",
            f"in: {', '.join(chk.globs)}",
            *( [f"except: {', '.join(chk.exclude)}"] if chk.exclude else [] ),
            f"message: {record.id} / ADR-{number:04d}: {title}",
            "```",
            "",
        ]
    lines += ["## Consequences", "", "Agents follow this through the shared Meko datapack; `concord guard` enforces the check.", ""]
    return f"{number:04d}-{slug}.md", "\n".join(lines)
