#!/usr/bin/env bash
# Submit a sample job to the running API.
set -euo pipefail
HOST="${HOST:-http://localhost:8000}"
TYPE="${1:-echo}"

case "$TYPE" in
  echo)      PAYLOAD='{"hello":"world"}' ;;
  factorial) PAYLOAD='{"n":10}' ;;
  fail)      PAYLOAD='{"reason":"smoke test failure"}' ;;
  sleep)     PAYLOAD='{"seconds":1}' ;;
  *) echo "unknown job type: $TYPE"; exit 1 ;;
esac

curl -fsS -X POST "$HOST/jobs" \
  -H 'Content-Type: application/json' \
  -d "{\"type\":\"$TYPE\",\"payload\":$PAYLOAD}"
echo
