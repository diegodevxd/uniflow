"""
comprobantes_pdf.py — Generador de Comprobantes Oficiales del Sistema Universitario en PDF Real (PyMuPDF).

Cada documento oficial emitido se registra en `documentos_emitidos` con folio único,
hash SHA-256 y código QR que apunta a la página pública `/verificar/{folio}`.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import uuid
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from typing import Any

import pymupdf

from database import (
    ESTADOS_PAGO_SALDADO,
    ConflictError,
    calcular_adeudo_neto,
    calcular_detalle_pago,
    enriquecer_boletas_con_extraordinarios,
    get_connection,
    init_db,
    normalizar_matricula,
    obtener_horario_dinamico,
    registrar_documento_emitido,
    seed_db,
)


# Base pública de verificación: se resuelve por (1) UNIFLOW_VERIFY_BASE_URL, (2) el
# contexto de la petición que emite el documento (detrás de Cloudflare se usa
# X-Forwarded-Proto/X-Forwarded-Host) y (3) localhost como último recurso.
_VERIFY_BASE_CTX: ContextVar[str] = ContextVar("uniflow_verify_base", default="")


def configurar_base_verificacion(base: str) -> None:
    """Fija la base pública de verificación para la petición actual (QR de los PDFs)."""
    _VERIFY_BASE_CTX.set((base or "").strip().rstrip("/"))


def _base_verificacion() -> str:
    base = os.getenv("UNIFLOW_VERIFY_BASE_URL", "").strip().rstrip("/")
    if base:
        return base
    ctx = _VERIFY_BASE_CTX.get().strip().rstrip("/")
    if ctx:
        return ctx
    return "http://localhost:8000"


def _sha256_archivo(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _contenido_hash_dict(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _buscar_documento_inmutable(folio: str) -> tuple[Path, str] | None:
    """Devuelve el PDF existente en disco para un folio oficial solo si su SHA-256 coincide con BD."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT archivo_pdf, hash_sha256 FROM documentos_emitidos WHERE folio = ?",
            (folio,),
        ).fetchone()
    if not row:
        return None
    dest = (get_comprobantes_dir().resolve() / Path(row["archivo_pdf"]).name).resolve()
    if dest.is_file() and _sha256_archivo(dest) == (row["hash_sha256"] or ""):
        return dest, f"/comprobantes/{dest.name}"
    return None


def _buscar_vigente_sin_cambios(mat: str, tipo: str, subtipo: str, contenido_hash: str) -> tuple[Path, str] | None:
    """Reutiliza el folio VIGENTE solo si la instantánea de datos (`contenido_hash`) no ha cambiado."""
    with get_connection() as conn:
        doc_prev = conn.execute(
            """
            SELECT folio, contenido_hash
            FROM documentos_emitidos
            WHERE matricula = ? AND tipo = ? AND subtipo = ? AND estado = 'VIGENTE'
            ORDER BY id DESC LIMIT 1
            """,
            (mat, tipo, subtipo),
        ).fetchone()
    if not doc_prev or (doc_prev["contenido_hash"] or "") != contenido_hash:
        return None
    return _buscar_documento_inmutable(doc_prev["folio"])

BASE_DIR = Path(__file__).resolve().parent


def get_comprobantes_dir() -> Path:
    env_dir = os.getenv("UNIFLOW_COMPROBANTES_DIR")
    d = Path(env_dir) if env_dir else (BASE_DIR / "comprobantes_generados")
    d.mkdir(parents=True, exist_ok=True)
    return d


NAVY = (30 / 255, 58 / 255, 138 / 255)
LIME = (56 / 255, 189 / 255, 248 / 255)
LIME_DARK = (2 / 255, 132 / 255, 199 / 255)
SOFT_BG = (243 / 255, 245 / 255, 248 / 255)
TEXT_DARK = (22 / 255, 36 / 255, 59 / 255)
TEXT_MUTED = (90 / 255, 103 / 255, 122 / 255)
GREEN_OK = (21 / 255, 128 / 255, 61 / 255)
WHITE = (1.0, 1.0, 1.0)


