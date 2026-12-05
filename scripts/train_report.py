"""Train every model from scratch and print its held-out metrics.

    python scripts/train_report.py            # trains into a temp folder, nothing is overwritten
    python scripts/train_report.py --keep     # also writes services/*/models/*.json (what Docker does at build)

Each domain service runs in its own interpreter because they all call their package `domains`.
The intent model of the brain's offline assistant is trained in-process against the JSON data files.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent

SNIPPET = {
    "trip": "from domains.trip import TrafficModel as M; m = M.build(d, True)",
    "career": "from domains.career import CareerAdvisor as M; m = M.build(d, True)",
    "queue": "from domains.queue_sim import QueueDesk as M; m = M.build(d, True)",
    "health": ("from domains.trip import TrafficModel as T; from domains.health import HealthTriage as M; "
               "m = M.build(d, T.build(d, True), True)"),
}
RUN = ("import json, sys; d = sys.argv[1]; {snip}; "
       "print(json.dumps({{k: v for k, v in m.metrics.items() "
       "if k not in ('vocab', 'intents', 'linear_scorer', 'questions')}}))")
HIDDEN = ("vocab", "intents")


def run_service(svc: str, out: Path) -> dict:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": os.pathsep.join([str(ROOT / "common"), str(ROOT / "services" / svc)])}
    code = RUN.format(snip=SNIPPET[svc])
    p = subprocess.run([sys.executable, "-c", code, str(out)], cwd=ROOT / "services" / svc, env=env,
                       capture_output=True, text=True)
    if p.returncode:
        return {"error": (p.stderr.strip().splitlines() or ["failed"])[-1]}
    return json.loads(p.stdout.strip().splitlines()[-1])


def intent_report(out: Path) -> dict:
    sys.path[:0] = [str(ROOT / "common"), str(ROOT / "services" / "brain")]
    from brain.offline_assistant import Assistant

    trip = json.loads((ROOT / "services" / "trip" / "data" / "yaounde.json").read_text(encoding="utf-8"))
    car = json.loads((ROOT / "services" / "career" / "data" / "career.json").read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in trip["nodes"]}
    hub = SimpleNamespace(trip=SimpleNamespace(nodes=nodes, name=lambda i: nodes[i]["name"]),
                          career=SimpleNamespace(skills=car["skills"], roles=car["roles"]))
    a = Assistant.build(hub, out, True)
    return {k: v for k, v in a.metrics.items() if k not in HIDDEN}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="write the trained models into services/*/models")
    args = ap.parse_args()
    for svc in SNIPPET:
        out = ROOT / "services" / svc / "models" if args.keep else Path(tempfile.mkdtemp())
        out.mkdir(parents=True, exist_ok=True)
        print(f"== {svc}")
        print(json.dumps(run_service(svc, out), indent=2))
    out = ROOT / "services" / "brain" / "models" if args.keep else Path(tempfile.mkdtemp())
    out.mkdir(parents=True, exist_ok=True)
    print("== brain (offline intent model)")
    print(json.dumps(intent_report(out), indent=2))


if __name__ == "__main__":
    main()
