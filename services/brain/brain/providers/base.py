from __future__ import annotations

import json

TOOL_RESULT_LIMIT = 12000


def pack(result) -> str:
    s = json.dumps(result, ensure_ascii=False, default=str)
    return s if len(s) <= TOOL_RESULT_LIMIT else s[:TOOL_RESULT_LIMIT] + '..."truncated"'


class ProviderError(Exception):
    """The LLM backend failed (network, auth, bad response). The engine falls back to offline mode."""
