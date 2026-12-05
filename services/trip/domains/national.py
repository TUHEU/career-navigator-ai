"""Trips across the whole of Cameroon.

Three layers are combined into one journey:

* road   - the national road graph between 49 towns (data/cameroon.json: real road length and shape from OpenStreetMap)
* local  - inside Yaoundé the existing road graph and traffic network (domains/trip.py)
* access - from a place (hotel, market, hospital, ...) to the nearest road node of its town: an estimate

Anything that is an estimate is flagged, so the interface can say what is measured and what is not.
"""
from __future__ import annotations

import itertools
import json
import math
from functools import lru_cache
from pathlib import Path

from core.optimize import ga_permutation
from core.search import astar
from core.text import normalize

from .trip import FREE_FLOW_KMH, ROAD_FACTOR, TripPlanner, fmt_hour, haversine

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ROAD_KMH_CAP = 55.0       # average intercity speed on Cameroonian national roads (OSRM is optimistic)
ROAD_KMH_FLOOR = 30.0     # below this OSRM is describing a track, not a road: use the floor
ESTIMATE_KMH = 45.0
RAIN_ROAD = 1.15          # rain slows intercity travel by about 15 % (assumption)
DARK_FROM, DARK_TO = 18.5, 5.5
HUB = "centre_ville"      # the Yaoundé road node that stands for "Yaoundé city centre"
CATEGORY_LABELS = {
    "attraction": "Attractions", "nature": "Nature & parks", "museum": "Museums", "market": "Markets", "restaurant": "Restaurants",
    "cafe": "Cafés", "bar": "Bars", "snack": "Snacks", "hotel": "Hotels", "education": "Education", "sports": "Sports",
    "entertainment": "Entertainment", "gaming": "Gaming", "supermarket": "Supermarkets", "administrative": "Administration",
    "health": "Health", "travel_agency": "Travel agencies", "transport": "Transport",
}


