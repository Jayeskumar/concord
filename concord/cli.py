"""Command line: ``python -m concord <command>`` (or ``concord`` once installed)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from concord import __version__
from concord.compile import compile_repo, diff_manifests, load_entries, write_build
from concord.drift import render_drift
from concord.guard import load_checks, render_violations, run_checks
from concord.meko import API_URL, MCP_URL, TOKEN_ENV, token_from_env
from concord.model import Check
from concord.protocol import format_record, parse_check_spec, parse_record

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE = 0, 1, 2


def _out(text: str, path: str | None) -> None:
    if path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text if text.endswith("\n") else text + "\n")
        print(f"wrote {p}")
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def _checks_for(repo: Path, explicit: list[str] | None) -> list[Check]:
    if explicit:
        out: list[Check] = []
        for f in explicit:
            out.extend(load_checks(Path(f)))
        return out
    built = repo / ".concord" / "build" / "checks.json"
    if built.is_file():
        return load_checks(built)
    return compile_repo(repo).checks


def _token(args: argparse.Namespace) -> str:
    tok = token_from_env(args.token_env)
    if not tok:
        raise SystemExit(f"error: set {args.token_env} to your Meko API key (Settings > API Keys)")
    return tok


def _mcp(args: argparse.Namespace):
    from concord.meko.mcp_client import MCPClient

    client = MCPClient(_token(args), url=args.mcp_url)
    client.initialize()
    return client


# -- commands ---------------------------------------------------------------
def cmd_compile(args: argparse.Namespace) -> int:
    repo = Path(args.repo)
    out = Path(args.out) if args.out else repo / ".concord" / "build"
    result = compile_repo(repo, review_min_count=args.review_min_count)
    write_build(result, out)
    m = result.manifest()["counts"]
    print(f"compiled {result.repo_name}: {m['memories']} memories {m['by_kind']}, "
          f"{m['knowledge_docs']} knowledge docs, {m['checks']} checks, {m['drift_conflicts']} drift conflict(s)")
    print(f"bundle: {out.resolve()}")
    for w in result.warnings:
        print(f"warning: {w}", file=sys.stderr)
    return EXIT_OK


def cmd_drift(args: argparse.Namespace) -> int:
    result = compile_repo(Path(args.repo))
    _out(render_drift(result.conflicts, result.rules_files), args.output)
    return EXIT_FINDINGS if (result.conflicts and args.strict) else EXIT_OK


def cmd_guard(args: argparse.Namespace) -> int:
    repo = Path(args.repo)
    checks = _checks_for(repo, args.checks)
    files = added = None
    if args.base:
        from concord.gitutil import added_lines, changed_files

        files = changed_files(repo, args.base, args.head)
        added = added_lines(repo, args.base, args.head)
    violations = run_checks(repo, checks, files=files, added_lines=added)
    if args.json:
        print(json.dumps([v.to_dict() for v in violations], indent=2))
    else:
        print(render_violations(violations))
    return EXIT_FINDINGS if violations else EXIT_OK


def cmd_diff(args: argparse.Namespace) -> int:
    old = json.loads(Path(args.old).read_text(encoding="utf-8"))
    new = json.loads(Path(args.new).read_text(encoding="utf-8"))
    d = diff_manifests(old, new)
    for k, v in d.items():
        print(f"{k}: {', '.join(v) if v else '-'}")
    return EXIT_FINDINGS if any(d.values()) else EXIT_OK


def cmd_push(args: argparse.Namespace) -> int:
    from concord.meko.push import execute_push, plan_push

    build = Path(args.build)
    if not (build / "memories.jsonl").is_file():
        print(f"error: {build} has no memories.jsonl; run `concord compile` first", file=sys.stderr)
        return EXIT_USAGE
    datapack_id = args.datapack_id
    rest = None
    if args.apply:
        from concord.meko.rest import MekoREST

        rest = MekoREST(_token(args), base_url=args.api_url)
        if args.create_datapack:
            created = rest.create_datapack(args.create_datapack, "Project standards compiled by Concord")
            datapack_id = created.get("datapack_id") or created.get("id")
            print(f"created datapack {args.create_datapack}: {datapack_id}")
    if not datapack_id:
        if args.apply or not args.create_datapack:
            print("error: --datapack-id (or --create-datapack with --apply) is required", file=sys.stderr)
            return EXIT_USAGE
        datapack_id = f"<new datapack {args.create_datapack}>"
    plan = plan_push(build, datapack_id, with_artifacts=not args.no_artifacts)
    print(plan.summary())
    if not args.apply:
        for e in plan.add:
            print(f"  + memory_add {e.id}: {e.text[:110]}")
        for e, mid in plan.update:
            print(f"  ~ memory_update {e.id} ({mid})")
        for rid, mid in plan.delete:
            print(f"  - {'memory_delete_by_id' if args.prune else 'stale (use --prune)'} {rid} ({mid})")
        for d in plan.docs:
            print(f"  + knowledge {d.name} ({d.size} bytes)")
        for a in plan.artifacts:
            print(f"  + artifact {a.name}")
        print("dry run: nothing was sent. Re-run with --apply to write to Meko.")
        return EXIT_OK
    mcp = _mcp(args)
    try:
        stats = execute_push(plan, build, mcp, rest, agent_id=args.agent_id, prune=args.prune)
    finally:
        mcp.close()
    print(json.dumps(stats))
    if stats["missing_ids"]:
        print("note: Meko did not return memory ids for some adds; later edits will add new memories "
              "instead of updating. Check the result shape and docs/MEKO_FACTS.md.", file=sys.stderr)
    return EXIT_OK


def cmd_pull(args: argparse.Namespace) -> int:
    from concord.meko.pull import decision_checks, pull_memories, records_from_memories

    mcp = _mcp(args)
    try:
        memories = pull_memories(mcp, args.datapack_id, agent_id=args.agent_id,
                                 promoted=True if args.promoted else None)
    finally:
        mcp.close()
    records = records_from_memories(memories)
    checks, errors = decision_checks(records)
    _out(json.dumps({"memories": memories}, indent=2, ensure_ascii=False), args.output)
    if args.checks_out:
        _out(json.dumps({"checks": [c.to_dict() for c in checks]}, indent=2), args.checks_out)
    decisions = [r for r in records if r.head == "DECISION"]
    print(f"pulled {len(memories)} memories; {len(records)} Concord records; "
          f"{len(decisions)} decisions; {len(checks)} executable checks", file=sys.stderr)
    for e in errors:
        print(f"warning: {e}", file=sys.stderr)
    return EXIT_OK


def cmd_search(args: argparse.Namespace) -> int:
    mcp = _mcp(args)
    try:
        res = mcp.call_tool("context_search", {
            "query": args.query, "datapack_id": args.datapack_id, "agent_id": args.agent_id,
            "limit": args.limit, "force_source": args.source,
        })
    finally:
        mcp.close()
    print(json.dumps(res.data, indent=2) if res.data is not None else res.text)
    return EXIT_OK


def cmd_tools(args: argparse.Namespace) -> int:
    mcp = _mcp(args)
    try:
        tools = mcp.list_tools()
        print(f"server: {mcp.server_info.get('name', '?')} {mcp.server_info.get('version', '')} "
              f"(protocol {mcp.protocol_version})")
        for t in sorted(tools, key=lambda t: t.get("name", "")):
            print(f"- {t.get('name')}: {(t.get('description') or '').splitlines()[0][:100] if t.get('description') else ''}")
    finally:
        mcp.close()
    return EXIT_OK


def cmd_review(args: argparse.Namespace) -> int:
    from concord.review import record_trace, render_review, run_review

    repo = Path(args.repo)
    build = Path(args.build) if args.build else repo / ".concord" / "build"
    if (build / "memories.jsonl").is_file():
        entries = load_entries(build)
        checks = load_checks(build / "checks.json") if (build / "checks.json").is_file() else []
    else:
        result = compile_repo(repo)
        entries, checks = result.entries, result.checks
    if args.checks:
        checks = checks + _checks_for(repo, args.checks)
    mcp = _mcp(args) if (args.meko or args.trace) else None
    try:
        report = run_review(repo, entries, checks, args.base, args.head,
                            mcp=mcp if args.meko else None, datapack_id=args.datapack_id)
        md = render_review(report)
        if args.trace and mcp is not None:
            cid = record_trace(mcp, report, md, args.datapack_id)
            md += f"\nDecision trace stored in Meko conversation `{cid}`.\n" if cid else ""
    finally:
        if mcp is not None:
            mcp.close()
    _out(md, args.output)
    return EXIT_FINDINGS if report.blocking else EXIT_OK


def cmd_score(args: argparse.Namespace) -> int:
    from concord.score import score_workspace

    repo = Path(args.workspace)
    checks = _checks_for(repo, args.checks)
    hidden = load_checks(Path(args.hidden)) if args.hidden else []
    score = score_workspace(repo, checks, hidden, args.base, args.head, with_tests=not args.no_tests)
    record = {
        "task": args.task, "agent": args.agent, "condition": args.condition,
        "repeated_prompts": args.repeated_prompts, "notes": args.notes, "score": score,
    }
    _out(json.dumps(record, indent=2), args.output)
    return EXIT_OK


def cmd_report(args: argparse.Namespace) -> int:
    from concord.score import load_runs, render_report

    paths = []
    for p in args.runs:
        pp = Path(p)
        paths.extend(sorted(pp.glob("*.json")) if pp.is_dir() else [pp])
    _out(render_report(load_runs(paths)), args.output)
    return EXIT_OK


def cmd_demo_init(args: argparse.Namespace) -> int:
    from concord.scaffold import TEMPLATE, demo_init

    notes = demo_init(Path(args.dest), template=Path(args.template) if args.template else TEMPLATE,
                      baseline=args.baseline, git_name=args.git_name, git_email=args.git_email)
    for n in notes:
        print(n)
    print(f"workspace: {Path(args.dest).resolve()}")
    return EXIT_OK


def cmd_decision(args: argparse.Namespace) -> int:
    fields: dict[str, object] = {}
    if args.why:
        fields["why"] = args.why
    if args.scope:
        fields["scope"] = args.scope
    if args.check:
        parse_check_spec(args.check, args.id)  # validate before printing
        fields["check"] = args.check
    if args.supersedes:
        fields["supersedes"] = args.supersedes
    fields["by"] = args.by
    line = format_record("DECISION", args.id, args.statement, fields)
    assert parse_record(line) is not None
    print(line)
    return EXIT_OK


def cmd_adr_draft(args: argparse.Namespace) -> int:
    from concord.meko.pull import records_from_memories
    from concord.scaffold import draft_adr, next_adr_number

    data = json.loads(Path(args.memories).read_text(encoding="utf-8"))
    records = records_from_memories(data.get("memories", data) if isinstance(data, dict) else data)
    rec = next((r for r in records if r.id == args.id and r.head == "DECISION"), None)
    if rec is None:
        print(f"error: no DECISION {args.id} in {args.memories}", file=sys.stderr)
        return EXIT_USAGE
    repo = Path(args.repo)
    name, text = draft_adr(rec, next_adr_number(repo))
    _out(text, args.output or str(repo / "docs" / "adr" / name))
    return EXIT_OK


# -- parser -------------------------------------------------------------------
def _meko_opts(p: argparse.ArgumentParser, datapack_required: bool = False) -> None:
    p.add_argument("--datapack-id", required=datapack_required, help="Meko datapack id (see MEKO.md)")
    p.add_argument("--agent-id", default="concord", help="agent_id recorded on Meko writes (default: concord)")
    p.add_argument("--token-env", default=TOKEN_ENV, help=f"env var holding the API key (default: {TOKEN_ENV})")
    p.add_argument("--mcp-url", default=MCP_URL)
    p.add_argument("--api-url", default=API_URL)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="concord", description="One Meko datapack for every coding agent.")
    ap.add_argument("--version", action="version", version=f"concord {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("compile", help="compile a repo into a datapack bundle (offline)")
    p.add_argument("repo")
    p.add_argument("-o", "--out", help="output folder (default: REPO/.concord/build)")
    p.add_argument("--review-min-count", type=int, default=2, help="min similar review comments for a gotcha")
    p.set_defaults(func=cmd_compile)

    p = sub.add_parser("drift", help="report where agent rules files contradict canonical sources (offline)")
    p.add_argument("repo")
    p.add_argument("-o", "--output")
    p.add_argument("--strict", action="store_true", help="exit 1 when conflicts exist")
    p.set_defaults(func=cmd_drift)

    p = sub.add_parser("guard", help="run executable checks (offline)")
    p.add_argument("repo")
    p.add_argument("--checks", action="append", help="checks.json file(s); default: compile on the fly")
    p.add_argument("--base", help="only lines added since this git revision")
    p.add_argument("--head", default="HEAD")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_guard)

    p = sub.add_parser("diff", help="what changed between two manifests (stale memories)")
    p.add_argument("old")
    p.add_argument("new")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("push", help="upload a bundle to a Meko datapack (dry run unless --apply)")
    p.add_argument("build")
    _meko_opts(p)
    p.add_argument("--create-datapack", metavar="NAME", help="create the datapack first (REST POST /datapacks)")
    p.add_argument("--apply", action="store_true", help="actually write to Meko")
    p.add_argument("--prune", action="store_true", help="delete memories for rules removed from the repo (permanent)")
    p.add_argument("--no-artifacts", action="store_true")
    p.set_defaults(func=cmd_push)

    p = sub.add_parser("pull", help="read memories back; turn DECISION records into checks")
    _meko_opts(p, datapack_required=True)
    p.add_argument("-o", "--output", help="write raw memories JSON here")
    p.add_argument("--checks-out", help="write decision checks JSON here")
    p.add_argument("--promoted", action="store_true", help="list promoted (collective) memories")
    p.set_defaults(func=cmd_pull)

    p = sub.add_parser("search", help="context_search the datapack")
    p.add_argument("query")
    _meko_opts(p)
    p.add_argument("--limit", type=int, default=8)
    p.add_argument("--source", choices=["memory", "knowledge_base", "conversation"],
                   help="force_source (values unverified for MCP; see docs/MEKO_FACTS.md)")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("tools", help="connect to Meko MCP and list its tools")
    _meko_opts(p)
    p.set_defaults(func=cmd_tools)

    p = sub.add_parser("review", help="review a branch against the datapack rules")
    p.add_argument("repo")
    p.add_argument("--base", required=True)
    p.add_argument("--head", default="HEAD")
    p.add_argument("--build", help="bundle folder (default: REPO/.concord/build, else compile on the fly)")
    p.add_argument("--checks", action="append", help="extra checks.json (e.g. from `concord pull --checks-out`)")
    p.add_argument("--meko", action="store_true", help="add context_search results")
    p.add_argument("--trace", action="store_true", help="store the review as a Meko conversation with reasoning")
    p.add_argument("-o", "--output")
    _meko_opts(p)
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("score", help="score one eval run in a workspace")
    p.add_argument("workspace")
    p.add_argument("--base", required=True, help="revision the run started from")
    p.add_argument("--head", default="HEAD")
    p.add_argument("--condition", required=True, choices=["baseline", "meko"])
    p.add_argument("--agent", required=True, help="e.g. codex, claude-code")
    p.add_argument("--task", default="refunds")
    p.add_argument("--checks", action="append")
    p.add_argument("--hidden", help="hidden decision checks (eval/hidden_checks.json)")
    p.add_argument("--repeated-prompts", type=int, help="times the operator had to restate a rule")
    p.add_argument("--notes", default="")
    p.add_argument("--no-tests", action="store_true")
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_score)

    p = sub.add_parser("report", help="aggregate run records into the before/after table")
    p.add_argument("runs", nargs="+", help="run JSON files or folders")
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("demo-init", help="create a fresh ledgerlite demo workspace")
    p.add_argument("dest")
    p.add_argument("--baseline", action="store_true", help="no Meko configs or protocol (the 'before' world)")
    p.add_argument("--template")
    p.add_argument("--git-name")
    p.add_argument("--git-email")
    p.set_defaults(func=cmd_demo_init)

    p = sub.add_parser("decision", help="format a DECISION line for memory_add")
    p.add_argument("id", help="e.g. DEC-0001")
    p.add_argument("statement")
    p.add_argument("--why")
    p.add_argument("--scope", action="append")
    p.add_argument("--check", help="e.g. forbid `\\.status\\s*=` in `src/**/*.py`")
    p.add_argument("--supersedes")
    p.add_argument("--by", default="human")
    p.set_defaults(func=cmd_decision)

    p = sub.add_parser("adr-draft", help="draft an ADR file from a pulled DECISION")
    p.add_argument("repo")
    p.add_argument("--memories", required=True, help="output of `concord pull -o`")
    p.add_argument("--id", required=True)
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_adr_draft)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except Exception as exc:  # noqa: BLE001 - surface Meko/git errors without a traceback
        from concord.gitutil import GitError
        from concord.meko.mcp_client import MCPError
        from concord.meko.rest import MekoAPIError

        if isinstance(exc, (MCPError, MekoAPIError, GitError)):
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        raise
