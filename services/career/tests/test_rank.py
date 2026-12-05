"""Recruiter side: file formats, ranking, levels, bias safeguards, corrections, reports, audit, retraining."""
import base64
import io
import tempfile
import zipfile

import pytest
from fastapi.testclient import TestClient

import app as svc
from domains import rank_eval
from domains.cvfile import extract_text

STRONG = """Awa Diallo
awa.diallo@example.com
+237 677 12 34 56

EXPÉRIENCE PROFESSIONNELLE
Développeur Python - Société Alpha
Mars 2019 - Présent
Missions : Python, Flask, PostgreSQL, Docker, Git, API REST.

FORMATION
Licence en informatique, Université de Douala, 2014 - 2018

COMPÉTENCES
Python, Flask, PostgreSQL, Docker, Git, Linux

LANGUES
Français (langue maternelle), Anglais (courant)"""

WEAK = """Jean Kamga
jean.kamga@mail.cm

EXPERIENCE
Technicien - Agence Orion
2022 - 2023
Excel, support aux utilisateurs.

FORMATION
Baccalauréat

COMPÉTENCES
Excel, Communication

LANGUES
Français"""

JOB = {"title": "Développeur backend Python", "must": ["Python", "docker"], "nice": ["PostgreSQL", "git"],
       "min_years": 2, "languages": ["fr"], "min_degree": "bachelor"}


@pytest.fixture(scope="module")
def client():
    with tempfile.TemporaryDirectory() as d:
        yield TestClient(svc.create_app(d, True))


def b64(data):
    return base64.b64encode(data).decode()


def docx_of(text):
    paras = "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % line.replace("&", "&amp;") for line in text.splitlines())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body>%s</w:body></w:document>" % paras)
    return buf.getvalue()


def odt_of(text):
    paras = "".join("<text:p>%s</text:p>" % line.replace("&", "&amp;") for line in text.splitlines())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("content.xml", "<office:document-content><office:body><office:text>%s</office:text></office:body>"
                                  "</office:document-content>" % paras)
    return buf.getvalue()


