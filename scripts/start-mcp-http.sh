#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

# Let Settings read .env without executing it as a shell script.
ARGS=("$@")
exec uv run --directory "$ROOT/backend" workbench mcp-http ${ARGS[@]+"${ARGS[@]}"}
