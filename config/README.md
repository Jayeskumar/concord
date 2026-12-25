# MCP configuration for Meko

Both agents read the API key from the `MEKO_API_KEY` environment variable. No key is stored
in any file in this repository.

| Client | File | Scope |
|---|---|---|
| Claude Code | [`claude-code/.mcp.json`](claude-code/.mcp.json) | project (commit it at the repo root; Claude Code asks you to approve it once) |
| Codex | [`codex/config.toml`](codex/config.toml) | user (`~/.codex/config.toml`) or project (`.codex/config.toml`, trusted projects only) |

The demo repository already contains both files (`demo-repo/.mcp.json`,
`demo-repo/.codex/config.toml`).

## Alternatives from the Meko docs

Meko's own installer also installs the Meko agent skill and session hooks, which capture
conversations (and with them decision traces) automatically:

```
npx @yugabytedb/meko-mcp --client codex --api-key <your-api-key>
```

Claude Code, user scope, manual (from docs.mekodata.ai/use-meko/connect/connect-to-ai-agent/):

```
claude mcp add --scope user --transport http meko https://mcp.mekodata.ai/mcp \
  --header "Authorization: Bearer <paste-your-api-key>" \
  --header "User-Agent: meko-mcp-installer/1.0"
```

If you use the installer or a user-scope entry, delete the project-scope `meko` entry (or
the other way round) so each agent has exactly one `meko` server.

## Why the User-Agent header

Meko rejects requests without a `User-Agent` header, and only `Authorization: Bearer <key>`
authenticates (docs.mekodata.ai/use-meko/api-keys/). `meko-mcp-installer/1.0` is the value
used in Meko's own manual-install examples.
