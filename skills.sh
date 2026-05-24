#!/usr/bin/env bash
# skills.sh — alias for setup.sh.
# Convention: some installers (npx skills add) expect a top-level skills.sh.
exec "$(dirname "$0")/setup.sh" "$@"
