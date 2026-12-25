"""Lint and formatter configs -> rule entries, checks, and canonical style facts.

Supported: pyproject.toml (project, ruff, black, mypy), .editorconfig,
.prettierrc / .prettierrc.json, .eslintrc.json, tsconfig.json (JSON with comments).
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from concord.model import Check, Entry, Fact, sha256_text
from concord.textutil import read_text


@dataclass
class LintResult:
    entries: list[Entry] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)


def strip_json_comments(text: str) -> str:
    """Remove // and /* */ comments and trailing commas outside strings."""
    out: list[str] = []
    i, n = 0, len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j == -1 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
        else:
            out.append(ch)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _load_json(path: Path) -> dict | None:
    text = read_text(path)
    if text is None:
        return None
    try:
        data = json.loads(strip_json_comments(text))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _min_python(spec: str) -> str | None:
    m = re.search(r">=\s*(3\.\d{1,2})", spec) or re.search(r"(3\.\d{1,2})", spec)
    return m.group(1) if m else None


def _pyproject(repo: Path, res: LintResult) -> None:
    path = repo / "pyproject.toml"
    text = read_text(path)
    if text is None:
        return
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return
    sha = sha256_text(text)
    src = "pyproject.toml"
    project = data.get("project", {})
    tool = data.get("tool", {})

    req = project.get("requires-python")
    if req:
        ver = _min_python(req)
        res.entries.append(Entry(
            id="LINT-python-version", kind="lint",
            statement=f"Python code must run on Python {req} (pyproject requires-python); do not use newer syntax or stdlib APIs.",
            source=src, source_sha256=sha, scope=["**/*.py"],
        ))
        if ver:
            res.facts.append(Fact("python_version", ver, f"{src} [project] requires-python"))

    ruff = tool.get("ruff", {})
    if ruff:
        ll = ruff.get("line-length")
        if ll:
            res.entries.append(Entry(
                id="LINT-ruff-line-length", kind="lint",
                statement=f"Python lines must be at most {ll} characters (ruff line-length).",
                source=src, source_sha256=sha, scope=["**/*.py"], severity="minor",
            ))
            res.checks.append(Check(
                id="LINT-ruff-line-length#1", rule_id="LINT-ruff-line-length", type="max-line",
                pattern=None, limit=int(ll), globs=["**/*.py"],
                message=f"Line longer than {ll} characters (ruff line-length).",
                source=src, severity="minor",
            ))
            res.facts.append(Fact("line_length", str(ll), f"{src} [tool.ruff] line-length"))
        lint = ruff.get("lint", {})
        select = lint.get("select") or ruff.get("select")
        if select:
            res.entries.append(Entry(
                id="LINT-ruff-select", kind="lint",
                statement=f"Ruff lint rule sets {', '.join(select)} are enforced; code must pass `ruff check` with no new ignores.",
                source=src, source_sha256=sha, scope=["**/*.py"], severity="minor",
            ))
        fmt = ruff.get("format", {})
        qs = fmt.get("quote-style")
        if qs:
            res.entries.append(Entry(
                id="LINT-ruff-quote-style", kind="lint",
                statement=f"Python strings use {qs} quotes (ruff format quote-style).",
                source=src, source_sha256=sha, scope=["**/*.py"], severity="minor",
            ))
            res.facts.append(Fact("quote_style", str(qs), f"{src} [tool.ruff.format] quote-style"))

    black = tool.get("black", {})
    if black.get("line-length"):
        ll = black["line-length"]
        res.entries.append(Entry(
            id="LINT-black-line-length", kind="lint",
            statement=f"Python is formatted with black at line length {ll}.",
            source=src, source_sha256=sha, scope=["**/*.py"], severity="minor",
        ))
        res.facts.append(Fact("line_length", str(ll), f"{src} [tool.black] line-length"))

    mypy = tool.get("mypy", {})
    if mypy.get("strict"):
        res.entries.append(Entry(
            id="LINT-mypy-strict", kind="lint",
            statement="Type hints are mandatory: mypy runs in strict mode, so every function needs annotations.",
            source=src, source_sha256=sha, scope=["**/*.py"],
        ))