def _generar_qr_png(url_verificacion: str) -> bytes | None:
    """Genera un PNG de código QR usando `qrencode` si está disponible en el sistema."""
    try:
        proc = subprocess.run(
            ["qrencode", "-t", "PNG", "-m", "1", "-s", "3", "-o", "-", url_verificacion],
            capture_output=True,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.startswith(b"\x89PNG"):
            return proc.stdout
    except Exception:
        return None
    return None


def _crear_documento_base(
    titulo_doc: str,
    subtitulo: str,
    alumno: dict[str, Any],
) -> tuple[pymupdf.Document, pymupdf.Page, float]:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4

    page.draw_rect(pymupdf.Rect(0, 0, 595, 92), color=NAVY, fill=NAVY)
    page.draw_rect(pymupdf.Rect(0, 92, 595, 98), color=LIME, fill=LIME)

    page.insert_text((36, 36), "UNIFLOW · SISTEMA UNIVERSITARIO", fontsize=16.5, fontname="helv", color=WHITE)
    page.insert_text(
        (36, 54),
        "DIRECCIÓN GENERAL DE SERVICIOS ESCOLARES · CAMPUS DIGITAL",
        fontsize=8.5,
        fontname="helv",
        color=(0.82, 0.87, 0.94),
    )
    page.insert_text((36, 76), titulo_doc.upper()[:56], fontsize=12.5, fontname="helv", color=LIME)

    page.insert_text((430, 36), "SISTEMA DIGITAL", fontsize=9, fontname="helv", color=LIME)
    page.insert_text((430, 50), subtitulo[:28], fontsize=8.5, fontname="helv", color=WHITE)

    card_rect = pymupdf.Rect(36, 114, 559, 198)
    page.draw_rect(card_rect, color=(0.85, 0.88, 0.92), fill=SOFT_BG, width=1)
    page.insert_text((48, 134), f"ALUMNO: {str(alumno['nombre'])[:62]}", fontsize=10.5, fontname="helv", color=TEXT_DARK)
    page.insert_text((48, 152), f"MATRÍCULA: {alumno['matricula']}", fontsize=9.5, fontname="helv", color=TEXT_DARK)
    page.insert_text((260, 152), f"GRADO: {alumno['cuatrimestre_actual']}° CUATRIMESTRE", fontsize=9.5, fontname="helv", color=TEXT_DARK)
    page.insert_text((48, 170), f"CARRERA: {str(alumno['carrera'])[:62]}", fontsize=9.5, fontname="helv", color=TEXT_DARK)
    page.insert_text((48, 187), f"PLANTEL / MODALIDAD: {str(alumno['plantel'])[:28]} · {str(alumno['modalidad'])[:42]}", fontsize=8.5, fontname="helv", color=TEXT_MUTED)

    return doc, page, 222.0


def _agregar_sello_footer(
    page: pymupdf.Page,
    folio: str,
    agente_emisor: str,
    verificable: bool = True,
) -> None:
    ahora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    box = pymupdf.Rect(36, 732, 559, 808)
    page.draw_rect(box, color=NAVY, fill=SOFT_BG, width=1.2)
    base_url = _base_verificacion()
    verify_url = f"{base_url}/verificar/{folio}"

    qr_bytes = _generar_qr_png(verify_url) if verificable else None
    text_right = 478 if qr_bytes else 550
    if qr_bytes:
        page.insert_image(pymupdf.Rect(486, 738, 552, 804), stream=qr_bytes)

    label_folio = "FOLIO VERIFICADO" if verificable else "FOLIO INFORMATIVO (NO OFICIAL)"
    page.insert_text((48, 750), f"SELLO DIGITAL UNIVERSITARIO · {label_folio}: {folio}", fontsize=8.8, fontname="helv", color=NAVY)
    page.insert_text((48, 767), f"Emitido por: {agente_emisor[:60]}", fontsize=8.2, fontname="helv", color=TEXT_MUTED)
    if verificable:
        page.insert_text((48, 783), f"Verificación pública: /verificar/{folio}", fontsize=7.8, fontname="helv", color=LIME_DARK)
    else:
        page.insert_text((48, 783), "Documento informativo en proceso; aún no constituye liberación oficial.", fontsize=7.8, fontname="helv", color=(0.7, 0.3, 0.05))
    page.insert_text((48, 798), f"Fecha de emisión: {ahora}"[:text_right], fontsize=7.8, fontname="helv", color=GREEN_OK if verificable else TEXT_MUTED)


def _guardar_pdf(doc: pymupdf.Document, filename: str) -> tuple[Path, str]:
    comp_dir = get_comprobantes_dir().resolve()
    safe_name = Path(filename).name
    dest = (comp_dir / safe_name).resolve()
    if dest.parent != comp_dir:
        doc.close()
        raise ValueError("Ruta de comprobante inválida.")
    tmp_dest = comp_dir / f".tmp_{os.getpid()}_{safe_name}"
    doc.save(str(tmp_dest))
    doc.close()
    os.replace(str(tmp_dest), str(dest))
    return dest, f"/comprobantes/{safe_name}"


def _obtener_alumno(matricula: str) -> dict[str, Any]:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
    if not row:
        raise ValueError(f"Alumno {mat} no encontrado")
    return dict(row)


def generar_pdf_boleta(
    matricula: str,
    cuatrimestre: int | None = None,
    emisor: str = "Control Escolar",
) -> tuple[Path, str]:
    """Agente 1 (Control Escolar): Genera PDF oficial de Boleta de Calificaciones versionado."""
    if cuatrimestre is not None and int(cuatrimestre) <= 0:
        raise ValueError("El cuatrimestre debe ser un número mayor a 0 (1..12).")

    alumno = _obtener_alumno(matricula)
    mat = alumno["matricula"]
    cuatri_solicitado = int(cuatrimestre) if cuatrimestre is not None else 0
    cuatri = cuatri_solicitado if cuatri_solicitado > 0 else int(alumno["cuatrimestre_actual"])

    with get_connection() as conn:
        materias_raw = [
            dict(r)
            for r in conn.execute(
                "SELECT id, clave_materia, materia, calificacion, creditos, estado, profesor "
                "FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? ORDER BY id",
                (mat, cuatri),
            ).fetchall()
        ]
        if cuatri_solicitado > 0 and not materias_raw:
            raise ValueError(f"No existen materias registradas para {mat} en el cuatrimestre {cuatri_solicitado}.")
        titulo_boleta = f"Boleta Oficial · {cuatri}° Cuatrimestre"
        if not materias_raw:
            materias_raw = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, cuatrimestre, clave_materia, materia, calificacion, creditos, estado, profesor "
                    "FROM boletas_kardex WHERE matricula = ? ORDER BY cuatrimestre DESC, id",
                    (mat,),
                ).fetchall()
            ]
            if not materias_raw:
                raise ValueError(f"El alumno {mat} aún no tiene materias registradas en su kárdex.")
            cuatri_max = int(materias_raw[0]["cuatrimestre"])
            materias_raw = [m for m in materias_raw if int(m["cuatrimestre"]) == cuatri_max]
            cuatri = cuatri_max
            titulo_boleta = f"Boleta Oficial · {cuatri}° Cuatrimestre"
        materias = enriquecer_boletas_con_extraordinarios(conn, mat, materias_raw)

    subtipo_boleta = f"Boleta {cuatri}° Cuatrimestre"
    horario_al = obtener_horario_dinamico(mat, cuatrimestre=cuatri)
    alumno_vista = dict(alumno)
    alumno_vista["cuatrimestre_actual"] = cuatri
    if horario_al:
        if horario_al.get("plantel"):
            alumno_vista["plantel"] = horario_al["plantel"]
        if horario_al.get("modalidad"):
            alumno_vista["modalidad"] = horario_al["modalidad"]

    c_hash = _contenido_hash_dict(
        {
            "cuatri": cuatri,
            "promedio": float(alumno["promedio_general"]),
            "creditos": int(alumno["creditos_aprobados"]),
            "estado_academico": alumno.get("estado_academico"),
            "grupo_snapshot": (
                horario_al.get("grupo"),
                horario_al.get("plantel"),
                horario_al.get("turno"),
                horario_al.get("aula"),
                horario_al.get("modalidad"),
            )
            if horario_al
            else None,
            "materias": [
                (
                    m["clave_materia"],
                    m["calificacion"],
                    m["estado"],
                    m.get("calificacion_ordinaria"),
                    m.get("estado_ordinario"),
                    m.get("creditos"),
                )
                for m in materias
            ],
        }
    )
    cached = _buscar_vigente_sin_cambios(mat, "BOLETA", subtipo_boleta, c_hash)
    if cached:
        return cached

    doc, page, y = _crear_documento_base(
        titulo_boleta,
        "Control Escolar Digital",
        alumno_vista,
    )

    page.insert_text((36, y), "MATERIAS Y CALIFICACIONES REGISTRADAS", fontsize=11, fontname="helv", color=NAVY)
    y += 14

    page.draw_rect(pymupdf.Rect(36, y, 559, y + 22), color=NAVY, fill=NAVY)
    page.insert_text((44, y + 15), "CLAVE", fontsize=8.5, fontname="helv", color=WHITE)
    page.insert_text((104, y + 15), "MATERIA / PROFESOR", fontsize=8.5, fontname="helv", color=WHITE)
    page.insert_text((415, y + 15), "CALIF.", fontsize=8.5, fontname="helv", color=WHITE)
    page.insert_text((462, y + 15), "ESTATUS", fontsize=8.5, fontname="helv", color=WHITE)
    y += 22

    for idx, m in enumerate(materias[:12]):
        bg = SOFT_BG if idx % 2 == 0 else WHITE
        page.draw_rect(pymupdf.Rect(36, y, 559, y + 32), color=(0.86, 0.89, 0.93), fill=bg, width=0.6)
        page.insert_text((44, y + 14), m["clave_materia"], fontsize=8.5, fontname="helv", color=NAVY)
        page.insert_text((104, y + 13), m["materia"][:42], fontsize=8.5, fontname="helv", color=TEXT_DARK)
        extra_note = (
            f" · Ord: {float(m['calificacion_ordinaria']):.1f} REPROBADA"
            if m.get("es_extraordinario") and m.get("calificacion_ordinaria") is not None
            else ""
        )
        page.insert_text((104, y + 25), f"Prof.: {m['profesor']} · {m.get('creditos', 0)} cr.{extra_note}"[:58], fontsize=7.2, fontname="helv", color=TEXT_MUTED)
        es_cursando = m["estado"] == "CURSANDO"
        es_baja = m["estado"] == "BAJA"
        if es_baja or m["calificacion"] is None:
            calif_lbl = "-"
        elif es_cursando:
            calif_lbl = f"{float(m['calificacion']):.1f}*"
        else:
            calif_lbl = f"{float(m['calificacion']):.1f}"
        page.insert_text((418, y + 18), calif_lbl, fontsize=9.5, fontname="helv", color=LIME_DARK if not es_baja else TEXT_MUTED)
        if es_cursando:
            estatus_lbl = "EN CURSO (PARCIAL)"
        elif m.get("es_extraordinario"):
            estatus_lbl = "ACRED. POR EXTRAORD."
        else:
            estatus_lbl = m["estado"]
        page.insert_text(
            (458, y + 18),
            estatus_lbl[:22],
            fontsize=6.8,
            fontname="helv",
            color=GREEN_OK if (m["estado"] == "APROBADA" or m.get("es_extraordinario")) else TEXT_DARK,
        )
        y += 32

    y += 14
    page.insert_text(
        (36, y),
        f"Promedio general acumulado: {float(alumno['promedio_general']):.1f} · Créditos aprobados reales: {alumno['creditos_aprobados']}/{alumno['creditos_totales']}",
        fontsize=9.2,
        fontname="helv",
        color=NAVY,
    )
    if any(m["estado"] == "CURSANDO" for m in materias):
        y += 14
        page.insert_text(
            (36, y),
            "* Calificación parcial de materia actualmente en curso (no definitiva).",
            fontsize=8.0,
            fontname="helv",
            color=TEXT_MUTED,
        )
    if any(m.get("es_extraordinario") for m in materias):
        y += 14
        page.insert_text(
            (36, y),
            "EXTRA: Materia acreditada mediante examen extraordinario (conserva intento ordinario previo).",
            fontsize=8.0,
            fontname="helv",
            color=GREEN_OK,
        )
    if horario_al:
        y += 16
        aula_txt = f" · Aula {horario_al['aula']}" if horario_al.get("aula") else ""
        turno_txt = f" · {horario_al['turno']}" if horario_al.get("turno") else ""
        plantel_txt = f" · {horario_al['plantel']}" if horario_al.get("plantel") else ""
        page.insert_text(
            (36, y),
            f"Grupo {cuatri}°: {horario_al['grupo']} ({horario_al['clave_documento']}){aula_txt}{turno_txt}{plantel_txt} · {horario_al['ciclo']}",
            fontsize=8.0,
            fontname="helv",
            color=TEXT_MUTED,
        )

    folio = f"BOL-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
    filename = f"boleta_{mat}_c{cuatri}_{folio}.pdf"
    _agregar_sello_footer(page, folio, "Control Escolar Digital", verificable=True)
    path, url = _guardar_pdf(doc, filename)
    pdf_hash = _sha256_archivo(path)
    with get_connection() as conn:
        registrar_documento_emitido(
            conn,
            folio,
            "BOLETA",
            subtipo_boleta,
            mat,
            emisor,
            filename,
            hash_sha256=pdf_hash,
            contenido_hash=c_hash,
            reemplazar_previos=True,
            sincronizar_hash=True,
        )
    return path, url


