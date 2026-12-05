"""Tools the language model may call. Each tool maps to one domain-service endpoint.

The model supplies *names* ("Bastos", "Python", "backend developer"); we resolve them to ids with the
same alias lexicon the services use, so a typo-free but informal name works.
"""
from __future__ import annotations

import contextvars
import re

from core.text import normalize

from .clients import ServiceError

# The full (not slimmed) results of the tools called during one chat turn, so the UI can show the verified
# numbers and map next to the model's text. Each chat turn runs in its own task, so this is per turn.
TURN = contextvars.ContextVar("turn", default=None)


def _keep(kind, value, merge=False):
    turn = TURN.get()
    if turn is None:
        return
    if merge:
        turn.setdefault(kind, [])
        turn[kind] = sorted(set(turn[kind]) | set(value))
    else:
        turn[kind] = value


class Catalog:
    """Name -> id resolution for places, skills and roles (loaded lazily from the services)."""

    def __init__(self, services):
        self.sv = services
        self.places, self.skills, self.roles = {}, {}, {}
        self.nodes, self.skill_defs, self.role_defs = {}, {}, {}
        self.loaded = False

    async def load(self):
        if self.loaded:
            return
        trip = await self.sv.get("trip", "/lexicon")
        car = await self.sv.get("career", "/lexicon")
        self.nodes, self.skill_defs, self.role_defs = trip["nodes"], car["skills"], car["roles"]

        def add(d, alias, ident):
            a = normalize(alias)
            if a:
                d.setdefault(a, ident)
        for nid, n in self.nodes.items():
            for a in [n["name"], re.sub(r"\(.*?\)", "", n["name"]), nid, *n.get("aliases", [])]:
                add(self.places, a, nid)
        for sid, s in self.skill_defs.items():
            for a in [s["name"], sid, *s["aliases"]]:
                add(self.skills, a, sid)
        for rid, r in self.role_defs.items():
            for a in [r["name"], rid, *r["aliases"]]:
                add(self.roles, a, rid)
        self.loaded = True

    def _find(self, table, value, kind):
        n = normalize(value)
        if n in table:
            return table[n]
        raise ServiceError(f"Unknown {kind} '{value}'. Use list_catalog to see valid {kind}s.")

    def place(self, v):
        return self._find(self.places, v, "place")

    def skill_list(self, vs):
        return [self._find(self.skills, v, "skill") for v in (vs or [])]

    def role(self, v):
        return self._find(self.roles, v, "role")


def _obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required)}


_STR = {"type": "string"}
_BOOL = {"type": "boolean"}
_SK = {"type": "array", "items": _STR, "description": "skill names, e.g. ['Python','Git']"}
_TIME = {"hour": {"type": "number", "description": "hour of day 0-24, optional (default: now)"},
         "rain": _BOOL, "weekend": _BOOL}

TOOLS = [
    {"name": "list_catalog", "description": "List valid places, skills, roles or symptoms the other tools understand.",
     "input_schema": _obj({"kind": {"type": "string", "enum": ["places", "skills", "roles", "symptoms"]}}, ["kind"])},
    {"name": "find_route", "description": "Fastest (or shortest) road route between any two places in Cameroon (towns, Yaounde neighbourhoods, hotels, markets, hospitals...), using A* on the national road graph and a traffic model in Yaounde.",
     "input_schema": _obj({"from": _STR, "to": _STR, "mode": {"type": "string", "enum": ["time", "distance"]}, **_TIME}, ["from", "to"])},
    {"name": "plan_trip", "description": "Best order to visit several stops anywhere in Cameroon (genetic algorithm).",
     "input_schema": _obj({"start": _STR, "stops": {"type": "array", "items": _STR}, "round_trip": _BOOL, **_TIME}, ["start", "stops"])},
    {"name": "best_departure", "description": "Best departure time between two places in Cameroon (avoids night driving on long trips).",
     "input_schema": _obj({"from": _STR, "to": _STR, "rain": _BOOL, "weekend": _BOOL}, ["from", "to"])},
    {"name": "learning_path", "description": "Cheapest order of skills to learn to reach a target role, given skills already known (A*).",
     "input_schema": _obj({"have": _SK, "role": _STR}, ["role"])},
    {"name": "study_plan", "description": "Which skills to study in a weekly budget to unlock the most jobs (genetic algorithm).",
     "input_schema": _obj({"have": _SK, "weeks": {"type": "number"}}, ["weeks"])},
    {"name": "match_jobs", "description": "Rank sample job postings for a skill set; returns probability, fit and missing required skills.",
     "input_schema": _obj({"have": _SK, "years": {"type": "number"}, "education": {"type": "string", "enum": ["secondary", "bachelor", "master"]}}, ["have"])},
    {"name": "analyze_cv", "description": "Extract skills/experience/education from CV text and rank matching jobs.",
     "input_schema": _obj({"text": _STR}, ["text"])},
    {"name": "symptom_triage", "description": "Educational urgency triage (self-care / clinic / emergency). Not medical advice.",
     "input_schema": _obj({"symptoms": {"type": "array", "items": _STR, "description": "ids from list_catalog(symptoms), e.g. fever, cough"},
                           "age": {"type": "string", "enum": ["child", "adult", "older"]}, "days": {"type": "number"},
                           "location": _STR}, ["symptoms"])},
    {"name": "nearest_facility", "description": "Nearest hospital or clinic by travel time from a place anywhere in Cameroon.",
     "input_schema": _obj({"from": _STR, "types": {"type": "array", "items": {"type": "string", "enum": ["hospital", "clinic"]}}, **_TIME}, ["from"])},
    {"name": "queue_recommend", "description": "Best service-desk counter for registration, payments, transcripts or advising.",
     "input_schema": _obj({"service": {"type": "string", "enum": ["registration", "payments", "transcripts", "advising"]}}, ["service"])},
]


