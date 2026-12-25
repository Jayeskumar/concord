# Architecture

```mermaid
flowchart LR
  subgraph repo[Repository]
    ADR[docs/adr/*.md<br/>with concord-check blocks]
    DOCS[docs/*.md, README, CONTRIBUTING]
    LINT[pyproject, .editorconfig,<br/>prettier, eslint, tsconfig]
    REV[.concord/reviews/*.json<br/>PR review comments]
    RF[CLAUDE.md, AGENTS.md,<br/>.cursorrules, copilot...]
  end

  subgraph concord[Concord, offline]
    C[compile] --> B[(bundle:<br/>knowledge/*.md<br/>memories.jsonl<br/>checks.json<br/>drift.md<br/>manifest.json)]
    D[drift]
    G[guard]
    R[review]
    S[score / report]
  end

  ADR & DOCS & LINT & REV --> C
  RF --> D
  B --> G & R & S

  subgraph meko[Meko Cloud datapack]
    KB[Knowledge base]
    MEM[Memory<br/>RULE + DECISION lines]
    LRN[Learnings to<br/>Collective memory]
    CONV[Conversations +<br/>decision traces]
    ART[Artifacts]
  end

  B -- "push: REST upload-url + storage POST" --> KB
  B -- "push: MCP memory_add / memory_update" --> MEM
  B -- "push: REST artifacts" --> ART
  MEM -- "portal Learnings tab" --> LRN
  MEM -- "pull: memory_get_all, DECISION check: to checks" --> G

  CC[Claude Code] <-- "MCP: context_search, memory_add" --> meko
  CX[Codex] <-- "MCP: context_search, memory_add" --> meko
  R -- "context_search, conversation_add_message(reasoning)" --> meko
```

## Modules

| Module | Role |
|---|---|
| `concord/sources/adr.py` | Nygard/MADR parser: number, title, status, superseded-by, scope, decision summary, `concord-check` blocks |
| `concord/sources/docs.py` | Knowledge documents with provenance headers; imperative bullets (must/never/prefer...) become `STD-` entries |
| `concord/sources/lint.py` | pyproject (ruff, black, mypy, requires-python), .editorconfig, prettier, eslint, tsconfig: entries, a max-line check, canonical facts |
| `concord/sources/reviews.py` | Clusters review comments by token overlap; recurring feedback (2+) becomes `REV-` entries; logins, mentions and URLs are dropped |
| `concord/drift.py` | Compares rules files against canonical facts, forbidden-code checks and ADR status |
| `concord/protocol.py` | The one-line `RULE` / `DECISION` record format and the check spec mini-language |
| `concord/compile.py` | Orchestrates, de-duplicates IDs, renders the rulebook, writes a deterministic bundle, diffs manifests |
| `concord/guard.py` | Runs `forbid`, `require`, `require-any`, `max-line` checks, with per-line `concord: ignore RULE-ID` |
| `concord/review.py` | Changed files and added lines from git, rule ranking (IDF overlap plus scope), findings, citations, optional Meko search and trace |
| `concord/score.py` | Per-run metrics from git history, checks and tests; aggregate table |
| `concord/meko/mcp_client.py` | Streamable HTTP MCP client: JSON-RPC over POST, JSON or SSE responses, `Mcp-Session-Id`, Bearer key and User-Agent |
| `concord/meko/rest.py` | Datapack REST API: datapacks, knowledge upload flow, artifacts, promotion; envelope errors; 429 retry |
| `concord/meko/push.py` / `pull.py` | Idempotent sync through a push ledger; reading memories back into records and checks |

## Data formats

Memory line written by `concord push`:

```
RULE ADR-0003 | Money as integer minor units. All amounts are `ledgerlite.money.Money` ... | kind: adr | scope: `src/**` | severity: major | source: docs/adr/0003-money-as-integer-minor-units.md
```

Decision line written by an agent under AGENTS.md:

```
DECISION DEC-0001 | The ledger is append-only; a refund is a new entry with kind "refund", a negative amount and reverses=<payment id> | why: auditability | scope: `src/ledgerlite/**` | check: forbid `(?<!self)\.status\s*=(?!=)` in `src/**/*.py` | by: claude-code
```

Metadata sent with each `memory_add` (flat strings): `concord_id`, `concord_kind`,
`concord_source`, `concord_source_sha256`, `concord_severity`, `concord_status`,
`concord_scope`, `concord_fingerprint`.
