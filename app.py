"""
app.py — Backend FastAPI + API REST Segura para Android y Web PWA (UniFlow · Sistema Universitario).

Implementa:
  - Autenticación con token Bearer en tabla `sesiones` con expiración y roles
    (`alumno`, `control_escolar`, `finanzas`, `coordinacion`, `admin`).
  - Aislamiento estricto por matrícula para alumnos (otra matrícula -> 403) y
    protección de rutas administrativas (/api/db/*, /api/coordinacion/monitor, /api/reset-demo).
  - Reglas de negocio completas (SPEI con monto/CEP y CLABE válida, Servicio Social con
    reporte vs validación/liberación de personal, Titulación solo para egresados,
    catálogo cerrado y registro de documentos emitidos con verificación por folio).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import pymupdf
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentes_uni import (
    despachar_consulta_agente,
    ejecutar_crew_auditoria_completa,
)
from auth_utils import get_current_user, require_matricula_access, require_roles_dep, require_staff
from comprobantes_pdf import (
    _sha256_archivo,
    configurar_base_verificacion,
    generar_pdf_boleta,
    generar_pdf_constancia_estudios,
    generar_pdf_extraordinario,
    generar_pdf_pago_spei,
    generar_pdf_servicio_social,
    generar_pdf_titulacion,
    get_comprobantes_dir,
)
from database import (
    ADMIN_STAFF_ROLES,
    CONSTANCIA_TIPOS_VALIDOS,
    EXPEDIENTE_DOC_CATALOGO,
    ConflictError,
    DuplicateMatriculaError,
    PermissionDeniedError,
    STAFF_ROLES,
    TooManyLoginAttemptsError,
    actualizar_estado_pago_db,
    autenticar_usuario,
    buscar_idempotencia,
    calcular_adeudo_neto,
    cerrar_sesion_por_token,
    crear_alumno_db,
    editar_alumno_db,
    ejecutar_pago_spei_db,
    ejecutar_servicio_social_db,
    ejecutar_titulacion_db,
    firmar_constancia_db,
    firmar_titulacion_db,
    get_connection,
    guardar_idempotencia,
    init_db,
    normalizar_matricula,
    normalizar_tipo_constancia,
    obtener_bandeja_pendientes,
    obtener_estado_bd,
    obtener_lista_alumnos,
    obtener_novedades_rol,
    obtener_panel_coordinacion,
    obtener_resumen_alumno,
    obtener_sesion_por_token,
    registrar_bitacora,
    registrar_documento_emitido,
    registrar_horas_personal_db,
    reset_bitacora_context,
    reset_db,
    restablecer_nip_db,
    revisar_constancia_db,
    seed_db,
    set_bitacora_context,
    solicitar_titulacion_db,
    verificar_documento_por_folio,
)
from mini_crew_local import DEFAULT_LOCAL_MODEL, LocalLLM, estado_jev, jev_habilitado
from modulos_uni import router as modulos_router

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CAPTURAS_DIR = BASE_DIR / "capturas_uni"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
CAPTURAS_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

LIGHTWEIGHT_MODEL_CATALOG = [
    {
        "name": "bonsai-2:2b",
        "size_est": "911 MB",
        "familia": "Prism ML Bonsai-2 (pesos ternarios)",
        "tools_ok": True,
        "nota": "Activo por defecto: ultra ligero (911 MB) con soporte de herramientas en /api/chat (think=False).",
    },
    {
        "name": "qwen2.5:1.5b",
        "size_est": "0.99 GB",
        "familia": "Alibaba Qwen 2.5",
        "tools_ok": True,
        "nota": "Alternativa de 986 MB muy estable en JSON y tool calling.",
    },
    {
        "name": "qwen3:4b-instruct",
        "size_est": "2.33 GB",
        "familia": "Alibaba Qwen 3 Instruct",
        "tools_ok": True,
        "nota": "Máxima precisión en 4 GB VRAM (GTX 1650) para tareas complejas.",
    },
    {
        "name": "qwen2.5:3b",
        "size_est": "1.8 GB",
        "familia": "Alibaba Qwen 2.5",
        "tools_ok": True,
        "nota": "Rápido en redacción de respuestas con respaldo determinista.",
    },
    {
        "name": "llama3.2:1b",
        "size_est": "~1.3 GB",
        "familia": "Meta Llama 3.2 Edge",
        "tools_ok": True,
        "nota": "Velocidad máxima en CPU/GPU.",
    },
    {
        "name": "granite3.2:2b",
        "size_est": "~1.5 GB",
        "familia": "IBM Granite 3.2",
        "tools_ok": True,
        "nota": "Enfoque empresarial y seguimiento estricto de funciones.",
    },
]
ALLOWED_PULL_MODELS = {m["name"] for m in LIGHTWEIGHT_MODEL_CATALOG}


def _llm_deshabilitado_env() -> bool:
    return os.getenv("UNIFLOW_LLM_DISABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def _precalentar_modelo() -> None:
    """Precalienta el modelo local en segundo plano para que la primera consulta no pague la carga en disco."""
    try:
        llm = LocalLLM()
        if llm.is_available():
            llm.warmup()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_db()
    if not _llm_deshabilitado_env():
        threading.Thread(target=_precalentar_modelo, daemon=True).start()
    yield


app = FastAPI(
    title="Sistema Universitario — API Multi-Agente Servicios Escolares",
    description=(
        "Sistema cleanroom multi-agente con autenticación por roles, motor híbrido Jev + Ollama local, "
        "SQLite WAL, conciliación SPEI simulada, Servicio Social validado por personal, "
        "titulación verificada y documentos oficiales con folio y QR."
    ),
    version="1.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:8001",
        "http://127.0.0.1:8001",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.include_router(modulos_router)

_VERIFY_RATE_WINDOW: dict[str, list[float]] = {}
_CREW_RATE_WINDOW: dict[str, list[float]] = {}


def _derivar_base_url_publica(request: Request) -> str:
    """Base pública para QR/verificación: respeta X-Forwarded-Proto/X-Forwarded-Host (Cloudflare)."""
    fwd_proto = request.headers.get("x-forwarded-proto", "")
    fwd_host = request.headers.get("x-forwarded-host", "")
    proto = fwd_proto.split(",")[0].strip() or (request.url.scheme or "http")
    host = fwd_host.split(",")[0].strip() or request.headers.get("host", "") or "localhost:8000"
    return f"{proto}://{host}".rstrip("/")


@app.middleware("http")
async def _audit_context_middleware(request: Request, call_next):
    auth_hdr = request.headers.get("authorization") or ""
    tok = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
    sesion_id: str | None = None
    if tok:
        try:
            sesion = obtener_sesion_por_token(tok)
            if sesion:
                sesion_id = sesion.get("sesion_id")
        except Exception:
            sesion_id = None
    ip = request.client.host if request.client else None
    ctx_token = set_bitacora_context(ip_origen=ip, sesion_id=sesion_id)
    configurar_base_verificacion(_derivar_base_url_publica(request))
    try:
        return await call_next(request)
    finally:
        reset_bitacora_context(ctx_token)


def _actor_area(user: dict[str, Any], area_staff: str) -> str:
    if user.get("rol") == "alumno":
        return f"Alumno ({user.get('matricula') or user.get('username')})"
    return f"{area_staff} ({user.get('username')})"


@app.exception_handler(ValueError)
async def _value_error_handler(_req: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
async def _conflict_error_handler(_req: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(PermissionDeniedError)
async def _perm_error_handler(_req: Request, exc: PermissionDeniedError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": str(exc)})


def _traducir_error_validacion(err: dict[str, Any]) -> dict[str, Any]:
    e = dict(err)
    msg = str(e.get("msg") or "")
    loc = ".".join(str(x) for x in (e.get("loc") or []) if x != "body")
    trad = msg
    m_min = re.search(r"at least (\d+) characters", msg)
    m_max = re.search(r"at most (\d+) characters", msg)
    if m_min:
        trad = f"El campo '{loc}' debe tener al menos {m_min.group(1)} caracteres."
    elif m_max:
        trad = f"El campo '{loc}' no debe superar {m_max.group(1)} caracteres."
    elif "Field required" in msg:
        trad = f"Falta el campo obligatorio '{loc}'."
    elif "greater than 0" in msg:
        trad = f"El campo '{loc}' debe ser mayor a 0."
    elif "less than or equal to" in msg:
        trad = f"El valor de '{loc}' excede el máximo permitido."
    elif "valid integer" in msg:
        trad = f"El campo '{loc}' debe ser un número entero válido."
    e["msg_es"] = trad
    e["msg"] = trad
    return e


@app.exception_handler(RequestValidationError)
async def _validation_error_handler(_req: Request, exc: RequestValidationError) -> JSONResponse:
    errores = [_traducir_error_validacion(e) for e in exc.errors()]
    resumen = "; ".join(e["msg_es"] for e in errores[:3])
    return JSONResponse(status_code=422, content=jsonable_encoder({"detail": errores, "mensaje": resumen}))


class LoginRequest(BaseModel):
    usuario: str | None = Field(default=None, examples=["UNI-2023-001"])
    password: str | None = Field(default=None, examples=["1234"])
    matricula: str | None = Field(default=None)
    nip: str | None = Field(default=None)

    @model_validator(mode="after")
    def _validate_creds(self):
        ident = (self.usuario or self.matricula or "").strip()
        sec = self.password if self.password is not None else (self.nip or "")
        if not ident or not sec:
            raise ValueError("Debes proporcionar usuario/matrícula y contraseña/NIP.")
        self.usuario = ident
        self.password = sec
        return self


class PagoSpeiRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matricula: str = Field(..., examples=["UNI-2023-001"])
    cuatrimestre: int = Field(..., ge=1, le=12, examples=[7])
    monto: float = Field(..., gt=0, examples=[3450.0])
    clave_rastreo_cep: str = Field(..., min_length=8, max_length=64, examples=["CEP-DEMO-20261130-001"])


class ServicioSocialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matricula: str = Field(..., examples=["UNI-2023-001"])
    accion: Literal["consultar", "reportar_horas", "acreditar_horas", "rechazar_horas", "liberar"] = "consultar"
    horas_agregar: int | None = Field(default=None, ge=0, le=480)
    actividad: str = Field(default="", max_length=300)
    evidencia_id: int | None = Field(default=None, ge=1)
    observaciones: str = Field(default="", max_length=300)
    reporte_id: int | None = Field(default=None, ge=1)


class TitulacionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matricula: str = Field(..., examples=["UNI-2023-002"])
    solo_consultar: bool = Field(default=True)


class TitulacionSolicitarRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matricula: str = Field(..., examples=["UNI-2023-002"])


class EditarAlumnoRequest(BaseModel):
    nombre: str | None = Field(default=None, min_length=3, max_length=120)
    carrera: str | None = Field(default=None, min_length=3, max_length=120)
    plantel: str | None = Field(default=None, min_length=2, max_length=80)
    turno: Literal["MATUTINO", "VESPERTINO"] | None = None
    motivo: str = Field(default="Actualización de datos en ventanilla", min_length=3, max_length=250)


class RestablecerNipRequest(BaseModel):
    nuevo_nip: str | None = Field(default=None, min_length=4, max_length=16)


class AgenteChatRequest(BaseModel):
    matricula: str = Field(..., examples=["UNI-2023-001"])
    mensaje: str = Field(..., min_length=2, max_length=1000, examples=["¿Cuánto debo y cuál es mi CLABE?"])
    modelo: str = Field(default=DEFAULT_LOCAL_MODEL)
    agente: Literal["auto", "control_escolar", "finanzas", "servicio_social", "titulacion", "coordinador"] = "auto"


class CrewAuditoriaRequest(BaseModel):
    matricula: str = Field(..., examples=["UNI-2023-001"])
    modelo: str = Field(default=DEFAULT_LOCAL_MODEL)


class PullModelRequest(BaseModel):
    modelo: str = Field(..., examples=["qwen2.5:1.5b"])


class ConstanciaRequest(BaseModel):
    matricula: str = Field(..., examples=["UNI-2023-001"])
    tipo: str = Field(default="CONSTANCIA DE ESTUDIOS DIGITAL", max_length=120, examples=["CONSTANCIA DE ESTUDIOS DIGITAL"])


class RevisarConstanciaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["EN_REVISION", "APROBAR_PARA_FIRMA", "RECHAZAR"] = "APROBAR_PARA_FIRMA"
    observaciones: str = Field(default="", max_length=300)
    motivo: str = Field(default="", max_length=300)


class FirmarConstanciaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["FIRMAR", "RECHAZAR"] = "FIRMAR"
    observaciones: str = Field(default="", max_length=300)
    motivo: str = Field(default="", max_length=300)


class FirmarTitulacionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["FIRMAR", "RECHAZAR"] = "FIRMAR"
    motivo: str = Field(default="", max_length=300)


class TogglePagoDbRequest(BaseModel):
    matricula: str = Field(..., examples=["UNI-2023-001"])
    cuatrimestre: int = Field(..., ge=1, le=12, examples=[7])
    estado: Literal["PENDIENTE", "PAGADO_CONCILIADO"]


class CrearAlumnoDbRequest(BaseModel):
    matricula: str = Field(
        ...,
        min_length=3,
        max_length=30,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,29}$",
        examples=["UNI-2026-010"],
    )
    nombre: str = Field(..., min_length=3, max_length=120, examples=["Ana Lucía Herrera"])
    carrera: str = Field(..., min_length=3, max_length=120, examples=["Ingeniería en Sistemas Computacionales"])
    cuatrimestre_actual: int = Field(default=1, ge=1, le=12)
    plantel: str = Field(default="Plantel Central", max_length=80)
    turno: Literal["MATUTINO", "VESPERTINO"] = "MATUTINO"
    nip: str = Field(default="1234", max_length=16)
    generar_nip: bool = Field(default=False)


@app.get("/", include_in_schema=False)
def root() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Interfaz web no encontrada.")
    return FileResponse(str(index_path))


@app.api_route("/sw.js", methods=["GET", "HEAD"], include_in_schema=False)
def service_worker() -> FileResponse:
    sw_path = STATIC_DIR / "sw.js"
    if not sw_path.exists():
        raise HTTPException(status_code=404, detail="Service worker no encontrado.")
    return FileResponse(str(sw_path), media_type="application/javascript")


@app.post("/api/auth/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    try:
        res = autenticar_usuario(payload.usuario or "", payload.password or "")
    except TooManyLoginAttemptsError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    if not res:
        raise HTTPException(status_code=401, detail="Credenciales inválidas. Verifica tu usuario/matrícula y NIP/contraseña.")
    return {"ok": True, **res}


@app.get("/api/auth/me")
def auth_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "ok": True,
        "usuario": {
            "username": user["username"],
            "rol": user["rol"],
            "matricula": user["matricula"],
            "nombre": user["nombre"],
            "es_personal": user["es_personal"],
            "expira_en": user["expira_en"],
        },
    }


@app.post("/api/auth/logout")
def logout(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    cerrar_sesion_por_token(user["token"])
    return {"ok": True, "mensaje": "Sesión cerrada correctamente."}


@app.get("/api/verificar/{folio}")
def verificar_folio_publico(folio: str, request: Request) -> dict[str, Any]:
    """Endpoint público con rate-limit para validar autenticidad de un folio (sin PII)."""
    ip = request.client.host if request.client else "anon"
    ahora_ts = time.time()
    recientes = [t for t in _VERIFY_RATE_WINDOW.get(ip, []) if ahora_ts - t < 60.0]
    if len(recientes) >= 180:
        raise HTTPException(
            status_code=429,
            detail="Demasiadas consultas de verificación. Intenta nuevamente en un minuto.",
            headers={"Retry-After": "60"},
        )
    recientes.append(ahora_ts)
    _VERIFY_RATE_WINDOW[ip] = recientes

    doc = verificar_documento_por_folio(folio)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Folio '{folio}' no encontrado en el registro oficial.")
    return doc


@app.get("/verificar/{folio}", include_in_schema=False)
def pagina_verificar_folio(folio: str) -> RedirectResponse:
    """Redirige el enlace QR público a la vista única `/?verificar={folio}` del portal."""
    return RedirectResponse(url=f"/?verificar={quote(folio, safe='')}", status_code=302)


@app.get("/api/system-info")
def get_system_info(_user: dict[str, Any] = Depends(get_current_user)) -> dict:
    init_db()
    seed_db()
    t0 = time.perf_counter()
    with get_connection() as conn:
        conn.execute("SELECT COUNT(*) FROM alumnos").fetchone()
    db_ms = round((time.perf_counter() - t0) * 1000, 2)

    if _user.get("rol") not in ADMIN_STAFF_ROLES:
        return {
            "ok": True,
            "sistema": "UniFlow · Sistema Universitario",
            "estado": "OPERATIVO",
            "db_latency_ms": db_ms,
            "api_android_ready": True,
            "conciliacion_spei_modo": "SIMULADA_DEMO",
            "constancias_catalogo": list(CONSTANCIA_TIPOS_VALIDOS),
        }

    llm = LocalLLM()
    ollama_ok = llm.is_available()
    modelos_raw = llm.list_local_models() if ollama_ok else []
    modelos = [
        {
            "name": m.get("name"),
            "size_gb": round(m.get("size", 0) / (1024**3), 2),
            "parameter_size": (m.get("details") or {}).get("parameter_size", ""),
            "quantization": (m.get("details") or {}).get("quantization_level", ""),
        }
        for m in modelos_raw
    ]
    instalados = {m.get("name") for m in modelos_raw if m.get("name")}
    catalogo_ligero = [
        {**item, "instalado": item["name"] in instalados}
        for item in LIGHTWEIGHT_MODEL_CATALOG
    ]
    benchmark_path = BASE_DIR / "benchmark_results.json"
    benchmark_data = None
    if benchmark_path.is_file():
        try:
            raw_bm = json.loads(benchmark_path.read_text(encoding="utf-8"))
            if isinstance(raw_bm, dict):
                raw_bm.pop("muestra_respuesta", None)
                if isinstance(raw_bm.get("modelos"), list):
                    for item in raw_bm["modelos"]:
                        if isinstance(item, dict):
                            item.pop("muestra_respuesta", None)
            benchmark_data = raw_bm
        except Exception:
            benchmark_data = None

    return {
        "sistema": "Sistema Universitario Cleanroom Multi-Agente",
        "hardware_objetivo": {
            "cpu": "Intel Core i5-9300H (8 hilos)",
            "ram_total": "24 GB DDR4",
            "gpu": "NVIDIA GeForce GTX 1650 (4 GB VRAM)",
        },
        "ollama_activo": ollama_ok,
        "jev_configurado": bool(os.getenv("TYPESAFE_API_KEY", "").strip()),
        "modelo_recomendado": DEFAULT_LOCAL_MODEL,
        "modelos_locales": modelos,
        "modelos_ligeros_recomendados": catalogo_ligero,
        "benchmark_modelos": benchmark_data,
        "db_motor": "SQLite WAL + Índices Relacionales",
        "db_latency_ms": db_ms,
        "api_android_ready": True,
        "conciliacion_spei_modo": "SIMULADA_DEMO",
        "constancias_catalogo": list(CONSTANCIA_TIPOS_VALIDOS),
    }


@app.post("/api/modelos/pull")
def descargar_modelo_ligero(
    payload: PullModelRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    require_staff(user, {"admin", "coordinacion"})
    modelo = payload.modelo.strip()
    if modelo not in ALLOWED_PULL_MODELS:
        raise HTTPException(
            status_code=400,
            detail=f"Modelo no permitido en lista blanca. Opciones: {sorted(ALLOWED_PULL_MODELS)}",
        )
    llm = LocalLLM()
    if not llm.is_available():
        raise HTTPException(status_code=503, detail="Ollama local no está activo en http://localhost:11434.")

    instalados = {m.get("name") for m in llm.list_local_models() if m.get("name")}
    if modelo in instalados:
        return {"ok": True, "modelo": modelo, "ya_instalado": True, "mensaje": f"{modelo} ya está listo en Ollama."}

    try:
        proc = subprocess.run(
            ["ollama", "pull", modelo],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "Error al descargar en Ollama").strip()
            raise HTTPException(status_code=502, detail=f"No se pudo descargar {modelo}: {err[:240]}")
        return {"ok": True, "modelo": modelo, "ya_instalado": False, "mensaje": f"{modelo} descargado correctamente."}
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=504,
            detail=f"La descarga de {modelo} superó 180s; puedes completarla en terminal con: ollama pull {modelo}",
        ) from exc


@app.get("/api/alumnos")
def listar_alumnos(user: dict[str, Any] = Depends(get_current_user)) -> dict:
    require_staff(user, ADMIN_STAFF_ROLES)
    alumnos = obtener_lista_alumnos()
    if user["rol"] == "finanzas":
        alumnos = [
            {k: v for k, v in al.items() if k not in {"promedio_general", "creditos_aprobados", "creditos_totales"}}
            for al in alumnos
        ]
    return {"alumnos": alumnos}


@app.get("/api/alumnos/{matricula}/resumen")
def resumen_alumno(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    resumen = obtener_resumen_alumno(mat)
    if not resumen:
        raise HTTPException(status_code=404, detail=f"Alumno {matricula} no encontrado.")
    return resumen


@app.get("/api/coordinacion/monitor")
def monitor_coordinacion(
    matricula: str = "UNI-2023-001",
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    require_staff(user, ADMIN_STAFF_ROLES)
    mat = normalizar_matricula(matricula)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {matricula} no encontrado.")
    return obtener_panel_coordinacion(mat)


@app.post("/api/pagos/spei")
def pagar_spei_en_linea(
    payload: PagoSpeiRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, payload.matricula, {"finanzas", "coordinacion", "admin"})
    data = ejecutar_pago_spei_db(
        matricula=mat,
        cuatrimestre=payload.cuatrimestre,
        monto=payload.monto,
        clave_rastreo_cep=payload.clave_rastreo_cep,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not data.get("ok"):
        status = int(data.get("http_status") or 400)
        raise HTTPException(status_code=status, detail=data.get("error", "Error al procesar pago SPEI."))
    registrar_bitacora(
        mat,
        _actor_area(user, "Finanzas SPEI"),
        "procesar_pago_spei_en_linea",
        f"Cuatrimestre {payload.cuatrimestre} conciliado (demo) con CEP {data.get('clave_rastreo_cep', '')} por ${data.get('monto_pagado_mxn', 0):,.2f} MXN.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return data


@app.post("/api/servicio-social/actualizar")
def actualizar_servicio_social(
    payload: ServicioSocialRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, payload.matricula, {"control_escolar", "coordinacion", "admin"})
    if user["rol"] == "alumno" and payload.accion not in {"consultar", "reportar_horas"}:
        raise HTTPException(status_code=403, detail="Como alumno solo puedes consultar o reportar horas de Servicio Social.")
    data = ejecutar_servicio_social_db(
        matricula=mat,
        accion=payload.accion,
        horas_agregar=payload.horas_agregar,
        actividad=payload.actividad,
        evidencia_id=payload.evidencia_id,
        observaciones=payload.observaciones,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
        reporte_id=payload.reporte_id,
    )
    if not data.get("ok"):
        status = int(data.get("http_status") or 400)
        raise HTTPException(status_code=status, detail=data.get("error", "Error al actualizar servicio social."))
    if payload.accion != "consultar":
        registrar_bitacora(
            mat,
            _actor_area(user, "Servicio Social"),
            "gestionar_servicio_social_digital",
            f"Acción '{payload.accion}' ejecutada por {user['username']} ({user['rol']}).",
            actor_usuario=user["username"],
            actor_rol=user["rol"],
            folio_documento=data.get("folio_liberacion"),
        )
    if payload.accion == "liberar" and data.get("ok"):
        pdf_path, pdf_url = generar_pdf_servicio_social(mat, emisor=user["username"])
        data["comprobante_pdf_url"] = pdf_url
        data["hash_sha256"] = _sha256_archivo(pdf_path)
        if data.get("folio_liberacion"):
            data["verificacion_url"] = f"/api/verificar/{data['folio_liberacion']}"
    return data


@app.post("/api/servicio-social/registrar-personal")
async def registrar_horas_servicio_social_personal(
    matricula: str = Form(...),
    horas: int = Form(...),
    actividad: str = Form(...),
    observaciones: str = Form(""),
    validar_directamente: bool = Form(True),
    evidencia_id: int | None = Form(None),
    archivo: UploadFile | None = File(None),
    user: dict[str, Any] = Depends(require_roles_dep("control_escolar", "coordinacion", "admin")),
) -> dict[str, Any]:
    mat = normalizar_matricula(matricula)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {matricula} no encontrado.")
    ev_id = evidencia_id
    if archivo is not None and (archivo.filename or "").strip():
        cap = await _validar_y_guardar_captura_imagen(
            matricula=mat,
            tipo_documento="Evidencia Servicio Social",
            notas=f"Bitácora adjunta al registrar horas ({user['username']})",
            checklist_tipo="",
            archivo=archivo,
            user=user,
        )
        ev_id = int(cap["id"])
    if ev_id is None:
        raise HTTPException(
            status_code=400,
            detail="Falta evidencia documental: adjunta una fotografía o captura de la bitácora firmada (PNG, JPG o WEBP) antes de registrar las horas.",
        )
    res = registrar_horas_personal_db(
        matricula=mat,
        horas=horas,
        actividad=actividad,
        evidencia_id=ev_id,
        observaciones=observaciones,
        validar_directamente=validar_directamente,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 400), detail=res.get("error", "No se pudieron registrar las horas."))
    return res


@app.post("/api/titulacion/solicitar")
def solicitar_titulacion(
    payload: TitulacionSolicitarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, payload.matricula, {"control_escolar", "coordinacion", "admin"})
    res = solicitar_titulacion_db(
        matricula=mat,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=int(res.get("http_status") or 400),
            detail={"mensaje": res.get("error", "No cumple requisitos"), "faltantes": res.get("faltantes", [])},
        )
    return res


@app.post("/api/titulacion/ejecutar")
def ejecutar_titulacion(
    payload: TitulacionRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, payload.matricula, {"control_escolar", "coordinacion", "admin"})
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {payload.matricula} no encontrado.")
    data = ejecutar_titulacion_db(
        matricula=mat,
        solo_consultar=payload.solo_consultar,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not data.get("ok") and int(data.get("http_status") or 200) >= 400:
        raise HTTPException(
            status_code=int(data["http_status"]),
            detail={
                "mensaje": data.get("mensaje") or data.get("error") or "El alumno no cumple los requisitos de egreso/titulación.",
                "faltantes": data.get("faltantes", []),
                "estado": data.get("estado"),
            },
        )
    if not payload.solo_consultar and data.get("ok"):
        generar_pdf_titulacion(mat, emisor=user["username"])
    return data


@app.post("/api/constancias/solicitar")
def solicitar_constancia(
    payload: ConstanciaRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, payload.matricula, {"control_escolar", "coordinacion", "admin"})
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    try:
        titulo = normalizar_tipo_constancia(payload.tipo)
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    fecha = datetime.now().strftime("%d/%m/%Y")
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    folio = f"CONST-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"

    with get_connection() as conn:
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        est_acad = al_row["estado_academico"] if al_row else "ACTIVO"
        if est_acad == "BAJA_DEFINITIVA":
            raise HTTPException(
                status_code=409,
                detail=f"No se puede emitir '{titulo}' mientras el alumno se encuentre en BAJA_DEFINITIVA.",
            )
        if est_acad == "BAJA_TEMPORAL" and titulo in {
            "CONSTANCIA DE ESTUDIOS DIGITAL",
            "CONSTANCIA PARA BECA ACADÉMICA",
        }:
            raise HTTPException(
                status_code=409,
                detail=f"No se puede emitir '{titulo}' mientras el alumno se encuentre en {est_acad}.",
            )
        if titulo == "CONSTANCIA DE NO ADEUDO":
            adeudo_info = calcular_adeudo_neto(mat, conn)
            if not adeudo_info["conceptos"] or adeudo_info["cantidad_pendientes"] > 0 or adeudo_info["adeudo_total_neto"] > 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"No se puede emitir Constancia de No Adeudo: el alumno presenta adeudo neto pendiente (${adeudo_info['adeudo_total_neto']:,.2f} MXN).",
                )

        cur = conn.execute(
            """
            INSERT INTO constancias_solicitudes (
                matricula, fecha, titulo, costo, estado, folio, emisor, creado_en, actualizado_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mat, fecha, titulo, 0.0, "SOLICITADA", folio, user["username"], ahora, ahora),
        )
        new_id = cur.lastrowid

    registrar_bitacora(
        mat,
        _actor_area(user, "Control Escolar"),
        "constancia_digital",
        f"Solicitud de '{titulo}' registrada con folio {folio} (en espera de revisión de Control Escolar).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
        folio_documento=folio,
    )
    return {
        "ok": True,
        "id": new_id,
        "folio": folio,
        "hash_sha256": "",
        "version": 1,
        "fecha": fecha,
        "titulo": titulo,
        "costo": 0.0,
        "estado": "SOLICITADA",
        "comprobante_pdf_url": None,
        "verificacion_url": f"/api/verificar/{folio}",
        "mensaje": "Solicitud enviada. Primero la revisa Control Escolar y después pasa a firma electrónica de Rectoría.",
    }


