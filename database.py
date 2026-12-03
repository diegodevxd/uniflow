"""
database.py — Capa de Persistencia SQLite Optimizada y Segura para UniFlow · Sistema Universitario.

Incluye:
  - Autenticación con contraseñas/NIP hasheados (PBKDF2-HMAC-SHA256) y sesiones expirables.
  - Datos académicos coherentes de los 3 alumnos demo (Diego UNI-2023-001 en 7°, Sofía UNI-2023-002
    egresada de 9°, Carlos UNI-2024-003 en 4°).
  - Cálculo real de créditos aprobados desde `boletas_kardex` (nunca `cuatrimestre * 35`).
  - Validación oficial de CLABE interbancaria de 18 dígitos (pesos 3, 7, 1).
  - Registro auditable de documentos emitidos (`documentos_emitidos`) y reportes de Servicio Social.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import time
import uuid
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

ESTADOS_PAGO_SALDADO = {"PAGADO_CONCILIADO", "CUBIERTO_POR_BECA"}


def _parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return datetime.strptime(val.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None

_BITACORA_CTX: ContextVar[dict[str, str | None]] = ContextVar(
    "_BITACORA_CTX",
    default={"ip_origen": None, "sesion_id": None},
)


def set_bitacora_context(ip_origen: str | None = None, sesion_id: str | None = None) -> Any:
    """Fija contexto de petición HTTP (IP y sesión) para auditoría automática."""
    return _BITACORA_CTX.set({"ip_origen": ip_origen, "sesion_id": sesion_id})


def reset_bitacora_context(token: Any) -> None:
    """Restaura el contexto de bitácora tras completar la petición HTTP."""
    _BITACORA_CTX.reset(token)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "uniflow.db"

SESSION_TTL_HOURS = 12
ADMIN_STAFF_ROLES = {"control_escolar", "finanzas", "coordinacion", "admin"}
STAFF_ROLES = ADMIN_STAFF_ROLES | {"docente", "rectoria"}
ALL_ROLES = {"alumno"} | STAFF_ROLES

# ---------------------------------------------------------------------------
# Sesiones sin estado (HMAC) — para despliegues multi-instancia (Vercel).
# Se activan con UNIFLOW_STATELESS_AUTH=1; sin la variable todo sigue usando la
# tabla `sesiones` exactamente como antes.
# ---------------------------------------------------------------------------
_STATELESS_DEMO_SECRET = "uniflow-demo-stateless-session-secret-v1"
_STATELESS_SECRET_ADVERTIDO = False
_logger_sesiones = logging.getLogger(__name__)


def sesion_sin_estado_activa() -> bool:
    """Indica si el token Bearer se valida por firma HMAC en vez de la tabla `sesiones`."""
    return os.getenv("UNIFLOW_STATELESS_AUTH", "").strip().lower() in {"1", "true", "yes", "on"}


def _secreto_sesion_sin_estado() -> bytes:
    """Devuelve el secreto HMAC; si falta, usa uno fijo de demo y avisa una sola vez."""
    global _STATELESS_SECRET_ADVERTIDO
    raw = os.getenv("UNIFLOW_SESSION_SECRET", "").strip()
    if raw:
        return raw.encode("utf-8")
    if not _STATELESS_SECRET_ADVERTIDO:
        _logger_sesiones.warning(
            "UNIFLOW_STATELESS_AUTH activo sin UNIFLOW_SESSION_SECRET: se usa un secreto fijo "
            "de DEMO. Define UNIFLOW_SESSION_SECRET en el entorno para producción."
        )
        _STATELESS_SECRET_ADVERTIDO = True
    return _STATELESS_DEMO_SECRET.encode("utf-8")


def _b64url_codificar(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decodificar(texto: str) -> bytes:
    relleno = "=" * (-len(texto) % 4)
    return base64.urlsafe_b64decode(texto + relleno)


def crear_token_sesion_sin_estado(
    username: str,
    rol: str,
    matricula: str | None,
    sesion_id: str,
    exp: int | float,
) -> str:
    """Crea un token firmado `payload_b64.firma_b64` (HMAC-SHA256, stdlib).

    El payload solo lleva datos no sensibles: username, rol, matricula, sesion_id y exp.
    """
    payload = {
        "username": username,
        "rol": rol,
        "matricula": matricula,
        "sesion_id": sesion_id,
        "exp": int(exp),
    }
    cuerpo = _b64url_codificar(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    firma = hmac.new(
        _secreto_sesion_sin_estado(), cuerpo.encode("utf-8"), hashlib.sha256
    ).digest()
    return f"{cuerpo}.{_b64url_codificar(firma)}"


def _validar_token_sesion_sin_estado(token: str) -> dict[str, Any] | None:
    """Valida firma + expiración sin consultar `sesiones` y reconstruye el usuario.

    El usuario se relee de `usuarios` (seed determinista por instancia) para
    respetar `activo = 1` y obtener el nombre actual.
    """
    if not token or token.count(".") != 1:
        return None
    cuerpo, firma_b64 = token.split(".", 1)
    try:
        firma_recibida = _b64url_decodificar(firma_b64)
    except (ValueError, TypeError):
        return None
    firma_esperada = hmac.new(
        _secreto_sesion_sin_estado(), cuerpo.encode("utf-8"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(firma_recibida, firma_esperada):
        return None
    try:
        payload = json.loads(_b64url_decodificar(cuerpo).decode("utf-8"))
        exp = int(payload["exp"])
        username = str(payload["username"])
        sesion_id = str(payload["sesion_id"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return None
    if exp <= int(time.time()):
        return None

    init_db()
    seed_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT username, rol, matricula, nombre FROM usuarios WHERE username = ? AND activo = 1",
            (username,),
        ).fetchone()
    if not row:
        return None
    return {
        "sesion_id": sesion_id,
        "username": row["username"],
        "rol": row["rol"],
        "matricula": row["matricula"],
        "nombre": row["nombre"],
        "es_personal": row["rol"] in STAFF_ROLES,
        "expira_en": datetime.fromtimestamp(exp).strftime("%Y-%m-%d %H:%M:%S"),
    }


EXPEDIENTE_DOC_CATALOGO = (
    ("ACTA_NACIMIENTO", "Acta de Nacimiento"),
    ("CURP", "CURP"),
    ("CERTIFICADO_BACHILLERATO", "Certificado de Bachillerato"),
    ("IDENTIFICACION", "Identificación Oficial"),
    ("FOTO", "Fotografía"),
)

CONSTANCIA_TIPOS_VALIDOS = (
    "CONSTANCIA DE ESTUDIOS DIGITAL",
    "CONSTANCIA PARA BECA ACADÉMICA",
    "CONSTANCIA DE NO ADEUDO",
    "KÁRDEX DIGITAL CON CALIFICACIONES",
)

CONSTANCIA_ALIASES = {
    "CONSTANCIA DE ESTUDIOS DIGITAL (SIN FILA)": "CONSTANCIA DE ESTUDIOS DIGITAL",
}

_SEED_USERS = {
    "alumnos": [
        {"matricula": "UNI-2023-001", "nip": "1234", "nombre": "CRUZ HERNANDEZ ALEJANDRO"},
        {"matricula": "UNI-2023-002", "nip": "5678", "nombre": "Sofía Ramírez"},
        {"matricula": "UNI-2024-003", "nip": "9012", "nombre": "Carlos Mendoza"},
        {"matricula": "UNI-2022-004", "nip": "7890", "nombre": "Valeria Soto Mendoza"},
        {"matricula": "UNI-2025-005", "nip": "2468", "nombre": "Lucía Fernández Torres"},
    ],
    "personal": [
        {"usuario": "control", "password": "Control2026!", "rol": "control_escolar", "nombre": "Control Escolar (Ventanilla)"},
        {"usuario": "finanzas", "password": "Finanzas2026!", "rol": "finanzas", "nombre": "Caja y Finanzas"},
        {"usuario": "coordinacion", "password": "Coord2026!", "rol": "coordinacion", "nombre": "Coordinación Académica"},
        {"usuario": "rectoria", "password": "Rectoria2026!", "rol": "rectoria", "nombre": "Dra. Laura Méndez Ríos, Rectora"},
        {"usuario": "docente", "password": "Docente2026!", "rol": "docente", "nombre": "Docente Académico"},
        {"usuario": "docente_b", "password": "Docente2026!", "rol": "docente", "nombre": "Docente Externo"},
        {"usuario": "admin", "password": "Admin2026!", "rol": "admin", "nombre": "Administrador General"},
    ],
}

LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_MINUTES = 15


def _money_dec(val: Any) -> Decimal:
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")


class DuplicateMatriculaError(ValueError):
    """Error específico cuando se intenta registrar una matrícula ya existente."""


class ConflictError(ValueError):
    """Error de regla de negocio / conflicto de estado (HTTP 409)."""


class PermissionDeniedError(PermissionError):
    """Error de autorización / mínimo privilegio por rol o pertenencia (HTTP 403)."""


class TooManyLoginAttemptsError(RuntimeError):
    """Error de rate-limit por intentos fallidos de login (HTTP 429)."""


class _DynamicHorariosProxy(Mapping):
    """Proxy de solo lectura respaldado por tablas dinámicas `grupos`/`grupo_horarios`/`aulas`/`alumno_grupos`."""

    def get(self, key: str, default: Any = None) -> Any:
        res = obtener_horario_dinamico(key)
        return res if res is not None else default

    def __getitem__(self, key: str) -> Any:
        res = obtener_horario_dinamico(key)
        if res is None:
            raise KeyError(key)
        return res

    def __iter__(self):
        init_db()
        seed_db()
        with get_connection() as conn:
            rows = conn.execute("SELECT matricula FROM alumno_grupos ORDER BY matricula").fetchall()
        return iter([r["matricula"] for r in rows])

    def __len__(self) -> int:
        init_db()
        seed_db()
        with get_connection() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM alumno_grupos").fetchone()[0])


HORARIOS_POR_ALUMNO: Mapping[str, Any] = _DynamicHorariosProxy()


def calcular_digito_verificador_clabe(clabe17: str) -> str:
    """Calcula el dígito verificador oficial Banxico (módulo 10, pesos 3,7,1)."""
    if not re.fullmatch(r"\d{17}", clabe17 or ""):
        raise ValueError("Se requieren exactamente 17 dígitos numéricos para calcular el dígito verificador CLABE.")
    pesos = (3, 7, 1)
    suma = sum((int(clabe17[i]) * pesos[i % 3]) % 10 for i in range(17))
    return str((10 - (suma % 10)) % 10)


def generar_clabe_valida(seed_num: int, cuatrimestre: int) -> str:
    """Genera una CLABE SPEI de 18 dígitos con dígito verificador válido."""
    base17 = f"6461801570{int(seed_num) % 1000:03d}{int(cuatrimestre) % 10000:04d}"
    return base17 + calcular_digito_verificador_clabe(base17)


def validar_clabe(clabe: str) -> bool:
    """Valida que una CLABE tenga 18 dígitos y dígito verificador Banxico correcto."""
    if not re.fullmatch(r"\d{18}", clabe or ""):
        return False
    return clabe[-1] == calcular_digito_verificador_clabe(clabe[:17])


def hash_secret(secret: str) -> str:
    """Genera hash PBKDF2-HMAC-SHA256 con sal aleatoria usando stdlib."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_secret(secret: str, stored_hash: str) -> bool:
    """Verifica una contraseña o NIP contra su hash PBKDF2 en tiempo constante."""
    try:
        algo, salt, hex_digest = stored_hash.split("$", 2)
    except ValueError:
        return False
    if algo != "pbkdf2_sha256" or not salt or not hex_digest:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return hmac.compare_digest(digest, hex_digest)


def limpiar_y_validar_texto(valor: str, campo: str, min_len: int = 2, max_len: int = 120) -> str:
    """Limpia saltos de línea/espacios y rechaza etiquetas HTML, emojis no-BMP o caracteres de control."""
    raw = str(valor or "")
    if "<" in raw or ">" in raw:
        raise ValueError(f"El campo '{campo}' no puede contener etiquetas HTML ni caracteres '<' o '>'.")
    if any(ord(ch) < 32 and ch not in {"\n", "\r", "\t"} for ch in raw):
        raise ValueError(f"El campo '{campo}' contiene caracteres de control no permitidos.")
    if any(ord(ch) > 0xFFFF for ch in raw):
        raise ValueError(f"El campo '{campo}' contiene emojis o símbolos incompatibles con documentos oficiales.")
    limpio = re.sub(r"[\r\n\t]+", " ", raw)
    limpio = re.sub(r"\s{2,}", " ", limpio).strip()
    if len(limpio) < min_len or len(limpio) > max_len:
        raise ValueError(f"El campo '{campo}' debe tener entre {min_len} y {max_len} caracteres válidos.")
    return limpio


def normalizar_matricula(matricula: str) -> str:
    """Normaliza la matrícula al formato canónico institucional."""
    mat = (matricula or "").strip().upper()
    if mat == "UNI-2023-001":
        return "UNI-2023-001"
    if mat == "UNI-2023-002":
        return "UNI-2023-002"
    if mat == "UNI-2024-003":
        return "UNI-2024-003"
    if mat == "UNI-2022-004":
        return "UNI-2022-004"
    return mat


def normalizar_tipo_constancia(tipo: str) -> str:
    """Normaliza y valida el tipo de constancia contra el catálogo cerrado."""
    norm = re.sub(r"\s+", " ", (tipo or "").strip().upper())
    norm = CONSTANCIA_ALIASES.get(norm, norm)
    if norm not in CONSTANCIA_TIPOS_VALIDOS:
        raise ValueError(
            "Tipo de constancia no permitido en el catálogo oficial. "
            f"Opciones válidas: {', '.join(CONSTANCIA_TIPOS_VALIDOS)}."
        )
    return norm


def get_db_path() -> Path:
    """Devuelve la ruta de la base de datos (permite override en pruebas)."""
    env_path = os.getenv("UNIFLOW_DB_PATH")
    return Path(env_path) if env_path else DEFAULT_DB_PATH


@contextmanager
def get_connection():
    """Context manager con foreign keys, busy_timeout y row_factory dict-like."""
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {r["name"] for r in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}
    if column not in cols:
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN {column} {definition}')


def _aplicar_migraciones_esquema(conn: sqlite3.Connection) -> None:
    """Asegura tablas/columnas recientes y migra constancias heredadas en bases ya creadas (solo escribe si hace falta)."""
    tablas = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    if "reingresos_solicitudes" not in tablas or "idempotencia_operaciones" not in tablas:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS reingresos_solicitudes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                motivo TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'PENDIENTE',
                autorizado_por TEXT,
                observaciones TEXT NOT NULL DEFAULT '',
                creado_en TEXT NOT NULL,
                resuelto_en TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS idempotencia_operaciones (
                clave TEXT PRIMARY KEY,
                usuario TEXT NOT NULL,
                ruta TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                respuesta_json TEXT NOT NULL,
                creado_en TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS uq_reingreso_pendiente_alumno
                ON reingresos_solicitudes(matricula) WHERE estado = 'PENDIENTE';
            """
        )

    cols_const = {r[1] for r in conn.execute("PRAGMA table_info(constancias_solicitudes)").fetchall()}
    for col, ddl_col in (
        ("revisado_por", "TEXT"),
        ("revisado_nombre", "TEXT"),
        ("revisado_en", "TEXT"),
        ("observaciones_control", "TEXT"),
        ("firmado_por", "TEXT"),
        ("firmado_nombre", "TEXT"),
        ("firmado_en", "TEXT"),
        ("motivo_rechazo", "TEXT"),
        ("creado_en", "TEXT"),
        ("actualizado_en", "TEXT"),
    ):
        if col not in cols_const:
            _ensure_column(conn, "constancias_solicitudes", col, ddl_col)

    cols_tit = {r[1] for r in conn.execute("PRAGMA table_info(tramites_titulacion)").fetchall()}
    for col, ddl_col in (
        ("aprobado_por", "TEXT"),
        ("aprobado_en", "TEXT"),
        ("firmado_por", "TEXT"),
        ("firmado_nombre", "TEXT"),
        ("firmado_en", "TEXT"),
        ("motivo_rechazo", "TEXT"),
    ):
        if col not in cols_tit:
            _ensure_column(conn, "tramites_titulacion", col, ddl_col)

    tiene_legacy = conn.execute(
        "SELECT 1 FROM constancias_solicitudes WHERE estado = 'Emitida Digital' LIMIT 1"
    ).fetchone()
    if tiene_legacy:
        conn.execute(
            """
            UPDATE constancias_solicitudes
            SET estado = CASE
                    WHEN firmado_por IS NOT NULL AND TRIM(firmado_por) != '' THEN 'LISTA_PARA_DESCARGA'
                    ELSE 'PENDIENTE_FIRMA'
                END,
                observaciones_control = COALESCE(
                    NULLIF(observaciones_control, ''),
                    'Migrada desde registro previo sin firma electrónica de Rectoría.'
                ),
                actualizado_en = COALESCE(actualizado_en, datetime('now'))
            WHERE estado = 'Emitida Digital'
            """
        )


def init_db() -> None:
    """Crea las tablas e índices relacionales optimizados si no existen."""
    with get_connection() as conn:
        ya_existe = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='grupo_horarios'"
        ).fetchone()
        if ya_existe:
            _aplicar_migraciones_esquema(conn)
            return
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS alumnos (
                matricula TEXT PRIMARY KEY,
                nombre TEXT NOT NULL,
                carrera TEXT NOT NULL,
                modalidad TEXT NOT NULL,
                cuatrimestre_actual INTEGER NOT NULL,
                cuatrimestres_plan INTEGER NOT NULL DEFAULT 9,
                promedio_general REAL NOT NULL,
                creditos_aprobados INTEGER NOT NULL,
                creditos_totales INTEGER NOT NULL,
                plantel TEXT NOT NULL,
                estado_academico TEXT NOT NULL DEFAULT 'ACTIVO'
            );

            CREATE TABLE IF NOT EXISTS boletas_kardex (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                cuatrimestre INTEGER NOT NULL,
                clave_materia TEXT NOT NULL,
                materia TEXT NOT NULL,
                calificacion REAL NOT NULL,
                creditos INTEGER NOT NULL DEFAULT 8,
                estado TEXT NOT NULL,
                profesor TEXT NOT NULL,
                acta_cerrada INTEGER NOT NULL DEFAULT 0,
                acta_cerrada_por TEXT,
                acta_cerrada_en TEXT,
                UNIQUE (matricula, cuatrimestre, clave_materia),
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS actas_cuatrimestres (
                matricula TEXT NOT NULL,
                cuatrimestre INTEGER NOT NULL,
                estado TEXT NOT NULL DEFAULT 'ABIERTA',
                cerrada_por TEXT,
                cerrada_en TEXT,
                PRIMARY KEY (matricula, cuatrimestre),
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS pagos_cuatrimestres (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                cuatrimestre INTEGER NOT NULL,
                concepto TEXT NOT NULL,
                monto REAL NOT NULL,
                beca_descuento_mxn REAL NOT NULL DEFAULT 0.0,
                fecha_vencimiento TEXT,
                recargo_pct REAL NOT NULL DEFAULT 10.0,
                recargo_mxn REAL NOT NULL DEFAULT 0.0,
                recargo_condonado INTEGER NOT NULL DEFAULT 0,
                recargo_condonado_mxn REAL NOT NULL DEFAULT 0.0,
                condonado_por TEXT,
                monto_pagado_mxn REAL,
                clabe_dinamica_spei TEXT NOT NULL,
                clave_rastreo_cep TEXT UNIQUE,
                estado TEXT NOT NULL,
                fecha_pago TEXT,
                requiere_comprobante_fisico INTEGER NOT NULL DEFAULT 0,
                UNIQUE (matricula, cuatrimestre),
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ceps_usados (
                clave_rastreo_cep TEXT PRIMARY KEY,
                tipo_concepto TEXT NOT NULL,
                referencia_id TEXT NOT NULL,
                matricula TEXT NOT NULL,
                monto_mxn REAL NOT NULL,
                actor_usuario TEXT NOT NULL,
                creado_en TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS servicio_social (
                matricula TEXT PRIMARY KEY,
                dependencia_empresa TEXT NOT NULL,
                proyecto TEXT NOT NULL,
                horas_requeridas INTEGER NOT NULL DEFAULT 480,
                horas_acumuladas INTEGER NOT NULL DEFAULT 0,
                horas_pendientes_validacion INTEGER NOT NULL DEFAULT 0,
                estado TEXT NOT NULL,
                folio_liberacion TEXT,
                validado_por TEXT,
                fecha_validacion TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS servicio_social_reportes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                horas_reportadas INTEGER NOT NULL,
                actividad TEXT NOT NULL,
                evidencia_captura_id INTEGER,
                estado TEXT NOT NULL DEFAULT 'PENDIENTE_VALIDACION',
                observaciones TEXT NOT NULL DEFAULT '',
                revisado_por TEXT,
                creado_en TEXT NOT NULL,
                revisado_en TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tramites_titulacion (
                matricula TEXT PRIMARY KEY,
                modalidad_titulacion TEXT NOT NULL,
                requisitos_egreso_ok INTEGER NOT NULL DEFAULT 0,
                requisitos_creditos_ok INTEGER NOT NULL DEFAULT 0,
                requisitos_pagos_conciliados_ok INTEGER NOT NULL DEFAULT 0,
                requisitos_servicio_ok INTEGER NOT NULL DEFAULT 0,
                costo_titulacion REAL NOT NULL DEFAULT 0.0,
                estado TEXT NOT NULL,
                folio_acta_digital TEXT,
                fecha_actualizacion TEXT NOT NULL,
                aprobado_por TEXT,
                aprobado_en TEXT,
                firmado_por TEXT,
                firmado_nombre TEXT,
                firmado_en TEXT,
                motivo_rechazo TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS constancias_solicitudes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                fecha TEXT NOT NULL,
                titulo TEXT NOT NULL,
                costo REAL NOT NULL,
                estado TEXT NOT NULL,
                folio TEXT,
                emisor TEXT,
                revisado_por TEXT,
                revisado_nombre TEXT,
                revisado_en TEXT,
                observaciones_control TEXT,
                firmado_por TEXT,
                firmado_nombre TEXT,
                firmado_en TEXT,
                motivo_rechazo TEXT,
                creado_en TEXT,
                actualizado_en TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS documentos_emitidos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                folio TEXT NOT NULL UNIQUE,
                tipo TEXT NOT NULL,
                subtipo TEXT NOT NULL,
                matricula TEXT NOT NULL,
                emisor TEXT NOT NULL,
                fecha_emision TEXT NOT NULL,
                hash_sha256 TEXT NOT NULL,
                archivo_pdf TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'VIGENTE',
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                rol TEXT NOT NULL,
                matricula TEXT,
                nombre TEXT NOT NULL,
                activo INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS sesiones (
                token TEXT PRIMARY KEY,
                sesion_id TEXT,
                usuario_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                rol TEXT NOT NULL,
                matricula TEXT,
                nombre TEXT NOT NULL,
                creado_en TEXT NOT NULL,
                expira_en TEXT NOT NULL,
                FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bitacora_agentes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                matricula TEXT NOT NULL,
                agente TEXT NOT NULL,
                herramienta_usada TEXT NOT NULL,
                detalle TEXT NOT NULL,
                actor_usuario TEXT NOT NULL DEFAULT 'sistema',
                actor_rol TEXT NOT NULL DEFAULT 'sistema'
            );

            CREATE TABLE IF NOT EXISTS capturas_referencia (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                matricula TEXT NOT NULL,
                nombre_archivo TEXT NOT NULL,
                tipo_documento TEXT NOT NULL,
                notas TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS becas_solicitudes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                tipo_beca TEXT NOT NULL,
                porcentaje_solicitado INTEGER NOT NULL,
                porcentaje_aprobado INTEGER NOT NULL DEFAULT 0,
                periodo_cuatrimestre INTEGER,
                motivo TEXT NOT NULL DEFAULT '',
                estado TEXT NOT NULL DEFAULT 'SOLICITADA',
                dictaminado_por TEXT,
                observaciones TEXT NOT NULL DEFAULT '',
                creado_en TEXT NOT NULL,
                dictaminado_en TEXT,
                revocada_por TEXT,
                revocada_en TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bajas_solicitudes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                tipo_baja TEXT NOT NULL,
                motivo TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'PENDIENTE',
                autorizado_por TEXT,
                observaciones TEXT NOT NULL DEFAULT '',
                creado_en TEXT NOT NULL,
                resuelto_en TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS examenes_extraordinarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                boleta_id INTEGER NOT NULL,
                cuatrimestre INTEGER NOT NULL,
                clave_materia TEXT NOT NULL,
                materia TEXT NOT NULL,
                costo REAL NOT NULL DEFAULT 450.0,
                pagado INTEGER NOT NULL DEFAULT 0,
                clave_rastreo_cep TEXT UNIQUE,
                folio_pago TEXT,
                calificacion_extra REAL,
                folio_acta_extra TEXT,
                estado TEXT NOT NULL DEFAULT 'SOLICITADO_PENDIENTE_PAGO',
                capturado_por TEXT,
                creado_en TEXT NOT NULL,
                resuelto_en TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE,
                FOREIGN KEY (boleta_id) REFERENCES boletas_kardex(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS convenios_servicio_social (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                dependencia TEXT NOT NULL,
                responsable TEXT NOT NULL,
                correo_contacto TEXT NOT NULL DEFAULT '',
                vigencia_inicio TEXT NOT NULL,
                vigencia_fin TEXT NOT NULL,
                activo INTEGER NOT NULL DEFAULT 1,
                creado_en TEXT NOT NULL,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS docente_asignaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                matricula TEXT NOT NULL,
                cuatrimestre INTEGER NOT NULL DEFAULT 0,
                clave_materia TEXT NOT NULL DEFAULT '*',
                UNIQUE (username, matricula, cuatrimestre, clave_materia),
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS login_intentos (
                identificador TEXT PRIMARY KEY,
                intentos INTEGER NOT NULL DEFAULT 0,
                ultimo_fallo TEXT,
                bloqueado_hasta TEXT
            );

            CREATE TABLE IF NOT EXISTS expediente_documentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                tipo_documento TEXT NOT NULL,
                etiqueta TEXT NOT NULL,
                captura_id INTEGER,
                estado TEXT NOT NULL DEFAULT 'PENDIENTE',
                revisor TEXT,
                observaciones TEXT NOT NULL DEFAULT '',
                actualizado_en TEXT NOT NULL,
                UNIQUE (matricula, tipo_documento),
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS credenciales_escolares (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                tipo_solicitud TEXT NOT NULL,
                motivo TEXT NOT NULL DEFAULT '',
                estado TEXT NOT NULL DEFAULT 'SOLICITADA',
                folio_credencial TEXT NOT NULL UNIQUE,
                vigencia TEXT NOT NULL,
                atendida_por TEXT,
                creado_en TEXT NOT NULL,
                actualizado_en TEXT NOT NULL,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS reingresos_solicitudes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                motivo TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'PENDIENTE',
                autorizado_por TEXT,
                observaciones TEXT NOT NULL DEFAULT '',
                creado_en TEXT NOT NULL,
                resuelto_en TEXT,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS idempotencia_operaciones (
                clave TEXT PRIMARY KEY,
                usuario TEXT NOT NULL,
                ruta TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                respuesta_json TEXT NOT NULL,
                creado_en TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS cortes_caja (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha_corte TEXT NOT NULL,
                cajero_usuario TEXT NOT NULL,
                total_operaciones INTEGER NOT NULL DEFAULT 0,
                total_ingresos_mxn REAL NOT NULL DEFAULT 0.0,
                observaciones TEXT NOT NULL DEFAULT '',
                creado_en TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notificaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                tipo TEXT NOT NULL,
                titulo TEXT NOT NULL,
                mensaje TEXT NOT NULL,
                leida INTEGER NOT NULL DEFAULT 0,
                creado_en TEXT NOT NULL,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS cortes_caja_detalle (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                corte_id INTEGER NOT NULL,
                matricula TEXT NOT NULL,
                tipo_concepto TEXT NOT NULL,
                referencia_id TEXT NOT NULL,
                clave_rastreo_cep TEXT NOT NULL,
                folio_caja TEXT,
                monto_mxn REAL NOT NULL,
                actor_usuario TEXT NOT NULL,
                creado_en TEXT NOT NULL,
                FOREIGN KEY (corte_id) REFERENCES cortes_caja(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ledger_financiero (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                cuatrimestre INTEGER,
                tipo_evento TEXT NOT NULL,
                monto_mxn REAL NOT NULL DEFAULT 0.0,
                referencia TEXT NOT NULL DEFAULT '',
                detalle TEXT NOT NULL DEFAULT '',
                actor_usuario TEXT NOT NULL,
                creado_en TEXT NOT NULL,
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS aulas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                clave TEXT NOT NULL UNIQUE,
                nombre TEXT NOT NULL,
                plantel TEXT NOT NULL,
                capacidad INTEGER NOT NULL DEFAULT 35,
                tipo TEXT NOT NULL DEFAULT 'AULA'
            );

            CREATE TABLE IF NOT EXISTS grupos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                clave_grupo TEXT NOT NULL UNIQUE,
                carrera TEXT NOT NULL,
                cuatrimestre INTEGER NOT NULL,
                turno TEXT NOT NULL DEFAULT 'MATUTINO',
                plantel TEXT NOT NULL DEFAULT 'Plantel Central',
                ciclo TEXT NOT NULL DEFAULT 'CICLO AGOSTO - DICIEMBRE 2026',
                inicio_clases TEXT NOT NULL DEFAULT '31 DE AGOSTO 2026',
                clave_documento TEXT NOT NULL DEFAULT 'DOC-08-A',
                cupo INTEGER NOT NULL DEFAULT 35,
                activo INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS grupo_horarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                grupo_id INTEGER NOT NULL,
                clave_materia TEXT NOT NULL,
                materia TEXT NOT NULL,
                docente_usuario TEXT NOT NULL DEFAULT 'docente',
                profesor_nombre TEXT NOT NULL DEFAULT 'Por asignar',
                aula_id INTEGER NOT NULL,
                dia_semana TEXT NOT NULL,
                bloque INTEGER NOT NULL DEFAULT 1,
                hora_inicio TEXT NOT NULL,
                hora_fin TEXT NOT NULL,
                FOREIGN KEY (grupo_id) REFERENCES grupos(id) ON DELETE CASCADE,
                FOREIGN KEY (aula_id) REFERENCES aulas(id) ON DELETE RESTRICT
            );

            CREATE TABLE IF NOT EXISTS alumno_grupos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL UNIQUE,
                grupo_id INTEGER NOT NULL,
                cuatrimestre INTEGER NOT NULL,
                asignado_en TEXT NOT NULL,
                asignado_por TEXT NOT NULL DEFAULT 'sistema',
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE,
                FOREIGN KEY (grupo_id) REFERENCES grupos(id) ON DELETE RESTRICT
            );

            CREATE TABLE IF NOT EXISTS inscripciones_cuatrimestre (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                cuatrimestre INTEGER NOT NULL,
                carrera TEXT NOT NULL,
                plantel TEXT NOT NULL,
                turno TEXT NOT NULL DEFAULT 'VESPERTINO',
                modalidad TEXT NOT NULL,
                grupo_id INTEGER,
                clave_grupo TEXT NOT NULL DEFAULT '',
                aula_principal TEXT,
                ciclo TEXT NOT NULL DEFAULT 'AGOSTO - DICIEMBRE 2026',
                estado TEXT NOT NULL DEFAULT 'ACTIVA',
                creado_en TEXT NOT NULL,
                creado_por TEXT NOT NULL DEFAULT 'sistema',
                UNIQUE (matricula, cuatrimestre),
                FOREIGN KEY (matricula) REFERENCES alumnos(matricula) ON DELETE CASCADE,
                FOREIGN KEY (grupo_id) REFERENCES grupos(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_boletas_mat_cuatri
                ON boletas_kardex(matricula, cuatrimestre);
            CREATE INDEX IF NOT EXISTS idx_pagos_mat_estado
                ON pagos_cuatrimestres(matricula, estado, cuatrimestre);
            CREATE INDEX IF NOT EXISTS idx_bitacora_mat
                ON bitacora_agentes(matricula, id DESC);
            CREATE INDEX IF NOT EXISTS idx_capturas_mat
                ON capturas_referencia(matricula, id DESC);
            CREATE INDEX IF NOT EXISTS idx_docs_mat_tipo
                ON documentos_emitidos(matricula, tipo, id DESC);
            CREATE INDEX IF NOT EXISTS idx_sesiones_exp
                ON sesiones(expira_en);
            CREATE INDEX IF NOT EXISTS idx_notif_mat
                ON notificaciones(matricula, id DESC);
            CREATE INDEX IF NOT EXISTS idx_cortes_det_corte
                ON cortes_caja_detalle(corte_id);
            CREATE INDEX IF NOT EXISTS idx_gh_grupo_dia
                ON grupo_horarios(grupo_id, dia_semana, hora_inicio);
            CREATE INDEX IF NOT EXISTS idx_gh_aula_dia
                ON grupo_horarios(aula_id, dia_semana, hora_inicio);
            CREATE INDEX IF NOT EXISTS idx_gh_doc_dia
                ON grupo_horarios(docente_usuario, dia_semana, hora_inicio);
            CREATE INDEX IF NOT EXISTS idx_ag_grupo
                ON alumno_grupos(grupo_id);
            """
        )
        _ensure_column(conn, "documentos_emitidos", "version", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "documentos_emitidos", "reemplazado_por", "TEXT")
        _ensure_column(conn, "documentos_emitidos", "contenido_hash", "TEXT")
        _ensure_column(conn, "bitacora_agentes", "ip_origen", "TEXT")
        _ensure_column(conn, "bitacora_agentes", "sesion_id", "TEXT")
        _ensure_column(conn, "bitacora_agentes", "folio_documento", "TEXT")
        _ensure_column(conn, "examenes_extraordinarios", "fecha_pago", "TEXT")
        _ensure_column(conn, "cortes_caja", "incluir_historico", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "cortes_caja", "turno", "TEXT NOT NULL DEFAULT 'COMPLETO'")
        _ensure_column(conn, "alumnos", "turno", "TEXT NOT NULL DEFAULT 'VESPERTINO'")
        _ensure_column(conn, "inscripciones_cuatrimestre", "creado_por", "TEXT NOT NULL DEFAULT 'sistema'")
        _ensure_column(conn, "pagos_cuatrimestres", "metodo_pago", "TEXT NOT NULL DEFAULT 'SPEI'")
        _ensure_column(conn, "pagos_cuatrimestres", "folio_caja", "TEXT")
        _ensure_column(conn, "pagos_cuatrimestres", "observaciones_pago", "TEXT")
        _ensure_column(conn, "sesiones", "sesion_id", "TEXT")
        _ensure_column(conn, "cortes_caja_detalle", "folio_caja", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "revisado_por", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "revisado_nombre", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "revisado_en", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "observaciones_control", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "firmado_por", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "firmado_nombre", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "firmado_en", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "motivo_rechazo", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "creado_en", "TEXT")
        _ensure_column(conn, "constancias_solicitudes", "actualizado_en", "TEXT")
        _ensure_column(conn, "tramites_titulacion", "aprobado_por", "TEXT")
        _ensure_column(conn, "tramites_titulacion", "aprobado_en", "TEXT")
        _ensure_column(conn, "tramites_titulacion", "firmado_por", "TEXT")
        _ensure_column(conn, "tramites_titulacion", "firmado_nombre", "TEXT")
        _ensure_column(conn, "tramites_titulacion", "firmado_en", "TEXT")
        _ensure_column(conn, "tramites_titulacion", "motivo_rechazo", "TEXT")
        for idx_sql in (
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_becas_activa_alumno ON becas_solicitudes(matricula) WHERE estado IN ('SOLICITADA', 'PENDIENTE', 'APROBADA')",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_bajas_pendiente_alumno ON bajas_solicitudes(matricula) WHERE estado = 'PENDIENTE'",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_credenciales_activa_alumno ON credenciales_escolares(matricula) WHERE estado IN ('SOLICITADA', 'EN_IMPRESION', 'LISTA_PARA_ENTREGA')",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_extra_activo_materia ON examenes_extraordinarios(matricula, cuatrimestre, clave_materia) WHERE estado IN ('SOLICITADO_PENDIENTE_PAGO', 'PROGRAMADO', 'ACREDITADO')",
        ):
            try:
                conn.execute(idx_sql)
            except sqlite3.IntegrityError:
                pass
        _aplicar_migraciones_esquema(conn)


