#!/usr/bin/env bash
# demo_up.sh — Levanta UniFlow · Sistema Universitario en Docker y muestra las URLs de la demo.
# Uso: ./scripts/demo_up.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PUERTO="8010"
LOCAL_URL="http://127.0.0.1:${PUERTO}"

azul()  { printf '\033[1;34m%s\033[0m\n' "$*"; }
verde() { printf '\033[1;32m%s\033[0m\n' "$*"; }
rojo()  { printf '\033[1;31m%s\033[0m\n' "$*" >&2; }

command -v docker >/dev/null 2>&1 || { rojo "Docker no está instalado."; exit 1; }
docker compose version >/dev/null 2>&1 || { rojo "Falta el plugin 'docker compose'."; exit 1; }

azul "==> Construyendo y levantando contenedores (app + túnel Cloudflare)..."
docker compose up -d --build

azul "==> Esperando a que la aplicación responda en ${LOCAL_URL} ..."
LISTA=0
for _ in $(seq 1 90); do
  if curl -fsS -o /dev/null --max-time 3 "${LOCAL_URL}/"; then
    LISTA=1
    break
  fi
  sleep 2
done
if [ "$LISTA" -ne 1 ]; then
  rojo "La aplicación no respondió en ${LOCAL_URL} tras 180 s."
  rojo "Revisa los logs con: docker compose logs --tail=80 app"
  exit 1
fi
verde "    Aplicación en línea."

azul "==> Obteniendo URL pública del quick tunnel (https://*.trycloudflare.com) ..."
URL_PUBLICA=""
for _ in $(seq 1 60); do
  URL_PUBLICA="$(docker compose logs --no-color tunnel 2>/dev/null \
    | grep -oE 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' \
    | grep -v api \
    | tail -n 1 || true)"
  [ -n "$URL_PUBLICA" ] && break
  sleep 2
done

# La base del QR de verificación se fija a la URL pública del túnel para que los
# comprobantes generados en el arranque apunten a la URL real (no a localhost).
if [ -n "$URL_PUBLICA" ]; then
  azul "==> Fijando base de verificación (QR) a ${URL_PUBLICA} ..."
  UNIFLOW_VERIFY_BASE_URL="$URL_PUBLICA" docker compose up -d app
fi

# IP LAN (wlo1 preferente; si no existe, la primera IPv4 no loopback)
IP_LAN="$(ip -4 addr show wlo1 2>/dev/null | awk '/inet /{print $2}' | cut -d/ -f1 | head -n 1 || true)"
if [ -z "$IP_LAN" ]; then
  IP_LAN="$(hostname -I 2>/dev/null | awk '{print $1}')"
fi
URL_LAN="http://${IP_LAN:-<IP-de-tu-laptop>}:${PUERTO}"

# Credenciales demo leídas de README.md (con respaldo si el formato cambia)
CRED_ALUMNO="UNI-2023-001 / 1234"
CRED_ADMIN="admin / Admin2026!"
if [ -f "$ROOT_DIR/README.md" ]; then
  LINEA_ALUMNO="$(grep -m1 'UNI-2023-001' "$ROOT_DIR/README.md" || true)"
  MATRICULA="$(printf '%s' "$LINEA_ALUMNO" | grep -oE '`[0-9]{9}`' | head -n 1 | tr -d '`' || true)"
  NIP="$(printf '%s' "$LINEA_ALUMNO" | awk -F'|' '{print $4}' | grep -oE '[0-9]{4,}' | head -n 1 || true)"
  if [ -n "$MATRICULA" ] && [ -n "$NIP" ]; then
    CRED_ALUMNO="${MATRICULA} / ${NIP}"
  fi
  LINEA_ADMIN="$(grep -m1 '| Administrador |' "$ROOT_DIR/README.md" || true)"
  USUARIO_ADMIN="$(printf '%s' "$LINEA_ADMIN" | awk -F'|' '{print $3}' | tr -d ' `' || true)"
  PASS_ADMIN="$(printf '%s' "$LINEA_ADMIN" | awk -F'|' '{print $4}' | tr -d ' `' || true)"
  if [ -n "$USUARIO_ADMIN" ] && [ -n "$PASS_ADMIN" ]; then
    CRED_ADMIN="${USUARIO_ADMIN} / ${PASS_ADMIN}"
  fi
fi

# Estado de Ollama (informativo, no bloqueante)
OLLAMA_ESTADO="no detectado en 127.0.0.1:11434"
if curl -fsS --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  OLLAMA_ESTADO="activo en 127.0.0.1:11434"
fi

printf '\n'
verde "=============================================================="
verde "  UniFlow · Sistema Universitario — DEMO LISTA"
verde "=============================================================="
printf '  URL pública (celular / cualquier red):  %s\n' "${URL_PUBLICA:-NO DISPONIBLE (revisa: docker compose logs tunnel)}"
printf '  URL LAN (misma red WiFi):               %s\n' "$URL_LAN"
printf '  URL local (esta laptop):                %s\n' "$LOCAL_URL"
printf '\n'
printf '  Alumno demo:  %s\n' "$CRED_ALUMNO"
printf '  Admin demo:   %s\n' "$CRED_ADMIN"
printf '  Ollama:       %s\n' "$OLLAMA_ESTADO"
printf '\n'
printf '  En el celular: abre la URL pública y usa "Agregar a pantalla de inicio".\n'
printf '  Detener la demo: ./scripts/demo_down.sh\n'
verde "=============================================================="
