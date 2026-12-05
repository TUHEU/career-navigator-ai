"""The offline assistant talks to the trip service through hubproxy: chat must use the whole-country endpoints."""
import json

import httpx
import pytest

from brain import hubproxy

CALLS = []


def handler(request: httpx.Request):
    path = request.url.path
    body = json.loads(request.content) if request.content else None
    CALLS.append((request.url.host, path, body))
    if path == "/lexicon" and request.url.host == "trip":
        return httpx.Response(200, json={"nodes": {"bastos": {"name": "Bastos", "type": "landmark"}, "city:douala": {"name": "Douala", "type": "city"},
                                                  "hosp1": {"name": "Hôpital", "type": "hospital"}, "cl1": {"name": "Clinic", "type": "clinic"}}})
    if path == "/lexicon":
        return httpx.Response(200, json={"skills": {}, "roles": {}})
    return httpx.Response(200, json={"ok": True})


@pytest.fixture()
def hub(monkeypatch):
    CALLS.clear()
    real = httpx.Client
    monkeypatch.setattr(hubproxy.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"}))
    return hubproxy.build_hubproxy({k: f"http://{k}" for k in ("trip", "career", "health", "queue")}, "tok", wait_s=2)


def last(path):
    return [c for c in CALLS if c[1] == path][-1]


def test_route_plan_departure_use_the_journey_endpoints(hub):
    hub.trip.route("bastos", "city:douala", 8, False, False)
    assert last("/journey")[2] == {"from": "bastos", "to": "city:douala", "hour": 8, "rain": False, "weekend": False, "mode": "time"}
    hub.trip.plan_stops("bastos", ["city:douala"], 9, True, False, True)
    assert last("/journey/plan")[2]["round_trip"] is True and last("/journey/plan")[2]["rain"] is True
    hub.trip.best_departure("bastos", "city:douala", False, True)
    assert last("/journey/departure")[2]["weekend"] is True


def test_nearest_asks_for_the_kinds_of_facility_not_a_list_of_yaounde_nodes(hub):
    hub.trip.nearest("city:douala", ["hosp1", "cl1"], 8, False, False)
    assert last("/journey/nearest")[2]["types"] == ["clinic", "hospital"] and last("/journey/nearest")[2]["from"] == "city:douala"
    hub.trip.nearest("bastos", [], 8, False, False)
    assert last("/journey/nearest")[2]["types"] == ["health"]


def test_the_assistant_vocabulary_includes_towns(hub):
    assert hub.trip.name("city:douala") == "Douala" and "city:douala" in hub.trip.nodes
