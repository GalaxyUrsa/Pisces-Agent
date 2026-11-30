#!/bin/bash
set -e

cd "$(dirname "$0")"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"

python=".venv/bin/python"
vite="node_modules/vite/bin/vite.js"
backend="http://127.0.0.1:8000"
workbench="http://127.0.0.1:5173"
started=()

cleanup() {
  for process in "${started[@]}"; do
    kill "$process" 2>/dev/null || true
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

port_in_use() {
  lsof -nP -iTCP:"$1" -sTCP:LISTEN -t >/dev/null 2>&1
}

wait_for() {
  local url="$1" marker="$2" attempt
  for ((attempt = 0; attempt < 30; attempt++)); do
    if curl -fs --max-time 1 "$url" | grep -Fq "$marker"; then return 0; fi
    sleep 1
  done
  printf '服务未就绪或端口被其他应用占用：%s\n' "$url" >&2
  return 1
}

if ! port_in_use 8000; then
  if [[ ! -x "$python" ]] || ! "$python" -c 'import uvicorn, fastapi' 2>/dev/null; then
    printf '缺少 Python 环境或依赖，请先按 backend/README.md 安装。\n' >&2
    exit 1
  fi
  "$python" -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 &
  started+=("$!")
fi
wait_for "$backend/openapi.json" "Pisces Agent API"

if ! port_in_use 5173; then
  if ! command -v node >/dev/null || [[ ! -f "frontend/$vite" ]]; then
    printf '缺少 Node.js 或前端依赖，请先按 backend/README.md 安装。\n' >&2
    exit 1
  fi
  (cd frontend && exec node "$vite" --host 127.0.0.1 --port 5173 --strictPort) &
  started+=("$!")
fi
wait_for "$workbench/" "<title>Pisces-Agent</title>"
wait_for "$workbench/v1/conversations" "["

printf '工作台已就绪：%s/\n' "$workbench"
open "$workbench/"
if (( ${#started[@]} )); then
  printf '按 Ctrl+C 停止本窗口启动的服务。\n'
  wait "${started[@]}"
fi
