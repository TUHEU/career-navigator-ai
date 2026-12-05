"""Run every test suite of the project and print one summary.

    python scripts/run_all_tests.py            # unit tests of each service + repo-wide tests (+ live-stack smoke tests if a stack answers)
    python scripts/run_all_tests.py brain trip # only some suites

Each service is tested in its own process because every service has a package called `domains`.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = [(name, ROOT / "services" / name) for name in ("trip", "career", "health", "queue", "brain", "gateway")] + [("repo", ROOT)]


def main(argv):
    wanted = set(argv)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    rows, failed = [], False
    for name, cwd in SUITES:
        if wanted and name not in wanted:
            continue
        t = time.time()
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=cwd, env=env, capture_output=True, text=True)
        last = (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1]
        rows.append((name, "ok" if r.returncode == 0 else "FAILED", last, time.time() - t))
        if r.returncode != 0:
            failed = True
            print(f"\n----- {name} -----\n{r.stdout[-3000:]}{r.stderr[-1000:]}")
    print()
    for name, state, last, secs in rows:
        print(f"{name:<8} {state:<7} {secs:5.1f}s  {last}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
