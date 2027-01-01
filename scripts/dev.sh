#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

if [[ ! -d "$ROOT/backend" || ! -d "$ROOT/frontend" ]]; then
  echo "[dev] 错误：未找到 backend/ 或 frontend/ 目录（ROOT=$ROOT）" >&2
  exit 1
fi

if [[ ! -d "$ROOT/frontend/node_modules" ]]; then
  echo "[dev] 首次运行，正在安装前端依赖..."
  (cd "$ROOT/frontend" && npm install)
fi

BACK_PID=""
FRONT_PID=""
CLEANED=0

cleanup() {
  if [[ "$CLEANED" -eq 1 ]]; then
    return
  fi
  CLEANED=1
  trap - EXIT INT TERM
  if [[ -n "$BACK_PID" ]] && kill -0 "$BACK_PID" 2>/dev/null; then
    kill "$BACK_PID" 2>/dev/null || true
  fi
  if [[ -n "$FRONT_PID" ]] && kill -0 "$FRONT_PID" 2>/dev/null; then
    kill "$FRONT_PID" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[dev] 启动后端 API (http://127.0.0.1:8765) 与前端热重载 (http://127.0.0.1:5173)..."
(cd "$ROOT/backend" && exec uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8765 --reload) &
BACK_PID=$!

(cd "$ROOT/frontend" && exec npm run dev) &
FRONT_PID=$!

# macOS ships Bash 3.2 (no `wait -n`), so supervise both child PIDs cleanly.
EXIT_CODE=0
while true; do
  if ! kill -0 "$BACK_PID" 2>/dev/null; then
    wait "$BACK_PID" || EXIT_CODE=$?
    break
  fi
  if ! kill -0 "$FRONT_PID" 2>/dev/null; then
    wait "$FRONT_PID" || EXIT_CODE=$?
    break
  fi
  sleep 0.5
done

cleanup
exit "$EXIT_CODE"
