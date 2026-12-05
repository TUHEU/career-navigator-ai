"""Build services/trip/data/cameroon.json: the national city graph with real road distances and geometry.

Run once (needs internet). The trip service itself never calls out: it only reads the JSON this script writes.
Road distance and geometry come from OpenStreetMap through the public OSRM demo server (ODbL attribution applies).

    python scripts/build_cameroon_roads.py            # rebuild
    python scripts/build_cameroon_roads.py --check    # only report suspicious edges
"""
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "services" / "trip" / "data" / "cameroon.json"
OSRM = "https://router.project-osrm.org/route/v1/driving/{a};{b}?overview=full&geometries=geojson"

# id, name, region, lat, lon, kind (capital = regional capital), aliases
CITIES = [
    ("yaounde", "Yaoundé", "Centre", 3.8667, 11.5167, "capital", ["yaounde", "yde"]),
    ("douala", "Douala", "Littoral", 4.0511, 9.7679, "capital", ["douala", "dla"]),
    ("bafoussam", "Bafoussam", "West", 5.4667, 10.4167, "capital", ["bafoussam"]),
    ("bamenda", "Bamenda", "North-West", 5.9597, 10.1459, "capital", ["bamenda"]),
    ("buea", "Buea", "South-West", 4.1527, 9.2430, "capital", ["buea"]),
    ("ebolowa", "Ebolowa", "South", 2.9000, 11.1500, "capital", ["ebolowa"]),
    ("bertoua", "Bertoua", "East", 4.5833, 13.6833, "capital", ["bertoua"]),
    ("ngaoundere", "Ngaoundéré", "Adamawa", 7.3167, 13.5833, "capital", ["ngaoundere"]),
    ("garoua", "Garoua", "North", 9.3000, 13.4000, "capital", ["garoua"]),
    ("maroua", "Maroua", "Far North", 10.5953, 14.3157, "capital", ["maroua"]),
    ("limbe", "Limbé", "South-West", 4.0167, 9.2000, "town", ["limbe", "victoria"]),
    ("kribi", "Kribi", "South", 2.9500, 9.9167, "town", ["kribi"]),
    ("edea", "Edéa", "Littoral", 3.8000, 10.1333, "town", ["edea"]),
    ("eseka", "Eséka", "Centre", 3.6500, 10.7667, "town", ["eseka"]),
    ("mbalmayo", "Mbalmayo", "Centre", 3.5167, 11.5000, "town", ["mbalmayo"]),
    ("obala", "Obala", "Centre", 4.1667, 11.5333, "town", ["obala"]),
    ("bafia", "Bafia", "Centre", 4.7500, 11.2333, "town", ["bafia"]),
    ("ntui", "Ntui", "Centre", 4.4333, 11.6333, "town", ["ntui"]),
    ("akonolinga", "Akonolinga", "Centre", 3.7667, 12.2500, "town", ["akonolinga"]),
    ("yoko", "Yoko", "Centre", 5.5333, 12.3167, "town", ["yoko"]),
    ("nanga_eboko", "Nanga-Eboko", "Centre", 4.6833, 12.3667, "town", ["nanga eboko", "nanga-eboko"]),
    ("sangmelima", "Sangmélima", "South", 2.9333, 11.9833, "town", ["sangmelima"]),
    ("ambam", "Ambam", "South", 2.3833, 11.2833, "town", ["ambam"]),
    ("kumba", "Kumba", "South-West", 4.6333, 9.4333, "town", ["kumba"]),
    ("tiko", "Tiko", "South-West", 4.0833, 9.3667, "town", ["tiko"]),
    ("mamfe", "Mamfe", "South-West", 5.7667, 9.2833, "town", ["mamfe"]),
    ("mbanga", "Mbanga", "Littoral", 4.5000, 9.5667, "town", ["mbanga"]),
    ("loum", "Loum", "Littoral", 4.7167, 9.7333, "town", ["loum"]),
    ("nkongsamba", "Nkongsamba", "Littoral", 4.9500, 9.9333, "town", ["nkongsamba"]),
    ("bafang", "Bafang", "West", 5.1667, 10.1833, "town", ["bafang"]),
    ("dschang", "Dschang", "West", 5.4433, 10.0533, "town", ["dschang"]),
    ("mbouda", "Mbouda", "West", 5.6333, 10.2500, "town", ["mbouda"]),
    ("foumban", "Foumban", "West", 5.7167, 10.9000, "town", ["foumban"]),
    ("bangante", "Bangangté", "West", 5.1500, 10.5167, "town", ["bangangte"]),
    ("kumbo", "Kumbo", "North-West", 6.2000, 10.6833, "town", ["kumbo"]),
    ("wum", "Wum", "North-West", 6.3833, 10.0667, "town", ["wum"]),
    ("batouri", "Batouri", "East", 4.4333, 14.3667, "town", ["batouri"]),
    ("abong_mbang", "Abong-Mbang", "East", 3.9833, 13.1833, "town", ["abong mbang", "abong-mbang"]),
    ("yokadouma", "Yokadouma", "East", 3.5167, 15.0500, "town", ["yokadouma"]),
    ("garoua_boulai", "Garoua-Boulaï", "East", 5.8833, 14.5500, "town", ["garoua boulai", "garoua-boulai"]),
    ("meiganga", "Meiganga", "Adamawa", 6.5167, 14.3667, "town", ["meiganga"]),
    ("tibati", "Tibati", "Adamawa", 6.4667, 12.6333, "town", ["tibati"]),
    ("banyo", "Banyo", "Adamawa", 6.7500, 11.8167, "town", ["banyo"]),
    ("guider", "Guider", "North", 9.9333, 13.9500, "town", ["guider"]),
    ("poli", "Poli", "North", 8.4833, 13.2333, "town", ["poli"]),
    ("mokolo", "Mokolo", "Far North", 10.7333, 13.8000, "town", ["mokolo"]),
    ("yagoua", "Yagoua", "Far North", 10.3333, 15.2333, "town", ["yagoua"]),
    ("mora", "Mora", "Far North", 11.0500, 14.1500, "town", ["mora"]),
    ("kousseri", "Kousséri", "Far North", 12.0833, 15.0333, "town", ["kousseri"]),
]

