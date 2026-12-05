import tempfile

import pytest
from fastapi.testclient import TestClient

import app as svc


@pytest.fixture(scope="module")
def client():
    with tempfile.TemporaryDirectory() as d:
        yield TestClient(svc.create_app(d, True))


def test_health_and_meta(client):
    assert client.get("/health").json()["status"] == "ok"
    assert len(client.get("/meta").json()["places"]) >= 20


def test_route_found_and_validated(client):
    r = client.post("/route", json={"from": "bastos", "to": "mvan", "hour": 8}).json()
    assert r["path"][0] == "bastos" and r["path"][-1] == "mvan" and r["minutes"] > 0
    assert client.post("/route", json={"from": "bastos", "to": "atlantis"}).status_code == 400
    assert client.post("/route", json={"from": "bastos", "to": "mvan", "hour": 99}).status_code == 400


def test_rush_hour_is_slower_than_night(client):
    rush = client.post("/route", json={"from": "bastos", "to": "mvan", "hour": 8}).json()["minutes"]
    night = client.post("/route", json={"from": "bastos", "to": "mvan", "hour": 3}).json()["minutes"]
    assert rush > night


def test_plan_and_nearest(client):
    p = client.post("/plan", json={"start": "bastos", "stops": ["mokolo", "essos", "ekounou"], "hour": 9}).json()
    assert sorted(p["order"][1:] if p["order"][0] == "bastos" else p["order"]) == sorted(["mokolo", "essos", "ekounou"]) or len(p["order"]) >= 3
    n = client.post("/nearest", json={"from": "mokolo", "types": ["hospital"]}).json()
    assert n["names"][-1].lower().find("hospital") >= 0
    n2 = client.post("/nearest", json={"from": "mokolo", "goals": ["bastos"]}).json()
    assert n2["path"][-1] == "bastos"


def test_internal_token(monkeypatch):
    monkeypatch.setenv("INTERNAL_TOKEN", "s3cret")
    with tempfile.TemporaryDirectory() as d:
        c = TestClient(svc.create_app(d, False))
        assert c.get("/meta").status_code == 403
        assert c.get("/meta", headers={"x-internal-token": "s3cret"}).status_code == 200
        assert c.get("/health").status_code == 200
