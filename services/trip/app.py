"""Trip service: journeys across Cameroon (A*), GA stop ordering, itineraries, recommendations, traffic neural network."""
import os
from pathlib import Path

from domains.itineraries import TripStore
from domains.national import NationalPlanner
from domains.trip import TrafficModel, TripPlanner
from svc.base import hour_of, make_service, num

MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).parent / "models"))


def create_app(model_dir=MODEL_DIR, retrain=None, trips_db=None):
    retrain = os.environ.get("RETRAIN") == "1" if retrain is None else retrain
    app = make_service("trip")
    traffic = TrafficModel.build(model_dir, retrain)
    trip = TripPlanner(traffic)
    app.state.trip = trip
    post = app.post_json

    @app.get("/meta")
    def meta():
        return {"places": trip.public_nodes(), "edges": trip.edges(), "national": nat.meta()}

    @app.get("/lexicon")
    def lexicon():
        # Yaoundé road nodes first (they win alias clashes such as "Mokolo"), then every town of the national graph
        nodes = dict(trip.nodes)
        for c in nat.cities.values():
            nodes.setdefault("city:" + c["id"], {"id": "city:" + c["id"], "name": c["name"], "type": "city",
                                                 "aliases": [c["name"].lower(), *c.get("aliases", [])]})
        return {"nodes": nodes}

    @app.get("/models")
    def models():
        return {k: v for k, v in traffic.metrics.items() if k not in ("vocab", "intents", "questions", "linear_scorer")}

    post("/route", lambda b: trip.route(
        b.get("from"), b.get("to"), hour_of(b), bool(b.get("rain")), bool(b.get("weekend")),
        b.get("mode") if b.get("mode") in ("time", "distance") else "time"))
    post("/plan", lambda b: trip.plan_stops(
        b.get("start"), b.get("stops") or [], hour_of(b), bool(b.get("rain")), bool(b.get("weekend")),
        bool(b.get("round_trip"))))
    post("/departure", lambda b: trip.best_departure(
        b.get("from"), b.get("to"), bool(b.get("rain")), bool(b.get("weekend")),
        num(b, "earliest", 5, 0, 23), num(b, "latest", 22, 1, 24)))

    # ---- whole-country layer (journeys between any two places in Cameroon)
    nat = NationalPlanner(trip)
    app.state.national = nat

    @app.get("/network")
    def network():
        return nat.network()

    post("/journey", lambda b: nat.journey(
        b.get("from"), b.get("to"), hour_of(b), bool(b.get("rain")), bool(b.get("weekend")),
        b.get("mode") if b.get("mode") in ("time", "distance") else "time"))
    post("/journey/plan", lambda b: nat.plan(
        b.get("start"), b.get("stops") or [], hour_of(b), bool(b.get("rain")), bool(b.get("weekend")), bool(b.get("round_trip"))))
    post("/journey/departure", lambda b: nat.departure(
        b.get("from"), b.get("to"), bool(b.get("rain")), bool(b.get("weekend")), num(b, "earliest", 5, 0, 23), num(b, "latest", 22, 1, 24)))
    post("/journey/nearest", lambda b: nat.nearest(
        b.get("from"), b.get("types") or ["health"], hour_of(b), bool(b.get("rain")), bool(b.get("weekend"))))
    post("/places/search", lambda b: {"results": nat.search(
        str(b.get("q") or "")[:80], b.get("city") or None, b.get("category") or None, b.get("types") or None, int(num(b, "limit", 12, 1, 60)))})
    post("/places/get", lambda b: nat.place(str(b.get("id") or "")))

    # ---- itineraries ("my trips") and recommendations
    store = TripStore(os.environ.get("TRIPS_DB") or trips_db or Path(model_dir) / "trips.db")
    app.state.trips = store

    def owner(b):
        return store.profile(b.get("profile"))

    def stops_of(b):
        return TripStore.clean_stops(b.get("stops") or [], nat.endpoint)

    def summary(t):
        days = sorted({s["day"] for s in t["stops"]})
        return {k: t[k] for k in ("id", "title", "description", "start_date", "end_date", "shared", "updated_at")} | {
            "stops": len(t["stops"]), "days": len(days), "cities": list(dict.fromkeys(s["city_name"] or s["city"] for s in t["stops"]))}

    def with_route(t, b):
        return {**t, "route": nat.itinerary_route(t["stops"], num(b, "hour", 9, 0, 23.75), bool(b.get("rain")))}

    post("/trips/create", lambda b: with_route(store.create(owner(b), b.get("title"), b.get("description"), b.get("start_date"),
                                                           b.get("end_date"), stops_of(b)), b))
    post("/trips/list", lambda b: {"trips": [summary(t) for t in store.list(owner(b))]})
    post("/trips/get", lambda b: with_route(store.get(owner(b), b.get("id")), b))

    def update(b):
        patch = {k: b[k] for k in ("title", "description", "start_date", "end_date") if k in b}
        return with_route(store.update(owner(b), b.get("id"), patch, stops_of(b) if "stops" in b else None), b)
    post("/trips/update", update)
    post("/trips/delete", lambda b: store.delete(owner(b), b.get("id")))
    post("/trips/share", lambda b: store.share(owner(b), b.get("id"), bool(b.get("enable", True))))

    def optimise(b):
        t = store.get(owner(b), b.get("id"))
        new, saved = nat.optimise_days(t["stops"], num(b, "hour", 9, 0, 23.75), bool(b.get("rain")))
        t = store.update(owner(b), t["id"], {}, new)
        return {**with_route(t, b), "saved_minutes": saved}
    post("/trips/optimize", optimise)

    def shared(b):
        t = store.shared(b.get("token"))
        return with_route(t, b)
    post("/trips/shared", shared)

    def recommend(b):
        visited = []
        if b.get("profile"):
            visited = [s["category"] for t in store.list(owner(b)) for s in t["stops"] if s.get("category")]
        return nat.recommend(b.get("interests") or [], b.get("city") or None, visited, int(num(b, "limit", 8, 1, 30)))
    post("/places/recommend", recommend)

    def nearest(b):
        kinds = tuple(b.get("types") or ("hospital", "clinic"))
        goals = list(b.get("goals") or []) or [i for i, n in trip.nodes.items() if n["type"] in kinds]
        if not goals:
            raise ValueError("no place of that type")
        return trip.nearest(b.get("from"), goals, hour_of(b), bool(b.get("rain")), bool(b.get("weekend")))
    post("/nearest", nearest)
    return app


app = create_app() if os.environ.get("AUTOSTART", "1") == "1" else None
