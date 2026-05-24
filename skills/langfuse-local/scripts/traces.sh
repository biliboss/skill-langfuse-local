#!/usr/bin/env bash
# traces.sh — Query Langfuse traces via public API
# Usage:
#   traces.sh                     → recent global traces (limit 10)
#   traces.sh <session-id>        → traces filtered by sessionId (limit 10)
#   traces.sh <session-id> <n>    → traces filtered by sessionId (limit n)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Load credentials (exports LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL)
# shellcheck source=_creds.sh
source "$SCRIPT_DIR/_creds.sh"

SESSION_ID="${1:-}"
LIMIT="${2:-10}"

# Pick pretty-printer: python3.12 preferred (avoids 3.14 pyexpat ABI break), fall back to python3
if [[ -x /opt/homebrew/bin/python3.12 ]]; then
  PYTHON=/opt/homebrew/bin/python3.12
elif command -v python3 &>/dev/null; then
  PYTHON=python3
else
  PYTHON=python
fi

# Build URL
BASE="${LANGFUSE_BASE_URL%/}"
URL="${BASE}/api/public/traces?limit=${LIMIT}"
if [[ -n "$SESSION_ID" ]]; then
  URL="${URL}&sessionId=${SESSION_ID}"
  echo "# Langfuse traces — session: ${SESSION_ID}  limit: ${LIMIT}" >&2
else
  echo "# Langfuse traces — recent global  limit: ${LIMIT}" >&2
fi
echo "# ${URL}" >&2
echo "" >&2

curl --silent --fail \
  --user "${LANGFUSE_PUBLIC_KEY}:${LANGFUSE_SECRET_KEY}" \
  --header "Accept: application/json" \
  "${URL}" \
  | "$PYTHON" -m json.tool