def generar_pdf_pago_spei(
    matricula: str,
    cuatrimestre: int = 0,
    emisor: str = "Caja y Finanzas",
) -> tuple[Path, str]:
    """Agente 2 (Finanzas): Genera PDF oficial de Pago Conciliado SPEI o Estado de Cuenta."""
    alumno = _obtener_alumno(matricula)
    mat = alumno["matricula"]
    cuatri_snap = int(cuatrimestre) if cuatrimestre and cuatrimestre > 0 else int(alumno["cuatrimestre_actual"])
    horario_pago = obtener_horario_dinamico(mat, cuatrimestre=cuatri_snap)
    alumno_vista = dict(alumno)
    alumno_vista["cuatrimestre_actual"] = cuatri_snap
    if horario_pago:
        if horario_pago.get("plantel"):
            alumno_vista["plantel"] = horario_pago["plantel"]
        if horario_pago.get("modalidad"):
            alumno_vista["modalidad"] = horario_pago["modalidad"]

    adeudo_data = calcular_adeudo_neto(mat)
    pagos_all = adeudo_data["pagos"]
    if cuatrimestre and cuatrimestre > 0:
        pagos = [p for p in pagos_all if int(p["cuatrimestre"]) == int(cuatrimestre)]
    else:
        pagos = pagos_all

    if not pagos:
        detalle_cuatri = f" en el cuatrimestre {cuatrimestre}" if cuatrimestre and cuatrimestre > 0 else ""
        raise ValueError(f"No existen registros de pago para {mat}{detalle_cuatri}.")

    pendientes = [p for p in pagos if p["estado"] not in ESTADOS_PAGO_SALDADO]
    adeudo_pendiente = sum(float(p["monto_neto"]) for p in pendientes)

    label_cuatri = f"c{cuatrimestre}" if cuatrimestre and cuatrimestre > 0 else "completo"
    subtipo_pago = f"Comprobante de Pago {label_cuatri}"
    ultimo_ref_check = next(
        (
            (p.get("clave_rastreo_cep") or p.get("folio_caja") or (f"BECA-EXENTO-{mat}-c{p['cuatrimestre']}" if p["estado"] == "CUBIERTO_POR_BECA" else None))
            for p in reversed(pagos)
            if p["estado"] in ESTADOS_PAGO_SALDADO
        ),
        None,
    )
    c_hash_pago = _contenido_hash_dict(
        {
            "grado_vista": alumno_vista["cuatrimestre_actual"],
            "plantel_vista": alumno_vista.get("plantel"),
            "modalidad_vista": alumno_vista.get("modalidad"),
            "pagos": [
                (
                    int(p["cuatrimestre"]),
                    float(p["monto_base"]),
                    float(p["beca_descuento_mxn"]),
                    float(p["recargo_mxn"]),
                    float(p["monto_neto"]),
                    p["estado"],
                    p.get("clave_rastreo_cep"),
                    p.get("folio_caja"),
                    p.get("metodo_pago"),
                    p.get("fecha_pago"),
                )
                for p in pagos
            ],
        }
    )
    hay_ventanilla = any(p.get("folio_caja") and not p.get("clave_rastreo_cep") for p in pagos)
    solo_beca = all(p["estado"] == "CUBIERTO_POR_BECA" for p in pagos)
    tipo_doc_pago = (
        "EXENCION_BECA"
        if (not pendientes and solo_beca)
        else ("PAGO_CAJA" if (not pendientes and hay_ventanilla) else "PAGO_SPEI")
    )

    if not pendientes and ultimo_ref_check:
        cached = _buscar_vigente_sin_cambios(mat, tipo_doc_pago, subtipo_pago, c_hash_pago)
        if cached:
            return cached

    if pendientes:
        doc, page, y = _crear_documento_base(
            "Estado de Cuenta · Adeudo Pendiente",
            "Auditoría Financiera (No Liquidado)",
            alumno_vista,
        )
        banner = pymupdf.Rect(36, y, 559, y + 36)
        page.draw_rect(banner, color=(0.96, 0.62, 0.04), fill=(1.0, 0.98, 0.92), width=1)
        page.insert_text(
            (48, y + 15),
            f"ESTATUS: ADEUDO PENDIENTE DE PAGO — SALDO POR LIQUIDAR: ${adeudo_pendiente:,.2f} MXN",
            fontsize=9.2,
            fontname="helv",
            color=(0.71, 0.33, 0.04),
        )
        page.insert_text(
            (48, y + 29),
            "Este documento es un estado de cuenta informativo y NO acredita el pago de cuatrimestres pendientes.",
            fontsize=8.0,
            fontname="helv",
            color=TEXT_DARK,
        )
    else:
        titulo_pag = (
            "Comprobante de Exención (Beca 100%)"
            if solo_beca
            else ("Comprobante de Pago en Ventanilla" if hay_ventanilla else "Comprobante de Pago Conciliado (SPEI)")
        )
        subt_pag = (
            "Cargo cubierto al 100% por beca institucional ($0.00 MXN por pagar)."
            if solo_beca
            else (
                "Cobro registrado en ventanilla / caja con folio propio de control."
                if hay_ventanilla
                else "Validación registrada con clave de rastreo proporcionada en la pasarela de demostración."
            )
        )
        banner_hdr = (
            "EXENCIÓN APLICADA — CUBIERTO POR BECA 100%"
            if solo_beca
            else (
                "PAGO EN VENTANILLA / CAJA REGISTRADO — FOLIO PROPIO"
                if hay_ventanilla
                else "CONCILIACIÓN SPEI SIMULADA (ENTORNO DEMO) — CERO COMPROBANTES FÍSICOS"
            )
        )
        doc, page, y = _crear_documento_base(
            titulo_pag,
            "Finanzas Cero-Papel",
            alumno_vista,
        )
        banner = pymupdf.Rect(36, y, 559, y + 36)
        page.draw_rect(banner, color=(0.73, 0.97, 0.82), fill=(0.94, 0.99, 0.96), width=1)
        page.insert_text((48, y + 15), banner_hdr, fontsize=9.2, fontname="helv", color=GREEN_OK)
        page.insert_text((48, y + 29), subt_pag, fontsize=8.0, fontname="helv", color=TEXT_DARK)
    y += 50

    page.draw_rect(pymupdf.Rect(36, y, 559, y + 22), color=NAVY, fill=NAVY)
    page.insert_text((42, y + 15), "CONCEPTO", fontsize=7.8, fontname="helv", color=WHITE)
    page.insert_text((192, y + 15), "BASE / BECA / REC.", fontsize=7.2, fontname="helv", color=WHITE)
    page.insert_text((294, y + 15), "NETO", fontsize=7.8, fontname="helv", color=WHITE)
    page.insert_text((350, y + 15), "REFERENCIA / FOLIO", fontsize=7.8, fontname="helv", color=WHITE)
    page.insert_text((508, y + 15), "ESTATUS", fontsize=7.8, fontname="helv", color=WHITE)
    y += 22

    ultimo_ref = "ESTADO-CUENTA-UNI"
    for idx, p in enumerate(pagos[:12]):
        bg = SOFT_BG if idx % 2 == 0 else WHITE
        est_p = p["estado"]
        pagado = est_p in ESTADOS_PAGO_SALDADO
        ref_txt = (
            p.get("clave_rastreo_cep")
            or p.get("folio_caja")
            or (f"BECA-EXENTO-{mat}-c{p['cuatrimestre']}" if est_p == "CUBIERTO_POR_BECA" else "Pendiente de pago")
        )
        if pagado and ref_txt and ref_txt != "Pendiente de pago":
            ultimo_ref = ref_txt
        desglose = f"${float(p['monto_base']):,.0f} / -${float(p['beca_descuento_mxn']):,.0f} / +${float(p['recargo_mxn']):,.0f}"
        lbl_est = "BECA 100%" if est_p == "CUBIERTO_POR_BECA" else ("VENTAN." if (pagado and p.get("folio_caja") and not p.get("clave_rastreo_cep")) else ("PAGADO" if pagado else "PEND."))
        page.draw_rect(pymupdf.Rect(36, y, 559, y + 22), color=(0.86, 0.89, 0.93), fill=bg, width=0.6)
        page.insert_text((42, y + 15), p["concepto"][:30], fontsize=7.2, fontname="helv", color=TEXT_DARK)
        page.insert_text((192, y + 15), desglose[:22], fontsize=6.8, fontname="helv", color=TEXT_MUTED)
        page.insert_text((294, y + 15), f"${float(p['monto_neto']):,.2f}", fontsize=7.6, fontname="helv", color=TEXT_DARK)
        page.insert_text((350, y + 15), ref_txt[:34], fontsize=6.3, fontname="helv", color=TEXT_MUTED)
        page.insert_text((508, y + 15), lbl_est, fontsize=7.2, fontname="helv", color=GREEN_OK if pagado else (0.7, 0.3, 0.05))
        y += 22

    folio_sello = f"ADEUDO-PENDIENTE-{mat}" if pendientes else ultimo_ref
    filename = f"estado_cuenta_{mat}_{label_cuatri}.pdf" if pendientes else f"comprobante_pago_{mat}_{label_cuatri}_{folio_sello}.pdf"
    _agregar_sello_footer(page, folio_sello, "Caja y Finanzas · Sistema Universitario", verificable=not pendientes)
    path, url = _guardar_pdf(doc, filename)
    if not pendientes:
        pdf_hash = _sha256_archivo(path)
        with get_connection() as conn:
            registrar_documento_emitido(
                conn,
                folio_sello,
                tipo_doc_pago,
                subtipo_pago,
                mat,
                emisor,
                filename,
                hash_sha256=pdf_hash,
                contenido_hash=c_hash_pago,
                reemplazar_previos=True,
                sincronizar_hash=True,
            )
    return path, url