def _materias_con_extraordinario(conn: sqlite3.Connection, matricula: str) -> tuple[int, float, int, int]:
    """Calcula créditos reales, promedio, materias en curso y materias acreditadas considerando extraordinarios."""
    boletas = conn.execute(
        "SELECT id, calificacion, creditos, estado FROM boletas_kardex WHERE matricula = ?",
        (matricula,),
    ).fetchall()
    extras_ok = {
        int(r["boleta_id"]): float(r["calificacion_extra"])
        for r in conn.execute(
            "SELECT boleta_id, calificacion_extra FROM examenes_extraordinarios WHERE matricula = ? AND estado = 'ACREDITADO'",
            (matricula,),
        ).fetchall()
    }
    creditos_aprobados = 0
    califs: list[float] = []
    cursando_count = 0
    aprobadas_count = 0
    for b in boletas:
        est = b["estado"]
        cal = float(b["calificacion"])
        cred = int(b["creditos"])
        if est == "BAJA":
            continue
        if est == "CURSANDO":
            cursando_count += 1
        if est == "APROBADA":
            creditos_aprobados += cred
            aprobadas_count += 1
        elif est == "REPROBADA" and int(b["id"]) in extras_ok:
            creditos_aprobados += cred
            aprobadas_count += 1
            cal = extras_ok[int(b["id"])]
        if cal > 0:
            califs.append(cal)
    promedio = round(sum(califs) / len(califs), 1) if califs else 0.0
    return creditos_aprobados, promedio, cursando_count, aprobadas_count


def enriquecer_boletas_con_extraordinarios(
    conn: sqlite3.Connection,
    matricula: str,
    boletas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Proyecta extraordinarios acreditados y bajas neutras sobre la vista académica conservando el intento ordinario."""
    extras_ok = {
        int(r["boleta_id"]): dict(r)
        for r in conn.execute(
            "SELECT boleta_id, calificacion_extra, folio_acta_extra FROM examenes_extraordinarios WHERE matricula = ? AND estado = 'ACREDITADO'",
            (matricula,),
        ).fetchall()
    }
    res: list[dict[str, Any]] = []
    for row in boletas:
        b = dict(row)
        b["calificacion_ordinaria"] = float(b["calificacion"]) if b["estado"] != "BAJA" else None
        b["estado_ordinario"] = b["estado"]
        b["es_extraordinario"] = False
        b["folio_acta_extra"] = None
        if b["estado"] == "BAJA":
            b["calificacion"] = None
            b["creditos"] = 0
        elif b["estado"] == "REPROBADA" and b.get("id") is not None and int(b["id"]) in extras_ok:
            ex = extras_ok[int(b["id"])]
            b["calificacion"] = float(ex["calificacion_extra"])
            b["estado"] = "ACREDITADA POR EXTRAORDINARIO"
            b["es_extraordinario"] = True
            b["folio_acta_extra"] = ex.get("folio_acta_extra")
        res.append(b)
    return res


def recalcular_academico_alumno(conn: sqlite3.Connection, matricula: str) -> tuple[int, float]:
    """Calcula créditos aprobados reales y promedio desde `boletas_kardex` y extraordinarios acreditados."""
    creditos_aprobados, promedio, _, _ = _materias_con_extraordinario(conn, matricula)
    conn.execute(
        "UPDATE alumnos SET creditos_aprobados = ?, promedio_general = ? WHERE matricula = ?",
        (creditos_aprobados, promedio, matricula),
    )
    return creditos_aprobados, promedio


def calcular_requisitos_titulacion_lectura(conn: sqlite3.Connection, matricula: str) -> dict[str, Any]:
    """Calcula en solo lectura (sin UPDATE) los requisitos de egreso y titulación."""
    alumno = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (matricula,)).fetchone()
    if not alumno:
        return {}

    creditos_reales, _, cursando_count, aprobadas_count = _materias_con_extraordinario(conn, matricula)

    plan_cuatris = int(alumno["cuatrimestres_plan"] or 9)
    cuatri_actual = int(alumno["cuatrimestre_actual"] or 1)

    egreso_ok = bool(cuatri_actual >= plan_cuatris and cursando_count == 0 and aprobadas_count > 0)
    creditos_ok = bool(egreso_ok and creditos_reales >= int(alumno["creditos_totales"]))

    adeudo_info = _calcular_adeudo_neto_conn(conn, matricula)
    cuatris_pagados = {
        int(p["cuatrimestre"])
        for p in adeudo_info["pagos"]
        if p["estado"] in ESTADOS_PAGO_SALDADO
    }
    adeudo_cero = adeudo_info["adeudo_total_neto"] == 0.0 and adeudo_info["cantidad_pendientes"] == 0
    tiene_ultimo_cuatri_cubierto = bool(cuatris_pagados and max(cuatris_pagados) >= plan_cuatris)
    pagos_ok = bool(adeudo_cero and tiene_ultimo_cuatri_cubierto)

    servicio = conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (matricula,)).fetchone()
    servicio_ok = bool(
        servicio
        and servicio["estado"] == "LIBERADO_DIGITAL"
        and int(servicio["horas_acumuladas"]) >= int(servicio["horas_requeridas"])
    )

    return {
        "egreso_ok": egreso_ok,
        "creditos_ok": creditos_ok,
        "pagos_ok": pagos_ok,
        "servicio_ok": servicio_ok,
        "creditos_reales": creditos_reales,
        "creditos_totales": int(alumno["creditos_totales"]),
        "cuatrimestre_actual": cuatri_actual,
        "cuatrimestres_plan": plan_cuatris,
        "materias_cursando": int(cursando_count),
        "adeudo_total_neto": adeudo_info["adeudo_total_neto"],
        "cantidad_pendientes": adeudo_info["cantidad_pendientes"],
        "tiene_ultimo_cuatri_cubierto": tiene_ultimo_cuatri_cubierto,
    }


def evaluar_requisitos_titulacion(conn: sqlite3.Connection, matricula: str) -> dict[str, Any]:
    """Evalúa y sincroniza los requisitos reales de egreso y titulación."""
    alumno = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (matricula,)).fetchone()
    if not alumno:
        return {}

    recalcular_academico_alumno(conn, matricula)
    res = calcular_requisitos_titulacion_lectura(conn, matricula)
    egreso_ok = 1 if res["egreso_ok"] else 0
    creditos_ok = 1 if res["creditos_ok"] else 0
    pagos_ok = 1 if res["pagos_ok"] else 0
    servicio_ok = 1 if res["servicio_ok"] else 0

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        UPDATE tramites_titulacion
        SET requisitos_egreso_ok = ?,
            requisitos_creditos_ok = ?,
            requisitos_pagos_conciliados_ok = ?,
            requisitos_servicio_ok = ?,
            costo_titulacion = 0.0,
            fecha_actualizacion = ?
        WHERE matricula = ?
        """,
        (egreso_ok, creditos_ok, pagos_ok, servicio_ok, ahora, matricula),
    )
    if not (egreso_ok and creditos_ok and pagos_ok and servicio_ok):
        conn.execute(
            """
            UPDATE tramites_titulacion
            SET estado = 'PENDIENTE_REQUISITOS', folio_acta_digital = NULL
            WHERE matricula = ? AND estado = 'TITULACION_APROBADA_SIN_COBRO_EXTRA'
            """,
            (matricula,),
        )
    if egreso_ok and creditos_ok and (alumno["estado_academico"] or "ACTIVO") == "ACTIVO":
        conn.execute(
            "UPDATE alumnos SET estado_academico = 'EGRESADO' WHERE matricula = ? AND estado_academico = 'ACTIVO'",
            (matricula,),
        )

    return res


def registrar_documento_emitido(
    conn: sqlite3.Connection,
    folio: str,
    tipo: str,
    subtipo: str,
    matricula: str,
    emisor: str,
    archivo_pdf: str,
    hash_sha256: str | None = None,
    contenido_hash: str | None = None,
    reemplazar_previos: bool = False,
    sincronizar_hash: bool = False,
) -> dict[str, Any]:
    """Registra de forma inmutable por folio y versionada por subtipo un documento oficial emitido."""
    existente = conn.execute(
        "SELECT * FROM documentos_emitidos WHERE folio = ?",
        (folio,),
    ).fetchone()
    if existente:
        if sincronizar_hash and hash_sha256 and existente["hash_sha256"] != hash_sha256:
            fecha_act = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                UPDATE documentos_emitidos
                SET hash_sha256 = ?, archivo_pdf = ?, contenido_hash = COALESCE(?, contenido_hash), fecha_emision = ?
                WHERE folio = ?
                """,
                (hash_sha256, archivo_pdf, contenido_hash, fecha_act, folio),
            )
            upd = conn.execute("SELECT * FROM documentos_emitidos WHERE folio = ?", (folio,)).fetchone()
            return dict(upd) if upd else dict(existente)
        return dict(existente)

    version = 1
    if reemplazar_previos:
        prev_rows = conn.execute(
            """
            SELECT folio, COALESCE(version, 1) AS version
            FROM documentos_emitidos
            WHERE matricula = ? AND tipo = ? AND subtipo = ? AND estado = 'VIGENTE' AND folio != ?
            """,
            (matricula, tipo, subtipo, folio),
        ).fetchall()
        if prev_rows:
            version = max(int(r["version"] or 1) for r in prev_rows) + 1
            conn.execute(
                """
                UPDATE documentos_emitidos
                SET estado = 'REEMPLAZADA', reemplazado_por = ?
                WHERE matricula = ? AND tipo = ? AND subtipo = ? AND estado = 'VIGENTE' AND folio != ?
                """,
                (folio, matricula, tipo, subtipo, folio),
            )

    fecha_emision = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = f"{folio}|{tipo}|{subtipo}|{matricula}|{emisor}|{fecha_emision}|{archivo_pdf}"
    hash_val = hash_sha256 or hashlib.sha256(payload.encode("utf-8")).hexdigest()
    conn.execute(
        """
        INSERT INTO documentos_emitidos (
            folio, tipo, subtipo, matricula, emisor, fecha_emision, hash_sha256, archivo_pdf, estado,
            version, reemplazado_por, contenido_hash
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'VIGENTE', ?, NULL, ?)
        ON CONFLICT(folio) DO NOTHING
        """,
        (folio, tipo, subtipo, matricula, emisor, fecha_emision, hash_val, archivo_pdf, version, contenido_hash),
    )
    row = conn.execute("SELECT * FROM documentos_emitidos WHERE folio = ?", (folio,)).fetchone()
    return dict(row) if row else {
        "folio": folio,
        "tipo": tipo,
        "subtipo": subtipo,
        "matricula": matricula,
        "emisor": emisor,
        "fecha_emision": fecha_emision,
        "hash_sha256": hash_val,
        "archivo_pdf": archivo_pdf,
        "estado": "VIGENTE",
        "version": version,
        "reemplazado_por": None,
        "contenido_hash": contenido_hash,
    }


def verificar_documento_por_folio(folio: str) -> dict[str, Any] | None:
    """Consulta pública mínima de autenticidad de un documento emitido (incluye versión/reemplazo, sin PII)."""
    init_db()
    seed_db()
    folio_clean = (folio or "").strip()
    if not folio_clean:
        return None
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT folio, tipo, subtipo, fecha_emision, hash_sha256, estado,
                   COALESCE(version, 1) AS version, reemplazado_por
            FROM documentos_emitidos
            WHERE folio = ?
            """,
            (folio_clean,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    metodo_map = {"PAGO_CAJA": "VENTANILLA", "EXENCION_BECA": "BECA_100", "PAGO_SPEI": "SPEI"}
    return {
        "valido": d["estado"] == "VIGENTE",
        "reemplazada": d["estado"] == "REEMPLAZADA",
        "metodo_pago": metodo_map.get(d["tipo"]),
        **d,
    }


def obtener_documento_para_pagina_publica(folio: str) -> dict[str, Any] | None:
    """Datos públicos de un documento para la página /verificar/{folio} (nombre parcial, sin PII completa)."""
    init_db()
    seed_db()
    folio_clean = (folio or "").strip()
    if not folio_clean:
        return None
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT d.folio, d.tipo, d.subtipo, d.fecha_emision, d.hash_sha256, d.estado,
                   d.emisor, a.nombre AS alumno_nombre
            FROM documentos_emitidos d
            JOIN alumnos a ON a.matricula = d.matricula
            WHERE d.folio = ?
            """,
            (folio_clean,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    nombre = (d.pop("alumno_nombre") or "").strip()
    partes = nombre.split()
    if partes:
        parcial = partes[0][:1].upper() + partes[0][1:].lower()
        if len(partes) >= 2:
            parcial += " " + partes[1][:1].upper() + "."
        d["alumno_parcial"] = parcial
    else:
        d["alumno_parcial"] = "Alumno"
    d["valido"] = d["estado"] == "VIGENTE"
    d["reemplazada"] = d["estado"] == "REEMPLAZADA"
    d["hash_abreviado"] = (d.get("hash_sha256") or "")[:12]
    return d


def crear_notificacion(
    conn: sqlite3.Connection,
    matricula: str,
    tipo: str,
    titulo: str,
    mensaje: str,
) -> None:
    """Inserta una notificación real en BD para el expediente del alumno."""
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO notificaciones (matricula, tipo, titulo, mensaje, leida, creado_en)
        VALUES (?, ?, ?, ?, 0, ?)
        """,
        (normalizar_matricula(matricula), tipo[:30], titulo[:120], mensaje[:400], ahora),
    )


def calcular_detalle_pago(pago: dict[str, Any]) -> dict[str, Any]:
    """Calcula monto base, beca vigente aplicada, recargo y monto neto exacto a pagar."""
    p = dict(pago)
    monto_base = float(_money_dec(p.get("monto") or 0.0))
    descuento_beca = float(_money_dec(p.get("beca_descuento_mxn") or 0.0))
    recargo_pct = float(p.get("recargo_pct") or 0.0)
    recargo_condonado = bool(p.get("recargo_condonado"))
    recargo_mxn = float(_money_dec(p.get("recargo_mxn") or 0.0))
    fv = p.get("fecha_vencimiento")

    estado_pago = p.get("estado")
    if estado_pago not in ESTADOS_PAGO_SALDADO:
        if recargo_condonado:
            recargo_mxn = 0.0
        elif recargo_mxn == 0.0 and recargo_pct > 0 and fv:
            dt_fv = _parse_iso_date(fv)
            if dt_fv is not None and dt_fv < date.today():
                recargo_mxn = float((_money_dec(monto_base) * Decimal(str(recargo_pct)) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        neto_dec = max(Decimal("0.00"), _money_dec(monto_base) - _money_dec(descuento_beca) + _money_dec(recargo_mxn))
    elif estado_pago == "CUBIERTO_POR_BECA":
        recargo_mxn = 0.0
        neto_dec = Decimal("0.00")
    else:
        # Ledger inmutable: un pago ya conciliado conserva el monto snapshot pagado (si existe)
        if p.get("monto_pagado_mxn") is not None:
            neto_dec = _money_dec(p["monto_pagado_mxn"])
        else:
            neto_dec = max(Decimal("0.00"), _money_dec(monto_base) - _money_dec(descuento_beca) + _money_dec(recargo_mxn))

    beca_pct = int(p.get("beca_pct") or 0)
    if beca_pct <= 0 and monto_base > 0 and descuento_beca > 0:
        beca_pct = int(round((descuento_beca / monto_base) * 100))
    p["monto_base"] = monto_base
    p["beca_descuento_mxn"] = descuento_beca
    p["beca_pct"] = beca_pct
    p["porcentaje_beca"] = beca_pct
    p["recargo_mxn"] = recargo_mxn
    p["recargo_condonado_mxn"] = float(_money_dec(p.get("recargo_condonado_mxn") or 0.0))
    p["monto_neto"] = float(neto_dec)
    p["metodo_pago"] = p.get("metodo_pago") or ("BECA_100" if estado_pago == "CUBIERTO_POR_BECA" else ("VENTANILLA" if p.get("folio_caja") else "SPEI"))
    p["folio_caja"] = p.get("folio_caja")
    p["saldado"] = bool(estado_pago in ESTADOS_PAGO_SALDADO)
    p["cubierto_por_beca"] = bool(estado_pago == "CUBIERTO_POR_BECA")
    p["es_adeudo_pendiente"] = bool(estado_pago not in ESTADOS_PAGO_SALDADO and float(neto_dec) > 0.0)
    return p


def _calcular_adeudo_neto_conn(conn: sqlite3.Connection, mat: str) -> dict[str, Any]:
    """Implementación interna de `calcular_adeudo_neto` sobre conexión existente."""
    becas_activas = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM becas_solicitudes WHERE matricula = ? AND estado = 'APROBADA' ORDER BY id DESC",
            (mat,),
        ).fetchall()
    ]
    beca_vigente_por_cuatri: dict[int, int] = {}
    for b in becas_activas:
        if b.get("periodo_cuatrimestre") is not None:
            c_idx = int(b["periodo_cuatrimestre"])
            beca_vigente_por_cuatri.setdefault(c_idx, int(b.get("porcentaje_aprobado") or 0))

    pagos_raw = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? ORDER BY cuatrimestre ASC",
            (mat,),
        ).fetchall()
    ]

    conceptos: list[dict[str, Any]] = []
    pagos_enriquecidos: list[dict[str, Any]] = []
    for raw in pagos_raw:
        cuatri = int(raw["cuatrimestre"])
        if raw["estado"] not in ESTADOS_PAGO_SALDADO and cuatri in beca_vigente_por_cuatri:
            pct = beca_vigente_por_cuatri[cuatri]
            desc_calc = float((_money_dec(raw["monto"]) * Decimal(pct) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            raw["beca_descuento_mxn"] = desc_calc
            raw["beca_pct"] = pct
        elif cuatri in beca_vigente_por_cuatri:
            raw["beca_pct"] = beca_vigente_por_cuatri[cuatri]
        det = calcular_detalle_pago(raw)
        pagos_enriquecidos.append(det)
        pagado = det["estado"] in ESTADOS_PAGO_SALDADO or (det["estado"] == "PENDIENTE" and det["monto_neto"] <= 0.0)
        es_adeudo = bool(not pagado and float(det["monto_neto"]) > 0.0)
        conceptos.append(
            {
                "tipo": "COLEGIATURA",
                "cuatrimestre": cuatri,
                "clave_materia": None,
                "concepto": det["concepto"],
                "monto_base": det["monto_base"],
                "beca_descuento_mxn": det["beca_descuento_mxn"],
                "beca_pct": det["beca_pct"],
                "porcentaje_beca": det["porcentaje_beca"],
                "recargo_mxn": det["recargo_mxn"],
                "recargo_condonado_mxn": det.get("recargo_condonado_mxn", 0.0),
                "monto_neto": det["monto_neto"],
                "estado": det["estado"],
                "pagado": pagado,
                "saldado": pagado,
                "cubierto_por_beca": bool(det["estado"] == "CUBIERTO_POR_BECA"),
                "es_adeudo_pendiente": es_adeudo,
                "clabe_dinamica_spei": det["clabe_dinamica_spei"],
                "fecha_vencimiento": det.get("fecha_vencimiento"),
                "metodo_pago": det.get("metodo_pago"),
                "folio_caja": det.get("folio_caja"),
            }
        )

    extras_raw = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM examenes_extraordinarios WHERE matricula = ? ORDER BY id ASC",
            (mat,),
        ).fetchall()
    ]
    for ex in extras_raw:
        pagado_ex = bool(ex["pagado"])
        costo_ex = float(_money_dec(ex.get("costo") or 450.0))
        conceptos.append(
            {
                "tipo": "EXTRAORDINARIO",
                "cuatrimestre": int(ex["cuatrimestre"]),
                "clave_materia": ex["clave_materia"],
                "concepto": f"Examen Extraordinario {ex['clave_materia']} ({ex['cuatrimestre']}°)",
                "monto_base": costo_ex,
                "beca_descuento_mxn": 0.0,
                "recargo_mxn": 0.0,
                "recargo_condonado_mxn": 0.0,
                "monto_neto": costo_ex,
                "estado": ex["estado"],
                "pagado": pagado_ex,
                "saldado": pagado_ex,
                "cubierto_por_beca": False,
                "es_adeudo_pendiente": bool(not pagado_ex and costo_ex > 0.0),
                "clabe_dinamica_spei": None,
                "fecha_vencimiento": None,
            }
        )

    pendientes = [c for c in conceptos if not c["pagado"] and float(c["monto_neto"]) > 0.0]
    adeudo_col = sum((_money_dec(c["monto_neto"]) for c in pendientes if c["tipo"] == "COLEGIATURA"), Decimal("0.00"))
    adeudo_ext = sum((_money_dec(c["monto_neto"]) for c in pendientes if c["tipo"] == "EXTRAORDINARIO"), Decimal("0.00"))
    adeudo_tot = adeudo_col + adeudo_ext

    return {
        "matricula": mat,
        "pagos": pagos_enriquecidos,
        "conceptos": conceptos,
        "pendientes": pendientes,
        "adeudo_colegiaturas_neto": float(adeudo_col),
        "adeudo_extraordinarios_neto": float(adeudo_ext),
        "adeudo_total_neto": float(adeudo_tot),
        "cantidad_pendientes": len(pendientes),
        "cantidad_cubiertos_beca": sum(1 for c in conceptos if c.get("cubierto_por_beca")),
    }


