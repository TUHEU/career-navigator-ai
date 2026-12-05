"""Queue service: counter recommendation, GA ticket scheduling, PSO dispatch tuning."""
import os
from pathlib import Path

from domains.queue_sim import QueueDesk
from svc.base import hour_of, make_service, num

MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).parent / "models"))


def create_app(model_dir=MODEL_DIR, retrain=None):
    retrain = os.environ.get("RETRAIN") == "1" if retrain is None else retrain
    app = make_service("queue")
    queue = QueueDesk.build(model_dir, retrain)
    post = app.post_json

    @app.get("/meta")
    def meta():
        return queue.public_meta()

    @app.get("/models")
    def models():
        return {k: v for k, v in queue.metrics.items() if k not in ("vocab", "intents", "questions", "linear_scorer")}

    def cell(b):
        c = b.get("cell") or [0, 0]
        if not (isinstance(c, (list, tuple)) and len(c) == 2):
            raise ValueError("'cell' must be [row, col]")
        return int(c[0]), int(c[1])

    post("/recommend", lambda b: queue.recommend(b.get("service"), cell(b), b.get("queue"), hour_of(b),
                                                 int(num(b, "priority", 1, 1, 3))))
    post("/schedule", lambda b: queue.schedule(
        b.get("tickets") or queue.demo_tickets(int(num(b, "n", 10, 2, 30)), int(num(b, "seed", 1))),
        hour_of(b), b.get("busy")))
    post("/tune", lambda b: queue.tune_dispatch())
    return app


app = create_app() if os.environ.get("AUTOSTART", "1") == "1" else None