def generar_pdf_servicio_social(
    matricula: str,
    emisor: str = "Servicio Social",
) -> tuple[Path, str]:
    """Agente 3 (Servicio Social): Genera PDF de avance o carta de liberación validada."""
    alumno = _obtener_alumno(matricula)
    mat = alumno["matricula"]
    with get_connection() as conn:
        ss_row = conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
    if not ss_row:
        raise ValueError(f"Sin registro de servicio social para {mat}.")
    ss = dict(ss_row)

    liberado = ss["estado"] == "LIBERADO_DIGITAL" and int(ss["horas_acumuladas"]) >= int(ss["horas_requeridas"])
    folio = ss["folio_liberacion"] if liberado and ss["folio_liberacion"] else f"SS-AVANCE-{mat}"
    with get_connection() as conn:
        conv_row = conn.execute(
            "SELECT * FROM convenios_servicio_social WHERE matricula = ? AND activo = 1 ORDER BY id DESC LIMIT 1",
            (mat,),
        ).fetchone()
    conv = dict(conv_row) if conv_row else None
    c_hash_ss = _contenido_hash_dict(
        {"folio": folio, "horas": int(ss["horas_acumuladas"]), "dependencia": ss["dependencia_empresa"], "conv": conv["id"] if conv else None}
    )
    if liberado:
        cached = _buscar_vigente_sin_cambios(mat, "SERVICIO_SOCIAL", "Carta de Liberación de Servicio Social", c_hash_ss) or _buscar_documento_inmutable(folio)
        if cached:
            return cached

    doc, page, y = _crear_documento_base(
        "Constancia Digital de Servicio Social" if liberado else "Avance de Servicio Social (En Proceso)",
        "Liberado y Validado" if liberado else "Pendiente de Validación",
        alumno,
    )

    page.insert_text((36, y), "DETALLE DEL SERVICIO SOCIAL PROFESIONAL", fontsize=11, fontname="helv", color=NAVY)
    y += 16

    card = pymupdf.Rect(36, y, 559, y + 188)
    page.draw_rect(card, color=(0.85, 0.88, 0.92), fill=SOFT_BG, width=1)
    page.insert_text((48, y + 26), f"DEPENDENCIA / EMPRESA: {ss['dependencia_empresa']}", fontsize=10, fontname="helv", color=TEXT_DARK)
    page.insert_text((48, y + 48), f"PROYECTO: {ss['proyecto']}", fontsize=9.5, fontname="helv", color=TEXT_DARK)
    page.insert_text((48, y + 70), f"HORAS VALIDADAS: {ss['horas_acumuladas']} de {ss['horas_requeridas']} horas requeridas", fontsize=10, fontname="helv", color=NAVY)
    page.insert_text((48, y + 92), f"HORAS PENDIENTES DE VALIDACIÓN: {ss.get('horas_pendientes_validacion', 0)} horas", fontsize=9.2, fontname="helv", color=TEXT_MUTED)
    estado_txt = "LIBERADO CON VALIDACIÓN DE SERVICIOS ESCOLARES" if liberado else "EN PROCESO (SIN LIBERACIÓN FINAL)"
    page.insert_text((48, y + 116), f"ESTATUS ACTUAL: {estado_txt}", fontsize=9.8, fontname="helv", color=GREEN_OK if liberado else TEXT_DARK)
    conv_txt = f"{conv['responsable']} (Vigencia: {conv['vigencia_inicio']} a {conv['vigencia_fin']})" if conv else "Sin convenio formal asignado"
    page.insert_text((48, y + 140), f"CONVENIO / RESPONSABLE: {conv_txt[:65]}", fontsize=8.8, fontname="helv", color=TEXT_MUTED)
    page.insert_text((48, y + 162), f"FOLIO DE CONTROL: {folio}", fontsize=9.5, fontname="helv", color=TEXT_MUTED)

    filename = f"servicio_social_{mat}_{folio}.pdf" if liberado else f"servicio_social_avance_{mat}.pdf"
    _agregar_sello_footer(page, folio, "Coordinación de Servicio Social", verificable=liberado)
    path, url = _guardar_pdf(doc, filename)
    if liberado:
        pdf_hash = _sha256_archivo(path)
        with get_connection() as conn:
            registrar_documento_emitido(
                conn,
                folio,
                "SERVICIO_SOCIAL",
                "Carta de Liberación de Servicio Social",
                mat,
                emisor,
                filename,
                hash_sha256=pdf_hash,
                contenido_hash=c_hash_ss,
                reemplazar_previos=True,
                sincronizar_hash=True,
            )
    return path, url