def _editorconfig(repo: Path, res: LintResult) -> None:
    path = repo / ".editorconfig"
    text = read_text(path)
    if text is None:
        return
    sha = sha256_text(text)
    section: str | None = None
    props: dict[str, dict[str, str]] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            props.setdefault(section, {})
        elif "=" in line and section is not None:
            k, v = line.split("=", 1)
            props[section][k.strip().lower()] = v.strip().lower()
    for sect, p in props.items():
        parts = []
        if p.get("indent_style"):
            size = p.get("indent_size")
            parts.append(f"indent with {size + ' ' if size else ''}{p['indent_style']}s")
            if p["indent_style"] == "space" and size and size.isdigit():
                res.facts.append(Fact("indent_size", size, f".editorconfig [{sect}] indent_size"))
        if p.get("max_line_length") and p["max_line_length"].isdigit():
            parts.append(f"max line length {p['max_line_length']}")
            res.facts.append(Fact("line_length", p["max_line_length"], f".editorconfig [{sect}] max_line_length"))
        if p.get("end_of_line"):
            parts.append(f"{p['end_of_line'].upper()} line endings")
        if p.get("charset"):
            parts.append(f"{p['charset'].upper()} encoding")
        if p.get("insert_final_newline") == "true":
            parts.append("end with a newline")
        if p.get("trim_trailing_whitespace") == "true":
            parts.append("no trailing whitespace")
        if not parts:
            continue
        sid = re.sub(r"[^a-z0-9]+", "-", sect.lower()).strip("-") or "all"
        scope = [] if sect == "*" else [sect]
        res.entries.append(Entry(
            id=f"LINT-editorconfig-{sid}", kind="lint",
            statement=f"Files matching `{sect}`: " + "; ".join(parts) + " (.editorconfig).",
            source=".editorconfig", source_sha256=sha, scope=scope, severity="minor",
        ))


def _prettier(repo: Path, res: LintResult) -> None:
    for name in (".prettierrc", ".prettierrc.json"):
        path = repo / name
        if not path.is_file():
            continue
        data = _load_json(path)
        if not data:
            continue
        sha = sha256_text(read_text(path) or "")
        parts = []
        if "printWidth" in data:
            parts.append(f"print width {data['printWidth']}")
            res.facts.append(Fact("line_length", str(data["printWidth"]), f"{name} printWidth"))
        if "tabWidth" in data:
            parts.append(f"{data['tabWidth']}-space indentation")
            res.facts.append(Fact("indent_size", str(data["tabWidth"]), f"{name} tabWidth"))
        if "singleQuote" in data:
            q = "single" if data["singleQuote"] else "double"
            parts.append(f"{q} quotes")
            res.facts.append(Fact("quote_style", q, f"{name} singleQuote"))
        if "semi" in data:
            parts.append("semicolons" if data["semi"] else "no semicolons")
        if "trailingComma" in data:
            parts.append(f"trailing commas: {data['trailingComma']}")
        if parts:
            res.entries.append(Entry(
                id="LINT-prettier", kind="lint",
                statement="JavaScript/TypeScript is formatted by Prettier: " + ", ".join(parts) + ".",
                source=name, source_sha256=sha, scope=["**/*.js", "**/*.ts", "**/*.tsx", "**/*.jsx"],
                severity="minor",
            ))
        return


def _eslint(repo: Path, res: LintResult) -> None:
    path = repo / ".eslintrc.json"
    data = _load_json(path) if path.is_file() else None
    if not data:
        return
    rules = data.get("rules") or {}
    errors = []
    for name, setting in sorted(rules.items()):
        level = setting[0] if isinstance(setting, list) and setting else setting
        if level in ("error", 2):
            errors.append(name)
    if errors:
        res.entries.append(Entry(
            id="LINT-eslint-errors", kind="lint",
            statement="ESLint treats these rules as errors: " + ", ".join(errors) + ".",
            source=".eslintrc.json", source_sha256=sha256_text(read_text(path) or ""),
            scope=["**/*.js", "**/*.ts", "**/*.tsx", "**/*.jsx"],
        ))


def _tsconfig(repo: Path, res: LintResult) -> None:
    path = repo / "tsconfig.json"
    data = _load_json(path) if path.is_file() else None
    if not data:
        return
    opts = data.get("compilerOptions") or {}
    flags = [k for k in ("strict", "noImplicitAny", "strictNullChecks", "noUncheckedIndexedAccess") if opts.get(k) is True]
    if flags:
        res.entries.append(Entry(
            id="LINT-tsconfig-strict", kind="lint",
            statement="TypeScript compiles with " + ", ".join(flags) + "; do not weaken these or add `any` to silence errors.",
            source="tsconfig.json", source_sha256=sha256_text(read_text(path) or ""),
            scope=["**/*.ts", "**/*.tsx"],
        ))


def load_lint(repo: Path) -> LintResult:
    res = LintResult()
    for fn in (_pyproject, _editorconfig, _prettier, _eslint, _tsconfig):
        fn(repo, res)
    return res
