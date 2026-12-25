# Meko and ContextCon: facts this project relies on

Read on 25 Dec 2026 from the pages linked below. **Verified** means the page states it.
**Unverified** means it is an assumption or an inference that must be checked with a real
Meko account; the code is written to tolerate it being wrong.

## The hackathon

Source: https://www.hackerearth.com/lp/challenges/contextcon and
https://www.hackerearth.com/challenges/hackathon/contextcon-remember-everything/
(the `/community/challenges/hackathon/...` URL returned HTTP 500 when fetched).

| Fact | Status |
|---|---|
| Submissions due 17 Jan 2027, 11:59 PM PT; judging 18–24 Jan 2027; winners Feb 2027; Demo Day date TBD | Verified |
| Prizes: $4,000 / $2,500 / $1,500, plus $1,000 best use of shared memory and $1,000 people's choice | Verified |
| Every project must use Meko as its context layer; any model and MCP client (Claude, Cursor, Codex named) | Verified |
| Solo or teams of 1–4, worldwide, 18+, free | Verified |
| Submission: demo video under 5 minutes, public repository with setup instructions, optional documentation (architecture, how Meko is used, token/relevance metrics) | Verified |
| Judging: Use of Meko 30%, Impact & usefulness 25%, Technical execution 20%, Innovation 15%, Presentation 10% | Verified |
| "Use of Meko" rewards using all context parts (conversations, memory, learning, knowledge, artifacts, decision tracing), Postgres/YugabyteDB use, and shared context that improves over time | Verified |
| Challenge 1 "One Memory, Every Coding Agent": one datapack of standards and decisions; at least 2 coding agents connected; a decision from one agent followed by another; a feature from design to merged code | Verified |
| Challenge 1 deliverables: one datapack, demo of 2+ agents producing consistent code, before/after metrics (rule violations, rework, repeated prompts); a review agent is encouraged | Verified |
| Challenge 1 Meko features named: datapack, knowledge base (style guides, ADRs, API conventions), `memory_add`, `meko agent connect`, traces | Verified |
| Extra Meko credits can be requested on the Meko Discord | Verified |
| Linked videos: Meko overview https://www.youtube.com/watch?v=n5dbgUt4urE ; "Meko for SDLC (Background and Demo)" https://www.youtube.com/watch?v=OBazneNA4C0 | Verified (titles only; videos not watched) |

## Connecting agents (Meko Cloud)

Sources: https://docs.mekodata.ai/use-meko/connect/connect-to-ai-agent/ ,
https://docs.mekodata.ai/use-meko/api-keys/ , https://mekodata.ai/codex/ , https://mekodata.ai/

