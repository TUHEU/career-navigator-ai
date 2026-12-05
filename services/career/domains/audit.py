"""Access log for CV processing: who did what, when, on how many CVs. Never the content of a CV.

Entries are kept in memory (bounded), written to the service log and, when AUDIT_LOG points at a writable file,
appended to it as one JSON object per line. File names are not stored (they often contain a person's name):
files are identified by the first 12 hex characters of their SHA-256.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque

log = logging.getLogger("audit")


class AuditLog:
    def __init__(self, path=None, maxlen=1000):
        self.path = path or None
        self.entries = deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def record(self, action, actor=None, **fields):
        entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "action": action, "actor": actor or "unknown", **fields}
        with self._lock:
            self.entries.append(entry)
            if self.path:
                try:
                    with open(self.path, "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                except OSError:
                    log.warning("audit log file %s is not writable", self.path)
        log.info("audit %s", json.dumps(entry, ensure_ascii=False))
        return entry

    def recent(self, limit=100):
        with self._lock:
            return list(self.entries)[-limit:][::-1]
