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

nohup "$PY" phoenix_control.py >/dev/null 2>&1 &