def calcular_adeudo_neto(matricula: str, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Calcula el adeudo neto vigente por cuatrimestre/concepto (base - beca vigente + recargo vigente)."""
    mat = normalizar_matricula(matricula)
    if conn is not None:
        return _calcular_adeudo_neto_conn(conn, mat)
    init_db()
    seed_db()
    with get_connection() as local_conn:
        return _calcular_adeudo_neto_conn(local_conn, mat)


def _demo_habilitado() -> bool:
    """Indica si se siembran los datos/usuarios de demostración.

    Por defecto `UNIFLOW_DEMO=1` (no rompe la demo ni las pruebas). Para un
    despliegue real sin credenciales demo, define `UNIFLOW_DEMO=0`.
    """
    return os.getenv("UNIFLOW_DEMO", "1").strip().lower() in {"1", "true", "yes", "on"}


def seed_db(force: bool = False) -> None:
    """Puebla los datos semilla coherentes con los 3 alumnos demo y sus credenciales."""
    init_db()
    if not _demo_habilitado():
        # Modo sin demo: se deja el esquema vacío y no se siembran usuarios de demostración.
        return
    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM alumnos").fetchone()[0]
        if count > 0 and not force:
            return

        if force:
            for tabla in (
                "inscripciones_cuatrimestre",
                "alumno_grupos",
                "grupo_horarios",
                "grupos",
                "aulas",
                "cortes_caja_detalle",
                "ledger_financiero",
                "docente_asignaciones",
                "convenios_servicio_social",
                "actas_cuatrimestres",
                "ceps_usados",
                "notificaciones",
                "cortes_caja",
                "credenciales_escolares",
                "expediente_documentos",
                "examenes_extraordinarios",
                "bajas_solicitudes",
                "becas_solicitudes",
                "sesiones",
                "usuarios",
                "documentos_emitidos",
                "servicio_social_reportes",
                "bitacora_agentes",
                "capturas_referencia",
                "constancias_solicitudes",
                "tramites_titulacion",
                "servicio_social",
                "pagos_cuatrimestres",
                "boletas_kardex",
                "alumnos",
            ):
                conn.execute(f"DELETE FROM {tabla}")

        alumnos = [
            # Diego: 7° cuatrimestre de 9 (ACTIVO, en curso, NO egresado, NO titulado)
            (
                "UNI-2023-001",
                "CRUZ HERNANDEZ ALEJANDRO",
                "INGENIERÍA EN SISTEMAS COMPUTACIONALES",
                "Plan Cuatrimestral Escolarizada",
                7,
                9,
                0.0,
                0,
                320,
                "Plantel Alfa",
                "ACTIVO",
            ),
            # Sofía: 9° cuatrimestre de 9 concluido (EGRESADO, falta 9° pago y liberar SS)
            (
                "UNI-2023-002",
                "Sofía Ramírez",
                "Lic. en Contaduría Pública",
                "Plan Cuatrimestral Escolarizada",
                9,
                9,
                0.0,
                0,
                310,
                "Plantel Hidalgo",
                "EGRESADO",
            ),
            # Carlos: 4° cuatrimestre de 9 (ACTIVO, en curso)
            (
                "UNI-2024-003",
                "Carlos Mendoza",
                "Lic. en Administración",
                "Plan Cuatrimestral Ejecutiva",
                4,
                9,
                0.0,
                0,
                300,
                "Plantel Independencia",
                "ACTIVO",
                "VESPERTINO",
            ),
            # Valeria: 9° cuatrimestre de 9 concluido, 480h SS liberado, 9/9 pagos y TITULADO (fixture observable)
            (
                "UNI-2022-004",
                "Valeria Soto Mendoza",
                "INGENIERÍA EN SISTEMAS COMPUTACIONALES",
                "Plan Cuatrimestral Escolarizada",
                9,
                9,
                0.0,
                0,
                320,
                "Plantel Central",
                "TITULADO",
                "MATUTINO",
            ),
            # Lucía: 6° cuatrimestre LAD (ACTIVO, con horas de Servicio Social pendientes con evidencia para bandeja de Control)
            (
                "UNI-2025-005",
                "Lucía Fernández Torres",
                "Lic. en Administración",
                "Plan Cuatrimestral Escolarizada",
                6,
                9,
                0.0,
                0,
                300,
                "Plantel Alfa",
                "ACTIVO",
                "MATUTINO",
            ),
        ]
        # Asignar turno VESPERTINO a los 3 alumnos demo originales
        alumnos_con_turno = [
            (*row, "VESPERTINO") if len(row) == 11 else row
            for row in alumnos
        ]
        conn.executemany(
            """
            INSERT INTO alumnos (
                matricula, nombre, carrera, modalidad, cuatrimestre_actual, cuatrimestres_plan,
                promedio_general, creditos_aprobados, creditos_totales, plantel, estado_academico, turno
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            alumnos_con_turno,
        )

        boletas = [
            # UNI-2023-001 (Diego) — 7° en curso (0 créditos aprobados aún) + 1° a 6° aprobados (216 créditos reales)
            ("UNI-2023-001", 7, "ISC-701", "TECNOLOGÍAS DE INFORMACIÓN II", 8.0, 8, "CURSANDO", "Ríos Ortega Carlos Andrés"),
            ("UNI-2023-001", 7, "ISC-702", "TALLER DE PROGRAMACIÓN I", 9.5, 8, "CURSANDO", "Aguilar Medina Luis Alberto"),
            ("UNI-2023-001", 7, "ISC-703", "MULTIMEDIA", 9.6, 8, "CURSANDO", "Cervantes Nava Miguel Ángel"),
            ("UNI-2023-001", 7, "ISC-704", "BASE DE DATOS II", 9.8, 8, "CURSANDO", "Salinas Torres Eduardo"),
            ("UNI-2023-001", 7, "ISC-705", "PROGRAMACIÓN DE INTERFACES", 9.7, 8, "CURSANDO", "Valdés Ponce Héctor"),
            ("UNI-2023-001", 7, "ISC-706", "SIMULACIÓN", 9.4, 8, "CURSANDO", "Noriega Campos Rafael"),
            # 6° Cuatrimestre (48 cr)
            ("UNI-2023-001", 6, "ISC-601", "TECNOLOGÍAS DE INFORMACIÓN I", 8.0, 8, "APROBADA", "Ríos Ortega Carlos Andrés"),
            ("UNI-2023-001", 6, "ISC-602", "MÉTODOS NUMÉRICOS", 9.8, 8, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2023-001", 6, "ISC-603", "ADMINISTRACIÓN FINANCIERA", 9.8, 8, "APROBADA", "Mtra. Carolina Herrera"),
            ("UNI-2023-001", 6, "ISC-604", "BASE DE DATOS I", 10.0, 8, "APROBADA", "Salinas Torres Eduardo"),
            ("UNI-2023-001", 6, "ISC-605", "COMERCIO ELECTRÓNICO", 9.0, 8, "APROBADA", "Mtra. Paola Rangel"),
            ("UNI-2023-001", 6, "ISC-606", "INTRODUCCIÓN A LA INGENIERÍA DE SOFTWARE Y SISTEMAS", 10.0, 8, "APROBADA", "Aguilar Medina Luis Alberto"),
            # 5° Cuatrimestre (24 cr)
            ("UNI-2023-001", 5, "ISC-501", "BASES DE DATOS DISTRIBUIDAS", 9.6, 8, "APROBADA", "Salinas Torres Eduardo"),
            ("UNI-2023-001", 5, "ISC-502", "REDES DE COMPUTADORAS", 9.5, 8, "APROBADA", "Ing. Andrés Solís"),
            ("UNI-2023-001", 5, "ISC-503", "INGENIERÍA DE SOFTWARE", 9.4, 8, "APROBADA", "Mtra. Paola Rangel"),
            # 4° Cuatrimestre (48 cr)
            ("UNI-2023-001", 4, "ISC-401", "ECUACIONES DIFERENCIALES", 8.5, 8, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2023-001", 4, "ISC-402", "PROGRAMACIÓN AVANZADA", 10.0, 8, "APROBADA", "Aguilar Medina Luis Alberto"),
            ("UNI-2023-001", 4, "ISC-403", "ARQUITECTURA DE COMPUTADORAS", 10.0, 8, "APROBADA", "Ing. Andrés Solís"),
            ("UNI-2023-001", 4, "ISC-404", "ELECTRÓNICA ANALÓGICA", 9.4, 8, "APROBADA", "Ing. Gerardo Pineda"),
            ("UNI-2023-001", 4, "ISC-405", "ESTADÍSTICA I", 7.7, 8, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2023-001", 4, "ISC-406", "DESARROLLO HUMANO", 9.0, 8, "APROBADA", "Mtra. Daniela Rosales"),
            # 3° Cuatrimestre (32 cr)
            ("UNI-2023-001", 3, "ISC-301", "ESTRUCTURAS DE DATOS", 9.3, 8, "APROBADA", "Aguilar Medina Luis Alberto"),
            ("UNI-2023-001", 3, "ISC-302", "SISTEMAS OPERATIVOS", 9.2, 8, "APROBADA", "Ing. Andrés Solís"),
            ("UNI-2023-001", 3, "ISC-303", "CÁLCULO INTEGRAL", 8.8, 8, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2023-001", 3, "ISC-304", "PROBABILIDAD Y ESTADÍSTICA", 8.9, 8, "APROBADA", "Mtro. Luis Ordóñez"),
            # 2° Cuatrimestre (32 cr)
            ("UNI-2023-001", 2, "ISC-201", "PROGRAMACIÓN ORIENTADA A OBJETOS", 9.5, 8, "APROBADA", "Aguilar Medina Luis Alberto"),
            ("UNI-2023-001", 2, "ISC-202", "ÁLGEBRA LINEAL", 9.0, 8, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2023-001", 2, "ISC-203", "FUNDAMENTOS DE TELECOMUNICACIONES", 9.1, 8, "APROBADA", "Ing. Andrés Solís"),
            ("UNI-2023-001", 2, "ISC-204", "CONTABILIDAD Y COSTOS", 8.7, 8, "APROBADA", "Mtra. Carolina Herrera"),
            # 1° Cuatrimestre (32 cr) -> Total aprobados = 216/320
            ("UNI-2023-001", 1, "ISC-101", "LÓGICA DE PROGRAMACIÓN", 9.6, 8, "APROBADA", "Aguilar Medina Luis Alberto"),
            ("UNI-2023-001", 1, "ISC-102", "MATEMÁTICAS DISCRETAS", 9.1, 8, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2023-001", 1, "ISC-103", "FUNDAMENTOS DE COMPUTACIÓN", 9.4, 8, "APROBADA", "Ing. Andrés Solís"),
            ("UNI-2023-001", 1, "ISC-104", "COMUNICACIÓN ORAL Y ESCRITA", 9.2, 8, "APROBADA", "Mtra. Daniela Rosales"),

            # UNI-2023-002 (Sofía) — 9 cuatrimestres aprobados sumando exactamente 310/310 créditos
            ("UNI-2023-002", 9, "LCP-901", "Dictamen y Cumplimiento SAT", 9.8, 10, "APROBADA", "C.P. Armando Castillo"),
            ("UNI-2023-002", 9, "LCP-902", "Auditoría Fiscal Avanzada", 9.6, 10, "APROBADA", "C.P. Rebeca Fuentes"),
            ("UNI-2023-002", 9, "LCP-903", "Planeación Financiera Corporativa", 9.5, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2023-002", 9, "LCP-904", "Ética y Normatividad NIF", 9.9, 10, "APROBADA", "Mtra. Daniela Rosales"),
            ("UNI-2023-002", 8, "LCP-801", "Contabilidad Gubernamental", 9.5, 10, "APROBADA", "Mtra. Carolina Herrera"),
            ("UNI-2023-002", 8, "LCP-802", "Seguridad Social y Nóminas", 9.6, 10, "APROBADA", "Mtra. Daniela Rosales"),
            ("UNI-2023-002", 8, "LCP-803", "Impuestos Corporativos II", 9.4, 10, "APROBADA", "C.P. Armando Castillo"),
            ("UNI-2023-002", 8, "LCP-804", "Seminario Fiscal", 9.7, 10, "APROBADA", "C.P. Armando Castillo"),
            ("UNI-2023-002", 7, "LCP-701", "Auditoría Fiscal Electrónica", 9.7, 10, "APROBADA", "C.P. Armando Castillo"),
            ("UNI-2023-002", 7, "LCP-702", "Análisis de Estados Financieros", 9.5, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2023-002", 7, "LCP-703", "Comercio Exterior y Aduanas", 9.6, 10, "APROBADA", "Mtra. Paola Rangel"),
            ("UNI-2023-002", 7, "LCP-704", "Control Interno", 9.5, 10, "APROBADA", "Mtra. Carolina Herrera"),
            ("UNI-2023-002", 6, "LCP-601", "Impuestos Corporativos I", 9.6, 10, "APROBADA", "C.P. Armando Castillo"),
            ("UNI-2023-002", 6, "LCP-602", "Contabilidad de Sociedades", 9.4, 10, "APROBADA", "C.P. Rebeca Fuentes"),
            ("UNI-2023-002", 6, "LCP-603", "Costos Gerenciales", 9.5, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2023-002", 5, "LCP-501", "Auditoría Financiera", 9.7, 10, "APROBADA", "C.P. Rebeca Fuentes"),
            ("UNI-2023-002", 5, "LCP-502", "Derecho Tributario", 9.5, 10, "APROBADA", "Lic. Joaquín Serrano"),
            ("UNI-2023-002", 5, "LCP-503", "Presupuestos Corporativos", 9.4, 10, "APROBADA", "Mtra. Carolina Herrera"),
            ("UNI-2023-002", 4, "LCP-401", "Contabilidad Intermedia II", 9.6, 10, "APROBADA", "Mtra. Carolina Herrera"),
            ("UNI-2023-002", 4, "LCP-402", "Finanzas Corporativas", 9.5, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2023-002", 4, "LCP-403", "Derecho Laboral", 9.3, 10, "APROBADA", "Lic. Joaquín Serrano"),
            ("UNI-2023-002", 3, "LCP-301", "Contabilidad Intermedia I", 9.7, 10, "APROBADA", "Mtra. Carolina Herrera"),
            ("UNI-2023-002", 3, "LCP-302", "Estadística Financiera", 9.5, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2023-002", 3, "LCP-303", "Microeconomía", 9.4, 10, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2023-002", 2, "LCP-201", "Contabilidad Básica II", 9.8, 10, "APROBADA", "C.P. Rebeca Fuentes"),
            ("UNI-2023-002", 2, "LCP-202", "Matemáticas Financieras", 9.6, 10, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2023-002", 2, "LCP-203", "Derecho Mercantil", 9.5, 10, "APROBADA", "Lic. Joaquín Serrano"),
            ("UNI-2023-002", 1, "LCP-101", "Contabilidad Básica I", 9.9, 10, "APROBADA", "C.P. Rebeca Fuentes"),
            ("UNI-2023-002", 1, "LCP-102", "Introducción a la Administración", 9.6, 10, "APROBADA", "Mtra. Paola Rangel"),
            ("UNI-2023-002", 1, "LCP-103", "Fundamentos de Economía", 9.5, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2023-002", 1, "LCP-104", "Metodología de la Investigación", 9.7, 10, "APROBADA", "Mtra. Daniela Rosales"),

            # UNI-2024-003 (Carlos) — 4° en curso; 1° a 3° aprobados (90/300 créditos reales)
            ("UNI-2024-003", 4, "LAD-401", "Gestión de Talento y Nómina", 9.0, 10, "CURSANDO", "Mtra. Daniela Rosales"),
            ("UNI-2024-003", 4, "LAD-402", "Mercadotecnia Digital", 9.1, 10, "CURSANDO", "Mtra. Paola Rangel"),
            ("UNI-2024-003", 4, "LAD-403", "Costos y Presupuestos", 8.8, 10, "CURSANDO", "C.P. Rebeca Fuentes"),
            ("UNI-2024-003", 4, "LAD-404", "Derecho Laboral Empresarial", 8.9, 10, "CURSANDO", "Lic. Joaquín Serrano"),
            ("UNI-2024-003", 3, "LAD-301", "Finanzas Corporativas", 8.6, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2024-003", 3, "LAD-302", "Comportamiento Organizacional", 9.0, 10, "APROBADA", "Mtra. Daniela Rosales"),
            ("UNI-2024-003", 3, "LAD-303", "Investigación de Operaciones", 8.5, 10, "APROBADA", "Mtro. Óscar Núñez"),
            ("UNI-2024-003", 2, "LAD-201", "Contabilidad Administrativa", 8.9, 10, "APROBADA", "C.P. Rebeca Fuentes"),
            ("UNI-2024-003", 2, "LAD-202", "Economía Empresarial", 8.7, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2024-003", 2, "LAD-203", "Derecho Mercantil", 9.1, 10, "APROBADA", "Lic. Joaquín Serrano"),
            ("UNI-2024-003", 1, "LAD-101", "Proceso Administrativo", 8.7, 10, "APROBADA", "Mtro. Luis Ordóñez"),
            ("UNI-2024-003", 1, "LAD-102", "Fundamentos de Mercadotecnia", 8.8, 10, "APROBADA", "Mtra. Paola Rangel"),
            ("UNI-2024-003", 1, "LAD-103", "Matemáticas Financieras", 8.6, 10, "APROBADA", "Mtro. Óscar Núñez"),
        ]
        # UNI-2022-004 (Valeria): 1°..9° aprobados sumando 320/320 créditos reales
        for c_val in range(1, 10):
            for clv_v, nom_v, cred_v, prof_v in _PLANES_ESTUDIO["ISC"][c_val]:
                boletas.append(("UNI-2022-004", c_val, clv_v, nom_v, 9.5, cred_v, "APROBADA", prof_v))
        # UNI-2025-005 (Lucía): 1°..5° aprobados + 6° cursando en LAD
        for c_luc in range(1, 7):
            est_luc = "CURSANDO" if c_luc == 6 else "APROBADA"
            cal_luc = 0.0 if c_luc == 6 else 9.1
            for clv_l, nom_l, cred_l, prof_l in _PLANES_ESTUDIO["LAD"][c_luc]:
                boletas.append(("UNI-2025-005", c_luc, clv_l, nom_l, cal_luc, cred_l, est_luc, prof_l))
        conn.executemany(
            """
            INSERT INTO boletas_kardex (
                matricula, cuatrimestre, clave_materia, materia, calificacion, creditos, estado, profesor
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            boletas,
        )

        pagos = []
        # Diego (UNI-2023-001, 7° cuatrimestre): SOLO cuatrimestres 1..7 (1..6 conciliados, 7° pendiente)
        for c in range(1, 8):
            pagado = c <= 6
            pagos.append(
                (
                    "UNI-2023-001",
                    c,
                    f"Colegiatura e Inscripción {c}° Cuatrimestre",
                    3450.0,
                    "2026-12-15" if not pagado else f"2026-0{c}-20",
                    10.0,
                    generar_clabe_valida(1, c),
                    f"CEP-BANXICO-20260{c}15-001{c}" if pagado else None,
                    "PAGADO_CONCILIADO" if pagado else "PENDIENTE",
                    f"2026-0{c}-15 10:15:00" if pagado else None,
                    0,
                )
            )

        # Sofía (UNI-2023-002, 9° cuatrimestre): 1..8 conciliados, 9° pendiente ($3,200 MXN)
        for c in range(1, 10):
            pagado = c <= 8
            pagos.append(
                (
                    "UNI-2023-002",
                    c,
                    f"Colegiatura e Inscripción {c}° Cuatrimestre",
                    3200.0,
                    "2026-12-15" if not pagado else f"2026-0{c}-20",
                    10.0,
                    generar_clabe_valida(2, c),
                    f"CEP-BANXICO-20260{c}12-002{c}" if pagado else None,
                    "PAGADO_CONCILIADO" if pagado else "PENDIENTE",
                    f"2026-0{c}-12 09:30:00" if pagado else None,
                    0,
                )
            )

        # Carlos (UNI-2024-003, 4° cuatrimestre): 1..3 conciliados, 4° pendiente ($3,100 MXN)
        for c in range(1, 5):
            pagado = c <= 3
            pagos.append(
                (
                    "UNI-2024-003",
                    c,
                    f"Colegiatura e Inscripción {c}° Cuatrimestre",
                    3100.0,
                    "2026-12-15" if not pagado else f"2026-0{c}-20",
                    10.0,
                    generar_clabe_valida(3, c),
                    f"CEP-BANXICO-20260{c}18-003{c}" if pagado else None,
                    "PAGADO_CONCILIADO" if pagado else "PENDIENTE",
                    f"2026-0{c}-18 14:20:00" if pagado else None,
                    0,
                )
            )

        # Valeria (UNI-2022-004, 9° cuatrimestre TITULADO): 1..9 conciliados en 2025 (no mueve corte de hoy)
        for c in range(1, 10):
            pagos.append(
                (
                    "UNI-2022-004",
                    c,
                    f"Colegiatura e Inscripción {c}° Cuatrimestre",
                    3450.0,
                    f"2025-0{c}-20",
                    10.0,
                    generar_clabe_valida(4, c),
                    f"CEP-BANXICO-20250{c}10-004{c}",
                    "PAGADO_CONCILIADO",
                    f"2025-0{c}-10 10:00:00",
                    0,
                )
            )

        # Lucía (UNI-2025-005, 6° cuatrimestre ACTIVO): 1..6 conciliados en 2025 (no mueve corte de hoy)
        for c in range(1, 7):
            pagos.append(
                (
                    "UNI-2025-005",
                    c,
                    f"Colegiatura e Inscripción {c}° Cuatrimestre",
                    3100.0,
                    f"2025-0{c}-20",
                    10.0,
                    generar_clabe_valida(5, c),
                    f"CEP-BANXICO-20250{c}14-005{c}",
                    "PAGADO_CONCILIADO",
                    f"2025-0{c}-14 11:00:00",
                    0,
                )
            )

        conn.executemany(
            """
            INSERT INTO pagos_cuatrimestres (
                matricula, cuatrimestre, concepto, monto, fecha_vencimiento, recargo_pct,
                clabe_dinamica_spei, clave_rastreo_cep, estado, fecha_pago, requiere_comprobante_fisico
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            pagos,
        )

        servicios = [
            (
                "UNI-2023-001",
                "Dirección de Innovación Tecnológica León",
                "Modernización del Sistema Universitario sin Ventanillas",
                480,
                440,
                0,
                "EN_PROCESO",
                None,
                None,
                None,
            ),
            (
                "UNI-2023-002",
                "Despacho Fiscal del Bajío S.C.",
                "Automatización CFDI 4.0 PyMEs",
                480,
                440,
                0,
                "EN_PROCESO",
                None,
                None,
                None,
            ),
            (
                "UNI-2024-003",
                "Cámara de Comercio y Servicios Empresariales León",
                "Digitalización de PyMEs Locales",
                480,
                200,
                0,
                "EN_PROCESO",
                None,
                None,
                None,
            ),
            (
                "UNI-2022-004",
                "Centro de Innovación Industrial del Bajío",
                "Plataforma Escolar Digital Auditada",
                480,
                480,
                0,
                "LIBERADO_DIGITAL",
                "SS-UNI-2026-DEMO04",
                "control",
                "2025-11-15 12:00:00",
            ),
            (
                "UNI-2025-005",
                "Secretaría de Economía Sustentable Guanajuato",
                "Tablero de Indicadores MiPyMEs",
                480,
                320,
                24,
                "EN_PROCESO",
                None,
                None,
                None,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO servicio_social (
                matricula, dependencia_empresa, proyecto, horas_requeridas,
                horas_acumuladas, horas_pendientes_validacion, estado, folio_liberacion,
                validado_por, fecha_validacion
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            servicios,
        )

        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        titulaciones = [
            ("UNI-2023-001", "Titulación Directa por Promedio y Créditos", 0, 0, 0, 0, 0.0, "PENDIENTE_REQUISITOS", None, ahora, None, None, None, None, None, None),
            ("UNI-2023-002", "Titulación Directa por Promedio y Créditos", 1, 1, 0, 0, 0.0, "PENDIENTE_REQUISITOS", None, ahora, None, None, None, None, None, None),
            ("UNI-2024-003", "Por definir al concluir 9° cuatrimestre", 0, 0, 0, 0, 0.0, "PENDIENTE_REQUISITOS", None, ahora, None, None, None, None, None, None),
            ("UNI-2022-004", "Titulación Directa por Promedio y Créditos", 1, 1, 1, 1, 0.0, "TITULACION_APROBADA_SIN_COBRO_EXTRA", "TIT-UNI-2026-DEMO04", ahora, "control", ahora, "rectoria", "Dra. Laura Méndez Ríos, Rectora", ahora, None),
            ("UNI-2025-005", "Por definir al concluir 9° cuatrimestre", 0, 0, 1, 0, 0.0, "PENDIENTE_REQUISITOS", None, ahora, None, None, None, None, None, None),
        ]
        conn.executemany(
            """
            INSERT INTO tramites_titulacion (
                matricula, modalidad_titulacion, requisitos_egreso_ok, requisitos_creditos_ok,
                requisitos_pagos_conciliados_ok, requisitos_servicio_ok,
                costo_titulacion, estado, folio_acta_digital, fecha_actualizacion,
                aprobado_por, aprobado_en, firmado_por, firmado_nombre, firmado_en, motivo_rechazo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            titulaciones,
        )

        for mat in ("UNI-2023-001", "UNI-2023-002", "UNI-2024-003", "UNI-2022-004", "UNI-2025-005"):
            evaluar_requisitos_titulacion(conn, mat)

        usuarios_seed = []
        for al in _SEED_USERS["alumnos"]:
            usuarios_seed.append(
                (al["matricula"], hash_secret(al["nip"]), "alumno", al["matricula"], al["nombre"], 1)
            )
        for st in _SEED_USERS["personal"]:
            usuarios_seed.append(
                (st["usuario"], hash_secret(st["password"]), st["rol"], None, st["nombre"], 1)
            )
        conn.executemany(
            """
            INSERT INTO usuarios (username, password_hash, rol, matricula, nombre, activo)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            usuarios_seed,
        )

        # Registrar CEPs globales de los pagos ya conciliados y snapshot de monto_pagado_mxn
        pagos_conc_seed = conn.execute(
            "SELECT matricula, cuatrimestre, monto, clave_rastreo_cep, fecha_pago FROM pagos_cuatrimestres WHERE estado = 'PAGADO_CONCILIADO'"
        ).fetchall()
        for p_row in pagos_conc_seed:
            conn.execute(
                "UPDATE pagos_cuatrimestres SET monto_pagado_mxn = ? WHERE matricula = ? AND cuatrimestre = ?",
                (p_row["monto"], p_row["matricula"], p_row["cuatrimestre"]),
            )
            if p_row["clave_rastreo_cep"]:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO ceps_usados (
                        clave_rastreo_cep, tipo_concepto, referencia_id, matricula, monto_mxn, actor_usuario, creado_en
                    ) VALUES (?, 'COLEGIATURA', ?, ?, ?, 'sistema_seed', ?)
                    """,
                    (
                        p_row["clave_rastreo_cep"],
                        f"c{p_row['cuatrimestre']}",
                        p_row["matricula"],
                        p_row["monto"],
                        p_row["fecha_pago"] or ahora,
                    ),
                )

        # Actas iniciales por cada cuatrimestre con boletas sembradas:
        # UNI-2022-004 concluidas y cerradas; periodos históricos (< cuatrimestre_actual) también nacen cerrados.
        cuatri_actual_map = {
            r["matricula"]: int(r["cuatrimestre_actual"])
            for r in conn.execute("SELECT matricula, cuatrimestre_actual FROM alumnos").fetchall()
        }
        actas_seed = conn.execute(
            "SELECT DISTINCT matricula, cuatrimestre FROM boletas_kardex"
        ).fetchall()
        for r in actas_seed:
            mat_a = r["matricula"]
            cuatri_a = int(r["cuatrimestre"])
            hist_cerrada = mat_a == "UNI-2022-004" or cuatri_a < cuatri_actual_map.get(mat_a, 1)
            if hist_cerrada:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO actas_cuatrimestres (matricula, cuatrimestre, estado, cerrada_por, cerrada_en)
                    VALUES (?, ?, 'CERRADA', 'control', ?)
                    """,
                    (mat_a, cuatri_a, ahora),
                )
            else:
                conn.execute(
                    "INSERT OR IGNORE INTO actas_cuatrimestres (matricula, cuatrimestre, estado) VALUES (?, ?, 'ABIERTA')",
                    (mat_a, cuatri_a),
                )
        conn.execute(
            """
            UPDATE boletas_kardex
            SET acta_cerrada = 1, acta_cerrada_por = 'control', acta_cerrada_en = ?
            WHERE matricula = 'UNI-2022-004'
               OR cuatrimestre < COALESCE((SELECT cuatrimestre_actual FROM alumnos WHERE alumnos.matricula = boletas_kardex.matricula), 1)
            """,
            (ahora,),
        )

        # Asignaciones mínimas de docente titular para los expedientes demo activos/egresados
        conn.executemany(
            "INSERT OR IGNORE INTO docente_asignaciones (username, matricula, cuatrimestre, clave_materia) VALUES (?, ?, 0, '*')",
            [("docente", "UNI-2023-001"), ("docente", "UNI-2023-002"), ("docente", "UNI-2024-003")],
        )

        # Convenios de Servicio Social vigentes para los expedientes demo (alumnos nuevos nacen sin convenio)
        convenios_seed = [
            ("UNI-2023-001", "Dirección de Innovación Tecnológica León", "Ing. Alejandro Morales", "vinculacion@ditleon.gob.mx", "2026-01-15", "2027-06-30", 1, ahora),
            ("UNI-2023-002", "Despacho Fiscal del Bajío S.C.", "C.P. Lorena Jiménez", "rh@fiscalbajio.mx", "2026-01-15", "2027-06-30", 1, ahora),
            ("UNI-2024-003", "Cámara de Comercio y Servicios Empresariales León", "Lic. Ricardo Salinas", "contacto@canacoleo.org.mx", "2026-02-01", "2027-06-30", 1, ahora),
            ("UNI-2022-004", "Centro de Innovación Industrial del Bajío", "Dra. Sofía Herrera", "vinculacion@ciibajio.mx", "2025-01-15", "2027-06-30", 1, ahora),
            ("UNI-2025-005", "Secretaría de Economía Sustentable Guanajuato", "Mtra. Andrea Salgado", "servicio@economia.gto.mx", "2026-01-20", "2027-06-30", 1, ahora),
        ]
        conn.executemany(
            """
            INSERT INTO convenios_servicio_social (
                matricula, dependencia, responsable, correo_contacto, vigencia_inicio, vigencia_fin, activo, creado_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            convenios_seed,
        )

        # Respaldos históricos iniciales (>7 días atrás) para horas acumuladas de demo
        fecha_hist = "2026-09-01 10:00:00"
        for mat_ss, hrs_init in (("UNI-2023-001", 440), ("UNI-2023-002", 440), ("UNI-2024-003", 200), ("UNI-2022-004", 480), ("UNI-2025-005", 320)):
            cur_cap = conn.execute(
                """
                INSERT INTO capturas_referencia (timestamp, matricula, nombre_archivo, tipo_documento, notas)
                VALUES (?, ?, ?, 'Evidencia Servicio Social', 'Bitácoras históricas validadas previas')
                """,
                (fecha_hist, mat_ss, f"seed_ss_historico_{mat_ss}.png"),
            )
            cap_hist_id = cur_cap.lastrowid
            conn.execute(
                """
                INSERT INTO servicio_social_reportes (
                    matricula, horas_reportadas, actividad, evidencia_captura_id, estado, observaciones, revisado_por, creado_en, revisado_en
                ) VALUES (?, ?, ?, ?, 'VALIDADO', 'Bitácora histórica consolidada del periodo previo', 'control', ?, ?)
                """,
                (mat_ss, hrs_init, "Actividades acumuladas periodo previo", cap_hist_id, fecha_hist, fecha_hist),
            )

        # Reporte pendiente con evidencia real para Lucía (UNI-2025-005) en bandeja de Control Escolar
        cap_dir_seed = BASE_DIR / "capturas_uni"
        cap_dir_seed.mkdir(parents=True, exist_ok=True)
        seed_ss_png = cap_dir_seed / "seed_ss_pendiente_UNI-2025-005.png"
        if not seed_ss_png.exists():
            seed_ss_png.write_bytes(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x08\x00\x00\x00\x08\x08\x02\x00\x00\x00Km)\xdc"
                b"\x00\x00\x00\x16IDATx\x9ccddbf\xa0\x040\x100\x04\x18\x02\x8c\x00\x00\x1a\x94\x01\x01\x14\xbe\xd2`"
                b"\x00\x00\x00\x00IEND\xaeB`\x82"
            )
        cur_cap_pend = conn.execute(
            """
            INSERT INTO capturas_referencia (timestamp, matricula, nombre_archivo, tipo_documento, notas)
            VALUES (?, 'UNI-2025-005', 'seed_ss_pendiente_UNI-2025-005.png', 'Evidencia Servicio Social', 'Bitácora semanal firmada por dependencia')
            """,
            (ahora,),
        )
        conn.execute(
            """
            INSERT INTO servicio_social_reportes (
                matricula, horas_reportadas, actividad, evidencia_captura_id, estado, observaciones, creado_en
            ) VALUES ('UNI-2025-005', 24, 'Elaboración de reporte mensual de indicadores MiPyMEs y seguimiento documental', ?, 'PENDIENTE_VALIDACION', 'Bitácora semanal adjunta con sello', ?)
            """,
            (cur_cap_pend.lastrowid, ahora),
        )

        # Checklist documental inicial del expediente (5 documentos obligatorios por alumno; nunca EN_REVISION sin captura)
        docs_seed = []
        for mat in ("UNI-2023-001", "UNI-2023-002", "UNI-2024-003", "UNI-2022-004", "UNI-2025-005"):
            for idx_doc, (tipo_doc, etiq) in enumerate(EXPEDIENTE_DOC_CATALOGO):
                if mat in {"UNI-2023-002", "UNI-2022-004"}:
                    est_doc = "APROBADO"
                elif mat == "UNI-2023-001":
                    est_doc = "APROBADO" if idx_doc < 3 else "PENDIENTE"
                else:
                    est_doc = "APROBADO" if idx_doc < 2 else "PENDIENTE"
                cap_doc_id = None
                if est_doc == "APROBADO":
                    cur_exp_cap = conn.execute(
                        """
                        INSERT INTO capturas_referencia (timestamp, matricula, nombre_archivo, tipo_documento, notas)
                        VALUES (?, ?, ?, ?, 'Documento validado en expediente inicial')
                        """,
                        (fecha_hist, mat, f"seed_exp_{mat}_{tipo_doc}.png", etiq),
                    )
                    cap_doc_id = cur_exp_cap.lastrowid
                docs_seed.append((mat, tipo_doc, etiq, cap_doc_id, est_doc, "control" if est_doc == "APROBADO" else None, "", ahora))
        conn.executemany(
            """
            INSERT INTO expediente_documentos (
                matricula, tipo_documento, etiqueta, captura_id, estado, revisor, observaciones, actualizado_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            docs_seed,
        )

        # Notificaciones reales generadas desde la BD
        crear_notificacion(conn, "UNI-2023-001", "FINANZAS", "Pago pendiente del 7° cuatrimestre", "Tienes un adeudo pendiente de $3,450.00 MXN (vencimiento 2026-12-15).")
        crear_notificacion(conn, "UNI-2023-001", "DOCUMENTAL", "Documento pendiente en expediente", "Falta por entregar/aprobar tu Fotografía en Revisión Documental.")
        crear_notificacion(conn, "UNI-2023-002", "FINANZAS", "Pago pendiente del 9° cuatrimestre", "Tienes un adeudo pendiente de $3,200.00 MXN para completar requisitos de titulación.")
        crear_notificacion(conn, "UNI-2023-002", "CONSTANCIAS", "Constancia en firma de Rectoría", "Tu Constancia para Beca Académica fue validada por Control Escolar y está pendiente de firma de Rectoría.")
        crear_notificacion(conn, "UNI-2024-003", "FINANZAS", "Pago pendiente del 4° cuatrimestre", "Tienes un adeudo pendiente de $3,100.00 MXN (vencimiento 2026-12-15).")
        crear_notificacion(conn, "UNI-2024-003", "CONSTANCIAS", "Constancia recibida", "Tu Constancia de Estudios Digital fue recibida y espera revisión de Control Escolar.")
        crear_notificacion(conn, "UNI-2022-004", "TITULACION", "Titulación aprobada sin cobro extra", "Tu acta digital TIT-UNI-2026-DEMO04 y tu carta de liberación SS-UNI-2026-DEMO04 están disponibles para descarga.")
        crear_notificacion(conn, "UNI-2025-005", "SERVICIO_SOCIAL", "Reporte enviado a validación", "Tu reporte de 24 h de Servicio Social está en espera de revisión por Control Escolar.")

        # Solicitudes iniciales en cada bandeja (Control Escolar, Rectoría, Finanzas)
        fecha_hoy_doc = datetime.now().strftime("%d/%m/%Y")
        conn.execute(
            """
            INSERT INTO constancias_solicitudes (
                matricula, fecha, titulo, costo, estado, folio, emisor, creado_en, actualizado_en
            ) VALUES ('UNI-2024-003', ?, 'CONSTANCIA DE ESTUDIOS DIGITAL', 0.0, 'SOLICITADA', 'CONST-UNI-2026-SEED03', 'UNI-2024-003', ?, ?)
            """,
            (fecha_hoy_doc, ahora, ahora),
        )
        conn.execute(
            """
            INSERT INTO constancias_solicitudes (
                matricula, fecha, titulo, costo, estado, folio, emisor,
                revisado_por, revisado_nombre, revisado_en, observaciones_control, creado_en, actualizado_en
            ) VALUES (
                'UNI-2023-002', ?, 'CONSTANCIA PARA BECA ACADÉMICA', 0.0, 'PENDIENTE_FIRMA', 'CONST-UNI-2026-SEED02', 'UNI-2023-002',
                'control', 'Control Escolar (Ventanilla)', ?, 'Promedio y matrícula verificados. Lista para firma de Rectoría.', ?, ?
            )
            """,
            (fecha_hoy_doc, ahora, ahora, ahora),
        )
        cur_val_c = conn.execute(
            """
            INSERT INTO constancias_solicitudes (
                matricula, fecha, titulo, costo, estado, folio, emisor,
                revisado_por, revisado_nombre, revisado_en, observaciones_control,
                firmado_por, firmado_nombre, firmado_en, creado_en, actualizado_en
            ) VALUES (
                'UNI-2022-004', ?, 'KÁRDEX DIGITAL CON CALIFICACIONES', 0.0, 'LISTA_PARA_DESCARGA', 'CONST-UNI-2026-DEMO04', 'UNI-2022-004',
                'control', 'Control Escolar (Ventanilla)', ?, 'Egresada validada.',
                'rectoria', 'Dra. Laura Méndez Ríos, Rectora', ?, ?, ?
            )
            """,
            (fecha_hoy_doc, ahora, ahora, ahora, ahora),
        )
        const_val_seed_id = cur_val_c.lastrowid

        # Beca pendiente en bandeja de Finanzas (para Carlos UNI-2024-003)
        conn.execute(
            """
            INSERT INTO becas_solicitudes (
                matricula, tipo_beca, porcentaje_solicitado, porcentaje_aprobado, motivo, periodo_cuatrimestre, estado, creado_en
            ) VALUES ('UNI-2024-003', 'SOCIOECONOMICA', 25, 0, 'Apoyo socioeconómico para 4° cuatrimestre', 4, 'SOLICITADA', ?)
            """,
            (ahora,),
        )

        # Aulas, grupos y bloques horarios dinámicos para reemplazar los diccionarios estáticos
        aulas_seed = [
            ("A-101", "Aula A-101", "PLANTEL ALFA", 35, "AULA"),
            ("A-L201", "Lab. Cómputo A-L201", "PLANTEL ALFA", 30, "LABORATORIO"),
            ("H-102", "Aula H-102", "PLANTEL HIDALGO", 35, "AULA"),
            ("I-103", "Aula I-103", "PLANTEL INDEPENDENCIA", 35, "AULA"),
            ("C-101", "Aula C-101", "Plantel Central", 40, "AULA"),
            ("C-102", "Aula C-102", "Plantel Central", 40, "AULA"),
            ("C-201", "Lab. Sistemas C-201", "Plantel Central", 35, "LABORATORIO"),
            ("C-202", "Aula C-202", "Plantel Central", 40, "AULA"),
        ]
        conn.executemany(
            "INSERT INTO aulas (clave, nombre, plantel, capacidad, tipo) VALUES (?, ?, ?, ?, ?)",
            aulas_seed,
        )
        aula_map = {r["clave"]: int(r["id"]) for r in conn.execute("SELECT id, clave FROM aulas").fetchall()}

        grupos_seed = [
            ("ISC 7A", "INGENIERÍA EN SISTEMAS COMPUTACIONALES", 7, "VESPERTINO", "PLANTEL ALFA", 35),
            ("LCP 9A", "LIC. EN CONTADURÍA PÚBLICA", 9, "VESPERTINO", "PLANTEL HIDALGO", 35),
            ("LAD 4A", "LIC. EN ADMINISTRACIÓN", 4, "VESPERTINO", "PLANTEL INDEPENDENCIA", 35),
            ("ISC 9V", "INGENIERÍA EN SISTEMAS COMPUTACIONALES", 9, "MATUTINO", "Plantel Central", 35),
        ]
        conn.executemany(
            "INSERT INTO grupos (clave_grupo, carrera, cuatrimestre, turno, plantel, cupo) VALUES (?, ?, ?, ?, ?, ?)",
            grupos_seed,
        )
        grupo_map = {r["clave_grupo"]: int(r["id"]) for r in conn.execute("SELECT id, clave_grupo FROM grupos").fetchall()}

        bloques_seed = [
            # Diego: ISC 7A (PLANTEL ALFA)
            (grupo_map["ISC 7A"], "ISC-701", "Tecnologías de la Información II", "prof_santos", "Ríos Ortega Carlos Andrés", aula_map["A-101"], "Lu", 1, "16:00", "16:50"),
            (grupo_map["ISC 7A"], "ISC-702", "Taller de Programación I", "docente", "Aguilar Medina Luis Alberto", aula_map["A-L201"], "Ma", 1, "16:00", "16:50"),
            (grupo_map["ISC 7A"], "ISC-702", "Taller de Programación I", "docente", "Aguilar Medina Luis Alberto", aula_map["A-L201"], "Mi", 1, "16:00", "16:50"),
            (grupo_map["ISC 7A"], "ISC-701", "Tecnologías de la Información II", "prof_santos", "Ríos Ortega Carlos Andrés", aula_map["A-101"], "Lu", 2, "17:00", "17:50"),
            (grupo_map["ISC 7A"], "ISC-706", "Simulación", "prof_perez", "Noriega Campos Rafael", aula_map["A-L201"], "Ma", 2, "17:00", "17:50"),
            (grupo_map["ISC 7A"], "ISC-702", "Taller de Programación I", "docente", "Aguilar Medina Luis Alberto", aula_map["A-L201"], "Mi", 2, "17:00", "17:50"),
            (grupo_map["ISC 7A"], "ISC-701", "Tecnologías de la Información II", "prof_santos", "Ríos Ortega Carlos Andrés", aula_map["A-101"], "Ju", 2, "17:00", "17:50"),
            (grupo_map["ISC 7A"], "ISC-705", "Programación de Interfaces", "prof_mendoza", "Valdés Ponce Héctor", aula_map["A-L201"], "Vi", 2, "17:00", "17:50"),
            (grupo_map["ISC 7A"], "ISC-704", "Base de Datos II", "prof_garavito", "Salinas Torres Eduardo", aula_map["A-L201"], "Lu", 3, "18:00", "18:50"),
            (grupo_map["ISC 7A"], "ISC-706", "Simulación", "prof_perez", "Noriega Campos Rafael", aula_map["A-L201"], "Ma", 3, "18:00", "18:50"),
            (grupo_map["ISC 7A"], "ISC-703", "Multimedia", "prof_mancilla", "Cervantes Nava Miguel Ángel", aula_map["A-101"], "Mi", 3, "18:00", "18:50"),
            (grupo_map["ISC 7A"], "ISC-701", "Tecnologías de la Información II", "prof_santos", "Ríos Ortega Carlos Andrés", aula_map["A-101"], "Ju", 3, "18:00", "18:50"),
            (grupo_map["ISC 7A"], "ISC-706", "Simulación", "prof_perez", "Noriega Campos Rafael", aula_map["A-L201"], "Vi", 3, "18:00", "18:50"),
            (grupo_map["ISC 7A"], "ISC-704", "Base de Datos II", "prof_garavito", "Salinas Torres Eduardo", aula_map["A-L201"], "Lu", 4, "19:00", "19:50"),
            (grupo_map["ISC 7A"], "ISC-703", "Multimedia", "prof_mancilla", "Cervantes Nava Miguel Ángel", aula_map["A-101"], "Mi", 4, "19:00", "19:50"),
            (grupo_map["ISC 7A"], "ISC-705", "Programación de Interfaces", "prof_mendoza", "Valdés Ponce Héctor", aula_map["A-L201"], "Ju", 4, "19:00", "19:50"),
            (grupo_map["ISC 7A"], "ISC-706", "Simulación", "prof_perez", "Noriega Campos Rafael", aula_map["A-L201"], "Vi", 4, "19:00", "19:50"),
            (grupo_map["ISC 7A"], "ISC-704", "Base de Datos II", "prof_garavito", "Salinas Torres Eduardo", aula_map["A-L201"], "Lu", 5, "20:00", "20:50"),
            (grupo_map["ISC 7A"], "ISC-703", "Multimedia", "prof_mancilla", "Cervantes Nava Miguel Ángel", aula_map["A-101"], "Mi", 5, "20:00", "20:50"),
            (grupo_map["ISC 7A"], "ISC-705", "Programación de Interfaces", "prof_mendoza", "Valdés Ponce Héctor", aula_map["A-L201"], "Ju", 5, "20:00", "20:50"),
            # Sofía: LCP 9A (PLANTEL HIDALGO / NORTE)
            (grupo_map["LCP 9A"], "LCP-901", "Dictamen y Cumplimiento SAT", "prof_torres", "C.P. Armando Castillo", aula_map["H-102"], "Lu", 1, "16:00", "16:50"),
            (grupo_map["LCP 9A"], "LCP-902", "Auditoría Fiscal Avanzada", "prof_morales", "C.P. Rebeca Fuentes", aula_map["H-102"], "Ma", 1, "16:00", "16:50"),
            (grupo_map["LCP 9A"], "LCP-901", "Dictamen y Cumplimiento SAT", "prof_torres", "C.P. Armando Castillo", aula_map["H-102"], "Mi", 1, "16:00", "16:50"),
            (grupo_map["LCP 9A"], "LCP-901", "Dictamen y Cumplimiento SAT", "prof_torres", "C.P. Armando Castillo", aula_map["H-102"], "Lu", 2, "17:00", "17:50"),
            (grupo_map["LCP 9A"], "LCP-801", "Seminario de Contabilidad Gubernamental", "prof_campos", "Mtra. Carolina Herrera", aula_map["H-102"], "Ma", 2, "17:00", "17:50"),
            (grupo_map["LCP 9A"], "LCP-902", "Auditoría Fiscal Avanzada", "prof_morales", "C.P. Rebeca Fuentes", aula_map["H-102"], "Mi", 2, "17:00", "17:50"),
            (grupo_map["LCP 9A"], "LCP-903", "Planeación Financiera Corporativa", "prof_silva", "Mtro. Luis Ordóñez", aula_map["H-102"], "Ju", 2, "17:00", "17:50"),
            (grupo_map["LCP 9A"], "LCP-903", "Planeación Financiera Corporativa", "prof_silva", "Mtro. Luis Ordóñez", aula_map["H-102"], "Lu", 3, "18:00", "18:50"),
            (grupo_map["LCP 9A"], "LCP-801", "Seminario de Contabilidad Gubernamental", "prof_campos", "Mtra. Carolina Herrera", aula_map["H-102"], "Ma", 3, "18:00", "18:50"),
            (grupo_map["LCP 9A"], "LCP-902", "Auditoría Fiscal Avanzada", "prof_morales", "C.P. Rebeca Fuentes", aula_map["H-102"], "Mi", 3, "18:00", "18:50"),
            (grupo_map["LCP 9A"], "LCP-904", "Ética y Normatividad NIF", "prof_vega", "Mtra. Daniela Rosales", aula_map["H-102"], "Ju", 3, "18:00", "18:50"),
            (grupo_map["LCP 9A"], "LCP-903", "Planeación Financiera Corporativa", "prof_silva", "Mtro. Luis Ordóñez", aula_map["H-102"], "Vi", 3, "18:00", "18:50"),
            (grupo_map["LCP 9A"], "LCP-904", "Ética y Normatividad NIF", "prof_vega", "Mtra. Daniela Rosales", aula_map["H-102"], "Ma", 4, "19:00", "19:50"),
            (grupo_map["LCP 9A"], "LCP-904", "Ética y Normatividad NIF", "prof_vega", "Mtra. Daniela Rosales", aula_map["H-102"], "Ju", 4, "19:00", "19:50"),
            # Carlos: LAD 4A (PLANTEL INDEPENDENCIA)
            (grupo_map["LAD 4A"], "LAD-401", "Gestión de Talento y Nómina", "prof_vega", "Mtra. Daniela Rosales", aula_map["I-103"], "Lu", 3, "18:00", "18:50"),
            (grupo_map["LAD 4A"], "LAD-402", "Mercadotecnia Digital", "prof_padilla", "Mtra. Paola Rangel", aula_map["I-103"], "Ma", 3, "18:00", "18:50"),
            (grupo_map["LAD 4A"], "LAD-401", "Gestión de Talento y Nómina", "prof_vega", "Mtra. Daniela Rosales", aula_map["I-103"], "Mi", 3, "18:00", "18:50"),
            (grupo_map["LAD 4A"], "LAD-403", "Costos y Presupuestos", "prof_morales", "C.P. Rebeca Fuentes", aula_map["I-103"], "Ju", 3, "18:00", "18:50"),
            (grupo_map["LAD 4A"], "LAD-403", "Costos y Presupuestos", "prof_morales", "C.P. Rebeca Fuentes", aula_map["I-103"], "Lu", 4, "19:00", "19:50"),
            (grupo_map["LAD 4A"], "LAD-402", "Mercadotecnia Digital", "prof_padilla", "Mtra. Paola Rangel", aula_map["I-103"], "Ma", 4, "19:00", "19:50"),
            (grupo_map["LAD 4A"], "LAD-404", "Derecho Laboral Empresarial", "prof_ruiz", "Lic. Joaquín Serrano", aula_map["I-103"], "Mi", 4, "19:00", "19:50"),
            (grupo_map["LAD 4A"], "LAD-403", "Costos y Presupuestos", "prof_morales", "C.P. Rebeca Fuentes", aula_map["I-103"], "Ju", 4, "19:00", "19:50"),
            (grupo_map["LAD 4A"], "LAD-404", "Derecho Laboral Empresarial", "prof_ruiz", "Lic. Joaquín Serrano", aula_map["I-103"], "Vi", 4, "19:00", "19:50"),
            (grupo_map["LAD 4A"], "LAD-405", "Estadística para Negocios", "prof_silva", "Mtro. Luis Ordóñez", aula_map["I-103"], "Lu", 5, "20:00", "20:50"),
            (grupo_map["LAD 4A"], "LAD-404", "Derecho Laboral Empresarial", "prof_ruiz", "Lic. Joaquín Serrano", aula_map["I-103"], "Mi", 5, "20:00", "20:50"),
            (grupo_map["LAD 4A"], "LAD-405", "Estadística para Negocios", "prof_silva", "Mtro. Luis Ordóñez", aula_map["I-103"], "Ju", 5, "20:00", "20:50"),
            (grupo_map["LAD 4A"], "LAD-402", "Mercadotecnia Digital", "prof_padilla", "Mtra. Paola Rangel", aula_map["I-103"], "Vi", 5, "20:00", "20:50"),
            # Valeria: ISC 9V (Plantel Central, Matutino)
            (grupo_map["ISC 9V"], "ISC-901", "ARQUITECTURA EMPRESARIAL Y CLOUD", "prof_garavito", "Salinas Torres Eduardo", aula_map["C-101"], "Lu", 1, "08:00", "08:50"),
            (grupo_map["ISC 9V"], "ISC-901", "ARQUITECTURA EMPRESARIAL Y CLOUD", "prof_garavito", "Salinas Torres Eduardo", aula_map["C-101"], "Mi", 1, "08:00", "08:50"),
            (grupo_map["ISC 9V"], "ISC-902", "SEGURIDAD INFORMÁTICA", "prof_perez", "Noriega Campos Rafael", aula_map["C-201"], "Ma", 2, "09:00", "09:50"),
            (grupo_map["ISC 9V"], "ISC-902", "SEGURIDAD INFORMÁTICA", "prof_perez", "Noriega Campos Rafael", aula_map["C-201"], "Ju", 2, "09:00", "09:50"),
            (grupo_map["ISC 9V"], "ISC-903", "PROYECTO DE TITULACIÓN", "prof_santos", "Ríos Ortega Carlos Andrés", aula_map["C-101"], "Vi", 3, "10:00", "10:50"),
        ]
        conn.executemany(
            """
            INSERT INTO grupo_horarios (
                grupo_id, clave_materia, materia, docente_usuario, profesor_nombre, aula_id, dia_semana, bloque, hora_inicio, hora_fin
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            bloques_seed,
        )
        conn.executemany(
            "INSERT INTO alumno_grupos (matricula, grupo_id, cuatrimestre, asignado_en, asignado_por) VALUES (?, ?, ?, ?, 'sistema')",
            [
                ("UNI-2023-001", grupo_map["ISC 7A"], 7, ahora),
                ("UNI-2023-002", grupo_map["LCP 9A"], 9, ahora),
                ("UNI-2024-003", grupo_map["LAD 4A"], 4, ahora),
                ("UNI-2022-004", grupo_map["ISC 9V"], 9, ahora),
                ("UNI-2025-005", grupo_map["LAD 4A"], 6, ahora),
            ],
        )

        # Snapshots inmutables en inscripciones_cuatrimestre (fuente única por periodo)
        inscripciones_seed = []
        cfg_hist = {
            "UNI-2023-001": ("INGENIERÍA EN SISTEMAS COMPUTACIONALES", "PLANTEL ALFA", "VESPERTINO", "Plan Cuatrimestral Escolarizada", "ISC", "A", "A-101", 7, grupo_map["ISC 7A"], "ISC 7A", "ACTIVA"),
            "UNI-2023-002": ("Lic. en Contaduría Pública", "PLANTEL HIDALGO", "VESPERTINO", "Plan Cuatrimestral Escolarizada", "LCP", "A", "H-102", 9, grupo_map["LCP 9A"], "LCP 9A", "ACTIVA"),
            "UNI-2024-003": ("Lic. en Administración", "PLANTEL INDEPENDENCIA", "VESPERTINO", "Plan Cuatrimestral Ejecutiva", "LAD", "A", "I-103", 4, grupo_map["LAD 4A"], "LAD 4A", "ACTIVA"),
            "UNI-2022-004": ("INGENIERÍA EN SISTEMAS COMPUTACIONALES", "Plantel Central", "MATUTINO", "Plan Cuatrimestral Escolarizada", "ISC", "V", "C-101", 9, grupo_map["ISC 9V"], "ISC 9V", "CONCLUIDA"),
            "UNI-2025-005": ("Lic. en Administración", "PLANTEL ALFA", "MATUTINO", "Plan Cuatrimestral Escolarizada", "LAD", "A", "A-101", 6, grupo_map["LAD 4A"], "LAD 6A", "ACTIVA"),
        }
        for mat_s, (car_s, pla_s, tur_s, mod_s, pref_s, suf_s, aula_s, max_c_s, gid_s, cgrp_s, est_cur_s) in cfg_hist.items():
            for c_s in range(1, max_c_s + 1):
                es_cur = c_s == max_c_s
                mod_item = mod_s
                inscripciones_seed.append(
                    (
                        mat_s,
                        c_s,
                        car_s,
                        pla_s,
                        tur_s,
                        mod_item,
                        gid_s if es_cur else None,
                        cgrp_s if es_cur else f"{pref_s} {c_s}{suf_s}",
                        aula_s,
                        f"PERIODO-{2023 + (c_s // 3)}-C{c_s}",
                        est_cur_s if es_cur else "CONCLUIDA",
                        ahora,
                        "sistema",
                    )
                )
        conn.executemany(
            """
            INSERT INTO inscripciones_cuatrimestre (
                matricula, cuatrimestre, carrera, plantel, turno, modalidad,
                grupo_id, clave_grupo, aula_principal, ciclo, estado, creado_en, creado_por
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            inscripciones_seed,
        )

    # Generar PDFs oficiales reales y verificables del fixture TITULADO UNI-2022-004 fuera del lock de BD
    if os.getenv("UNIFLOW_SKIP_SEED_PDFS") != "1":
        from comprobantes_pdf import generar_pdf_constancia_estudios, generar_pdf_servicio_social, generar_pdf_titulacion

        generar_pdf_servicio_social("UNI-2022-004", emisor="Coordinación de Servicio Social")
        generar_pdf_titulacion("UNI-2022-004", emisor="Coordinación de Titulación")
        generar_pdf_constancia_estudios("UNI-2022-004", const_val_seed_id, emisor="rectoria")


def reset_db() -> None:
    """Reinicia la base de datos al estado inicial, limpia PDFs previos y regenera los fixtures."""
    env_dir = os.getenv("UNIFLOW_COMPROBANTES_DIR")
    comp_dir = Path(env_dir) if env_dir else (BASE_DIR / "comprobantes_generados")
    if comp_dir.is_dir():
        for pdf_file in comp_dir.glob("*.pdf"):
            pdf_file.unlink(missing_ok=True)
    seed_db(force=True)


def autenticar_usuario(identificador: str, secreto: str) -> dict[str, Any] | None:
    """Autentica alumno (matrícula + NIP) o personal (usuario + contraseña) con rate-limit y crea sesión."""
    init_db()
    seed_db()
    raw_id = (identificador or "").strip()
    if not raw_id or not secreto:
        return None

    mat_norm = normalizar_matricula(raw_id)
    key_rate = mat_norm if mat_norm != raw_id.upper() or re.match(r"^(?:524|\w+-\d+)", raw_id.upper()) else raw_id.lower()
    ahora = datetime.now()
    ahora_str = ahora.strftime("%Y-%m-%d %H:%M:%S")

    with get_connection() as conn:
        intento = conn.execute(
            "SELECT * FROM login_intentos WHERE identificador = ?",
            (key_rate,),
        ).fetchone()
        if intento and intento["bloqueado_hasta"] and intento["bloqueado_hasta"] > ahora_str:
            raise TooManyLoginAttemptsError(
                f"Demasiados intentos fallidos para '{raw_id}'. Cuenta bloqueada temporalmente hasta {intento['bloqueado_hasta']}."
            )

        user = conn.execute(
            """
            SELECT * FROM usuarios
            WHERE activo = 1 AND (LOWER(username) = LOWER(?) OR UPPER(username) = UPPER(?))
            """,
            (raw_id, mat_norm),
        ).fetchone()
        if not user or not verify_secret(secreto, user["password_hash"]):
            prev = int(intento["intentos"]) if (intento and (not intento["bloqueado_hasta"] or intento["bloqueado_hasta"] <= ahora_str)) else 0
            nuevo = prev + 1
            bloq = (ahora + timedelta(minutes=LOGIN_LOCKOUT_MINUTES)).strftime("%Y-%m-%d %H:%M:%S") if nuevo >= LOGIN_MAX_ATTEMPTS else None
            conn.execute(
                """
                INSERT INTO login_intentos (identificador, intentos, ultimo_fallo, bloqueado_hasta)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(identificador) DO UPDATE SET
                    intentos = excluded.intentos,
                    ultimo_fallo = excluded.ultimo_fallo,
                    bloqueado_hasta = excluded.bloqueado_hasta
                """,
                (key_rate, nuevo, ahora_str, bloq),
            )
            conn.commit()
            if bloq:
                raise TooManyLoginAttemptsError(
                    f"Se alcanzó el límite de {LOGIN_MAX_ATTEMPTS} intentos fallidos. Espera {LOGIN_LOCKOUT_MINUTES} minutos."
                )
            return None

        conn.execute("DELETE FROM login_intentos WHERE identificador = ?", (key_rate,))
        sesion_id = f"SES-{secrets.token_hex(6).upper()}"
        expira = ahora + timedelta(hours=SESSION_TTL_HOURS)
        if sesion_sin_estado_activa():
            # Multi-instancia (Vercel): token firmado, sin fila en `sesiones`.
            token = crear_token_sesion_sin_estado(
                username=user["username"],
                rol=user["rol"],
                matricula=user["matricula"],
                sesion_id=sesion_id,
                exp=expira.timestamp(),
            )
        else:
            token = secrets.token_urlsafe(32)
            conn.execute(
                """
                INSERT INTO sesiones (token, sesion_id, usuario_id, username, rol, matricula, nombre, creado_en, expira_en)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    token,
                    sesion_id,
                    user["id"],
                    user["username"],
                    user["rol"],
                    user["matricula"],
                    user["nombre"],
                    ahora_str,
                    expira.strftime("%Y-%m-%d %H:%M:%S"),
                ),
            )
    return {
        "token": token,
        "sesion_id": sesion_id,
        "expira_en": expira.strftime("%Y-%m-%d %H:%M:%S"),
        "usuario": {
            "username": user["username"],
            "rol": user["rol"],
            "matricula": user["matricula"],
            "nombre": user["nombre"],
            "es_personal": user["rol"] in STAFF_ROLES,
        },
    }


def obtener_sesion_por_token(token: str) -> dict[str, Any] | None:
    """Valida un token Bearer: por firma HMAC (stateless) o contra `sesiones`."""
    if sesion_sin_estado_activa():
        return _validar_token_sesion_sin_estado(token)
    if not token:
        return None
    init_db()
    seed_db()
    ahora_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT s.token, s.sesion_id, s.usuario_id, s.username, s.rol, s.matricula, s.nombre, s.expira_en
            FROM sesiones s
            JOIN usuarios u ON u.id = s.usuario_id
            WHERE s.token = ? AND u.activo = 1
            """,
            (token,),
        ).fetchone()
        if not row:
            return None
        if row["expira_en"] < ahora_str:
            conn.execute("DELETE FROM sesiones WHERE token = ?", (token,))
            return None
        sesion_id = row["sesion_id"]
        if not sesion_id:
            sesion_id = f"SES-{secrets.token_hex(6).upper()}"
            conn.execute("UPDATE sesiones SET sesion_id = ? WHERE token = ?", (sesion_id, token))
        return {
            "sesion_id": sesion_id,
            "username": row["username"],
            "rol": row["rol"],
            "matricula": row["matricula"],
            "nombre": row["nombre"],
            "es_personal": row["rol"] in STAFF_ROLES,
            "expira_en": row["expira_en"],
        }


def cerrar_sesion_por_token(token: str) -> None:
    """Elimina la sesión activa asociada al token.

    En modo sin estado no hay revocación posible: el cliente debe borrar el token.
    """
    if sesion_sin_estado_activa():
        return
    if not token:
        return
    init_db()
    with get_connection() as conn:
        conn.execute("DELETE FROM sesiones WHERE token = ?", (token,))


def registrar_bitacora(
    matricula: str,
    agente: str,
    herramienta_usada: str,
    detalle: str,
    actor_usuario: str = "sistema",
    actor_rol: str = "sistema",
    folio_documento: str | None = None,
) -> None:
    """Guarda un evento trazable incluyendo actor, IP, sesión y folio si existe."""
    mat = normalizar_matricula(matricula)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ctx = _BITACORA_CTX.get() or {}
    ip_origen = ctx.get("ip_origen")
    sesion_id = ctx.get("sesion_id")
    folio_val = folio_documento
    if not folio_val and detalle:
        m_fol = re.search(r"\b(?:CONST|BOL|SS|TIT|EXT-PAY|EXT|CRED|CEP-[A-Z0-9]+)-[A-Z0-9-]{4,40}\b", detalle)
        if m_fol:
            folio_val = m_fol.group(0)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO bitacora_agentes (
                timestamp, matricula, agente, herramienta_usada, detalle, actor_usuario, actor_rol,
                ip_origen, sesion_id, folio_documento
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ahora,
                mat,
                agente,
                herramienta_usada,
                detalle[:500],
                actor_usuario[:60],
                actor_rol[:40],
                ip_origen[:64] if ip_origen else None,
                sesion_id[:40] if sesion_id else None,
                folio_val[:64] if folio_val else None,
            ),
        )


def obtener_lista_alumnos() -> list[dict[str, Any]]:
    """Lista resumida de alumnos registrados."""
    init_db()
    seed_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT matricula, nombre, carrera, modalidad, cuatrimestre_actual, plantel FROM alumnos ORDER BY matricula"
        ).fetchall()
        return [dict(r) for r in rows]


def obtener_resumen_alumno(matricula: str) -> dict[str, Any] | None:
    """Obtiene el expediente integral de un alumno midiendo la latencia en ms."""
    t0 = time.perf_counter()
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        alumno = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not alumno:
            return None

        boletas_raw = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM boletas_kardex WHERE matricula = ? ORDER BY cuatrimestre DESC, id ASC",
                (mat,),
            ).fetchall()
        ]
        boletas = enriquecer_boletas_con_extraordinarios(conn, mat, boletas_raw)
        adeudo_info = _calcular_adeudo_neto_conn(conn, mat)
        pagos = adeudo_info["pagos"]
        servicio = conn.execute(
            "SELECT * FROM servicio_social WHERE matricula = ?", (mat,)
        ).fetchone()
        convenio_ss = conn.execute(
            "SELECT * FROM convenios_servicio_social WHERE matricula = ? AND activo = 1 ORDER BY id DESC LIMIT 1",
            (mat,),
        ).fetchone()
        actas_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT cuatrimestre, estado, cerrada_por, cerrada_en FROM actas_cuatrimestres WHERE matricula = ? ORDER BY cuatrimestre ASC",
                (mat,),
            ).fetchall()
        ]
        reportes_ss = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.*,
                       c.nombre_archivo AS evidencia_nombre,
                       CASE WHEN c.nombre_archivo IS NOT NULL THEN '/capturas/' || c.nombre_archivo ELSE NULL END AS evidencia_url
                FROM servicio_social_reportes r
                LEFT JOIN capturas_referencia c ON c.id = r.evidencia_captura_id
                WHERE r.matricula = ?
                ORDER BY r.id DESC LIMIT 20
                """,
                (mat,),
            ).fetchall()
        ]
        titulacion = conn.execute(
            "SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)
        ).fetchone()
        constancias = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM constancias_solicitudes WHERE matricula = ? ORDER BY id DESC",
                (mat,),
            ).fetchall()
        ]
        documentos = [
            dict(r)
            for r in conn.execute(
                "SELECT folio, tipo, subtipo, fecha_emision, emisor, estado FROM documentos_emitidos WHERE matricula = ? ORDER BY id DESC LIMIT 30",
                (mat,),
            ).fetchall()
        ]
        becas = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM becas_solicitudes WHERE matricula = ? ORDER BY id DESC",
                (mat,),
            ).fetchall()
        ]
        bajas = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM bajas_solicitudes WHERE matricula = ? ORDER BY id DESC",
                (mat,),
            ).fetchall()
        ]
        reingresos = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM reingresos_solicitudes WHERE matricula = ? ORDER BY id DESC",
                (mat,),
            ).fetchall()
        ]
        extraordinarios = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM examenes_extraordinarios WHERE matricula = ? ORDER BY id DESC",
                (mat,),
            ).fetchall()
        ]
        expediente_docs = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.*,
                       c.nombre_archivo AS archivo_nombre,
                       CASE WHEN c.nombre_archivo IS NOT NULL THEN '/capturas/' || c.nombre_archivo ELSE NULL END AS archivo_url
                FROM expediente_documentos d
                LEFT JOIN capturas_referencia c ON c.id = d.captura_id
                WHERE d.matricula = ?
                ORDER BY d.id ASC
                """,
                (mat,),
            ).fetchall()
        ]
        credenciales = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM credenciales_escolares WHERE matricula = ? ORDER BY id DESC",
                (mat,),
            ).fetchall()
        ]
        notificaciones = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM notificaciones WHERE matricula = ? ORDER BY id DESC LIMIT 25",
                (mat,),
            ).fetchall()
        ]
        bitacora = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, timestamp, matricula, agente, herramienta_usada, detalle, actor_usuario, actor_rol,
                       ip_origen, sesion_id, folio_documento
                FROM bitacora_agentes
                WHERE matricula = ?
                  AND herramienta_usada NOT IN ('decision_enrutamiento', 'consultar_adeudos_por_carrera_plantel', 'consultar_documentos_pendientes_revision', 'consultar_tramites_pendientes_ventanilla')
                  AND NOT (herramienta_usada = 'security_guard' AND actor_rol != 'alumno')
                  AND detalle NOT LIKE 'Args=%'
                ORDER BY id DESC LIMIT 20
                """,
                (mat,),
            ).fetchall()
        ]
        capturas = [
            {**dict(r), "url": f"/capturas/{r['nombre_archivo']}"}
            for r in conn.execute(
                "SELECT * FROM capturas_referencia WHERE matricula = ? ORDER BY id DESC",
                (mat,),
            ).fetchall()
        ]
        claves_extra_activas = {
            f"{int(ex['cuatrimestre'])}|{str(ex['clave_materia']).upper()}"
            for ex in extraordinarios
            if ex["estado"] in {"SOLICITADO_PENDIENTE_PAGO", "PROGRAMADO", "ACREDITADO"}
        }
        materias_elegibles_extra = [
            b
            for b in boletas
            if b.get("estado_ordinario") == "REPROBADA"
            and f"{int(b['cuatrimestre'])}|{str(b['clave_materia']).upper()}" not in claves_extra_activas
        ]
        horario_dyn = obtener_horario_dinamico(mat, conn)
        inscripciones = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM inscripciones_cuatrimestre WHERE matricula = ? ORDER BY cuatrimestre ASC",
                (mat,),
            ).fetchall()
        ]
        inscripcion_actual = next(
            (ins for ins in reversed(inscripciones) if int(ins["cuatrimestre"]) == int(alumno["cuatrimestre_actual"])),
            inscripciones[-1] if inscripciones else None,
        )

    latencia_ms = round((time.perf_counter() - t0) * 1000, 2)
    pagos_pendientes = [p for p in pagos if p["estado"] not in ESTADOS_PAGO_SALDADO]
    pagos_conciliados_cnt = sum(1 for p in pagos if p["estado"] == "PAGADO_CONCILIADO")
    cubiertos_beca_cnt = sum(1 for p in pagos if p["estado"] == "CUBIERTO_POR_BECA")
    docs_faltantes = [d for d in expediente_docs if d["estado"] != "APROBADO"]
    return {
        "alumno": dict(alumno),
        "horario": horario_dyn,
        "inscripciones": inscripciones,
        "inscripcion_actual": inscripcion_actual,
        "boletas": boletas,
        "actas_cuatrimestres": actas_rows,
        "pagos": pagos,
        "adeudo_neto": adeudo_info,
        "resumen_pagos": {
            "total_cuatrimestres": len(pagos),
            "conciliados": pagos_conciliados_cnt,
            "cubiertos_por_beca": cubiertos_beca_cnt,
            "saldados": pagos_conciliados_cnt + cubiertos_beca_cnt,
            "pendientes": len(pagos_pendientes),
            "adeudo_total": adeudo_info["adeudo_colegiaturas_neto"],
            "adeudo_colegiaturas_neto": adeudo_info["adeudo_colegiaturas_neto"],
            "adeudo_extraordinarios_neto": adeudo_info["adeudo_extraordinarios_neto"],
            "adeudo_total_neto": adeudo_info["adeudo_total_neto"],
            "comprobantes_fisicos_requeridos": 0,
        },
        "servicio_social": dict(servicio) if servicio else None,
        "convenio_servicio_social": dict(convenio_ss) if convenio_ss else None,
        "servicio_social_reportes": reportes_ss,
        "titulacion": dict(titulacion) if titulacion else None,
        "constancias": constancias,
        "documentos_emitidos": documentos,
        "becas": becas,
        "bajas": bajas,
        "reingresos": reingresos,
        "extraordinarios": extraordinarios,
        "materias_elegibles_extraordinario": materias_elegibles_extra,
        "expediente_documentos": expediente_docs,
        "documentos_faltantes_count": len(docs_faltantes),
        "credenciales": credenciales,
        "notificaciones": notificaciones,
        "bitacora": bitacora,
        "capturas": capturas,
        "db_latency_ms": latencia_ms,
    }


def _clasificar_evento_coordinacion(row: dict[str, Any], ultimo_pago_cuatri: dict[str, int]) -> dict[str, Any]:
    """Asigna el área receptora de Coordinación y la URL al comprobante PDF correspondiente."""
    mat = row["matricula"]
    herr = (row.get("herramienta_usada") or "").lower()
    ag = (row.get("agente") or "").lower()
    det = row.get("detalle") or ""
    det_lower = det.lower()

    if "titul" in herr or "titul" in ag:
        area_key, depto = "titulacion", "Coordinación de Titulación"
        pdf_url = f"/api/comprobantes/titulacion/{mat}"
    elif "servicio" in herr or "servicio social" in ag:
        area_key, depto = "servicio", "Departamento de Servicio Social"
        pdf_url = f"/api/comprobantes/servicio-social/{mat}"
    elif "constancia" in herr or "constancia" in det_lower:
        area_key, depto = "constancias", "Control Escolar y Constancias"
        pdf_url = f"/api/comprobantes/constancia/{mat}"
    elif (
        "pago" in herr
        or "spei" in herr
        or "conciliacion" in herr
        or "finanzas" in ag
        or "spei" in ag
        or "pagos" in ag
    ):
        area_key, depto = "finanzas", "Caja y Finanzas (SPEI)"
        if herr == "procesar_pago_spei_en_linea":
            m_cuatri = re.search(r"(?:'cuatrimestre'|cuatrimestre)\D*(\d{1,2})", det, flags=re.IGNORECASE)
            cuatri = int(m_cuatri.group(1)) if m_cuatri else ultimo_pago_cuatri.get(mat, 1)
            pdf_url = f"/api/comprobantes/pago/{mat}/{cuatri}"
        else:
            pdf_url = f"/api/comprobantes/pago/{mat}/0"
    else:
        area_key, depto = "control", "Control Escolar y Boletas"
        pdf_url = f"/api/comprobantes/boleta/{mat}"

    if det.startswith("Args="):
        resumen_herr = {
            "verificar_pagos_sin_comprobante_fisico": "Auditoría automática de pagos SPEI y estado de cuenta (0 comprobantes físicos).",
            "procesar_pago_spei_en_linea": "Pago de cuatrimestre procesado y conciliado en línea vía SPEI (simulado).",
            "gestionar_servicio_social_digital": "Consulta / gestión de Servicio Social digital.",
            "ejecutar_titulacion_sin_pago_extra": "Validación automática de requisitos de Titulación Directa ($0 cobro extra).",
            "consultar_boleta_y_kardex": "Consulta digital de boleta de calificaciones y kárdex.",
            "consultar_expediente_alumno": "Revisión integral de expediente escolar por asistente IA.",
        }
        det = resumen_herr.get(herr, "Consulta digital atendida automáticamente en plataforma.")

    return {
        "id": row["id"],
        "timestamp": row["timestamp"],
        "matricula": mat,
        "nombre_alumno": row.get("nombre_alumno") or mat,
        "area_key": area_key,
        "departamento": depto,
        "agente": row["agente"],
        "herramienta_usada": row["herramienta_usada"],
        "actor_usuario": row.get("actor_usuario", "sistema"),
        "actor_rol": row.get("actor_rol", "sistema"),
        "detalle": det,
        "pdf_url": pdf_url,
    }


def obtener_panel_coordinacion(matricula_foco: str = "UNI-2023-001") -> dict[str, Any]:
    """Obtiene el monitor administrativo en tiempo real para Coordinación y Servicios Escolares."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula_foco)
    resumen_activo = obtener_resumen_alumno(mat)
    if not resumen_activo:
        mat = "UNI-2023-001"
        resumen_activo = obtener_resumen_alumno(mat)

    todos_alumnos: list[dict[str, Any]] = []
    ultimo_pago_cuatri: dict[str, int] = {}

    for al in obtener_lista_alumnos():
        m = al["matricula"]
        res = obtener_resumen_alumno(m)
        if not res:
            continue
        pagados = [p for p in res["pagos"] if p["estado"] in ESTADOS_PAGO_SALDADO]
        if pagados:
            ultimo_pago_cuatri[m] = max(int(p["cuatrimestre"]) for p in pagados)
        ss = res.get("servicio_social") or {}
        tit = res.get("titulacion") or {}
        todos_alumnos.append(
            {
                "matricula": m,
                "nombre": al["nombre"],
                "carrera": al["carrera"],
                "cuatrimestre_actual": al["cuatrimestre_actual"],
                "pagos_conciliados": res["resumen_pagos"]["conciliados"],
                "pagos_saldados": res["resumen_pagos"]["saldados"],
                "pagos_totales": res["resumen_pagos"]["total_cuatrimestres"],
                "adeudo_total": res["resumen_pagos"]["adeudo_total"],
                "adeudo_total_neto": res["resumen_pagos"]["adeudo_total_neto"],
                "horas_servicio": ss.get("horas_acumuladas", 0),
                "horas_pendientes_ss": ss.get("horas_pendientes_validacion", 0),
                "horas_requeridas": ss.get("horas_requeridas", 480),
                "servicio_estado": ss.get("estado", "SIN_REGISTRO"),
                "servicio_folio": ss.get("folio_liberacion"),
                "titulacion_estado": tit.get("estado", "PENDIENTE_REQUISITOS"),
                "titulacion_folio": tit.get("folio_acta_digital"),
                "constancias_count": len(res.get("constancias") or []),
                "documentos_faltantes": res.get("documentos_faltantes_count", 0),
                "estado_academico": res["alumno"].get("estado_academico", "ACTIVO"),
            }
        )

    with get_connection() as conn:
        eventos_raw = [
            dict(r)
            for r in conn.execute(
                """
                SELECT b.id, b.timestamp, b.matricula, b.agente, b.herramienta_usada, b.detalle,
                       b.actor_usuario, b.actor_rol, a.nombre AS nombre_alumno
                FROM bitacora_agentes b
                LEFT JOIN alumnos a ON a.matricula = b.matricula
                WHERE b.herramienta_usada != 'decision_enrutamiento'
                ORDER BY b.id DESC
                LIMIT 20
                """
            ).fetchall()
        ]

    bandeja = [_clasificar_evento_coordinacion(ev, ultimo_pago_cuatri) for ev in eventos_raw]
    pagos_activos = resumen_activo["pagos"]
    pagados_activos = [p for p in pagos_activos if p["estado"] in ESTADOS_PAGO_SALDADO]
    ultimo_pagado = pagados_activos[-1] if pagados_activos else (pagos_activos[0] if pagos_activos else None)
    tiene_pendientes = resumen_activo["resumen_pagos"]["pendientes"] > 0

    return {
        "hora_servidor": datetime.now().strftime("%H:%M:%S"),
        "matricula_foco": mat,
        "alumno_activo": {
            "alumno": resumen_activo["alumno"],
            "servicio_social": resumen_activo["servicio_social"],
            "servicio_social_reportes": resumen_activo["servicio_social_reportes"],
            "resumen_pagos": resumen_activo["resumen_pagos"],
            "ultimo_pago_conciliado": ultimo_pagado,
            "ultimo_pago_pdf_url": (
                f"/api/comprobantes/pago/{mat}/0"
                if tiene_pendientes
                else (
                    f"/api/comprobantes/pago/{mat}/{ultimo_pagado['cuatrimestre']}"
                    if ultimo_pagado
                    else f"/api/comprobantes/pago/{mat}/0"
                )
            ),
            "titulacion": resumen_activo["titulacion"],
            "constancias": resumen_activo["constancias"],
            "documentos_emitidos": resumen_activo["documentos_emitidos"],
            "expediente_documentos": resumen_activo["expediente_documentos"],
            "documentos_faltantes_count": resumen_activo["documentos_faltantes_count"],
            "becas": resumen_activo["becas"],
            "bajas": resumen_activo["bajas"],
            "extraordinarios": resumen_activo["extraordinarios"],
            "credenciales": resumen_activo["credenciales"],
            "pdfs": {
                "servicio_social": f"/api/comprobantes/servicio-social/{mat}",
                "titulacion": f"/api/comprobantes/titulacion/{mat}",
                "constancia": f"/api/comprobantes/constancia/{mat}",
                "boleta": f"/api/comprobantes/boleta/{mat}",
            },
        },
        "todos_alumnos": todos_alumnos,
        "bandeja_tiempo_real": bandeja,
    }


def obtener_estado_bd(tabla: str = "alumnos", sql_query: str | None = None) -> dict[str, Any]:
    """Inspecciona el archivo SQLite real, sus tablas, registros y permite consultas SELECT seguras."""
    init_db()
    seed_db()
    db_path = get_db_path().resolve()
    size_kb = round(db_path.stat().st_size / 1024, 2) if db_path.exists() else 0.0

    with get_connection() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        table_names = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('sesiones', 'usuarios', 'login_intentos') ORDER BY name"
            ).fetchall()
        ]
        if tabla and tabla not in table_names:
            raise ValueError(f"Tabla '{tabla}' no disponible para consulta en el explorador académico.")
        tablas_info = []
        for tname in table_names:
            cnt = conn.execute(f'SELECT COUNT(*) FROM "{tname}"').fetchone()[0]
            tablas_info.append({"nombre": tname, "registros": cnt})

        tabla_activa = tabla if tabla in table_names else ("alumnos" if "alumnos" in table_names else (table_names[0] if table_names else ""))
        columnas: list[str] = []
        filas: list[dict[str, Any]] = []
        if tabla_activa:
            columnas = [r[1] for r in conn.execute(f'PRAGMA table_info("{tabla_activa}")').fetchall()]
            rows = conn.execute(f'SELECT * FROM "{tabla_activa}" LIMIT 100').fetchall()
            filas = [dict(r) for r in rows]

        sql_resultado = None
        if sql_query is not None and sql_query.strip():
            q_clean = sql_query.strip().rstrip(";").strip()
            forbidden = re.search(
                r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|ATTACH|DETACH|PRAGMA|REPLACE|CREATE|VACUUM|sesiones|usuarios|login_intentos|password_hash)\b",
                q_clean,
                flags=re.IGNORECASE,
            )
            if (
                not re.match(r"^(SELECT|WITH)\s", q_clean, flags=re.IGNORECASE)
                or ";" in q_clean
                or "--" in q_clean
                or "/*" in q_clean
                or forbidden
            ):
                sql_resultado = {
                    "ok": False,
                    "error": "Solo se permiten consultas SELECT de lectura sobre tablas académicas.",
                }
            else:
                ro_conn = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, timeout=5.0)
                try:
                    ro_conn.execute("PRAGMA query_only = ON;")
                    cur = ro_conn.execute(q_clean)
                    q_rows = cur.fetchmany(100)
                    q_cols = [desc[0] for desc in (cur.description or [])]
                    sql_resultado = {
                        "ok": True,
                        "columnas": q_cols,
                        "filas": [dict(zip(q_cols, r)) for r in q_rows],
                        "total": len(q_rows),
                    }
                except Exception as exc:
                    sql_resultado = {"ok": False, "error": str(exc)}
                finally:
                    ro_conn.close()

    return {
        "motor": "SQLite 3 (Archivo Persistente en Disco)",
        "archivo_bd": str(db_path),
        "tamano_kb": size_kb,
        "journal_mode": journal_mode,
        "tablas": tablas_info,
        "tabla_activa": tabla_activa,
        "columnas": columnas,
        "filas": filas,
        "sql_resultado": sql_resultado,
    }


def actualizar_estado_pago_db(
    matricula: str,
    cuatrimestre: int,
    nuevo_estado: str,
    actor_usuario: str = "admin",
    actor_rol: str = "admin",
) -> dict[str, Any]:
    """Registra pago en ventanilla/caja con folio propio (sin inventar CEP SPEI; libro mayor inmutable)."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    estado_norm = (nuevo_estado or "").strip().upper()
    if estado_norm not in {"PENDIENTE", "PAGADO_CONCILIADO"}:
        raise ValueError("El nuevo estado debe ser 'PENDIENTE' o 'PAGADO_CONCILIADO'.")

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        pago = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, cuatrimestre),
        ).fetchone()
        if not pago:
            raise ValueError(f"No existe el cuatrimestre {cuatrimestre} para la matrícula {mat}.")

        al_est = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if al_est and (al_est["estado_academico"] or "ACTIVO") == "BAJA_DEFINITIVA":
            raise ConflictError("No se pueden registrar pagos en caja para un alumno en BAJA_DEFINITIVA.")

        if estado_norm == "PENDIENTE":
            if pago["estado"] in ESTADOS_PAGO_SALDADO:
                raise ConflictError(
                    "Un pago conciliado o cubierto por beca es inmutable en el libro mayor y no puede revertirse a PENDIENTE."
                )
            return {"ok": True, "matricula": mat, "cuatrimestre": cuatrimestre, "estado": "PENDIENTE", "pagos_ok": False}

        if pago["estado"] == "CUBIERTO_POR_BECA":
            raise ConflictError(f"El cuatrimestre {cuatrimestre} ya se encuentra cubierto al 100% por beca y no requiere cobro.")
        if pago["estado"] == "PAGADO_CONCILIADO":
            raise ConflictError(f"El cuatrimestre {cuatrimestre} ya se encuentra PAGADO_CONCILIADO.")

        adeudo_info = _calcular_adeudo_neto_conn(conn, mat)
        det = next((p for p in adeudo_info["pagos"] if int(p["cuatrimestre"]) == int(cuatrimestre)), None)
        monto_neto = float(det["monto_neto"]) if det else float(pago["monto"])
        folio_caja = f"CAJA-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            UPDATE pagos_cuatrimestres
            SET estado = 'PAGADO_CONCILIADO', metodo_pago = 'VENTANILLA', folio_caja = ?, clave_rastreo_cep = NULL,
                fecha_pago = ?, beca_descuento_mxn = ?, recargo_mxn = ?, monto_pagado_mxn = ?, requiere_comprobante_fisico = 0
            WHERE matricula = ? AND cuatrimestre = ? AND estado = 'PENDIENTE'
            """,
            (
                folio_caja,
                ahora,
                float(det["beca_descuento_mxn"]) if det else 0.0,
                float(det["recargo_mxn"]) if det else 0.0,
                monto_neto,
                mat,
                cuatrimestre,
            ),
        )
        conn.execute(
            """
            INSERT INTO ledger_financiero (
                matricula, cuatrimestre, tipo_evento, monto_mxn, referencia, detalle, actor_usuario, creado_en
            ) VALUES (?, ?, 'PAGO_VENTANILLA', ?, ?, ?, ?, ?)
            """,
            (
                mat,
                int(cuatrimestre),
                monto_neto,
                folio_caja,
                f"Pago en ventanilla/caja sin CEP SPEI ({cuatrimestre}° cuatrimestre).",
                actor_usuario,
                ahora,
            ),
        )

        prereq = evaluar_requisitos_titulacion(conn, mat)

    registrar_bitacora(
        mat,
        f"Personal Finanzas/Caja ({actor_usuario})",
        "actualizar_estado_pago_db",
        f"Cuatrimestre {cuatrimestre} pagado en ventanilla/caja con folio {folio_caja} por ${monto_neto:,.2f} MXN.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
        folio_documento=folio_caja,
    )
    return {
        "ok": True,
        "matricula": mat,
        "cuatrimestre": cuatrimestre,
        "estado": estado_norm,
        "metodo_pago": "VENTANILLA",
        "folio_caja": folio_caja,
        "clave_rastreo_cep": None,
        "monto_pagado_mxn": monto_neto,
        "pagos_ok": bool(prereq.get("pagos_ok", False)),
    }


def crear_alumno_db(
    matricula: str,
    nombre: str,
    carrera: str,
    cuatrimestre_actual: int = 1,
    plantel: str = "Plantel Central",
    nip: str = "1234",
    actor_usuario: str = "admin",
    actor_rol: str = "admin",
    turno: str = "MATUTINO",
    generar_nip: bool = False,
) -> dict[str, Any]:
    """Inserta un nuevo alumno con inscripción real del periodo en curso (sin historial previo fabricado)."""
    init_db()
    seed_db()
    mat = (matricula or "").strip().upper()
    if not re.match(r"^[A-Z0-9][A-Z0-9_-]{2,29}$", mat):
        raise ValueError("La matrícula debe tener entre 3 y 30 caracteres alfanuméricos, '-' o '_'.")
    nom = limpiar_y_validar_texto(nombre, "nombre", min_len=3, max_len=120)
    car = limpiar_y_validar_texto(carrera, "carrera", min_len=3, max_len=120)
    pla = limpiar_y_validar_texto(plantel or "Plantel Central", "plantel", min_len=2, max_len=80)
    turno_clean = (turno or "MATUTINO").strip().upper()
    if turno_clean not in {"MATUTINO", "VESPERTINO"}:
        raise ValueError("El turno debe ser 'MATUTINO' o 'VESPERTINO'.")
    if not (1 <= int(cuatrimestre_actual) <= 12):
        raise ValueError("El cuatrimestre actual debe estar entre 1 y 12.")
    nip_clean = (nip or "").strip()
    if generar_nip or nip_clean.upper() == "AUTO":
        nip_clean = f"{secrets.randbelow(9000) + 1000}"
    elif not nip_clean:
        nip_clean = "1234"
    if not re.fullmatch(r"[A-Za-z0-9]{4,16}", nip_clean):
        raise ValueError("El NIP del alumno debe tener entre 4 y 16 caracteres alfanuméricos.")

    mat_norm = normalizar_matricula(mat)
    cuatri = int(cuatrimestre_actual)
    plan_cuatris = max(9, cuatri)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    creditos_totales = creditos_totales_plan(car, plan_cuatris)
    modalidad_clean = "Plan Cuatrimestral Escolarizada"
    materias_plan = generar_materias_cuatrimestre_plan(car, cuatri)

    with get_connection() as conn:
        existe = conn.execute(
            "SELECT 1 FROM alumnos WHERE matricula = ? OR matricula = ?",
            (mat, mat_norm),
        ).fetchone()
        if existe:
            raise DuplicateMatriculaError(f"La matrícula {mat} ya existe en la base de datos.")

        try:
            conn.execute(
                """
                INSERT INTO alumnos (
                    matricula, nombre, carrera, modalidad, cuatrimestre_actual, cuatrimestres_plan,
                    promedio_general, creditos_aprobados, creditos_totales, plantel, turno
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (mat, nom, car, modalidad_clean, cuatri, plan_cuatris, 0.0, 0, creditos_totales, pla, turno_clean),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateMatriculaError(f"La matrícula {mat} ya existe en la base de datos.") from exc

        # Inscribir materias del plan del cuatrimestre actual en CURSANDO (0.0)
        for clave_m, nom_m, cred_m, prof_m in materias_plan:
            conn.execute(
                """
                INSERT INTO boletas_kardex (
                    matricula, cuatrimestre, clave_materia, materia, calificacion, creditos, estado, profesor, acta_cerrada
                ) VALUES (?, ?, ?, ?, 0.0, ?, 'CURSANDO', ?, 0)
                """,
                (mat, cuatri, clave_m, nom_m, int(cred_m), prof_m),
            )

        # No se fabrican calificaciones ni pagos conciliados históricos: solo el cargo pendiente del periodo actual.
        seed_num = int(hashlib.sha256(mat.encode("utf-8")).hexdigest()[:6], 16) % 900 + 100
        conn.execute(
            """
            INSERT INTO pagos_cuatrimestres (
                matricula, cuatrimestre, concepto, monto, fecha_vencimiento, recargo_pct,
                clabe_dinamica_spei, clave_rastreo_cep, estado, fecha_pago, requiere_comprobante_fisico
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mat,
                cuatri,
                f"Colegiatura e Inscripción {cuatri}° Cuatrimestre",
                3400.0,
                "2026-12-15",
                10.0,
                generar_clabe_valida(seed_num, cuatri),
                None,
                "PENDIENTE",
                None,
                0,
            ),
        )

        docs_nuevos = [
            (mat, tipo_doc, etiq, None, "PENDIENTE", None, "", ahora)
            for tipo_doc, etiq in EXPEDIENTE_DOC_CATALOGO
        ]
        conn.executemany(
            """
            INSERT INTO expediente_documentos (
                matricula, tipo_documento, etiqueta, captura_id, estado, revisor, observaciones, actualizado_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            docs_nuevos,
        )
        crear_notificacion(conn, mat, "DOCUMENTAL", "Expediente creado", "Sube los 5 documentos obligatorios en la pestaña Constancia / Expediente.")

        conn.execute(
            """
            INSERT INTO servicio_social (
                matricula, dependencia_empresa, proyecto, horas_requeridas,
                horas_acumuladas, horas_pendientes_validacion, estado, folio_liberacion
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mat, "Por asignar / Empresa Local", "Estancia Profesional Digital", 480, 0, 0, "EN_PROCESO", None),
        )

        conn.execute(
            """
            INSERT INTO tramites_titulacion (
                matricula, modalidad_titulacion, requisitos_egreso_ok, requisitos_creditos_ok,
                requisitos_pagos_conciliados_ok, requisitos_servicio_ok,
                costo_titulacion, estado, folio_acta_digital, fecha_actualizacion
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mat,
                "Titulación Directa por Promedio y Créditos",
                0,
                0,
                0,
                0,
                0.0,
                "PENDIENTE_REQUISITOS",
                None,
                ahora,
            ),
        )

        conn.execute(
            """
            INSERT OR IGNORE INTO actas_cuatrimestres (matricula, cuatrimestre, estado)
            VALUES (?, ?, 'ABIERTA')
            """,
            (mat, cuatri),
        )

        conn.execute(
            """
            INSERT OR IGNORE INTO usuarios (username, password_hash, rol, matricula, nombre, activo)
            VALUES (?, ?, 'alumno', ?, ?, 1)
            """,
            (mat, hash_secret(nip_clean), mat, nom),
        )
        grupo_info = asignar_o_crear_grupo_automatico(
            conn,
            matricula=mat,
            carrera=car,
            cuatrimestre=cuatri,
            plantel=pla,
            turno=turno_clean,
            actor_usuario=actor_usuario,
        )

    registrar_bitacora(
        mat,
        f"Personal Control Escolar ({actor_usuario})",
        "crear_alumno_db",
        f"Alumno {nom} ({mat}) registrado en grupo {grupo_info['clave_grupo']} ({turno_clean}, {pla}) con {len(materias_plan)} materias inscritas.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return {
        "ok": True,
        "matricula": mat,
        "nombre": nom,
        "cuatrimestre_actual": cuatri,
        "turno": turno_clean,
        "materias_inscritas": len(materias_plan),
        "creditos_aprobados": 0,
        "nip_inicial": nip_clean,
        "grupo_asignado": grupo_info["clave_grupo"],
        "mensaje": f"Alumno {nom} dado de alta con matrícula {mat} y NIP inicial '{nip_clean}'. Entrega este NIP al alumno.",
    }


_PLANES_ESTUDIO: dict[str, dict[int, list[tuple[str, str, int, str]]]] = {
    "ISC": {
        1: [
            ("ISC-101", "LÓGICA DE PROGRAMACIÓN", 8, "Aguilar Medina Luis Alberto"),
            ("ISC-102", "MATEMÁTICAS DISCRETAS", 8, "Mtro. Óscar Núñez"),
            ("ISC-103", "FUNDAMENTOS DE COMPUTACIÓN", 8, "Ing. Andrés Solís"),
            ("ISC-104", "COMUNICACIÓN ORAL Y ESCRITA", 8, "Mtra. Daniela Rosales"),
        ],
        2: [
            ("ISC-201", "PROGRAMACIÓN ORIENTADA A OBJETOS", 8, "Aguilar Medina Luis Alberto"),
            ("ISC-202", "ÁLGEBRA LINEAL", 8, "Mtro. Óscar Núñez"),
            ("ISC-203", "FUNDAMENTOS DE TELECOMUNICACIONES", 8, "Ing. Andrés Solís"),
            ("ISC-204", "CONTABILIDAD Y COSTOS", 8, "Mtra. Carolina Herrera"),
        ],
        3: [
            ("ISC-301", "ESTRUCTURAS DE DATOS", 8, "Aguilar Medina Luis Alberto"),
            ("ISC-302", "SISTEMAS OPERATIVOS", 8, "Ing. Andrés Solís"),
            ("ISC-303", "CÁLCULO INTEGRAL", 8, "Mtro. Óscar Núñez"),
            ("ISC-304", "PROBABILIDAD Y ESTADÍSTICA", 8, "Mtro. Luis Ordóñez"),
        ],
        4: [
            ("ISC-401", "ECUACIONES DIFERENCIALES", 8, "Mtro. Óscar Núñez"),
            ("ISC-402", "PROGRAMACIÓN AVANZADA", 8, "Aguilar Medina Luis Alberto"),
            ("ISC-403", "ARQUITECTURA DE COMPUTADORAS", 8, "Ing. Andrés Solís"),
            ("ISC-404", "ELECTRÓNICA ANALÓGICA", 8, "Ing. Gerardo Pineda"),
            ("ISC-405", "ESTADÍSTICA I", 8, "Mtro. Luis Ordóñez"),
            ("ISC-406", "DESARROLLO HUMANO", 8, "Mtra. Daniela Rosales"),
        ],
        5: [
            ("ISC-501", "BASES DE DATOS DISTRIBUIDAS", 8, "Salinas Torres Eduardo"),
            ("ISC-502", "REDES DE COMPUTADORAS", 8, "Ing. Andrés Solís"),
            ("ISC-503", "INGENIERÍA DE SOFTWARE", 8, "Mtra. Paola Rangel"),
        ],
        6: [
            ("ISC-601", "TECNOLOGÍAS DE INFORMACIÓN I", 8, "Ríos Ortega Carlos Andrés"),
            ("ISC-602", "MÉTODOS NUMÉRICOS", 8, "Mtro. Óscar Núñez"),
            ("ISC-603", "ADMINISTRACIÓN FINANCIERA", 8, "Mtra. Carolina Herrera"),
            ("ISC-604", "BASE DE DATOS I", 8, "Salinas Torres Eduardo"),
            ("ISC-605", "COMERCIO ELECTRÓNICO", 8, "Mtra. Paola Rangel"),
            ("ISC-606", "INTRODUCCIÓN A LA INGENIERÍA DE SOFTWARE Y SISTEMAS", 8, "Aguilar Medina Luis Alberto"),
        ],
        7: [
            ("ISC-701", "TECNOLOGÍAS DE INFORMACIÓN II", 8, "Ríos Ortega Carlos Andrés"),
            ("ISC-702", "TALLER DE PROGRAMACIÓN I", 8, "Aguilar Medina Luis Alberto"),
            ("ISC-703", "MULTIMEDIA", 8, "Cervantes Nava Miguel Ángel"),
            ("ISC-704", "BASE DE DATOS II", 8, "Salinas Torres Eduardo"),
            ("ISC-705", "PROGRAMACIÓN DE INTERFACES", 8, "Valdés Ponce Héctor"),
            ("ISC-706", "SIMULACIÓN", 8, "Noriega Campos Rafael"),
        ],
        8: [
            ("ISC-801", "Ingeniería de Software II", 8, "Aguilar Medina Luis Alberto"),
            ("ISC-802", "Arquitectura en la Nube y Microservicios", 8, "Ing. Andrés Solís"),
            ("ISC-803", "Seguridad de Redes y Criptografía", 8, "Cervantes Nava Miguel Ángel"),
            ("ISC-804", "Cómputo Móvil y Sistemas Embebidos", 8, "Valdés Ponce Héctor"),
        ],
        9: [
            ("ISC-901", "Inteligencia Artificial Aplicada", 6, "Aguilar Medina Luis Alberto"),
            ("ISC-902", "Auditoría y Gobierno de TI", 6, "Mtra. Paola Rangel"),
            ("ISC-903", "Gestión de Proyectos Tecnológicos", 6, "Noriega Campos Rafael"),
            ("ISC-904", "Seminario de Integración y Titulación", 6, "Salinas Torres Eduardo"),
        ],
    },
    "LCP": {
        1: [
            ("LCP-101", "Contabilidad Básica I", 10, "C.P. Rebeca Fuentes"),
            ("LCP-102", "Introducción a la Administración", 10, "Mtra. Paola Rangel"),
            ("LCP-103", "Fundamentos de Economía", 10, "Mtro. Luis Ordóñez"),
            ("LCP-104", "Metodología de la Investigación", 10, "Mtra. Daniela Rosales"),
        ],
        2: [
            ("LCP-201", "Contabilidad Básica II", 10, "C.P. Rebeca Fuentes"),
            ("LCP-202", "Matemáticas Financieras", 10, "Mtro. Óscar Núñez"),
            ("LCP-203", "Derecho Mercantil", 10, "Lic. Joaquín Serrano"),
        ],
        3: [
            ("LCP-301", "Contabilidad Intermedia I", 10, "Mtra. Carolina Herrera"),
            ("LCP-302", "Estadística Financiera", 10, "Mtro. Luis Ordóñez"),
            ("LCP-303", "Microeconomía", 10, "Mtro. Óscar Núñez"),
        ],
        4: [
            ("LCP-401", "Contabilidad Intermedia II", 10, "Mtra. Carolina Herrera"),
            ("LCP-402", "Finanzas Corporativas", 10, "Mtro. Luis Ordóñez"),
            ("LCP-403", "Derecho Laboral", 10, "Lic. Joaquín Serrano"),
        ],
        5: [
            ("LCP-501", "Auditoría Financiera", 10, "C.P. Rebeca Fuentes"),
            ("LCP-502", "Derecho Tributario", 10, "Lic. Joaquín Serrano"),
            ("LCP-503", "Presupuestos Corporativos", 10, "Mtra. Carolina Herrera"),
        ],
        6: [
            ("LCP-601", "Impuestos Corporativos I", 10, "C.P. Armando Castillo"),
            ("LCP-602", "Contabilidad de Sociedades", 10, "C.P. Rebeca Fuentes"),
            ("LCP-603", "Costos Gerenciales", 10, "Mtro. Luis Ordóñez"),
        ],
        7: [
            ("LCP-701", "Auditoría Fiscal Electrónica", 10, "C.P. Armando Castillo"),
            ("LCP-702", "Análisis de Estados Financieros", 10, "Mtro. Luis Ordóñez"),
            ("LCP-703", "Comercio Exterior y Aduanas", 10, "Mtra. Paola Rangel"),
            ("LCP-704", "Control Interno", 10, "Mtra. Carolina Herrera"),
        ],
        8: [
            ("LCP-801", "Contabilidad Gubernamental", 10, "Mtra. Carolina Herrera"),
            ("LCP-802", "Seguridad Social y Nóminas", 10, "Mtra. Daniela Rosales"),
            ("LCP-803", "Impuestos Corporativos II", 10, "C.P. Armando Castillo"),
            ("LCP-804", "Seminario Fiscal", 10, "C.P. Armando Castillo"),
        ],
        9: [
            ("LCP-901", "Dictamen y Cumplimiento SAT", 10, "C.P. Armando Castillo"),
            ("LCP-902", "Auditoría Fiscal Avanzada", 10, "C.P. Rebeca Fuentes"),
            ("LCP-903", "Planeación Financiera Corporativa", 10, "Mtro. Luis Ordóñez"),
            ("LCP-904", "Ética y Normatividad NIF", 10, "Mtra. Daniela Rosales"),
        ],
    },
    "LAD": {
        1: [
            ("LAD-101", "Proceso Administrativo", 10, "Mtro. Luis Ordóñez"),
            ("LAD-102", "Fundamentos de Mercadotecnia", 10, "Mtra. Paola Rangel"),
            ("LAD-103", "Matemáticas Financieras", 10, "Mtro. Óscar Núñez"),
        ],
        2: [
            ("LAD-201", "Contabilidad Administrativa", 10, "C.P. Rebeca Fuentes"),
            ("LAD-202", "Economía Empresarial", 10, "Mtro. Luis Ordóñez"),
            ("LAD-203", "Derecho Mercantil", 10, "Lic. Joaquín Serrano"),
        ],
        3: [
            ("LAD-301", "Finanzas Corporativas", 10, "Mtro. Luis Ordóñez"),
            ("LAD-302", "Comportamiento Organizacional", 10, "Mtra. Daniela Rosales"),
            ("LAD-303", "Investigación de Operaciones", 10, "Mtro. Óscar Núñez"),
        ],
        4: [
            ("LAD-401", "Gestión de Talento y Nómina", 10, "Mtra. Daniela Rosales"),
            ("LAD-402", "Mercadotecnia Digital", 10, "Mtra. Paola Rangel"),
            ("LAD-403", "Costos y Presupuestos", 10, "C.P. Rebeca Fuentes"),
            ("LAD-404", "Derecho Laboral Empresarial", 10, "Lic. Joaquín Serrano"),
        ],
        5: [
            ("LAD-501", "Planeación Estratégica Corporativa", 8, "Mtro. Luis Ordóñez"),
            ("LAD-502", "Comercio Exterior y Aduanas", 8, "Mtra. Paola Rangel"),
            ("LAD-503", "Logística y Cadena de Suministro", 7, "Mtro. Óscar Núñez"),
            ("LAD-504", "Macroeconomía Aplicada", 7, "C.P. Rebeca Fuentes"),
        ],
        6: [
            ("LAD-601", "Dirección de Operaciones", 8, "Mtro. Luis Ordóñez"),
            ("LAD-602", "Estadística para Negocios", 8, "Mtro. Óscar Núñez"),
            ("LAD-603", "Administración de PyMEs", 7, "Mtra. Paola Rangel"),
            ("LAD-604", "Ética y Responsabilidad Social", 7, "Mtra. Daniela Rosales"),
        ],
        7: [
            ("LAD-701", "Evaluación de Proyectos de Inversión", 8, "C.P. Rebeca Fuentes"),
            ("LAD-702", "Negociación y Liderazgo Directivo", 8, "Mtra. Daniela Rosales"),
            ("LAD-703", "Gestión de Calidad Total", 7, "Mtro. Luis Ordóñez"),
            ("LAD-704", "Régimen Fiscal Empresarial", 7, "Lic. Joaquín Serrano"),
        ],
        8: [
            ("LAD-801", "Inteligencia de Negocios", 10, "Mtro. Óscar Núñez"),
            ("LAD-802", "Emprendimiento e Innovación", 10, "Mtra. Paola Rangel"),
            ("LAD-803", "Derecho Corporativo y Contratos", 10, "Lic. Joaquín Serrano"),
            ("LAD-804", "Finanzas Internacionales", 10, "C.P. Rebeca Fuentes"),
        ],
        9: [
            ("LAD-901", "Alta Dirección y Gobierno Corporativo", 10, "Mtro. Luis Ordóñez"),
            ("LAD-902", "Consultoría y Diagnóstico Organizacional", 10, "Mtra. Daniela Rosales"),
            ("LAD-903", "Simulador de Estrategia Empresarial", 10, "Mtra. Paola Rangel"),
            ("LAD-904", "Seminario de Titulación Administrativa", 10, "C.P. Rebeca Fuentes"),
        ],
    },
}


def creditos_totales_plan(carrera: str, cuatrimestres_plan: int = 9) -> int:
    """Retorna el total exacto de créditos del plan según carrera y número de cuatrimestres."""
    pref = _carrera_prefijo(carrera)
    plan_tbl = _PLANES_ESTUDIO.get(pref, _PLANES_ESTUDIO["ISC"])
    return sum(
        sum(int(m[2]) for m in plan_tbl[c])
        if c in plan_tbl
        else sum(int(m[2]) for m in generar_materias_cuatrimestre_plan(carrera, c))
        for c in range(1, max(1, int(cuatrimestres_plan)) + 1)
    )


def generar_materias_cuatrimestre_plan(carrera: str, cuatrimestre: int) -> list[tuple[str, str, int, str]]:
    """Genera el bloque de materias reales y distintas por cuatrimestre según carrera."""
    pref = _carrera_prefijo(carrera)
    c = int(cuatrimestre)
    plan_tbl = _PLANES_ESTUDIO.get(pref, _PLANES_ESTUDIO["ISC"])
    if c in plan_tbl:
        return list(plan_tbl[c])
    prof = {"LCP": "C.P. Rebeca Fuentes", "LAD": "Mtro. Luis Ordóñez"}.get(pref, "Aguilar Medina Luis Alberto")
    return [
        (f"{pref}-{c}01", f"Seminario de Especialidad I ({c}°)", 8, prof),
        (f"{pref}-{c}02", f"Seminario de Especialidad II ({c}°)", 8, prof),
        (f"{pref}-{c}03", f"Taller de Casos Prácticos ({c}°)", 8, prof),
        (f"{pref}-{c}04", f"Proyecto Integrador Avanzado ({c}°)", 8, prof),
    ]


def verificar_permiso_docente_materia(
    conn: sqlite3.Connection,
    username: str,
    rol: str,
    matricula: str,
    cuatrimestre: int,
    clave_materia: str,
) -> None:
    """Aplica mínimo privilegio al rol `docente`: solo puede operar materias/alumnos asignados."""
    if rol != "docente":
        return
    mat = normalizar_matricula(matricula)
    clave = (clave_materia or "").strip().upper()
    row = conn.execute(
        """
        SELECT 1 FROM docente_asignaciones
        WHERE username = ? AND matricula = ?
          AND (cuatrimestre = 0 OR cuatrimestre = ?)
          AND (clave_materia = '*' OR UPPER(clave_materia) = ?)
        LIMIT 1
        """,
        (username, mat, int(cuatrimestre), clave),
    ).fetchone()
    if not row:
        row_grp = conn.execute(
            """
            SELECT 1
            FROM alumno_grupos ag
            JOIN grupos g ON g.id = ag.grupo_id
            JOIN grupo_horarios gh ON gh.grupo_id = ag.grupo_id
            WHERE ag.matricula = ? AND g.cuatrimestre = ? AND gh.docente_usuario = ?
              AND (UPPER(gh.clave_materia) = ? OR ? = '*')
            LIMIT 1
            """,
            (mat, int(cuatrimestre), username, clave, clave),
        ).fetchone()
        if not row_grp:
            raise PermissionDeniedError(
                f"Acceso denegado: el docente '{username}' no tiene asignada la materia {clave} del alumno {mat}."
            )


DIAS_HORARIO_VALIDOS = ("Lu", "Ma", "Mi", "Ju", "Vi", "Sa")
BLOQUES_TURNO = {
    "MATUTINO": [
        (1, "08:00", "08:50"),
        (2, "09:00", "09:50"),
        (3, "10:00", "10:50"),
        (4, "11:00", "11:50"),
        (5, "12:00", "12:50"),
    ],
    "VESPERTINO": [
        (1, "16:00", "16:50"),
        (2, "17:00", "17:50"),
        (3, "18:00", "18:50"),
        (4, "19:00", "19:50"),
        (5, "20:00", "20:50"),
    ],
}


def _norm_hora_24(hora: str) -> str:
    raw = (hora or "").strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", raw)
    if not m:
        raise ValueError(f"Hora inválida '{hora}'. Usa formato HH:MM (ej. 08:00 o 16:00).")
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (6 <= hh <= 22 and 0 <= mm <= 59):
        raise ValueError(f"Hora fuera de rango escolar '{hora}'.")
    return f"{hh:02d}:{mm:02d}"


def _horas_se_traslapan(ini1: str, fin1: str, ini2: str, fin2: str) -> bool:
    return ini1 < fin2 and ini2 < fin1


def _normalizar_carrera_key(carrera: str) -> str:
    """Normaliza el nombre de carrera para comparar equivalencias sin confundir carreras nuevas con ISC."""
    import unicodedata

    raw = re.sub(r"\s+", " ", (carrera or "").strip().upper())
    ascii_up = "".join(
        ch for ch in unicodedata.normalize("NFKD", raw) if not unicodedata.combining(ch)
    )
    if ascii_up == "LCP" or "CONTADUR" in ascii_up or "FINANZ" in ascii_up:
        return "LCP"
    if ascii_up == "LAD" or "ADMIN" in ascii_up:
        return "LAD"
    if ascii_up == "ISC" or "SISTEM" in ascii_up or "COMPUT" in ascii_up or "SOFTW" in ascii_up:
        return "ISC"
    cleaned = re.sub(r"[^A-Z0-9 ]+", " ", ascii_up)
    return re.sub(r"\s+", " ", cleaned).strip() or "GEN"


def _carrera_prefijo(carrera: str) -> str:
    key = _normalizar_carrera_key(carrera)
    if key in {"LCP", "LAD", "ISC"}:
        return key
    tokens = [t for t in key.split() if t not in {"DE", "EN", "LA", "EL", "LOS", "LAS", "DEL", "Y", "AL"}]
    if not tokens:
        tokens = key.split() or ["CAR"]
    if len(tokens) == 1:
        pref = (tokens[0][:3] if len(tokens[0]) >= 3 else tokens[0]).ljust(3, "X")
    else:
        pref = "".join(t[0] for t in tokens[:4])
        if len(pref) < 3:
            pref = (pref + tokens[0][1:3])[:3]
    if pref in {"LCP", "LAD", "ISC"}:
        pref = f"{pref}X"
    return pref[:6]


def validar_choques_bloque_db(
    conn: sqlite3.Connection,
    grupo_id: int,
    aula_id: int,
    docente_usuario: str,
    dia_semana: str,
    hora_inicio: str,
    hora_fin: str,
    excluir_bloque_id: int | None = None,
) -> None:
    """Valida choques de horario por grupo, aula, docente y alumnos inscritos."""
    dia = (dia_semana or "").strip()
    if dia not in DIAS_HORARIO_VALIDOS:
        raise ValueError(f"Día inválido '{dia_semana}'. Opciones: {', '.join(DIAS_HORARIO_VALIDOS)}.")
    h_ini = _norm_hora_24(hora_inicio)
    h_fin = _norm_hora_24(hora_fin)
    if h_ini >= h_fin:
        raise ValueError("La hora de inicio debe ser menor a la hora de fin.")

    # 1. Choque en el mismo grupo
    rows_g = conn.execute(
        "SELECT id, hora_inicio, hora_fin, materia FROM grupo_horarios WHERE grupo_id = ? AND dia_semana = ?",
        (int(grupo_id), dia),
    ).fetchall()
    for r in rows_g:
        if excluir_bloque_id and int(r["id"]) == int(excluir_bloque_id):
            continue
        if _horas_se_traslapan(h_ini, h_fin, r["hora_inicio"], r["hora_fin"]):
            raise ConflictError(
                f"Choque de grupo el {dia} ({h_ini}-{h_fin}) con '{r['materia']}' ({r['hora_inicio']}-{r['hora_fin']})."
            )

    # 2. Choque de aula
    rows_a = conn.execute(
        """
        SELECT gh.id, gh.hora_inicio, gh.hora_fin, g.clave_grupo, a.clave AS aula_clave
        FROM grupo_horarios gh
        JOIN grupos g ON g.id = gh.grupo_id
        JOIN aulas a ON a.id = gh.aula_id
        WHERE gh.aula_id = ? AND gh.dia_semana = ? AND g.activo = 1
        """,
        (int(aula_id), dia),
    ).fetchall()
    for r in rows_a:
        if excluir_bloque_id and int(r["id"]) == int(excluir_bloque_id):
            continue
        if _horas_se_traslapan(h_ini, h_fin, r["hora_inicio"], r["hora_fin"]):
            raise ConflictError(
                f"Choque de aula {r['aula_clave']} el {dia} ({h_ini}-{h_fin}): ocupada por {r['clave_grupo']} ({r['hora_inicio']}-{r['hora_fin']})."
            )

    # 3. Choque de docente
    doc_clean = (docente_usuario or "").strip()
    if doc_clean:
        rows_d = conn.execute(
            """
            SELECT gh.id, gh.hora_inicio, gh.hora_fin, g.clave_grupo, gh.materia
            FROM grupo_horarios gh
            JOIN grupos g ON g.id = gh.grupo_id
            WHERE gh.docente_usuario = ? AND gh.dia_semana = ? AND g.activo = 1
            """,
            (doc_clean, dia),
        ).fetchall()
        for r in rows_d:
            if excluir_bloque_id and int(r["id"]) == int(excluir_bloque_id):
                continue
            if _horas_se_traslapan(h_ini, h_fin, r["hora_inicio"], r["hora_fin"]):
                raise ConflictError(
                    f"Choque de horario para docente '{doc_clean}' el {dia} ({h_ini}-{h_fin}): imparte '{r['materia']}' en {r['clave_grupo']}."
                )

    # 4. Choque de alumnos inscritos en ese grupo contra otros grupos activos
    rows_al = conn.execute(
        """
        SELECT ag.matricula, gh2.hora_inicio, gh2.hora_fin, g2.clave_grupo
        FROM alumno_grupos ag
        JOIN alumno_grupos ag2 ON ag2.matricula = ag.matricula AND ag2.grupo_id != ag.grupo_id
        JOIN grupo_horarios gh2 ON gh2.grupo_id = ag2.grupo_id
        JOIN grupos g2 ON g2.id = gh2.grupo_id
        WHERE ag.grupo_id = ? AND gh2.dia_semana = ? AND g2.activo = 1
        """,
        (int(grupo_id), dia),
    ).fetchall()
    for r in rows_al:
        if _horas_se_traslapan(h_ini, h_fin, r["hora_inicio"], r["hora_fin"]):
            raise ConflictError(
                f"Choque de horario para alumno {r['matricula']} con grupo {r['clave_grupo']} el {dia} ({h_ini}-{h_fin})."
            )


def _inferir_num_bloque(hora_inicio: str) -> int:
    hh = int(hora_inicio.split(":")[0])
    if hh <= 8:
        return 1
    if hh == 9 or hh == 17:
        return 2
    if hh == 10 or hh == 18:
        return 3
    if hh == 11 or hh == 19:
        return 4
    if hh == 12 or hh == 20:
        return 5
    return max(1, hh - 15 if hh >= 16 else hh - 7)


def agregar_bloque_horario_db(
    conn: sqlite3.Connection,
    grupo_id: int,
    clave_materia: str,
    materia: str,
    docente_usuario: str,
    profesor_nombre: str,
    aula_id: int,
    dia_semana: str,
    hora_inicio: str,
    hora_fin: str,
    bloque: int | None = None,
) -> dict[str, Any]:
    """Inserta un bloque horario en `grupo_horarios` verificando capacidad del aula y choques."""
    g_row = conn.execute("SELECT * FROM grupos WHERE id = ?", (int(grupo_id),)).fetchone()
    if not g_row:
        raise ValueError(f"Grupo {grupo_id} no encontrado.")
    a_row = conn.execute("SELECT * FROM aulas WHERE id = ?", (int(aula_id),)).fetchone()
    if not a_row:
        raise ValueError(f"Aula {aula_id} no encontrada.")
    if int(a_row["capacidad"] or 0) < int(g_row["cupo"] or 0):
        raise ConflictError(
            f"El aula {a_row['clave']} (capacidad {a_row['capacidad']}) es menor que el cupo del grupo {g_row['clave_grupo']} ({g_row['cupo']})."
        )

    h_ini = _norm_hora_24(hora_inicio)
    h_fin = _norm_hora_24(hora_fin)
    clave_clean = limpiar_y_validar_texto(clave_materia, "clave_materia", min_len=2, max_len=30).upper()
    mat_clean = limpiar_y_validar_texto(materia, "materia", min_len=2, max_len=120)
    doc_clean = (docente_usuario or "docente").strip()[:60]
    prof_clean = limpiar_y_validar_texto(profesor_nombre or doc_clean, "profesor_nombre", min_len=2, max_len=120)

    validar_choques_bloque_db(conn, int(grupo_id), int(aula_id), doc_clean, dia_semana, h_ini, h_fin)
    blq = int(bloque) if bloque and int(bloque) > 0 else _inferir_num_bloque(h_ini)
    cur = conn.execute(
        """
        INSERT INTO grupo_horarios (
            grupo_id, clave_materia, materia, docente_usuario, profesor_nombre, aula_id, dia_semana, bloque, hora_inicio, hora_fin
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (int(grupo_id), clave_clean, mat_clean, doc_clean, prof_clean, int(aula_id), dia_semana.strip(), blq, h_ini, h_fin),
    )
    conn.execute(
        """
        UPDATE inscripciones_cuatrimestre
        SET aula_principal = ?
        WHERE grupo_id = ? AND (aula_principal IS NULL OR TRIM(aula_principal) = '')
        """,
        (a_row["clave"], int(grupo_id)),
    )
    return {
        "id": cur.lastrowid,
        "grupo_id": int(grupo_id),
        "clave_grupo": g_row["clave_grupo"],
        "clave_materia": clave_clean,
        "materia": mat_clean,
        "docente_usuario": doc_clean,
        "profesor_nombre": prof_clean,
        "aula_id": int(aula_id),
        "aula": a_row["clave"],
        "dia_semana": dia_semana.strip(),
        "bloque": blq,
        "hora_inicio": h_ini,
        "hora_fin": h_fin,
    }


def upsert_inscripcion_cuatrimestre(
    conn: sqlite3.Connection,
    *,
    matricula: str,
    cuatrimestre: int,
    carrera: str,
    plantel: str,
    turno: str,
    modalidad: str,
    grupo_id: int | None,
    clave_grupo: str | None,
    aula_principal: str | None = None,
    ciclo: str = "PERIODO 20271",
    estado: str = "ACTIVA",
    creado_por: str = "sistema",
) -> None:
    """Guarda o actualiza el snapshot de inscripción del alumno para ese cuatrimestre."""
    mat = normalizar_matricula(matricula)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    aula_res = aula_principal
    if not aula_res and grupo_id:
        a_r = conn.execute(
            """
            SELECT a.clave FROM grupo_horarios gh JOIN aulas a ON a.id = gh.aula_id
            WHERE gh.grupo_id = ? ORDER BY gh.id ASC LIMIT 1
            """,
            (int(grupo_id),),
        ).fetchone()
        if a_r:
            aula_res = a_r["clave"]
    conn.execute(
        """
        INSERT INTO inscripciones_cuatrimestre (
            matricula, cuatrimestre, carrera, plantel, turno, modalidad,
            grupo_id, clave_grupo, aula_principal, ciclo, estado, creado_en, creado_por
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(matricula, cuatrimestre) DO UPDATE SET
            carrera = excluded.carrera,
            plantel = excluded.plantel,
            turno = excluded.turno,
            modalidad = excluded.modalidad,
            grupo_id = excluded.grupo_id,
            clave_grupo = excluded.clave_grupo,
            aula_principal = excluded.aula_principal,
            ciclo = excluded.ciclo,
            estado = excluded.estado,
            creado_por = excluded.creado_por
        """,
        (
            mat,
            int(cuatrimestre),
            carrera,
            plantel,
            (turno or "MATUTINO").upper(),
            modalidad or "Plan Cuatrimestral",
            int(grupo_id) if grupo_id is not None else None,
            clave_grupo,
            aula_res,
            ciclo,
            estado,
            ahora,
            (creado_por or "sistema")[:60],
        ),
    )


def asignar_grupo_alumno_db(
    conn: sqlite3.Connection,
    matricula: str,
    grupo_id: int,
    actor_usuario: str = "sistema",
    cuatrimestre_objetivo: int | None = None,
    autorizar_cambio_turno: bool = False,
    autorizar_cambio_plantel: bool = False,
    motivo_cambio: str = "",
) -> dict[str, Any]:
    """Asigna o cambia a un alumno de grupo validando carrera, plantel, turno, cuatrimestre y cupo."""
    mat = normalizar_matricula(matricula)
    al = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
    if not al:
        raise ValueError(f"Alumno {mat} no encontrado.")
    if (al["estado_academico"] or "ACTIVO") == "BAJA_DEFINITIVA":
        raise ConflictError(f"El alumno {mat} está en BAJA_DEFINITIVA y no puede asignarse a un grupo.")

    g = conn.execute("SELECT * FROM grupos WHERE id = ? AND activo = 1", (int(grupo_id),)).fetchone()
    if not g:
        raise ValueError(f"Grupo {grupo_id} no encontrado o inactivo.")

    if _normalizar_carrera_key(al["carrera"]) != _normalizar_carrera_key(g["carrera"]):
        raise ConflictError(
            f"El grupo {g['clave_grupo']} ({g['carrera']}) no corresponde a la carrera del alumno ({al['carrera']})."
        )

    cuatri_esperado = int(cuatrimestre_objetivo or al["cuatrimestre_actual"])
    if int(g["cuatrimestre"]) != cuatri_esperado:
        raise ConflictError(
            f"El grupo {g['clave_grupo']} ({g['cuatrimestre']}°) no corresponde al cuatrimestre del alumno ({cuatri_esperado}°)."
        )

    pla_al = (al["plantel"] or "").strip()
    pla_g = (g["plantel"] or "").strip()
    if pla_al.upper() != pla_g.upper():
        if not autorizar_cambio_plantel:
            raise ConflictError(
                f"El grupo {g['clave_grupo']} pertenece a {pla_g}, distinto al plantel del alumno ({pla_al})."
            )
        if len((motivo_cambio or "").strip()) < 3:
            raise ValueError("Debes indicar un motivo (>= 3 caracteres) para autorizar cambio de plantel.")

    turno_al = (al["turno"] or "MATUTINO").strip().upper()
    turno_g = (g["turno"] or "MATUTINO").strip().upper()
    if turno_al != turno_g:
        if not autorizar_cambio_turno:
            raise ConflictError(
                f"El grupo {g['clave_grupo']} es turno {turno_g}, distinto al turno del alumno ({turno_al}). "
                "Autoriza explícitamente el cambio de turno con motivo si aplica."
            )
        if len((motivo_cambio or "").strip()) < 3:
            raise ValueError("Debes indicar un motivo (>= 3 caracteres) para autorizar cambio de turno.")

    inscritos = conn.execute(
        "SELECT COUNT(*) FROM alumno_grupos WHERE grupo_id = ? AND matricula != ?",
        (int(grupo_id), mat),
    ).fetchone()[0]
    if int(inscritos) >= int(g["cupo"]):
        raise ConflictError(
            f"El grupo {g['clave_grupo']} ya alcanzó su cupo máximo ({inscritos}/{g['cupo']} lugares ocupados)."
        )
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO alumno_grupos (matricula, grupo_id, cuatrimestre, asignado_en, asignado_por)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(matricula) DO UPDATE SET
            grupo_id = excluded.grupo_id,
            cuatrimestre = excluded.cuatrimestre,
            asignado_en = excluded.asignado_en,
            asignado_por = excluded.asignado_por
        """,
        (mat, int(grupo_id), int(g["cuatrimestre"]), ahora, actor_usuario[:60]),
    )
    if autorizar_cambio_turno and turno_al != turno_g:
        conn.execute("UPDATE alumnos SET turno = ? WHERE matricula = ?", (turno_g, mat))
    if autorizar_cambio_plantel and pla_al.upper() != pla_g.upper():
        conn.execute("UPDATE alumnos SET plantel = ? WHERE matricula = ?", (pla_g, mat))

    mod_base = al["modalidad"] or f"Plan Cuatrimestral · {g['cuatrimestre']}° Cuatri"
    if re.match(r"^Plan Cuatrimestral · \d+° Cuatri$", str(mod_base).strip()):
        mod_base = f"Plan Cuatrimestral · {int(g['cuatrimestre'])}° Cuatri"

    upsert_inscripcion_cuatrimestre(
        conn,
        matricula=mat,
        cuatrimestre=int(g["cuatrimestre"]),
        carrera=al["carrera"],
        plantel=pla_g if autorizar_cambio_plantel else (pla_al or pla_g),
        turno=turno_g,
        modalidad=mod_base,
        grupo_id=int(grupo_id),
        clave_grupo=g["clave_grupo"],
        ciclo=g["ciclo"] or "PERIODO 20271",
        estado="ACTIVA",
        creado_por=actor_usuario,
    )
    return dict(g)


def _obtener_o_crear_aula(conn: sqlite3.Connection, plantel: str, capacidad_min: int = 40) -> int:
    row = conn.execute(
        "SELECT id FROM aulas WHERE UPPER(plantel) = UPPER(?) AND capacidad >= ? ORDER BY id ASC LIMIT 1",
        (plantel, int(capacidad_min)),
    ).fetchone()
    if row:
        return int(row["id"])
    tag = re.sub(r"[^A-Z0-9]", "", plantel.upper())[:4] or "GEN"
    idx = int(conn.execute("SELECT COUNT(*) FROM aulas").fetchone()[0]) + 1
    clave = f"{tag}-{100 + idx}"
    cur = conn.execute(
        "INSERT INTO aulas (clave, nombre, plantel, capacidad, tipo) VALUES (?, ?, ?, ?, 'AULA')",
        (clave, f"Aula {clave}", plantel, max(40, int(capacidad_min))),
    )
    return int(cur.lastrowid)


def asignar_o_crear_grupo_automatico(
    conn: sqlite3.Connection,
    matricula: str,
    carrera: str,
    cuatrimestre: int,
    plantel: str,
    turno: str = "MATUTINO",
    actor_usuario: str = "sistema",
    cuatrimestre_objetivo: int | None = None,
) -> dict[str, Any]:
    """Asigna al alumno un grupo coincidente en carrera/plantel/turno/cuatrimestre o crea uno nuevo sin choques."""
    mat = normalizar_matricula(matricula)
    pref = _carrera_prefijo(carrera)
    car_key = _normalizar_carrera_key(carrera)
    cuatri = int(cuatrimestre)
    turno_clean = (turno or "MATUTINO").strip().upper()

    candidatos = conn.execute(
        """
        SELECT g.*, (SELECT COUNT(*) FROM alumno_grupos ag WHERE ag.grupo_id = g.id) AS inscritos
        FROM grupos g
        WHERE g.activo = 1
          AND g.cuatrimestre = ?
          AND UPPER(g.plantel) = UPPER(?)
          AND UPPER(g.turno) = UPPER(?)
        ORDER BY g.id ASC
        """,
        (cuatri, plantel, turno_clean),
    ).fetchall()
    for c in candidatos:
        if _normalizar_carrera_key(c["carrera"]) == car_key and int(c["inscritos"]) < int(c["cupo"]):
            return asignar_grupo_alumno_db(
                conn,
                mat,
                int(c["id"]),
                actor_usuario=actor_usuario,
                cuatrimestre_objetivo=cuatrimestre_objetivo or cuatri,
            )

    existentes_cnt = int(
        conn.execute("SELECT COUNT(*) FROM grupos WHERE clave_grupo LIKE ?", (f"{pref} {cuatri}%",)).fetchone()[0]
    )
    sufijos = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    suf = sufijos[existentes_cnt % len(sufijos)]
    clave_grupo = f"{pref} {cuatri}{suf}"
    while conn.execute("SELECT 1 FROM grupos WHERE clave_grupo = ?", (clave_grupo,)).fetchone():
        existentes_cnt += 1
        clave_grupo = f"{pref} {cuatri}{sufijos[existentes_cnt % len(sufijos)]}{existentes_cnt}"

    cur_g = conn.execute(
        """
        INSERT INTO grupos (clave_grupo, carrera, cuatrimestre, turno, plantel, cupo, activo)
        VALUES (?, ?, ?, ?, ?, 35, 1)
        """,
        (clave_grupo, carrera.upper(), cuatri, turno_clean, plantel),
    )
    grupo_id = int(cur_g.lastrowid)

    aulas_cand = [
        int(r["id"])
        for r in conn.execute(
            "SELECT id FROM aulas WHERE UPPER(plantel) = UPPER(?) AND capacidad >= 35 ORDER BY id ASC",
            (plantel,),
        ).fetchall()
    ]
    if not aulas_cand:
        aulas_cand = [_obtener_o_crear_aula(conn, plantel, 40)]

    materias = generar_materias_cuatrimestre_plan(carrera, cuatri)
    slots = BLOQUES_TURNO.get(turno_clean, BLOQUES_TURNO["MATUTINO"])
    docentes_pool = ["prof_campos", "prof_silva", "prof_vega", "prof_padilla", "prof_torres", "prof_morales"]

    for m_idx, (clave_m, nom_m, _, prof_m) in enumerate(materias):
        doc_u = f"auto_{docentes_pool[m_idx % len(docentes_pool)]}"
        colocado = False
        for dia_pair in (("Lu", "Mi"), ("Ma", "Ju"), ("Vi",)):
            if colocado:
                break
            for dia in dia_pair:
                if colocado:
                    break
                for blq_num, h_ini, h_fin in slots:
                    for a_id in aulas_cand:
                        try:
                            agregar_bloque_horario_db(
                                conn,
                                grupo_id=grupo_id,
                                clave_materia=clave_m,
                                materia=nom_m,
                                docente_usuario=doc_u,
                                profesor_nombre=prof_m,
                                aula_id=a_id,
                                dia_semana=dia,
                                hora_inicio=h_ini,
                                hora_fin=h_fin,
                                bloque=blq_num,
                            )
                            colocado = True
                            break
                        except ConflictError:
                            continue
                    if colocado:
                        break
        if not colocado:
            a_extra = _obtener_o_crear_aula(conn, plantel, 40)
            aulas_cand.insert(0, a_extra)
            blq_num, h_ini, h_fin = slots[m_idx % len(slots)]
            agregar_bloque_horario_db(
                conn,
                grupo_id=grupo_id,
                clave_materia=clave_m,
                materia=nom_m,
                docente_usuario=f"{doc_u}_{grupo_id}_{m_idx}",
                profesor_nombre=prof_m,
                aula_id=a_extra,
                dia_semana=DIAS_HORARIO_VALIDOS[m_idx % 5],
                hora_inicio=h_ini,
                hora_fin=h_fin,
                bloque=blq_num,
            )

    return asignar_grupo_alumno_db(
        conn,
        mat,
        grupo_id,
        actor_usuario=actor_usuario,
        cuatrimestre_objetivo=cuatrimestre_objetivo or cuatri,
    )


def obtener_horario_dinamico(
    matricula: str,
    conn: sqlite3.Connection | None = None,
    cuatrimestre: int | None = None,
) -> dict[str, Any] | None:
    """Construye el horario/snapshot de un alumno para el periodo actual o un cuatrimestre histórico."""
    if conn is None:
        init_db()
        seed_db()
    mat = normalizar_matricula(matricula)

    def _build_bloques(c: sqlite3.Connection, gid: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        gh_rows = [
            dict(r)
            for r in c.execute(
                """
                SELECT gh.*, a.clave AS aula_clave, a.nombre AS aula_nombre
                FROM grupo_horarios gh
                JOIN aulas a ON a.id = gh.aula_id
                WHERE gh.grupo_id = ?
                ORDER BY gh.bloque ASC, gh.hora_inicio ASC, gh.dia_semana ASC
                """,
                (gid,),
            ).fetchall()
        ]
        grid_map: dict[tuple[int, str, str], dict[str, Any]] = {}
        for r in gh_rows:
            k = (int(r["bloque"]), r["hora_inicio"], r["hora_fin"])
            if k not in grid_map:
                h_txt = f"{r['hora_inicio']} - {r['hora_fin']}"
                slot: dict[str, Any] = {"bloque": int(r["bloque"]), "hora": h_txt}
                for d in ("Lu", "Ma", "Mi", "Ju", "Vi"):
                    slot[d] = None
                grid_map[k] = slot
            dia = r["dia_semana"]
            if dia in {"Lu", "Ma", "Mi", "Ju", "Vi"}:
                grid_map[k][dia] = {
                    "clave_materia": r["clave_materia"],
                    "materia": r["materia"],
                    "profesor": r["profesor_nombre"],
                    "docente_usuario": r["docente_usuario"],
                    "aula": r["aula_clave"],
                    "aula_nombre": r["aula_nombre"],
                }
        return [grid_map[k] for k in sorted(grid_map.keys())], gh_rows

    def _query(c: sqlite3.Connection) -> dict[str, Any] | None:
        if cuatrimestre is not None:
            ic = c.execute(
                "SELECT * FROM inscripciones_cuatrimestre WHERE matricula = ? AND cuatrimestre = ?",
                (mat, int(cuatrimestre)),
            ).fetchone()
            if ic:
                bloques, gh_rows = ([], [])
                g_row = None
                if ic["grupo_id"]:
                    g_row = c.execute("SELECT * FROM grupos WHERE id = ?", (int(ic["grupo_id"]),)).fetchone()
                    if g_row:
                        bloques, gh_rows = _build_bloques(c, int(g_row["id"]))
                aula_ic = (gh_rows[0]["aula_clave"] if gh_rows else None) if g_row else ic["aula_principal"]
                return {
                    "grupo_id": int(ic["grupo_id"]) if ic["grupo_id"] is not None else None,
                    "clave_documento": (g_row["clave_documento"] if g_row else "HOR-UNI-HIST"),
                    "grupo": ic["clave_grupo"],
                    "cuatrimestre": int(ic["cuatrimestre"]),
                    "turno": ic["turno"],
                    "plantel": ic["plantel"],
                    "modalidad": ic["modalidad"],
                    "ciclo": ic["ciclo"],
                    "inicio_clases": g_row["inicio_clases"] if g_row else "Periodo histórico",
                    "aula": aula_ic,
                    "cupo": int(g_row["cupo"]) if g_row else 35,
                    "estado_inscripcion": ic["estado"],
                    "bloques": bloques,
                    "bloques_detalle": gh_rows,
                }

        ag = c.execute(
            """
            SELECT g.*, a_tbl.clave AS aula_principal, a_tbl.nombre AS aula_principal_nombre
            FROM alumno_grupos ag
            JOIN grupos g ON g.id = ag.grupo_id
            LEFT JOIN (
                SELECT gh.grupo_id, a.clave, a.nombre
                FROM grupo_horarios gh JOIN aulas a ON a.id = gh.aula_id
                GROUP BY gh.grupo_id
            ) a_tbl ON a_tbl.grupo_id = g.id
            WHERE ag.matricula = ?
            LIMIT 1
            """,
            (mat,),
        ).fetchone()
        if not ag:
            return None
        if cuatrimestre is not None and int(ag["cuatrimestre"]) != int(cuatrimestre):
            return None
        bloques, gh_rows = _build_bloques(c, int(ag["id"]))
        ic_cur = c.execute(
            "SELECT * FROM inscripciones_cuatrimestre WHERE matricula = ? AND cuatrimestre = ?",
            (mat, int(ag["cuatrimestre"])),
        ).fetchone()
        return {
            "grupo_id": int(ag["id"]),
            "clave_documento": ag["clave_documento"],
            "grupo": (ic_cur["clave_grupo"] if ic_cur else ag["clave_grupo"]),
            "cuatrimestre": int(ag["cuatrimestre"]),
            "turno": (ic_cur["turno"] if ic_cur else ag["turno"]),
            "plantel": (ic_cur["plantel"] if ic_cur else ag["plantel"]),
            "modalidad": (ic_cur["modalidad"] if ic_cur else None),
            "ciclo": (ic_cur["ciclo"] if ic_cur else ag["ciclo"]),
            "inicio_clases": ag["inicio_clases"],
            "aula": (ic_cur["aula_principal"] if ic_cur and ic_cur["aula_principal"] else ag["aula_principal"]),
            "cupo": int(ag["cupo"]),
            "estado_inscripcion": (ic_cur["estado"] if ic_cur else "ACTIVA"),
            "bloques": bloques,
            "bloques_detalle": gh_rows,
        }

    if conn is not None:
        return _query(conn)
    with get_connection() as local_conn:
        return _query(local_conn)


def registrar_convenio_ss_db(
    matricula: str,
    dependencia: str,
    responsable: str,
    vigencia_fin: str,
    correo_contacto: str = "",
    vigencia_inicio: str | None = None,
    actor_usuario: str = "control",
    actor_rol: str = "control_escolar",
) -> dict[str, Any]:
    """Registra o actualiza un convenio formal de Servicio Social requerido para liberar horas."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    dep = limpiar_y_validar_texto(dependencia, "dependencia", min_len=3, max_len=150)
    if dep.lower() == "por asignar / empresa local":
        raise ValueError("Debes indicar el nombre real de la dependencia o empresa receptora.")
    resp = limpiar_y_validar_texto(responsable, "responsable", min_len=3, max_len=120)
    correo = limpiar_y_validar_texto(correo_contacto or "vinculacion@universidad.edu.mx", "correo_contacto", min_len=5, max_len=120)
    hoy = datetime.now().strftime("%Y-%m-%d")
    v_ini = vigencia_inicio or hoy
    try:
        dt_ini = datetime.strptime(v_ini, "%Y-%m-%d")
        dt_fin = datetime.strptime(vigencia_fin, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Las fechas de vigencia del convenio deben tener formato YYYY-MM-DD válido.") from exc
    if dt_fin.strftime("%Y-%m-%d") < hoy:
        raise ValueError("La fecha de fin de vigencia del convenio no puede estar en el pasado.")
    if dt_fin < dt_ini:
        raise ValueError("La fecha de fin de vigencia del convenio no puede ser anterior a la de inicio.")

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        ss = conn.execute("SELECT 1 FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
        if not ss:
            raise ValueError(f"Sin registro de Servicio Social para {mat}.")
        conn.execute("UPDATE convenios_servicio_social SET activo = 0 WHERE matricula = ?", (mat,))
        cur = conn.execute(
            """
            INSERT INTO convenios_servicio_social (
                matricula, dependencia, responsable, correo_contacto, vigencia_inicio, vigencia_fin, activo, creado_en
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (mat, dep, resp, correo, v_ini, vigencia_fin, ahora),
        )
        conv_id = cur.lastrowid
        conn.execute("UPDATE servicio_social SET dependencia_empresa = ? WHERE matricula = ?", (dep, mat))

    registrar_bitacora(
        mat,
        f"Servicio Social ({actor_usuario})",
        "registrar_convenio_ss",
        f"Convenio #{conv_id} con '{dep}' (Resp: {resp}, vigencia hasta {vigencia_fin}).",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return {
        "ok": True,
        "id": conv_id,
        "matricula": mat,
        "dependencia": dep,
        "responsable": resp,
        "vigencia_inicio": v_ini,
        "vigencia_fin": vigencia_fin,
    }


def ejecutar_pago_spei_db(
    matricula: str,
    cuatrimestre: int,
    monto: float,
    clave_rastreo_cep: str,
    actor_usuario: str = "sistema",
    actor_rol: str = "alumno",
) -> dict[str, Any]:
    """Procesa un pago SPEI de colegiatura de forma atómica e idempotente (CEP único global y Decimal exacto)."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    cep = (clave_rastreo_cep or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{8,64}", cep):
        return {
            "ok": False,
            "http_status": 400,
            "error": "La clave de rastreo CEP es obligatoria (8 a 64 caracteres alfanuméricos, guión o '_').",
        }
    if monto is None or float(monto) <= 0:
        return {"ok": False, "http_status": 400, "error": "El monto debe ser mayor a $0.00 MXN."}

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al_row:
            return {"ok": False, "http_status": 404, "error": f"Alumno {mat} no encontrado."}
        est_acad = al_row["estado_academico"] or "ACTIVO"
        if est_acad == "BAJA_DEFINITIVA":
            return {
                "ok": False,
                "http_status": 409,
                "error": f"No se pueden realizar pagos de colegiatura: alumno en {est_acad}.",
            }
        if est_acad == "BAJA_TEMPORAL" and actor_rol == "alumno":
            return {
                "ok": False,
                "http_status": 409,
                "error": "Un alumno en BAJA_TEMPORAL no puede autopagar; solicita apoyo en Finanzas para liquidar antes del reingreso.",
            }

        pago_row = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, int(cuatrimestre)),
        ).fetchone()
        if not pago_row:
            return {"ok": False, "http_status": 404, "error": f"No existe registro del cuatrimestre {cuatrimestre} para {mat}."}
        if pago_row["estado"] == "CUBIERTO_POR_BECA":
            return {
                "ok": False,
                "http_status": 409,
                "error": f"El cuatrimestre {cuatrimestre} ya se encuentra cubierto al 100% por beca y no requiere pago.",
            }
        if pago_row["estado"] == "PAGADO_CONCILIADO":
            ref_txt = (
                f"CEP: {pago_row['clave_rastreo_cep']}"
                if pago_row["clave_rastreo_cep"]
                else f"folio de caja: {pago_row['folio_caja'] or 'N/A'}"
            )
            return {
                "ok": False,
                "http_status": 409,
                "error": f"El cuatrimestre {cuatrimestre} ya se encuentra pagado y conciliado ({ref_txt}).",
            }

        adeudo_info = _calcular_adeudo_neto_conn(conn, mat)
        pago_det = next(
            (p for p in adeudo_info["pagos"] if int(p["cuatrimestre"]) == int(cuatrimestre)),
            calcular_detalle_pago(dict(pago_row)),
        )
        monto_neto_dec = _money_dec(pago_det["monto_neto"])
        try:
            monto_env_dec = Decimal(str(monto))
        except (InvalidOperation, ValueError):
            return {"ok": False, "http_status": 400, "error": "Monto inválido."}
        if monto_env_dec != monto_neto_dec:
            return {
                "ok": False,
                "http_status": 400,
                "error": (
                    f"El monto enviado ({monto}) no coincide exactamente con el adeudo neto de ${float(monto_neto_dec):,.2f} MXN "
                    f"(base ${pago_det['monto_base']:,.2f}, beca -${pago_det['beca_descuento_mxn']:,.2f}, recargo +${pago_det['recargo_mxn']:,.2f})."
                ),
            }

        try:
            conn.execute(
                """
                INSERT INTO ceps_usados (
                    clave_rastreo_cep, tipo_concepto, referencia_id, matricula, monto_mxn, actor_usuario, creado_en
                ) VALUES (?, 'COLEGIATURA', ?, ?, ?, ?, ?)
                """,
                (cep, f"c{int(cuatrimestre)}", mat, float(monto_neto_dec), actor_usuario, ahora),
            )
            cur = conn.execute(
                """
                UPDATE pagos_cuatrimestres
                SET estado = 'PAGADO_CONCILIADO',
                    metodo_pago = 'SPEI',
                    clave_rastreo_cep = ?,
                    fecha_pago = ?,
                    beca_descuento_mxn = ?,
                    recargo_mxn = ?,
                    monto_pagado_mxn = ?,
                    requiere_comprobante_fisico = 0
                WHERE matricula = ? AND cuatrimestre = ? AND estado != 'PAGADO_CONCILIADO'
                """,
                (
                    cep,
                    ahora,
                    float(pago_det["beca_descuento_mxn"]),
                    float(pago_det["recargo_mxn"]),
                    float(monto_neto_dec),
                    mat,
                    int(cuatrimestre),
                ),
            )
            if cur.rowcount != 1:
                raise sqlite3.IntegrityError("Conflicto concurrente al conciliar cuatrimestre.")
        except sqlite3.IntegrityError:
            return {
                "ok": False,
                "http_status": 409,
                "error": f"Pago rechazado por idempotencia: la clave CEP '{cep}' o el cuatrimestre {cuatrimestre} ya fue conciliado.",
            }

        prereq = evaluar_requisitos_titulacion(conn, mat)
        crear_notificacion(
            conn,
            mat,
            "FINANZAS",
            f"Pago conciliado {cuatrimestre}° cuatrimestre",
            f"Pago SPEI registrado (demo) por ${float(monto_neto_dec):,.2f} MXN con CEP {cep}.",
        )

    return {
        "ok": True,
        "comprobante_pdf_url": f"/api/comprobantes/pago/{mat}/{int(cuatrimestre)}",
        "matricula": mat,
        "cuatrimestre": int(cuatrimestre),
        "monto_pagado_mxn": float(monto_neto_dec),
        "monto_base_mxn": float(pago_det["monto_base"]),
        "beca_descuento_mxn": float(pago_det["beca_descuento_mxn"]),
        "recargo_mxn": float(pago_det["recargo_mxn"]),
        "clabe_spei_usada": pago_det["clabe_dinamica_spei"],
        "clave_rastreo_cep": cep,
        "fecha_pago": ahora,
        "conciliacion_simulada_demo": True,
        "requiere_comprobante_fisico": False,
        "prerrequisitos_titulacion": prereq,
        "mensaje": "Pago SPEI registrado en entorno demo simulado con clave de rastreo validada.",
    }


def ejecutar_servicio_social_db(
    matricula: str,
    accion: str = "consultar",
    horas_agregar: int | None = None,
    actividad: str = "",
    evidencia_id: int | None = None,
    observaciones: str = "",
    actor_usuario: str = "sistema",
    actor_rol: str = "alumno",
    reporte_id: int | None = None,
) -> dict[str, Any]:
    """Ejecuta consulta/gestión de Servicio Social con evidencia obligatoria, límites semanales y convenio vigente."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    act = (accion or "consultar").strip().lower()
    if act not in {"consultar", "reportar_horas", "acreditar_horas", "rechazar_horas", "liberar"}:
        return {"ok": False, "http_status": 422, "error": f"Acción '{accion}' no reconocida."}

    with get_connection() as conn:
        ss_row = conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
        if not ss_row:
            return {"ok": False, "http_status": 404, "error": f"Sin registro de Servicio Social para {mat}."}
        ss = dict(ss_row)
        reportes = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM servicio_social_reportes WHERE matricula = ? ORDER BY id DESC LIMIT 20",
                (mat,),
            ).fetchall()
        ]
        conv_row = conn.execute(
            "SELECT * FROM convenios_servicio_social WHERE matricula = ? AND activo = 1 ORDER BY id DESC LIMIT 1",
            (mat,),
        ).fetchone()
        convenio = dict(conv_row) if conv_row else None

        if act == "consultar":
            return {"ok": True, "accion": "consultar", "servicio_social": ss, "reportes": reportes, "convenio": convenio}

        if act == "reportar_horas":
            if ss["estado"] == "LIBERADO_DIGITAL":
                return {"ok": False, "http_status": 409, "error": "Tu Servicio Social ya está liberado."}
            if horas_agregar is None or int(horas_agregar) <= 0:
                return {"ok": False, "http_status": 400, "error": "Indica un número de horas mayor a 0 para reportar."}
            hrs = int(horas_agregar)
            if hrs > 40:
                return {"ok": False, "http_status": 400, "error": "Límite semanal: máximo 40 horas por reporte de Servicio Social."}
            hace_7d = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
            hrs_recientes = int(
                conn.execute(
                    """
                    SELECT COALESCE(SUM(horas_reportadas), 0)
                    FROM servicio_social_reportes
                    WHERE matricula = ? AND estado != 'RECHAZADO' AND creado_en >= ?
                    """,
                    (mat, hace_7d),
                ).fetchone()[0]
                or 0
            )
            if hrs_recientes + hrs > 40:
                disponibles_semana = max(0, 40 - hrs_recientes)
                return {
                    "ok": False,
                    "http_status": 400,
                    "error": (
                        f"Límite semanal excedido: máximo 40 h cada 7 días (llevas {hrs_recientes} h reportadas; "
                        f"puedes reportar máximo {disponibles_semana} h en este periodo)."
                    ),
                }
            restantes_total = max(0, int(ss["horas_requeridas"]) - int(ss["horas_acumuladas"]) - int(ss.get("horas_pendientes_validacion") or 0))
            if int(ss["horas_acumuladas"]) + int(ss.get("horas_pendientes_validacion") or 0) + hrs > int(ss["horas_requeridas"]):
                return {
                    "ok": False,
                    "http_status": 400,
                    "error": f"El total ({int(ss['horas_acumuladas'])} h validadas + {int(ss.get('horas_pendientes_validacion') or 0)} h pendientes + {hrs} h) supera las {ss['horas_requeridas']} h requeridas. Solo faltan {restantes_total} h por reportar.",
                }
            if evidencia_id is None:
                return {
                    "ok": False,
                    "http_status": 400,
                    "error": "Debes adjuntar o seleccionar un archivo de evidencia (bitácora firmada o captura) para poder enviar tus horas a validación.",
                }
            cap_ok = conn.execute(
                "SELECT 1 FROM capturas_referencia WHERE id = ? AND matricula = ?",
                (int(evidencia_id), mat),
            ).fetchone()
            if not cap_ok:
                return {"ok": False, "http_status": 400, "error": f"La evidencia #{evidencia_id} no existe para la matrícula {mat}."}
            act_txt = limpiar_y_validar_texto(actividad, "actividad", min_len=5, max_len=300)
            ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cur = conn.execute(
                """
                INSERT INTO servicio_social_reportes (
                    matricula, horas_reportadas, actividad, evidencia_captura_id, estado, observaciones, creado_en
                ) VALUES (?, ?, ?, ?, 'PENDIENTE_VALIDACION', ?, ?)
                """,
                (mat, hrs, act_txt, int(evidencia_id), (observaciones or "")[:300], ahora),
            )
            rep_id = cur.lastrowid
            nuevo_pend = int(ss.get("horas_pendientes_validacion") or 0) + hrs
            conn.execute("UPDATE servicio_social SET horas_pendientes_validacion = ? WHERE matricula = ?", (nuevo_pend, mat))
            ss_upd = dict(conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone())
            return {
                "ok": True,
                "accion": "reportar_horas",
                "reporte_id": rep_id,
                "servicio_social": ss_upd,
                "mensaje": f"Se registraron {hrs} h pendientes de validación (no suman a horas validadas hasta revisión de Servicios Escolares).",
            }

        if actor_rol not in {"control_escolar", "coordinacion", "admin"}:
            return {
                "ok": False,
                "http_status": 403,
                "error": f"Operación '{act}' reservada para Control Escolar o Coordinación.",
            }

        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if act == "acreditar_horas":
            if ss["estado"] == "LIBERADO_DIGITAL":
                return {"ok": False, "http_status": 409, "error": "El Servicio Social ya fue liberado."}
            if reporte_id is not None:
                pendientes_reps = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT * FROM servicio_social_reportes
                        WHERE id = ? AND matricula = ? AND estado = 'PENDIENTE_VALIDACION' AND evidencia_captura_id IS NOT NULL
                        """,
                        (int(reporte_id), mat),
                    ).fetchall()
                ]
                if not pendientes_reps:
                    return {
                        "ok": False,
                        "http_status": 404,
                        "error": f"No se encontró el reporte #{reporte_id} pendiente con evidencia para {mat}.",
                    }
            else:
                pendientes_reps = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT * FROM servicio_social_reportes
                        WHERE matricula = ? AND estado = 'PENDIENTE_VALIDACION' AND evidencia_captura_id IS NOT NULL
                        ORDER BY id ASC
                        """,
                        (mat,),
                    ).fetchall()
                ]
            pend_con_ev = sum(int(r["horas_reportadas"]) for r in pendientes_reps)
            if pend_con_ev <= 0:
                return {
                    "ok": False,
                    "http_status": 400,
                    "error": (
                        f"Este alumno tiene 0 horas pendientes de validación (lleva {int(ss['horas_acumuladas'])}/{int(ss['horas_requeridas'])} h validadas). "
                        "Primero el alumno debe reportar sus horas con evidencia adjunta desde su portal."
                    ),
                }
            pend_total = int(ss.get("horas_pendientes_validacion") or 0)
            if horas_agregar is None or int(horas_agregar) <= 0:
                hrs_val = pend_con_ev
            else:
                hrs_val = int(horas_agregar)
            if hrs_val > pend_con_ev:
                return {
                    "ok": False,
                    "http_status": 400,
                    "error": f"No se pueden acreditar {hrs_val} h: solo hay {pend_con_ev} h reportadas pendientes respaldadas por evidencia.",
                }
            if hrs_val > 40:
                return {
                    "ok": False,
                    "http_status": 400,
                    "error": "Límite semanal: el personal puede acreditar máximo 40 horas por periodo de 7 días.",
                }
            hace_7d = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
            hrs_val_recientes = int(
                conn.execute(
                    """
                    SELECT COALESCE(SUM(horas_reportadas), 0)
                    FROM servicio_social_reportes
                    WHERE matricula = ? AND estado = 'VALIDADO' AND revisado_en >= ?
                    """,
                    (mat, hace_7d),
                ).fetchone()[0]
                or 0
            )
            if hrs_val_recientes + hrs_val > 40:
                return {
                    "ok": False,
                    "http_status": 400,
                    "error": f"Límite semanal excedido para personal (máximo 40 h acreditadas en 7 días; ya validaste {hrs_val_recientes} h recientes).",
                }
            if int(ss["horas_acumuladas"]) + hrs_val > int(ss["horas_requeridas"]):
                return {"ok": False, "http_status": 400, "error": f"No se pueden acreditar {hrs_val} h porque superarían las {ss['horas_requeridas']} horas."}

            # Actualizar reportes pendientes consumidos sin dejar horas huérfanas
            restante_por_acreditar = hrs_val
            obs_txt = (observaciones or "Horas acreditadas con evidencia validada")[:300]
            for rep in pendientes_reps:
                if restante_por_acreditar <= 0:
                    break
                r_hrs = int(rep["horas_reportadas"])
                if r_hrs <= restante_por_acreditar:
                    conn.execute(
                        "UPDATE servicio_social_reportes SET estado = 'VALIDADO', observaciones = ?, revisado_por = ?, revisado_en = ? WHERE id = ?",
                        (obs_txt, actor_usuario, ahora, rep["id"]),
                    )
                    restante_por_acreditar -= r_hrs
                else:
                    # Dividir el reporte para que las horas sobrantes sigan respaldadas
                    conn.execute(
                        "UPDATE servicio_social_reportes SET horas_reportadas = ? WHERE id = ?",
                        (r_hrs - restante_por_acreditar, rep["id"]),
                    )
                    conn.execute(
                        """
                        INSERT INTO servicio_social_reportes (
                            matricula, horas_reportadas, actividad, evidencia_captura_id, estado, observaciones, revisado_por, creado_en, revisado_en
                        ) VALUES (?, ?, ?, ?, 'VALIDADO', ?, ?, ?, ?)
                        """,
                        (
                            mat,
                            restante_por_acreditar,
                            rep["actividad"],
                            rep["evidencia_captura_id"],
                            obs_txt,
                            actor_usuario,
                            ahora,
                            ahora,
                        ),
                    )
                    restante_por_acreditar = 0

            nuevo_acum = int(ss["horas_acumuladas"]) + hrs_val
            nuevo_pend = max(0, pend_total - hrs_val)
            conn.execute(
                """
                UPDATE servicio_social
                SET horas_acumuladas = ?, horas_pendientes_validacion = ?, validado_por = ?, fecha_validacion = ?
                WHERE matricula = ?
                """,
                (nuevo_acum, nuevo_pend, actor_usuario, ahora, mat),
            )
            ss_upd = dict(conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone())
            return {
                "ok": True,
                "accion": "acreditar_horas",
                "servicio_social": ss_upd,
                "mensaje": f"Se validaron {hrs_val} h con evidencia documental (total: {nuevo_acum}/{ss['horas_requeridas']} h).",
            }

        if act == "rechazar_horas":
            if reporte_id is not None:
                obs_txt = limpiar_y_validar_texto(observaciones, "motivo de rechazo", min_len=5, max_len=300)
                rep_row = conn.execute(
                    "SELECT * FROM servicio_social_reportes WHERE id = ? AND matricula = ?",
                    (int(reporte_id), mat),
                ).fetchone()
                if not rep_row:
                    return {"ok": False, "http_status": 404, "error": f"Reporte #{reporte_id} no encontrado para {mat}."}
                if rep_row["estado"] == "RECHAZADO":
                    return {"ok": True, "idempotente": True, "accion": "rechazar_horas", "servicio_social": ss, "mensaje": "Este reporte ya había sido rechazado."}
                if rep_row["estado"] != "PENDIENTE_VALIDACION":
                    return {"ok": False, "http_status": 409, "error": f"El reporte #{reporte_id} ya fue atendido ({rep_row['estado']})."}
                conn.execute(
                    "UPDATE servicio_social_reportes SET estado = 'RECHAZADO', observaciones = ?, revisado_por = ?, revisado_en = ? WHERE id = ?",
                    (obs_txt, actor_usuario, ahora, int(reporte_id)),
                )
            else:
                obs_txt = (observaciones or "Reporte rechazado")[:300]
                conn.execute(
                    """
                    UPDATE servicio_social_reportes
                    SET estado = 'RECHAZADO', observaciones = ?, revisado_por = ?, revisado_en = ?
                    WHERE matricula = ? AND estado = 'PENDIENTE_VALIDACION'
                    """,
                    (obs_txt, actor_usuario, ahora, mat),
                )
            nuevo_pend_real = int(
                conn.execute(
                    "SELECT COALESCE(SUM(horas_reportadas), 0) FROM servicio_social_reportes WHERE matricula = ? AND estado = 'PENDIENTE_VALIDACION'",
                    (mat,),
                ).fetchone()[0]
                or 0
            )
            conn.execute("UPDATE servicio_social SET horas_pendientes_validacion = ? WHERE matricula = ?", (nuevo_pend_real, mat))
            crear_notificacion(conn, mat, "SERVICIO_SOCIAL", "Reporte de Servicio Social rechazado", f"Motivo: {obs_txt}")
            ss_upd = dict(conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone())
            return {"ok": True, "accion": "rechazar_horas", "servicio_social": ss_upd, "mensaje": f"Reporte rechazado: {obs_txt}"}

        # liberar
        hrs_respaldadas = int(
            conn.execute(
                """
                SELECT COALESCE(SUM(horas_reportadas), 0)
                FROM servicio_social_reportes
                WHERE matricula = ? AND estado = 'VALIDADO' AND evidencia_captura_id IS NOT NULL
                """,
                (mat,),
            ).fetchone()[0]
            or 0
        )
        if int(ss["horas_acumuladas"]) < int(ss["horas_requeridas"]) or hrs_respaldadas < int(ss["horas_requeridas"]):
            return {
                "ok": False,
                "http_status": 409,
                "error": (
                    f"No se puede liberar el Servicio Social: cuenta con {ss['horas_acumuladas']} h acumuladas "
                    f"y {hrs_respaldadas} h respaldadas por reportes validados con evidencia de {ss['horas_requeridas']} h requeridas."
                ),
            }
        hoy = datetime.now().strftime("%Y-%m-%d")
        if not convenio or convenio["dependencia"].lower() == "por asignar / empresa local" or convenio["vigencia_fin"] < hoy:
            return {
                "ok": False,
                "http_status": 409,
                "error": "No se puede liberar el Servicio Social sin un convenio vigente con dependencia y responsable asignados.",
            }
        folio = ss.get("folio_liberacion") or f"SS-UNI-{datetime.now().strftime('%Y')}-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            UPDATE servicio_social
            SET estado = 'LIBERADO_DIGITAL', folio_liberacion = ?, validado_por = COALESCE(validado_por, ?), fecha_validacion = COALESCE(fecha_validacion, ?)
            WHERE matricula = ?
            """,
            (folio, actor_usuario, ahora, mat),
        )
        evaluar_requisitos_titulacion(conn, mat)
        crear_notificacion(conn, mat, "SERVICIO_SOCIAL", "Servicio Social Liberado", f"Liberación validada con folio {folio}.")
        ss_upd = dict(conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone())
        return {
            "ok": True,
            "accion": "liberar",
            "servicio_social": ss_upd,
            "folio_liberacion": folio,
            "convenio": convenio,
            "comprobante_pdf_url": f"/api/comprobantes/servicio-social/{mat}",
        }