@app.post("/api/constancias/{constancia_id}/revisar")
def revisar_constancia(
    constancia_id: int,
    payload: RevisarConstanciaRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_roles_dep("control_escolar", "coordinacion", "admin")),
) -> dict[str, Any]:
    idem_key = request.headers.get("Idempotency-Key") or request.headers.get("X-Idempotency-Key") or ""
    if idem_key:
        cached = buscar_idempotencia(idem_key, user["username"], f"/api/constancias/{constancia_id}/revisar")
        if cached:
            return cached["body"]
    res = revisar_constancia_db(
        constancia_id=constancia_id,
        decision=payload.decision,
        observaciones=payload.observaciones,
        motivo_rechazo=payload.motivo,
        actor_usuario=user["username"],
        actor_nombre=user["nombre"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 404), detail=res.get("error", "No encontrada."))
    if idem_key:
        guardar_idempotencia(idem_key, user["username"], f"/api/constancias/{constancia_id}/revisar", 200, res)
    return res


@app.post("/api/constancias/{constancia_id}/firmar")
def firmar_constancia(
    constancia_id: int,
    payload: FirmarConstanciaRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_roles_dep("rectoria", "admin")),
) -> dict[str, Any]:
    idem_key = request.headers.get("Idempotency-Key") or request.headers.get("X-Idempotency-Key") or ""
    if idem_key:
        cached = buscar_idempotencia(idem_key, user["username"], f"/api/constancias/{constancia_id}/firmar")
        if cached:
            return cached["body"]
    res = firmar_constancia_db(
        constancia_id=constancia_id,
        decision=payload.decision,
        observaciones=payload.observaciones,
        motivo_rechazo=payload.motivo,
        actor_usuario=user["username"],
        actor_nombre=user["nombre"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 404), detail=res.get("error", "No encontrada."))
    if idem_key:
        guardar_idempotencia(idem_key, user["username"], f"/api/constancias/{constancia_id}/firmar", 200, res)
    return res


