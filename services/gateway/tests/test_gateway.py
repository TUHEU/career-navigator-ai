import httpx
import pytest
from fastapi.testclient import TestClient

import app as gw


def upstream(request: httpx.Request):
    host, path = request.url.host, request.url.path
    if host == "down":
        raise httpx.ConnectError("refused")
    if path == "/health":
        return httpx.Response(200, json={"status": "ok"})
    if path == "/meta":
        return httpx.Response(200, json={"places": [], "edges": [], "skills": [], "roles": [], "jobs": [], "symptoms": [], "services": []})
    if path == "/models":
        return httpx.Response(200, json={"task": "x"})
    if path == "/status":
        return httpx.Response(200, json={"active": "offline"})
    if path == "/chat/stream":
        return httpx.Response(200, stream=httpx.ByteStream(b"event: message\ndata: {}\n\n"), headers={"content-type": "text/event-stream"})
    return httpx.Response(200, json={"host": host, "path": path, "token": request.headers.get("x-internal-token"),
                                     "client": request.headers.get("x-client-id"), "body": request.content.decode()})


def make(env=None, **kw):
    base = {"TRIP_URL": "http://trip", "CAREER_URL": "http://career", "HEALTH_URL": "http://health",
            "QUEUE_URL": "http://queue", "BRAIN_URL": "http://brain", "INTERNAL_TOKEN": "tok"}
    base.update(env or {})
    client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    return TestClient(gw.create_app(client=client, env=base))


def test_routing_and_internal_token():
    c = make()
    r = c.post("/api/career/cv/analyze", json={"text": "abc"}).json()
    assert r["host"] == "career" and r["path"] == "/cv/analyze" and r["token"] == "tok" and "abc" in r["body"]
    assert c.post("/api/trip/route", json={}).json()["host"] == "trip"
    assert c.post("/api/chat", json={"message": "x"}).json()["path"] == "/chat"
    assert c.get("/healthz").json()["status"] == "ok"


def test_api_key_required_when_configured():
    c = make({"API_KEYS": "k1,k2"})
    assert c.post("/api/trip/route", json={}).status_code == 401
    assert c.post("/api/trip/route", json={}, headers={"X-API-Key": "nope"}).status_code == 401
    assert c.post("/api/trip/route", json={}, headers={"X-API-Key": "k2"}).status_code == 200
    assert c.post("/api/trip/route", json={}, headers={"Authorization": "Bearer k1"}).status_code == 200
    assert c.get("/healthz").status_code == 200                  # health probe stays open


