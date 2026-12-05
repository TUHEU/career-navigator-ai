"""Local open-weights model through Ollama (runs in its own container, no data leaves your machine)."""
from __future__ import annotations

import json

import httpx

from .base import ProviderError, pack


class OllamaProvider:
    name = "ollama"

    def __init__(self, cfg, client=None):
        self.cfg = cfg
        self.client = client or httpx.AsyncClient(timeout=cfg.llm_timeout)

    @property
    def label(self):
        return f"ollama:{self.cfg.ollama_model}"

    async def available(self):
        try:
            r = await self.client.get(self.cfg.ollama_url + "/api/tags", timeout=3.0)
            return r.status_code == 200 and any(
                m.get("name", "").split(":")[0] == self.cfg.ollama_model.split(":")[0]
                for m in r.json().get("models", []))
        except (httpx.HTTPError, ValueError):
            return False

    async def chat(self, system, history, tools, run_tool, emit):
        fn_tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                      "parameters": t["input_schema"]}} for t in tools]
        msgs = [{"role": "system", "content": system}] + [{"role": m["role"], "content": m["content"]} for m in history]
        for _ in range(self.cfg.max_tool_rounds):
            try:
                r = await self.client.post(self.cfg.ollama_url + "/api/chat",
                                           json={"model": self.cfg.ollama_model, "messages": msgs,
                                                 "tools": fn_tools, "stream": False,
                                                 "options": {"temperature": 0.3}})
            except httpx.HTTPError as e:
                raise ProviderError(f"ollama unreachable: {type(e).__name__}")
            if r.status_code != 200:
                raise ProviderError(f"ollama HTTP {r.status_code}")
            msg = r.json().get("message", {})
            calls = msg.get("tool_calls") or []
            if calls:
                msgs.append({"role": "assistant", "content": msg.get("content", ""), "tool_calls": calls})
                for c in calls:
                    f = c.get("function", {})
                    args = f.get("arguments") or {}
                    if isinstance(args, str):                 # some models send the arguments as a JSON string
                        try:
                            args = json.loads(args)
                        except ValueError:
                            args = {}
                    await emit({"event": "tool_call", "name": f.get("name"), "input": args})
                    out = await run_tool(f.get("name"), args if isinstance(args, dict) else {})
                    await emit({"event": "tool_result", "name": f.get("name"), "ok": "error" not in out})
                    msgs.append({"role": "tool", "tool_name": f.get("name"), "content": pack(out)})
                continue
            text = (msg.get("content") or "").strip()
            if not text:
                raise ProviderError("empty answer")
            return text
        raise ProviderError("too many tool rounds")
