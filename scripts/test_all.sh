#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}
for s in trip career health queue brain gateway; do
  echo "== $s"; (cd services/$s && $PY -m pytest -q -p no:cacheprovider tests)
done
echo "== ingest scripts"; $PY -m pytest -q -p no:cacheprovider tests