def generar_pdf_titulacion(
    matricula: str,
    emisor: str = "Coordinación de Titulación",
    forzar_regenerar: bool = False,
) -> tuple[Path, str]:
    """Agente 4 (Titulación $0): Genera el Acta Digital SOLO si la titulación está APROBADA."""
    alumno = _obtener_alumno(matricula)
    mat = alumno["matricula"]
    with get_connection() as conn:
        tit_row = conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone()
    if not tit_row:
        raise ValueError(f"Sin registro de trámite de titulación para {mat}.")
    tit = dict(tit_row)

    if tit["estado"] != "TITULACION_APROBADA_SIN_COBRO_EXTRA" or not tit.get("folio_acta_digital"):
        raise ConflictError(
            f"El acta de titulación de {mat} no está disponible porque el trámite no está APROBADO "
            f"(estado actual: {tit['estado']})."
        )

    folio_tit = tit["folio_acta_digital"]
    c_hash_tit = _contenido_hash_dict(
        {
            "folio": folio_tit,
            "estado": tit["estado"],
            "modalidad": tit["modalidad_titulacion"],
            "egreso_ok": bool(tit.get("requisitos_egreso_ok", 1)),
            "creditos_ok": bool(tit["requisitos_creditos_ok"]),
            "pagos_ok": bool(tit["requisitos_pagos_conciliados_ok"]),
            "servicio_ok": bool(tit["requisitos_servicio_ok"]),
            "promedio": float(alumno["promedio_general"]),
            "creditos": int(alumno["creditos_aprobados"]),
            "estado_academico": alumno.get("estado_academico"),
            "firmado_por": tit.get("firmado_por") or "",
            "firmado_en": tit.get("firmado_en") or "",
        }
    )
    if not forzar_regenerar:
        cached_tit = _buscar_vigente_sin_cambios(mat, "ACTA_TITULACION", "Acta Digital de Titulación", c_hash_tit)
        if cached_tit:
            return cached_tit

    doc, page, y = _crear_documento_base(
        "Acta Digital de Titulación ($0 Extra)",
        "Titulación Aprobada",
        alumno,
    )

    page.insert_text((36, y), "VALIDACIÓN COMPLETA DE REQUISITOS DE EGRESO", fontsize=11, fontname="helv", color=NAVY)
    y += 18

    requisitos = [
        ("1. Plan de estudios concluido (egresado)", bool(tit.get("requisitos_egreso_ok", 1))),
        ("2. Créditos académicos reales aprobados al 100%", bool(tit["requisitos_creditos_ok"])),
        ("3. Cuatrimestres pagados y conciliados vía SPEI", bool(tit["requisitos_pagos_conciliados_ok"])),
        ("4. Servicio Social Profesional validado y liberado", bool(tit["requisitos_servicio_ok"])),
    ]
    for texto, ok in requisitos:
        page.draw_rect(pymupdf.Rect(36, y, 559, y + 30), color=(0.85, 0.88, 0.92), fill=SOFT_BG, width=0.8)
        page.insert_text((48, y + 19), texto, fontsize=9.2, fontname="helv", color=TEXT_DARK)
        page.insert_text((445, y + 19), "VALIDADO (OK)" if ok else "PENDIENTE", fontsize=9, fontname="helv", color=GREEN_OK if ok else (0.7, 0.3, 0.05))
        y += 36

    y += 8
    box = pymupdf.Rect(36, y, 559, y + 102)
    page.draw_rect(box, color=LIME, fill=(0.94, 0.98, 1.0), width=1.5)
    page.insert_text((48, y + 24), f"MODALIDAD: {tit['modalidad_titulacion']}", fontsize=9.5, fontname="helv", color=NAVY)
    page.insert_text((48, y + 44), "COBRO ADICIONAL DE TITULACIÓN: $0.00 MXN (EXENTO AL CUBRIR CUATRIMESTRES)", fontsize=9.5, fontname="helv", color=GREEN_OK)
    page.insert_text(
        (48, y + 66),
        "DICTAMEN FINAL: TITULACIÓN APROBADA Y LIBERADA DIGITALMENTE",
        fontsize=10,
        fontname="helv",
        color=NAVY,
    )
    if tit.get("firmado_por"):
        f_nom = tit.get("firmado_nombre") or "Dra. Laura Méndez Ríos, Rectora"
        f_fec = tit.get("firmado_en") or tit.get("fecha_actualizacion") or ""
        page.insert_text(
            (48, y + 86),
            f"Firmado electrónicamente por Rectoría — {f_nom} — {f_fec}",
            fontsize=8.2,
            fontname="helv",
            color=NAVY,
        )

    folio = tit["folio_acta_digital"]
    filename = f"acta_titulacion_{mat}_{folio}.pdf"
    _agregar_sello_footer(page, folio, "Coordinación de Titulación", verificable=True)
    path, url = _guardar_pdf(doc, filename)
    pdf_hash = _sha256_archivo(path)
    with get_connection() as conn:
        registrar_documento_emitido(
            conn,
            folio,
            "ACTA_TITULACION",
            "Acta Digital de Titulación",
            mat,
            emisor,
            filename,
            hash_sha256=pdf_hash,
            contenido_hash=c_hash_tit,
            reemplazar_previos=True,
            sincronizar_hash=True,
        )
    return path, url


