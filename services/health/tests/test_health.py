import tempfile

import pytest
from fastapi.testclient import TestClient

import app as svc


@pytest.fixture(scope="module")
def client():
    with tempfile.TemporaryDirectory() as d:
        yield TestClient(svc.create_app(d, True))


def test_red_flag_always_emergency(client):
    r = client.post("/triage", json={"symptoms": ["chest_pain"], "age": "adult"}).json()
    assert r["level"] == "emergency"
    assert "disclaimer" in r


def test_mild_is_not_emergency_and_finds_facility(client):
    r = client.post("/triage", json={"symptoms": ["cough", "sore_throat"], "days": 1}).json()
    assert r["level"] in ("self_care", "clinic")
    e = client.post("/triage", json={"symptoms": ["shortness_of_breath"], "location": "bastos"}).json()
    assert e["level"] == "emergency" and e["facility"]


def test_validation(client):
    assert client.post("/triage", json={"symptoms": ["not_a_symptom"]}).status_code == 400
    assert client.get("/meta").json()["disclaimer"]
