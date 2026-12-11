#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ -x .venv/bin/python && -f frontend/dist/index.html ]] || {
  echo 'Run ./setup.sh first to install dependencies and build the dashboard.' >&2
  exit 1
}
exec .venv/bin/python -m uvicorn backend.embodiment_router.main:app \
  --host 127.0.0.1 --port "${PORT:-8000}" --workers 1
