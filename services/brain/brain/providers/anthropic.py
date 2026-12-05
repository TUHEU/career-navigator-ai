"""Claude via the Anthropic Messages API (tool use loop). No SDK needed: plain HTTPS."""
from __future__ import annotations

import httpx

from .base import ProviderError, pack


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, cfg, client=None):
        self.cfg = cfg
        self.client = client or httpx.AsyncClient(timeout=cfg.llm_timeout)

    @property
    def label(self):
        return f"anthropic:{self.cfg.anthropic_model}"

    async def chat(self, system, history, tools, run_tool, emit):
        msgs = [{"role": m["role"], "content": m["content"]} for m in history]
        for _ in range(self.cfg.max_tool_rounds):
            try:
                r = await self.client.post(
                    self.cfg.anthropic_url + "/v1/messages",
                    headers={"x-api-key": self.cfg.anthropic_key, "anthropic-version": "2023-06-01",
                             "content-type": "application/json"},
                    json={"model": self.cfg.anthropic_model, "max_tokens": 1500, "system": system,
                          "tools": tools, "messages": msgs})
            except httpx.HTTPError as e:
                raise ProviderError(f"anthropic unreachable: {type(e).__name__}")
            if r.status_code != 200:
                raise ProviderError(f"anthropic HTTP {r.status_code}")
            data = r.json()
            blocks = data.get("content", [])
            uses = [b for b in blocks if b.get("type") == "tool_use"]
            if data.get("stop_reason") == "tool_use" and uses:
                msgs.append({"role": "assistant", "content": blocks})
                results = []
                for b in uses:
                    await emit({"event": "tool_call", "name": b["name"], "input": b.get("input", {})})
                    out = await run_tool(b["name"], b.get("input", {}))
                    await emit({"event": "tool_result", "name": b["name"], "ok": "error" not in out})
                    results.append({"type": "tool_result", "tool_use_id": b["id"], "content": pack(out),
                                    "is_error": "error" in out})
                msgs.append({"role": "user", "content": results})
                continue
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            if not text:
                raise ProviderError("empty answer")
            return text
        raise ProviderError("too many tool rounds")
