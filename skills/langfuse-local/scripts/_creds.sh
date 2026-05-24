#!/usr/bin/env bash
# _creds.sh — sourced helper: exports LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL
# Envless-only resolution — no plaintext cache.
# Usage: source "$(dirname "${BASH_SOURCE[0]}")/_creds.sh"
#
# Callers: source this file. On success, LANGFUSE_* vars are exported in the
# caller's shell. On failure, prints to stderr and exits 1 (caller aborts).

set -euo pipefail

if ! command -v envless &>/dev/null; then
  echo "[langfuse-local/_creds.sh] ERROR: 'envless' is not installed or not in PATH." >&2
  exit 1
fi

# Detect whether envless holds any LANGFUSE_ keys at all
if ! envless list 2>/dev/null | grep -q 'LANGFUSE_'; then
  echo "[langfuse-local/_creds.sh] ERROR: No LANGFUSE_ keys found in envless store." >&2
  echo "  Add them with:" >&2
  echo "    envless set LANGFUSE_PUBLIC_KEY  <pk-lf-...>" >&2
  echo "    envless set LANGFUSE_SECRET_KEY  <sk-lf-...>" >&2
  echo "    envless set LANGFUSE_BASE_URL    http://localhost:3000   # optional" >&2
  exit 1
fi

# Pull all env vars from an envless-wrapped process and export any LANGFUSE_* ones
while IFS='=' read -r k v; do
  case "$k" in
    LANGFUSE_*)
      # Re-assemble value in case it contained '=' characters
      export "$k=$v"
      ;;
  esac
done < <(envless exec -- env 2>/dev/null)

# Validate mandatory keys
if [[ -z "${LANGFUSE_PUBLIC_KEY:-}" ]]; then
  echo "[langfuse-local/_creds.sh] ERROR: LANGFUSE_PUBLIC_KEY missing after envless exec." >&2
  exit 1
fi
if [[ -z "${LANGFUSE_SECRET_KEY:-}" ]]; then
  echo "[langfuse-local/_creds.sh] ERROR: LANGFUSE_SECRET_KEY missing after envless exec." >&2
  exit 1
fi

# LANGFUSE_BASE_URL is optional in envless; default to localhost
export LANGFUSE_BASE_URL="${LANGFUSE_BASE_URL:-http://localhost:3000}"
