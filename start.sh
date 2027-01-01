#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

if [[ ! -f "$ROOT/frontend/dist/index.html" ]]; then
  echo "[workbench] frontend/dist 未构建，正在自动编译前端..."
  (cd "$ROOT/frontend" && npm install && npm run build)
fi

ARGS=()
if [[ -n "${WORKBENCH_HOST:-}" ]]; then
  ARGS+=(--host "$WORKBENCH_HOST")
fi
if [[ -n "${WORKBENCH_PORT:-}" ]]; then
  ARGS+=(--port "$WORKBENCH_PORT")
fi

DISPLAY_HOST="${WORKBENCH_HOST:-127.0.0.1}"
DISPLAY_PORT="${WORKBENCH_PORT:-8765}"
echo "[workbench] 正在启动每日热点工作台（默认 http://${DISPLAY_HOST}:${DISPLAY_PORT}，可在 .env 覆盖）"
echo "[workbench] Muse 投喂收件箱目录 -> $ROOT/inbox/"
exec uv run --directory "$ROOT/backend" workbench serve ${ARGS[@]+"${ARGS[@]}"}
