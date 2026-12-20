#!/usr/bin/env bash
# Hit every endpoint once and fail loudly if anything is off.
#   ./scripts/smoke-test.sh http://127.0.0.1:8000 change-me-demo-token
set -uo pipefail

BASE="${1:-http://127.0.0.1:8000}"
TOKEN="${2:-change-me-demo-token}"
FAILED=0

check() { # name expected_status actual_status
  if [ "$2" = "$3" ]; then
    printf 'PASS  %-42s %s\n' "$1" "$3"
  else
    printf 'FAIL  %-42s expected %s got %s\n' "$1" "$2" "$3"
    FAILED=1
  fi
}

status() { # method path [json] [token]
  local method="$1" path="$2" body="${3:-}" token="${4:-}"
  local args=(-s -o /tmp/smoke-body.json -w '%{http_code}' -X "$method" "$BASE$path")
  [ -n "$body" ] && args+=(-H 'Content-Type: application/json' -d "$body")
  [ -n "$token" ] && args+=(-H "X-API-Token: $token")
  curl "${args[@]}"
}

check "GET /health" 200 "$(status GET /health)"
check "GET /ready" 200 "$(status GET /ready)"
check "POST /api/tasks without token" 401 "$(status POST /api/tasks '{"title":"x"}')"
check "POST /api/tasks with token" 201 "$(status POST /api/tasks '{"title":"smoke test","priority":1}' "$TOKEN")"
TASK_ID=$(python3 -c "import json;print(json.load(open('/tmp/smoke-body.json'))['id'])" 2>/dev/null || true)
check "GET the task back" 200 "$(status GET "/api/tasks/$TASK_ID")"
check "POST with an empty title" 422 "$(status POST /api/tasks '{"title":""}' "$TOKEN")"
check "GET an unknown task" 404 "$(status GET /api/tasks/nope)"
check "DELETE the task" 204 "$(status DELETE "/api/tasks/$TASK_ID" "" "$TOKEN")"
check "GET /metrics" 200 "$(status GET /metrics)"

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All checks passed."
else
  echo "Some checks failed."
fi
exit "$FAILED"
