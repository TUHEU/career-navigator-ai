"""Repo-wide invariants: shared copies stay identical and the model trainer behaves."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))

from core.nn import MLP  # noqa: E402
from core.text import normalize  # noqa: E402


def test_health_keeps_an_identical_copy_of_the_trip_library():
    # each Docker image only contains its own service folder, so health carries a copy of trip's code and map
    for rel in ("domains/trip.py", "data/yaounde.json"):
        assert (ROOT / "services/trip" / rel).read_bytes() == (ROOT / "services/health" / rel).read_bytes(), rel


def test_aliases_point_at_exactly_one_skill_and_one_role():
    data = json.loads((ROOT / "services/career/data/career.json").read_text(encoding="utf-8"))
    for kind in ("skills", "roles"):
        owner = {}
        for ident, item in data[kind].items():
            for a in [item["name"], *item["aliases"]]:
                n = normalize(a)
                assert owner.setdefault(n, ident) == ident, f"{kind[:-1]} alias '{a}' used by {owner[n]} and {ident}"


def test_normalize_keeps_c_sharp_and_dotnet_apart_from_plain_words():
    assert normalize("C# and .NET, C++") == "csharp and dotnet cpp"
    assert normalize("Vitamin C, net income") == "vitamin c net income"


def test_mlp_early_stopping_keeps_the_best_weights():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 3))
    y = X[:, 0] * 2 - X[:, 1] + rng.normal(0, 0.3, 400)
    m = MLP([3, 32, 1], "regression", seed=1).fit(X[:300], y[:300], epochs=200, lr=0.02,
                                                  val=(X[300:], y[300:]), patience=5)
    assert len(m.loss_history) < 200                      # stopped early
    final_val = float(np.mean((m.predict(X[300:]) - y[300:]) ** 2))
    best_val = min(m.val_history) * float(m.y_sd[0]) ** 2   # val loss is in standardised units
    assert abs(final_val - best_val) < 1e-6               # restored the best epoch, not the last one
    restored = MLP.from_dict(m.to_dict())
    assert np.allclose(restored.predict(X[:5]), m.predict(X[:5]))