def _night_minutes(start, minutes):
    """Minutes of a trip (leaving at hour `start`) that fall between 18:30 and 05:30."""
    end = start + minutes / 60
    total = 0.0
    for d in range(int(start // 24) - 1, int(end // 24) + 1):
        total += max(0.0, min(end, d * 24 + 24 + DARK_TO) - max(start, d * 24 + DARK_FROM))
    return round(total * 60, 1)

class NationalPlanner:
    def __init__(self, local: TripPlanner):
        self.local = local
        roads = json.loads((DATA_DIR / "cameroon.json").read_text(encoding="utf-8"))
        self.cities = {c["id"]: c for c in roads["cities"]}
        self.adj = {c: {} for c in self.cities}
        self.road_list = []
        for r in roads["roads"]:
            est = r.get("source") == "estimate"
            if est or not r.get("osrm_min"):
                speed = ESTIMATE_KMH
            else:
                speed = max(ROAD_KMH_FLOOR, min(ROAD_KMH_CAP, r["km"] / (r["osrm_min"] / 60)))
            minutes = r["km"] / speed * 60
            fwd = {"km": r["km"], "minutes": minutes, "geometry": r["geometry"], "estimated": est}
            self.adj[r["a"]][r["b"]] = fwd
            self.adj[r["b"]][r["a"]] = {**fwd, "geometry": r["geometry"][::-1]}
            self.road_list.append({"a": r["a"], "b": r["b"], "km": r["km"], "minutes": round(minutes), "estimated": est, "geometry": r["geometry"]})
        places = json.loads((DATA_DIR / "places.json").read_text(encoding="utf-8"))["places"] if (DATA_DIR / "places.json").exists() else []
        self.places = {p["id"]: p for p in places}
        self._index = None
        self.landmarks = [i for i in local.order if local.nodes[i]["type"] == "landmark"]

    # ------------------------------------------------------------------ lookup
    def _entries(self):
        if self._index is None:
            rows = []
            for c in self.cities.values():
                rows.append({"id": "city:" + c["id"], "name": c["name"], "type": "city", "city": c["id"], "city_name": c["name"],
                             "category": "capital" if c["kind"] == "capital" else "town", "quartier": c["region"],
                             "lat": c["lat"], "lon": c["lon"], "popularity": 100 if c["kind"] == "capital" else 60,
                             "keys": [normalize(c["name"])] + [normalize(a) for a in c.get("aliases", [])]})
            for n in self.local.nodes.values():
                rows.append({"id": n["id"], "name": n["name"], "type": "landmark" if n["type"] == "landmark" else "facility", "city": "yaounde",
                             "city_name": "Yaoundé", "category": n["type"], "quartier": "Yaoundé", "lat": n["lat"], "lon": n["lon"], "popularity": 50,
                             "keys": [normalize(n["name"])] + [normalize(a) for a in n.get("aliases", [])]})
            for p in self.places.values():
                rows.append({"id": p["id"], "name": p["name"], "type": "place", "city": p["city"], "city_name": self.cities[p["city"]]["name"],
                             "category": p["category"], "quartier": p.get("quartier") or "", "lat": p["lat"], "lon": p["lng"],
                             "popularity": p.get("popularity", 35), "keys": [normalize(p["name"])], "source": p.get("source", "osm")})
            self._index = rows
        return self._index

    def search(self, q="", city=None, category=None, types=None, limit=12):
        q = normalize(q or "")
        rows = []
        for e in self._entries():
            if city and e["city"] != city:
                continue
            if category and e["category"] != category:
                continue
            if types and e["type"] not in types:
                continue
            if not q:
                score = e["popularity"] / 100
            else:
                best = 0.0
                for k in e["keys"]:
                    if k == q:
                        best = max(best, 3.0)
                    elif k.startswith(q):
                        best = max(best, 2.0)
                    elif any(w.startswith(q) for w in k.split()):
                        best = max(best, 1.5)
                    elif q in k:
                        best = max(best, 1.0)
                if not best:
                    continue
                score = best + e["popularity"] / 400 + (0.3 if e["type"] == "city" else 0)
            rows.append((score, e))
        rows.sort(key=lambda t: (-t[0], t[1]["name"]))
        return [{k: v for k, v in e.items() if k != "keys"} for _, e in rows[:limit]]

    def endpoint(self, ref):
        """Resolve an id or a name to a point: {id, name, type, city, lat, lon, anchor?}."""
        ref = str(ref or "").strip()
        if not ref:
            raise ValueError("Choose a starting point and a destination.")
        by_id = {e["id"]: e for e in self._entries()}
        e = by_id.get(ref) or by_id.get("city:" + ref)
        if e is None:
            hits = [x for x in self._entries() if normalize(ref) in x["keys"]]
            if not hits:
                try:
                    node = self.local.resolve(ref)
                    hits = [by_id[node]]
                except ValueError:
                    pass
            if len(hits) > 1:
                hits.sort(key=lambda x: (x["type"] != "city", -x["popularity"]))
            if not hits:
                raise ValueError(f"Unknown place: {ref!r}")
            e = hits[0]
        e = dict(e)
        if e["city"] == "yaounde":
            if e["type"] == "city":
                e["anchor"] = HUB
            elif e["id"] in self.local.nodes:
                e["anchor"] = e["id"]
            else:
                e["anchor"] = min(self.landmarks, key=lambda i: haversine(e["lat"], e["lon"], self.local.nodes[i]["lat"], self.local.nodes[i]["lon"]))
        return e

    def place(self, pid):
        p = self.places.get(pid)
        if not p:
            raise ValueError("Unknown place.")
        return {**p, "city_name": self.cities[p["city"]]["name"], "category_label": CATEGORY_LABELS.get(p["category"], p["category"].title())}

    def meta(self):
        counts = {}
        for p in self.places.values():
            counts.setdefault(p["city"], {}).setdefault(p["category"], 0)
            counts[p["city"]][p["category"]] += 1
        regions = {}
        for c in self.cities.values():
            regions.setdefault(c["region"], []).append(c["id"])
        return {
            "cities": [{"id": c["id"], "name": c["name"], "region": c["region"], "lat": c["lat"], "lon": c["lon"], "kind": c["kind"],
                        "places": sum(counts.get(c["id"], {}).values())} for c in self.cities.values()],
            "regions": regions,
            "categories": [{"id": k, "label": v} for k, v in CATEGORY_LABELS.items()],
            "place_counts": counts, "interests": sorted(self.INTERESTS),
            "roads": len(self.road_list), "places": len(self.places),
        }

    def network(self):
        return {"roads": [{k: r[k] for k in ("a", "b", "km", "minutes", "estimated", "geometry")} for r in self.road_list]}

    # ------------------------------------------------------------------ pieces
    @lru_cache(maxsize=4096)
    def _roads(self, a, b, mode, rain):
        """A* on the national graph (hour independent). Returns (city path, expanded A*, expanded Dijkstra)."""
        rain_f = RAIN_ROAD if rain else 1.0
        cost = (lambda r: r["km"]) if mode == "distance" else (lambda r: r["minutes"] * rain_f)
        cc = self.cities

        def hdist(s):
            d = haversine(cc[s]["lat"], cc[s]["lon"], cc[b]["lat"], cc[b]["lon"])
            return d if mode == "distance" else d / ROAD_KMH_CAP * 60

        def nbrs(s):
            return [(n, cost(r), None) for n, r in self.adj[s].items()]

        res = astar(a, lambda s: s == b, nbrs, hdist)
        if res is None:
            raise ValueError("No road connects these two towns in the dataset.")
        ref = astar(a, lambda s: s == b, nbrs)
        return tuple(res["path"]), res["expanded"], ref["expanded"]

    def _access(self, e, mult):
        """Leg between a Yaoundé place that is not a road node and its nearest road node (straight line x 1.3)."""
        if e["city"] != "yaounde" or e["type"] == "city" or e["id"] == e["anchor"]:
            return None
        hub = self.local.nodes[e["anchor"]]
        km = haversine(e["lat"], e["lon"], hub["lat"], hub["lon"]) * ROAD_FACTOR
        return {"kind": "access", "from": e["name"], "to": hub["name"], "km": round(km, 2), "free_flow_minutes": km / FREE_FLOW_KMH * 60,
                "minutes": km / FREE_FLOW_KMH * mult * 60, "estimated": True, "geometry": [[e["lon"], e["lat"]], [hub["lon"], hub["lat"]]]}
    def _local_leg(self, a, b, hour, rain, weekend, mode, mult):
        """Inside one town. Yaoundé uses the road graph; elsewhere a straight-line estimate."""
        if a["city"] == "yaounde" and b["city"] == "yaounde":
            segs = []
            first = self._access(a, mult)
            last = self._access(b, mult)
            if first:
                segs.append(first)
            if a["anchor"] != b["anchor"]:
                r = self.local.route(a["anchor"], b["anchor"], hour, rain, weekend, mode, compare=False)
                geo = [[self.local.nodes[p]["lon"], self.local.nodes[p]["lat"]] for p in r["path"]]
                segs.append({"kind": "local", "from": self.local.name(a["anchor"]), "to": self.local.name(b["anchor"]), "km": r["km"],
                             "free_flow_minutes": r["free_flow_minutes"], "minutes": r["minutes"], "estimated": False, "geometry": geo,
                             "via": r["names"], "expanded_astar": r["expanded_astar"]})
            if last:
                segs.append({**last, "from": last["to"], "to": last["from"], "geometry": last["geometry"][::-1]})
            return segs
        km = haversine(a["lat"], a["lon"], b["lat"], b["lon"]) * ROAD_FACTOR
        return [{"kind": "local", "from": a["name"], "to": b["name"], "km": round(km, 2), "free_flow_minutes": km / FREE_FLOW_KMH * 60,
                 "minutes": km / FREE_FLOW_KMH * mult * 60, "estimated": True, "geometry": [[a["lon"], a["lat"]], [b["lon"], b["lat"]]]}]

    def _hub(self, city_id):
        c = self.cities[city_id]
        e = {"id": "city:" + city_id, "name": c["name"], "type": "city", "city": city_id, "lat": c["lat"], "lon": c["lon"]}
        if city_id == "yaounde":
            e["anchor"] = HUB
        return e

    # ----------------------------------------------------------------- journey
    def journey(self, origin, dest, hour=8.0, rain=False, weekend=False, mode="time"):
        a, b = self.endpoint(origin), self.endpoint(dest)
        if a["id"] == b["id"]:
            raise ValueError("Choose two different places.")
        mult = self.local.traffic.multiplier(hour, rain, weekend)
        segs, ex_a, ex_d, cities = [], None, None, [a["city"]]
        if a["city"] == b["city"]:
            segs += self._local_leg(a, b, hour, rain, weekend, mode, mult)
        else:
            if a["type"] != "city":
                segs += self._local_leg(a, self._hub(a["city"]), hour, rain, weekend, mode, mult)
            path, ex_a, ex_d = self._roads(a["city"], b["city"], mode, bool(rain))
            cities = list(path)
            for x, y in zip(path, path[1:]):
                r = self.adj[x][y]
                f = RAIN_ROAD if rain else 1.0
                segs.append({"kind": "road", "from": self.cities[x]["name"], "to": self.cities[y]["name"], "km": r["km"],
                             "free_flow_minutes": r["minutes"], "minutes": r["minutes"] * f, "estimated": r["estimated"], "geometry": r["geometry"]})
            if b["type"] != "city":
                segs += self._local_leg(self._hub(b["city"]), b, hour, rain, weekend, mode, mult)
        km = sum(s["km"] for s in segs)
        minutes = sum(s["minutes"] for s in segs)
        free = sum(s["free_flow_minutes"] for s in segs)
        geometry = []
        for s in segs:
            for p in s["geometry"]:
                if not geometry or geometry[-1] != p:
                    geometry.append(p)
        waypoints = [{"name": a["name"], "lat": a["lat"], "lon": a["lon"], "kind": "start"}]
        waypoints += [{"name": self.cities[c]["name"], "lat": self.cities[c]["lat"], "lon": self.cities[c]["lon"], "kind": "town"}
                      for c in cities[1:-1]] if len(cities) > 2 else []
        waypoints.append({"name": b["name"], "lat": b["lat"], "lon": b["lon"], "kind": "end"})
        end_hour = hour + minutes / 60
        notes = []
        if any(s["kind"] == "road" for s in segs):
            notes.append(f"Intercity time assumes an average of about {int(ROAD_KMH_CAP)} km/h on national roads" + (" and 15 % longer in rain." if rain else "."))
        if any(s["estimated"] for s in segs):
            notes.append("Dashed parts are estimates (straight line x1.3), not measured roads.")
        if a["city"] != "yaounde" or b["city"] != "yaounde":
            if any(s["kind"] == "local" and s["estimated"] for s in segs):
                notes.append("Inside towns other than Yaoundé no street graph is loaded: local legs are estimates.")
        night = _night_minutes(hour, minutes)
        if night > 0:
            notes.append(f"About {round(night / 60, 1)} h of this trip falls between 18:30 and 05:30. Night driving on intercity roads is riskier.")
        return {
            "from": {k: a[k] for k in ("id", "name", "city", "lat", "lon")} | {"city_name": self.cities[a["city"]]["name"]},
            "to": {k: b[k] for k in ("id", "name", "city", "lat", "lon")} | {"city_name": self.cities[b["city"]]["name"]},
            "segments": [{k: v for k, v in s.items() if k != "geometry"} | {"minutes": round(s["minutes"], 1), "km": round(s["km"], 1),
                         "free_flow_minutes": round(s["free_flow_minutes"], 1)} for s in segs],
            "km": round(km, 1), "minutes": round(minutes, 1), "free_flow_minutes": round(free, 1),
            "multiplier": round(mult, 3), "hour": hour, "time": fmt_hour(hour), "arrival": fmt_hour(end_hour), "arrival_day": int(end_hour // 24),
            "rain": bool(rain), "weekend": bool(weekend), "mode": mode, "night_minutes": night,
            "cities": [self.cities[c]["name"] for c in cities], "names": [w["name"] for w in waypoints], "waypoints": waypoints, "geometry": geometry,
            "estimated": any(s["estimated"] for s in segs), "expanded_astar": ex_a, "expanded_dijkstra": ex_d, "notes": notes,
        }

    # ------------------------------------------------------------- departure
    def departure(self, origin, dest, rain=False, weekend=False, earliest=5.0, latest=22.0):
        if latest <= earliest:
            raise ValueError("The latest departure must be after the earliest one.")
        grid = [earliest + 0.25 * i for i in range(int((latest - earliest) / 0.25) + 1)]
        runs = [self.journey(origin, dest, h, rain, weekend) for h in grid]
        day = [r for r in runs if r["night_minutes"] == 0]
        pool = day or runs
        best = min(pool, key=lambda r: r["minutes"])
        profile = [{"hour": r["hour"], "minutes": r["minutes"], "night": r["night_minutes"] > 0} for r in runs if r["hour"] == int(r["hour"])]
        return {
            "from": best["from"], "to": best["to"], "km": best["km"], "free_flow_minutes": best["free_flow_minutes"],
            "best_hour": best["hour"], "best_time": best["time"], "best_minutes": best["minutes"], "arrival": best["arrival"],
            "arrival_day": best["arrival_day"], "worst_minutes": max(r["minutes"] for r in runs),
            "night_minutes": best["night_minutes"], "all_in_daylight": bool(day), "profile": profile,
            "scan_best_time": min(runs, key=lambda r: r["minutes"])["time"], "scan_best_minutes": min(r["minutes"] for r in runs),
            "evaluations": len(runs), "history": [], "method": "scan", "rain": bool(rain), "weekend": bool(weekend), "geometry": best["geometry"],
        }

    # ------------------------------------------------------------- stop order
    def plan(self, start, stops, hour=8.0, rain=False, weekend=False, round_trip=False, seed=0):
        s0 = self.endpoint(start)
        pts = []
        for s in stops:
            e = self.endpoint(s)
            if e["id"] != s0["id"] and all(e["id"] != p["id"] for p in pts):
                pts.append(e)
        if not pts:
            raise ValueError("Add at least one stop different from the start.")
        ids = [s0] + pts
        k = len(pts)
        legs = {(i, j): self.journey(a["id"], b["id"], hour, rain, weekend) for i, a in enumerate(ids) for j, b in enumerate(ids) if i != j}
        M = {key: leg["minutes"] for key, leg in legs.items()}

        def total(perm):
            seq = [0] + [p + 1 for p in perm]
            t = sum(M[(x, y)] for x, y in zip(seq, seq[1:]))
            return t + (M[(seq[-1], 0)] if round_trip else 0)

        left, cur, greedy = set(range(1, k + 1)), 0, []
        while left:
            nxt = min(left, key=lambda j: M[(cur, j)])
            greedy.append(nxt - 1)
            left.remove(nxt)
            cur = nxt
        given = list(range(k))
        ga = ga_permutation(k, total, pop_size=50, generations=80, seed=seed, seeds=[given, greedy])
        best = ga["best"]
        optimal = min(total(list(p)) for p in itertools.permutations(range(k))) if k <= 7 else None
        seq = [0] + [p + 1 for p in best] + ([0] if round_trip else [])
        out, geometry = [], []
        for x, y in zip(seq, seq[1:]):
            leg = legs[(x, y)]
            out.append({"from": ids[x]["id"], "to": ids[y]["id"], "from_name": ids[x]["name"], "to_name": ids[y]["name"], "minutes": leg["minutes"],
                        "km": leg["km"], "cities": leg["cities"], "estimated": leg["estimated"]})
            geometry += leg["geometry"]
        step = max(1, len(ga["history"]) // 40)
        return {
            "order": [ids[i]["id"] for i in seq], "order_names": [ids[i]["name"] for i in seq], "legs": out,
            "waypoints": [{"name": ids[i]["name"], "lat": ids[i]["lat"], "lon": ids[i]["lon"], "kind": "start" if n == 0 else "stop", "num": n}
                          for n, i in enumerate(seq)],
            "geometry": geometry, "km": round(sum(leg["km"] for leg in out), 1), "total_minutes": round(total(best), 1),
            "given_order_minutes": round(total(given), 1), "saved_minutes": round(total(given) - total(best), 1),
            "greedy_minutes": round(total(greedy), 1), "optimal_minutes": None if optimal is None else round(optimal, 1),
            "history": [round(v, 2) for v in ga["history"][::step]], "evaluations": ga["evaluations"], "hour": hour, "time": fmt_hour(hour),
            "round_trip": round_trip,
        }

    # ---------------------------------------------------------------- nearest
    def nearest(self, origin, types=None, hour=8.0, rain=False, weekend=False):
        """Closest health facility by travel time. `types`: any of health, hospital, clinic (default: all of them)."""
        a = self.endpoint(origin)
        want = set(types or ["health"])
        cats = set()
        for t in want:
            cats |= {"hospital", "clinic", "health"} if t == "health" else {t, "health"}
        pool = [e for e in self._entries() if e["category"] in cats and e["id"] != a["id"]]
        if not pool:
            raise ValueError("No place of that kind in the dataset.")
        same = [e for e in pool if e["city"] == a["city"]]
        pool = same or pool
        pool.sort(key=lambda e: haversine(a["lat"], a["lon"], e["lat"], e["lon"]))
        runs = []
        for e in pool[:5]:
            try:
                runs.append(self.journey(a["id"], e["id"], hour, rain, weekend))
            except ValueError:
                continue
        if not runs:
            raise ValueError("No route to a place of that kind.")
        runs.sort(key=lambda r: r["minutes"])
        best = runs[0]
        return {**best, "alternatives": [{"id": r["to"]["id"], "name": r["to"]["name"], "minutes": r["minutes"], "km": r["km"]} for r in runs],
                "same_town": bool(same)}

    # ============================================================== itineraries: route, order, recommendations
    def itinerary_route(self, stops, hour=9.0, rain=False):
        """Days, stops and the real travel between consecutive stops (the same journey planner as the Trips tab)."""
        ordered = sorted(enumerate(stops), key=lambda t: (t[1]["day"], t[0]))
        days, prev, geometry, warnings = {}, None, [], []
        total_km = total_min = total_night = 0.0
        for idx, s in ordered:
            leg = None
            if prev is not None and prev["place"] != s["place"]:
                try:
                    j = self.journey(prev["place"], s["place"], hour, rain, False)
                    leg = {"from": prev["name"], "to": s["name"], "km": j["km"], "minutes": j["minutes"], "cities": j["cities"],
                           "estimated": j["estimated"], "night_minutes": j["night_minutes"], "between_days": prev["day"] != s["day"]}
                    total_km += j["km"]
                    total_min += j["minutes"]
                    total_night += j["night_minutes"]
                    geometry += j["geometry"]
                except ValueError as e:
                    leg = {"from": prev["name"], "to": s["name"], "error": str(e), "between_days": prev["day"] != s["day"]}
                    warnings.append(f"No road route between {prev['name']} and {s['name']} in the data.")
            days.setdefault(s["day"], []).append({**s, "index": idx, "leg": leg})
            prev = s
        out_days = []
        for day in sorted(days):
            legs = [s["leg"] for s in days[day] if s["leg"] and "error" not in s["leg"] and not s["leg"]["between_days"]]
            out_days.append({"day": day, "stops": days[day], "km": round(sum(l["km"] for l in legs), 1), "minutes": round(sum(l["minutes"] for l in legs), 1)})
        for d in out_days:
            for s in d["stops"]:
                if s["leg"] and s["leg"].get("night_minutes", 0) > 0 and s["leg"]["minutes"] > 120:
                    warnings.append(f"Part of {s['leg']['from']} → {s['leg']['to']} is at night (between 18:30 and 05:30).")
        if any(s["leg"] and s["leg"].get("estimated") for d in out_days for s in d["stops"]):
            warnings.append("Some legs are estimates (straight line ×1.3), not measured roads.")
        waypoints = [{"name": s["name"], "lat": s["lat"], "lon": s["lon"], "kind": "start" if i == 0 else "stop", "num": i}
                     for i, (_, s) in enumerate(ordered)]
        return {"days": out_days, "km": round(total_km, 1), "minutes": round(total_min, 1), "night_minutes": round(total_night, 1),
                "stops": len(stops), "cities": list(dict.fromkeys(s["city_name"] or s["city"] for _, s in ordered)),
                "geometry": geometry, "waypoints": waypoints, "warnings": list(dict.fromkeys(warnings)), "departure": fmt_hour(hour)}

    def optimise_days(self, stops, hour=9.0, rain=False):
        """Reorder the stops of each day to minimise travel (the first stop of a day stays the start). Other days keep their order."""
        by_day, order = {}, []
        for i, s in enumerate(stops):
            by_day.setdefault(s["day"], []).append(i)
        new, saved = list(stops), 0.0
        for day, idxs in sorted(by_day.items()):
            ids = [stops[i]["place"] for i in idxs]
            if len(ids) < 3 or len(set(ids)) != len(ids):
                continue
            try:
                plan = self.plan(ids[0], ids[1:], hour, rain, False, False)
            except ValueError:
                continue
            pos = {stops[i]["place"]: i for i in idxs}
            seq = [pos[pid] for pid in plan["order"]]
            for slot, src in zip(idxs, seq):
                new[slot] = stops[src]
            saved += max(0.0, plan["saved_minutes"])
        return new, round(saved, 1)

    INTERESTS = {
        "food": {"restaurant", "cafe", "snack"}, "nature": {"nature"}, "shopping": {"market", "supermarket"},
        "culture": {"museum", "attraction", "entertainment"}, "history": {"museum", "attraction"}, "nightlife": {"bar", "entertainment"},
        "education": {"education"}, "hotel": {"hotel"}, "sports": {"sports"}, "family": {"entertainment", "nature", "attraction"},
        "relax": {"nature", "cafe"}, "photo": {"attraction", "nature"}, "hiking": {"nature", "sports"}, "local": {"market", "restaurant"},
        "events": {"entertainment"},
    }

    def recommend(self, interests, city=None, visited_categories=(), limit=8):
        """Score = 3 x interests + 1.5 x resemblance to the places of the user's own trips + 1 x popularity (each part 0..1)."""
        wanted = [i for i in dict.fromkeys(str(x).lower() for x in interests or []) if i in self.INTERESTS]
        counts = {}
        for c in visited_categories:
            counts[c] = counts.get(c, 0) + 1
        top = max(counts.values()) if counts else 0
        out = []
        for p in self.places.values():
            if city and p["city"] != city:
                continue
            tags = {str(t).lower() for t in p.get("tags", [])}
            matched = [i for i in wanted if i in tags or p["category"] in self.INTERESTS[i]]
            affinity = counts.get(p["category"], 0) / top if top else 0.0
            pop = min(1.0, max(0.0, p.get("popularity", 35) / 100))
            pref = min(1.0, len(matched) / 2)
            score = 3 * pref + 1.5 * affinity + pop
            reasons = []
            if matched:
                reasons.append("Matches your interests: " + ", ".join(matched))
            if affinity > 0:
                reasons.append(f"Like the {CATEGORY_LABELS.get(p['category'], p['category']).lower()} in your trips")
            if p.get("popularity", 0) >= 70:
                reasons.append("Popular with locals")
            if not reasons:
                continue
            out.append({"id": p["id"], "name": p["name"], "city": p["city"], "city_name": self.cities[p["city"]]["name"], "quartier": p.get("quartier", ""),
                        "category": p["category"], "category_label": CATEGORY_LABELS.get(p["category"], p["category"].title()),
                        "tags": p.get("tags", []), "avg_price_fcfa": p.get("avg_price_fcfa"), "best_time": p.get("best_time"),
                        "popularity": p.get("popularity"), "score": round(score / 5.5 * 100), "reasons": reasons,
                        "source": p.get("source", "osm")})
        out.sort(key=lambda r: (-r["score"], r["name"]))
        return {"results": out[:limit], "interests": wanted, "used_trips": bool(counts), "available": sorted(self.INTERESTS)}