| Fact | Status |
|---|---|
| MCP endpoint for every client and every datapack: `https://mcp.mekodata.ai/mcp` | Verified |
| Agents choose a datapack by passing `datapack_id` on each tool call, not by URL | Verified (docs.mekodata.ai/use-meko/datapacks/) |
| Auth: `Authorization: Bearer <key>`; keys start with `mko_tkn_`; created in Settings > API Keys; shown once; expire after 365 days; up to 10 active keys; one key covers all your datapacks | Verified |
| A `User-Agent` header is required; `API_KEY`, `MEKO_API_KEY`, `X-Api-Key` headers do **not** authenticate | Verified |
| Manual Claude Code: `claude mcp add --scope user --transport http meko https://mcp.mekodata.ai/mcp --header "Authorization: Bearer <key>" --header "User-Agent: meko-mcp-installer/1.0"` | Verified |
| Installer: `npx @yugabytedb/meko-mcp --client codex --api-key <key>` registers the server, installs the `meko-mcp-tools` skill and Codex session hooks; Node 20.18.1+ | Verified |
| Meko says explicit saves are "the reliable path in Codex today" | Verified (mekodata.ai/codex/) |
| Codex config: `[mcp_servers.<name>]` with `url`, `bearer_token_env_var`, `http_headers`, `env_http_headers`, `startup_timeout_sec`, `tool_timeout_sec`, `enabled`; project `.codex/config.toml` loads only for trusted projects | Verified (https://learn.chatgpt.com/docs/extend/mcp?surface=cli) |
| Claude Code `.mcp.json`: `"type": "http"` is required for URL servers; `${VAR}` expands in `url` and `headers` | Verified (https://code.claude.com/docs/en/mcp) |
| Codex sends our `http_headers` `User-Agent` value instead of its own | **Unverified**: check that `/mcp` in Codex lists Meko tools; if not, use the Meko installer |
| `MEKO_API_KEY` is not on Claude Code's list of credential names it refuses to expand in remote headers | **Unverified** (the list names Anthropic/cloud credentials); check with `claude mcp list` |
| OAuth is offered as an alternative for Cursor, Claude Desktop and Codex Desktop | Verified |
| Local (open-source) Meko runs on Linux and Apple Silicon macOS only; Windows is not supported | Verified (https://github.com/yugabyte/meko, quick start). This PC runs Windows, so use Meko Cloud |

## MCP tools

Source: https://docs.mekodata.ai/reference/mcp-server/ (35 tools listed; inputs listed, types
and required flags not given; the `scope` argument was retired in v2.1.0).

| Tool | Inputs (as listed) | Used by Concord |
|---|---|---|
| `context_search` | query, conversation_id, agent_id, datapack_id, limit, force_source | `concord search`, `concord review --meko`, AGENTS.md step 1 |
| `memory_add` | text, conversation_id, agent_id, run_id, metadata, messages, datapack_id | `concord push`, AGENTS.md decisions |
| `memory_search` | query, conversation_id, agent_id, limit, datapack_id, run_id | AGENTS.md read-back |
| `memory_get_all` | conversation_id, agent_id, datapack_id, promoted, page, page_size | `concord pull` |
| `memory_update` / `memory_delete_by_id` | memory_id, text / memory_id, plus agent_id, datapack_id | `concord push` updates and `--prune` |
| `memory_promote` | conversation_id, memory_ids, agent_id, datapack_id (owners/maintainers) | not called: promotion is done by a person in the Learnings tab |
| `knowledgebase_search` | query, conversation_id, datapack_id, agent_id, limit | AGENTS.md |
| `knowledgebase_upload_document` / `knowledgebase_document_status` | filename, size, content_hash, content_head_base64 / document_key | not used (Concord uploads through REST) |
| `conversation_create` / `conversation_add_message` | agent_id, session_id, datapack_id, title, run_id, metadata / conversation_id, input, output, agent_id, reasoning, plan, metadata | `concord review --trace` |
| `artifact_put` / `artifact_get` | filename, content_base64, content_type / content_hash | REST equivalent used by `concord push` |
| `datapack_create`, `datapack_list`, `datapack_search`, `datapack_describe`, `datapack_share`, `track_token_usage`, `selflearning_*` | see the reference | not used by code; available to agents |

| Fact | Status |
|---|---|
| `memory_add` stores text as written and does not de-duplicate; use `memory_update` to change a fact (same writer agent) | Verified (https://docs.mekodata.ai/concepts/memory/) |
| `agent_id` attributes writes in traces and does not filter searches: agents under the same key see each other's private memories | Verified (memory concept page; Temporal page in llms-full.txt) |
| `context_search` searches memory, knowledge base and past conversations in parallel and returns separate buckets; promoted memories appear in the `knowledge_base` bucket | Verified |
| Promotion (`memory_promote` or the portal Learnings tab) moves memories to Collective Memory and Shared Knowledge, cannot be undone through MCP, and is recorded in the datapack trace | Verified (https://docs.mekodata.ai/concepts/how-meko-learns/learnings/) |
| Reasoning passed to `conversation_add_message` shows as the Decision trace card in the portal | Verified (https://docs.mekodata.ai/use-meko/observability/) |
| Result shapes of `memory_add`, `memory_get_all`, `context_search`, `conversation_create` (field names such as `id`, `memory_id`, `total_pages`) | **Unverified**: not documented. Concord searches for ids tolerantly and reports when none comes back |
| `memory_add` accepts `metadata` as a flat JSON object of strings | **Unverified**: Concord sends only string values |
| `force_source` accepts `memory`, `knowledge_base`, `conversation` | **Unverified** for MCP (these are the `meko-cli search --source` values) |
| MCP protocol version `2025-06-18` and Streamable HTTP with JSON or SSE responses | **Unverified** for Meko specifically (standard MCP); the client accepts either response type |

## Datapack REST API

Source: https://docs.mekodata.ai/reference/datapack-api/

| Fact | Status |
|---|---|
| Base `https://api.mekodata.ai/api/v1`; same Bearer key and User-Agent rules; OpenAPI at `https://api.mekodata.ai/openapi.json` | Verified |
| `POST /datapacks` `{name (3–60 chars), description}` returns `datapack_id` | Verified |
| KB upload: `POST /datapacks/{id}/knowledge-bases/upload-url` `{filename, size, content_hash (SHA-256 hex)}` returns `url, fields, key, already_uploaded, status_url`; multipart POST to `url` with fields first and file last and **no** Authorization; poll status: `awaiting_upload, indexing, completed, failed, abandoned, oversized`; storage POST must start within 5 minutes | Verified |
| Accepted types `.pdf .txt .text .md .json .csv .xml .html .htm`; Free tier 5 MB per file and 100 MB total (knowledge plus artifacts) | Verified |
| `POST /datapacks/{id}/artifacts` `{filename, content_type, content_base64}`; `POST /promote-memories`; `GET /memories?scope=learnings` | Verified |
| Memory add/search and conversations are MCP-only (not in REST) | Verified |
| Rate limits 60 requests/min per key (burst 10), `429` with `Retry-After: 60` | Verified |
| `status_url` is relative or absolute | **Unverified**: the client handles both |

## Datapacks, knowledge, learnings, plans

| Fact | Source | Status |
|---|---|---|
| A datapack holds conversations, memory (private and shared), knowledge (hybrid search), decision traces, artifacts; built on YugabyteDB (vector, relational, full-text) | https://docs.mekodata.ai/ , https://mekodata.ai/ | Verified |
| Free tier: 10 datapacks, 100 MB knowledge, 1,000 conversation turns, 10M Workbench tokens; trace viewing included | https://docs.mekodata.ai/use-meko/datapacks/ , https://docs.mekodata.ai/concepts/traces/ | Verified |
| Sign-up creates `meko_default_datapack`; the pinned datapack is where conversations and memories are saved by default; Codex has no guided selector, so name the datapack in the prompt | https://docs.mekodata.ai/use-meko/datapacks/ | Verified |
| Roles: viewer, contributor/member, maintainer (edits knowledge, promotes), owner (removes members); invites by email or share link | promote-and-share and datapacks pages | Verified |
| Knowledge uploads: owners and maintainers only; text must be UTF-8; uploading identical content does not create a duplicate | https://docs.mekodata.ai/concepts/knowledgebase/ | Verified |
| Where to store: memory for short facts, knowledge-base file for documents to search inside, artifact for the whole file back (artifacts are not searched; on Free, unopened 30 days are hidden) | https://docs.mekodata.ai/concepts/where-to-store/ | Verified |
| `MEKO.md` at the repo root lists datapacks (`| Datapack | ID | What's in it |`); agents search them before work | https://github.com/yugabyte/meko (MEKO.md, AGENTS.md) | Verified |
| Kode code review (`meko kode review`) searches datapacks listed in `MEKO.md` and credits findings from a datapack whose name ends in `/gotchas` | https://docs.mekodata.ai/extensions/kode/code-review/ | Verified; requires local Meko (not on Windows) |
| `meko-cli` commands: `datapacks`, `create_datapack`, `add_memory`, `upload`, `upload_status`, `search`, `export`, `delete_datapack` | https://docs.mekodata.ai/reference/meko-cli/ | Verified; local install only |
| AMP: a Postgres database inside a datapack, provisioned by asking an agent | https://docs.mekodata.ai/use-meko/amp/ | Verified; not used yet (stretch goal) |
