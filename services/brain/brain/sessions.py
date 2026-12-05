"""Conversation memory: Redis when REDIS_URL is set, otherwise a bounded in-process dict."""
from __future__ import annotations

import json
import time
from collections import OrderedDict


class SessionStore:
    def __init__(self, redis_url="", ttl=86400, max_history=20, max_local=2000):
        self.ttl, self.max_history, self.max_local = ttl, max_history, max_local
        self.local: OrderedDict = OrderedDict()
        self.r = None
        if redis_url:
            import redis
            self.r = redis.Redis.from_url(redis_url, socket_timeout=2, decode_responses=True)

    @property
    def backend(self):
        return "redis" if self.r else "memory"

    def get(self, sid):
        empty = {"messages": [], "profile": {}}
        try:
            if self.r:
                raw = self.r.get("sess:" + sid)
                return json.loads(raw) if raw else empty
        except Exception:
            pass                                   # Redis down: behave like a new conversation
        item = self.local.get(sid)
        if item and time.time() - item[0] < self.ttl:
            return json.loads(json.dumps(item[1]))
        return empty

    def save(self, sid, state):
        msgs = state["messages"][-self.max_history:]
        while msgs and msgs[0]["role"] != "user":      # providers require the first message to be the user's
            msgs = msgs[1:]
        state["messages"] = msgs
        try:
            if self.r:
                self.r.setex("sess:" + sid, self.ttl, json.dumps(state))
                return
        except Exception:
            pass
        self.local[sid] = (time.time(), state)
        self.local.move_to_end(sid)
        while len(self.local) > self.max_local:
            self.local.popitem(last=False)

    def delete(self, sid):
        try:
            if self.r:
                self.r.delete("sess:" + sid)
        except Exception:
            pass
        self.local.pop(sid, None)