def ejecutar_titulacion_db(
    matricula: str,
    solo_consultar: bool = True,
    actor_usuario: str = "sistema",
    actor_rol: str = "alumno",
) -> dict[str, Any]:
    """Evalúa o emite Acta Digital de Titulación Directa ($0 extra), transicionando a TITULADO con trazabilidad."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)

    with get_connection() as conn:
        al = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            return {"ok": False, "http_status": 404, "error": f"Alumno {mat} no encontrado."}
        prereq = evaluar_requisitos_titulacion(conn, mat)
        tit = dict(conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone())
        adeudo_info = _calcular_adeudo_neto_conn(conn, mat)

        faltantes: list[str] = []
        if not prereq.get("egreso_ok"):
            faltantes.append(
                f"Plan de estudios aún en curso (cuatrimestre {prereq.get('cuatrimestre_actual')}/{prereq.get('cuatrimestres_plan')}, materias en curso: {prereq.get('materias_cursando')})"
            )
        if not prereq.get("creditos_ok"):
            faltantes.append(
                f"Créditos aprobados incompletos ({prereq.get('creditos_reales')}/{prereq.get('creditos_totales')})"
            )
        if not prereq.get("pagos_ok"):
            if adeudo_info["adeudo_total_neto"] > 0 or adeudo_info["cantidad_pendientes"] > 0:
                faltantes.append(
                    f"Adeudo neto pendiente de liquidar: ${adeudo_info['adeudo_total_neto']:,.2f} MXN ({adeudo_info['cantidad_pendientes']} concepto(s))"
                )
            elif prereq.get("cuatrimestre_actual", 1) >= prereq.get("cuatrimestres_plan", 9):
                faltantes.append(
                    f"Falta cubrir y conciliar el último cuatrimestre del plan ({prereq.get('cuatrimestres_plan')}°)."
                )
        if not prereq.get("servicio_ok"):
            ss = conn.execute("SELECT horas_acumuladas, horas_requeridas, horas_pendientes_validacion, estado FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
            faltantes.append(
                f"Servicio Social pendiente ({ss['horas_acumuladas']}/{ss['horas_requeridas']} h validadas, pendientes: {ss['horas_pendientes_validacion']}, estado: {ss['estado']})"
            )

        ya_aprobada = tit["estado"] == "TITULACION_APROBADA_SIN_COBRO_EXTRA" and bool(tit.get("folio_acta_digital"))
        elegible = len(faltantes) == 0

        if solo_consultar:
            return {
                "ok": ya_aprobada or elegible,
                "solo_consultar": True,
                "matricula": mat,
                "estado": tit["estado"],
                "estado_academico": al["estado_academico"],
                "ya_aprobada": ya_aprobada,
                "elegible_para_titulacion": elegible,
                "faltantes": faltantes,
                "folio_acta_digital": tit.get("folio_acta_digital"),
                "costo_titulacion": 0.0,
                "comprobante_pdf_url": f"/api/comprobantes/titulacion/{mat}" if ya_aprobada else None,
            }

        if actor_rol not in {"control_escolar", "coordinacion", "admin"}:
            return {
                "ok": False,
                "http_status": 403,
                "matricula": mat,
                "estado": tit["estado"],
                "mensaje": "Solo Control Escolar, Coordinación o Administración pueden aprobar y emitir el Acta Digital de Titulación.",
            }

        if not elegible:
            return {
                "ok": False,
                "http_status": 409,
                "matricula": mat,
                "estado": tit["estado"],
                "elegible_para_titulacion": False,
                "faltantes": faltantes,
                "mensaje": "No es posible aprobar la titulación porque aún existen requisitos pendientes.",
            }

        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        folio = tit.get("folio_acta_digital") or f"TIT-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            UPDATE tramites_titulacion
            SET estado = 'TITULACION_APROBADA_SIN_COBRO_EXTRA',
                folio_acta_digital = ?,
                costo_titulacion = 0.0,
                fecha_actualizacion = ?,
                aprobado_por = COALESCE(aprobado_por, ?),
                aprobado_en = COALESCE(aprobado_en, ?)
            WHERE matricula = ?
            """,
            (folio, ahora, actor_usuario, ahora, mat),
        )
        conn.execute(
            "UPDATE alumnos SET estado_academico = 'TITULADO' WHERE matricula = ?",
            (mat,),
        )
        crear_notificacion(
            conn,
            mat,
            "TITULACION",
            "Titulación Directa Aprobada",
            f"Acta de titulación emitida con folio {folio} ($0.00 extra). Estatus actualizado a TITULADO.",
        )

    registrar_bitacora(
        mat,
        f"Titulación ({actor_usuario})",
        "ejecutar_titulacion_db",
        f"Acta digital {folio} emitida por {actor_usuario} ({actor_rol}); estado_academico -> TITULADO.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return {
        "ok": True,
        "solo_consultar": False,
        "matricula": mat,
        "estado": "TITULACION_APROBADA_SIN_COBRO_EXTRA",
        "estado_academico": "TITULADO",
        "folio_acta_digital": folio,
        "costo_titulacion": 0.0,
        "comprobante_pdf_url": f"/api/comprobantes/titulacion/{mat}",
        "mensaje": f"Titulación directa ($0.00) aprobada con folio {folio}.",
    }


