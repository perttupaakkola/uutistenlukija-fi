#!/usr/bin/env bash
# Prepared replacement for the engine wrapper; install only during authorized cut-over.
# No --execute default. For live operation, pass the explicit --execute argument.
set -euo pipefail
unset PYTHONPATH
PY=/home/pertt/.hermes/hermes-agent/venv/bin/python
LANE=/home/pertt/.local/lib/uutistenlukija-release
SOURCE="${UUTIS_SOURCE_CHECKOUT:-/home/pertt/work/uutistenlukija}"
if [ "${1:-}" != --deploy-only ]; then
  script="$(realpath -- "${1:?guarded edit script required}")"
  shift
  "$PY" -B "$LANE/source_edit.py" --repo "$SOURCE" -- bash "$script"
else
  shift
fi
branch="$(git -C "$SOURCE" branch --show-current)"
test -n "$branch"
exec "$PY" -B "$LANE/ship.py" "$branch" --repo "$SOURCE" --config "$SOURCE/config.json" "$@"