def rank(client, candidates, job=JOB, **extra):
    r = client.post("/rank", json={"job": job, "candidates": candidates, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_ranking_orders_by_level_and_keeps_filtered_cvs_visible(client):
    out = rank(client, [{"id": "weak", "text": WEAK}, {"id": "strong", "text": STRONG}])
    first, second = out["ranking"]
    assert (first["id"], second["id"]) == ("strong", "weak")
    assert first["tier"] in ("strong", "medium") and first["score"] > second["score"]
    assert second["tier"] == "filtered" and second["level"] == "Écarté"        # filtered but still listed
    assert "Python" in second["missing_must"] and second["reasons"]
    assert first["read"]["years"] and first["read"]["years"] >= 5 and first["read"]["degree_label"].startswith("Licence")
    assert set(first["read"]["languages"]) == {"fr", "en"}
    assert first["contact"] == {"name": "Awa Diallo", "email": "awa.diallo@example.com", "phone": "+237 677 12 34 56"}
    assert "décide" in out["notice"] and out["counts"]["filtered"] == 1


def test_every_file_format_is_read(client):
    files = [{"filename": "cv.docx", "file_b64": b64(docx_of(STRONG))},
             {"filename": "cv.odt", "file_b64": b64(odt_of(STRONG))},
             {"filename": "cv.html", "file_b64": b64(("<html><body>" + "".join(
                 "<p>%s</p>" % line for line in STRONG.splitlines()) + "</body></html>").encode("utf-8"))},
             {"filename": "cv.txt", "file_b64": b64(STRONG.encode("utf-8"))}]
    out = rank(client, files)
    assert {r["reading"]["method"] for r in out["ranking"]} == {"docx", "odt", "html", "text"}
    scores = {round(r["score"]) for r in out["ranking"]}
    assert len(scores) == 1 and out["unscored"] == []                           # same CV, same score whatever the format


def test_unreadable_and_non_cv_files_are_reported_not_scored(client):
    out = rank(client, [{"id": "ok", "text": STRONG}, {"id": "junk", "text": "lorem ipsum dolor sit amet consectetur"},
                        {"filename": "scan.png", "file_b64": b64(b"\x89PNG\r\n\x1a\n" + b"0" * 64)},
                        {"filename": "x.bin", "file_b64": b64(bytes(range(256)) * 4)}])
    assert [r["id"] for r in out["ranking"]] == ["ok"]
    reasons = {u["id"]: u["reason"] for u in out["unscored"]}
    assert set(reasons) == {"junk", "scan.png", "x.bin"}
    assert "Unsupported" in reasons["x.bin"] and "tesseract" in reasons["scan.png"].lower()


def test_name_contact_age_sex_address_never_change_the_score(client):
    base = rank(client, [{"id": "a", "text": STRONG}])["ranking"][0]
    variants = [STRONG.replace("Awa Diallo", "Kevin Lambert").replace("awa.diallo@example.com", "kevin@zz.org")
                .replace("+237 677 12 34 56", "+33 6 12 34 56 78"),
                "Sexe : Féminin\nÂgé de 24 ans, née à Paris\nAdresse : 12 rue des Fleurs, Yaoundé\n" + STRONG,
                "Sexe : Masculin\nÂgé de 58 ans\n" + STRONG]
    for text in variants:
        got = rank(client, [{"id": "a", "text": text}])["ranking"][0]
        assert (got["score"], got["tier"], got["read"]["years"]) == (base["score"], base["tier"], base["read"]["years"])


def test_scoring_ignores_the_candidate_name_even_when_it_matches_the_job(client):
    job = {**JOB, "text": "Nous cherchons un développeur Python Docker backend. Python Docker."}
    a = rank(client, [{"id": "a", "text": STRONG.replace("Awa Diallo", "Python Docker")}], job)["ranking"][0]
    b = rank(client, [{"id": "a", "text": STRONG}], job)["ranking"][0]
    assert a["score"] == b["score"]


def test_recruiter_corrections_recompute_and_keep_the_original(client):
    sparse = "Moussa B.\n\nCOMPÉTENCES\nPython\n\nLANGUES\nFrançais\n\nFORMATION\nLicence en gestion\n"
    before = rank(client, [{"id": "m", "text": sparse}])["ranking"][0]
    after = rank(client, [{"id": "m", "text": sparse, "validated": True,
                           "corrections": {"skills": ["Python", "Docker", "Git"], "years": 4}}])["ranking"][0]
    assert after["score"] > before["score"] and after["tier"] != "filtered"
    assert after["corrected"] and after["validated"] and after["original"]["years"] is None
    assert after["to_verify"] == [] and "years" in before["to_verify"]           # a corrected value needs no check
    explicit = {s["id"] for s in after["read"]["skills"] if not s["implied"]}
    assert explicit == {"python", "docker", "git"}                               # what the recruiter typed is not "implied"
    assert "jobs" not in before["to_verify"]                                     # jobs held are not scored: no nagging
    bad = client.post("/rank", json={"job": JOB, "candidates": [{"text": STRONG, "corrections": {"skills": ["Cobol9000"]}}]})
    assert bad.status_code == 400 and "Unknown skill" in bad.json()["error"]


def test_model_can_be_switched_off_and_job_can_come_from_the_taxonomy(client):
    cands = [{"id": "a", "text": STRONG}]
    on = rank(client, cands)["ranking"][0]
    off = rank(client, cands, use_model=False)
    assert on["score"] != off["ranking"][0]["score"] and off["model"]["used"] is False
    by_id = rank(client, cands, {"job_id": "j1"})
    assert by_id["job"]["title"] == "Junior Flutter Developer"


def test_input_validation(client):
    post = lambda body: client.post("/rank", json=body)
    assert post({"job": JOB, "candidates": []}).status_code == 400
    assert post({"job": JOB, "candidates": [{"id": "x"}]}).status_code == 400
    assert post({"job": JOB, "candidates": [{"file_b64": "***"}]}).status_code == 400
    assert post({"job": {**JOB, "must": ["Cobol9000"]}, "candidates": [{"text": STRONG}]}).status_code == 400
    assert post({"job": {**JOB, "languages": ["klingon"]}, "candidates": [{"text": STRONG}]}).status_code == 400
    assert post({"job": {"job_id": "nope"}, "candidates": [{"text": STRONG}]}).status_code == 400
    assert post({"job": JOB, "candidates": [{"text": STRONG}] * 51}).status_code == 400


def test_reports_and_audit_log(client):
    out = rank(client, [{"id": "a", "text": STRONG}, {"id": "b", "text": WEAK},
                        {"filename": "Awa_Diallo_CV.docx", "file_b64": b64(docx_of(STRONG))}])
    pdf = client.post("/rank/report", json={"ranking": out, "format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and "attachment" in pdf.headers["content-disposition"]
    csv_ = client.post("/rank/report", json={"ranking": out, "format": "csv"}).content.decode("utf-8-sig")
    lines = csv_.splitlines()
    assert lines[0].startswith("rank,id,name,email") and len(lines) == 4 and "awa.diallo@example.com" in csv_
    assert client.post("/rank/report", json={"ranking": {}, "format": "pdf"}).status_code == 400
    assert client.post("/rank/report", json={"ranking": out, "format": "doc"}).status_code == 400
    # the report must survive text a PDF font cannot draw and markup in names
    out["ranking"][0]["contact"]["name"] = "Zoë <b>Ωmega</b> & Co"
    assert client.post("/rank/report", json={"ranking": out, "format": "pdf"}).status_code == 200

    log = client.get("/audit").json()["entries"]
    actions = [e["action"] for e in log]
    assert "rank" in actions and "export" in actions
    raw = str(log)
    assert "Awa_Diallo_CV" not in raw and "Diallo" not in raw and "example.com" not in raw   # no CV content, no file names
    ranked = next(e for e in log if e["action"] == "rank" and e["files"])
    assert len(ranked["files"][0]) == 12


def test_cv_upload_reads_word_and_reports_how_it_was_read(client):
    r = client.post("/cv/upload", content=docx_of(STRONG), headers={"content-type": "application/octet-stream"})
    assert r.status_code == 200 and r.json()["reading"]["method"] == "docx"
    assert set(r.json()["languages"]) == {"fr", "en"} and r.json()["experiences"]
    assert client.post("/cv/upload", content=bytes(range(256)) * 4).status_code == 400


def test_candidate_analysis_reports_confidence_and_fields_to_verify(client):
    r = client.post("/cv/analyze", json={"text": "Je connais Python et Docker. Licence en informatique."}).json()
    assert r["confidence"]["years"] == 0.0 and "years" in r["to_verify"]
    assert r["education_detected"] == "bachelor"


def test_age_is_not_read_as_experience_for_ranking_but_is_for_a_persons_own_cv(client):
    text = "Python et Docker. Licence en informatique.\nÂgé de 30 ans."
    assert rank(client, [{"id": "a", "text": text}])["ranking"][0]["read"]["years"] is None
    assert client.post("/cv/analyze", json={"text": text}).json()["years_detected"] == 30       # candidate side keeps it


# --------------------------------------------------------------- engine pieces
def blank_pdf():
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.rect(50, 50, 200, 200, fill=1)               # a page with a drawing but no text layer, like a scan
    c.save()
    return buf.getvalue()


def test_scanned_pdf_without_ocr_gives_a_clear_message():
    res = extract_text(blank_pdf(), use_ocr=False)
    assert res.text.strip() == "" and any("OCR is disabled" in w for w in res.warnings)
    assert extract_text(b"").warnings == ["Empty file"]
    assert "Could not read" in extract_text(b"%PDF-1.4\n%%EOF").warnings[0]       # corrupt file: no crash


def test_image_cleanup_for_ocr_straightens_and_refuses_bombs():
    from PIL import Image, ImageDraw
    from domains import imaging
    img = Image.new("RGB", (900, 500), "white")
    draw = ImageDraw.Draw(img)
    for y in range(60, 440, 40):
        draw.rectangle([60, y, 840, y + 12], fill="black")              # lines of "text"
    tilted = img.rotate(4, expand=True, fillcolor="white")
    angle = imaging.estimate_skew(tilted)
    assert 2.5 <= abs(angle) <= 5.0                                      # found the tilt
    cleaned = imaging.clean_image(tilted)
    assert cleaned.mode == "L" and cleaned.width >= imaging.TARGET_WIDTH
    assert abs(imaging.estimate_skew(cleaned)) < 1.0                     # and straightened it
    big = io.BytesIO()
    Image.new("1", (9000, 9000)).save(big, "PNG")
    with pytest.raises(ValueError, match="too large"):
        imaging.open_image(io.BytesIO(big.getvalue()))


def test_ranking_model_trains_on_generated_cvs_and_beats_keywords(client):
    ranker, advisor, analyzer = client.app.state.ranker, client.app.state.career, client.app.state.ranker.analyzer
    data = rank_eval.make_dataset(advisor, cvs_per_job=30, seed=3, jobs=6)
    assert rank_eval.evaluate_extraction(ranker, data)["skills"]["recall"] > 0.95
    report = rank_eval.evaluate_ranking(ranker, data, ranker.model)
    assert report["rule"]["auc"] > report["keyword"]["auc"] + 0.05
    assert report["model"]["auc"] > report["keyword"]["auc"] + 0.05


def test_retraining_on_real_decisions_needs_enough_examples_of_both_outcomes(client):
    advisor, analyzer = client.app.state.career, client.app.state.ranker.analyzer
    data = rank_eval.make_dataset(advisor, cvs_per_job=6, seed=1, jobs=2)
    with pytest.raises(ValueError, match="at least 50"):
        rank_eval.fit(advisor, analyzer, data, "annotated")
    for e in rank_eval.make_dataset(advisor, cvs_per_job=40, seed=2, jobs=4):
        for cv in e["cvs"]:
            cv["label"] = 1                                                        # nobody was ever refused
        data = [e]
        with pytest.raises(ValueError, match="both"):
            rank_eval.fit(advisor, analyzer, data * 3, "annotated")
        break
    model, metrics = rank_eval.fit(advisor, analyzer, rank_eval.make_dataset(advisor, cvs_per_job=40, seed=2, jobs=4),
                                   "annotated")
    assert metrics["data"] == "annotated" and model.meta["trained_on"] >= 50
