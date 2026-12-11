#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
runtime_root="${HOME}/.cache/codex-runtimes/codex-primary-runtime/dependencies"
if ! command -v node >/dev/null 2>&1 && [[ -x "$runtime_root/node/bin/node" ]]; then
  export PATH="$runtime_root/node/bin:$PATH"
fi
if ! command -v pnpm >/dev/null 2>&1 && [[ -x "$runtime_root/bin/fallback/pnpm" ]]; then
  export PATH="$runtime_root/bin/fallback:$PATH"
fi
.venv/bin/python -m pytest
.venv/bin/python -m ruff check backend tests scripts
.venv/bin/python -m pip check
pnpm --dir frontend typecheck
pnpm --dir frontend build
