#!/usr/bin/env bash
# down.sh — Stop the local Langfuse docker-compose stack (data volumes preserved).
# Usage:
#   down.sh
#   LF_COMPOSE=/path/dc.yml down.sh
#
# Environment overrides:
#   LF_COMPOSE  — path to docker-compose file (same resolution logic as up.sh)
#                 Default: ${LF_COMPOSE:-$HOME/.langfuse-local/docker-compose.yml}

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

LF_COMPOSE="${LF_COMPOSE:-$HOME/.langfuse-local/docker-compose.yml}"

if [[ ! -f "$LF_COMPOSE" ]]; then
  echo "[down.sh] ERROR: No docker-compose file found at $LF_COMPOSE." >&2
  echo "[down.sh]        Provide one via LF_COMPOSE or run up.sh first." >&2
  exit 1
fi

echo "[down.sh] Stopping Langfuse stack using: $LF_COMPOSE"
docker compose -p langfuse-local -f "$LF_COMPOSE" down

echo ""
echo "[down.sh] Stack stopped. Data preserved in named volumes:"
echo "   langfuse_postgres_data"
echo "   langfuse_clickhouse_data"
echo "   langfuse_redis_data"
echo "   langfuse_minio_data"
echo ""
echo "[down.sh] To remove data volumes permanently (destructive!):"
echo "   docker compose -p langfuse-local -f $LF_COMPOSE down --volumes"
