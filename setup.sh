#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# Prefer normal developer tools, with an optional existing Codex runtime fallback.
runtime_root="${HOME}/.cache/codex-runtimes/codex-primary-runtime/dependencies"
if ! command -v node >/dev/null 2>&1 && [[ -x "$runtime_root/node/bin/node" ]]; then
  export PATH="$runtime_root/node/bin:$PATH"
fi
if ! command -v pnpm >/dev/null 2>&1 && [[ -x "$runtime_root/bin/fallback/pnpm" ]]; then
  export PATH="$runtime_root/bin/fallback:$PATH"
fi
if [[ ! -x .venv/bin/python ]]; then
  python_bin="${PYTHON_BIN:-}"
  if [[ -z "$python_bin" ]]; then
    python_bin="$(command -v python3.12 || true)"
  fi
  if [[ -z "$python_bin" && -x "$runtime_root/python/bin/python3.12" ]]; then
    python_bin="$runtime_root/python/bin/python3.12"
  fi
  if [[ -z "$python_bin" ]]; then
    echo 'Python 3.12 is required. Install it or set PYTHON_BIN.' >&2
    exit 1
  fi
  "$python_bin" -m venv .venv
fi
command -v node >/dev/null || { echo 'Install Node.js 22.13+ first.' >&2; exit 1; }
command -v pnpm >/dev/null || { echo 'Install pnpm 11 first.' >&2; exit 1; }
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend build
echo 'Setup complete. Start with ./run.sh'
