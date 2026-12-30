#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

export SAVEGENIE_MODE="${SAVEGENIE_MODE:-web}"
export HOST="${HOST:-0.0.0.0}"
export PORT="${PORT:-8000}"

if command -v uv >/dev/null 2>&1; then
  exec uv run uvicorn app:app --host "$HOST" --port "$PORT"
fi

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/uvicorn app:app --host "$HOST" --port "$PORT"
