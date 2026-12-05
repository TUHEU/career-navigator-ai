import json
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as svc

DATA = json.loads((Path(svc.__file__).parent / "data" / "career.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def client():
    with tempfile.TemporaryDirectory() as d:
        yield TestClient(svc.create_app(d, True))


def test_taxonomy_is_consistent():
    ids = set(DATA["skills"])
    for s in DATA["skills"].values():
        assert set(s["prereqs"]) <= ids and set(s["related"]) <= ids
    for r in DATA["roles"].values():
        assert set(r["required"]) <= ids
    for j in DATA["jobs"]:
        assert set(j["required"] + j["nice"]) <= ids and j["required"]
    assert len(DATA["skills"]) >= 60 and len(DATA["jobs"]) >= 40


def test_match_prefers_the_right_jobs(client):
    r = client.post("/match", json={"have": ["flutter", "dart", "git", "rest_api"], "years": 1}).json()
    top = [m["title"] for m in r["matches"][:3]]
    assert any("Flutter" in t or "Mobile" in t for t in top)
    nothing = client.post("/match", json={"have": [], "years": 0}).json()["matches"][0]
    assert nothing["probability"] < 0.5


def test_more_skills_never_hurts_much(client):
    base = {m["id"]: m["probability"] for m in client.post("/match", json={"have": ["python"], "years": 2}).json()["matches"]}
    more = {m["id"]: m["probability"] for m in client.post("/match", json={"have": ["python", "sql", "rest_api", "git", "flask"], "years": 2}).json()["matches"]}
    better = sum(more[k] >= base[k] - 0.05 for k in base)
    assert better >= 0.9 * len(base)


def test_path_orders_prerequisites(client):
    r = client.post("/path", json={"have": [], "role": "erp_developer"}).json()
    order = [s["skill"] for s in r["steps"]]
    for sid in order:
        for pre in DATA["skills"][sid]["prereqs"]:
            assert order.index(pre) < order.index(sid)
    assert "odoo" in order and r["total_weeks"] <= r["naive_weeks"] + 1e-6


def test_study_plan_respects_budget(client):
    r = client.post("/plan", json={"have": ["python"], "weeks": 6}).json()
    assert r["used_weeks"] <= 6 + 1e-6


def test_cv_analysis(client):
    cv = ("Bachelor of Science in Computer Science. 3 years of experience. Built REST API services in Python and "
          "FastAPI, deployed with Docker on Linux, PostgreSQL, Git. Odoo modules.")
    r = client.post("/cv/analyze", json={"text": cv}).json()
    ids = {s["id"] for s in r["skills"]}
    assert {"python", "fastapi", "docker", "linux", "postgresql", "git", "odoo", "rest_api"} <= ids
    assert r["years"] == 3 and r["education"] == "bachelor" and not r["assumptions"]
    assert r["top_matches"][0]["probability"] >= r["top_matches"][-1]["probability"]
    # user-supplied values override detection
    assert client.post("/cv/analyze", json={"text": cv, "years": 0, "education": "master"}).json()["education"] == "master"


def test_cv_edge_cases(client):
    assert client.post("/cv/analyze", json={"text": "hi"}).status_code == 400
    assert client.post("/cv/analyze", json={"text": "lorem ipsum dolor sit amet consectetur adipiscing"}).status_code == 400
    r = client.post("/cv/analyze", json={"text": "I enjoy Python and teamwork on small projects every day."}).json()
    assert any("assumed" in a for a in r["assumptions"])
    fr = client.post("/cv/analyze", json={"text": "Licence en informatique, 4 ans d'experience en Python, SQL et Docker."}).json()
    assert fr["years"] == 4 and fr["education"] == "bachelor"


def cv_skills(client, text):
    r = client.post("/cv/analyze", json={"text": text}).json()
    return {s["id"] for s in r["skills"] if not s["implied"]}, r


def test_cv_does_not_invent_skills_or_degrees(client):
    # "rest", "Go to market", "Scrum Master", "Ingenieur logiciel" and a driving licence are not skills / degrees
    ids, r = cv_skills(client, "I enjoy the rest of life. Go to market strategy. Scrum Master and Excel user. "
                               "Ingenieur logiciel, 3 ans. Driving license B.")
    assert "rest_api" not in ids and "golang" not in ids and r["education_detected"] is None
    assert {"agile_scrum", "excel"} <= ids


def test_cv_finds_tools_and_french_terms_and_aws_azure(client):
    ids, _ = cv_skills(client, "Built REST services in Node and Next.js with TypeScript; AWS and Azure DevOps; "
                               "TensorFlow, Tableau, Jira; reseaux, securite informatique, apprentissage automatique; C#.")
    assert {"rest_api", "nodejs", "nextjs", "typescript", "aws", "azure", "deep_learning", "data_visualization",
            "agile_scrum", "networking", "cybersecurity_basics", "machine_learning", "csharp"} <= ids
    assert "javascript" not in ids                     # "Next.js" must not also count as the word "js"


def test_cv_implied_prerequisites_are_flagged(client):
    _, r = cv_skills(client, "Five years building Next.js sites. Bachelor degree.")
    by = {s["id"]: s for s in r["skills"]}
    assert by["react"]["implied"] and by["react"]["mentions"] == 0
    assert not by["nextjs"]["implied"]


def test_cv_upload_text_and_limits(client):
    txt = b"Python developer with 2 years of experience in Flask, MySQL and Git."
    assert client.post("/cv/upload", content=txt, headers={"content-type": "text/plain"}).status_code == 200
    big = b"python " * 800_000
    assert client.post("/cv/upload", content=big, headers={"content-type": "text/plain"}).status_code == 413
    assert client.post("/cv/upload", content=b"%PDF-1.4 not really a pdf").status_code == 400


def test_unknown_inputs_are_400(client):
    assert client.post("/path", json={"have": ["cobol9000"], "role": "erp_developer"}).status_code == 400
    assert client.post("/match", json={"have": ["python"], "years": 99}).status_code == 400
