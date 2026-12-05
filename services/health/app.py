"""Health service: urgency triage (educational demo, not medical advice)."""
import os
from pathlib import Path

from domains.health import HealthTriage
from domains.trip import TrafficModel, TripPlanner
from svc.base import hour_of, make_service, num

MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).parent / "models"))


def create_app(model_dir=MODEL_DIR, retrain=None):
    retrain = os.environ.get("RETRAIN") == "1" if retrain is None else retrain
    app = make_service("health")
    # the triage finds the nearest facility on the same road graph, so it embeds the trip library
    trip = TripPlanner(TrafficModel.build(model_dir, retrain))
    health = HealthTriage.build(model_dir, trip, retrain)
    post = app.post_json

    @app.get("/meta")
    def meta():
        return health.public_meta()

    @app.get("/models")
    def models():
        return {**{k: v for k, v in health.metrics.items() if k not in ("vocab", "intents", "linear_scorer")},
                "questions": health.metrics["questions"]}

    post("/triage", lambda b: health.triage(
        b.get("symptoms") or [], b.get("age", "adult"), num(b, "days", 1, 0, 60),
        b.get("location") or None, hour_of(b), bool(b.get("rain")), bool(b.get("weekend"))))
    post("/questions", lambda b: health.questions())
    return app


app = create_app() if os.environ.get("AUTOSTART", "1") == "1" else None