def generar_pdf_constancia_estudios(
    matricula: str,
    constancia_id: int | None = None,
    emisor: str = "Control Escolar",
) -> tuple[Path, str]:
    """Genera PDF oficial versionado SOLO de constancias o kárdex previamente solicitados y registrados."""
    alumno = _obtener_alumno(matricula)
    mat = alumno["matricula"]
    cuatri_snap = int(alumno["cuatrimestre_actual"])
    horario_const = obtener_horario_dinamico(mat, cuatrimestre=cuatri_snap)
    alumno_vista = dict(alumno)
    alumno_vista["cuatrimestre_actual"] = cuatri_snap
    if horario_const:
        if horario_const.get("plantel"):
            alumno_vista["plantel"] = horario_const["plantel"]
        if horario_const.get("modalidad"):
            alumno_vista["modalidad"] = horario_const["modalidad"]
    with get_connection() as conn:
        if constancia_id is not None:
            row = conn.execute(
                "SELECT * FROM constancias_solicitudes WHERE id = ? AND matricula = ?",
                (constancia_id, mat),
            ).fetchone()
            if not row:
                raise ValueError(f"Constancia {constancia_id} no encontrada para {mat}.")
        else:
            row = conn.execute(
                "SELECT * FROM constancias_solicitudes WHERE matricula = ? ORDER BY id DESC LIMIT 1",
                (mat,),
            ).fetchone()
            if not row:
                raise ValueError(f"No existen constancias registradas para {mat}. Solicita una constancia primero.")

        constancia = dict(row)
        if constancia["estado"] != "LISTA_PARA_DESCARGA":
            raise ConflictError(
                f"La constancia #{constancia['id']} aún no está lista para descarga (estado actual: {constancia['estado']}). "
                "Requiere validación de Control Escolar y firma electrónica de Rectoría."
            )
        folio = constancia.get("folio") or f"CONST-UNI-{mat}-{constancia['id']}"
        cached_const = _buscar_documento_inmutable(folio)
        if cached_const:
            return cached_const

        boletas_raw = [
            dict(r)
            for r in conn.execute(
                "SELECT id, cuatrimestre, clave_materia, materia, calificacion, creditos, estado "
                "FROM boletas_kardex WHERE matricula = ? ORDER BY cuatrimestre ASC, id ASC",
                (mat,),
            ).fetchall()
        ]
        boletas = enriquecer_boletas_con_extraordinarios(conn, mat, boletas_raw)
        adeudo_data = calcular_adeudo_neto(mat, conn)
        pendientes_pago = adeudo_data["cantidad_pendientes"]
        adeudo_neto_mxn = adeudo_data["adeudo_total_neto"]

    titulo_doc = constancia["titulo"]
    if titulo_doc == "KÁRDEX DIGITAL CON CALIFICACIONES":
        doc, page, y = _crear_documento_base(
            "Kárdex Digital Oficial con Calificaciones",
            "Historial Académico Completo",
            alumno_vista,
        )
        page.insert_text((36, y), "HISTORIAL DE MATERIAS Y CALIFICACIONES", fontsize=11, fontname="helv", color=NAVY)
        y += 14
        page.draw_rect(pymupdf.Rect(36, y, 559, y + 20), color=NAVY, fill=NAVY)
        page.insert_text((42, y + 14), "CUATRI", fontsize=8, fontname="helv", color=WHITE)
        page.insert_text((88, y + 14), "CLAVE", fontsize=8, fontname="helv", color=WHITE)
        page.insert_text((146, y + 14), "MATERIA", fontsize=8, fontname="helv", color=WHITE)
        page.insert_text((415, y + 14), "CRED.", fontsize=8, fontname="helv", color=WHITE)
        page.insert_text((455, y + 14), "CALIF.", fontsize=8, fontname="helv", color=WHITE)
        page.insert_text((500, y + 14), "ESTATUS", fontsize=8, fontname="helv", color=WHITE)
        y += 20

        if not boletas:
            page.insert_text((42, y + 20), "Sin materias registradas aún en el kárdex de este alumno.", fontsize=9.5, fontname="helv", color=TEXT_MUTED)
            y += 30
        else:
            for idx, m in enumerate(boletas):
                if y > 690:
                    _agregar_sello_footer(page, folio, "Control Escolar Digital", verificable=True)
                    page = doc.new_page(width=595, height=842)
                    y = 40
                    page.draw_rect(pymupdf.Rect(36, y, 559, y + 20), color=NAVY, fill=NAVY)
                    page.insert_text((42, y + 14), "CUATRI", fontsize=8, fontname="helv", color=WHITE)
                    page.insert_text((88, y + 14), "CLAVE", fontsize=8, fontname="helv", color=WHITE)
                    page.insert_text((146, y + 14), "MATERIA", fontsize=8, fontname="helv", color=WHITE)
                    page.insert_text((415, y + 14), "CRED.", fontsize=8, fontname="helv", color=WHITE)
                    page.insert_text((455, y + 14), "CALIF.", fontsize=8, fontname="helv", color=WHITE)
                    page.insert_text((500, y + 14), "ESTATUS", fontsize=8, fontname="helv", color=WHITE)
                    y += 20
                bg = SOFT_BG if idx % 2 == 0 else WHITE
                es_extra = bool(m.get("es_extraordinario"))
                es_baja = m["estado"] == "BAJA"
                calif_lbl = "-" if (es_baja or m["calificacion"] is None) else f"{float(m['calificacion']):.1f}"
                est_m = f"EXTRA ({m['folio_acta_extra'][-6:]})" if (es_extra and m.get("folio_acta_extra")) else m["estado"]
                page.draw_rect(pymupdf.Rect(36, y, 559, y + 19), color=(0.86, 0.89, 0.93), fill=bg, width=0.5)
                page.insert_text((48, y + 13), f"{m['cuatrimestre']}°", fontsize=8, fontname="helv", color=NAVY)
                page.insert_text((88, y + 13), m["clave_materia"], fontsize=8, fontname="helv", color=TEXT_DARK)
                page.insert_text((146, y + 13), m["materia"][:42], fontsize=7.8, fontname="helv", color=TEXT_DARK)
                page.insert_text((422, y + 13), str(m.get("creditos", 0)), fontsize=8, fontname="helv", color=TEXT_DARK)
                page.insert_text((458, y + 13), calif_lbl, fontsize=8.2, fontname="helv", color=LIME_DARK if not es_baja else TEXT_MUTED)
                page.insert_text((500, y + 13), est_m[:12], fontsize=7.2, fontname="helv", color=GREEN_OK if (m["estado"] == "APROBADA" or es_extra) else TEXT_MUTED)
                y += 19
        y += 14
        page.insert_text(
            (36, min(y, 712)),
            f"Créditos aprobados reales: {alumno['creditos_aprobados']}/{alumno['creditos_totales']} · Promedio general: {float(alumno['promedio_general']):.1f}",
            fontsize=9.2,
            fontname="helv",
            color=NAVY,
        )
    elif titulo_doc == "CONSTANCIA DE NO ADEUDO":
        doc, page, y = _crear_documento_base(
            "Constancia Oficial de No Adeudo",
            "Finanzas y Control Escolar",
            alumno_vista,
        )
        page.insert_text((36, y), "A QUIEN CORRESPONDA:", fontsize=11, fontname="helv", color=NAVY)
        y += 24
        cuerpo = (
            f"La Dirección de Finanzas y Servicios Escolares hace constar que el alumno(a) {alumno_vista['nombre']}, "
            f"con matrícula {mat}, inscrito(a) en la carrera {alumno_vista['carrera']} ({alumno_vista['plantel']}), "
            f"no presenta adeudos de colegiatura ni cuotas pendientes en sus periodos registrados al corte de "
            f"{constancia['fecha']} (adeudos pendientes: {pendientes_pago})."
        )
        page.insert_textbox(pymupdf.Rect(36, y, 559, y + 140), cuerpo, fontsize=10.5, fontname="helv", color=TEXT_DARK, lineheight=1.5)
        y += 135
        page.insert_text((36, y), f"Documento solicitado: {titulo_doc}", fontsize=9.5, fontname="helv", color=NAVY)
        page.insert_text((36, y + 18), f"Fecha de solicitud: {constancia['fecha']} · Estatus: {constancia['estado']}", fontsize=9, fontname="helv", color=TEXT_MUTED)
    else:
        doc, page, y = _crear_documento_base(
            "Constancia Oficial de Estudios",
            "Emisión Digital Inmediata",
            alumno_vista,
        )
        page.insert_text((36, y), "A QUIEN CORRESPONDA:", fontsize=11, fontname="helv", color=NAVY)
        y += 24
        estado_financiero = "al corriente en sus pagos" if pendientes_pago == 0 else f"con {pendientes_pago} pago(s) pendiente(s) de colegiatura"
        cuerpo = (
            f"La Dirección de Servicios Escolares del Sistema Universitario hace constar que el alumno(a) "
            f"{alumno_vista['nombre']}, con matrícula {mat}, se encuentra registrado(a) en el "
            f"{alumno_vista['cuatrimestre_actual']}° cuatrimestre de la carrera {alumno_vista['carrera']} "
            f"({alumno_vista['modalidad']}) en el {alumno_vista['plantel']}, manteniendo un promedio "
            f"general acumulado de {float(alumno_vista['promedio_general']):.1f} y estatus financiero {estado_financiero}."
        )
        page.insert_textbox(pymupdf.Rect(36, y, 559, y + 150), cuerpo, fontsize=10.5, fontname="helv", color=TEXT_DARK, lineheight=1.5)
        y += 145
        page.insert_text((36, y), f"Documento solicitado: {titulo_doc}", fontsize=9.5, fontname="helv", color=NAVY)
        page.insert_text((36, y + 18), f"Fecha de solicitud: {constancia['fecha']} · Estatus: {constancia['estado']}", fontsize=9, fontname="helv", color=TEXT_MUTED)

    filename = f"constancia_{mat}_{constancia['id']}_{folio}.pdf"
    if not constancia.get("firmado_por") and not constancia.get("firmado_nombre"):
        raise ConflictError(
            f"La constancia #{constancia['id']} no tiene firma electrónica de Rectoría registrada."
        )
    firma_nombre = constancia.get("firmado_nombre") or "Dra. Laura Méndez Ríos, Rectora"
    firma_fecha = constancia.get("firmado_en") or constancia.get("fecha") or ""
    sig_box = pymupdf.Rect(36, 650, 559, 694)
    page.draw_rect(sig_box, color=NAVY, fill=(0.94, 0.97, 1.0), width=1.0)
    page.insert_text(
        (46, 667),
        f"Firmado electrónicamente por Rectoría — {firma_nombre} — {firma_fecha}",
        fontsize=8.6,
        fontname="helv",
        color=NAVY,
    )
    page.insert_text(
        (46, 683),
        f"Validado por Control Escolar ({constancia.get('revisado_nombre') or constancia.get('revisado_por') or 'Ventanilla'}) · Documento oficial gratuito",
        fontsize=7.6,
        fontname="helv",
        color=TEXT_MUTED,
    )
    _agregar_sello_footer(page, folio, "Rectoría y Control Escolar", verificable=True)
    path, url = _guardar_pdf(doc, filename)
    pdf_hash = _sha256_archivo(path)
    c_hash_const = _contenido_hash_dict(
        {
            "titulo": titulo_doc,
            "cuatri": alumno["cuatrimestre_actual"],
            "promedio": float(alumno["promedio_general"]),
            "creditos": int(alumno["creditos_aprobados"]),
            "pendientes": pendientes_pago,
            "adeudo_neto": adeudo_neto_mxn,
            "boletas": [(b["clave_materia"], b["calificacion"], b["estado"]) for b in boletas],
        }
    )
    with get_connection() as conn:
        prev_vig = conn.execute(
            """
            SELECT folio, contenido_hash
            FROM documentos_emitidos
            WHERE matricula = ? AND tipo = 'CONSTANCIA' AND subtipo = ? AND estado = 'VIGENTE'
            ORDER BY id DESC LIMIT 1
            """,
            (mat, titulo_doc),
        ).fetchone()
        cambio = bool(prev_vig and (prev_vig["contenido_hash"] or "") != c_hash_const)
        registrar_documento_emitido(
            conn,
            folio,
            "CONSTANCIA",
            titulo_doc,
            mat,
            constancia.get("emisor") or emisor,
            filename,
            hash_sha256=pdf_hash,
            contenido_hash=c_hash_const,
            reemplazar_previos=cambio,
            sincronizar_hash=True,
        )
    return path, url


