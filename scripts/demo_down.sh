#!/usr/bin/env bash
# demo_down.sh — Detiene UniFlow · Sistema Universitario (app + túnel).
# Uso: ./scripts/demo_down.sh           (conserva la BD en el volumen)
#      ./scripts/demo_down.sh --wipe    (borra también el volumen de datos)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ "${1:-}" = "--wipe" ]; then
  echo "==> Deteniendo contenedores y borrando volumen de datos..."
  docker compose down --remove-orphans --volumes
else
  echo "==> Deteniendo contenedores (la BD se conserva en el volumen)..."
  docker compose down --remove-orphans
fi

echo "Demo detenida."
