import uuid

import pytest
from fastapi.testclient import TestClient

import app as trip_app
from domains.itineraries import TripStore


@pytest.fixture()
def client(tmp_path):
    app = trip_app.create_app(tmp_path / "models", False, trips_db=tmp_path / "trips.db")
    yield TestClient(app)
    app.state.trips.close()


def pid():
    return uuid.uuid4().hex


def stops(*ids, day=1):
    return [{"place": i, "day": day, "notes": f"note for {i}"} for i in ids]


def make(client, profile, title="Cameroon tour", **kw):
    body = {"profile": profile, "title": title, "stops": stops("city:yaounde", "city:douala"), **kw}
    r = client.post("/trips/create", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_create_list_get_roundtrip_keeps_notes_dates_and_stops(client):
    p = pid()
    t = make(client, p, description="Two big towns", start_date="2026-12-24", end_date="2026-12-27")
    assert t["title"] == "Cameroon tour" and t["start_date"] == "2026-12-24" and [s["name"] for s in t["stops"]] == ["Yaoundé", "Douala"]
    assert t["stops"][1]["notes"] == "note for city:douala" and t["stops"][0]["lat"] and "share_token" in t
    listed = client.post("/trips/list", json={"profile": p}).json()["trips"]
    assert len(listed) == 1 and listed[0]["stops"] == 2 and listed[0]["cities"] == ["Yaoundé", "Douala"] and listed[0]["days"] == 1
    assert client.post("/trips/get", json={"profile": p, "id": t["id"]}).json()["title"] == "Cameroon tour"


def test_the_trip_comes_with_the_real_route_between_its_stops(client):
    t = make(client, pid())
    r = t["route"]
    assert r["km"] == pytest.approx(234.8, abs=5) and 240 < r["minutes"] < 300 and len(r["geometry"]) > 20
    leg = r["days"][0]["stops"][1]["leg"]
    assert leg["from"] == "Yaoundé" and leg["to"] == "Douala" and leg["cities"][0] == "Yaoundé"
    assert r["days"][0]["stops"][0]["leg"] is None and r["waypoints"][0]["kind"] == "start"


def test_days_group_stops_and_overnight_transfers_are_not_counted_as_day_travel(client):
    body = {"profile": pid(), "title": "Two days", "stops": [
        {"place": "city:yaounde", "day": 1}, {"place": "city:kribi", "day": 1}, {"place": "city:douala", "day": 2}, {"place": "city:limbe", "day": 2}]}
    r = client.post("/trips/create", json=body).json()["route"]
    assert [d["day"] for d in r["days"]] == [1, 2]
    transfer = r["days"][1]["stops"][0]["leg"]
    assert transfer["between_days"] is True
    assert r["km"] > r["days"][0]["km"] + r["days"][1]["km"]          # the transfer between the two days is in the total only


def test_validation_gives_clear_messages(client):
    p = pid()
    bad = [({"title": "x"}, "title"), ({"title": "Ok", "stops": [{"place": "Atlantis"}]}, "Atlantis"),
           ({"title": "Ok", "stops": [{"place": "city:douala", "day": 0}]}, "day"), ({"title": "Ok", "stops": [{"day": 1}]}, "choose a place"),
           ({"title": "Ok", "start_date": "2026-12-10", "end_date": "2026-12-01"}, "before"), ({"title": "Ok", "start_date": "tomorrow"}, "date"),
           ({"title": "Ok", "stops": stops(*["city:douala"] * 31)}, "at most 30"), ({"title": "Ok" * 80}, "too long")]
    for body, word in bad:
        r = client.post("/trips/create", json={"profile": p, **body})
        assert r.status_code == 400 and word in r.json()["error"], (body, r.text)
    assert client.post("/trips/create", json={"profile": "short", "title": "Ok"}).status_code == 400
    assert client.post("/trips/list", json={}).status_code == 400


def test_somebody_elses_trip_looks_like_it_does_not_exist(client):
    mine, other = pid(), pid()
    t = make(client, mine)
    for path, extra in (("/trips/get", {}), ("/trips/update", {"title": "Hijacked"}), ("/trips/delete", {}), ("/trips/share", {}), ("/trips/optimize", {})):
        r = client.post(path, json={"profile": other, "id": t["id"], **extra})
        assert r.status_code == 404 and r.json()["error"] == "itinerary not found", path
    assert client.post("/trips/list", json={"profile": other}).json()["trips"] == []
    assert client.post("/trips/get", json={"profile": mine, "id": t["id"]}).json()["title"] == "Cameroon tour"


def test_update_changes_only_what_is_sent(client):
    p = pid()
    t = make(client, p, description="keep me", start_date="2026-12-01")
    u = client.post("/trips/update", json={"profile": p, "id": t["id"], "title": "Renamed"}).json()
    assert u["title"] == "Renamed" and u["description"] == "keep me" and u["start_date"] == "2026-12-01" and len(u["stops"]) == 2
    u = client.post("/trips/update", json={"profile": p, "id": t["id"], "stops": stops("city:kribi")}).json()
    assert [s["name"] for s in u["stops"]] == ["Kribi"] and u["title"] == "Renamed"
    assert client.post("/trips/update", json={"profile": p, "id": t["id"], "end_date": "2020-01-01"}).status_code == 400


def test_delete_removes_the_trip(client):
    p = pid()
    t = make(client, p)
    assert client.post("/trips/delete", json={"profile": p, "id": t["id"]}).json() == {"deleted": t["id"]}
    assert client.post("/trips/get", json={"profile": p, "id": t["id"]}).status_code == 404


def test_optimising_a_day_never_makes_it_longer_and_keeps_the_start(client):
    p = pid()
    scrambled = stops("city:yaounde", "city:kribi", "city:bafoussam", "city:douala", "city:edea")
    t = client.post("/trips/create", json={"profile": p, "title": "Scrambled", "stops": scrambled}).json()
    o = client.post("/trips/optimize", json={"profile": p, "id": t["id"]}).json()
    assert o["stops"][0]["place"] == "city:yaounde" and sorted(s["place"] for s in o["stops"]) == sorted(s["place"] for s in t["stops"])
    assert o["route"]["minutes"] <= t["route"]["minutes"] + 0.1 and o["saved_minutes"] >= 0
    assert client.post("/trips/get", json={"profile": p, "id": t["id"]}).json()["stops"] == o["stops"]            # saved


def test_read_only_share_link_works_without_the_owner_profile_and_can_be_revoked(client):
    p = pid()
    t = make(client, p)
    token = client.post("/trips/share", json={"profile": p, "id": t["id"]}).json()["share_token"]
    s = client.post("/trips/shared", json={"token": token})
    assert s.status_code == 200 and s.json()["title"] == "Cameroon tour" and s.json()["route"]["km"] > 200
    assert "share_token" not in s.json() and p not in s.text                         # no owner id, no token echoed back
    assert client.post("/trips/share", json={"profile": p, "id": t["id"]}).json()["share_token"] == token      # stable
    assert client.post("/trips/share", json={"profile": p, "id": t["id"], "enable": False}).json()["share_token"] is None
    assert client.post("/trips/shared", json={"token": token}).status_code == 404
    assert client.post("/trips/shared", json={"token": "nope"}).status_code == 404


def test_trips_survive_a_restart_of_the_store(tmp_path):
    from domains.trip import TrafficModel, TripPlanner  # noqa: F401  (imports only to prove the module path is the service's)
    path = tmp_path / "keep.db"
    owner = pid()
    s1 = TripStore(path)
    s1.create(owner, "Persistent", "", "", "", [])
    s2 = TripStore(path)
    assert [t["title"] for t in s2.list(owner)] == ["Persistent"]
    s1.close()
    s2.close()


def test_a_profile_can_not_hoard_unlimited_trips(tmp_path, monkeypatch):
    import domains.itineraries as it
    monkeypatch.setattr(it, "MAX_TRIPS", 3)
    s, owner = TripStore(tmp_path / "cap.db"), pid()
    for i in range(3):
        s.create(owner, f"Trip {i}", "", "", "", [])
    with pytest.raises(ValueError, match="at most 3"):
        s.create(owner, "One too many", "", "", "", [])


def test_titles_with_quotes_and_unicode_are_stored_safely(client):
    p = pid()
    t = make(client, p, title="Noël à l'Ouest'; DROP TABLE trips;--")
    assert client.post("/trips/get", json={"profile": p, "id": t["id"]}).json()["title"].startswith("Noël")
    assert len(client.post("/trips/list", json={"profile": p}).json()["trips"]) == 1


# ------------------------------------------------------------------ recommendations
def test_recommendations_explain_themselves_and_respect_interests_and_town(client):
    r = client.post("/places/recommend", json={"interests": ["food"], "city": "douala", "limit": 6}).json()
    assert r["results"] and all(x["city"] == "douala" for x in r["results"])
    assert all(x["category"] in ("restaurant", "cafe", "snack") for x in r["results"][:3])
    assert all(any("interests" in why for why in x["reasons"]) for x in r["results"][:3]) and "food" in r["available"]


def test_curated_yaounde_places_use_their_tags_and_popularity(client):
    r = client.post("/places/recommend", json={"interests": ["history", "culture"], "city": "yaounde", "limit": 5}).json()["results"]
    assert r[0]["score"] >= r[-1]["score"] and any("Popular with locals" in x["reasons"] for x in r)
    assert any({"history", "culture"} & set(x["tags"]) for x in r)


def test_past_trips_shape_the_recommendations(client):
    p = pid()
    client.post("/trips/create", json={"profile": p, "title": "Museums", "stops": stops("y002")})        # the national museum
    without = client.post("/places/recommend", json={"interests": [], "city": "yaounde", "limit": 30}).json()
    with_trips = client.post("/places/recommend", json={"profile": p, "interests": [], "city": "yaounde", "limit": 30}).json()
    assert with_trips["used_trips"] and not without["used_trips"]
    assert any("in your trips" in why for x in with_trips["results"] for why in x["reasons"])


def test_unknown_interests_are_ignored_and_the_limit_is_enforced(client):
    r = client.post("/places/recommend", json={"interests": ["food", "teleportation"], "limit": 3}).json()
    assert r["interests"] == ["food"] and len(r["results"]) <= 3
    assert client.post("/places/recommend", json={"limit": 500}).status_code == 400