def obtener_bitacora_global(
    *,
    matricula: str | None = None,
    herramienta: str | None = None,
    actor_rol: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Consulta paginada de bitacora_agentes para personal autorizado."""
    init_db()
    seed_db()
    filtros: list[str] = []
    params: list[Any] = []
    if matricula and matricula.strip():
        filtros.append("matricula = ?")
        params.append(normalizar_matricula(matricula))
    if herramienta and herramienta.strip():
        filtros.append("LOWER(herramienta_usada) LIKE ?")
        params.append(f"%{herramienta.strip().lower()}%")
    if actor_rol and actor_rol.strip():
        filtros.append("LOWER(actor_rol) = ?")
        params.append(actor_rol.strip().lower())
    where = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    lim = max(1, min(int(limit), 200))
    off = max(0, int(offset))
    with get_connection() as conn:
        total = int(conn.execute(f"SELECT COUNT(*) FROM bitacora_agentes {where}", tuple(params)).fetchone()[0])
        rows = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT id, timestamp, matricula, agente, herramienta_usada, detalle,
                       actor_usuario, actor_rol, ip_origen, sesion_id, folio_documento
                FROM bitacora_agentes
                {where}
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (*params, lim, off),
            ).fetchall()
        ]
    return {"total": total, "limit": lim, "offset": off, "registros": rows}


def revisar_constancia_db(
    constancia_id: int,
    decision: str,
    observaciones: str = "",
    motivo_rechazo: str = "",
    actor_usuario: str = "control",
    actor_nombre: str = "Control Escolar",
    actor_rol: str = "control_escolar",
) -> dict[str, Any]:
    """Control Escolar/Coordinación revisa una constancia SOLICITADA/EN_REVISION y la turna a Rectoría o la rechaza."""
    init_db()
    seed_db()
    if actor_rol not in {"control_escolar", "coordinacion", "admin"}:
        raise PermissionDeniedError("Solo Control Escolar, Coordinación o Administración pueden revisar solicitudes de constancia.")
    dec = (decision or "").strip().upper()
    if dec not in {"EN_REVISION", "APROBAR_PARA_FIRMA", "RECHAZAR"}:
        raise ValueError("Decisión inválida. Usa EN_REVISION, APROBAR_PARA_FIRMA o RECHAZAR.")

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM constancias_solicitudes WHERE id = ?", (int(constancia_id),)).fetchone()
        if not row:
            return {"ok": False, "http_status": 404, "error": f"Constancia #{constancia_id} no encontrada."}
        const = dict(row)
        mat = const["matricula"]
        if (dec == "APROBAR_PARA_FIRMA" and const["estado"] == "PENDIENTE_FIRMA") or (dec == const["estado"]):
            return {"ok": True, "idempotente": True, "constancia": const}
        if dec == "RECHAZAR" and const["estado"] == "RECHAZADA":
            return {"ok": True, "idempotente": True, "constancia": const}
        if const["estado"] not in {"SOLICITADA", "EN_REVISION"}:
            raise ConflictError(
                f"La constancia #{constancia_id} ya está en estado '{const['estado']}' y no puede volver a revisarse en ventanilla."
            )

        if dec == "RECHAZAR":
            motivo = limpiar_y_validar_texto(motivo_rechazo or observaciones, "motivo de rechazo", min_len=5, max_len=300)
            nuevo_estado = "RECHAZADA"
            conn.execute(
                """
                UPDATE constancias_solicitudes
                SET estado = ?, revisado_por = ?, revisado_nombre = ?, revisado_en = ?,
                    observaciones_control = ?, motivo_rechazo = ?, actualizado_en = ?
                WHERE id = ?
                """,
                (nuevo_estado, actor_usuario, actor_nombre, ahora, motivo, motivo, ahora, int(constancia_id)),
            )
            crear_notificacion(
                conn,
                mat,
                "CONSTANCIAS",
                f"Solicitud de {const['titulo']} rechazada",
                f"Motivo: {motivo}",
            )
        elif dec == "EN_REVISION":
            obs = (observaciones or "Solicitud tomada en revisión por Control Escolar.")[:300]
            nuevo_estado = "EN_REVISION"
            conn.execute(
                """
                UPDATE constancias_solicitudes
                SET estado = ?, revisado_por = ?, revisado_nombre = ?, revisado_en = ?,
                    observaciones_control = ?, actualizado_en = ?
                WHERE id = ?
                """,
                (nuevo_estado, actor_usuario, actor_nombre, ahora, obs, ahora, int(constancia_id)),
            )
            crear_notificacion(
                conn,
                mat,
                "CONSTANCIAS",
                f"{const['titulo']} en revisión",
                "Control Escolar está verificando tu expediente académico.",
            )
        else:
            obs = (observaciones or "Expediente verificado por Control Escolar; turnado a Rectoría para firma.")[:300]
            nuevo_estado = "PENDIENTE_FIRMA"
            conn.execute(
                """
                UPDATE constancias_solicitudes
                SET estado = ?, revisado_por = ?, revisado_nombre = ?, revisado_en = ?,
                    observaciones_control = ?, actualizado_en = ?
                WHERE id = ?
                """,
                (nuevo_estado, actor_usuario, actor_nombre, ahora, obs, ahora, int(constancia_id)),
            )
            crear_notificacion(
                conn,
                mat,
                "CONSTANCIAS",
                f"{const['titulo']} enviada a Rectoría",
                "Control Escolar aprobó tu documento y lo turnó a firma electrónica de Rectoría.",
            )

        updated = dict(conn.execute("SELECT * FROM constancias_solicitudes WHERE id = ?", (int(constancia_id),)).fetchone())

    registrar_bitacora(
        mat,
        f"Control Escolar ({actor_usuario})",
        "revisar_constancia",
        f"Constancia #{constancia_id} ({const['folio']}) -> {updated['estado']}. {updated.get('motivo_rechazo') or updated.get('observaciones_control') or ''}",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
        folio_documento=const.get("folio"),
    )
    return {"ok": True, "constancia": updated}


def firmar_constancia_db(
    constancia_id: int,
    decision: str = "FIRMAR",
    observaciones: str = "",
    motivo_rechazo: str = "",
    actor_usuario: str = "rectoria",
    actor_nombre: str = "Dra. Laura Méndez Ríos, Rectora",
    actor_rol: str = "rectoria",
) -> dict[str, Any]:
    """Rectoría (o Admin) firma electrónicamente una constancia PENDIENTE_FIRMA -> LISTA_PARA_DESCARGA o la rechaza."""
    init_db()
    seed_db()
    if actor_rol not in {"rectoria", "admin"}:
        raise PermissionDeniedError("Solo Rectoría o Administración pueden firmar electrónicamente constancias oficiales.")
    dec = (decision or "").strip().upper()
    if dec not in {"FIRMAR", "RECHAZAR"}:
        raise ValueError("Decisión inválida. Usa FIRMAR o RECHAZAR.")

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM constancias_solicitudes WHERE id = ?", (int(constancia_id),)).fetchone()
        if not row:
            return {"ok": False, "http_status": 404, "error": f"Constancia #{constancia_id} no encontrada."}
        const = dict(row)
        mat = const["matricula"]
        if dec == "FIRMAR" and const["estado"] == "LISTA_PARA_DESCARGA":
            return {
                "ok": True,
                "idempotente": True,
                "constancia": const,
                "comprobante_pdf_url": f"/api/comprobantes/constancia/{mat}?constancia_id={int(constancia_id)}",
            }
        if dec == "RECHAZAR" and const["estado"] == "RECHAZADA":
            return {"ok": True, "idempotente": True, "constancia": const, "comprobante_pdf_url": None}
        if const["estado"] != "PENDIENTE_FIRMA":
            raise ConflictError(
                f"La constancia #{constancia_id} está en estado '{const['estado']}'. Solo pueden firmarse documentos previamente aprobados por Control Escolar (PENDIENTE_FIRMA)."
            )

        if dec == "RECHAZAR":
            motivo = limpiar_y_validar_texto(motivo_rechazo or observaciones, "motivo de rechazo", min_len=5, max_len=300)
            conn.execute(
                """
                UPDATE constancias_solicitudes
                SET estado = 'RECHAZADA', firmado_por = ?, firmado_nombre = ?, firmado_en = ?,
                    motivo_rechazo = ?, actualizado_en = ?
                WHERE id = ?
                """,
                (actor_usuario, actor_nombre, ahora, motivo, ahora, int(constancia_id)),
            )
            crear_notificacion(
                conn,
                mat,
                "CONSTANCIAS",
                f"{const['titulo']} rechazada por Rectoría",
                f"Motivo: {motivo}",
            )
            updated = dict(conn.execute("SELECT * FROM constancias_solicitudes WHERE id = ?", (int(constancia_id),)).fetchone())
        else:
            conn.execute(
                """
                UPDATE constancias_solicitudes
                SET estado = 'LISTA_PARA_DESCARGA', firmado_por = ?, firmado_nombre = ?, firmado_en = ?, actualizado_en = ?
                WHERE id = ?
                """,
                (actor_usuario, actor_nombre, ahora, ahora, int(constancia_id)),
            )
            crear_notificacion(
                conn,
                mat,
                "CONSTANCIAS",
                f"Tu constancia {const['folio']} está lista",
                f"Firmada electrónicamente por {actor_nombre}. Ya puedes descargar tu documento oficial.",
            )
            updated = dict(conn.execute("SELECT * FROM constancias_solicitudes WHERE id = ?", (int(constancia_id),)).fetchone())

    if updated["estado"] == "LISTA_PARA_DESCARGA":
        from comprobantes_pdf import generar_pdf_constancia_estudios

        generar_pdf_constancia_estudios(mat, int(constancia_id), emisor=actor_usuario)

    registrar_bitacora(
        mat,
        f"Rectoría ({actor_usuario})",
        "firmar_constancia",
        f"Constancia #{constancia_id} ({const['folio']}) -> {updated['estado']} por {actor_nombre}.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
        folio_documento=const.get("folio"),
    )
    return {
        "ok": True,
        "constancia": updated,
        "comprobante_pdf_url": (
            f"/api/comprobantes/constancia/{mat}?constancia_id={int(constancia_id)}"
            if updated["estado"] == "LISTA_PARA_DESCARGA"
            else None
        ),
    }


def firmar_titulacion_db(
    matricula: str,
    decision: str = "FIRMAR",
    motivo_rechazo: str = "",
    actor_usuario: str = "rectoria",
    actor_nombre: str = "Dra. Laura Méndez Ríos, Rectora",
    actor_rol: str = "rectoria",
) -> dict[str, Any]:
    """Rectoría (o Admin) refrenda y firma electrónicamente un Acta Digital de Titulación aprobada."""
    init_db()
    seed_db()
    if actor_rol not in {"rectoria", "admin"}:
        raise PermissionDeniedError("Solo Rectoría o Administración pueden firmar actas de titulación.")
    mat = normalizar_matricula(matricula)
    dec = (decision or "").strip().upper()
    if dec not in {"FIRMAR", "RECHAZAR"}:
        raise ValueError("Decisión inválida. Usa FIRMAR o RECHAZAR.")

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        tit = conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone()
        if not tit:
            return {"ok": False, "http_status": 404, "error": f"Trámite de titulación no encontrado para {mat}."}
        tit_d = dict(tit)
        if tit_d["estado"] != "TITULACION_APROBADA_SIN_COBRO_EXTRA":
            raise ConflictError(f"El trámite de titulación está en estado '{tit_d['estado']}'; debe estar aprobado por Control/Coordinación antes de firma de Rectoría.")
        if dec == "RECHAZAR":
            motivo = limpiar_y_validar_texto(motivo_rechazo, "motivo de rechazo", min_len=5, max_len=300)
            conn.execute(
                "UPDATE tramites_titulacion SET motivo_rechazo = ?, fecha_actualizacion = ? WHERE matricula = ?",
                (motivo, ahora, mat),
            )
            crear_notificacion(conn, mat, "TITULACION", "Observación de Rectoría en Acta", motivo)
        else:
            conn.execute(
                """
                UPDATE tramites_titulacion
                SET firmado_por = ?, firmado_nombre = ?, firmado_en = ?, fecha_actualizacion = ?
                WHERE matricula = ?
                """,
                (actor_usuario, actor_nombre, ahora, ahora, mat),
            )
            crear_notificacion(
                conn,
                mat,
                "TITULACION",
                "Acta de Titulación firmada por Rectoría",
                f"Tu acta {tit_d.get('folio_acta_digital') or ''} recibió la firma electrónica de {actor_nombre}.",
            )
        updated = dict(conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone())

    if dec == "FIRMAR":
        from comprobantes_pdf import generar_pdf_titulacion

        generar_pdf_titulacion(mat, emisor=actor_usuario, forzar_regenerar=True)

    registrar_bitacora(
        mat,
        f"Rectoría ({actor_usuario})",
        "firmar_titulacion",
        f"Acta de titulación ({updated.get('folio_acta_digital') or mat}) {dec.lower()} por {actor_nombre}.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
        folio_documento=updated.get("folio_acta_digital"),
    )
    return {"ok": True, "titulacion": updated}


def obtener_bandeja_pendientes(
    rol: str,
    q: str = "",
    tipo: str = "",
) -> dict[str, Any]:
    """Devuelve pendientes accionables ordenados por urgencia/antigüedad para el rol autenticado."""
    init_db()
    seed_db()
    r_norm = (rol or "").strip().lower()
    busq = (q or "").strip().lower()
    tipo_f = (tipo or "").strip().upper()
    items: list[dict[str, Any]] = []

    with get_connection() as conn:
        al_map = {
            r["matricula"]: dict(r)
            for r in conn.execute("SELECT matricula, nombre, carrera, cuatrimestre_actual, plantel FROM alumnos").fetchall()
        }

        # 1. Constancias para Control Escolar / Coord / Admin
        if r_norm in {"control_escolar", "coordinacion", "admin"}:
            for row in conn.execute(
                "SELECT * FROM constancias_solicitudes WHERE estado IN ('SOLICITADA', 'EN_REVISION') ORDER BY id ASC"
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"constancia-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "CONSTANCIA_REVISION",
                        "area": "Control Escolar",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": d["titulo"],
                        "detalle": f"Folio {d.get('folio') or '-'} · Revisar expediente y turnar a Rectoría.",
                        "estado": d["estado"],
                        "fecha": d.get("creado_en") or d["fecha"],
                        "tiene_evidencia": True,
                        "accion_principal": "aprobar_constancia",
                        "accion_label": "Aprobar y enviar a Rectoría",
                    }
                )

        # 2. Constancias + Actas pendientes de firma para Rectoría (y visibles para Admin)
        if r_norm in {"rectoria", "admin"}:
            for row in conn.execute(
                "SELECT * FROM constancias_solicitudes WHERE estado = 'PENDIENTE_FIRMA' ORDER BY id ASC"
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"firma-constancia-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "CONSTANCIA_FIRMA",
                        "area": "Rectoría",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Firma de {d['titulo']}",
                        "detalle": f"Validado por {d.get('revisado_nombre') or d.get('revisado_por') or 'Control Escolar'}. {d.get('observaciones_control') or ''}".strip(),
                        "estado": d["estado"],
                        "fecha": d.get("revisado_en") or d.get("creado_en") or d["fecha"],
                        "tiene_evidencia": True,
                        "folio": d.get("folio"),
                        "accion_principal": "firmar_constancia",
                        "accion_label": "Firmar electrónicamente",
                    }
                )
            for row in conn.execute(
                "SELECT * FROM tramites_titulacion WHERE estado = 'TITULACION_APROBADA_SIN_COBRO_EXTRA' AND (firmado_por IS NULL OR firmado_por = '') ORDER BY fecha_actualizacion ASC"
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"firma-titulacion-{d['matricula']}",
                        "entidad_id": d["matricula"],
                        "categoria": "TITULACION_FIRMA",
                        "area": "Rectoría",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Refrendo Acta de Titulación ({d.get('folio_acta_digital') or 'Sin folio'})",
                        "detalle": "Requisitos verificados por Control Escolar. Pendiente firma de Rectoría.",
                        "estado": "PENDIENTE_FIRMA",
                        "fecha": d["fecha_actualizacion"],
                        "tiene_evidencia": True,
                        "accion_principal": "firmar_titulacion",
                        "accion_label": "Firmar Acta",
                    }
                )

        # 3. Servicio Social reportes pendientes de validación (Control / Coord / Admin)
        if r_norm in {"control_escolar", "coordinacion", "admin"}:
            for row in conn.execute(
                """
                SELECT r.*, c.nombre_archivo
                FROM servicio_social_reportes r
                LEFT JOIN capturas_referencia c ON c.id = r.evidencia_captura_id
                WHERE r.estado = 'PENDIENTE_VALIDACION'
                ORDER BY r.id ASC
                """
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                tiene_ev = d.get("evidencia_captura_id") is not None
                items.append(
                    {
                        "id": f"ss-reporte-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "SERVICIO_SOCIAL",
                        "area": "Servicio Social",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Validar {int(d['horas_reportadas'])} h de Servicio Social",
                        "detalle": f"Actividad: {d['actividad']} · Evidencia: {d.get('nombre_archivo') or 'No adjunta'}",
                        "estado": d["estado"],
                        "horas": int(d["horas_reportadas"]),
                        "fecha": d["creado_en"],
                        "tiene_evidencia": tiene_ev,
                        "evidencia_id": d.get("evidencia_captura_id"),
                        "evidencia_url": f"/capturas/{d['nombre_archivo']}" if d.get("nombre_archivo") else None,
                        "accion_principal": "validar_ss",
                        "accion_label": "Validar horas",
                    }
                )

        # 3b. Solicitudes de reingreso desde BAJA_TEMPORAL (Control / Coord / Admin)
        if r_norm in {"control_escolar", "coordinacion", "admin"}:
            for row in conn.execute("SELECT * FROM reingresos_solicitudes WHERE estado = 'PENDIENTE' ORDER BY id ASC").fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"reingreso-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "REINGRESO",
                        "area": "Control Escolar",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": "Solicitud de Reingreso (regreso desde Baja Temporal)",
                        "detalle": f"Motivo: {d['motivo']}",
                        "estado": d["estado"],
                        "fecha": d["creado_en"],
                        "tiene_evidencia": False,
                        "accion_principal": "resolver_reingreso",
                        "accion_label": "Autorizar reingreso / Rechazar",
                    }
                )

        # 3c. Documentos de expediente en revisión (Control / Coord / Admin)
        if r_norm in {"control_escolar", "coordinacion", "admin"}:
            for row in conn.execute(
                """
                SELECT d.*, c.nombre_archivo
                FROM expediente_documentos d
                LEFT JOIN capturas_referencia c ON c.id = d.captura_id
                WHERE d.estado = 'EN_REVISION' AND d.captura_id IS NOT NULL
                ORDER BY d.id ASC
                """
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"expdoc-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "DOCUMENTO_EXPEDIENTE",
                        "area": "Revisión Documental",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Revisar documento: {d['etiqueta']}",
                        "detalle": f"Archivo adjunto: {d.get('nombre_archivo') or 'Captura subida'}",
                        "estado": d["estado"],
                        "fecha": d["actualizado_en"],
                        "tiene_evidencia": True,
                        "evidencia_id": d.get("captura_id"),
                        "evidencia_url": f"/capturas/{d['nombre_archivo']}" if d.get("nombre_archivo") else None,
                        "accion_principal": "revisar_documento",
                        "accion_label": "Aprobar / Rechazar",
                    }
                )

        # 3d. Solicitudes de Titulación pendientes de aprobación por Control/Coord
        if r_norm in {"control_escolar", "coordinacion", "admin"}:
            for row in conn.execute(
                "SELECT * FROM tramites_titulacion WHERE estado = 'SOLICITADA' ORDER BY fecha_actualizacion ASC"
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"tit-sol-{d['matricula']}",
                        "entidad_id": d["matricula"],
                        "categoria": "TITULACION",
                        "area": "Control Escolar",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": "Solicitud de Titulación Directa ($0 extra)",
                        "detalle": f"Modalidad: {d['modalidad_titulacion']}. Todos los requisitos listos para aprobar.",
                        "estado": d["estado"],
                        "fecha": d["fecha_actualizacion"],
                        "tiene_evidencia": True,
                        "accion_principal": "aprobar_titulacion",
                        "accion_label": "Aprobar Titulación",
                    }
                )

        # 4. Bajas pendientes (Control / Coord / Admin)
        if r_norm in {"control_escolar", "coordinacion", "admin"}:
            for row in conn.execute("SELECT * FROM bajas_solicitudes WHERE estado = 'PENDIENTE' ORDER BY id ASC").fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"baja-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "BAJA",
                        "area": "Control Escolar",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Solicitud de {d['tipo_baja'].replace('_', ' ').title()}",
                        "detalle": f"Motivo: {d['motivo']}",
                        "estado": d["estado"],
                        "fecha": d["creado_en"],
                        "tiene_evidencia": False,
                        "accion_principal": "resolver_baja",
                        "accion_label": "Autorizar / Rechazar",
                    }
                )

        # 5. Credenciales pendientes (Control / Admin)
        if r_norm in {"control_escolar", "admin"}:
            for row in conn.execute("SELECT * FROM credenciales_escolares WHERE estado IN ('SOLICITADA', 'EN_IMPRESION', 'LISTA_PARA_ENTREGA') ORDER BY id ASC").fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"cred-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "CREDENCIAL",
                        "area": "Control Escolar",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Credencial ({d['tipo_solicitud']})",
                        "detalle": f"Estado actual: {d['estado']} · {d.get('motivo') or ''}",
                        "estado": d["estado"],
                        "fecha": d["creado_en"],
                        "tiene_evidencia": False,
                        "accion_principal": "avanzar_credencial",
                        "accion_label": "Avanzar etapa",
                    }
                )

        # 6. Becas pendientes (Finanzas / Admin) + Extraordinarios pendientes de cobro/calificación
        if r_norm in {"finanzas", "admin"}:
            for row in conn.execute("SELECT * FROM becas_solicitudes WHERE estado IN ('SOLICITADA', 'PENDIENTE') ORDER BY id ASC").fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"beca-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "BECA",
                        "area": "Finanzas y Becas",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Beca {d['tipo_beca'].replace('_', ' ').title()} ({int(d['porcentaje_solicitado'])}%)",
                        "detalle": f"Motivo: {d['motivo']}",
                        "estado": d["estado"],
                        "porcentaje_solicitado": int(d["porcentaje_solicitado"]),
                        "fecha": d["creado_en"],
                        "tiene_evidencia": False,
                        "accion_principal": "dictaminar_beca",
                        "accion_label": "Aprobar / Rechazar beca",
                    }
                )
            for row in conn.execute(
                "SELECT * FROM examenes_extraordinarios WHERE estado = 'SOLICITADO_PENDIENTE_PAGO' ORDER BY id ASC"
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"extra-pago-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "EXTRAORDINARIO_PAGO",
                        "area": "Caja y Finanzas",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Derecho a Extraordinario: {d['materia']} (${float(d['costo']):,.2f})",
                        "detalle": f"Clave {d['clave_materia']} · {d['cuatrimestre']}° cuatrimestre",
                        "estado": d["estado"],
                        "costo": float(d["costo"]),
                        "fecha": d["creado_en"],
                        "tiene_evidencia": False,
                        "accion_principal": "cobrar_extraordinario",
                        "accion_label": "Cobrar derecho ($450)",
                    }
                )

        # 7. Extraordinarios programados por calificar (Docente / Admin / Control / Coord)
        if r_norm in {"docente", "control_escolar", "coordinacion", "admin"}:
            for row in conn.execute(
                "SELECT * FROM examenes_extraordinarios WHERE estado = 'PROGRAMADO' ORDER BY id ASC"
            ).fetchall():
                d = dict(row)
                al = al_map.get(d["matricula"], {})
                items.append(
                    {
                        "id": f"extra-cal-{d['id']}",
                        "entidad_id": d["id"],
                        "categoria": "EXTRAORDINARIO_CALIFICAR",
                        "area": "Académico / Docente",
                        "matricula": d["matricula"],
                        "alumno_nombre": al.get("nombre", d["matricula"]),
                        "carrera": al.get("carrera", ""),
                        "titulo": f"Calificar Extraordinario: {d['materia']} ({d['clave_materia']})",
                        "detalle": f"Examen pagado (folio {d.get('folio_pago') or '-'}). Pendiente capturar calificación.",
                        "estado": d["estado"],
                        "fecha": d.get("fecha_pago") or d["creado_en"],
                        "tiene_evidencia": False,
                        "accion_principal": "calificar_extraordinario",
                        "accion_label": "Capturar calificación",
                    }
                )

    if busq:
        items = [
            it
            for it in items
            if busq in it["matricula"].lower()
            or busq in str(it["alumno_nombre"]).lower()
            or busq in str(it["titulo"]).lower()
            or busq in str(it["detalle"]).lower()
        ]
    if tipo_f:
        items = [it for it in items if it["categoria"] == tipo_f]

    resumen_cat: dict[str, int] = {}
    for it in items:
        resumen_cat[it["categoria"]] = resumen_cat.get(it["categoria"], 0) + 1

    return {
        "rol": r_norm,
        "total_pendientes": len(items),
        "por_categoria": resumen_cat,
        "pendientes": items,
    }


def obtener_novedades_rol(
    rol: str,
    matricula_usuario: str | None = None,
    desde: str | None = None,
) -> dict[str, Any]:
    """Endpoint ligero para polling cada ~10 s: retorna conteo de pendientes y novedades recientes desde `desde`."""
    init_db()
    seed_db()
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    desde_lim = (desde or "").strip()
    r_norm = (rol or "").strip().lower()
    recientes: list[dict[str, Any]] = []
    pendientes_total = 0
    por_categoria: dict[str, int] = {}

    if r_norm == "alumno" and matricula_usuario:
        mat = normalizar_matricula(matricula_usuario)
        with get_connection() as conn:
            pendientes_total = int(
                conn.execute(
                    "SELECT COUNT(*) FROM notificaciones WHERE matricula = ? AND leida = 0",
                    (mat,),
                ).fetchone()[0]
                or 0
            )
            params: tuple[Any, ...] = (mat, desde_lim) if desde_lim else (mat,)
            sql = (
                "SELECT id, creado_en AS fecha, tipo, titulo, mensaje, leida FROM notificaciones "
                "WHERE matricula = ? "
                + ("AND creado_en > ? " if desde_lim else "")
                + "ORDER BY id DESC LIMIT 10"
            )
            for row in conn.execute(sql, params).fetchall():
                d = dict(row)
                recientes.append(
                    {
                        "id": f"notif-{d['id']}",
                        "titulo": d["titulo"],
                        "mensaje": d["mensaje"],
                        "tipo": d["tipo"],
                        "fecha": d["fecha"],
                    }
                )
        por_categoria = {"NOTIFICACIONES_NO_LEIDAS": pendientes_total}
    else:
        bandeja = obtener_bandeja_pendientes(r_norm)
        pendientes_total = bandeja["total_pendientes"]
        por_categoria = bandeja["por_categoria"]
        with get_connection() as conn:
            sql_bit = (
                "SELECT id, timestamp, matricula, agente, herramienta_usada, detalle, actor_usuario, actor_rol, folio_documento "
                "FROM bitacora_agentes "
                + ("WHERE timestamp > ? " if desde_lim else "")
                + "ORDER BY id DESC LIMIT 8"
            )
            rows_b = conn.execute(sql_bit, (desde_lim,) if desde_lim else ()).fetchall()
            for row in rows_b:
                d = dict(row)
                if r_norm == "rectoria" and d["herramienta_usada"] not in {
                    "revisar_constancia",
                    "firmar_constancia",
                    "ejecutar_titulacion_db",
                    "firmar_titulacion",
                }:
                    continue
                recientes.append(
                    {
                        "id": f"bit-{d['id']}",
                        "titulo": d["agente"],
                        "mensaje": d["detalle"],
                        "matricula": d["matricula"],
                        "tipo": d["herramienta_usada"],
                        "fecha": d["timestamp"],
                    }
                )

    return {
        "servidor_ts": ahora,
        "rol": r_norm,
        "pendientes_total": pendientes_total,
        "por_categoria": por_categoria,
        "recientes": recientes,
    }


def buscar_idempotencia(clave: str, usuario: str, ruta: str) -> dict[str, Any] | None:
    """Devuelve respuesta previa almacenada si existe una operación con la misma Idempotency-Key."""
    k = (clave or "").strip()[:120]
    if not k:
        return None
    full_key = f"{usuario}|{ruta}|{k}"
    with get_connection() as conn:
        row = conn.execute(
            "SELECT status_code, respuesta_json FROM idempotencia_operaciones WHERE clave = ?",
            (full_key,),
        ).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["respuesta_json"])
        if isinstance(data, dict):
            data["idempotente"] = True
        return {"status_code": int(row["status_code"]), "body": data}
    except Exception:
        return None


def guardar_idempotencia(clave: str, usuario: str, ruta: str, status_code: int, body: dict[str, Any]) -> None:
    """Registra una respuesta exitosa bajo Idempotency-Key para proteger contra reintentos o doble clic."""
    k = (clave or "").strip()[:120]
    if not k:
        return
    full_key = f"{usuario}|{ruta}|{k}"
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO idempotencia_operaciones (clave, usuario, ruta, status_code, respuesta_json, creado_en)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (full_key, usuario[:60], ruta[:120], int(status_code), json.dumps(body, ensure_ascii=False), ahora),
        )


def registrar_horas_personal_db(
    matricula: str,
    horas: int,
    actividad: str,
    evidencia_id: int,
    observaciones: str = "",
    validar_directamente: bool = True,
    actor_usuario: str = "control",
    actor_rol: str = "control_escolar",
) -> dict[str, Any]:
    """Permite a Control Escolar/Coordinación registrar horas de Servicio Social con evidencia obligatoria y tope 40h/7d."""
    init_db()
    seed_db()
    if actor_rol not in {"control_escolar", "coordinacion", "admin"}:
        return {"ok": False, "http_status": 403, "error": "Solo Control Escolar, Coordinación o Administración pueden registrar horas a nombre del alumno."}
    mat = normalizar_matricula(matricula)
    if int(horas) <= 0:
        return {"ok": False, "http_status": 400, "error": "Indica un número de horas mayor a 0. Causa: cantidad vacía o cero; solución: escribe entre 1 y 40 horas."}
    hrs = int(horas)
    if hrs > 40:
        return {
            "ok": False,
            "http_status": 400,
            "error": f"No puedes registrar {hrs} h en una sola semana. Causa: el límite institucional es 40 h cada 7 días; solución: captura máximo 40 h.",
        }
    act_txt = limpiar_y_validar_texto(actividad, "actividad", min_len=5, max_len=300)

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    hace_7d = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        ss_row = conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
        if not ss_row:
            return {"ok": False, "http_status": 404, "error": f"El alumno {mat} no tiene registro de Servicio Social."}
        ss = dict(ss_row)
        if ss["estado"] == "LIBERADO_DIGITAL":
            return {"ok": False, "http_status": 409, "error": "El Servicio Social de este alumno ya fue liberado y alcanzó la meta."}

        cap_row = conn.execute(
            "SELECT id, nombre_archivo FROM capturas_referencia WHERE id = ? AND matricula = ?",
            (int(evidencia_id), mat),
        ).fetchone()
        if not cap_row:
            return {
                "ok": False,
                "http_status": 400,
                "error": "Falta evidencia documental válida. Causa: no hay captura asociada al alumno; solución: adjunta una imagen PNG, JPG o WEBP de la bitácora firmada.",
            }

        hrs_recientes = int(
            conn.execute(
                """
                SELECT COALESCE(SUM(horas_reportadas), 0)
                FROM servicio_social_reportes
                WHERE matricula = ? AND estado != 'RECHAZADO' AND creado_en >= ?
                """,
                (mat, hace_7d),
            ).fetchone()[0]
            or 0
        )
        if hrs_recientes + hrs > 40:
            disp = max(0, 40 - hrs_recientes)
            return {
                "ok": False,
                "http_status": 400,
                "error": (
                    f"Límite semanal alcanzado. Causa: este alumno ya tiene {hrs_recientes} h registradas en los últimos 7 días (máximo 40 h). "
                    f"Solución: hoy puedes registrar hasta {disp} h."
                ),
            }

        acum = int(ss["horas_acumuladas"])
        pend = int(ss.get("horas_pendientes_validacion") or 0)
        req = int(ss["horas_requeridas"] or 480)
        restantes_sin_pend = max(0, req - acum)
        if validar_directamente and acum + hrs > req:
            return {
                "ok": False,
                "http_status": 400,
                "error": f"La suma supera las {req} h requeridas. Causa: el alumno ya tiene {acum} h validadas; solución: registra máximo {restantes_sin_pend} h.",
            }
        if not validar_directamente and acum + pend + hrs > req:
            return {
                "ok": False,
                "http_status": 400,
                "error": f"La suma supera las {req} h requeridas. Solo faltan {max(0, req - acum - pend)} h por reportar.",
            }

        estado_rep = "VALIDADO" if validar_directamente else "PENDIENTE_VALIDACION"
        obs_txt = (observaciones or (f"Registrado y validado directamente por {actor_usuario}" if validar_directamente else f"Registrado por {actor_usuario}"))[:300]
        cur = conn.execute(
            """
            INSERT INTO servicio_social_reportes (
                matricula, horas_reportadas, actividad, evidencia_captura_id, estado, observaciones, revisado_por, creado_en, revisado_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mat,
                hrs,
                act_txt,
                int(evidencia_id),
                estado_rep,
                obs_txt,
                actor_usuario if validar_directamente else None,
                ahora,
                ahora if validar_directamente else None,
            ),
        )
        rep_id = cur.lastrowid

        if validar_directamente:
            nuevo_acum = acum + hrs
            nuevo_pend = pend
            conn.execute(
                """
                UPDATE servicio_social
                SET horas_acumuladas = ?, validado_por = ?, fecha_validacion = ?
                WHERE matricula = ?
                """,
                (nuevo_acum, actor_usuario, ahora, mat),
            )
            msg_notif = f"{actor_usuario} registró y validó {hrs} h de tu Servicio Social (total: {nuevo_acum}/{req} h)."
        else:
            nuevo_acum = acum
            nuevo_pend = pend + hrs
            conn.execute(
                "UPDATE servicio_social SET horas_pendientes_validacion = ? WHERE matricula = ?",
                (nuevo_pend, mat),
            )
            msg_notif = f"{actor_usuario} registró {hrs} h en revisión de tu Servicio Social."

        evaluar_requisitos_titulacion(conn, mat)
        crear_notificacion(conn, mat, "SERVICIO_SOCIAL", f"Servicio Social: +{hrs} h ({estado_rep.lower()})", msg_notif)
        ss_upd = dict(conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone())

    registrar_bitacora(
        mat,
        f"Servicio Social ({actor_usuario})",
        "registrar_horas_personal",
        f"Registradas {hrs} h ({estado_rep}) con evidencia #{evidencia_id}; acumulado {ss_upd['horas_acumuladas']}/{req} h.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    faltantes = max(0, int(ss_upd["horas_requeridas"]) - int(ss_upd["horas_acumuladas"]))
    return {
        "ok": True,
        "reporte_id": rep_id,
        "estado_reporte": estado_rep,
        "horas_registradas": hrs,
        "horas_validadas_totales": int(ss_upd["horas_acumuladas"]),
        "horas_pendientes": int(ss_upd.get("horas_pendientes_validacion") or 0),
        "horas_faltantes": faltantes,
        "evidencia_id": int(evidencia_id),
        "evidencia_url": f"/capturas/{cap_row['nombre_archivo']}",
        "mensaje": f"Se registraron {hrs} h ({estado_rep.lower()}) para {mat}. Validadas: {ss_upd['horas_acumuladas']}/{ss_upd['horas_requeridas']} h (faltan {faltantes} h).",
        "servicio_social": ss_upd,
    }


def solicitar_reingreso_db(
    matricula: str,
    motivo: str,
    actor_usuario: str,
    actor_rol: str,
) -> dict[str, Any]:
    """Permite a un alumno en BAJA_TEMPORAL (o personal) solicitar su reingreso para revisión de Control Escolar."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    motivo_clean = limpiar_y_validar_texto(motivo, "motivo de reingreso", min_len=5, max_len=300)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            return {"ok": False, "http_status": 404, "error": f"Alumno {mat} no encontrado."}
        est_acad = al["estado_academico"] or "ACTIVO"
        if est_acad != "BAJA_TEMPORAL":
            msg = (
                "No es posible solicitar reingreso porque la baja definitiva es irreversible."
                if est_acad == "BAJA_DEFINITIVA"
                else f"No necesitas solicitar reingreso: tu estatus actual es '{est_acad}'."
            )
            raise ConflictError(msg)
        pend = conn.execute(
            "SELECT * FROM reingresos_solicitudes WHERE matricula = ? AND estado = 'PENDIENTE' LIMIT 1",
            (mat,),
        ).fetchone()
        if pend:
            raise ConflictError(f"Ya existe una solicitud de reingreso pendiente (#{pend['id']}). Espera la resolución de Control Escolar.")
        adeudo_info = _calcular_adeudo_neto_conn(conn, mat)
        adeudo_neto = float(adeudo_info.get("adeudo_total_neto") or 0.0)
        cur = conn.execute(
            """
            INSERT INTO reingresos_solicitudes (matricula, motivo, estado, creado_en)
            VALUES (?, ?, 'PENDIENTE', ?)
            """,
            (mat, motivo_clean, ahora),
        )
        reing_id = cur.lastrowid
        crear_notificacion(
            conn,
            mat,
            "TRAMITE",
            "Solicitud de reingreso recibida",
            "Control Escolar revisará tu regreso a clases."
            + (f" Recuerda liquidar tu adeudo pendiente de ${adeudo_neto:,.2f} MXN en Caja antes de la activación." if adeudo_neto > 0 else ""),
        )
    registrar_bitacora(
        mat,
        f"Reingreso ({actor_usuario})",
        "solicitar_reingreso",
        f"Solicitud de reingreso #{reing_id} registrada desde BAJA_TEMPORAL.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return {
        "ok": True,
        "id": reing_id,
        "matricula": mat,
        "estado": "PENDIENTE",
        "adeudo_total_neto": adeudo_neto,
        "puede_reactivar_ahora": adeudo_neto <= 0,
        "mensaje": (
            "Solicitud de reingreso enviada a Control Escolar."
            + (f" Aviso: tienes un adeudo de ${adeudo_neto:,.2f} MXN; acude o liquida en Caja para autorizar tu regreso." if adeudo_neto > 0 else "")
        ),
    }


def resolver_reingreso_db(
    reingreso_id: int,
    decision: str,
    motivo: str = "",
    observaciones: str = "",
    actor_usuario: str = "control",
    actor_rol: str = "control_escolar",
) -> dict[str, Any]:
    """Control Escolar o Coordinación resuelve un reingreso; al autorizar reactiva al alumno (si saldo = $0)."""
    init_db()
    seed_db()
    if actor_rol not in {"control_escolar", "coordinacion", "admin"}:
        raise PermissionDeniedError("Solo Control Escolar, Coordinación o Administración pueden resolver reingresos.")
    dec = (decision or "").strip().upper()
    if dec not in {"AUTORIZADA", "RECHAZADA"}:
        raise ValueError("Decisión inválida. Usa AUTORIZADA o RECHAZADA.")

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        req_row = conn.execute("SELECT * FROM reingresos_solicitudes WHERE id = ?", (int(reingreso_id),)).fetchone()
        if not req_row:
            return {"ok": False, "http_status": 404, "error": f"Solicitud de reingreso #{reingreso_id} no encontrada."}
        req_d = dict(req_row)
        mat = req_d["matricula"]

        # Idempotencia ante doble clic
        if req_d["estado"] == dec:
            al_cur = conn.execute("SELECT estado_academico, cuatrimestre_actual FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
            return {
                "ok": True,
                "idempotente": True,
                "id": int(reingreso_id),
                "matricula": mat,
                "estado": dec,
                "estado_academico_actual": al_cur["estado_academico"] if al_cur else "ACTIVO",
                "nuevo_cuatrimestre": int(al_cur["cuatrimestre_actual"]) if al_cur else None,
                "mensaje": f"El reingreso #{reingreso_id} ya estaba registrado como {dec}.",
            }
        if req_d["estado"] != "PENDIENTE":
            raise ConflictError(f"La solicitud de reingreso #{reingreso_id} ya fue resuelta como '{req_d['estado']}'.")

        if dec == "RECHAZADA":
            mot_clean = limpiar_y_validar_texto(motivo or observaciones, "motivo de rechazo", min_len=5, max_len=300)
            conn.execute(
                """
                UPDATE reingresos_solicitudes
                SET estado = 'RECHAZADA', autorizado_por = ?, observaciones = ?, resuelto_en = ?
                WHERE id = ?
                """,
                (actor_usuario, mot_clean, ahora, int(reingreso_id)),
            )
            crear_notificacion(conn, mat, "TRAMITE", "Solicitud de reingreso rechazada", f"Motivo: {mot_clean}")
            al_cur = conn.execute("SELECT estado_academico, cuatrimestre_actual FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
            res_out = {
                "ok": True,
                "id": int(reingreso_id),
                "matricula": mat,
                "estado": "RECHAZADA",
                "estado_academico_actual": al_cur["estado_academico"] if al_cur else "BAJA_TEMPORAL",
                "motivo_rechazo": mot_clean,
                "mensaje": f"Solicitud rechazada: {mot_clean}",
            }
        else:
            al = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
            if not al:
                return {"ok": False, "http_status": 404, "error": f"Alumno {mat} no encontrado."}
            adeudo_info = _calcular_adeudo_neto_conn(conn, mat)
            if float(adeudo_info["adeudo_total_neto"]) > 0 or int(adeudo_info["cantidad_pendientes"]) > 0:
                raise ConflictError(
                    f"No se puede autorizar el reingreso porque existe un adeudo neto de ${adeudo_info['adeudo_total_neto']:,.2f} MXN. "
                    "Primero debe liquidarse en Caja (POST /api/caja/cobrar)."
                )
            cuatri_actual = int(al["cuatrimestre_actual"])
            plan = int(al["cuatrimestres_plan"] or 9)
            obs_clean = (observaciones or motivo or "Reingreso autorizado por Control Escolar")[:300]

            # Cerrar materias CURSANDO del periodo interrumpido como BAJA neutra y sellar acta
            conn.execute(
                """
                UPDATE boletas_kardex
                SET estado = 'BAJA', calificacion = 0.0, creditos = 0,
                    acta_cerrada = 1, acta_cerrada_por = ?, acta_cerrada_en = ?
                WHERE matricula = ? AND cuatrimestre = ? AND estado = 'CURSANDO'
                """,
                (actor_usuario, ahora, mat, cuatri_actual),
            )
            conn.execute(
                """
                INSERT INTO actas_cuatrimestres (matricula, cuatrimestre, estado, cerrada_por, cerrada_en)
                VALUES (?, ?, 'CERRADA', ?, ?)
                ON CONFLICT(matricula, cuatrimestre) DO UPDATE SET
                    estado = 'CERRADA', cerrada_por = excluded.cerrada_por, cerrada_en = excluded.cerrada_en
                """,
                (mat, cuatri_actual, actor_usuario, ahora),
            )
            conn.execute(
                "UPDATE inscripciones_cuatrimestre SET estado = 'BAJA_TEMPORAL' WHERE matricula = ? AND cuatrimestre = ?",
                (mat, cuatri_actual),
            )

            grupo_asignado = None
            nuevo_cuatri = cuatri_actual
            if cuatri_actual < plan:
                next_c = cuatri_actual + 1
                nuevo_cuatri = next_c
                ult_pago = conn.execute(
                    "SELECT monto FROM pagos_cuatrimestres WHERE matricula = ? ORDER BY cuatrimestre DESC LIMIT 1",
                    (mat,),
                ).fetchone()
                monto_base = float(ult_pago["monto"]) if ult_pago else 3450.0
                seed_num = int(hashlib.sha256(mat.encode("utf-8")).hexdigest()[:6], 16) % 900 + 100
                clabe = generar_clabe_valida(seed_num, next_c)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO pagos_cuatrimestres (
                        matricula, cuatrimestre, concepto, monto, beca_descuento_mxn, fecha_vencimiento, recargo_pct,
                        clabe_dinamica_spei, clave_rastreo_cep, estado, fecha_pago, requiere_comprobante_fisico
                    ) VALUES (?, ?, ?, ?, 0.0, '2027-01-20', 10.0, ?, NULL, 'PENDIENTE', NULL, 0)
                    """,
                    (mat, next_c, f"Colegiatura e Inscripción {next_c}° Cuatrimestre", monto_base, clabe),
                )
                materias_nuevas = generar_materias_cuatrimestre_plan(al["carrera"], next_c)
                for clave_m, nom_m, cred_m, prof_m in materias_nuevas:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO boletas_kardex (
                            matricula, cuatrimestre, clave_materia, materia, calificacion, creditos, estado, profesor
                        ) VALUES (?, ?, ?, ?, 0.0, ?, 'CURSANDO', ?)
                        """,
                        (mat, next_c, clave_m, nom_m, cred_m, prof_m),
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO actas_cuatrimestres (matricula, cuatrimestre, estado) VALUES (?, ?, 'ABIERTA')",
                    (mat, next_c),
                )
                conn.execute(
                    "UPDATE alumnos SET cuatrimestre_actual = ?, estado_academico = 'ACTIVO' WHERE matricula = ?",
                    (next_c, mat),
                )
                grupo_info = asignar_o_crear_grupo_automatico(
                    conn,
                    matricula=mat,
                    carrera=al["carrera"],
                    cuatrimestre=next_c,
                    plantel=al["plantel"],
                    turno=al["turno"] or "MATUTINO",
                    actor_usuario=actor_usuario,
                    cuatrimestre_objetivo=next_c,
                )
                grupo_asignado = grupo_info["clave_grupo"]
            else:
                conn.execute("UPDATE alumnos SET estado_academico = 'ACTIVO' WHERE matricula = ?", (mat,))

            conn.execute(
                """
                UPDATE reingresos_solicitudes
                SET estado = 'AUTORIZADA', autorizado_por = ?, observaciones = ?, resuelto_en = ?
                WHERE id = ?
                """,
                (actor_usuario, obs_clean, ahora, int(reingreso_id)),
            )
            evaluar_requisitos_titulacion(conn, mat)
            crear_notificacion(
                conn,
                mat,
                "ACADEMICO",
                "¡Reingreso autorizado! Ya estás activo",
                f"Tu regreso al {nuevo_cuatri}° cuatrimestre fue aprobado por {actor_usuario}."
                + (f" Grupo asignado: {grupo_asignado}." if grupo_asignado else ""),
            )
            res_out = {
                "ok": True,
                "id": int(reingreso_id),
                "matricula": mat,
                "estado": "AUTORIZADA",
                "estado_academico_actual": "ACTIVO",
                "nuevo_cuatrimestre": nuevo_cuatri,
                "grupo_asignado": grupo_asignado,
                "mensaje": f"Reingreso autorizado: alumno reactivado en {nuevo_cuatri}° cuatrimestre" + (f" (grupo {grupo_asignado})." if grupo_asignado else "."),
            }

    registrar_bitacora(
        mat,
        f"Control Escolar ({actor_usuario})",
        "resolver_reingreso",
        f"Reingreso #{reingreso_id} -> {dec} (estado académico: {res_out.get('estado_academico_actual')}).",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return res_out


def cobrar_en_caja_db(
    matricula: str,
    cuatrimestre: int,
    metodo_pago: str = "EFECTIVO",
    monto: float | None = None,
    observaciones: str = "",
    actor_usuario: str = "finanzas",
    actor_rol: str = "finanzas",
) -> dict[str, Any]:
    """Cobra colegiatura en Caja/Ventanilla (Efectivo/Tarjeta/Transferencia, sin exigir CEP SPEI; permite BAJA_TEMPORAL)."""
    init_db()
    seed_db()
    if actor_rol not in {"finanzas", "coordinacion", "admin"}:
        raise PermissionDeniedError("Solo Caja/Finanzas, Coordinación o Administración pueden cobrar en ventanilla.")
    mat = normalizar_matricula(matricula)
    metodo = (metodo_pago or "EFECTIVO").strip().upper()
    if metodo not in {"EFECTIVO", "TARJETA", "TRANSFERENCIA", "VENTANILLA"}:
        raise ValueError("Forma de pago inválida. Usa EFECTIVO, TARJETA o TRANSFERENCIA.")
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        pago = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, int(cuatrimestre)),
        ).fetchone()
        if not pago:
            raise ValueError(f"No existe el {cuatrimestre}° cuatrimestre para {mat}.")
        al_est = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if al_est and (al_est["estado_academico"] or "ACTIVO") == "BAJA_DEFINITIVA":
            raise ConflictError("No se pueden cobrar cargos de un alumno en BAJA_DEFINITIVA.")
        if pago["estado"] == "CUBIERTO_POR_BECA":
            raise ConflictError(f"El {cuatrimestre}° cuatrimestre está cubierto al 100% por beca y no requiere cobro.")
        if pago["estado"] == "PAGADO_CONCILIADO":
            raise ConflictError(f"El {cuatrimestre}° cuatrimestre ya está pagado (folio {pago['folio_caja'] or pago['clave_rastreo_cep']}).")

        adeudo_info = _calcular_adeudo_neto_conn(conn, mat)
        det = next((p for p in adeudo_info["pagos"] if int(p["cuatrimestre"]) == int(cuatrimestre)), None)
        monto_neto = float(det["monto_neto"]) if det else float(pago["monto"])
        if monto is not None and _money_dec(monto) != _money_dec(monto_neto):
            raise ValueError(f"El monto ingresado (${float(monto):,.2f}) no coincide con el monto neto a cobrar (${monto_neto:,.2f} MXN).")

        folio_caja = f"CAJA-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        obs_txt = (observaciones or f"Cobro en caja ({metodo})")[:300]
        conn.execute(
            """
            UPDATE pagos_cuatrimestres
            SET estado = 'PAGADO_CONCILIADO', metodo_pago = ?, folio_caja = ?, clave_rastreo_cep = NULL,
                fecha_pago = ?, beca_descuento_mxn = ?, recargo_mxn = ?, monto_pagado_mxn = ?,
                observaciones_pago = ?, requiere_comprobante_fisico = 0
            WHERE matricula = ? AND cuatrimestre = ? AND estado = 'PENDIENTE'
            """,
            (
                metodo,
                folio_caja,
                ahora,
                float(det["beca_descuento_mxn"]) if det else 0.0,
                float(det["recargo_mxn"]) if det else 0.0,
                monto_neto,
                obs_txt,
                mat,
                int(cuatrimestre),
            ),
        )
        conn.execute(
            """
            INSERT INTO ledger_financiero (
                matricula, cuatrimestre, tipo_evento, monto_mxn, referencia, detalle, actor_usuario, creado_en
            ) VALUES (?, ?, 'PAGO_VENTANILLA', ?, ?, ?, ?, ?)
            """,
            (mat, int(cuatrimestre), monto_neto, folio_caja, f"Cobro en caja ({metodo}) · {cuatrimestre}° cuatrimestre", actor_usuario, ahora),
        )
        prereq = evaluar_requisitos_titulacion(conn, mat)
        crear_notificacion(
            conn,
            mat,
            "FINANZAS",
            f"Pago recibido en Caja ({cuatrimestre}° cuatrimestre)",
            f"Cobro por ${monto_neto:,.2f} MXN ({metodo.lower()}) registrado con folio {folio_caja}. Ya puedes descargar tu recibo.",
        )
        adeudo_post = _calcular_adeudo_neto_conn(conn, mat)

    registrar_bitacora(
        mat,
        f"Caja y Finanzas ({actor_usuario})",
        "cobrar_en_caja",
        f"Cobro en caja ({metodo}) del {cuatrimestre}° cuatrimestre por ${monto_neto:,.2f} MXN · folio {folio_caja}.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
        folio_documento=folio_caja,
    )
    return {
        "ok": True,
        "matricula": mat,
        "cuatrimestre": int(cuatrimestre),
        "metodo_pago": metodo,
        "folio_caja": folio_caja,
        "monto_pagado_mxn": monto_neto,
        "adeudo_restante_mxn": float(adeudo_post["adeudo_total_neto"]),
        "pagos_ok": bool(prereq.get("pagos_ok", False)),
        "comprobante_pdf_url": f"/api/comprobantes/pago/{mat}/{int(cuatrimestre)}",
        "mensaje": f"Cobro en caja registrado con folio {folio_caja} por ${monto_neto:,.2f} MXN ({metodo}).",
    }


def editar_alumno_db(
    matricula: str,
    nombre: str | None = None,
    carrera: str | None = None,
    plantel: str | None = None,
    turno: str | None = None,
    motivo: str = "Corrección administrativa de datos",
    actor_usuario: str = "control",
    actor_rol: str = "control_escolar",
) -> dict[str, Any]:
    """Permite a Control Escolar/Coordinación/Admin corregir datos básicos del alumno con trazabilidad."""
    init_db()
    seed_db()
    if actor_rol not in {"control_escolar", "coordinacion", "admin"}:
        raise PermissionDeniedError("Solo Control Escolar, Coordinación o Administración pueden editar datos de alumnos.")
    mat = normalizar_matricula(matricula)
    mot_clean = limpiar_y_validar_texto(motivo, "motivo del cambio", min_len=3, max_len=250)
    with get_connection() as conn:
        al = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            return {"ok": False, "http_status": 404, "error": f"Alumno {mat} no encontrado."}
        d = dict(al)
        nuevo_nom = limpiar_y_validar_texto(nombre, "nombre", min_len=3, max_len=120) if nombre is not None else d["nombre"]
        nueva_car = limpiar_y_validar_texto(carrera, "carrera", min_len=3, max_len=120) if carrera is not None else d["carrera"]
        nuevo_pla = limpiar_y_validar_texto(plantel, "plantel", min_len=2, max_len=80) if plantel is not None else d["plantel"]
        nuevo_tur = (turno or d.get("turno") or "VESPERTINO").strip().upper()
        if nuevo_tur not in {"MATUTINO", "VESPERTINO"}:
            raise ValueError("El turno debe ser MATUTINO o VESPERTINO.")
        conn.execute(
            "UPDATE alumnos SET nombre = ?, carrera = ?, plantel = ?, turno = ? WHERE matricula = ?",
            (nuevo_nom, nueva_car, nuevo_pla, nuevo_tur, mat),
        )
        conn.execute("UPDATE usuarios SET nombre = ? WHERE matricula = ? AND rol = 'alumno'", (nuevo_nom, mat))
        upd = dict(conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone())
    registrar_bitacora(
        mat,
        f"Control Escolar ({actor_usuario})",
        "editar_alumno",
        f"Datos actualizados ({mot_clean}): {upd['nombre']} · {upd['carrera']} · {upd['plantel']} · {upd['turno']}.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return {"ok": True, "alumno": upd, "mensaje": f"Datos actualizados correctamente para {upd['nombre']} ({mat})."}


def restablecer_nip_db(
    matricula: str,
    nuevo_nip: str | None = None,
    actor_usuario: str = "control",
    actor_rol: str = "control_escolar",
) -> dict[str, Any]:
    """Permite a Control Escolar/Coordinación/Admin generar o fijar un nuevo NIP para el alumno."""
    init_db()
    seed_db()
    if actor_rol not in {"control_escolar", "coordinacion", "admin"}:
        raise PermissionDeniedError("Solo Control Escolar, Coordinación o Administración pueden restablecer el NIP.")
    mat = normalizar_matricula(matricula)
    nip_clean = (nuevo_nip or "").strip() or f"{secrets.randbelow(9000) + 1000}"
    if not re.fullmatch(r"[A-Za-z0-9]{4,16}", nip_clean):
        raise ValueError("El NIP debe tener entre 4 y 16 caracteres alfanuméricos.")
    with get_connection() as conn:
        al = conn.execute("SELECT matricula, nombre FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            return {"ok": False, "http_status": 404, "error": f"Alumno {mat} no encontrado."}
        conn.execute("UPDATE usuarios SET password_hash = ? WHERE matricula = ? AND rol = 'alumno'", (hash_secret(nip_clean), mat))
        conn.execute("DELETE FROM login_intentos WHERE identificador = ?", (mat,))
        crear_notificacion(conn, mat, "SEGURIDAD", "NIP restablecido en ventanilla", f"Tu nuevo NIP de acceso fue asignado por {actor_usuario}.")
    registrar_bitacora(
        mat,
        f"Control Escolar ({actor_usuario})",
        "restablecer_nip",
        f"NIP de acceso restablecido para {mat} por {actor_usuario}.",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return {
        "ok": True,
        "matricula": mat,
        "nombre": al["nombre"],
        "nip_temporal": nip_clean,
        "mensaje": f"NIP restablecido para {al['nombre']} ({mat}): '{nip_clean}'. Entrégalo al alumno.",
    }


def solicitar_titulacion_db(
    matricula: str,
    actor_usuario: str,
    actor_rol: str,
) -> dict[str, Any]:
    """Permite al alumno elegible solicitar formalmente su Titulación Directa ($0) para aparecer en Control Escolar."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        al = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            return {"ok": False, "http_status": 404, "error": f"Alumno {mat} no encontrado."}
        tit = conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone()
        if not tit:
            return {"ok": False, "http_status": 404, "error": f"Sin registro de titulación para {mat}."}
        if tit["estado"] == "TITULACION_APROBADA_SIN_COBRO_EXTRA":
            return {"ok": True, "idempotente": True, "matricula": mat, "estado": tit["estado"], "mensaje": "Tu titulación ya fue aprobada."}
        if tit["estado"] == "SOLICITADA":
            return {"ok": True, "idempotente": True, "matricula": mat, "estado": "SOLICITADA", "mensaje": "Tu solicitud ya está en revisión de Control Escolar."}

        diag = ejecutar_titulacion_db(mat, solo_consultar=True)
        if not diag.get("elegible_para_titulacion"):
            return {
                "ok": False,
                "http_status": 409,
                "error": "Aún te faltan requisitos para solicitar titulación.",
                "faltantes": diag.get("faltantes", []),
            }
        conn.execute(
            "UPDATE tramites_titulacion SET estado = 'SOLICITADA', fecha_actualizacion = ? WHERE matricula = ?",
            (ahora, mat),
        )
        crear_notificacion(conn, mat, "TITULACION", "Solicitud de titulación enviada", "Tu expediente cumplió los 4 requisitos y espera aprobación de Control Escolar.")
    registrar_bitacora(
        mat,
        f"Titulación ({actor_usuario})",
        "solicitar_titulacion",
        f"Alumno {mat} solicitó formalmente titulación directa ($0 extra).",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    return {
        "ok": True,
        "matricula": mat,
        "estado": "SOLICITADA",
        "mensaje": "Solicitud de titulación enviada a Control Escolar.",
    }