def _slim_route(r):
    return {k: r[k] for k in ("names", "minutes", "km", "time", "arrival", "night_minutes", "estimated", "notes", "expanded_astar", "expanded_dijkstra", "alternatives") if k in r}


class ToolRunner:
    def __init__(self, services):
        self.sv = services
        self.cat = Catalog(services)

    async def run(self, name, a):
        """Execute a tool; returns a JSON-able dict. Input errors come back as {'error': ...} for the model to fix."""
        try:
            await self.cat.load()
            fn = getattr(self, "t_" + name, None)
            if fn is None:
                return {"error": f"unknown tool {name}"}
            return await fn(a or {})
        except ServiceError as e:
            return {"error": str(e)}
        except RuntimeError as e:
            return {"error": f"temporarily unavailable: {e}"}

    async def t_list_catalog(self, a):
        k = a.get("kind")
        if k == "places":
            return {"places": [{"name": n["name"], "type": n["type"]} for n in self.cat.nodes.values()]}
        if k == "skills":
            return {"skills": [s["name"] for s in self.cat.skill_defs.values()]}
        if k == "roles":
            return {"roles": [r["name"] for r in self.cat.role_defs.values()]}
        if k == "symptoms":
            return await self.sv.get("health", "/meta")
        raise ServiceError("kind must be places, skills, roles or symptoms")

    def _t(self, a):
        return {k: a[k] for k in ("hour", "rain", "weekend") if k in a}

    async def t_find_route(self, a):
        r = await self.sv.call("trip", "/journey", {"from": self.cat.place(a.get("from")), "to": self.cat.place(a.get("to")),
                                                  "mode": a.get("mode", "time"), **self._t(a)})
        _keep("route", r)
        return _slim_route(r)

    async def t_plan_trip(self, a):
        r = await self.sv.call("trip", "/journey/plan", {"start": self.cat.place(a.get("start")),
                                                         "stops": [self.cat.place(s) for s in a.get("stops") or []],
                                                         "round_trip": bool(a.get("round_trip")), **self._t(a)})
        _keep("plan", r)
        return {k: v for k, v in r.items() if k not in ("geometry", "waypoints")}

    async def t_best_departure(self, a):
        r = await self.sv.call("trip", "/journey/departure", {"from": self.cat.place(a.get("from")), "to": self.cat.place(a.get("to")),
                                                              "rain": bool(a.get("rain")), "weekend": bool(a.get("weekend"))})
        return {k: v for k, v in r.items() if k not in ("geometry", "profile")}

    def _skills(self, a):
        ids = self.cat.skill_list(a.get("have"))
        _keep("skills", ids, merge=True)
        return ids

    async def t_learning_path(self, a):
        return await self.sv.call("career", "/path", {"have": self._skills(a), "role": self.cat.role(a.get("role"))})

    async def t_study_plan(self, a):
        return await self.sv.call("career", "/plan", {"have": self._skills(a), "weeks": a.get("weeks", 8)})

    async def t_match_jobs(self, a):
        r = await self.sv.call("career", "/match", {"have": self._skills(a), "years": a.get("years", 0),
                                                    "education": a.get("education", "bachelor")})
        keep = ("title", "city", "probability", "fit", "missing_names", "min_years", "education")
        return {"matches": [{k: m[k] for k in keep} for m in r["matches"][:8]]}

    async def t_analyze_cv(self, a):
        r = await self.sv.call("career", "/cv/analyze", {"text": a.get("text")})
        keep = ("title", "city", "probability", "fit", "missing_names")
        r["top_matches"] = [{k: m[k] for k in keep} for m in r["top_matches"][:6]]
        return r

    async def t_symptom_triage(self, a):
        body = {"symptoms": a.get("symptoms") or [], "age": a.get("age", "adult"), "days": a.get("days", 1)}
        if a.get("location"):
            body["location"] = self.cat.place(a["location"])
        return await self.sv.call("health", "/triage", body)

    async def t_nearest_facility(self, a):
        r = await self.sv.call("trip", "/journey/nearest", {"from": self.cat.place(a.get("from")), "types": a.get("types") or ["health"],
                                                    **self._t(a)})
        _keep("route", r)
        return _slim_route(r)

    async def t_queue_recommend(self, a):
        return await self.sv.call("queue", "/recommend", {"service": a.get("service")})
