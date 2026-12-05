import pytest
from fastapi.testclient import TestClient

import app as trip_app


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    return TestClient(trip_app.create_app(tmp_path_factory.mktemp("models"), False))


def journey(client, a, b, **kw):
    r = client.post("/journey", json={"from": a, "to": b, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_highway_distance_is_realistic(client):
    r = journey(client, "city:yaounde", "city:douala")
    assert 220 < r["km"] < 260 and r["cities"][0] == "Yaoundé" and r["cities"][-1] == "Douala"
    assert 3 * 60 < r["minutes"] < 6 * 60


def test_far_north_is_reachable_and_flags_night_and_estimates(client):
    r = journey(client, "city:yaounde", "city:maroua", hour=8)
    assert r["km"] > 900 and r["night_minutes"] > 0 and r["notes"]
    assert r["geometry"][0][0] == pytest.approx(11.5167, abs=0.01)


def test_every_town_is_reachable_from_yaounde(client):
    for c in client.get("/meta").json()["national"]["cities"]:
        if c["id"] != "yaounde":
            assert journey(client, "city:yaounde", "city:" + c["id"])["km"] > 0


def test_place_to_town_uses_the_yaounde_graph_then_the_road(client):
    r = journey(client, "bastos", "city:douala")
    assert r["segments"][0]["kind"] == "local" and any(s["kind"] == "road" for s in r["segments"])


def test_search_finds_places_in_other_cities(client):
    hits = client.post("/places/search", json={"q": "hotel", "city": "douala"}).json()["results"]
    assert hits and all(h["city"] == "douala" for h in hits)


def test_nearest_health_outside_yaounde(client):
    r = client.post("/journey/nearest", json={"from": "city:bamenda"}).json()
    assert r["to"]["city"] == "bamenda"


def test_departure_prefers_daylight(client):
    d = client.post("/journey/departure", json={"from": "city:yaounde", "to": "city:douala"}).json()
    assert d["all_in_daylight"] and d["night_minutes"] == 0


def test_same_place_is_rejected(client):
    assert client.post("/journey", json={"from": "city:douala", "to": "city:douala"}).status_code == 400


def test_rain_slows_intercity_travel(client):
    dry = journey(client, "city:douala", "city:bafoussam")["minutes"]
    wet = journey(client, "city:douala", "city:bafoussam", rain=True)["minutes"]
    assert wet == pytest.approx(dry * 1.15, rel=0.03)


def test_shortest_mode_never_beats_fastest_on_time_nor_loses_on_distance(client):
    fast = journey(client, "city:yaounde", "city:garoua", mode="time")
    short = journey(client, "city:yaounde", "city:garoua", mode="distance")
    assert short["km"] <= fast["km"] + 0.1 and fast["minutes"] <= short["minutes"] + 0.1


def test_night_driving_is_measured_correctly():
    from domains.national import _night_minutes
    assert _night_minutes(8, 120) == 0                      # 08:00-10:00
    assert _night_minutes(17, 120) == 30                    # 17:00-19:00: 30 min after 18:30
    assert _night_minutes(22, 120) == 120                   # 22:00-24:00
    assert _night_minutes(23, 8 * 60) == 6.5 * 60           # 23:00-07:00: until 05:30 only counts, 05:30-07:00 is day


def test_arrival_rolls_over_to_the_next_day(client):
    r = journey(client, "city:yaounde", "city:maroua", hour=14)
    assert r["arrival_day"] == 1 and r["time"] == "14:00"


def test_multi_stop_plan_across_towns_matches_the_exhaustive_optimum(client):
    r = client.post("/journey/plan", json={"start": "city:yaounde", "stops": ["city:douala", "city:bafoussam", "city:kribi"], "round_trip": True}).json()
    assert r["order"][0] == r["order"][-1] == "city:yaounde" and len(r["order"]) == 5
    assert r["total_minutes"] == pytest.approx(r["optimal_minutes"], abs=0.2)
    assert r["total_minutes"] <= r["given_order_minutes"] + 0.1 and len(r["geometry"]) > 10


def test_plan_needs_a_real_stop(client):
    r = client.post("/journey/plan", json={"start": "city:yaounde", "stops": ["city:yaounde"]})
    assert r.status_code == 400


def test_unknown_place_is_a_clean_400(client):
    r = client.post("/journey", json={"from": "Atlantis", "to": "city:douala"})
    assert r.status_code == 400 and "Atlantis" in r.json()["error"]


def test_search_prefers_exact_and_prefix_matches_and_handles_accents(client):
    hits = client.post("/places/search", json={"q": "ngaoundere"}).json()["results"]
    assert hits[0]["name"] == "Ngaoundéré" and hits[0]["type"] == "city"
    assert [h["name"] for h in client.post("/places/search", json={"q": "buea", "types": ["city"]}).json()["results"]] == ["Buea"]
    assert client.post("/places/search", json={"q": "zzzzqqq"}).json()["results"] == []


def test_search_filters_by_town_and_category_and_limits(client):
    r = client.post("/places/search", json={"q": "", "city": "garoua", "category": "hotel", "types": ["place"], "limit": 3}).json()["results"]
    assert 0 < len(r) <= 3 and all(x["city"] == "garoua" and x["category"] == "hotel" for x in r)


def test_curated_place_details_are_returned_without_contributor_data(client):
    p = client.post("/places/get", json={"id": "y001"}).json()
    assert p["name"].startswith("Monument") and p["city_name"] == "Yaoundé" and p["description"]
    assert not any(k.startswith("submitted_") for k in p)
    assert client.post("/places/get", json={"id": "nope"}).status_code == 400


def test_network_endpoint_exposes_roads_for_the_map(client):
    n = client.get("/network").json()["roads"]
    assert len(n) >= 60 and all(len(r["geometry"]) >= 2 for r in n)


def test_lexicon_adds_every_town_without_replacing_yaounde_nodes(client):
    nodes = client.get("/lexicon").json()["nodes"]
    assert "mokolo" in nodes and nodes["mokolo"]["type"] == "landmark"          # the Yaoundé market keeps its alias
    assert "city:maroua" in nodes and "city:kribi" in nodes


def test_old_yaounde_endpoints_still_work(client):
    assert client.post("/route", json={"from": "bastos", "to": "mvan", "hour": 8}).status_code == 200
