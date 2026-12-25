# AGENTS.md: ledgerlite

Instructions for every coding agent on this repo. Codex reads this file directly; Claude Code
reads it through `CLAUDE.md`.

## Project

ledgerlite is a tiny payments ledger: Python 3.11, standard library only. Code is in
`src/ledgerlite/`, tests are in `tests/`.

- Run the tests: `python -m unittest discover -s tests -t .`
- Architecture decisions are in `docs/adr/`; API rules are in `docs/api-conventions.md`.

<!-- meko:start -->
## Shared memory: Meko (required)

This project's standards, architecture decisions, review lessons and session decisions live in
one Meko datapack that every agent shares. Its ID is in `MEKO.md`. The Meko MCP server is
configured as `meko` (`.mcp.json` for Claude Code, `.codex/config.toml` for Codex).

On every Meko call, pass the `datapack_id` from `MEKO.md` and use your client name as
`agent_id`: `codex` for Codex, `claude-code` for Claude Code.

### 1. Before you plan or edit

1. Call `context_search` with the task in your own words plus the paths you expect to touch,
   for example "refunds endpoint src/ledgerlite/api.py src/ledgerlite/ledger.py".
2. Search again for "DECISION" and the feature name: decisions made in earlier sessions,
   by any agent, are stored as memories that start with `DECISION DEC-`.
3. Start your plan with the IDs that apply (ADR-, DEC-, STD-, REV-, LINT-). If a stored rule
   conflicts with the task, stop and ask the human.
4. If Meko is unreachable, say so, read `docs/` instead, and do not guess.

### 2. When a decision is made

When the human states a new rule, or you and the human settle a design choice that the code
alone will not explain, save it before you continue. Call `memory_add` with one decision per
memory, as one line in this format:

    DECISION DEC-NNNN | <the rule, imperative and self-contained> | why: <reason> | scope: `<glob>` | check: forbid `<regex>` in `<glob>` | by: <your agent_id>

- Use the next free number: search Meko for "DECISION DEC-" first.
- `check:` is optional. Add it when a regex can detect a violation, so `concord guard` enforces
  the decision in CI. `forbid`, `require` and `require-any` are supported.
- Read the memory back with `memory_search` and show the stored line to the human.
- Decisions go to Meko first. Write an ADR file only when the human asks for one.

Never store secrets, credentials or personal data, and nothing the code or `git log` already says.

### 3. When you finish

- Cite what you followed in commit trailers:

      Follows: ADR-0004, DEC-NNNN
      Meko-Context: ledgerlite

- If your client does not capture conversations automatically, call
  `conversation_add_message` with a short `reasoning` that names the rules you applied.
<!-- meko:end -->

## Working rules

- Keep changes small and covered by tests (success path and at least one error path).
- Do not push or open pull requests unless the human asks.
