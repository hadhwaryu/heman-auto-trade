#!/usr/bin/env bash
# Post-deploy smoke test: the app answers on its health endpoint and home page.
# Usage: scripts/smoke.sh https://staging.example.com
# Retries (default 12 x 10s) to allow the new version to start. Override: SMOKE_ATTEMPTS, SMOKE_WAIT.
set -euo pipefail

BASE_URL="${1:?usage: scripts/smoke.sh <base-url>}"
BASE_URL="${BASE_URL%/}"
HEALTH_PATH="${HEALTH_PATH:-/health}"
ATTEMPTS="${SMOKE_ATTEMPTS:-12}"
WAIT="${SMOKE_WAIT:-10}"

check() {
  curl -fsS --max-time 10 -o /dev/null -w "%{http_code}" "$1"
}

for attempt in $(seq 1 "$ATTEMPTS"); do
  if code=$(check "$BASE_URL$HEALTH_PATH") && [ "$code" = "200" ]; then
    echo "Health OK ($BASE_URL$HEALTH_PATH)"
    home=$(check "$BASE_URL/") || { echo "Home page failed" >&2; exit 1; }
    echo "Home page OK ($home)"
    exit 0
  fi
  echo "Attempt $attempt/$ATTEMPTS: not healthy yet, retrying in ${WAIT}s"
  sleep "$WAIT"
done

echo "::error::Smoke test failed: $BASE_URL$HEALTH_PATH never returned 200" >&2
exit 1