def test_rate_limit():
    c = make({"RATE_LIMIT_PER_MIN": "3"})
    codes = [c.post("/api/trip/route", json={}).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_upstream_down_gives_502_not_500():
    c = make({"TRIP_URL": "http://down"})
    r = c.post("/api/trip/route", json={})
    assert r.status_code == 502 and "unavailable" in r.json()["error"]
    assert c.get("/api/meta").status_code == 502


def test_body_size_cap():
    c = make()
    r = c.post("/api/career/cv/upload", content=b"x", headers={"content-length": "7000000"})
    assert r.status_code == 413


def test_cv_ranking_routes_identify_the_caller_and_allow_big_batches():
    c = make({"API_KEYS": "secretkey1"})
    h = {"X-API-Key": "secretkey1"}
    r = c.post("/api/career/rank", json={"candidates": []}, headers=h).json()
    assert r["host"] == "career" and r["path"] == "/rank" and r["client"] == "k:secretke"   # key prefix, never the key
    assert c.post("/api/career/rank/report", json={}, headers=h).json()["path"] == "/rank/report"
    assert c.get("/api/career/audit?limit=5", headers=h).json()["path"] == "/audit"
    assert c.get("/api/career/rank/capabilities", headers=h).json()["path"] == "/rank/capabilities"
    big = c.post("/api/career/rank", content=b"{}", headers={**h, "content-length": "20000000"})
    assert big.status_code == 200                                # a batch of CV files is bigger than a chat message
    huge = c.post("/api/career/rank", content=b"{}", headers={**h, "content-length": "50000000"})
    assert huge.status_code == 413
    assert c.post("/api/career/rank", json={}).status_code == 401          # still needs the API key


def test_cors_allow_list():
    c = make({"CORS_ORIGINS": "https://app.example.com"})
    ok = c.options("/api/chat", headers={"Origin": "https://app.example.com", "Access-Control-Request-Method": "POST"})
    bad = c.options("/api/chat", headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "https://app.example.com"
    assert "access-control-allow-origin" not in bad.headers


def test_stream_passthrough_status_and_models():
    c = make()
    assert "event: message" in c.post("/api/chat/stream", json={"message": "x"}).text
    assert c.get("/api/status").json()["all_ok"] is True
    assert set(c.get("/api/models").json()) == {"traffic", "career", "health", "queue"}
    assert c.get("/api/meta").status_code == 200


def test_ui_can_be_disabled():
    assert make({"ENABLE_UI": "0"}).get("/").status_code == 404
    assert make().get("/").status_code == 200


@pytest.mark.parametrize("public,internal", [
    ("/api/trip/journey", "/journey"), ("/api/trip/journey/plan", "/journey/plan"), ("/api/trip/journey/departure", "/journey/departure"),
    ("/api/trip/journey/nearest", "/journey/nearest"), ("/api/trip/places/search", "/places/search"), ("/api/trip/places/get", "/places/get"),
    ("/api/trip/places/recommend", "/places/recommend"), ("/api/trips/create", "/trips/create"), ("/api/trips/list", "/trips/list"), ("/api/trips/get", "/trips/get"),
    ("/api/trips/update", "/trips/update"), ("/api/trips/delete", "/trips/delete"), ("/api/trips/share", "/trips/share"), ("/api/trips/optimize", "/trips/optimize"),
    ("/api/trips/shared", "/trips/shared"),
])
def test_national_trip_routes_reach_the_trip_service(public, internal):
    r = make().post(public, json={"from": "city:yaounde"})
    assert r.status_code == 200 and r.json()["host"] == "trip" and r.json()["path"] == internal
    assert r.json()["token"] == "tok" and "city:yaounde" in r.json()["body"]


def test_road_network_is_a_get_route_to_the_trip_service():
    c = make()
    r = c.get("/api/trip/network")
    assert r.status_code == 200 and r.json()["host"] == "trip" and r.json()["path"] == "/network"
    assert c.post("/api/trip/network", json={}).status_code == 405


def test_trip_endpoints_need_the_api_key_too():
    c = make({"API_KEYS": "k1"})
    assert c.post("/api/trip/journey", json={}).status_code == 401
    assert c.get("/api/trip/network").status_code == 401
    assert c.post("/api/trip/journey", json={}, headers={"X-API-Key": "k1"}).status_code == 200


def test_meta_passes_the_national_summary_to_the_ui():
    def with_national(request: httpx.Request):
        if request.url.host == "trip" and request.url.path == "/meta":
            return httpx.Response(200, json={"places": [], "edges": [], "national": {"cities": [{"id": "douala"}], "places": 5}})
        return upstream(request)
    client = httpx.AsyncClient(transport=httpx.MockTransport(with_national))
    c = TestClient(gw.create_app(client=client, env={"TRIP_URL": "http://trip", "CAREER_URL": "http://career", "HEALTH_URL": "http://health",
                                                     "QUEUE_URL": "http://queue", "BRAIN_URL": "http://brain"}))
    assert c.get("/api/meta").json()["national"]["places"] == 5
    assert make().get("/api/meta").json()["national"] is None          # an older trip service without the field does not break the page

def test_page_and_every_script_it_needs_are_served():
    c = make()
    page = c.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    for path in ("/static/map.js", "/static/app.js", "/static/trips.js", "/static/itineraries.js", "/static/style.css", "/static/vendor/maplibre-gl.js",
                 "/static/vendor/maplibre-gl.css", "/static/logo-128.png"):
        r = c.get(path)
        assert r.status_code == 200 and len(r.content) > 500, path
    assert c.get("/static/../app.py").status_code in (404, 400)          # no path traversal out of the static folder
