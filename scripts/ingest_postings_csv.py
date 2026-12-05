#!/usr/bin/env python3
"""Turn a job-postings CSV (any source: Kaggle LinkedIn/Indeed dumps, an export from your own platform) into
training postings for the career service.

  python scripts/ingest_postings_csv.py --csv postings.csv --title-col title --desc-col description \
         [--city-col location] [--max 5000] [--min-skills 2]
  # then retrain:  RETRAIN=1 ... (or rebuild the career image)

Skills are found with the same alias lexicon the CV analyser uses, so a posting only contributes the skills the
platform actually knows. Postings with fewer than --min-skills known skills are skipped (reported), duplicates
(same title + same skill set) are dropped. Experience/education are read from the text when stated.
Check the licence of your dataset before you ship models trained on it.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "services/career")]
from domains.cv import CvAnalyzer  # noqa: E402

DATA = ROOT / "services/career/data/career.json"


class _Lex:                                     # CvAnalyzer only needs .skills
    def __init__(self, skills):
        self.skills = skills


def build(rows, base, title_col, desc_col, city_col, max_n, min_skills):
    cv = CvAnalyzer(_Lex(base["skills"]))
    seen = {(j["title"].lower(), tuple(sorted(j["required"]))) for j in base["jobs"]}
    n_ok = skipped = dup = 0
    nxt = 1 + max([int(j["id"][1:]) for j in base["jobs"] if re.fullmatch(r"p\d+", j["id"])] or [0])
    for r in rows:
        if n_ok >= max_n:
            break
        title, text = (r.get(title_col) or "").strip(), (r.get(desc_col) or "").strip()
        if not title or not text:
            skipped += 1
            continue
        found, years, edu = cv.extract(text)
        if len(found) < min_skills:
            skipped += 1
            continue
        ordered = sorted(found, key=lambda s: -found[s])
        req, nice = ordered[:5], ordered[5:9]
        key = (title.lower(), tuple(sorted(req)))
        if key in seen:
            dup += 1
            continue
        seen.add(key)
        base["jobs"].append({"id": f"p{nxt}", "title": title[:80], "city": (r.get(city_col) or "Remote")[:40] if city_col else "Remote",
                             "required": req, "nice": nice, "min_years": min(years or 0, 10),
                             "education": "bachelor" if edu else "any"})
        nxt += 1
        n_ok += 1
    return n_ok, skipped, dup


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--title-col", default="title")
    ap.add_argument("--desc-col", default="description")
    ap.add_argument("--city-col")
    ap.add_argument("--max", type=int, default=5000)
    ap.add_argument("--min-skills", type=int, default=2)
    ap.add_argument("--data", default=str(DATA))
    a = ap.parse_args()
    csv.field_size_limit(10_000_000)
    with open(a.csv, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        for c in (a.title_col, a.desc_col):
            if c not in (rd.fieldnames or []):
                sys.exit(f"column '{c}' not in CSV; found {rd.fieldnames}")
        rows = list(rd)
    path = Path(a.data)
    base = json.loads(path.read_text(encoding="utf-8"))
    ok, sk, dup = build(rows, base, a.title_col, a.desc_col, a.city_col, a.max, a.min_skills)
    path.write_text(json.dumps(base, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"added={ok} skipped(no/too few known skills)={sk} duplicates={dup} total jobs={len(base['jobs'])}")


if __name__ == "__main__":
    main()
