import tempfile

import pytest
from fastapi.testclient import TestClient

import app as svc


@pytest.fixture(scope="module")
def client():
    with tempfile.TemporaryDirectory() as d:
        yield TestClient(svc.create_app(d, True))


def test_recommend(client):
    r = client.post("/recommend", json={"service": "registration"}).json()
    assert r["best"]["counter"] and r["best"]["wait_minutes"] >= 0
    assert client.post("/recommend", json={"service": "nope"}).status_code == 400


def test_schedule_beats_fifo(client):
    s = client.post("/schedule", json={"n": 12}).json()
    assert len({t["ticket"] for t in s["plan"]}) == 12
    assert s["weighted_wait_ga"] <= s["weighted_wait_fifo"] + 1e-9


def test_bad_cell(client):
    assert client.post("/recommend", json={"service": "payments", "cell": [1]}).status_code == 400
