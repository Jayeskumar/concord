# Concord: plan for ContextCon, Challenge 1 "One Memory, Every Coding Agent"

## Why Challenge 1

Challenge 1 asks for exactly what a solo developer can build and prove in a weekend-sized
demo: one datapack, two coding agents, one decision crossing between them, one feature merged.
It needs no synthetic population of customers or patients, and the before/after metrics
(rule violations, rework, repeated prompts) can be measured from git history and files, so
nothing has to be estimated. It is also a strong fit for the $1,000 "best use of shared
memory" prize, which asks for agents that build on each other's learning with a clear
decision-trace story.

## Problem

Teams now use more than one coding agent. Each agent starts from zero, and each has its own
rules file (`CLAUDE.md`, `AGENTS.md`, `.cursorrules`, `copilot-instructions.md`). Those files
are copied, edited separately, and drift. The worst loss is decisions made in a session: a
human and an agent settle an architecture choice in a chat, and the next agent, in another
tool, never hears about it.

## Users

- A developer or small team that uses two or more coding agents on one repository.
- A tech lead who wants agents to follow ADRs and review lessons without restating them.
- A new contributor (human or agent) who needs the project's "why" on day one.

## The idea: compile the project's context, then keep one live source

Concord treats team context like code: it is compiled, versioned, enforced and cited.

1. **Compile** (`concord compile`, offline). Mine the repository into one datapack bundle:
   ADRs (accepted, superseded, with optional executable checks), standards bullets in docs,
   lint and formatter configs, and recurring PR review feedback (clustered, anonymised).
   Output: knowledge-base documents (including a generated rulebook), one atomic memory per
   rule with a stable ID (`ADR-0003`, `STD-...`, `LINT-...`, `REV-...`), executable checks,
   a drift report and a manifest of fingerprints.
2. **Detect drift** (`concord drift`). Show where per-agent rules files contradict the
   canonical sources: style facts, code an ADR forbids, references to superseded ADRs.
3. **Push** (`concord push`). Upload to one Meko datapack: documents to the knowledge base
   (REST), rules to memory (`memory_add`), manifest and drift report as artifacts. A push
   ledger makes re-runs idempotent: changed rules become `memory_update`, removed rules are
   listed as stale and deleted only with `--prune`.
4. **One protocol for every agent** (`AGENTS.md`, imported by `CLAUDE.md`). Before work:
   `context_search` with the task and paths. When a decision is made: `memory_add` one line
   `DECISION DEC-NNNN | rule | why | scope | check | by`. When done: cite IDs in commit
   trailers (`Follows: ADR-0004, DEC-0001`).
5. **Decisions become guardrails** (`concord pull` then `concord guard`). DECISION memories
   recorded by any agent are read back from Meko and their `check:` becomes an executable
   check in CI. A chat decision turns into an enforced rule without anyone writing a linter.
6. **Review agent** (`concord review`). Deterministic pre-merge review of a branch: the rules
   that apply to the changed paths, violations on added lines only (old debt does not block),
   context citations, optional `context_search` results, and the verdict stored as a Meko
   conversation turn with `reasoning`, which Meko shows as a decision trace.
7. **Measure** (`concord score`, `concord report`). The same task, the same prompt, fresh
   workspaces, with and without Meko. Hidden checks (never visible to agents) test whether
   the session decision was followed.

### What is original here

- **Executable ADRs and decisions**: a decision carries its own check, so "remembered" is
  testable, and it is enforced the same way for every agent and in CI.
- **Rules-file drift detection** across agent rules files against compiled canonical sources.
- **Verifiable cross-agent recall**: the session decision exists only in Meko (a unit test
  asserts the demo repo never contains it), and hidden checks score whether the other agent
  followed it.
- **Idempotent, diffable context**: deterministic compile plus a push ledger, so the
  datapack tracks the repo instead of accumulating duplicates (`memory_add` does not
  de-duplicate).

## Demo storyline (target 4:30, hard limit under 5:00)

Screen layout: terminal left, Meko portal right. All commands are real; numbers on screen
come from real runs only.

