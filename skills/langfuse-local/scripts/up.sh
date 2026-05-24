#!/usr/bin/env bash
# up.sh — Bring up the local Langfuse docker-compose stack and wait until healthy.
# Usage:
#   up.sh                    # uses defaults
#   LF_COMPOSE=/path/dc.yml LF_BASE_URL=http://localhost:3000 up.sh
#
# Environment overrides:
#   LF_COMPOSE   — path to docker-compose file
#                  Resolution order:
#                    1. Explicit $LF_COMPOSE env (if set)
#                    2. ~/.langfuse-local/docker-compose.yml (user-overridable copy)
#                    3. ${SKILL_ROOT}/assets/docker-compose.langfuse.yml.template
#                       (copied to ~/.langfuse-local/ on first run — INFO logged)
#   LF_BASE_URL  — base URL to poll for health (default: http://localhost:3000)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

LF_BASE_URL="${LF_BASE_URL:-http://localhost:3000}"
TEMPLATE="$SKILL_ROOT/assets/docker-compose.langfuse.yml.template"
HOME_COMPOSE="$HOME/.langfuse-local/docker-compose.yml"

# Resolve compose file:
# 1. Explicit $LF_COMPOSE env — trust the caller.
# 2. User-overridable copy at ~/.langfuse-local/docker-compose.yml.
# 3. Vendored template — copy to ~/.langfuse-local/ on first run (cp -n, idempotent).
LF_COMPOSE="${LF_COMPOSE:-$HOME/.langfuse-local/docker-compose.yml}"

if [[ ! -f "$LF_COMPOSE" ]]; then
  if [[ -f "$TEMPLATE" ]]; then
    echo "[INFO up.sh] First run — copying template to $HOME_COMPOSE"
    mkdir -p "$HOME/.langfuse-local"
    cp -n "$TEMPLATE" "$HOME_COMPOSE"
    LF_COMPOSE="$HOME_COMPOSE"
    echo "[INFO up.sh] Edit $HOME_COMPOSE to customise before re-running if needed."
  else
    echo "[up.sh] ERROR: No docker-compose file found. Provide one via LF_COMPOSE or ensure:" >&2
    echo "         $TEMPLATE" >&2
    echo "         exists in the skill assets directory." >&2
    exit 1
  fi
fi

echo "[up.sh] docker compose file : $LF_COMPOSE"
echo "[up.sh] health endpoint     : $LF_BASE_URL/api/public/health"
echo ""

docker compose -p langfuse-local -f "$LF_COMPOSE" up -d

# Wait for /api/public/health to return HTTP 200
TIMEOUT=90
ELAPSED=0
INTERVAL=3

echo "[up.sh] Waiting for Langfuse health endpoint (timeout ${TIMEOUT}s)..."
while true; do
  HTTP_CODE=$(curl -sf -o /dev/null -w '%{http_code}' "${LF_BASE_URL}/api/public/health" 2>/dev/null || true)
  if [[ "$HTTP_CODE" == "200" ]]; then
    echo "[up.sh] Langfuse is healthy (HTTP 200). Stack is up."
    break
  fi

  if (( ELAPSED >= TIMEOUT )); then
    echo "[up.sh] ERROR: Langfuse did not become healthy within ${TIMEOUT}s (last HTTP status: ${HTTP_CODE:-none})." >&2
    echo "[up.sh] Try: docker compose -p langfuse-local -f $LF_COMPOSE logs --tail=40" >&2
    exit 1
  fi

  printf "[up.sh] ... %ds elapsed (HTTP %s)\n" "$ELAPSED" "${HTTP_CODE:-0}"
  sleep "$INTERVAL"
  ELAPSED=$(( ELAPSED + INTERVAL ))
done

echo ""
echo "[up.sh] Open the UI: open ${LF_BASE_URL}/auth/sign-in"
echo "[up.sh] Or run: bash $SCRIPT_DIR/open-ui.sh"
