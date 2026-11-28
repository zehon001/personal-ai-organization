#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
if ! command -v npm >/dev/null; then
  for bindir in "$HOME"/.nvm/versions/node/*/bin; do
    if [[ -x "$bindir/npm" ]]; then export PATH="$bindir:$PATH"; fi
  done
fi
if [[ -z "${PAO_DATABASE_URL:-}" ]]; then
  scripts/db.sh start
  export PAO_DATABASE_URL="$(scripts/db.sh url)"
fi
if [[ ! -x .venv/bin/python || ! -d apps/web/node_modules ]]; then
  echo "请先按 README 安装 Python 和前端依赖。" >&2
  exit 1
fi
for port in 5173 8875; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null; then echo "开发端口 $port 已占用" >&2; exit 1; fi
done
.venv/bin/python -m apps.api.worker &
worker=$!
.venv/bin/python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8875 --no-proxy-headers &
api=$!
apps/web/node_modules/.bin/vite --config apps/web/vite.config.ts apps/web --host 127.0.0.1 --port 5173 --strictPort &
web=$!
model=""
if [[ -f .local/models/qwen2.5-0.5b-instruct-q4_k_m.gguf ]] && command -v llama-server >/dev/null; then
  .venv/bin/python -m scripts.model_service &
  model=$!
fi
cleanup(){ kill "$web" "$api" "$worker" 2>/dev/null || true; if [[ -n "$model" ]]; then kill "$model" 2>/dev/null || true; fi; }
trap cleanup EXIT
trap 'exit 0' INT TERM
while kill -0 "$api" "$worker" "$web" 2>/dev/null; do sleep 1; done
exit 1