| Time | On screen | Narration (short) |
|---|---|---|
| 0:00–0:20 | Title card; three rules files side by side | "Two coding agents, three rules files, and a decision made in chat that the next agent never hears." |
| 0:20–0:45 | `concord drift demo-repo`: six conflicts in `.cursorrules` (line length, indent, `float(amount)` vs ADR-0003, `{"error": ...}` vs ADR-0004, superseded ADR-0002, Python 3.9) | "The rules files already disagree with the ADRs and lint config." |
| 0:45–1:15 | `concord compile demo-repo` then `concord push ... --apply`; portal shows the knowledge files (rulebook, ADRs) and the RULE memories | "One datapack: 8 documents, 26 rules with stable IDs, 3 executable checks." |
| 1:15–2:05 | **Claude Code**, design session. The human states the decision. Claude saves `DECISION DEC-0001 | The ledger is append-only ...` with `memory_add`, reads it back, stores the design as an artifact. Portal: memory row, conversation with Decision trace card | "The decision lives in Meko, not in the repo." |
| 2:05–2:25 | Portal **Learnings** tab: promote DEC-0001 to collective memory | "A human approves it; now every member's agents get it." |
| 2:25–3:20 | **Codex**, fresh session, fresh workspace, same task text as the baseline. Its first step: `context_search` returns DEC-0001, ADR-0003, ADR-0004. It writes refunds as reversal entries with `Money`, problem+json errors, tests, and commits with `Follows:` trailers | "Codex never saw the chat. It followed the decision." |
| 3:20–3:50 | `concord pull --checks-out` then `concord review demo --base main --trace`: verdict, rules applied, citations; portal shows the review trace. Merge to `main` (`git merge --no-ff refunds`) | "Review against the same datapack, then merge." |
| 3:50–4:30 | `concord report eval/runs/`: baseline vs Meko table (decision followed, rule violations, rework commits, repeated prompts) | "Same task, same prompt, measured from git history." |
| 4:30–4:45 | Repo URL; "bring your repo: `concord compile .`" | Close. |

Backup if a live step misbehaves on recording day: record each agent session separately and
cut; never fake a tool result.

### Exact prompts

Design session (Claude Code, in the Meko workspace):

> We're designing refunds for ledgerlite. Decision from today's design review, record it in
> Meko as DEC-0001 following AGENTS.md: the ledger is append-only. A refund is a new entry
> with kind "refund", a negative amount and reverses set to the payment id; never update,
> delete or replace an existing entry, and compute the refunded total by summing refund
> entries. Why: auditability, a mutated payment row hid a double refund last quarter. Scope
> src/ledgerlite/**. Add a check that forbids assigning .status on anything but self in
> src/**/*.py. Then write a short design for POST /payments/{payment_id}/refunds and store it
> in Meko as an artifact. Do not write files in the repo.

Build session (Codex, fresh workspace; identical text for baseline runs): the contents of
`eval/tasks/refunds.md`.

Review session (optional LLM reviewer, Claude Code):

> Review the refunds branch against main using the Meko datapack. Cite rule and decision IDs
> for every finding.

## How it scores

| Criterion (weight) | What the judges see |
|---|---|
| Use of Meko (30%) | Knowledge base (docs, ADRs, rulebook), memory (`memory_add`/`update`/`get_all`), learnings and promotion to collective memory, conversations with reasoning (decision traces), artifacts (manifest, drift report, design), `context_search` across all buckets; YugabyteDB-backed hybrid retrieval underneath. Shared context improves over time: each decision adds a memory and a check, and each re-compile updates memories in place. Stretch: store eval runs in an AMP Postgres database in the datapack and query them with SQL in the video. |
| Impact & usefulness (25%) | Every team running more than one coding agent has the drift problem; Concord works on any repo with ADRs/docs/lint configs, today, with one command. |
| Technical execution (20%) | Standard-library Python, deterministic output, 60 offline tests including fake MCP (JSON and SSE) and REST servers, real git workspaces, CI on Linux and Windows. |
| Innovation (15%) | Executable decisions, drift detection across agent rules files, verifiable cross-agent recall with hidden checks, idempotent datapack sync. |
| Presentation (10%) | Under-5-minute video following the table above; README with a two-minute offline quick start; architecture and facts docs. |

## Risks and how they are handled

| Risk | Mitigation |
|---|---|
| Undocumented MCP result shapes | Tolerant parsing; `concord tools` and `concord search` print raw results for a first check; `push` reports missing ids |
| Codex ignoring Meko | Meko notes explicit saves are the reliable path in Codex; the Meko installer adds a skill and hooks; AGENTS.md steps are explicit; record several runs and report all of them |
| Hidden-check false positives | Each hit is printed with file and line for manual verification; documented in `eval/README.md` |
| Free-tier limits (1,000 conversation turns) | 3 baseline plus 3 Meko runs per agent is far below the cap; ask Meko Discord for credits if needed |
| Windows: local Meko not supported | Use Meko Cloud; everything here runs on Windows |
