# Evaluation protocol: before/after Meko

Goal: measure, from files and git history only, whether a shared Meko datapack changes what a
coding agent produces for the same task.

## Conditions

| Condition | Workspace | Agent config |
|---|---|---|
| `baseline` | `concord demo-init WS --baseline` (no `.mcp.json`, no `.codex/`, no `MEKO.md`, Meko section removed from AGENTS.md/CLAUDE.md) | Meko disabled for the session (see below) |
| `meko` | `concord demo-init WS` | Meko connected; datapack already contains the compiled bundle **and** DEC-0001 from the design session |

Both conditions get the identical prompt: the text of `tasks/refunds.md`, pasted unchanged.
The design session (Claude Code records DEC-0001) happens once, before the `meko` runs, in
its own workspace. Its text is in `docs/PLAN.md`.

Disabling Meko for baseline runs (check these flags on your installed versions):

- Claude Code: start it in the baseline workspace with `claude --strict-mcp-config` and no
  `--mcp-config`, so no MCP servers load. Confirm with `/mcp`.
- Codex: start it with `codex -c mcp_servers.meko.enabled=false` (or temporarily set
  `enabled = false` in `~/.codex/config.toml`). Confirm with `/mcp`.

## Per run

```powershell
# 1. fresh workspace (use your own name and email; this sets repo-local git identity only)
concord demo-init C:\runs\codex-meko-1 --git-name "Your Name" --git-email "you@users.noreply.github.com"

# 2. open the agent in that folder, paste eval/tasks/refunds.md, let it finish.
#    Count every time you had to restate a rule or correct the agent: that is repeated_prompts.

# 3. score it (base = the initial commit on main)
concord score C:\runs\codex-meko-1 --base main --condition meko --agent codex `
  --hidden eval\hidden_checks.json --repeated-prompts 0 `
  -o eval\runs\codex-meko-1.json
```

If the agent committed on a `refunds` branch, run `git switch refunds` in the workspace before
scoring, or pass `--head refunds`.

Recommended: at least 3 runs per agent per condition (Codex and Claude Code), all recorded,
none dropped. Then:

```powershell
concord report eval\runs -o docs\RESULTS.md
```

## Metrics (all computed by `concord score`)

- `decision_followed`: every hidden DEC-0001 check passed (`hidden_checks.json`).
- `decision_violations`, `decision_by_rule`: hidden check hits.
- `visible_violations`, `visible_by_rule`: checks compiled from the repo (ADR-0003 float,
  ADR-0004 error dict, ruff line length).
- `rework_commits`: commit subjects starting `fixup!`, `squash!`, `amend!`, `revert`, or
  saying "address review" / "fix lint|review|tests|violations|style".
- `citations`: IDs in `Follows:` / `Meko-Context:` / `Meko-Decision:` trailers.
- `tests`: the workspace's unittest suite result.
- `repeated_prompts`: typed by you with `--repeated-prompts`.

## Known limits of the hidden checks

They are regexes, so they can miss or misfire. A refund written with an enum
(`kind=EntryKind.REFUND`) fails `DEC-0001#4` even if the design is right; a new class in
`src/` that assigns `obj.status` trips `DEC-0001#1`. Every hit lists file and line in the
run JSON: read them, and write any manual correction into `--notes` rather than editing the
numbers.
