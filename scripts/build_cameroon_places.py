"""Build services/trip/data/places.json: places to go to, across Cameroon.

* Yaoundé: the curated list in services/trip/data/yaounde_places.json (156 places with descriptions, prices, tags).
* Every other city: names and coordinates from OpenStreetMap through Nominatim (hospitals, hotels, markets, ...).
  No description is invented: OSM places carry a name, a category and a position only.

Needs internet; the trip service only reads the JSON this writes. Nominatim asks for at most one request per second.

    python scripts/build_cameroon_places.py
"""
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "services" / "trip" / "data"
UA = {"User-Agent": "career-navigator-build/1.0 (educational project)"}
HALF = 0.11          # degrees around the city centre (about 12 km)
PER_QUERY = 8

# (nominatim text query, our category, accepted OSM classes)
QUERIES = [
    ("hospital", "health", {"amenity", "healthcare"}),
    ("hotel", "hotel", {"tourism"}),
    ("restaurant", "restaurant", {"amenity"}),
    ("marché", "market", {"amenity", "shop", "landuse"}),
    ("université", "education", {"amenity"}),
    ("musée", "museum", {"tourism"}),
    ("stade", "sports", {"leisure"}),
    ("gare routière", "transport", {"amenity", "public_transport", "highway", "railway"}),
    ("parc", "nature", {"leisure", "tourism", "natural"}),
    ("cathédrale", "attraction", {"amenity", "building", "historic", "tourism"}),
    ("monument", "attraction", {"historic", "tourism", "man_made"}),
    ("supermarché", "supermarket", {"shop"}),
]
# the cities that get a place list: regional capitals + the larger towns of the road graph
CITIES = ["yaounde", "douala", "bafoussam", "bamenda", "buea", "ebolowa", "bertoua", "ngaoundere", "garoua", "maroua",
          "limbe", "kribi", "edea", "kumba", "dschang", "foumban", "nkongsamba", "kousseri"]


def nominatim(q, lat, lon):
    box = f"{lon - HALF},{lat + HALF},{lon + HALF},{lat - HALF}"
    params = {"q": q, "format": "jsonv2", "limit": 20, "countrycodes": "cm", "viewbox": box, "bounded": 1}
    req = urllib.request.Request("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params), headers=UA)
    for n in range(3):
        try:
            return json.loads(urllib.request.urlopen(req, timeout=40).read())
        except Exception as e:
            print("   retry", n + 1, str(e)[:60])
            time.sleep(3 * (n + 1))
    return []


def assign_to_nearest_town(places, cities):
    """Neighbouring towns (Buea/Limbé) have overlapping search areas: keep each OSM object once, in the nearest town."""
    best = {}
    for p in places:
        d = math.hypot(p["lat"] - cities[p["city"]]["lat"], p["lng"] - cities[p["city"]]["lon"])
        if p["id"] not in best or d < best[p["id"]][0]:
            best[p["id"]] = (d, p)
    keep = {id(v[1]) for v in best.values()}
    return [p for p in places if id(p) in keep]


def main():
    roads = json.loads((DATA / "cameroon.json").read_text(encoding="utf-8"))
    cities = {c["id"]: c for c in roads["cities"]}
    out, seen = [], set()
    # curated Yaoundé list (private contributor fields are dropped)
    yde = json.loads((DATA / "yaounde_places.json").read_text(encoding="utf-8"))
    for p in yde:
        out.append({k: v for k, v in p.items() if not k.startswith("submitted_")} | {"city": "yaounde", "source": "curated"})
        seen.add(("yaounde", p["name"].lower()))
    for cid in CITIES:
        c = cities[cid]
        got = 0
        for q, cat, classes in QUERIES:
            rows = nominatim(q, c["lat"], c["lon"])
            time.sleep(1.1)
            n = 0
            for r in rows:
                name = (r.get("name") or "").strip()
                if not name or r.get("category") not in classes or (cid, name.lower()) in seen:
                    continue
                if cid == "yaounde" and any(math.hypot(float(r["lat"]) - p["lat"], float(r["lon"]) - p["lng"]) < 0.0004 for p in yde):
                    continue
                seen.add((cid, name.lower()))
                out.append({"id": f"osm{r['osm_type'][0]}{r['osm_id']}", "name": name, "city": cid, "quartier": c["name"], "category": cat,
                            "lat": round(float(r["lat"]), 5), "lng": round(float(r["lon"]), 5), "source": "osm"})
                n += 1
                if n >= PER_QUERY:
                    break
            got += n
        print(f"{c['name']:<12} {got:3d} places")
    out = assign_to_nearest_town(out, cities)
    res = {"_note": "Yaoundé: curated list. Other places: © OpenStreetMap contributors (ODbL) via Nominatim: name, category and position only.",
           "places": out}
    (DATA / "places.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote places.json: {len(out)} places")


if __name__ == "__main__":
    main()
