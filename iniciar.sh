#!/usr/bin/env bash
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

if ! curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
  echo "Iniciando Ollama en segundo plano..."
  ollama serve >/tmp/ollama_uniflow.log 2>&1 &
  sleep 2
fi

echo "Iniciando UniFlow · Sistema Universitario en http://localhost:8000 ..."
exec "$SCRIPT_DIR/.venv/bin/uvicorn" app:app --host 0.0.0.0 --port 8000 --reload
