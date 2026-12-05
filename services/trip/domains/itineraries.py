"""Itineraries ("my trips"): a title, dates and stops (a place, a day and a note), kept per anonymous profile.

Storage is one SQLite file (standard library, transactions, one writer at a time). Ownership is a random profile id kept by the
browser: it is a convenience, not a login. Whoever knows the id can read and change those trips, so it is generated with 128 bits of
randomness and never shown to other users. Read-only sharing uses a separate random token.

Each stop stores a snapshot of the place (name, town, position), so a trip still reads well if the place data changes later.
The route of a trip is computed on demand from the national planner: this module only stores and validates.
"""
from __future__ import annotations

import datetime
import json
import re
import secrets
import sqlite3
import threading
import uuid
from pathlib import Path

from svc.base import NotFound

PROFILE_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
MAX_STOPS, MAX_TRIPS, MAX_DAYS = 30, 200, 60
MAX_TITLE, MAX_TEXT, MAX_NOTE = 120, 1000, 500


def _date(value, label):
    if value in (None, ""):
        return ""
    try:
        return datetime.date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError(f"{label} must be a date like 2026-12-24")


def _text(value, limit, label, required=False):
    s = str(value or "").strip()
    if required and len(s) < 2:
        raise ValueError(f"{label} needs at least 2 characters")
    if len(s) > limit:
        raise ValueError(f"{label} is too long (max {limit} characters)")
    return s


class TripStore:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.RLock()
        self._db = None

    @property
    def db(self):
        """Opened on first use, so a service that never touches itineraries creates no file."""
        with self.lock:
            if self._db is None:
                if self.path != ":memory:":
                    Path(self.path).parent.mkdir(parents=True, exist_ok=True)
                db = sqlite3.connect(self.path, check_same_thread=False)
                db.row_factory = sqlite3.Row
                with db:
                    db.execute("""CREATE TABLE IF NOT EXISTS trips (
                        id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                        start_date TEXT NOT NULL DEFAULT '', end_date TEXT NOT NULL DEFAULT '', stops TEXT NOT NULL DEFAULT '[]',
                        share_token TEXT UNIQUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
                    db.execute("CREATE INDEX IF NOT EXISTS trips_owner ON trips(owner)")
                self._db = db
            return self._db

    def close(self):
        with self.lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    # ------------------------------------------------------------------ validation
    @staticmethod
    def profile(value):
        value = str(value or "")
        if not PROFILE_RE.match(value):
            raise ValueError("a profile id of 16 to 64 letters, digits, - or _ is required")
        return value

    @staticmethod
    def clean_stops(stops, resolve):
        """`resolve(id)` returns the place entry (name, city, lat, lon...) or raises ValueError for an unknown place."""
        if not isinstance(stops, list):
            raise ValueError("stops must be a list")
        if len(stops) > MAX_STOPS:
            raise ValueError(f"a trip can have at most {MAX_STOPS} stops")
        out = []
        for i, s in enumerate(stops, 1):
            if not isinstance(s, dict) or not s.get("place"):
                raise ValueError(f"stop {i}: choose a place")
            e = resolve(str(s["place"]))
            try:
                day = int(s.get("day", 1))
            except (TypeError, ValueError):
                raise ValueError(f"stop {i}: the day must be a whole number")
            if not 1 <= day <= MAX_DAYS:
                raise ValueError(f"stop {i}: the day must be between 1 and {MAX_DAYS}")
            out.append({"place": e["id"], "name": e["name"], "city": e["city"], "city_name": e.get("city_name", ""),
                        "category": e.get("category", ""), "lat": e["lat"], "lon": e["lon"], "day": day,
                        "notes": _text(s.get("notes"), MAX_NOTE, f"stop {i}: the note")})
        return out

    # ------------------------------------------------------------------ records
    @staticmethod
    def _row(r, public=False):
        t = {"id": r["id"], "title": r["title"], "description": r["description"], "start_date": r["start_date"], "end_date": r["end_date"],
             "stops": json.loads(r["stops"]), "shared": bool(r["share_token"]), "created_at": r["created_at"], "updated_at": r["updated_at"]}
        if not public:
            t["share_token"] = r["share_token"]
        return t

    def create(self, owner, title, description, start, end, stops):
        title = _text(title, MAX_TITLE, "the title", required=True)
        description = _text(description, MAX_TEXT, "the description")
        start, end = _date(start, "the start date"), _date(end, "the end date")
        if start and end and end < start:
            raise ValueError("the end date is before the start date")
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        tid = uuid.uuid4().hex
        with self.lock, self.db:
            n = self.db.execute("SELECT COUNT(*) FROM trips WHERE owner=?", (owner,)).fetchone()[0]
            if n >= MAX_TRIPS:
                raise ValueError(f"you can keep at most {MAX_TRIPS} itineraries; delete one first")
            self.db.execute("INSERT INTO trips (id, owner, title, description, start_date, end_date, stops, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                            (tid, owner, title, description, start, end, json.dumps(stops, ensure_ascii=False), now, now))
        return self.get(owner, tid)

    def _find(self, owner, tid):
        r = self.db.execute("SELECT * FROM trips WHERE id=? AND owner=?", (str(tid), owner)).fetchone()
        if r is None:
            raise NotFound("itinerary not found")        # also the answer for somebody else's id: do not reveal that it exists
        return r

    def get(self, owner, tid):
        with self.lock:
            return self._row(self._find(owner, tid))

    def list(self, owner):
        with self.lock:
            rows = self.db.execute("SELECT * FROM trips WHERE owner=? ORDER BY updated_at DESC", (owner,)).fetchall()
        return [self._row(r) for r in rows]

    def update(self, owner, tid, patch, stops=None):
        with self.lock, self.db:
            r = self._find(owner, tid)
            title = _text(patch["title"], MAX_TITLE, "the title", required=True) if "title" in patch else r["title"]
            desc = _text(patch["description"], MAX_TEXT, "the description") if "description" in patch else r["description"]
            start = _date(patch["start_date"], "the start date") if "start_date" in patch else r["start_date"]
            end = _date(patch["end_date"], "the end date") if "end_date" in patch else r["end_date"]
            if start and end and end < start:
                raise ValueError("the end date is before the start date")
            now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
            self.db.execute("UPDATE trips SET title=?, description=?, start_date=?, end_date=?, stops=?, updated_at=? WHERE id=?",
                            (title, desc, start, end, json.dumps(stops, ensure_ascii=False) if stops is not None else r["stops"], now, r["id"]))
        return self.get(owner, tid)

    def delete(self, owner, tid):
        with self.lock, self.db:
            self._find(owner, tid)
            self.db.execute("DELETE FROM trips WHERE id=?", (str(tid),))
        return {"deleted": str(tid)}

    def share(self, owner, tid, enable):
        with self.lock, self.db:
            r = self._find(owner, tid)
            token = (r["share_token"] or secrets.token_urlsafe(24)) if enable else None
            self.db.execute("UPDATE trips SET share_token=? WHERE id=?", (token, r["id"]))
        return {"id": str(tid), "share_token": token}

    def shared(self, token):
        token = str(token or "")
        if not TOKEN_RE.match(token):
            raise NotFound("this link is not valid any more")
        with self.lock:
            r = self.db.execute("SELECT * FROM trips WHERE share_token=?", (token,)).fetchone()
        if r is None:
            raise NotFound("this link is not valid any more")
        return self._row(r, public=True)
