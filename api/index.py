"""
api/index.py — Entrypoint ASGI para Vercel (@vercel/python, runtime python3.12).

Responsabilidades:
  1. Ajustar rutas de escritura al único FS escribible de Vercel (`/tmp`).
  2. Sembrar la base SQLite en el arranque en frío (además del lifespan de app.py).
  3. Exportar `app` como función serverless.

Notas:
  - En Vercel NO hay Ollama. El chat sigue funcionando en modo determinista
    (ver DEPLOY.md, sección "Vercel").
  - En Vercel cada instancia tiene su propio /tmp: `UNIFLOW_STATELESS_AUTH=1`
    hace que los tokens se validen por firma HMAC sin depender de `sesiones`.
  - No se modifica ningún archivo del proyecto; todo el ajuste vive aquí.
"""

from __future__ import annotations

import errno
import os
import pathlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# --- Rutas escribibles de Vercel -------------------------------------------------
os.environ.setdefault("UNIFLOW_DB_PATH", "/tmp/uniflow.db")
os.environ.setdefault("UNIFLOW_COMPROBANTES_DIR", "/tmp/comprobantes")
# Modo sin LLM (documentado en DEPLOY.md; app.py aún no lo lee, es intencional).
os.environ.setdefault("UNIFLOW_LLM_DISABLED", "1")
# Vercel atiende en varias instancias con /tmp separado: sesiones firmadas sin
# estado. El secreto debe venir de UNIFLOW_SESSION_SECRET (Vercel → Env Vars);
# si falta se usa uno fijo de demo con warning.
os.environ.setdefault("UNIFLOW_STATELESS_AUTH", "1")
# Sin Ollama: que falle rápido si algo intenta contactarlo.
os.environ.setdefault("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
os.environ.setdefault("OLLAMA_MODEL", "bonsai-2:2b")

Path(os.environ["UNIFLOW_DB_PATH"]).parent.mkdir(parents=True, exist_ok=True)
Path(os.environ["UNIFLOW_COMPROBANTES_DIR"]).mkdir(parents=True, exist_ok=True)

# --- Compatibilidad con FS de solo lectura (/var/task) ---------------------------
# app.py crea `capturas_uni/` y `comprobantes_generados/` al importar. Si el
# bundle no incluyera esos directorios, `mkdir` fallaría con EROFS/EACCES. En
# Vercel (respaldo de solo lectura) es aceptable degradar esas escrituras.
_mkdir_original = pathlib.Path.mkdir


def _mkdir_tolerante(self: pathlib.Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False):
    try:
        return _mkdir_original(self, mode=mode, parents=parents, exist_ok=exist_ok)
    except OSError as exc:
        # En Vercel /var/task es de solo lectura: se degradan directorios de
        # escritura (capturas/comprobantes) sin impedir el arranque de la app.
        if exc.errno in (errno.EROFS, errno.EACCES):
            return None
        raise


pathlib.Path.mkdir = _mkdir_tolerante  # type: ignore[method-assign]

# --- Aplicación ------------------------------------------------------------------
from app import app  # noqa: E402
from database import init_db, seed_db  # noqa: E402

# Sembrado explícito para garantizar datos demo incluso si el runtime no ejecuta
# el lifespan ASGI (idempotente: no hace nada si ya hay alumnos).
init_db()
seed_db()

__all__ = ["app"]
