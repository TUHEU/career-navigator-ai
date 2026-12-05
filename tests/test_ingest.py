"""Tests for the dataset ingest scripts, using tiny hand-made files in the official column layouts."""
import copy
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
BASE = json.loads((ROOT / "services/career/data/career.json").read_text(encoding="utf-8"))


def w(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        cw = csv.writer(f)
        cw.writerow(header)
        cw.writerows(rows)


def test_esco_ingest(tmp_path):
    import ingest_esco
    w(tmp_path / "skills_en.csv", ["conceptUri", "skillType", "preferredLabel", "altLabels"],
      [["s1", "skill", "Python", ""], ["s2", "skill", "Use version control", "git usage\nversion control"],
       ["s3", "skill", "Design software architecture", "software architecture design"], ["s4", "skill", "Apply test automation", ""],
       ["s5", "skill", "Manage cloud data", ""], ["s6", "skill", "Cook pasta", ""]])
    w(tmp_path / "occupations_en.csv", ["conceptUri", "iscoGroup", "preferredLabel", "altLabels"],
      [["o1", "2512", "software developer", "programmer\ncoder"], ["o2", "2519", "software tester", ""],
       ["o3", "5120", "cook", ""]])
    rel = [["o1", "essential", "skill", s] for s in ("s1", "s2", "s3")] + [["o1", "optional", "skill", "s4"]] + \
          [["o2", "essential", "skill", s] for s in ("s2", "s4", "s3")] + [["o3", "essential", "skill", s] for s in ("s6", "s6", "s6")]
    w(tmp_path / "occupationSkillRelations_en.csv", ["occupationUri", "relationType", "skillType", "skillUri"], rel)
    base = copy.deepcopy(BASE)
    r, j = ingest_esco.build(tmp_path, ["25"], 10, base)
    assert (r, j) == (2, 2)
    assert "python" in base["roles"]["esco_software_developer"]["required"]            # mapped onto curated skill
    assert any(k.startswith("esco_use_version_control") for k in base["skills"])
    assert "esco_cook" not in base["roles"]                                              # non-ICT filtered out
    ids = set(base["skills"])
    for role in base["roles"].values():
        assert set(role["required"]) <= ids
    for job in base["jobs"]:
        assert set(job["required"] + job["nice"]) <= ids
    assert r == 2 and ingest_esco.build(tmp_path, ["25"], 10, base)[1] == 0            # idempotent for jobs


def test_esco_missing_column_stops_clearly(tmp_path):
    import pytest
    import ingest_esco
    w(tmp_path / "skills_en.csv", ["uri", "label"], [["a", "b"]])
    for n in ("occupations_en.csv", "occupationSkillRelations_en.csv"):
        w(tmp_path / n, ["x"], [])
    with pytest.raises(SystemExit) as e:
        ingest_esco.build(tmp_path, ["25"], 5, copy.deepcopy(BASE))
    assert "missing column" in str(e.value)


def test_postings_csv_ingest(tmp_path):
    f = tmp_path / "p.csv"
    w(f, ["title", "description", "loc"],
      [["Backend Engineer", "We need 3+ years of Python, Docker, PostgreSQL and REST API. Bachelor degree.", "Douala"],
       ["Backend Engineer", "We need 3+ years of Python, Docker, PostgreSQL and REST API. Bachelor degree.", "Douala"],
       ["Barista", "Make coffee and smile.", "Yaounde"], ["", "python docker", "x"],
       ["Mobile Dev", "Flutter and Dart, Git. 1 year experience.", "Remote"]])
    out = tmp_path / "career.json"
    out.write_text(json.dumps(BASE), encoding="utf-8")
    p = subprocess.run([sys.executable, str(ROOT / "scripts/ingest_postings_csv.py"), "--csv", str(f), "--city-col", "loc",
                        "--data", str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert "added=2" in p.stdout and "duplicates=1" in p.stdout
    d = json.loads(out.read_text(encoding="utf-8"))
    mine = [j for j in d["jobs"] if j["id"].startswith("p")]
    be = next(j for j in mine if j["title"] == "Backend Engineer")
    assert {"python", "docker", "postgresql"} <= set(be["required"]) and be["min_years"] == 3 and be["city"] == "Douala"
    assert be["education"] == "bachelor"


def test_postings_csv_bad_column(tmp_path):
    f = tmp_path / "p.csv"
    w(f, ["a", "b"], [["x", "y"]])
    p = subprocess.run([sys.executable, str(ROOT / "scripts/ingest_postings_csv.py"), "--csv", str(f)], capture_output=True, text=True)
    assert p.returncode != 0 and "not in CSV" in (p.stderr + p.stdout)