# Candidate direct road links; the script keeps only those whose real road does not simply pass through a third town.
LINKS = [
    ("yaounde", "douala"), ("yaounde", "bafoussam"), ("douala", "bafoussam"),
    ("yaounde", "mbalmayo"), ("mbalmayo", "ebolowa"), ("ebolowa", "ambam"), ("mbalmayo", "sangmelima"), ("ebolowa", "sangmelima"),
    ("ebolowa", "kribi"), ("kribi", "edea"), ("yaounde", "eseka"), ("eseka", "edea"), ("edea", "douala"), ("kribi", "eseka"),
    ("yaounde", "obala"), ("obala", "ntui"), ("ntui", "yoko"), ("yoko", "tibati"), ("tibati", "ngaoundere"), ("yaounde", "bafia"), ("bafia", "ntui"),
    ("bafia", "bangante"), ("bafia", "bafoussam"), ("obala", "bafia"),
    ("douala", "mbanga"), ("mbanga", "loum"), ("loum", "nkongsamba"), ("nkongsamba", "bafang"), ("bafang", "bafoussam"),
    ("bafang", "dschang"), ("dschang", "bafoussam"), ("bangante", "bafoussam"), ("bangante", "douala"), ("bafoussam", "mbouda"),
    ("mbouda", "bamenda"), ("bafoussam", "bamenda"), ("bafoussam", "foumban"), ("foumban", "banyo"), ("banyo", "tibati"),
    ("bamenda", "wum"), ("bamenda", "kumbo"), ("kumbo", "foumban"),
    ("douala", "tiko"), ("tiko", "buea"), ("tiko", "limbe"), ("buea", "limbe"), ("douala", "buea"), ("mbanga", "kumba"),
    ("kumba", "buea"), ("kumba", "mamfe"), ("mamfe", "bamenda"), ("kumba", "nkongsamba"),
    ("yaounde", "akonolinga"), ("akonolinga", "abong_mbang"), ("abong_mbang", "bertoua"), ("yaounde", "nanga_eboko"),
    ("nanga_eboko", "bertoua"), ("akonolinga", "nanga_eboko"), ("obala", "nanga_eboko"), ("bertoua", "batouri"), ("batouri", "yokadouma"), ("bertoua", "yokadouma"),
    ("bertoua", "garoua_boulai"), ("batouri", "garoua_boulai"), ("garoua_boulai", "meiganga"), ("meiganga", "ngaoundere"),
    ("bertoua", "ngaoundere"), ("sangmelima", "akonolinga"), ("sangmelima", "abong_mbang"),
    ("ngaoundere", "garoua"), ("ngaoundere", "poli"), ("poli", "garoua"), ("garoua", "guider"), ("guider", "maroua"), ("garoua", "maroua"),
    ("maroua", "mokolo"), ("maroua", "mora"), ("mora", "kousseri"), ("maroua", "kousseri"), ("maroua", "yagoua"), ("yagoua", "kousseri"),
    ("garoua", "yagoua"), ("tibati", "meiganga"),
]
# Roads that exist but that OSM/OSRM cannot route properly: kept as straight-line estimates (x1.3), drawn dashed on the map.
ESTIMATED = {tuple(sorted(p)) for p in [("bertoua", "batouri"), ("ntui", "yoko"), ("yoko", "tibati"), ("mbanga", "kumba")]}
THROUGH_KM = 6.0 
KEEP = {tuple(sorted(p)) for p in [("yaounde", "douala"), ("yaounde", "bafoussam"), ("douala", "bafoussam")]}   # national highways: always kept        # an edge is dropped when its road passes this close to a third town that is itself linked
MAX_DETOUR = 1.9         # road length / straight line: above this the link is not a real direct road


