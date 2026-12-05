"""End-to-end checks against a RUNNING stack (docker compose up, or the local services). Skipped when nothing answers.

    STACK_URL=http://127.0.0.1:8080 python -m pytest tests/test_stack_smoke.py -v
    STACK_API_KEY=...  (only when the gateway has API_KEYS set)
"""
import io
import json
import os
import urllib.error
import urllib.request

import pytest

BASE = os.environ.get("STACK_URL", "http://127.0.0.1:8080").rstrip("/")
KEY = os.environ.get("STACK_API_KEY", "")


def call(path, body=None, raw=None, ctype="application/json", timeout=180):
    headers = {"Content-Type": ctype, **({"X-API-Key": KEY} if KEY else {})}
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        content = r.read()
        return content if "json" not in r.headers.get("content-type", "") else json.loads(content)


def reachable():
    try:
        urllib.request.urlopen(BASE + "/health", timeout=3)
        return True
    except (urllib.error.URLError, OSError):
        return False


pytestmark = pytest.mark.skipif(not reachable(), reason=f"no stack answering at {BASE}")


def test_every_service_is_healthy():
    s = call("/api/status")
    assert s["all_ok"], s


def test_page_and_assets_are_served():
    assert b"Career Navigator" in call("/")
    for p in ("/static/app.js", "/static/trips.js", "/static/map.js", "/static/vendor/maplibre-gl.js", "/static/logo-128.png"):
        assert len(call(p)) > 500, p


def test_whole_country_is_loaded():
    n = call("/api/meta")["national"]
    assert len(n["cities"]) >= 45 and n["places"] >= 800 and n["roads"] >= 60


def test_long_journey_across_regions():
    r = call("/api/trip/journey", {"from": "city:yaounde", "to": "city:maroua", "hour": 8})
    assert 1000 < r["km"] < 1300 and r["night_minutes"] > 0 and len(r["geometry"]) > 50


def test_journey_from_a_yaounde_place_to_another_town():
    hit = call("/api/trip/places/search", {"q": "Monument de la Réunification", "limit": 1})["results"][0]
    r = call("/api/trip/journey", {"from": hit["id"], "to": "city:kribi"})
    assert r["cities"][0] == "Yaoundé" and r["cities"][-1] == "Kribi" and r["segments"][0]["kind"] in ("access", "local")


def test_nearest_hospital_in_another_town():
    r = call("/api/trip/journey/nearest", {"from": "city:garoua"})
    assert r["to"]["city"] == "garoua"


def test_chat_answers_and_remembers_context():
    a = call("/api/chat", {"message": "fastest way from Douala to Yaounde at 8am", "session_id": "smoke-1"})
    assert a["intent"] == "trip_route" or a["tool_calls"], a
    assert "Douala" in a["reply"]
    b = call("/api/chat", {"message": "I know Python and Git", "session_id": "smoke-1"})
    assert set(b["context"]["skills"]) == {"python", "git"} or b["model"] != "offline"
    urllib.request.urlopen(urllib.request.Request(BASE + "/api/chat/smoke-1", method="DELETE", headers={"X-API-Key": KEY} if KEY else {}), timeout=10)


def test_health_triage_red_flag_is_an_emergency():
    meta = call("/api/meta")["health"]
    flag = meta["red_flags"][0]["id"] if isinstance(meta["red_flags"][0], dict) else meta["red_flags"][0]
    assert call("/api/health/triage", {"symptoms": [flag], "age": "adult", "days": 1})["level"] == "emergency"


def test_queue_recommends_a_counter():
    assert call("/api/queue/recommend", {"service": "registration", "cell": [0, 0]})["best"]["counter"]


def test_cv_ranking_and_pdf_export():
    cv = "Awa Diallo\nawa@example.com\nEXPERIENCE\nDeveloppeur Python 2019 - Present\nPython Flask Docker Git\nFORMATION\nLicence en informatique\nLANGUES\nFrancais Anglais"
    r = call("/api/career/rank", {"job": {"must": ["python", "docker"], "nice": ["git"], "min_years": 2, "languages": ["fr"]}, "lang": "en",
                                  "candidates": [{"id": "a", "filename": "awa.txt", "text": cv}]})
    assert r["ranking"][0]["score"] > 70
    pdf = call("/api/career/rank/report", {"ranking": r, "format": "pdf"})
    assert pdf[:4] == b"%PDF"


def test_ocr_reads_a_cv_image_when_the_server_supports_it():
    if not call("/api/career/rank/capabilities")["ocr"]:
        pytest.skip("OCR is not installed on this server")
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1000, 560), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    for i, line in enumerate(["Awa Diallo", "EXPERIENCE", "Developpeur Python 2019 - Present", "Python Flask Docker Git SQL", "FORMATION", "Licence en informatique"]):
        d.text((30, 20 + 60 * i), line, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = call("/api/career/cv/upload", raw=buf.getvalue(), ctype="image/png")
    assert r["reading"]["method"] == "ocr" and "Python" in [s["name"] for s in r["skills"]]


def test_bad_input_is_a_clean_client_error_not_a_crash():
    for path, body in (("/api/trip/journey", {"from": "Atlantis", "to": "city:douala"}), ("/api/queue/recommend", {"service": "registration", "cell": [999, 999]})):
        with pytest.raises(urllib.error.HTTPError) as e:
            call(path, body)
        assert 400 <= e.value.code < 500
