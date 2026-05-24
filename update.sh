#!/usr/bin/env bash
# update.sh — pull latest changes and refresh symlinks.
set -euo pipefail

cd "$(dirname "$0")"
git pull --ff-only
./setup.sh "$@"
