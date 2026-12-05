#!/usr/bin/env bash
# Run every service as a plain process (no Docker). Ports: gateway 8080, trip 9001, career 9002, health 9003, queue 9004, brain 9005.
set -e
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}
export TRIP_URL=http://127.0.0.1:9001 CAREER_URL=http://127.0.0.1:9002 HEALTH_URL=http://127.0.0.1:9003 \
       QUEUE_URL=http://127.0.0.1:9004 BRAIN_URL=http://127.0.0.1:9005
run() { # name port
  (cd services/$1 && PYTHONPATH=../../common:. exec $PY -m uvicorn app:app --host 127.0.0.1 --port $2 --log-level warning) &
}
run trip 9001; run career 9002; run health 9003; run queue 9004; run brain 9005
sleep 1
(cd services/gateway && PYTHONPATH=../../common:. exec $PY -m uvicorn app:app --host 127.0.0.1 --port ${PORT:-8080} --log-level warning) &
echo "Open http://127.0.0.1:${PORT:-8080}   (Ctrl+C stops everything)"
trap 'kill 0' INT TERM
wait
