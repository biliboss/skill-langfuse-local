#!/usr/bin/env bash
# open-ui.sh — Open the Langfuse UI in the browser.
# On macOS: uses `open` to launch the sign-in page.
# Auto-login via Playwright lives in SKILL.md instructions (MCP tool, not this script).
# This script just opens the browser and exits 0.
# Usage: open-ui.sh

set -euo pipefail

LF_BASE_URL="${LF_BASE_URL:-http://localhost:3000}"
SIGNIN_URL="${LF_BASE_URL}/auth/sign-in"

echo "[open-ui.sh] Opening: $SIGNIN_URL"

if command -v open &>/dev/null; then
  # macOS path
  open "$SIGNIN_URL"
  echo "[open-ui.sh] Browser opened."
else
  # Non-macOS fallback (Linux / CI)
  echo "[open-ui.sh] WARNING: 'open' command not available (non-macOS?)." >&2
  echo "[open-ui.sh] Navigate manually to: $SIGNIN_URL" >&2
fi

echo ""
echo "[open-ui.sh] Credentials are stored in envless — run:"
echo "   envless get LANGFUSE_PUBLIC_KEY   # for the API key (public)"
echo ""
echo "[open-ui.sh] For auto-login, follow the Playwright flow in SKILL.md."

exit 0
