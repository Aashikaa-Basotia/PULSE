#!/usr/bin/env bash
set -euo pipefail

export POSTGRES_PORT="${POSTGRES_PORT:-5433}"
export API_PORT="${API_PORT:-8001}"
export PAYMENT_PORT="${PAYMENT_PORT:-8002}"
export INVENTORY_PORT="${INVENTORY_PORT:-8003}"

export DATABASE_URL="postgresql://pulse:pulse@localhost:${POSTGRES_PORT}/pulse"
export API_URL="http://localhost:${API_PORT}"
export PAYMENT_URL="http://localhost:${PAYMENT_PORT}"
export INVENTORY_URL="http://localhost:${INVENTORY_PORT}"

echo "==> Starting PULSE stack with 5 worker containers..."
docker compose up -d --build --wait --scale worker=5

echo "==> Running chaos test suite..."
if [[ -x ".venv/bin/pytest" ]]; then
  PYTEST=".venv/bin/pytest"
else
  PYTEST="pytest"
fi

if "${PYTEST}" tests/chaos/test_chaos.py -v -s; then
  echo "PASS: Chaos test suite succeeded."
else
  echo "FAIL: Chaos test suite failed."
  exit 1
fi
