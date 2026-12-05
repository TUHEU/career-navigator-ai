"""Score the offline intent model on the held-out phrasings in services/brain/tests/intent_cases.py.

    python scripts/eval_intents.py            # prints accuracy, per-intent recall and every miss
"""
from __future__ import annotations

import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "services" / "brain"), str(ROOT / "services" / "brain" / "tests")]

from brain.offline_assistant import Assistant  # noqa: E402
from intent_cases import CASES  # noqa: E402


def build_assistant(out=None):
    trip = json.loads((ROOT / "services" / "trip" / "data" / "yaounde.json").read_text(encoding="utf-8"))
    car = json.loads((ROOT / "services" / "career" / "data" / "career.json").read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in trip["nodes"]}
    hub = SimpleNamespace(trip=SimpleNamespace(nodes=nodes, name=lambda i: nodes[i]["name"]),
                          career=SimpleNamespace(skills=car["skills"], roles=car["roles"]))
    return Assistant.build(hub, out or tempfile.mkdtemp(), True)


def predicted(a, text, threshold=None):
    intent, conf, _ = a.classify(text)
    return ("fallback" if conf < (threshold or a.MIN_CONFIDENCE) else intent), conf


def score(a, cases, threshold=None):
    ok, per, misses = 0, defaultdict(lambda: [0, 0]), []
    for text, want in cases:
        got, conf = predicted(a, text, threshold)
        per[want][1] += 1
        if got == want:
            ok += 1
            per[want][0] += 1
        else:
            misses.append((text, want, got, conf))
    return ok, per, misses


def main():
    import time
    which = sys.argv[1] if len(sys.argv) > 1 else "dev"
    cases = CASES
    if which in ("blind", "fresh"):
        import intent_blind
        cases = intent_blind.BLIND if which == "blind" else intent_blind.FRESH
    t = time.time()
    a = build_assistant()
    print(f"trained in {time.time() - t:.1f}s  vocab={len(a.metrics['vocab'])}  "
          f"val={a.metrics['validation_accuracy']}  threshold={a.MIN_CONFIDENCE}")
    ok, per, misses = score(a, cases)
    print(f"{which}: accuracy {ok}/{len(cases)} = {ok / len(cases):.3f}")
    for k, (g, n) in sorted(per.items()):
        print(f"  {k:16s} {g}/{n}")
    for text, want, got, conf in misses:
        print(f"MISS {text!r}: wanted {want}, got {got} ({conf:.2f})")
    if which == "dev":
        print("threshold sweep:", {th: score(a, cases, th)[0] for th in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9)})


if __name__ == "__main__":
    main()
