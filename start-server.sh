#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PY=""
if [ -x "venv/bin/python" ]; then
  PY="venv/bin/python"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python3"
fi

echo "[Phoenix] Starting server with: $PY"
echo "[Phoenix] Project path: $(pwd)"

exec "$PY" app.py
