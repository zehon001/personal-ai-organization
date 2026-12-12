#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
if ! command -v npm >/dev/null; then
  for bindir in "$HOME"/.nvm/versions/node/*/bin; do
    if [[ -x "$bindir/npm" ]]; then export PATH="$bindir:$PATH"; fi
  done
fi
if [[ ! -x .venv/bin/python || ! -d apps/web/node_modules ]]; then
  echo "请先按 README 安装 Python 和前端依赖。" >&2
  exit 1
fi
if [[ $# -ne 0 ]]; then
  if [[ $# -ne 2 || "$1" != "--restored" || "$2" != /* || ! -f "$2/pao.sqlite" ]]; then
    echo '使用 ./scripts/dev.sh [--restored 已恢复目录的绝对路径]' >&2
    exit 2
  fi
  export PAO_RESTORED_ROOT="$2"
fi
port=${PAO_PORT:-8876}
if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null; then
  echo "端口 $port 已有服务。如需另选端口，请设置 PAO_PORT 后启动。" >&2
  exit 1
fi
npm --prefix apps/web run build
echo "PAO 2.0 聊天工作站  http://127.0.0.1:$port/"
exec .venv/bin/python -m uvicorn apps.pao.main:app --host 127.0.0.1 --port "$port" --no-proxy-headers --no-access-log
