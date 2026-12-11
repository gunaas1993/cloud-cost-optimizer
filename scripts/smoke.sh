#!/usr/bin/env bash
# Smoke test (design 15): start the containers, then check /healthz, /readyz,
# POST /api/v1/demo/seed, GET /api/v1/summary, and that the dashboard is served.
#
# Usage: scripts/smoke.sh            build and start with Docker Compose, then check
#        BASE_URL=http://host scripts/smoke.sh --no-start   check a running deployment
# Set CCO_API_KEY when the server requires an API key. The containers keep running;
# stop them with `docker compose down` (add -v to delete the database volume).
set -euo pipefail

cd "$(dirname "$0")/.."
BASE_URL="${BASE_URL:-http://localhost:${CCO_HTTP_PORT:-8000}}"
TIMEOUT_SECONDS="${TIMEOUT_SECONDS:-180}"
AUTH=()
[[ -n "${CCO_API_KEY:-}" ]] && AUTH=(-H "X-API-Key: ${CCO_API_KEY}")

fail() { echo "smoke: FAIL: $*" >&2; exit 1; }
# ${AUTH[@]+...} keeps an empty array safe under `set -u` in bash 3.2 (macOS).
api() { curl -fsS --max-time 90 ${AUTH[@]+"${AUTH[@]}"} "$@"; }

if [[ "${1:-}" != "--no-start" ]]; then
  docker compose up --build -d
fi

echo "smoke: waiting up to ${TIMEOUT_SECONDS}s for ${BASE_URL}/healthz"
deadline=$((SECONDS + TIMEOUT_SECONDS))
until curl -fsS --max-time 5 "${BASE_URL}/healthz" >/dev/null 2>&1; do
  ((SECONDS < deadline)) || fail "/healthz did not answer in ${TIMEOUT_SECONDS}s"
  sleep 3
done
echo "smoke: /healthz ok"

ready=$(curl -fsS --max-time 10 "${BASE_URL}/readyz") || fail "/readyz failed"
grep -q '"ready"' <<<"$ready" || fail "/readyz is not ready: $ready"
echo "smoke: /readyz ok"

run=$(api -X POST "${BASE_URL}/api/v1/demo/seed") || fail "POST /api/v1/demo/seed failed"
grep -q '"succeeded"' <<<"$run" || fail "the demo analysis did not succeed: $run"
echo "smoke: demo seed ok"

summary=$(api "${BASE_URL}/api/v1/summary") || fail "GET /api/v1/summary failed"
open=$(python3 -c 'import json, sys; print(json.load(sys.stdin)["open_findings"])' <<<"$summary")
((open > 0)) || fail "the summary shows no open findings"
echo "smoke: summary ok (${open} open findings)"

page=$(curl -fsS --max-time 10 "${BASE_URL}/") || fail "GET / failed"
grep -q 'id="root"' <<<"$page" || fail "the dashboard is not served at /"
echo "smoke: dashboard ok"
echo "smoke: PASS"
