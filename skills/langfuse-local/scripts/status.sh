#!/usr/bin/env bash
# status.sh — One-screen Langfuse stack dashboard.
# Shows: container state, resource usage, health check, hook log mtime, latest trace timestamp.
# Usage: status.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

LF_COMPOSE="${LF_COMPOSE:-$HOME/.langfuse-local/docker-compose.yml}"
LF_BASE_URL="${LF_BASE_URL:-http://localhost:3000}"

if [[ ! -f "$LF_COMPOSE" ]]; then
  echo "[status.sh] WARNING: No docker-compose file found at $LF_COMPOSE — container table skipped." >&2
  LF_COMPOSE=""
fi

DIVIDER="─────────────────────────────────────────────────────────────"

echo "$DIVIDER"
echo " Langfuse Local — Status Dashboard"
echo " $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo "$DIVIDER"

# --- 1. Container state ---
echo ""
echo "## Containers"
if [[ -n "$LF_COMPOSE" ]]; then
  docker compose -p langfuse-local -f "$LF_COMPOSE" ps 2>/dev/null || echo "  (docker compose ps failed — is Docker running?)"
else
  echo "  (no compose file — skipped)"
fi

# --- 2. Resource usage (only langfuse-related containers) ---
echo ""
echo "## Resource Usage"
docker ps --filter name=langfuse-local- --format '{{.Names}}' 2>/dev/null \
  | xargs -r docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}' 2>/dev/null \
  || echo "  (no langfuse-local containers running)"

# --- 3. Health endpoint ---
echo ""
echo "## Health"
HEALTH_CODE=$(curl -sf -o /dev/null -w '%{http_code}' "${LF_BASE_URL}/api/public/health" 2>/dev/null || true)
HEALTH_BODY=$(curl -sf "${LF_BASE_URL}/api/public/health" 2>/dev/null || true)
if [[ "$HEALTH_CODE" == "200" ]]; then
  echo "  ok (HTTP 200) — ${HEALTH_BODY}"
else
  echo "  down (HTTP ${HEALTH_CODE:-none})"
fi

# --- 4. Hook log mtime ---
echo ""
echo "## Stop-hook Log"
HOOK_LOG="$HOME/.claude/state/langfuse_hook.log"
if [[ -f "$HOOK_LOG" ]]; then
  MTIME=$(stat -f '%Sm' "$HOOK_LOG" 2>/dev/null || echo "unknown")
  echo "  Last modified : $MTIME"
  echo "  Size          : $(du -sh "$HOOK_LOG" | cut -f1)"
else
  echo "  no log yet (Stop hook hasn't fired, or TRACE_TO_LANGFUSE not enabled)"
fi

# --- 5. Latest trace timestamp via API ---
echo ""
echo "## Latest Trace"
# Source creds quietly; if they fail, skip trace lookup gracefully
if source "$SCRIPT_DIR/_creds.sh" 2>/dev/null; then
  LATEST=$(curl -sS \
    --user "${LANGFUSE_PUBLIC_KEY}:${LANGFUSE_SECRET_KEY}" \
    --header "Accept: application/json" \
    "${LF_BASE_URL}/api/public/traces?limit=1" 2>/dev/null \
    | jq -r '.data[0].timestamp // "no traces"' 2>/dev/null || echo "api error")
  echo "  Latest trace  : $LATEST"
else
  echo "  (credentials unavailable — trace lookup skipped)"
fi

echo ""
echo "$DIVIDER"
echo " Tip: bash $SCRIPT_DIR/up.sh   |  bash $SCRIPT_DIR/down.sh   |  bash $SCRIPT_DIR/open-ui.sh"
echo "$DIVIDER"