def generar_pdf_extraordinario(
    extra_id: int,
    emisor: str = "Caja y Finanzas",
) -> tuple[Path, str]:
    """Genera e inmutabiliza el recibo PDF oficial de pago de examen extraordinario."""
    init_db()
    seed_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM examenes_extraordinarios WHERE id = ?", (int(extra_id),)).fetchone()
        if not row:
            raise ValueError(f"Examen extraordinario {extra_id} no encontrado.")
        ex = dict(row)
    if not ex.get("pagado") or not ex.get("clave_rastreo_cep"):
        raise ConflictError(f"El examen extraordinario #{extra_id} aún no se encuentra pagado.")

    folio = ex.get("folio_pago") or f"EXT-PAY-UNI-{ex['id']}"
    cached = _buscar_documento_inmutable(folio)
    if cached:
        return cached

    alumno = _obtener_alumno(ex["matricula"])
    mat = alumno["matricula"]
    cuatri_ext = int(ex["cuatrimestre"])
    horario_ext = obtener_horario_dinamico(mat, cuatrimestre=cuatri_ext)
    alumno_vista = dict(alumno)
    alumno_vista["cuatrimestre_actual"] = cuatri_ext
    if horario_ext:
        if horario_ext.get("plantel"):
            alumno_vista["plantel"] = horario_ext["plantel"]
        if horario_ext.get("modalidad"):
            alumno_vista["modalidad"] = horario_ext["modalidad"]
    doc, page, y = _crear_documento_base(
        "Comprobante de Pago · Examen Extraordinario",
        "Caja y Finanzas · Sistema Universitario",
        alumno_vista,
    )
    box = pymupdf.Rect(36, y, 559, y + 130)
    page.draw_rect(box, color=GREEN_OK, fill=SOFT_BG, width=1.2)
    page.insert_text((48, y + 26), f"MATERIA: {ex['clave_materia']} — {ex['materia']}", fontsize=10, fontname="helv", color=NAVY)
    page.insert_text((48, y + 48), f"CUATRIMESTRE: {ex['cuatrimestre']}° · DERECHO A EXAMEN EXTRAORDINARIO", fontsize=9.2, fontname="helv", color=TEXT_DARK)
    page.insert_text((48, y + 70), f"MONTO PAGADO: ${float(ex['costo']):,.2f} MXN", fontsize=10, fontname="helv", color=GREEN_OK)
    page.insert_text((48, y + 92), f"CLAVE RASTREO CEP: {ex['clave_rastreo_cep']}", fontsize=9.2, fontname="helv", color=TEXT_DARK)
    page.insert_text((48, y + 114), f"ESTATUS EXAMEN: {ex['estado']} · FOLIO PAGO: {folio}", fontsize=8.8, fontname="helv", color=TEXT_MUTED)

    filename = f"comprobante_extraordinario_{mat}_{extra_id}_{folio}.pdf"
    _agregar_sello_footer(page, folio, "Caja y Finanzas · Sistema Universitario", verificable=True)
    path, url = _guardar_pdf(doc, filename)
    pdf_hash = _sha256_archivo(path)
    with get_connection() as conn:
        registrar_documento_emitido(
            conn,
            folio,
            "PAGO_EXTRAORDINARIO",
            f"Pago Extraordinario {ex['clave_materia']}",
            mat,
            emisor,
            filename,
            hash_sha256=pdf_hash,
            sincronizar_hash=True,
        )
    return path, url
