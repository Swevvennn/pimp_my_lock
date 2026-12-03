#!/usr/bin/env bash
# Backward-compatible wrapper around pimp_my_lock.py
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/pimp_my_lock.py" "$@"
