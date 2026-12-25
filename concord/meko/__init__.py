"""Clients for Meko: the MCP server (memories, search, conversations) and the Datapack REST API.

Facts used here come from https://docs.mekodata.ai/ (see docs/MEKO_FACTS.md).
Tool *result* shapes are not documented, so parsing is deliberately tolerant.
"""

import os

MCP_URL = "https://mcp.mekodata.ai/mcp"
API_URL = "https://api.mekodata.ai/api/v1"
USER_AGENT = "concord/0.1.0"
TOKEN_ENV = "MEKO_API_KEY"


def token_from_env(name: str = TOKEN_ENV) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None
