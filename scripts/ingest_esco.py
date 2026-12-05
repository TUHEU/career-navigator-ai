#!/usr/bin/env python3
"""Merge the ESCO classification (EU, open licence, English/French) into the career dataset.

Download the CSV bundle for "ESCO dataset - v1.x - classification - en - csv" from
https://esco.ec.europa.eu/en/use-esco/download (needs a browser; this server cannot fetch it for you), unzip it, then:

  python scripts/ingest_esco.py --dir /path/to/ESCO_csv --isco 25,35,133 --max-roles 40
  RETRAIN=1 docker compose up --build        # or rebuild the career image

What it does
  * keeps occupations whose ISCO group starts with one of --isco (default: ICT roles)
  * a role's required skills = its ESSENTIAL skills, the 8 most widespread across ICT roles
  * 'related' skills = skills that co-occur in the same role
  * adds one synthetic posting per role built from its real essential/optional skills (ESCO has no job ads)
  * curated entries in career.json always win; ESCO entries get ids 'esco_<slug>'
Expected columns (ESCO v1.1/1.2): skills_en.csv(conceptUri, skillType, preferredLabel, altLabels),
occupations_en.csv(conceptUri, iscoGroup, preferredLabel, altLabels), occupationSkillRelations_en.csv(occupationUri, relationType, skillUri).
The script stops with a clear message if a column is missing instead of guessing.
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "services/career/data/career.json"


def norm(t):
    t = unicodedata.normalize("NFKD", str(t))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().replace("'", "")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+#]+", " ", t)).strip()


def slug(t):
    return re.sub(r"[^a-z0-9]+", "_", norm(t)).strip("_")[:40]


def read(path, need):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        missing = [c for c in need if c not in (rd.fieldnames or [])]
        if missing:
            sys.exit(f"{path.name}: missing column(s) {missing}; found {rd.fieldnames}")
        return list(rd)


def build(esco_dir, isco, max_roles, base):
    d = Path(esco_dir)
    skills = {r["conceptUri"]: r for r in read(d / "skills_en.csv", ["conceptUri", "preferredLabel", "altLabels"])}
    occ = [r for r in read(d / "occupations_en.csv", ["conceptUri", "iscoGroup", "preferredLabel", "altLabels"])
           if any(str(r["iscoGroup"]).startswith(p) for p in isco)]
    keep = {r["conceptUri"]: r for r in occ}
    ess, opt = defaultdict(list), defaultdict(list)
    for r in read(d / "occupationSkillRelations_en.csv", ["occupationUri", "relationType", "skillUri"]):
        if r["occupationUri"] in keep and r["skillUri"] in skills:
            (ess if r["relationType"].lower() == "essential" else opt)[r["occupationUri"]].append(r["skillUri"])
    occ = [o for o in occ if len(ess[o["conceptUri"]]) >= 3][:max_roles]
    if not occ:
        sys.exit("No occupations with enough essential skills for those ISCO prefixes.")
    freq = Counter(s for o in occ for s in set(ess[o["conceptUri"]]))
    existing = {}
    for sid, s in base["skills"].items():
        for a in [s["name"], *s["aliases"]]:
            existing[norm(a)] = sid
    uri2id = {}

    def sid_of(uri):
        if uri in uri2id:
            return uri2id[uri]
        s = skills[uri]
        key = norm(s["preferredLabel"])
        if key in existing:                                   # curated skill wins
            uri2id[uri] = existing[key]
            return existing[key]
        new = "esco_" + slug(s["preferredLabel"])
        if new not in base["skills"]:
            alts = [a.strip() for a in str(s.get("altLabels", "")).split("\n") if 2 < len(a.strip()) < 40][:4]
            base["skills"][new] = {"name": s["preferredLabel"], "weeks": 3, "prereqs": [], "related": [],
                                   "aliases": [s["preferredLabel"].lower(), *[a.lower() for a in alts]]}
        uri2id[uri] = new
        return new

    added_roles = added_jobs = 0
    for o in occ:
        top = [u for u, _ in sorted(((u, freq[u]) for u in set(ess[o["conceptUri"]])), key=lambda x: -x[1])][:8]
        req = [sid_of(u) for u in top]
        rid = "esco_" + slug(o["preferredLabel"])
        for s in req:                                          # co-occurrence -> related
            base["skills"][s]["related"] = sorted(set(base["skills"][s]["related"]) | (set(req) - {s}))[:8]
        base["roles"].setdefault(rid, {"name": o["preferredLabel"].title(), "required": req,
                                       "aliases": [o["preferredLabel"].lower(),
                                                   *[a.strip().lower() for a in str(o["altLabels"]).split("\n") if 2 < len(a.strip()) < 40][:3]]})
        nice = [sid_of(u) for u in opt[o["conceptUri"]][:4]]
        jid = "e_" + rid
        if not any(j["id"] == jid for j in base["jobs"]):
            base["jobs"].append({"id": jid, "title": o["preferredLabel"].title(), "city": "Remote", "required": req[:6],
                                 "nice": [s for s in nice if s not in req][:4], "min_years": 1, "education": "bachelor"})
            added_jobs += 1
        added_roles += 1
    base["_note"] = base.get("_note", "") + " ESCO-derived entries (esco_*) come from the ESCO classification (c) European Union."
    return added_roles, added_jobs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--isco", default="25,35,133", help="comma-separated ISCO prefixes")
    ap.add_argument("--max-roles", type=int, default=40)
    ap.add_argument("--data", default=str(DATA))
    a = ap.parse_args()
    path = Path(a.data)
    base = json.loads(path.read_text(encoding="utf-8"))
    r, j = build(a.dir, [p.strip() for p in a.isco.split(",")], a.max_roles, base)
    path.write_text(json.dumps(base, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"roles processed={r} new jobs={j} total skills={len(base['skills'])} roles={len(base['roles'])} jobs={len(base['jobs'])}")


if __name__ == "__main__":
    main()
