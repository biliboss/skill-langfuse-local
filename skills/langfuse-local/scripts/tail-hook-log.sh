#!/usr/bin/env bash
# tail-hook-log.sh — Follow the Langfuse Stop-hook log in real time
# Usage: tail-hook-log.sh

set -euo pipefail

LOG_FILE="${HOME}/.claude/state/langfuse_hook.log"

if [[ ! -f "$LOG_FILE" ]]; then
  echo "no hook log yet — Stop hook hasn't fired"
  exit 0
fi

tail -F "$LOG_FILE"