@app.post("/api/titulacion/{matricula}/firmar")
def firmar_titulacion(
    matricula: str,
    payload: FirmarTitulacionRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_roles_dep("rectoria", "admin")),
) -> dict[str, Any]:
    idem_key = request.headers.get("Idempotency-Key") or request.headers.get("X-Idempotency-Key") or ""
    if idem_key:
        cached = buscar_idempotencia(idem_key, user["username"], f"/api/titulacion/{matricula}/firmar")
        if cached:
            return cached["body"]
    res = firmar_titulacion_db(
        matricula=matricula,
        decision=payload.decision,
        motivo_rechazo=payload.motivo,
        actor_usuario=user["username"],
        actor_nombre=user["nombre"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 404), detail=res.get("error", "No encontrado."))
    if idem_key:
        guardar_idempotencia(idem_key, user["username"], f"/api/titulacion/{matricula}/firmar", 200, res)
    return res


@app.get("/api/bandeja")
def bandeja_pendientes(
    q: str = Query(default="", max_length=80),
    tipo: str = Query(default="", max_length=40),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, STAFF_ROLES)
    return obtener_bandeja_pendientes(rol=user["rol"], q=q, tipo=tipo)


@app.get("/api/novedades")
def novedades_tiempo_real(
    desde: str | None = Query(default=None, max_length=40),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return obtener_novedades_rol(
        rol=user["rol"],
        matricula_usuario=user.get("matricula"),
        desde=desde,
    )


@app.get("/api/comprobantes/boleta/{matricula}")
def descargar_boleta_pdf(
    matricula: str,
    cuatrimestre: int | None = Query(default=None, ge=1, le=12),
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    mat = require_matricula_access(user, matricula, STAFF_ROLES)
    try:
        pdf_path, _ = generar_pdf_boleta(mat, cuatrimestre, emisor=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/api/comprobantes/pago/{matricula}/{cuatrimestre}")
def descargar_pago_pdf(
    matricula: str,
    cuatrimestre: int,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    if cuatrimestre < 0 or cuatrimestre > 12:
        raise HTTPException(status_code=422, detail="El cuatrimestre debe estar entre 0 (estado completo) y 12.")
    try:
        pdf_path, _ = generar_pdf_pago_spei(mat, cuatrimestre, emisor=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/api/comprobantes/extraordinario/{extra_id}")
def descargar_extraordinario_pdf(
    extra_id: int,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    with get_connection() as conn:
        row = conn.execute("SELECT matricula FROM examenes_extraordinarios WHERE id = ?", (extra_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Extraordinario {extra_id} no encontrado.")
    require_matricula_access(user, row["matricula"], ADMIN_STAFF_ROLES)
    try:
        pdf_path, _ = generar_pdf_extraordinario(extra_id, emisor=user["username"])
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/api/comprobantes/servicio-social/{matricula}")
def descargar_servicio_social_pdf(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    try:
        pdf_path, _ = generar_pdf_servicio_social(mat, emisor=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/api/comprobantes/titulacion/{matricula}")
def descargar_titulacion_pdf(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES | {"rectoria"})
    try:
        pdf_path, _ = generar_pdf_titulacion(mat, emisor=user["username"])
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/api/comprobantes/constancia/{matricula}")
def descargar_constancia_pdf(
    matricula: str,
    constancia_id: int | None = None,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES | {"rectoria"})
    try:
        pdf_path, _ = generar_pdf_constancia_estudios(mat, constancia_id)
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/comprobantes/{filename}", include_in_schema=False)
def descargar_comprobante_directo(
    filename: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    comp_dir = get_comprobantes_dir().resolve()
    safe_name = Path(filename).name
    target = (comp_dir / safe_name).resolve()
    if target.parent != comp_dir or not target.is_file():
        raise HTTPException(status_code=404, detail="Comprobante no encontrado.")

    with get_connection() as conn:
        doc_row = conn.execute(
            "SELECT matricula FROM documentos_emitidos WHERE archivo_pdf = ? ORDER BY id DESC LIMIT 1",
            (safe_name,),
        ).fetchone()
    if doc_row:
        require_matricula_access(user, doc_row["matricula"], ADMIN_STAFF_ROLES)
    elif user["rol"] == "alumno":
        own_mat = normalizar_matricula(user.get("matricula") or "")
        if own_mat not in safe_name.upper():
            raise HTTPException(status_code=403, detail="Acceso denegado a comprobante ajeno.")
    else:
        require_staff(user, ADMIN_STAFF_ROLES)
    return FileResponse(str(target), media_type="application/pdf", filename=safe_name)


@app.get("/capturas/{filename}", include_in_schema=False)
def descargar_captura_directa(
    filename: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> FileResponse:
    cap_dir = CAPTURAS_DIR.resolve()
    safe_name = Path(filename).name
    target = (cap_dir / safe_name).resolve()
    if target.parent != cap_dir or not target.is_file():
        raise HTTPException(status_code=404, detail="Captura no encontrada.")
    with get_connection() as conn:
        cap_row = conn.execute(
            "SELECT matricula FROM capturas_referencia WHERE nombre_archivo = ?",
            (safe_name,),
        ).fetchone()
    if cap_row:
        require_matricula_access(user, cap_row["matricula"], ADMIN_STAFF_ROLES)
    else:
        require_staff(user, ADMIN_STAFF_ROLES)
    return FileResponse(str(target))


@app.post("/api/agentes/chat")
def chat_agentes(
    payload: AgenteChatRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, payload.matricula, STAFF_ROLES)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    return despachar_consulta_agente(
        matricula=mat,
        mensaje_usuario=payload.mensaje,
        modelo=payload.modelo,
        agente_forzado=payload.agente,
        es_personal=user["es_personal"],
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )


def _trocear_texto(texto: str, palabras_por_bloque: int = 4) -> list[str]:
    """Divide un texto en bloques pequeños para simular la escritura en el stream."""
    palabras = (texto or "").split(" ")
    bloques: list[str] = []
    for i in range(0, len(palabras), palabras_por_bloque):
        bloque = " ".join(palabras[i : i + palabras_por_bloque])
        bloques.append(bloque + (" " if i + palabras_por_bloque < len(palabras) else ""))
    return bloques


@app.post("/api/chat/stream")
async def chat_agentes_stream(
    payload: AgenteChatRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    """Chat con Server-Sent Events: emite `paso` (progreso de agentes) y `token` (respuesta)."""
    mat = require_matricula_access(user, payload.matricula, STAFF_ROLES)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")

    async def _generar():
        def _sse(evento: str, data: dict[str, Any]) -> str:
            return f"event: {evento}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        # Comentario/latido inicial: fuerza a proxies (Cloudflare/nginx) a vaciar buffers
        # y entregar el stream desde el primer byte, para que no se vea "de golpe".
        yield ": uniflow-stream\n\n"

        # Respuesta inmediata: el primer paso sale antes de la inferencia del modelo.
        yield _sse("paso", {"paso": "Coordinador recibe la consulta y clasifica la intención."})

        resultado = await asyncio.to_thread(
            despachar_consulta_agente,
            matricula=mat,
            mensaje_usuario=payload.mensaje,
            modelo=payload.modelo,
            agente_forzado=payload.agente,
            es_personal=user["es_personal"],
            actor_usuario=user["username"],
            actor_rol=user["rol"],
        )

        for paso in resultado.get("traza", [])[1:]:
            yield _sse("paso", {"paso": paso})

        for bloque in _trocear_texto(resultado.get("respuesta", "")):
            yield _sse("token", {"token": bloque})

        yield _sse(
            "fin",
            {
                "respuesta": resultado.get("respuesta", ""),
                "agente": resultado.get("agente"),
                "ruta": resultado.get("ruta"),
                "latencia_ms": resultado.get("latencia_ms"),
                "comprobante_pdf_url": resultado.get("comprobante_pdf_url"),
                "accion_pendiente": resultado.get("accion_pendiente"),
                "fuentes": resultado.get("fuentes", []),
            },
        )

    return StreamingResponse(
        _generar(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/ia/estado")
def estado_ia(_user: dict[str, Any] = Depends(get_current_user)) -> dict:
    """Estado del motor de IA local (Ollama/Bonsai) y del motor externo Jev."""
    llm = LocalLLM()
    ollama_ok = llm.is_available()
    modelo_cargado = False
    if ollama_ok:
        modelos = llm.list_local_models()
        instalados = {m.get("name") for m in modelos if m.get("name")}
        modelo_cargado = DEFAULT_LOCAL_MODEL in instalados

    jev_info = estado_jev()
    jev = "activo" if jev_info.get("disponible") else "no disponible (usando clasificador local)"
    # Jev recibe únicamente el texto de la pregunta y la lista de agentes posibles (nunca datos del alumno).
    hay_llamadas_externas = bool(jev_habilitado() and jev_info.get("disponible"))

    return {
        "modelo": DEFAULT_LOCAL_MODEL,
        "ollama_ok": ollama_ok,
        "modelo_cargado": modelo_cargado,
        "jev": jev,
        "jev_detalle": jev_info.get("detalle", ""),
        "jev_alcance": "Jev solo recibe la pregunta y los agentes posibles (sin matrícula, nombre, montos ni estado del alumno).",
        "jev_solo_pregunta": True,
        "100 % local": not hay_llamadas_externas,
    }


@app.post("/api/agentes/crew-auditoria")
def crew_auditoria(
    payload: CrewAuditoriaRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, payload.matricula, ADMIN_STAFF_ROLES)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    if user.get("rol") == "alumno":
        ahora_ts = time.time()
        recientes = [t for t in _CREW_RATE_WINDOW.get(mat, []) if ahora_ts - t < 900.0]
        if len(recientes) >= 5:
            raise HTTPException(
                status_code=429,
                detail="Límite de auditorías automáticas alcanzado para alumno (máximo 5 cada 15 minutos).",
                headers={"Retry-After": "900"},
            )
        recientes.append(ahora_ts)
        _CREW_RATE_WINDOW[mat] = recientes
    return ejecutar_crew_auditoria_completa(matricula=mat, modelo=payload.modelo)


async def _validar_y_guardar_captura_imagen(
    *,
    matricula: str,
    tipo_documento: str,
    notas: str,
    checklist_tipo: str,
    archivo: UploadFile,
    user: dict[str, Any],
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, {"control_escolar", "coordinacion", "admin"})
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")

    if len(notas or "") > 500:
        raise HTTPException(status_code=400, detail="Las notas no pueden superar 500 caracteres.")
    tipo_clean = (tipo_documento or "Evidencia").strip()[:60]
    checklist_clean = (checklist_tipo or "").strip().upper()
    matched_doc_code: str | None = None
    if checklist_clean:
        for doc_code, doc_label in EXPEDIENTE_DOC_CATALOGO:
            if checklist_clean in {doc_code, doc_label.upper()}:
                matched_doc_code = doc_code
                break
        if matched_doc_code is None:
            valid_codes = [c for c, _ in EXPEDIENTE_DOC_CATALOGO]
            raise HTTPException(
                status_code=400,
                detail=f"checklist_tipo inválido '{checklist_tipo}'. Opciones válidas: {', '.join(valid_codes)}.",
            )

    orig_name = Path(archivo.filename or "captura.png").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Formato no permitido ({ext}). Usa PNG, JPG, JPEG o WEBP.",
        )

    safe_stem = re.sub(r"[^a-zA-Z0-9_-]", "_", Path(orig_name).stem)[:40]
    final_name = f"{mat}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}_{safe_stem}{ext}"
    dest = (CAPTURAS_DIR / final_name).resolve()
    if CAPTURAS_DIR.resolve() not in dest.parents:
        raise HTTPException(status_code=400, detail="Ruta de archivo inválida.")

    contenido = await archivo.read()
    if len(contenido) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="El archivo supera el límite máximo permitido de 5 MB.")
    es_png = ext == ".png" and contenido.startswith(b"\x89PNG\r\n\x1a\n")
    es_jpg = ext in {".jpg", ".jpeg"} and contenido.startswith(b"\xff\xd8\xff")
    es_webp = ext == ".webp" and len(contenido) >= 12 and contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP"
    if not (es_png or es_jpg or es_webp):
        raise HTTPException(status_code=400, detail="El contenido del archivo no corresponde a una imagen válida.")

    fmt_decode = "png" if ext == ".png" else ("jpeg" if ext in {".jpg", ".jpeg"} else "webp")
    try:
        img_doc = pymupdf.open(stream=contenido, filetype=fmt_decode)
        if len(img_doc) < 1:
            raise ValueError("Imagen sin páginas")
        pix = img_doc[0].get_pixmap()
        if pix.width <= 0 or pix.height <= 0:
            raise ValueError("Dimensiones de imagen inválidas")
        img_doc.close()
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="El archivo de imagen está corrupto o no se pudo decodificar.",
        ) from exc

    dest.write_bytes(contenido)

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO capturas_referencia (timestamp, matricula, nombre_archivo, tipo_documento, notas)
            VALUES (?, ?, ?, ?, ?)
            """,
            (ahora, mat, final_name, tipo_clean, notas.strip()),
        )
        new_cap_id = cur.lastrowid
        target_doc = matched_doc_code or tipo_clean.upper()
        for doc_code, doc_label in EXPEDIENTE_DOC_CATALOGO:
            if target_doc in {doc_code, doc_label.upper()}:
                conn.execute(
                    """
                    UPDATE expediente_documentos
                    SET captura_id = ?, estado = 'EN_REVISION', actualizado_en = ?
                    WHERE matricula = ? AND tipo_documento = ?
                    """,
                    (new_cap_id, ahora, mat, doc_code),
                )
                break

    registrar_bitacora(
        mat,
        _actor_area(user, "Control Documental"),
        "captura_referencia_subida",
        f"Captura #{new_cap_id} '{final_name}' ({tipo_clean}) archivada.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": new_cap_id,
        "matricula": mat,
        "nombre_archivo": final_name,
        "url": f"/capturas/{final_name}",
        "tipo_documento": tipo_clean,
        "checklist_tipo_vinculado": matched_doc_code,
    }


@app.post("/api/capturas/subir")
async def subir_captura(
    matricula: str = Form(...),
    tipo_documento: str = Form("Evidencia"),
    notas: str = Form(""),
    checklist_tipo: str = Form(""),
    archivo: UploadFile = File(...),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    return await _validar_y_guardar_captura_imagen(
        matricula=matricula,
        tipo_documento=tipo_documento,
        notas=notas,
        checklist_tipo=checklist_tipo,
        archivo=archivo,
        user=user,
    )


@app.get("/api/capturas/{matricula}")
def listar_capturas(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM capturas_referencia WHERE matricula = ? ORDER BY id DESC",
            (mat,),
        ).fetchall()
    return {
        "matricula": mat,
        "capturas": [
            {**dict(r), "url": f"/capturas/{r['nombre_archivo']}"}
            for r in rows
        ],
    }


@app.post("/api/reset-demo")
def reset_demo(user: dict[str, Any] = Depends(get_current_user)) -> dict:
    require_staff(user, {"admin", "coordinacion", "control_escolar"})
    reset_db()
    return {"ok": True, "mensaje": "Base de datos reiniciada al estado inicial de demostración."}


@app.get("/api/db/explorer")
def explorar_base_datos(
    tabla: str = "alumnos",
    sql: str | None = None,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    require_staff(user, {"admin", "coordinacion"})
    return obtener_estado_bd(tabla=tabla, sql_query=sql)


@app.post("/api/db/pagos/toggle")
def toggle_pago_db(
    payload: TogglePagoDbRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    try:
        res_tog = actualizar_estado_pago_db(
            matricula=payload.matricula,
            cuatrimestre=payload.cuatrimestre,
            nuevo_estado=payload.estado,
            actor_usuario=user["username"],
            actor_rol=user["rol"],
        )
        if res_tog.get("estado") == "PAGADO_CONCILIADO":
            generar_pdf_pago_spei(res_tog["matricula"], int(res_tog["cuatrimestre"]), emisor=user["username"])
        return res_tog
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/db/alumnos/crear", dependencies=[Depends(require_roles_dep("control_escolar", "coordinacion", "admin"))])
def crear_alumno_en_db(
    payload: CrearAlumnoDbRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    try:
        return crear_alumno_db(
            matricula=payload.matricula,
            nombre=payload.nombre,
            carrera=payload.carrera,
            cuatrimestre_actual=payload.cuatrimestre_actual,
            plantel=payload.plantel,
            turno=payload.turno,
            nip=payload.nip,
            generar_nip=payload.generar_nip,
            actor_usuario=user["username"],
            actor_rol=user["rol"],
        )
    except DuplicateMatriculaError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/alumnos/{matricula}/editar")
def editar_alumno(
    matricula: str,
    payload: EditarAlumnoRequest,
    user: dict[str, Any] = Depends(require_roles_dep("control_escolar", "coordinacion", "admin")),
) -> dict[str, Any]:
    res = editar_alumno_db(
        matricula=matricula,
        nombre=payload.nombre,
        carrera=payload.carrera,
        plantel=payload.plantel,
        turno=payload.turno,
        motivo=payload.motivo,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 404), detail=res.get("error", "Alumno no encontrado."))
    return res


@app.post("/api/alumnos/{matricula}/restablecer-nip")
def restablecer_nip(
    matricula: str,
    payload: RestablecerNipRequest,
    user: dict[str, Any] = Depends(require_roles_dep("control_escolar", "coordinacion", "admin")),
) -> dict[str, Any]:
    res = restablecer_nip_db(
        matricula=matricula,
        nuevo_nip=payload.nuevo_nip,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 404), detail=res.get("error", "Alumno no encontrado."))
    return res