def haversine(a, b):
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    dp, dl = p2 - p1, math.radians(b[0] - a[0])
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def simplify(points, tol=0.0015):
    """Douglas-Peucker on lon/lat (tolerance in degrees, about 160 m)."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        s, e = stack.pop()
        (x1, y1), (x2, y2) = points[s], points[e]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy) or 1e-12
        far, idx = 0.0, None
        for i in range(s + 1, e):
            d = abs(dy * (points[i][0] - x1) - dx * (points[i][1] - y1)) / norm
            if d > far:
                far, idx = d, i
        if idx is not None and far > tol:
            keep[idx] = True
            stack += [(s, idx), (idx, e)]
    return [p for p, k in zip(points, keep) if k]


def fetch(a, b, tries=3):
    url = OSRM.format(a=f"{a[1]},{a[0]}", b=f"{b[1]},{b[0]}")
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "career-navigator-build/1.0"})
            data = json.loads(urllib.request.urlopen(req, timeout=60).read())
            if data.get("code") == "Ok":
                return data["routes"][0]
        except Exception as e:                       # network hiccup: retry politely
            print("   retry", n + 1, str(e)[:60])
        time.sleep(2 + 2 * n)
    return None


def main():
    city = {c[0]: c for c in CITIES}
    pos = {k: (v[4], v[3]) for k, v in city.items()}
    roads, dropped = {}, []

    def estimate(a, b):
        km = haversine(pos[a], pos[b]) * 1.3
        print(f"{a:>14} - {b:<14} {km:7.1f} km   estimate (no usable OSM route)")
        return {"a": a, "b": b, "km": round(km, 1), "osrm_min": None, "geometry": [pos[a], pos[b]], "source": "estimate"}

    for a, b in LINKS:
        key = tuple(sorted((a, b)))
        if key in roads or a == b:
            continue
        r = fetch((city[a][3], city[a][4]), (city[b][3], city[b][4]))
        time.sleep(0.6)
        if not r:
            if key in ESTIMATED:
                roads[key] = estimate(a, b)
            else:
                dropped.append((a, b, "no route"))
            continue
        km = r["distance"] / 1000
        geom = [(round(x, 5), round(y, 5)) for x, y in r["geometry"]["coordinates"]]
        straight = haversine(pos[a], pos[b])
        if km / max(straight, 0.1) > MAX_DETOUR:
            if key in ESTIMATED:
                roads[key] = estimate(a, b)
            else:
                dropped.append((a, b, f"detour x{km / straight:.2f}"))
            continue
        roads[key] = {"a": a, "b": b, "km": round(km, 1), "osrm_min": round(r["duration"] / 60, 1), "geometry": geom}
        print(f"{a:>14} - {b:<14} {km:7.1f} km   osrm {r['duration'] / 3600:5.1f} h")

    # drop an edge when it just runs through another town that already connects to both ends
    def passes_near(edge, other):
        px = pos[other]
        return min(haversine(px, p) for p in edge["geometry"]) < THROUGH_KM

    linked = {}
    for e in roads.values():
        linked.setdefault(e["a"], set()).add(e["b"])
        linked.setdefault(e["b"], set()).add(e["a"])
    final = []
    for e in sorted(roads.values(), key=lambda x: -x["km"]):
        via = [c for c in city if c not in (e["a"], e["b"]) and c in linked.get(e["a"], ()) | linked.get(e["b"], ()) and passes_near(e, c)]
        if via and tuple(sorted((e["a"], e["b"]))) not in KEEP:
            dropped.append((e["a"], e["b"], "passes through " + ", ".join(via)))
            linked[e["a"]].discard(e["b"])
            linked[e["b"]].discard(e["a"])
            continue
        final.append(e)
    # make sure every town is reachable from Yaoundé
    seen, todo = {"yaounde"}, ["yaounde"]
    while todo:
        x = todo.pop()
        for y in linked.get(x, ()):
            if y not in seen:
                seen.add(y)
                todo.append(y)
    lost = [c for c in city if c not in seen]
    print("\nDropped:", *[f"{a}-{b} ({why})" for a, b, why in dropped], sep="\n  ")
    print("\nUnreachable from Yaoundé:", lost or "none")
    if "--check" in sys.argv:
        return
    if lost:
        raise SystemExit("Some towns are disconnected; fix LINKS before saving.")
    out = {
        "_note": "National road graph. Road length and geometry: © OpenStreetMap contributors (ODbL) via OSRM. "
                 "Travel time is an estimate: free-flow speed is capped for Cameroonian intercity roads.",
        "cities": [{"id": c[0], "name": c[1], "region": c[2], "lat": c[3], "lon": c[4], "kind": c[5], "aliases": c[6]} for c in CITIES],
        "roads": [{**e, "source": e.get("source", "osm"), "geometry": [[x, y] for x, y in simplify([tuple(p) for p in e["geometry"]])]}
                  for e in sorted(final, key=lambda x: (x["a"], x["b"]))],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"\nWrote {OUT} ({OUT.stat().st_size // 1024} KB): {len(out['cities'])} cities, {len(out['roads'])} roads")


if __name__ == "__main__":
    main()
