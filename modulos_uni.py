"""
modulos_uni.py — Endpoints REST para los módulos funcionales de Fase 2 (UniFlow · Sistema Universitario).

Incluye:
  1. Becas y descuentos.
  2. Recargos por pago tardío y condonación.
  3. Bajas temporales/definitivas y reinscripción.
  4. Exámenes extraordinarios.
  5. Captura de calificaciones (rol `docente`) y cierre de actas (`control_escolar`).
  6. Revisión documental del expediente (checklist).
  7. Credencial escolar.
  8. Reportes institucionales y cortes de caja (JSON + CSV).
  9. Notificaciones generadas desde BD.
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation
import sqlite3
import uuid
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator

from auth_utils import get_current_user, require_matricula_access, require_roles_dep, require_staff
from comprobantes_pdf import generar_pdf_extraordinario, generar_pdf_pago_spei
from database import (
    ADMIN_STAFF_ROLES,
    ConflictError,
    ESTADOS_PAGO_SALDADO,
    PermissionDeniedError,
    STAFF_ROLES,
    _PLANES_ESTUDIO,
    _carrera_prefijo,
    _money_dec,
    agregar_bloque_horario_db,
    asignar_grupo_alumno_db,
    asignar_o_crear_grupo_automatico,
    buscar_idempotencia,
    calcular_adeudo_neto,
    calcular_detalle_pago,
    cobrar_en_caja_db,
    crear_notificacion,
    creditos_totales_plan,
    enriquecer_boletas_con_extraordinarios,
    evaluar_requisitos_titulacion,
    generar_clabe_valida,
    generar_materias_cuatrimestre_plan,
    get_connection,
    guardar_idempotencia,
    init_db,
    limpiar_y_validar_texto,
    normalizar_matricula,
    obtener_bitacora_global,
    obtener_horario_dinamico,
    obtener_resumen_alumno,
    recalcular_academico_alumno,
    registrar_bitacora,
    registrar_convenio_ss_db,
    resolver_reingreso_db,
    seed_db,
    solicitar_reingreso_db,
    verificar_permiso_docente_materia,
)

router = APIRouter(prefix="/api", tags=["Módulos Escolares Fase 2"])


def _actor_label(user: dict[str, Any], area_staff: str) -> str:
    if user.get("rol") == "alumno":
        return f"Alumno ({user.get('matricula') or user.get('username')})"
    return f"{area_staff} ({user.get('username')})"


# ---------------------------------------------------------------------------
# Modelos Pydantic
# ---------------------------------------------------------------------------


class BecaSolicitudRequest(BaseModel):
    matricula: str
    tipo_beca: Literal["EXCELENCIA_ACADEMICA", "SOCIOECONOMICA", "DEPORTIVA_CULTURAL", "CONVENIO_EMPRESARIAL"]
    porcentaje_solicitado: int = Field(..., ge=5, le=100)
    motivo: str = Field(..., min_length=5, max_length=300)
    periodo_cuatrimestre: int | None = Field(default=None, ge=1, le=12)


class BecaDictamenRequest(BaseModel):
    decision: Literal["APROBADA", "RECHAZADA"]
    porcentaje_aprobado: int = Field(default=0, ge=0, le=100)
    observaciones: str = Field(default="", max_length=300)
    periodo_cuatrimestre: int | None = Field(default=None, ge=1, le=12)


class BecaRevocarRequest(BaseModel):
    motivo: str = Field(..., min_length=5, max_length=300)


def _validar_fecha_calendario_str(v: str | None) -> str | None:
    if v is None:
        return None
    s = v.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise ValueError("La fecha debe tener formato YYYY-MM-DD.")
    datetime.strptime(s, "%Y-%m-%d")
    return s


class RecargoConfigRequest(BaseModel):
    matricula: str
    cuatrimestre: int = Field(..., ge=1, le=12)
    fecha_vencimiento: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    recargo_pct: float = Field(default=10.0, ge=0.0, le=50.0)

    @field_validator("fecha_vencimiento")
    @classmethod
    def _check_fecha_vencimiento(cls, v: str) -> str:
        res = _validar_fecha_calendario_str(v)
        assert res is not None
        return res


class RecargoCondonarRequest(BaseModel):
    matricula: str
    cuatrimestre: int = Field(..., ge=1, le=12)
    motivo: str = Field(default="Condonación autorizada por Finanzas", max_length=250)


class BajaSolicitudRequest(BaseModel):
    matricula: str
    tipo_baja: Literal["BAJA_TEMPORAL", "BAJA_DEFINITIVA"]
    motivo: str = Field(..., min_length=5, max_length=300)


class BajaResolverRequest(BaseModel):
    decision: Literal["AUTORIZADA", "RECHAZADA"]
    observaciones: str = Field(default="", max_length=300)


class ReinscripcionRequest(BaseModel):
    matricula: str


class ReingresoSolicitarRequest(BaseModel):
    matricula: str
    motivo: str = Field(..., min_length=5, max_length=300)


class ReingresoResolverRequest(BaseModel):
    decision: Literal["AUTORIZADA", "RECHAZADA"]
    motivo: str = Field(default="", max_length=300)
    observaciones: str = Field(default="", max_length=300)


class CajaCobrarRequest(BaseModel):
    matricula: str
    cuatrimestre: int = Field(..., ge=1, le=12)
    metodo_pago: Literal["EFECTIVO", "TARJETA", "TRANSFERENCIA", "VENTANILLA"] = "EFECTIVO"
    monto: float | None = Field(default=None, gt=0)
    observaciones: str = Field(default="", max_length=300)


class ExtraordinarioSolicitarRequest(BaseModel):
    matricula: str
    cuatrimestre: int = Field(..., ge=1, le=12)
    clave_materia: str = Field(..., min_length=2, max_length=30)


class ExtraordinarioPagarRequest(BaseModel):
    monto: float = Field(..., gt=0)
    clave_rastreo_cep: str = Field(..., min_length=8, max_length=64)


class ExtraordinarioCalificarRequest(BaseModel):
    calificacion_extra: float = Field(..., ge=0.0, le=10.0)


class CapturarCalificacionRequest(BaseModel):
    matricula: str
    cuatrimestre: int = Field(..., ge=1, le=12)
    clave_materia: str = Field(..., min_length=2, max_length=30)
    calificacion: float = Field(..., ge=0.0, le=10.0)
    materia: str = Field(default="", max_length=120)
    creditos: int = Field(default=8, ge=1, le=20)
    profesor: str = Field(default="", max_length=120)
    en_curso: bool = Field(default=False)


class CerrarActaRequest(BaseModel):
    matricula: str
    cuatrimestre: int = Field(..., ge=1, le=12)
    clave_materia: str | None = Field(default=None, max_length=30)


class ReabrirActaRequest(BaseModel):
    matricula: str
    cuatrimestre: int = Field(..., ge=1, le=12)
    clave_materia: str | None = Field(default=None, max_length=30)
    motivo: str = Field(..., min_length=5, max_length=300)


class RevisarDocumentoRequest(BaseModel):
    estado: Literal["APROBADO", "RECHAZADO", "EN_REVISION"]
    observaciones: str = Field(default="", max_length=300)


class CredencialSolicitarRequest(BaseModel):
    matricula: str
    tipo_solicitud: Literal["NUEVA", "REPOSICION"] = "NUEVA"
    motivo: str = Field(default="Emisión semestral", max_length=250)


class CredencialEstadoRequest(BaseModel):
    estado: Literal["EN_IMPRESION", "LISTA_PARA_ENTREGA", "ENTREGADA"]
    vigencia: str | None = Field(default=None, max_length=30)


class CorteCajaRequest(BaseModel):
    fecha_corte: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    incluir_historico: bool = Field(default=False)
    turno: Literal["COMPLETO", "MATUTINO", "VESPERTINO"] = Field(default="COMPLETO")
    observaciones: str = Field(default="", max_length=300)

    @field_validator("fecha_corte")
    @classmethod
    def _check_fecha_corte(cls, v: str | None) -> str | None:
        return _validar_fecha_calendario_str(v)


class DocenteAsignacionRequest(BaseModel):
    docente_usuario: str = Field(..., min_length=2, max_length=60)
    matricula: str = Field(..., min_length=3, max_length=30)
    cuatrimestre: int = Field(default=0, ge=0, le=12)
    clave_materia: str = Field(default="*", min_length=1, max_length=30)


# ---------------------------------------------------------------------------
# 1. Becas y descuentos
# ---------------------------------------------------------------------------


@router.post("/becas/solicitar")
def solicitar_beca(
    payload: BecaSolicitudRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, payload.matricula, ADMIN_STAFF_ROLES)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    motivo_clean = limpiar_y_validar_texto(payload.motivo, "motivo", min_len=5, max_len=300)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if al_row and al_row["estado_academico"] == "BAJA_DEFINITIVA":
            raise HTTPException(
                status_code=409,
                detail="No es posible solicitar becas para un alumno en BAJA_DEFINITIVA.",
            )
        activa = conn.execute(
            "SELECT id, estado FROM becas_solicitudes WHERE matricula = ? AND estado IN ('SOLICITADA', 'PENDIENTE', 'APROBADA') LIMIT 1",
            (mat,),
        ).fetchone()
        if activa:
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una solicitud o beca activa (#{activa['id']}, estado {activa['estado']}) para {mat}.",
            )
        if payload.periodo_cuatrimestre is not None:
            pago_obj = conn.execute(
                "SELECT estado FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
                (mat, int(payload.periodo_cuatrimestre)),
            ).fetchone()
            if pago_obj and pago_obj["estado"] in ESTADOS_PAGO_SALDADO:
                raise HTTPException(
                    status_code=409,
                    detail=f"El {payload.periodo_cuatrimestre}° cuatrimestre ya se encuentra saldado ({pago_obj['estado']}); no procede solicitar beca sobre un periodo cubierto.",
                )
        else:
            pend_any = conn.execute(
                "SELECT 1 FROM pagos_cuatrimestres WHERE matricula = ? AND estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA') LIMIT 1",
                (mat,),
            ).fetchone()
            if not pend_any:
                raise HTTPException(
                    status_code=409,
                    detail=f"No existe un cuatrimestre pendiente de pago para {mat} sobre el cual solicitar beca.",
                )
        try:
            cur = conn.execute(
                """
                INSERT INTO becas_solicitudes (
                    matricula, tipo_beca, porcentaje_solicitado, periodo_cuatrimestre, motivo, estado, creado_en
                ) VALUES (?, ?, ?, ?, ?, 'SOLICITADA', ?)
                """,
                (mat, payload.tipo_beca, payload.porcentaje_solicitado, payload.periodo_cuatrimestre, motivo_clean, ahora),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una solicitud o beca activa concurrente para {mat}.",
            ) from exc
        beca_id = cur.lastrowid
    registrar_bitacora(
        mat,
        _actor_label(user, "Becas"),
        "solicitar_beca",
        f"Solicitud #{beca_id} de beca {payload.tipo_beca} ({payload.porcentaje_solicitado}%).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": beca_id,
        "matricula": mat,
        "tipo_beca": payload.tipo_beca,
        "porcentaje_solicitado": payload.porcentaje_solicitado,
        "periodo_cuatrimestre": payload.periodo_cuatrimestre,
        "estado": "SOLICITADA",
    }


@router.get("/becas/{matricula}")
def listar_becas(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    if not obtener_resumen_alumno(mat):
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    with get_connection() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM becas_solicitudes WHERE matricula = ? ORDER BY id DESC", (mat,)
            ).fetchall()
        ]
    return {"matricula": mat, "becas": rows}


@router.post("/becas/{beca_id}/dictaminar")
def dictaminar_beca(
    beca_id: int,
    payload: BecaDictamenRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    init_db()
    seed_db()
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    obs = limpiar_y_validar_texto(payload.observaciones or payload.decision, "observaciones", min_len=2, max_len=300)

    if payload.decision == "APROBADA" and payload.porcentaje_aprobado <= 0:
        raise HTTPException(status_code=400, detail="Para aprobar una beca indica un porcentaje_aprobado > 0.")

    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        beca = conn.execute("SELECT * FROM becas_solicitudes WHERE id = ?", (beca_id,)).fetchone()
        if not beca:
            raise HTTPException(status_code=404, detail=f"Solicitud de beca {beca_id} no encontrada.")
        if beca["estado"] not in {"SOLICITADA", "PENDIENTE"}:
            raise HTTPException(
                status_code=409,
                detail=f"La beca #{beca_id} ya fue dictaminada ({beca['estado']}). Para retirar una beca aprobada usa /revocar.",
            )

        mat = beca["matricula"]
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if al_row and al_row["estado_academico"] == "BAJA_DEFINITIVA":
            raise HTTPException(
                status_code=409,
                detail="No es posible dictaminar becas para un alumno en BAJA_DEFINITIVA.",
            )
        if payload.decision == "APROBADA":
            otra_aprobada = conn.execute(
                "SELECT id FROM becas_solicitudes WHERE matricula = ? AND estado = 'APROBADA' AND id != ?",
                (mat, beca_id),
            ).fetchone()
            if otra_aprobada:
                raise HTTPException(
                    status_code=409,
                    detail=f"El alumno ya cuenta con una beca aprobada vigente (#{otra_aprobada['id']}). Revócala antes de aprobar otra.",
                )

        pct = payload.porcentaje_aprobado if payload.decision == "APROBADA" else 0
        cuatri_aplicado = None
        descuento_mxn = 0.0
        cargo_estado = None
        monto_neto_cuatri = None

        if payload.decision == "APROBADA":
            target_cuatri = payload.periodo_cuatrimestre or beca["periodo_cuatrimestre"]
            if target_cuatri:
                pend = conn.execute(
                    "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ? AND estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA')",
                    (mat, int(target_cuatri)),
                ).fetchone()
            else:
                pend = conn.execute(
                    "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA') ORDER BY cuatrimestre ASC LIMIT 1",
                    (mat,),
                ).fetchone()
            if not pend:
                raise HTTPException(
                    status_code=409,
                    detail="No existe un cuatrimestre pendiente de pago para aplicar la beca en este periodo.",
                )
            cuatri_aplicado = int(pend["cuatrimestre"])
            det_pend = calcular_detalle_pago(dict(pend))
            descuento_mxn = round(float(pend["monto"]) * pct / 100.0, 2)
            neto_calc = round(max(0.0, float(pend["monto"]) - descuento_mxn + float(det_pend["recargo_mxn"])), 2)
            monto_neto_cuatri = neto_calc
            if pct >= 100 or neto_calc <= 0.0:
                cargo_estado = "CUBIERTO_POR_BECA"
                monto_neto_cuatri = 0.0
                conn.execute(
                    """
                    UPDATE pagos_cuatrimestres
                    SET beca_descuento_mxn = ?, recargo_mxn = 0.0, estado = 'CUBIERTO_POR_BECA',
                        metodo_pago = 'BECA_100', fecha_pago = ?, monto_pagado_mxn = 0.0, requiere_comprobante_fisico = 0
                    WHERE id = ?
                    """,
                    (descuento_mxn, ahora, pend["id"]),
                )
                conn.execute(
                    """
                    INSERT INTO ledger_financiero (matricula, cuatrimestre, tipo_evento, monto_mxn, referencia, detalle, actor_usuario, creado_en)
                    VALUES (?, ?, 'EXENCION_BECA_100', 0.0, ?, ?, ?, ?)
                    """,
                    (mat, cuatri_aplicado, f"BECA-{beca_id}", f"Beca #{beca_id} ({pct}%) cubrió el 100% del {cuatri_aplicado}° cuatrimestre.", user["username"], ahora),
                )
            else:
                cargo_estado = pend["estado"]
                conn.execute(
                    "UPDATE pagos_cuatrimestres SET beca_descuento_mxn = ? WHERE id = ?",
                    (descuento_mxn, pend["id"]),
                )

        periodo_guardado = (
            cuatri_aplicado
            if payload.decision == "APROBADA"
            else (payload.periodo_cuatrimestre or beca["periodo_cuatrimestre"])
        )
        conn.execute(
            """
            UPDATE becas_solicitudes
            SET estado = ?, porcentaje_aprobado = ?, periodo_cuatrimestre = ?, dictaminado_por = ?, observaciones = ?, dictaminado_en = ?
            WHERE id = ?
            """,
            (payload.decision, pct, periodo_guardado, user["username"], obs, ahora, beca_id),
        )
        if payload.decision == "APROBADA":
            evaluar_requisitos_titulacion(conn, mat)

        msg_notif = (
            f"Tu solicitud de beca ({beca['tipo_beca']}) fue APROBADA con {pct}% de descuento"
            + (
                f" cubriendo el 100% del {cuatri_aplicado}° cuatrimestre (estado CUBIERTO_POR_BECA, saldo $0.00 MXN)."
                if cargo_estado == "CUBIERTO_POR_BECA"
                else (f" vigente para el {cuatri_aplicado}° cuatrimestre (-${descuento_mxn:,.2f} MXN)." if cuatri_aplicado else ".")
            )
            if payload.decision == "APROBADA"
            else f"Tu solicitud de beca ({beca['tipo_beca']}) fue RECHAZADA. Motivo: {obs}"
        )
        crear_notificacion(conn, mat, "FINANZAS", f"Dictamen de beca: {payload.decision}", msg_notif)

    registrar_bitacora(
        mat,
        _actor_label(user, "Becas"),
        "dictaminar_beca",
        f"Beca #{beca_id} -> {payload.decision} ({pct}%, periodo cuatri {cuatri_aplicado}, cargo {cargo_estado}).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": beca_id,
        "matricula": mat,
        "estado": payload.decision,
        "porcentaje_aprobado": pct,
        "cuatrimestre_aplicado": cuatri_aplicado,
        "periodo_cuatrimestre": periodo_guardado,
        "descuento_mxn": descuento_mxn,
        "cargo_estado": cargo_estado,
        "monto_neto_cuatrimestre": monto_neto_cuatri,
    }


@router.post("/becas/{beca_id}/revocar")
def revocar_beca(
    beca_id: int,
    payload: BecaRevocarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    init_db()
    seed_db()
    motivo = limpiar_y_validar_texto(payload.motivo, "motivo", min_len=5, max_len=300)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        beca = conn.execute("SELECT * FROM becas_solicitudes WHERE id = ?", (beca_id,)).fetchone()
        if not beca:
            raise HTTPException(status_code=404, detail=f"Beca {beca_id} no encontrada.")
        if beca["estado"] != "APROBADA":
            raise HTTPException(
                status_code=409,
                detail=f"Solo se pueden revocar becas APROBADA (estado actual: {beca['estado']}).",
            )
        mat = beca["matricula"]
        periodo = beca["periodo_cuatrimestre"]
        if periodo is not None:
            pago_periodo = conn.execute(
                "SELECT estado, beca_descuento_mxn FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
                (mat, int(periodo)),
            ).fetchone()
            if pago_periodo and pago_periodo["estado"] == "PAGADO_CONCILIADO" and float(pago_periodo["beca_descuento_mxn"] or 0.0) > 0:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"La beca #{beca_id} ya fue aplicada y liquidada en el pago conciliado del {periodo}° cuatrimestre "
                        f"(libro mayor inmutable); su porcentaje histórico ({beca['porcentaje_aprobado']}%) y descuento se conservan."
                    ),
                )
        else:
            pagado_con_desc = conn.execute(
                "SELECT cuatrimestre FROM pagos_cuatrimestres WHERE matricula = ? AND estado = 'PAGADO_CONCILIADO' AND beca_descuento_mxn > 0 LIMIT 1",
                (mat,),
            ).fetchone()
            if pagado_con_desc:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"La beca #{beca_id} ya fue aplicada a un pago conciliado ({pagado_con_desc['cuatrimestre']}° cuatrimestre); "
                        "no puede revocarse retroactivamente sobre un libro mayor inmutable."
                    ),
                )

        conn.execute(
            """
            UPDATE becas_solicitudes
            SET estado = 'REVOCADA', revocada_por = ?, revocada_en = ?, observaciones = ?
            WHERE id = ?
            """,
            (user["username"], ahora, f"REVOCADA (pct previo {beca['porcentaje_aprobado']}%): {motivo}", beca_id),
        )
        # Limpiar descuento únicamente de cargos NO pagados (pagos conciliados son inmutables)
        if periodo is not None:
            conn.execute(
                """
                UPDATE pagos_cuatrimestres
                SET beca_descuento_mxn = 0.0,
                    estado = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN 'PENDIENTE' ELSE estado END,
                    metodo_pago = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN 'SPEI' ELSE metodo_pago END,
                    fecha_pago = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN NULL ELSE fecha_pago END,
                    monto_pagado_mxn = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN NULL ELSE monto_pagado_mxn END
                WHERE matricula = ? AND cuatrimestre = ? AND estado != 'PAGADO_CONCILIADO'
                """,
                (mat, int(periodo)),
            )
        else:
            conn.execute(
                """
                UPDATE pagos_cuatrimestres
                SET beca_descuento_mxn = 0.0,
                    estado = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN 'PENDIENTE' ELSE estado END,
                    metodo_pago = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN 'SPEI' ELSE metodo_pago END,
                    fecha_pago = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN NULL ELSE fecha_pago END,
                    monto_pagado_mxn = CASE WHEN estado = 'CUBIERTO_POR_BECA' THEN NULL ELSE monto_pagado_mxn END
                WHERE matricula = ? AND estado != 'PAGADO_CONCILIADO'
                """,
                (mat,),
            )
        evaluar_requisitos_titulacion(conn, mat)
        conn.execute(
            """
            INSERT INTO ledger_financiero (matricula, cuatrimestre, tipo_evento, monto_mxn, referencia, detalle, actor_usuario, creado_en)
            VALUES (?, ?, 'REVOCACION_BECA', 0.0, ?, ?, ?, ?)
            """,
            (mat, int(periodo) if periodo is not None else None, f"BECA-{beca_id}", f"Beca #{beca_id} revocada antes de pago: {motivo}", user["username"], ahora),
        )
        adeudo_act = calcular_adeudo_neto(mat, conn)
        crear_notificacion(
            conn,
            mat,
            "FINANZAS",
            f"Beca #{beca_id} revocada",
            f"Tu beca fue revocada por {user['username']}: {motivo}. Adeudo neto actualizado: ${adeudo_act['adeudo_total_neto']:,.2f} MXN.",
        )

    registrar_bitacora(
        mat,
        _actor_label(user, "Becas"),
        "revocar_beca",
        f"Beca #{beca_id} -> REVOCADA ({motivo}).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": beca_id,
        "matricula": mat,
        "estado": "REVOCADA",
        "adeudo_total_neto": adeudo_act["adeudo_total_neto"],
    }


# ---------------------------------------------------------------------------
# 2. Recargos por pago tardío y condonación
# ---------------------------------------------------------------------------


@router.post("/pagos/recargos/configurar")
def configurar_recargo(
    payload: RecargoConfigRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    mat = normalizar_matricula(payload.matricula)
    init_db()
    seed_db()
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al_row:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        if al_row["estado_academico"] == "BAJA_DEFINITIVA":
            raise HTTPException(
                status_code=409,
                detail="No se pueden configurar recargos para un alumno en BAJA_DEFINITIVA.",
            )
        pago = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, payload.cuatrimestre),
        ).fetchone()
        if not pago:
            raise HTTPException(status_code=404, detail=f"No existe cargo del cuatrimestre {payload.cuatrimestre} para {mat}.")
        if pago["estado"] in ESTADOS_PAGO_SALDADO:
            raise HTTPException(status_code=409, detail=f"El cuatrimestre ya está saldado ({pago['estado']}).")
        if int(pago["recargo_condonado"] or 0) == 1:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"El recargo del {payload.cuatrimestre}° cuatrimestre tiene una condonación auditada vigente "
                    f"(${float(pago['recargo_condonado_mxn'] or 0):,.2f} MXN, autorizada por {pago['condonado_por'] or 'finanzas'}); "
                    "no puede reconfigurarse ni re-cobrarse."
                ),
            )

        dt_fv = datetime.strptime(payload.fecha_vencimiento, "%Y-%m-%d").date()
        recargo_mxn = round(float(pago["monto"]) * payload.recargo_pct / 100.0, 2) if dt_fv < date.today() else 0.0
        conn.execute(
            """
            UPDATE pagos_cuatrimestres
            SET fecha_vencimiento = ?, recargo_pct = ?, recargo_mxn = ?
            WHERE id = ?
            """,
            (payload.fecha_vencimiento, payload.recargo_pct, recargo_mxn, pago["id"]),
        )
        adeudo_info = calcular_adeudo_neto(mat, conn)
        pago_upd = next((p for p in adeudo_info["pagos"] if int(p["cuatrimestre"]) == int(payload.cuatrimestre)), calcular_detalle_pago(dict(pago)))
        if recargo_mxn > 0:
            crear_notificacion(
                conn,
                mat,
                "FINANZAS",
                f"Recargo aplicado al {payload.cuatrimestre}° cuatrimestre",
                f"Fecha vencida ({payload.fecha_vencimiento}). Se aplicó recargo de ${recargo_mxn:,.2f} MXN ({payload.recargo_pct}%).",
            )

    registrar_bitacora(
        mat,
        _actor_label(user, "Finanzas"),
        "configurar_recargo",
        f"Recargo {payload.recargo_pct}% (${recargo_mxn:,.2f}) configurado en cuatrimestre {payload.cuatrimestre}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "matricula": mat, "cuatrimestre": payload.cuatrimestre, "pago": pago_upd}


@router.post("/pagos/recargos/condonar")
def condonar_recargo(
    payload: RecargoCondonarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    mat = normalizar_matricula(payload.matricula)
    init_db()
    seed_db()
    motivo_clean = limpiar_y_validar_texto(payload.motivo, "motivo", min_len=3, max_len=250)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al_row:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        if al_row["estado_academico"] == "BAJA_DEFINITIVA":
            raise HTTPException(
                status_code=409,
                detail="No se pueden condonar recargos para un alumno en BAJA_DEFINITIVA.",
            )
        pago = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, payload.cuatrimestre),
        ).fetchone()
        if not pago:
            raise HTTPException(status_code=404, detail=f"No existe cargo del cuatrimestre {payload.cuatrimestre} para {mat}.")
        if pago["estado"] in ESTADOS_PAGO_SALDADO:
            raise HTTPException(
                status_code=409,
                detail="No se puede condonar un recargo sobre un pago ya conciliado o cubierto (libro mayor inmutable).",
            )
        if int(pago["recargo_condonado"] or 0) == 1:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"El recargo del {payload.cuatrimestre}° cuatrimestre ya fue condonado anteriormente "
                    f"(${float(pago['recargo_condonado_mxn'] or 0):,.2f} MXN, autorizada por {pago['condonado_por'] or 'finanzas'})."
                ),
            )
        recargo_previo = float(calcular_detalle_pago(dict(pago))["recargo_mxn"])
        if recargo_previo <= 0.0:
            raise HTTPException(
                status_code=409,
                detail=f"No existe un recargo vigente (> $0.00 MXN) por condonar en el {payload.cuatrimestre}° cuatrimestre.",
            )
        ahora_cond = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            UPDATE pagos_cuatrimestres
            SET recargo_mxn = 0.0, recargo_condonado = 1, recargo_condonado_mxn = ?, condonado_por = ?
            WHERE id = ?
            """,
            (recargo_previo, user["username"], pago["id"]),
        )
        conn.execute(
            """
            INSERT INTO ledger_financiero (matricula, cuatrimestre, tipo_evento, monto_mxn, referencia, detalle, actor_usuario, creado_en)
            VALUES (?, ?, 'CONDONACION_RECARGO', ?, ?, ?, ?, ?)
            """,
            (mat, payload.cuatrimestre, recargo_previo, f"C{payload.cuatrimestre}", motivo_clean, user["username"], ahora_cond),
        )
        crear_notificacion(
            conn,
            mat,
            "FINANZAS",
            f"Recargo condonado en {payload.cuatrimestre}° cuatrimestre",
            f"Finanzas ({user['username']}) condonó el recargo por mora (${recargo_previo:,.2f} MXN): {motivo_clean}.",
        )
        adeudo_info = calcular_adeudo_neto(mat, conn)
        pago_upd = next((p for p in adeudo_info["pagos"] if int(p["cuatrimestre"]) == int(payload.cuatrimestre)), calcular_detalle_pago(dict(pago)))

    registrar_bitacora(
        mat,
        _actor_label(user, "Finanzas"),
        "condonar_recargo",
        f"Recargo de ${recargo_previo:,.2f} MXN condonado en cuatrimestre {payload.cuatrimestre}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "matricula": mat, "cuatrimestre": payload.cuatrimestre, "recargo_condonado_mxn": recargo_previo, "pago": pago_upd}


# ---------------------------------------------------------------------------
# 3. Bajas temporales / definitivas y reinscripción
# ---------------------------------------------------------------------------


@router.post("/bajas/solicitar")
def solicitar_baja(
    payload: BajaSolicitudRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, payload.matricula, ADMIN_STAFF_ROLES)
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    est_actual = res["alumno"].get("estado_academico") or "ACTIVO"
    if est_actual in {"BAJA_DEFINITIVA", "TITULADO"}:
        raise HTTPException(status_code=409, detail=f"El alumno ya se encuentra en {est_actual}.")
    if est_actual == "BAJA_TEMPORAL" and payload.tipo_baja == "BAJA_TEMPORAL":
        raise HTTPException(
            status_code=409,
            detail="Ya te encuentras en baja temporal. Si deseas volver a clases, usa la opción 'Solicitar reingreso'.",
        )
    motivo_clean = limpiar_y_validar_texto(payload.motivo, "motivo", min_len=5, max_len=300)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        pend_baja = conn.execute(
            "SELECT id, tipo_baja FROM bajas_solicitudes WHERE matricula = ? AND estado = 'PENDIENTE' LIMIT 1",
            (mat,),
        ).fetchone()
        if pend_baja:
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una solicitud de baja pendiente (#{pend_baja['id']}, {pend_baja['tipo_baja']}).",
            )
        try:
            cur = conn.execute(
                """
                INSERT INTO bajas_solicitudes (matricula, tipo_baja, motivo, estado, creado_en)
                VALUES (?, ?, ?, 'PENDIENTE', ?)
                """,
                (mat, payload.tipo_baja, motivo_clean, ahora),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una solicitud de baja pendiente concurrente para {mat}.",
            ) from exc
        baja_id = cur.lastrowid
    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "solicitar_baja",
        f"Solicitud #{baja_id} de {payload.tipo_baja} registrada.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "id": baja_id, "matricula": mat, "tipo_baja": payload.tipo_baja, "estado": "PENDIENTE"}


@router.get("/bajas/{matricula}")
def listar_bajas(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    return {"matricula": mat, "estado_academico": res["alumno"].get("estado_academico", "ACTIVO"), "bajas": res["bajas"]}


@router.post("/bajas/{baja_id}/resolver")
def resolver_baja(
    baja_id: int,
    payload: BajaResolverRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    obs = limpiar_y_validar_texto(payload.observaciones or payload.decision, "observaciones", min_len=2, max_len=300)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        baja = conn.execute("SELECT * FROM bajas_solicitudes WHERE id = ?", (baja_id,)).fetchone()
        if not baja:
            raise HTTPException(status_code=404, detail=f"Solicitud de baja {baja_id} no encontrada.")
        if baja["estado"] != "PENDIENTE":
            raise HTTPException(
                status_code=409,
                detail=f"La solicitud de baja #{baja_id} ya fue resuelta ({baja['estado']}).",
            )
        mat = baja["matricula"]
        conn.execute(
            """
            UPDATE bajas_solicitudes
            SET estado = ?, autorizado_por = ?, observaciones = ?, resuelto_en = ?
            WHERE id = ?
            """,
            (payload.decision, user["username"], obs, ahora, baja_id),
        )
        if payload.decision == "AUTORIZADA":
            conn.execute(
                "UPDATE alumnos SET estado_academico = ? WHERE matricula = ?",
                (baja["tipo_baja"], mat),
            )
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        estado_academico_real = al_row["estado_academico"] if al_row else "ACTIVO"
        crear_notificacion(
            conn,
            mat,
            "TRAMITE",
            f"Solicitud de {baja['tipo_baja']}: {payload.decision}",
            f"Control Escolar resolvió tu solicitud como {payload.decision}. {obs}",
        )
    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "resolver_baja",
        f"Baja #{baja_id} ({baja['tipo_baja']}) -> {payload.decision} (estado: {estado_academico_real}).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": baja_id,
        "matricula": mat,
        "estado": payload.decision,
        "estado_academico_actual": estado_academico_real,
    }


@router.post("/reinscripcion")
def reinscribir_alumno(
    payload: ReinscripcionRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    # No autoservicio libre: Control Escolar / Coordinación / Admin autorizan reinscripción
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    mat = normalizar_matricula(payload.matricula)
    init_db()
    seed_db()

    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        est_acad = al["estado_academico"] or "ACTIVO"
        if est_acad in {"BAJA_DEFINITIVA", "EGRESADO", "TITULADO"}:
            raise HTTPException(
                status_code=409,
                detail=f"No procede reinscripción para alumno en estado {est_acad}.",
            )

        adeudo_info = calcular_adeudo_neto(mat, conn)
        if adeudo_info["cantidad_pendientes"] > 0 or adeudo_info["adeudo_total_neto"] > 0:
            raise HTTPException(
                status_code=409,
                detail=f"No se puede reinscribir con adeudos pendientes (${adeudo_info['adeudo_total_neto']:,.2f} MXN).",
            )

        cuatri_actual = int(al["cuatrimestre_actual"])
        plan = int(al["cuatrimestres_plan"] or 9)
        if cuatri_actual >= plan:
            raise HTTPException(status_code=409, detail=f"El alumno ya alcanzó el último cuatrimestre del plan ({plan}°).")

        total_mats = conn.execute(
            "SELECT COUNT(*) FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ?",
            (mat, cuatri_actual),
        ).fetchone()[0]
        acta_row = conn.execute(
            "SELECT estado FROM actas_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, cuatri_actual),
        ).fetchone()
        cursando_cnt = conn.execute(
            "SELECT COUNT(*) FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? AND estado = 'CURSANDO'",
            (mat, cuatri_actual),
        ).fetchone()[0]

        ahora_reins = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cerro_baja_temporal = False
        if est_acad == "BAJA_TEMPORAL":
            # El reingreso desde BAJA_TEMPORAL cierra el acta interrumpida y pasa materias inconclusas a BAJA neutra.
            conn.execute(
                """
                UPDATE boletas_kardex
                SET estado = 'BAJA', calificacion = 0.0, creditos = 0,
                    acta_cerrada = 1, acta_cerrada_por = ?, acta_cerrada_en = ?
                WHERE matricula = ? AND cuatrimestre = ? AND estado = 'CURSANDO'
                """,
                (user["username"], ahora_reins, mat, cuatri_actual),
            )
            conn.execute(
                """
                UPDATE boletas_kardex
                SET acta_cerrada = 1,
                    acta_cerrada_por = COALESCE(acta_cerrada_por, ?),
                    acta_cerrada_en = COALESCE(acta_cerrada_en, ?)
                WHERE matricula = ? AND cuatrimestre = ? AND acta_cerrada = 0
                """,
                (user["username"], ahora_reins, mat, cuatri_actual),
            )
            conn.execute(
                """
                INSERT INTO actas_cuatrimestres (matricula, cuatrimestre, estado, cerrada_por, cerrada_en)
                VALUES (?, ?, 'CERRADA', ?, ?)
                ON CONFLICT(matricula, cuatrimestre) DO UPDATE SET
                    estado = 'CERRADA', cerrada_por = excluded.cerrada_por, cerrada_en = excluded.cerrada_en
                """,
                (mat, cuatri_actual, user["username"], ahora_reins),
            )
            conn.execute(
                "UPDATE inscripciones_cuatrimestre SET estado = 'BAJA_TEMPORAL' WHERE matricula = ? AND cuatrimestre = ?",
                (mat, cuatri_actual),
            )
            cerro_baja_temporal = True
        elif int(total_mats) > 0:
            if not acta_row or acta_row["estado"] != "CERRADA" or int(cursando_cnt) > 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"El acta del {cuatri_actual}° cuatrimestre debe estar cerrada y sin materias en curso antes de reinscribir.",
                )
            conn.execute(
                "UPDATE inscripciones_cuatrimestre SET estado = 'CONCLUIDA' WHERE matricula = ? AND cuatrimestre = ?",
                (mat, cuatri_actual),
            )
        else:
            conn.execute(
                "UPDATE inscripciones_cuatrimestre SET estado = 'CONCLUIDA' WHERE matricula = ? AND cuatrimestre = ?",
                (mat, cuatri_actual),
            )

        # Cerrar como CONCLUIDA cualquier beca aprobada perteneciente a periodos anteriores ya conciliados
        conn.execute(
            """
            UPDATE becas_solicitudes
            SET estado = 'CONCLUIDA'
            WHERE matricula = ? AND estado = 'APROBADA'
              AND (periodo_cuatrimestre IS NULL OR periodo_cuatrimestre <= ?)
            """,
            (mat, cuatri_actual),
        )

        next_c = cuatri_actual + 1
        ult_pago = conn.execute(
            "SELECT monto FROM pagos_cuatrimestres WHERE matricula = ? ORDER BY cuatrimestre DESC LIMIT 1",
            (mat,),
        ).fetchone()
        monto_base = float(ult_pago["monto"]) if ult_pago else 3450.0

        import hashlib
        seed_num = int(hashlib.sha256(mat.encode("utf-8")).hexdigest()[:6], 16) % 900 + 100
        clabe = generar_clabe_valida(seed_num, next_c)
        fv = "2027-01-20"
        try:
            conn.execute(
                """
                INSERT INTO pagos_cuatrimestres (
                    matricula, cuatrimestre, concepto, monto, beca_descuento_mxn, fecha_vencimiento, recargo_pct,
                    clabe_dinamica_spei, clave_rastreo_cep, estado, fecha_pago, requiere_comprobante_fisico
                ) VALUES (?, ?, ?, ?, 0.0, ?, 10.0, ?, NULL, 'PENDIENTE', NULL, 0)
                """,
                (mat, next_c, f"Colegiatura e Inscripción {next_c}° Cuatrimestre", monto_base, fv, clabe),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Conflicto de concurrencia o registro duplicado para el {next_c}° cuatrimestre.",
            ) from exc

        # Crear materias del nuevo cuatrimestre y su acta abierta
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
            """
            INSERT INTO actas_cuatrimestres (matricula, cuatrimestre, estado)
            VALUES (?, ?, 'ABIERTA')
            ON CONFLICT(matricula, cuatrimestre) DO UPDATE SET
                estado = CASE
                    WHEN NOT EXISTS (
                        SELECT 1 FROM boletas_kardex bk
                        WHERE bk.matricula = excluded.matricula AND bk.cuatrimestre = excluded.cuatrimestre
                    ) THEN 'ABIERTA'
                    ELSE actas_cuatrimestres.estado
                END,
                cerrada_por = CASE
                    WHEN NOT EXISTS (
                        SELECT 1 FROM boletas_kardex bk
                        WHERE bk.matricula = excluded.matricula AND bk.cuatrimestre = excluded.cuatrimestre
                    ) THEN NULL
                    ELSE actas_cuatrimestres.cerrada_por
                END,
                cerrada_en = CASE
                    WHEN NOT EXISTS (
                        SELECT 1 FROM boletas_kardex bk
                        WHERE bk.matricula = excluded.matricula AND bk.cuatrimestre = excluded.cuatrimestre
                    ) THEN NULL
                    ELSE actas_cuatrimestres.cerrada_en
                END
            """,
            (mat, next_c),
        )
        mod_actual = al["modalidad"] or f"Plan Cuatrimestral · {next_c}° Cuatri"
        if re.match(r"^Plan Cuatrimestral · \d+° Cuatri$", str(mod_actual).strip()):
            mod_nueva = f"Plan Cuatrimestral · {next_c}° Cuatri"
        else:
            mod_nueva = mod_actual
        conn.execute(
            "UPDATE alumnos SET cuatrimestre_actual = ?, estado_academico = 'ACTIVO', modalidad = ? WHERE matricula = ?",
            (next_c, mod_nueva, mat),
        )
        grupo_nuevo = asignar_o_crear_grupo_automatico(
            conn,
            matricula=mat,
            carrera=al["carrera"],
            cuatrimestre=next_c,
            plantel=al["plantel"],
            turno=al["turno"] or "MATUTINO",
            actor_usuario=user["username"],
            cuatrimestre_objetivo=next_c,
        )
        evaluar_requisitos_titulacion(conn, mat)
        crear_notificacion(
            conn,
            mat,
            "ACADEMICO",
            f"Reinscripción al {next_c}° cuatrimestre",
            f"Reinscripción autorizada en grupo {grupo_nuevo['clave_grupo']} con {len(materias_nuevas)} materias inscritas y cargo por ${monto_base:,.2f} MXN (CLABE {clabe}).",
        )

    if cerro_baja_temporal:
        registrar_bitacora(
            mat,
            _actor_label(user, "Control Escolar"),
            "cerrar_acta",
            f"Acta del {cuatri_actual}° cuatrimestre cerrada automáticamente por reingreso desde BAJA_TEMPORAL.",
            actor_usuario=user["username"],
            actor_rol=user["rol"],
        )
    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "reinscripcion",
        f"Alumno reinscrito al {next_c}° cuatrimestre (grupo {grupo_nuevo['clave_grupo']}, turno {grupo_nuevo['turno']}) con {len(materias_nuevas)} materias.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "matricula": mat,
        "nuevo_cuatrimestre": next_c,
        "estado_academico": "ACTIVO",
        "grupo_asignado": grupo_nuevo["clave_grupo"],
        "plantel": grupo_nuevo["plantel"],
        "turno": grupo_nuevo["turno"],
        "materias_inscritas": len(materias_nuevas),
        "cargo_generado": round(monto_base, 2),
        "beca_descuento_mxn": 0.0,
        "clabe_dinamica_spei": clabe,
    }


@router.post("/reingresos/solicitar")
def solicitar_reingreso(
    payload: ReingresoSolicitarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, payload.matricula, {"control_escolar", "coordinacion", "admin"})
    res = solicitar_reingreso_db(
        matricula=mat,
        motivo=payload.motivo,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 404), detail=res.get("error", "No encontrado."))
    return res


@router.get("/reingresos/{matricula}")
def listar_reingresos(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    return {
        "matricula": mat,
        "estado_academico": res["alumno"].get("estado_academico", "ACTIVO"),
        "reingresos": res.get("reingresos", []),
    }


@router.post("/reingresos/{reingreso_id}/resolver")
def resolver_reingreso(
    reingreso_id: int,
    payload: ReingresoResolverRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_roles_dep("control_escolar", "coordinacion", "admin")),
) -> dict[str, Any]:
    idem_key = request.headers.get("Idempotency-Key") or request.headers.get("X-Idempotency-Key") or ""
    if idem_key:
        cached = buscar_idempotencia(idem_key, user["username"], f"/api/reingresos/{reingreso_id}/resolver")
        if cached:
            return cached["body"]
    res = resolver_reingreso_db(
        reingreso_id=reingreso_id,
        decision=payload.decision,
        motivo=payload.motivo,
        observaciones=payload.observaciones,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    if not res.get("ok"):
        raise HTTPException(status_code=int(res.get("http_status") or 404), detail=res.get("error", "No encontrado."))
    if idem_key:
        guardar_idempotencia(idem_key, user["username"], f"/api/reingresos/{reingreso_id}/resolver", 200, res)
    return res


# ---------------------------------------------------------------------------
# 4. Exámenes extraordinarios y 5. Captura de calificaciones / actas (docente)
# ---------------------------------------------------------------------------


@router.get("/docente/materias")
def listar_materias_docente(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Devuelve únicamente las materias asignadas al docente (mínimo privilegio sin datos financieros)."""
    require_staff(user, {"docente", "control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    with get_connection() as conn:
        if user["rol"] == "docente":
            rows = conn.execute(
                """
                SELECT DISTINCT b.matricula, a.nombre AS nombre_alumno, a.carrera, b.cuatrimestre, b.clave_materia,
                       b.materia, b.calificacion, b.creditos, b.estado, b.acta_cerrada
                FROM boletas_kardex b
                JOIN alumnos a ON a.matricula = b.matricula
                WHERE EXISTS (
                    SELECT 1 FROM docente_asignaciones da
                    WHERE da.username = ? AND da.matricula = b.matricula
                      AND (da.cuatrimestre = 0 OR da.cuatrimestre = b.cuatrimestre)
                      AND (da.clave_materia = '*' OR UPPER(da.clave_materia) = UPPER(b.clave_materia))
                )
                OR EXISTS (
                    SELECT 1 FROM alumno_grupos ag
                    JOIN grupo_horarios gh ON gh.grupo_id = ag.grupo_id
                    WHERE ag.matricula = b.matricula AND gh.docente_usuario = ?
                      AND UPPER(gh.clave_materia) = UPPER(b.clave_materia)
                )
                ORDER BY b.matricula, b.cuatrimestre DESC, b.clave_materia ASC
                """,
                (user["username"], user["username"]),
            ).fetchall()
            asignados = conn.execute(
                """
                SELECT DISTINCT a.matricula, a.nombre, a.carrera, a.cuatrimestre_actual
                FROM alumnos a
                WHERE EXISTS (
                    SELECT 1 FROM docente_asignaciones da WHERE da.username = ? AND da.matricula = a.matricula
                )
                OR EXISTS (
                    SELECT 1 FROM alumno_grupos ag
                    JOIN grupo_horarios gh ON gh.grupo_id = ag.grupo_id
                    WHERE ag.matricula = a.matricula AND gh.docente_usuario = ?
                )
                ORDER BY a.matricula
                """,
                (user["username"], user["username"]),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT b.matricula, a.nombre AS nombre_alumno, a.carrera, b.cuatrimestre, b.clave_materia,
                       b.materia, b.calificacion, b.creditos, b.estado, b.acta_cerrada
                FROM boletas_kardex b
                JOIN alumnos a ON a.matricula = b.matricula
                ORDER BY b.matricula, b.cuatrimestre DESC, b.id ASC
                """
            ).fetchall()
            asignados = conn.execute(
                "SELECT matricula, nombre, carrera, cuatrimestre_actual FROM alumnos ORDER BY matricula"
            ).fetchall()
    return {"docente": user["username"], "alumnos_asignados": [dict(a) for a in asignados], "materias": [dict(r) for r in rows]}


@router.get("/docente/alumnos/{matricula}/academico")
def obtener_academico_docente(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Vista académica acotada para rol docente (sin pagos, becas, documentos ni notificaciones)."""
    require_staff(user, {"docente", "control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        al = conn.execute(
            "SELECT matricula, nombre, carrera, modalidad, cuatrimestre_actual, cuatrimestres_plan, promedio_general, creditos_aprobados, creditos_totales, plantel, estado_academico FROM alumnos WHERE matricula = ?",
            (mat,),
        ).fetchone()
        if not al:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        if user["rol"] == "docente":
            asig = conn.execute(
                """
                SELECT 1 FROM docente_asignaciones WHERE username = ? AND matricula = ?
                UNION ALL
                SELECT 1 FROM alumno_grupos ag JOIN grupo_horarios gh ON gh.grupo_id = ag.grupo_id
                WHERE ag.matricula = ? AND gh.docente_usuario = ?
                LIMIT 1
                """,
                (user["username"], mat, mat, user["username"]),
            ).fetchone()
            if not asig:
                raise HTTPException(status_code=403, detail=f"Acceso denegado: no tienes asignado al alumno {mat}.")
        boletas_raw = [dict(r) for r in conn.execute("SELECT * FROM boletas_kardex WHERE matricula = ? ORDER BY cuatrimestre DESC, id ASC", (mat,)).fetchall()]
        boletas = enriquecer_boletas_con_extraordinarios(conn, mat, boletas_raw)
        actas = [dict(r) for r in conn.execute("SELECT * FROM actas_cuatrimestres WHERE matricula = ? ORDER BY cuatrimestre ASC", (mat,)).fetchall()]
        extras = [
            {
                "id": r["id"],
                "cuatrimestre": r["cuatrimestre"],
                "clave_materia": r["clave_materia"],
                "materia": r["materia"],
                "estado": r["estado"],
                "calificacion_extra": r["calificacion_extra"],
                "folio_acta_extra": r["folio_acta_extra"],
            }
            for r in conn.execute("SELECT * FROM examenes_extraordinarios WHERE matricula = ? ORDER BY id DESC", (mat,)).fetchall()
        ]
    return {"alumno": dict(al), "boletas": boletas, "actas_cuatrimestres": actas, "extraordinarios": extras}


@router.post("/docente/asignaciones")
def asignar_docente_materia(
    payload: DocenteAsignacionRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Permite a Control Escolar asignar explícitamente un docente a una matrícula/materia del periodo inscrito."""
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    mat = normalizar_matricula(payload.matricula)
    doc_user = payload.docente_usuario.strip()
    clave = payload.clave_materia.strip().upper()
    with get_connection() as conn:
        u = conn.execute("SELECT username, rol FROM usuarios WHERE username = ? AND rol = 'docente'", (doc_user,)).fetchone()
        if not u:
            raise HTTPException(status_code=404, detail=f"Docente '{doc_user}' no encontrado.")
        al = conn.execute("SELECT cuatrimestre_actual, cuatrimestres_plan, estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        if (al["estado_academico"] or "ACTIVO") == "BAJA_DEFINITIVA":
            raise HTTPException(
                status_code=409,
                detail=f"El alumno {mat} está en BAJA_DEFINITIVA y no puede recibir asignaciones docentes.",
            )
        cuatri_actual = int(al["cuatrimestre_actual"])
        plan = int(al["cuatrimestres_plan"] or 9)
        target_cuatri = int(payload.cuatrimestre) if int(payload.cuatrimestre) > 0 else cuatri_actual
        if target_cuatri < 1 or target_cuatri > plan or target_cuatri > cuatri_actual:
            raise HTTPException(
                status_code=409,
                detail=f"El cuatrimestre {target_cuatri}° no corresponde a un periodo cursado por {mat} (actual: {cuatri_actual}° de {plan}).",
            )
        if clave != "*":
            en_boleta = conn.execute(
                "SELECT 1 FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? AND UPPER(clave_materia) = ? LIMIT 1",
                (mat, target_cuatri, clave),
            ).fetchone()
            en_grupo = conn.execute(
                """
                SELECT 1 FROM alumno_grupos ag
                JOIN grupos g ON g.id = ag.grupo_id
                JOIN grupo_horarios gh ON gh.grupo_id = g.id
                WHERE ag.matricula = ? AND g.cuatrimestre = ? AND UPPER(gh.clave_materia) = ? LIMIT 1
                """,
                (mat, target_cuatri, clave),
            ).fetchone()
            if not en_boleta and not en_grupo:
                raise HTTPException(
                    status_code=409,
                    detail=f"La materia {clave} no pertenece a las inscripciones ni grupo real de {mat} en el {target_cuatri}° cuatrimestre.",
                )
        conn.execute(
            """
            INSERT OR IGNORE INTO docente_asignaciones (username, matricula, cuatrimestre, clave_materia)
            VALUES (?, ?, ?, ?)
            """,
            (doc_user, mat, target_cuatri, clave),
        )
    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "asignar_docente_materia",
        f"Docente {doc_user} asignado a {mat} (cuatri={target_cuatri}, clave={clave}).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "docente_usuario": doc_user, "matricula": mat, "cuatrimestre": target_cuatri, "clave_materia": clave}


@router.post("/calificaciones/capturar")
def capturar_calificacion(
    payload: CapturarCalificacionRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"docente", "control_escolar", "coordinacion", "admin"})
    mat = normalizar_matricula(payload.matricula)
    res_al = obtener_resumen_alumno(mat)
    if not res_al:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    al_data = res_al["alumno"]
    est_acad = al_data.get("estado_academico") or "ACTIVO"
    if est_acad == "BAJA_DEFINITIVA":
        raise HTTPException(
            status_code=409,
            detail=f"No se pueden capturar calificaciones para un alumno en {est_acad}.",
        )
    cuatri_actual = int(al_data["cuatrimestre_actual"])
    plan = int(al_data.get("cuatrimestres_plan") or 9)
    plan_tot = int(al_data.get("creditos_totales") or creditos_totales_plan(al_data.get("carrera") or "ISC", plan))

    clave = limpiar_y_validar_texto(payload.clave_materia, "clave_materia", min_len=2, max_len=30).upper()
    estado_mat = "CURSANDO" if payload.en_curso else ("APROBADA" if payload.calificacion >= 6.0 else "REPROBADA")

    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        try:
            verificar_permiso_docente_materia(conn, user["username"], user["rol"], mat, payload.cuatrimestre, clave)
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        acta = conn.execute(
            "SELECT estado FROM actas_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, payload.cuatrimestre),
        ).fetchone()
        if acta and acta["estado"] == "CERRADA":
            raise HTTPException(
                status_code=409,
                detail=f"El acta del {payload.cuatrimestre}° cuatrimestre ya fue cerrada por Control Escolar; no se permiten altas ni ediciones.",
            )

        if payload.cuatrimestre < 1 or payload.cuatrimestre > plan or payload.cuatrimestre > cuatri_actual:
            raise HTTPException(
                status_code=409,
                detail=f"El cuatrimestre {payload.cuatrimestre}° no corresponde al periodo cursado por el alumno (actual: {cuatri_actual}° de {plan}).",
            )
        if user["rol"] == "docente" and payload.cuatrimestre != cuatri_actual:
            raise HTTPException(
                status_code=409,
                detail=f"El docente solo puede capturar calificaciones en el cuatrimestre en curso del alumno ({cuatri_actual}°).",
            )

        row = conn.execute(
            "SELECT * FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? AND UPPER(clave_materia) = ?",
            (mat, payload.cuatrimestre, clave),
        ).fetchone()
        if row:
            if int(row["acta_cerrada"] or 0) == 1:
                raise HTTPException(
                    status_code=409,
                    detail=f"El acta de {clave} ({payload.cuatrimestre}° cuatri) ya fue cerrada por Control Escolar y no puede editarse.",
                )
            conn.execute(
                """
                UPDATE boletas_kardex
                SET calificacion = ?, estado = ?
                WHERE id = ?
                """,
                (payload.calificacion, estado_mat, row["id"]),
            )
            nombre_mat = row["materia"]
        else:
            raise HTTPException(
                status_code=409,
                detail=f"La materia {clave} no está inscrita para {mat} en el {payload.cuatrimestre}° cuatrimestre; no se pueden crear materias por captura docente.",
            )

        cred_aprob_now = conn.execute(
            "SELECT COALESCE(SUM(creditos), 0) FROM boletas_kardex WHERE matricula = ? AND estado = 'APROBADA'",
            (mat,),
        ).fetchone()[0]
        if int(cred_aprob_now) > plan_tot:
            raise HTTPException(
                status_code=409,
                detail=f"Los créditos aprobados ({cred_aprob_now}) excederían el máximo del plan ({plan_tot}).",
            )

        recalcular_academico_alumno(conn, mat)
        evaluar_requisitos_titulacion(conn, mat)
        crear_notificacion(
            conn,
            mat,
            "ACADEMICO",
            f"Calificación capturada: {nombre_mat}",
            f"Se registró calificación {payload.calificacion:.1f} ({estado_mat}) en {clave} por {user['username']}.",
        )

    registrar_bitacora(
        mat,
        _actor_label(user, "Docente/Control"),
        "capturar_calificacion",
        f"Materia {clave} cuatri {payload.cuatrimestre}: {payload.calificacion:.1f} ({estado_mat}).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "matricula": mat,
        "cuatrimestre": payload.cuatrimestre,
        "clave_materia": clave,
        "calificacion": payload.calificacion,
        "estado": estado_mat,
    }


@router.post("/actas/cerrar")
def cerrar_acta(
    payload: CerrarActaRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    mat = normalizar_matricula(payload.matricula)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al_row = conn.execute("SELECT estado_academico, cuatrimestre_actual, cuatrimestres_plan FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al_row:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        est_acad = al_row["estado_academico"] or "ACTIVO"
        if est_acad == "BAJA_DEFINITIVA":
            raise HTTPException(
                status_code=409,
                detail=f"No se pueden cerrar actas para un alumno en {est_acad}.",
            )
        en_baja = est_acad == "BAJA_TEMPORAL"
        cuatri_actual = int(al_row["cuatrimestre_actual"])
        plan = int(al_row["cuatrimestres_plan"] or 9)
        if payload.cuatrimestre < 1 or payload.cuatrimestre > plan or payload.cuatrimestre > cuatri_actual:
            raise HTTPException(
                status_code=409,
                detail=f"No se puede cerrar el acta del {payload.cuatrimestre}° cuatrimestre: el alumno cursa actualmente el {cuatri_actual}° (plan {plan}).",
            )

        acta_row = conn.execute(
            "SELECT estado FROM actas_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, payload.cuatrimestre),
        ).fetchone()
        abiertas_restantes = 0
        if payload.clave_materia:
            clave = payload.clave_materia.strip().upper()
            row_mat = conn.execute(
                "SELECT id, acta_cerrada, calificacion, estado, creditos FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? AND UPPER(clave_materia) = ?",
                (mat, payload.cuatrimestre, clave),
            ).fetchone()
            if not row_mat:
                raise HTTPException(status_code=404, detail="No se encontró la materia para cerrar acta.")
            if int(row_mat["acta_cerrada"] or 0) == 1:
                raise HTTPException(status_code=409, detail=f"El acta de {clave} ({payload.cuatrimestre}° cuatri) ya estaba cerrada.")
            cal_actual = float(row_mat["calificacion"] or 0.0)
            if row_mat["estado"] == "CURSANDO" and cal_actual <= 0.0 and not en_baja:
                raise HTTPException(
                    status_code=409,
                    detail=f"No se puede cerrar el acta de {clave}: está CURSANDO sin calificación asentada. Captura la calificación primero.",
                )
            if row_mat["estado"] == "CURSANDO" and en_baja:
                nuevo_est, cal_fin, cred_fin = "BAJA", 0.0, 0
            elif row_mat["estado"] == "CURSANDO":
                nuevo_est = "APROBADA" if cal_actual >= 6.0 else "REPROBADA"
                cal_fin, cred_fin = cal_actual, int(row_mat["creditos"] or 0)
            else:
                nuevo_est, cal_fin, cred_fin = row_mat["estado"], cal_actual, int(row_mat["creditos"] or 0)
            cur = conn.execute(
                """
                UPDATE boletas_kardex
                SET acta_cerrada = 1, acta_cerrada_por = ?, acta_cerrada_en = ?, estado = ?, calificacion = ?, creditos = ?
                WHERE id = ?
                """,
                (user["username"], ahora, nuevo_est, cal_fin, cred_fin, row_mat["id"]),
            )
            affected = cur.rowcount
            abiertas_restantes = int(
                conn.execute(
                    "SELECT COUNT(*) FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? AND acta_cerrada = 0",
                    (mat, payload.cuatrimestre),
                ).fetchone()[0]
            )
            acta_estado_res = "CERRADA" if abiertas_restantes == 0 else "ABIERTA"
            if abiertas_restantes == 0:
                conn.execute(
                    """
                    INSERT INTO actas_cuatrimestres (matricula, cuatrimestre, estado, cerrada_por, cerrada_en)
                    VALUES (?, ?, 'CERRADA', ?, ?)
                    ON CONFLICT(matricula, cuatrimestre) DO UPDATE SET
                        estado = 'CERRADA', cerrada_por = excluded.cerrada_por, cerrada_en = excluded.cerrada_en
                    """,
                    (mat, payload.cuatrimestre, user["username"], ahora),
                )
                conn.execute(
                    "UPDATE inscripciones_cuatrimestre SET estado = ? WHERE matricula = ? AND cuatrimestre = ?",
                    ("BAJA_TEMPORAL" if en_baja else "CONCLUIDA", mat, payload.cuatrimestre),
                )
        else:
            if acta_row and acta_row["estado"] == "CERRADA":
                raise HTTPException(status_code=409, detail=f"El acta del {payload.cuatrimestre}° cuatrimestre ya estaba cerrada.")
            filas = conn.execute(
                "SELECT id, clave_materia, calificacion, estado, creditos FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ?",
                (mat, payload.cuatrimestre),
            ).fetchall()
            if not filas and not en_baja:
                raise HTTPException(
                    status_code=409,
                    detail=f"No existen materias inscritas en el {payload.cuatrimestre}° cuatrimestre para cerrar acta.",
                )
            if filas and not en_baja:
                sin_calif = [
                    f["clave_materia"]
                    for f in filas
                    if f["estado"] == "CURSANDO" and float(f["calificacion"] or 0.0) <= 0.0
                ]
                if sin_calif:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"No se puede cerrar el acta del {payload.cuatrimestre}° cuatrimestre porque existen materias CURSANDO "
                            f"sin calificación ({', '.join(sin_calif)}). Asienta calificaciones primero."
                        ),
                    )
            for f in filas:
                cal_actual = float(f["calificacion"] or 0.0)
                if f["estado"] == "CURSANDO" and en_baja:
                    est_fin, cal_fin, cred_fin = "BAJA", 0.0, 0
                elif f["estado"] == "CURSANDO":
                    est_fin = "APROBADA" if cal_actual >= 6.0 else "REPROBADA"
                    cal_fin, cred_fin = cal_actual, int(f["creditos"] or 0)
                else:
                    est_fin, cal_fin, cred_fin = f["estado"], cal_actual, int(f["creditos"] or 0)
                conn.execute(
                    """
                    UPDATE boletas_kardex
                    SET acta_cerrada = 1, acta_cerrada_por = ?, acta_cerrada_en = ?, estado = ?, calificacion = ?, creditos = ?
                    WHERE id = ?
                    """,
                    (user["username"], ahora, est_fin, cal_fin, cred_fin, f["id"]),
                )
            conn.execute(
                """
                INSERT INTO actas_cuatrimestres (matricula, cuatrimestre, estado, cerrada_por, cerrada_en)
                VALUES (?, ?, 'CERRADA', ?, ?)
                ON CONFLICT(matricula, cuatrimestre) DO UPDATE SET
                    estado = 'CERRADA', cerrada_por = excluded.cerrada_por, cerrada_en = excluded.cerrada_en
                """,
                (mat, payload.cuatrimestre, user["username"], ahora),
            )
            conn.execute(
                "UPDATE inscripciones_cuatrimestre SET estado = ? WHERE matricula = ? AND cuatrimestre = ?",
                ("BAJA_TEMPORAL" if en_baja else "CONCLUIDA", mat, payload.cuatrimestre),
            )
            affected = len(filas)
            acta_estado_res = "CERRADA"

        recalcular_academico_alumno(conn, mat)
        evaluar_requisitos_titulacion(conn, mat)

    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "cerrar_acta",
        f"Cierre de acta cuatrimestre {payload.cuatrimestre}: estado={acta_estado_res}, registros={affected}, abiertas_restantes={abiertas_restantes}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "matricula": mat,
        "cuatrimestre": payload.cuatrimestre,
        "registros_cerrados": affected,
        "abiertas_restantes": abiertas_restantes,
        "acta_estado": acta_estado_res,
    }


@router.post("/actas/reabrir")
def reabrir_acta(
    payload: ReabrirActaRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Reabre una acta cerrada con motivo obligatorio (sin sobrescribir materias acreditadas vía extraordinario)."""
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    mat = normalizar_matricula(payload.matricula)
    motivo = limpiar_y_validar_texto(payload.motivo, "motivo", min_len=5, max_len=300)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al_row = conn.execute(
            "SELECT estado_academico, cuatrimestre_actual FROM alumnos WHERE matricula = ?",
            (mat,),
        ).fetchone()
        if not al_row:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        est_acad = al_row["estado_academico"] or "ACTIVO"
        if est_acad in {"BAJA_DEFINITIVA", "TITULADO"}:
            raise HTTPException(
                status_code=409,
                detail=f"No se puede reabrir actas para un alumno en estado {est_acad}.",
            )
        cuatri_actual = int(al_row["cuatrimestre_actual"])
        acta_row = conn.execute(
            "SELECT estado FROM actas_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, payload.cuatrimestre),
        ).fetchone()

        if payload.clave_materia:
            clave = payload.clave_materia.strip().upper()
            row_mat = conn.execute(
                "SELECT id, acta_cerrada FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? AND UPPER(clave_materia) = ?",
                (mat, payload.cuatrimestre, clave),
            ).fetchone()
            if not row_mat:
                raise HTTPException(status_code=404, detail=f"Materia {clave} no encontrada en cuatrimestre {payload.cuatrimestre}.")
            if int(row_mat["acta_cerrada"] or 0) == 0:
                raise HTTPException(status_code=409, detail=f"La materia {clave} ({payload.cuatrimestre}°) ya se encuentra abierta.")
            ex_ok = conn.execute(
                "SELECT 1 FROM examenes_extraordinarios WHERE matricula = ? AND cuatrimestre = ? AND UPPER(clave_materia) = ? AND estado = 'ACREDITADO'",
                (mat, payload.cuatrimestre, clave),
            ).fetchone()
            if ex_ok:
                raise HTTPException(
                    status_code=409,
                    detail=f"La materia {clave} fue acreditada por examen extraordinario y no puede reabrirse.",
                )
            conn.execute(
                "UPDATE boletas_kardex SET acta_cerrada = 0, acta_cerrada_por = NULL, acta_cerrada_en = NULL WHERE id = ?",
                (row_mat["id"],),
            )
            affected = 1
        else:
            cerradas_mats = conn.execute(
                "SELECT id, clave_materia, acta_cerrada FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ?",
                (mat, payload.cuatrimestre),
            ).fetchall()
            if (not acta_row or acta_row["estado"] != "CERRADA") and not any(int(r["acta_cerrada"] or 0) == 1 for r in cerradas_mats):
                raise HTTPException(status_code=409, detail=f"El acta del {payload.cuatrimestre}° cuatrimestre no está cerrada.")
            ex_claves = {
                r["clave_materia"].upper()
                for r in conn.execute(
                    "SELECT clave_materia FROM examenes_extraordinarios WHERE matricula = ? AND cuatrimestre = ? AND estado = 'ACREDITADO'",
                    (mat, payload.cuatrimestre),
                ).fetchall()
            }
            affected = 0
            for r in cerradas_mats:
                if r["clave_materia"].upper() in ex_claves:
                    continue
                if int(r["acta_cerrada"] or 0) == 1:
                    conn.execute(
                        "UPDATE boletas_kardex SET acta_cerrada = 0, acta_cerrada_por = NULL, acta_cerrada_en = NULL WHERE id = ?",
                        (r["id"],),
                    )
                    affected += 1

        conn.execute(
            """
            INSERT INTO actas_cuatrimestres (matricula, cuatrimestre, estado, cerrada_por, cerrada_en)
            VALUES (?, ?, 'ABIERTA', NULL, NULL)
            ON CONFLICT(matricula, cuatrimestre) DO UPDATE SET
                estado = 'ABIERTA', cerrada_por = NULL, cerrada_en = NULL
            """,
            (mat, payload.cuatrimestre),
        )
        if payload.cuatrimestre == cuatri_actual:
            conn.execute(
                "UPDATE inscripciones_cuatrimestre SET estado = 'ACTIVA' WHERE matricula = ? AND cuatrimestre = ?",
                (mat, payload.cuatrimestre),
            )
        recalcular_academico_alumno(conn, mat)
        evaluar_requisitos_titulacion(conn, mat)

    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "reabrir_acta",
        f"Acta {payload.cuatrimestre}° cuatri reabierta ({affected} materia(s)): {motivo}",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "matricula": mat,
        "cuatrimestre": payload.cuatrimestre,
        "registros_reabiertos": affected,
        "acta_estado": "ABIERTA",
        "motivo": motivo,
    }


@router.post("/extraordinarios/solicitar")
def solicitar_extraordinario(
    payload: ExtraordinarioSolicitarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, payload.matricula, {"control_escolar", "coordinacion", "admin"})
    clave = payload.clave_materia.strip().upper()
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        bol = conn.execute(
            "SELECT * FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? AND UPPER(clave_materia) = ?",
            (mat, payload.cuatrimestre, clave),
        ).fetchone()
        if not bol:
            raise HTTPException(status_code=404, detail=f"Materia {clave} en cuatrimestre {payload.cuatrimestre} no encontrada.")
        if bol["estado"] != "REPROBADA":
            raise HTTPException(
                status_code=409,
                detail=f"Solo se permiten extraordinarios para materias REPROBADAS (estatus actual: {bol['estado']}).",
            )
        dup = conn.execute(
            "SELECT 1 FROM examenes_extraordinarios WHERE boleta_id = ? AND estado IN ('SOLICITADO_PENDIENTE_PAGO', 'PROGRAMADO', 'ACREDITADO')",
            (bol["id"],),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail="Ya existe una solicitud activa o acreditación de extraordinario para esta materia.")
        try:
            cur = conn.execute(
                """
                INSERT INTO examenes_extraordinarios (
                    matricula, boleta_id, cuatrimestre, clave_materia, materia, costo, pagado, estado, creado_en
                ) VALUES (?, ?, ?, ?, ?, 450.0, 0, 'SOLICITADO_PENDIENTE_PAGO', ?)
                """,
                (mat, bol["id"], payload.cuatrimestre, clave, bol["materia"], ahora),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Ya existe una solicitud activa o acreditación concurrente para esta materia.") from exc
        extra_id = cur.lastrowid

    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "solicitar_extraordinario",
        f"Solicitud extraordinario #{extra_id} para {clave} ({payload.cuatrimestre}° cuatri, $450.00 MXN).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": extra_id,
        "matricula": mat,
        "clave_materia": clave,
        "materia": bol["materia"],
        "costo": 450.0,
        "estado": "SOLICITADO_PENDIENTE_PAGO",
    }


@router.get("/extraordinarios/{matricula}")
def listar_extraordinarios(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, STAFF_ROLES)
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    return {
        "matricula": mat,
        "extraordinarios": res["extraordinarios"],
        "materias_elegibles": res.get("materias_elegibles_extraordinario", []),
    }


@router.post("/extraordinarios/{extra_id}/pagar")
def pagar_extraordinario(
    extra_id: int,
    payload: ExtraordinarioPagarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    # El alumno NO puede autoconciliar extraordinarios con CEP inventado; requiere Finanzas/Caja
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    cep_clean = payload.clave_rastreo_cep.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{8,64}", cep_clean):
        raise HTTPException(status_code=400, detail="Clave de rastreo CEP inválida.")

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    folio_pago = f"EXT-PAY-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        ex = conn.execute("SELECT * FROM examenes_extraordinarios WHERE id = ?", (extra_id,)).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail=f"Extraordinario {extra_id} no encontrado.")
        mat = ex["matricula"]
        if int(ex["pagado"]) == 1:
            raise HTTPException(status_code=409, detail="Este examen extraordinario ya fue pagado.")
        try:
            monto_env = Decimal(str(payload.monto))
        except (InvalidOperation, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Monto inválido.") from exc
        if monto_env != _money_dec(ex["costo"]):
            raise HTTPException(status_code=400, detail=f"El monto debe ser exactamente ${float(ex['costo']):,.2f} MXN.")

        try:
            conn.execute(
                """
                INSERT INTO ceps_usados (
                    clave_rastreo_cep, tipo_concepto, referencia_id, matricula, monto_mxn, actor_usuario, creado_en
                ) VALUES (?, 'EXTRAORDINARIO', ?, ?, ?, ?, ?)
                """,
                (cep_clean, f"extra_{extra_id}", mat, float(ex["costo"]), user["username"], ahora),
            )
            cur = conn.execute(
                """
                UPDATE examenes_extraordinarios
                SET pagado = 1, clave_rastreo_cep = ?, folio_pago = ?, estado = 'PROGRAMADO', fecha_pago = ?
                WHERE id = ? AND pagado = 0
                """,
                (cep_clean, folio_pago, ahora, extra_id),
            )
            if cur.rowcount != 1:
                raise sqlite3.IntegrityError("Conflicto concurrente al pagar extraordinario.")
            conn.execute(
                """
                INSERT INTO ledger_financiero (matricula, cuatrimestre, tipo_evento, monto_mxn, referencia, detalle, actor_usuario, creado_en)
                VALUES (?, ?, 'PAGO_EXTRAORDINARIO', ?, ?, ?, ?, ?)
                """,
                (mat, ex["cuatrimestre"], float(ex["costo"]), cep_clean, f"Extraordinario #{extra_id} ({ex['clave_materia']}) folio {folio_pago}", user["username"], ahora),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail=f"La clave CEP '{cep_clean}' o este extraordinario ya fue utilizado/pagado.") from exc

        crear_notificacion(
            conn,
            mat,
            "FINANZAS",
            f"Pago de extraordinario registrado: {ex['clave_materia']}",
            f"Pago por ${float(ex['costo']):,.2f} MXN conciliado (CEP {cep_clean}, folio {folio_pago}).",
        )

    generar_pdf_extraordinario(extra_id, emisor=user["username"])
    registrar_bitacora(
        mat,
        _actor_label(user, "Finanzas"),
        "pagar_extraordinario",
        f"Pago extraordinario #{extra_id} ({ex['clave_materia']}) por ${ex['costo']:.2f} CEP {cep_clean} folio {folio_pago}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": extra_id,
        "matricula": mat,
        "estado": "PROGRAMADO",
        "clave_rastreo_cep": cep_clean,
        "folio_pago": folio_pago,
        "comprobante_pdf_url": f"/api/comprobantes/extraordinario/{extra_id}",
    }


@router.post("/extraordinarios/{extra_id}/calificar")
def calificar_extraordinario(
    extra_id: int,
    payload: ExtraordinarioCalificarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"docente", "control_escolar", "coordinacion", "admin"})
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        ex = conn.execute("SELECT * FROM examenes_extraordinarios WHERE id = ?", (extra_id,)).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail=f"Extraordinario {extra_id} no encontrado.")
        try:
            verificar_permiso_docente_materia(conn, user["username"], user["rol"], ex["matricula"], ex["cuatrimestre"], ex["clave_materia"])
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        if int(ex["pagado"]) != 1:
            raise HTTPException(status_code=409, detail="El examen extraordinario debe estar pagado antes de capturar calificación.")
        if ex["estado"] != "PROGRAMADO":
            raise HTTPException(
                status_code=409,
                detail=f"El extraordinario #{extra_id} ya fue calificado ({ex['estado']}) y no puede recalificarse.",
            )

        mat = ex["matricula"]
        acreditado = payload.calificacion_extra >= 6.0
        est_extra = "ACREDITADO" if acreditado else "NO_ACREDITADO"
        folio_ext = f"EXT-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            UPDATE examenes_extraordinarios
            SET calificacion_extra = ?, estado = ?, folio_acta_extra = ?, capturado_por = ?, resuelto_en = ?
            WHERE id = ?
            """,
            (payload.calificacion_extra, est_extra, folio_ext, user["username"], ahora, extra_id),
        )
        # El extraordinario se registra como movimiento separado del acta (no muta filas de actas cerradas).
        recalcular_academico_alumno(conn, mat)
        evaluar_requisitos_titulacion(conn, mat)
        crear_notificacion(
            conn,
            mat,
            "ACADEMICO",
            f"Resultado de extraordinario: {ex['materia']}",
            f"Calificación extraordinaria registrada: {payload.calificacion_extra:.1f} ({est_extra}) · Folio {folio_ext}.",
        )

    registrar_bitacora(
        mat,
        _actor_label(user, "Docente/Control"),
        "calificar_extraordinario",
        f"Extraordinario #{extra_id} ({ex['clave_materia']}) calificado con {payload.calificacion_extra:.1f} ({est_extra}), folio {folio_ext}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": extra_id,
        "matricula": mat,
        "calificacion_extra": payload.calificacion_extra,
        "estado": est_extra,
        "folio_acta_extra": folio_ext,
    }


# ---------------------------------------------------------------------------
# 6. Revisión documental del expediente (checklist)
# ---------------------------------------------------------------------------


@router.get("/expediente/documentos/{matricula}")
def listar_documentos_expediente(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    docs = res["expediente_documentos"]
    faltantes = [d for d in docs if d["estado"] != "APROBADO"]
    return {
        "matricula": mat,
        "documentos": docs,
        "documentos_faltantes_count": len(faltantes),
        "documentos_faltantes": [d["etiqueta"] for d in faltantes],
    }


@router.post("/expediente/documentos/{doc_id}/revisar")
def revisar_documento_expediente(
    doc_id: int,
    payload: RevisarDocumentoRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if payload.estado == "RECHAZADO":
        obs = limpiar_y_validar_texto(payload.observaciones, "observaciones", min_len=5, max_len=300)
    else:
        obs = limpiar_y_validar_texto(payload.observaciones or payload.estado, "observaciones", min_len=2, max_len=300)
    with get_connection() as conn:
        doc = conn.execute("SELECT * FROM expediente_documentos WHERE id = ?", (doc_id,)).fetchone()
        if not doc:
            raise HTTPException(status_code=404, detail=f"Documento de expediente {doc_id} no encontrado.")
        if doc["estado"] == payload.estado and payload.estado in {"APROBADO", "RECHAZADO"}:
            return {
                "ok": True,
                "idempotente": True,
                "id": doc_id,
                "matricula": doc["matricula"],
                "estado": doc["estado"],
                "revisor": doc["revisor"] or user["username"],
            }
        if payload.estado in {"APROBADO", "EN_REVISION"} and doc["captura_id"] is None:
            raise HTTPException(
                status_code=409,
                detail=f"No se puede pasar '{doc['etiqueta']}' a {payload.estado} sin una captura o archivo cargado en el expediente.",
            )
        mat = doc["matricula"]
        conn.execute(
            """
            UPDATE expediente_documentos
            SET estado = ?, revisor = ?, observaciones = ?, actualizado_en = ?
            WHERE id = ?
            """,
            (payload.estado, user["username"], obs, ahora, doc_id),
        )
        crear_notificacion(
            conn,
            mat,
            "DOCUMENTAL",
            f"Documento {doc['etiqueta']}: {payload.estado}",
            f"Revisión por {user['username']}: {payload.estado}. {obs}",
        )
    registrar_bitacora(
        mat,
        _actor_label(user, "Control Documental"),
        "revisar_documento_expediente",
        f"{doc['etiqueta']} -> {payload.estado}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "id": doc_id, "matricula": mat, "estado": payload.estado, "revisor": user["username"]}


# ---------------------------------------------------------------------------
# 7. Credencial escolar
# ---------------------------------------------------------------------------


@router.post("/credenciales/solicitar")
def solicitar_credencial(
    payload: CredencialSolicitarRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, payload.matricula, {"control_escolar", "coordinacion", "admin"})
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    est_acad = res["alumno"].get("estado_academico") or "ACTIVO"
    if est_acad in {"BAJA_TEMPORAL", "BAJA_DEFINITIVA"}:
        raise HTTPException(status_code=409, detail=f"Un alumno en {est_acad} no puede tramitar credencial.")

    motivo_clean = limpiar_y_validar_texto(payload.motivo, "motivo", min_len=2, max_len=250)
    folio = f"CRED-UNI-{datetime.now().strftime('%Y')}-{uuid.uuid4().hex[:6].upper()}"
    vigencia = "2027-12-31"
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        activa = conn.execute(
            "SELECT id, estado FROM credenciales_escolares WHERE matricula = ? AND estado IN ('SOLICITADA', 'EN_IMPRESION', 'LISTA_PARA_ENTREGA') LIMIT 1",
            (mat,),
        ).fetchone()
        if activa:
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una solicitud de credencial en trámite (#{activa['id']}, estado {activa['estado']}).",
            )
        try:
            cur = conn.execute(
                """
                INSERT INTO credenciales_escolares (
                    matricula, tipo_solicitud, motivo, estado, folio_credencial, vigencia, creado_en, actualizado_en
                ) VALUES (?, ?, ?, 'SOLICITADA', ?, ?, ?, ?)
                """,
                (mat, payload.tipo_solicitud, motivo_clean, folio, vigencia, ahora, ahora),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una solicitud de credencial activa concurrente para {mat}.",
            ) from exc
        cred_id = cur.lastrowid

    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "solicitar_credencial",
        f"Credencial #{cred_id} ({payload.tipo_solicitud}) solicitada con folio {folio}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": cred_id,
        "matricula": mat,
        "tipo_solicitud": payload.tipo_solicitud,
        "estado": "SOLICITADA",
        "folio_credencial": folio,
        "vigencia": vigencia,
    }


@router.get("/credenciales/{matricula}")
def listar_credenciales(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    return {"matricula": mat, "credenciales": res["credenciales"]}


@router.post("/credenciales/{cred_id}/estado")
def actualizar_estado_credencial(
    cred_id: int,
    payload: CredencialEstadoRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    hoy = datetime.now().strftime("%Y-%m-%d")
    if payload.vigencia is not None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", payload.vigencia.strip()):
            raise HTTPException(status_code=400, detail="La vigencia debe tener formato YYYY-MM-DD.")
        try:
            dt_v = datetime.strptime(payload.vigencia.strip(), "%Y-%m-%d")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Fecha de vigencia inválida en calendario.") from exc
        if dt_v.strftime("%Y-%m-%d") < hoy:
            raise HTTPException(status_code=400, detail="La vigencia de la credencial no puede estar en el pasado.")

    orden_estados = {"SOLICITADA": 0, "EN_IMPRESION": 1, "LISTA_PARA_ENTREGA": 2, "ENTREGADA": 3}
    with get_connection() as conn:
        cred = conn.execute("SELECT * FROM credenciales_escolares WHERE id = ?", (cred_id,)).fetchone()
        if not cred:
            raise HTTPException(status_code=404, detail=f"Credencial {cred_id} no encontrada.")
        if cred["estado"] == "ENTREGADA":
            raise HTTPException(status_code=409, detail="La credencial ya fue ENTREGADA y no puede modificarse.")
        if orden_estados.get(payload.estado, -1) <= orden_estados.get(cred["estado"], 0):
            raise HTTPException(
                status_code=409,
                detail=f"Transición de estado inválida ({cred['estado']} -> {payload.estado}).",
            )
        vigencia = payload.vigencia.strip() if payload.vigencia else cred["vigencia"]
        conn.execute(
            """
            UPDATE credenciales_escolares
            SET estado = ?, vigencia = ?, atendida_por = ?, actualizado_en = ?
            WHERE id = ?
            """,
            (payload.estado, vigencia, user["username"], ahora, cred_id),
        )
        crear_notificacion(
            conn,
            cred["matricula"],
            "TRAMITE",
            f"Credencial escolar: {payload.estado}",
            f"Folio {cred['folio_credencial']} · Vigencia {vigencia}.",
        )
    registrar_bitacora(
        cred["matricula"],
        _actor_label(user, "Control Escolar"),
        "actualizar_estado_credencial",
        f"Credencial #{cred_id} ({cred['folio_credencial']}) -> {payload.estado} (vigencia {vigencia}).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {
        "ok": True,
        "id": cred_id,
        "matricula": cred["matricula"],
        "estado": payload.estado,
        "vigencia": vigencia,
        "folio_credencial": cred["folio_credencial"],
    }


# ---------------------------------------------------------------------------
# 8. Reportes institucionales y cortes de caja (JSON + CSV)
# ---------------------------------------------------------------------------


def _sanitizar_celda_csv(val: Any) -> Any:
    """Neutraliza fórmulas en celdas CSV (=, +, -, @, tab, cr) para evitar Formula Injection."""
    if isinstance(val, (int, float)):
        return val
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _csv_response(headers: list[str], rows: list[list[Any]], filename: str) -> Response:
    buf = io.StringIO()
    buf.write("\ufeff")  # BOM UTF-8 para Excel
    writer = csv.writer(buf)
    writer.writerow([_sanitizar_celda_csv(h) for h in headers])
    for row in rows:
        writer.writerow([_sanitizar_celda_csv(c) for c in row])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/reportes/adeudos")
def reporte_adeudos(
    carrera: str | None = None,
    plantel: str | None = None,
    formato: Literal["json", "csv"] = "json",
    user: dict[str, Any] = Depends(get_current_user),
):
    require_staff(user, ADMIN_STAFF_ROLES)
    init_db()
    seed_db()
    with get_connection() as conn:
        alumnos_rows = [
            dict(r)
            for r in conn.execute("SELECT matricula, nombre, carrera, plantel FROM alumnos ORDER BY matricula").fetchall()
        ]
        filtrados = []
        for al in alumnos_rows:
            if carrera and carrera.strip().lower() not in (al["carrera"] or "").lower():
                continue
            if plantel and plantel.strip().lower() not in (al["plantel"] or "").lower():
                continue
            adeudo_al = calcular_adeudo_neto(al["matricula"], conn)
            for item in adeudo_al["pendientes"]:
                filtrados.append(
                    {
                        "matricula": al["matricula"],
                        "nombre": al["nombre"],
                        "carrera": al["carrera"],
                        "plantel": al["plantel"],
                        "cuatrimestre": item["cuatrimestre"],
                        "concepto": item["concepto"],
                        "monto_base": item["monto_base"],
                        "beca_descuento_mxn": item["beca_descuento_mxn"],
                        "recargo_mxn": item["recargo_mxn"],
                        "monto_neto": item["monto_neto"],
                        "fecha_vencimiento": item.get("fecha_vencimiento"),
                    }
                )

    if formato == "csv":
        return _csv_response(
            ["matricula", "nombre", "carrera", "plantel", "cuatrimestre", "monto_base", "beca_descuento_mxn", "recargo_mxn", "monto_neto", "fecha_vencimiento"],
            [[x["matricula"], x["nombre"], x["carrera"], x["plantel"], x["cuatrimestre"], x["monto_base"], x["beca_descuento_mxn"], x["recargo_mxn"], x["monto_neto"], x["fecha_vencimiento"] or ""] for x in filtrados],
            "reporte_adeudos.csv",
        )

    por_plantel: dict[str, float] = {}
    por_carrera: dict[str, float] = {}
    for x in filtrados:
        por_plantel[x["plantel"]] = round(por_plantel.get(x["plantel"], 0.0) + x["monto_neto"], 2)
        por_carrera[x["carrera"]] = round(por_carrera.get(x["carrera"], 0.0) + x["monto_neto"], 2)

    return {
        "total_registros": len(filtrados),
        "total_adeudo_mxn": round(sum(x["monto_neto"] for x in filtrados), 2),
        "por_plantel": por_plantel,
        "por_carrera": por_carrera,
        "detalle": filtrados,
    }


@router.get("/reportes/ingresos")
def reporte_ingresos(
    periodo: str | None = Query(default=None, description="Filtro YYYY-MM"),
    concepto: str | None = None,
    formato: Literal["json", "csv"] = "json",
    user: dict[str, Any] = Depends(get_current_user),
):
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    init_db()
    seed_db()
    if periodo is not None and periodo.strip():
        p_clean = periodo.strip()
        valido_p = False
        for fmt in ("%Y-%m", "%Y-%m-%d"):
            try:
                datetime.strptime(p_clean, fmt)
                valido_p = True
                break
            except ValueError:
                continue
        if not valido_p:
            raise HTTPException(status_code=422, detail="El filtro 'periodo' debe tener formato YYYY-MM o YYYY-MM-DD válido.")
    with get_connection() as conn:
        pagos_ok = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.matricula, a.nombre, a.plantel, p.concepto, p.monto, p.beca_descuento_mxn,
                       p.recargo_mxn, p.monto_pagado_mxn, p.clave_rastreo_cep,
                       COALESCE(p.metodo_pago, CASE WHEN p.folio_caja IS NOT NULL THEN 'VENTANILLA' ELSE 'SPEI' END) AS metodo_pago,
                       p.folio_caja, p.fecha_pago
                FROM pagos_cuatrimestres p
                JOIN alumnos a ON a.matricula = p.matricula
                WHERE p.estado = 'PAGADO_CONCILIADO'
                ORDER BY p.fecha_pago DESC
                """
            ).fetchall()
        ]
        extras_ok = [
            dict(r)
            for r in conn.execute(
                """
                SELECT e.matricula, a.nombre, a.plantel,
                       ('Examen Extraordinario: ' || e.clave_materia) AS concepto,
                       e.costo AS monto, 0.0 AS beca_descuento_mxn, 0.0 AS recargo_mxn,
                       e.costo AS monto_pagado_mxn, e.clave_rastreo_cep,
                       'SPEI' AS metodo_pago, NULL AS folio_caja,
                       COALESCE(e.fecha_pago, e.creado_en) AS fecha_pago
                FROM examenes_extraordinarios e
                JOIN alumnos a ON a.matricula = e.matricula
                WHERE e.pagado = 1
                """
            ).fetchall()
        ]

    todos = []
    for r in pagos_ok + extras_ok:
        fecha = r.get("fecha_pago") or ""
        if periodo and not fecha.startswith(periodo.strip()):
            continue
        if concepto and concepto.strip().lower() not in (r["concepto"] or "").lower():
            continue
        if r.get("monto_pagado_mxn") is not None:
            neto = round(float(r["monto_pagado_mxn"]), 2)
        else:
            neto = round(max(0.0, float(r["monto"]) - float(r.get("beca_descuento_mxn") or 0.0) + float(r.get("recargo_mxn") or 0.0)), 2)
        ref_pago = r.get("clave_rastreo_cep") or r.get("folio_caja") or ""
        todos.append({**r, "referencia_pago": ref_pago, "monto_neto": neto})

    if formato == "csv":
        return _csv_response(
            ["matricula", "nombre", "plantel", "concepto", "monto_neto", "metodo_pago", "folio_caja", "clave_rastreo_cep", "fecha_pago"],
            [[x["matricula"], x["nombre"], x["plantel"], x["concepto"], x["monto_neto"], x.get("metodo_pago") or "SPEI", x.get("folio_caja") or "", x.get("clave_rastreo_cep") or "", x["fecha_pago"]] for x in todos],
            "reporte_ingresos.csv",
        )

    return {
        "total_operaciones": len(todos),
        "total_ingresos_mxn": round(sum(x["monto_neto"] for x in todos), 2),
        "operaciones": todos,
    }


def _consultar_operaciones_corte(
    conn: sqlite3.Connection,
    fecha: str,
    incluir_historico: bool = False,
    turno: str = "COMPLETO",
) -> tuple[list[dict[str, Any]], int, float]:
    """Consulta unificada de operaciones conciliadas para cortes de caja (misma fuente para encabezado y CSV)."""
    pagos_rows = conn.execute(
        """
        SELECT matricula, cuatrimestre, monto, beca_descuento_mxn, recargo_mxn,
               monto_pagado_mxn, clave_rastreo_cep, folio_caja, metodo_pago, fecha_pago
        FROM pagos_cuatrimestres
        WHERE estado = 'PAGADO_CONCILIADO'
        """
    ).fetchall()
    extras_rows = conn.execute(
        """
        SELECT id, matricula, clave_materia, costo, clave_rastreo_cep,
               COALESCE(fecha_pago, creado_en) AS fecha_pago,
               COALESCE(capturado_por, 'finanzas') AS actor_usuario
        FROM examenes_extraordinarios
        WHERE pagado = 1
        """
    ).fetchall()
    ceps_actor = {
        r["clave_rastreo_cep"]: r["actor_usuario"]
        for r in conn.execute("SELECT clave_rastreo_cep, actor_usuario FROM ceps_usados").fetchall()
    }
    ledger_actor = {
        r["referencia"]: r["actor_usuario"]
        for r in conn.execute("SELECT referencia, actor_usuario FROM ledger_financiero WHERE tipo_evento = 'PAGO_VENTANILLA'").fetchall()
    }

    def _en_filtro(ts: str | None) -> bool:
        s = (ts or "").strip()
        if not incluir_historico and not s.startswith(fecha):
            return False
        hora = s[11:19] if len(s) >= 19 else "12:00:00"
        if turno == "MATUTINO" and hora >= "14:00:00":
            return False
        if turno == "VESPERTINO" and hora < "14:00:00":
            return False
        return True

    ops: list[dict[str, Any]] = []
    for p in pagos_rows:
        if not _en_filtro(p["fecha_pago"]):
            continue
        monto_mxn = round(
            float(p["monto_pagado_mxn"])
            if p["monto_pagado_mxn"] is not None
            else max(0.0, float(p["monto"]) - float(p["beca_descuento_mxn"] or 0.0) + float(p["recargo_mxn"] or 0.0)),
            2,
        )
        cep = p["clave_rastreo_cep"] or ""
        folio_caja = p["folio_caja"] or ""
        es_ventanilla = bool(folio_caja and not cep)
        ref = cep or folio_caja
        actor = ceps_actor.get(cep) or ledger_actor.get(folio_caja) or "sistema"
        ops.append(
            {
                "matricula": p["matricula"],
                "tipo_concepto": "COLEGIATURA_VENTANILLA" if es_ventanilla else "COLEGIATURA",
                "referencia_id": f"c{p['cuatrimestre']}",
                "clave_rastreo_cep": "" if es_ventanilla else cep,
                "folio_caja": folio_caja if es_ventanilla else "",
                "monto_mxn": monto_mxn,
                "actor_usuario": actor,
                "creado_en": p["fecha_pago"] or "",
                "_sort_ref": ref,
            }
        )
    for e in extras_rows:
        if not _en_filtro(e["fecha_pago"]):
            continue
        cep = e["clave_rastreo_cep"] or ""
        ops.append(
            {
                "matricula": e["matricula"],
                "tipo_concepto": "EXTRAORDINARIO",
                "referencia_id": f"extra_{e['id']}",
                "clave_rastreo_cep": cep,
                "folio_caja": "",
                "monto_mxn": round(float(e["costo"]), 2),
                "actor_usuario": ceps_actor.get(cep, e["actor_usuario"]),
                "creado_en": e["fecha_pago"] or "",
                "_sort_ref": cep,
            }
        )
    ops.sort(key=lambda x: (x["creado_en"], x["_sort_ref"]), reverse=True)
    for op in ops:
        op.pop("_sort_ref", None)
    total_ops = len(ops)
    total_mxn = round(sum(op["monto_mxn"] for op in ops), 2)
    return ops, total_ops, total_mxn


@router.post("/cortes-caja/generar")
def generar_corte_caja(
    payload: CorteCajaRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    hoy = datetime.now().strftime("%Y-%m-%d")
    fecha = payload.fecha_corte or hoy
    if fecha > hoy:
        raise HTTPException(status_code=400, detail=f"No se puede generar corte de caja para una fecha futura ({fecha}).")
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        ops, total_ops, total_mxn = _consultar_operaciones_corte(conn, fecha, payload.incluir_historico, payload.turno)
        cur = conn.execute(
            """
            INSERT INTO cortes_caja (fecha_corte, cajero_usuario, total_operaciones, total_ingresos_mxn, observaciones, creado_en, incluir_historico, turno)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (fecha, user["username"], total_ops, total_mxn, payload.observaciones[:300], ahora, 1 if payload.incluir_historico else 0, payload.turno),
        )
        corte_id = cur.lastrowid
        conn.executemany(
            """
            INSERT INTO cortes_caja_detalle (
                corte_id, matricula, tipo_concepto, referencia_id, clave_rastreo_cep, folio_caja, monto_mxn, actor_usuario, creado_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    corte_id,
                    op["matricula"],
                    op["tipo_concepto"],
                    op["referencia_id"],
                    op["clave_rastreo_cep"],
                    op.get("folio_caja") or "",
                    op["monto_mxn"],
                    op["actor_usuario"],
                    op["creado_en"],
                )
                for op in ops
            ],
        )

    return {
        "ok": True,
        "id": corte_id,
        "fecha_corte": fecha,
        "turno": payload.turno,
        "incluir_historico": payload.incluir_historico,
        "cajero_usuario": user["username"],
        "total_operaciones": total_ops,
        "total_ingresos_mxn": total_mxn,
    }


@router.get("/cortes-caja/hoy")
def consultar_corte_hoy(
    turno: Literal["COMPLETO", "MATUTINO", "VESPERTINO"] = Query(default="COMPLETO"),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Consulta en solo lectura los ingresos reales de hoy (sin mezclar histórico ni crear cortes duplicados)."""
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    init_db()
    seed_db()
    hoy = datetime.now().strftime("%Y-%m-%d")
    with get_connection() as conn:
        ops, total_ops, total_mxn = _consultar_operaciones_corte(conn, hoy, False, turno)
    desglose: dict[str, float] = {}
    for op in ops:
        k = op.get("tipo_concepto") or "OTRO"
        desglose[k] = round(desglose.get(k, 0.0) + float(op.get("monto_mxn") or 0.0), 2)
    return {
        "fecha": hoy,
        "turno": turno,
        "incluir_historico": False,
        "total_operaciones": total_ops,
        "total_ingresos_mxn": total_mxn,
        "desglose": desglose,
        "operaciones": ops,
    }


@router.post("/caja/cobrar")
def cobrar_en_caja(
    payload: CajaCobrarRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_roles_dep("finanzas", "coordinacion", "admin")),
) -> dict[str, Any]:
    """Cobra en Caja/Ventanilla (efectivo, tarjeta o transferencia sin CEP) y emite recibo PDF CAJA-UNI."""
    idem_key = request.headers.get("Idempotency-Key") or request.headers.get("X-Idempotency-Key") or ""
    if idem_key:
        cached = buscar_idempotencia(idem_key, user["username"], "/api/caja/cobrar")
        if cached:
            return cached["body"]
    res = cobrar_en_caja_db(
        matricula=payload.matricula,
        cuatrimestre=payload.cuatrimestre,
        metodo_pago=payload.metodo_pago,
        monto=payload.monto,
        observaciones=payload.observaciones,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    generar_pdf_pago_spei(res["matricula"], int(res["cuatrimestre"]), emisor=user["username"])
    if idem_key:
        guardar_idempotencia(idem_key, user["username"], "/api/caja/cobrar", 200, res)
    return res


@router.get("/cortes-caja")
def listar_cortes_caja(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    init_db()
    seed_db()
    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM cortes_caja ORDER BY id DESC LIMIT 30").fetchall()]
    return {"cortes": rows}


@router.get("/cortes-caja/{corte_id}/csv")
def exportar_corte_caja_csv(
    corte_id: int,
    user: dict[str, Any] = Depends(get_current_user),
):
    require_staff(user, {"finanzas", "coordinacion", "admin"})
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM cortes_caja WHERE id = ?", (corte_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Corte de caja {corte_id} no encontrado.")
        r = dict(row)
        ops = [
            dict(op)
            for op in conn.execute(
                "SELECT matricula, tipo_concepto, referencia_id, clave_rastreo_cep, COALESCE(folio_caja, '') AS folio_caja, monto_mxn, actor_usuario, creado_en FROM cortes_caja_detalle WHERE corte_id = ? ORDER BY creado_en DESC, clave_rastreo_cep DESC, folio_caja DESC",
                (corte_id,),
            ).fetchall()
        ]
        if not ops and int(r.get("total_operaciones") or 0) > 0:
            ops, _, _ = _consultar_operaciones_corte(
                conn,
                r["fecha_corte"],
                bool(r.get("incluir_historico")),
                r.get("turno") or "COMPLETO",
            )
    filas = [
        [r["id"], r["fecha_corte"], r["cajero_usuario"], r["total_operaciones"], r["total_ingresos_mxn"], r["observaciones"], r["creado_en"], "", "", "", "", ""],
    ]
    for op in ops:
        cep_val = op.get("clave_rastreo_cep") or ""
        folio_val = op.get("folio_caja") or ""
        if not folio_val and str(cep_val).startswith(("CAJA-", "VENTANILLA-")):
            folio_val = cep_val
            cep_val = ""
        filas.append(
            [r["id"], r["fecha_corte"], r["cajero_usuario"], r["total_operaciones"], r["total_ingresos_mxn"], "DETALLE", op["creado_en"], op["matricula"], op["tipo_concepto"], cep_val, folio_val, op["monto_mxn"]]
        )
    return _csv_response(
        ["id", "fecha_corte", "cajero_usuario", "total_operaciones", "total_ingresos_mxn", "observaciones", "creado_en", "matricula", "tipo_concepto", "clave_rastreo_cep", "folio_caja", "monto_mxn"],
        filas,
        f"corte_caja_{corte_id}.csv",
    )


# ---------------------------------------------------------------------------
# 9. Notificaciones desde BD
# ---------------------------------------------------------------------------


@router.get("/notificaciones/{matricula}")
def listar_notificaciones(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, ADMIN_STAFF_ROLES)
    res = obtener_resumen_alumno(mat)
    if not res:
        raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
    return {"matricula": mat, "notificaciones": res["notificaciones"]}


@router.post("/notificaciones/{notif_id}/leer")
def marcar_notificacion_leida(
    notif_id: int,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM notificaciones WHERE id = ?", (notif_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Notificación {notif_id} no encontrada.")
        require_matricula_access(user, row["matricula"], ADMIN_STAFF_ROLES)
        conn.execute("UPDATE notificaciones SET leida = 1 WHERE id = ?", (notif_id,))
    return {"ok": True, "id": notif_id, "leida": 1}


# ---------------------------------------------------------------------------
# 10. Convenios de Servicio Social
# ---------------------------------------------------------------------------


class ConvenioSSRequest(BaseModel):
    matricula: str
    dependencia: str = Field(..., min_length=3, max_length=150)
    responsable: str = Field(..., min_length=3, max_length=120)
    correo_contacto: str = Field(default="vinculacion@universidad.edu.mx", max_length=120)
    vigencia_inicio: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    vigencia_fin: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("vigencia_inicio", "vigencia_fin")
    @classmethod
    def _check_vigencias(cls, v: str | None) -> str | None:
        return _validar_fecha_calendario_str(v)


@router.post("/servicio-social/convenio")
def registrar_convenio_servicio_social(
    payload: ConvenioSSRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    return registrar_convenio_ss_db(
        matricula=payload.matricula,
        dependencia=payload.dependencia,
        responsable=payload.responsable,
        vigencia_fin=payload.vigencia_fin,
        correo_contacto=payload.correo_contacto,
        vigencia_inicio=payload.vigencia_inicio,
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )


# ---------------------------------------------------------------------------
# 11. Horarios, Grupos y Aulas Dinámicos (Control Escolar / Docente / Alumno)
# ---------------------------------------------------------------------------


class AulaCreateRequest(BaseModel):
    clave: str = Field(..., min_length=2, max_length=20)
    nombre: str = Field(..., min_length=2, max_length=100)
    plantel: str = Field(..., min_length=2, max_length=80)
    capacidad: int = Field(default=35, ge=5, le=200)
    tipo: Literal["AULA", "LABORATORIO", "AUDITORIO"] = "AULA"


class GrupoCreateRequest(BaseModel):
    clave_grupo: str = Field(..., min_length=2, max_length=24)
    carrera: str = Field(..., min_length=3, max_length=120)
    cuatrimestre: int = Field(..., ge=1, le=12)
    turno: Literal["MATUTINO", "VESPERTINO"] = "MATUTINO"
    plantel: str = Field(default="Plantel Central", min_length=2, max_length=80)
    cupo: int = Field(default=35, ge=1, le=200)


class BloqueHorarioRequest(BaseModel):
    clave_materia: str = Field(..., min_length=2, max_length=30)
    materia: str = Field(..., min_length=2, max_length=120)
    docente_usuario: str = Field(default="docente", min_length=2, max_length=60)
    profesor_nombre: str = Field(default="Docente Asignado", min_length=2, max_length=120)
    aula_id: int = Field(..., ge=1)
    dia_semana: Literal["Lu", "Ma", "Mi", "Ju", "Vi", "Sa"]
    hora_inicio: str = Field(..., min_length=4, max_length=5)
    hora_fin: str = Field(..., min_length=4, max_length=5)
    bloque: int | None = Field(default=None, ge=1, le=12)


class AsignarAlumnoGrupoRequest(BaseModel):
    matricula: str = Field(..., min_length=3, max_length=30)
    autorizar_cambio_turno: bool = Field(default=False)
    autorizar_cambio_plantel: bool = Field(default=False)
    motivo_cambio: str = Field(default="", max_length=250)


@router.get("/aulas")
def listar_aulas(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    require_staff(user, STAFF_ROLES)
    init_db()
    seed_db()
    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM aulas ORDER BY plantel, clave").fetchall()]
    return {"aulas": rows}


@router.post("/aulas")
def crear_aula(
    payload: AulaCreateRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    clave = limpiar_y_validar_texto(payload.clave, "clave", min_len=2, max_len=20).upper()
    nombre = limpiar_y_validar_texto(payload.nombre, "nombre", min_len=2, max_len=100)
    plantel = limpiar_y_validar_texto(payload.plantel, "plantel", min_len=2, max_len=80)
    with get_connection() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO aulas (clave, nombre, plantel, capacidad, tipo) VALUES (?, ?, ?, ?, ?)",
                (clave, nombre, plantel, payload.capacidad, payload.tipo),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail=f"La clave de aula '{clave}' ya existe.") from exc
        row = dict(conn.execute("SELECT * FROM aulas WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"ok": True, "aula": row}


@router.get("/grupos")
def listar_grupos(
    plantel: str | None = None,
    cuatrimestre: int | None = None,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, STAFF_ROLES)
    init_db()
    seed_db()
    with get_connection() as conn:
        if user["rol"] == "docente":
            grupos_raw = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT g.*,
                           (SELECT COUNT(*) FROM alumno_grupos ag WHERE ag.grupo_id = g.id) AS inscritos
                    FROM grupos g
                    WHERE g.activo = 1
                      AND EXISTS (
                          SELECT 1 FROM grupo_horarios gh
                          WHERE gh.grupo_id = g.id AND gh.docente_usuario = ?
                      )
                    ORDER BY g.cuatrimestre ASC, g.clave_grupo ASC
                    """,
                    (user["username"],),
                ).fetchall()
            ]
        else:
            grupos_raw = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT g.*,
                           (SELECT COUNT(*) FROM alumno_grupos ag WHERE ag.grupo_id = g.id) AS inscritos
                    FROM grupos g
                    WHERE g.activo = 1
                    ORDER BY g.cuatrimestre ASC, g.clave_grupo ASC
                    """
                ).fetchall()
            ]
        res: list[dict[str, Any]] = []
        for g in grupos_raw:
            if plantel and plantel.strip().lower() not in (g["plantel"] or "").lower():
                continue
            if cuatrimestre is not None and int(g["cuatrimestre"]) != int(cuatrimestre):
                continue
            bloques = [
                dict(b)
                for b in conn.execute(
                    """
                    SELECT gh.*, a.clave AS aula_clave, a.nombre AS aula_nombre
                    FROM grupo_horarios gh
                    JOIN aulas a ON a.id = gh.aula_id
                    WHERE gh.grupo_id = ?
                    ORDER BY gh.bloque ASC, gh.hora_inicio ASC, gh.dia_semana ASC
                    """,
                    (g["id"],),
                ).fetchall()
            ]
            if user["rol"] == "finanzas":
                alumnos_grp: list[dict[str, Any]] = []
            else:
                alumnos_grp = [
                    dict(a)
                    for a in conn.execute(
                        """
                        SELECT al.matricula, al.nombre
                        FROM alumno_grupos ag
                        JOIN alumnos al ON al.matricula = ag.matricula
                        WHERE ag.grupo_id = ?
                        ORDER BY al.matricula
                        """,
                        (g["id"],),
                    ).fetchall()
                ]
            res.append({**g, "cupo_disponible": max(0, int(g["cupo"]) - int(g["inscritos"])), "bloques": bloques, "alumnos": alumnos_grp})
    return {"grupos": res}


@router.post("/grupos", dependencies=[Depends(require_roles_dep("control_escolar", "coordinacion", "admin"))])
def crear_grupo(
    payload: GrupoCreateRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    clave = limpiar_y_validar_texto(payload.clave_grupo, "clave_grupo", min_len=2, max_len=24).upper()
    carrera = limpiar_y_validar_texto(payload.carrera, "carrera", min_len=3, max_len=120)
    plantel = limpiar_y_validar_texto(payload.plantel, "plantel", min_len=2, max_len=80)
    with get_connection() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO grupos (clave_grupo, carrera, cuatrimestre, turno, plantel, cupo, activo)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                """,
                (clave, carrera, payload.cuatrimestre, payload.turno, plantel, payload.cupo),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail=f"El grupo '{clave}' ya existe.") from exc
        row = dict(conn.execute("SELECT * FROM grupos WHERE id = ?", (cur.lastrowid,)).fetchone())
    registrar_bitacora(
        "GLOBAL",
        _actor_label(user, "Control Escolar"),
        "crear_grupo",
        f"Grupo {clave} ({payload.turno}, cupo {payload.cupo}) creado en {plantel}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "grupo": row}


@router.post("/grupos/{grupo_id}/horarios")
def agregar_bloque_a_grupo(
    grupo_id: int,
    payload: BloqueHorarioRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        try:
            bloque = agregar_bloque_horario_db(
                conn,
                grupo_id=grupo_id,
                clave_materia=payload.clave_materia,
                materia=payload.materia,
                docente_usuario=payload.docente_usuario,
                profesor_nombre=payload.profesor_nombre,
                aula_id=payload.aula_id,
                dia_semana=payload.dia_semana,
                hora_inicio=payload.hora_inicio,
                hora_fin=payload.hora_fin,
                bloque=payload.bloque,
            )
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    registrar_bitacora(
        "GLOBAL",
        _actor_label(user, "Control Escolar"),
        "agregar_bloque_horario",
        f"Bloque {bloque['clave_materia']} en {bloque['clave_grupo']} ({bloque['dia_semana']} {bloque['hora_inicio']}-{bloque['hora_fin']}, aula {bloque['aula']}).",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "bloque": bloque}


@router.post("/grupos/{grupo_id}/asignar-alumno")
def asignar_alumno_a_grupo(
    grupo_id: int,
    payload: AsignarAlumnoGrupoRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    mat = normalizar_matricula(payload.matricula)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        al = conn.execute("SELECT 1 FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        try:
            grupo = asignar_grupo_alumno_db(
                conn,
                mat,
                grupo_id,
                actor_usuario=user["username"],
                autorizar_cambio_turno=payload.autorizar_cambio_turno,
                autorizar_cambio_plantel=payload.autorizar_cambio_plantel,
                motivo_cambio=payload.motivo_cambio,
            )
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        crear_notificacion(
            conn,
            mat,
            "ACADEMICO",
            f"Grupo asignado: {grupo['clave_grupo']}",
            f"Tu horario escolar quedó vinculado al grupo {grupo['clave_grupo']} (turno {grupo['turno']}, {grupo['plantel']}).",
        )
        horario = obtener_horario_dinamico(mat, conn)
    nota_cambio = ""
    if payload.autorizar_cambio_turno or payload.autorizar_cambio_plantel:
        nota_cambio = f" [cambio autorizado: {payload.motivo_cambio.strip()}]"
    registrar_bitacora(
        mat,
        _actor_label(user, "Control Escolar"),
        "asignar_alumno_grupo",
        f"Alumno {mat} asignado a grupo {grupo['clave_grupo']} ({grupo['turno']}, {grupo['plantel']}){nota_cambio}.",
        actor_usuario=user["username"],
        actor_rol=user["rol"],
    )
    return {"ok": True, "matricula": mat, "grupo": grupo, "horario": horario}


@router.get("/horarios/{matricula}")
def consultar_horario_alumno(
    matricula: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    mat = require_matricula_access(user, matricula, STAFF_ROLES)
    init_db()
    seed_db()
    with get_connection() as conn:
        al = conn.execute("SELECT matricula, nombre, carrera, cuatrimestre_actual FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not al:
            raise HTTPException(status_code=404, detail=f"Alumno {mat} no encontrado.")
        if user["rol"] == "docente":
            asig = conn.execute(
                """
                SELECT 1 FROM docente_asignaciones WHERE username = ? AND matricula = ?
                UNION ALL
                SELECT 1 FROM alumno_grupos ag JOIN grupo_horarios gh ON gh.grupo_id = ag.grupo_id
                WHERE ag.matricula = ? AND gh.docente_usuario = ?
                LIMIT 1
                """,
                (user["username"], mat, mat, user["username"]),
            ).fetchone()
            if not asig:
                raise HTTPException(status_code=403, detail=f"Acceso denegado: no tienes asignado al alumno {mat}.")
        hor = obtener_horario_dinamico(mat, conn)
    return {"ok": True, "alumno": dict(al), "horario": hor}


@router.get("/docente/grupos")
def listar_grupos_docente(
    docente: str | None = None,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    require_staff(user, {"docente", "control_escolar", "coordinacion", "admin"})
    init_db()
    seed_db()
    target_doc = user["username"] if user["rol"] == "docente" else (docente or user["username"])
    with get_connection() as conn:
        if user["rol"] == "docente" or docente:
            bloques = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT gh.*, g.clave_grupo, g.carrera, g.cuatrimestre, g.turno, g.plantel,
                           a.clave AS aula_clave, a.nombre AS aula_nombre
                    FROM grupo_horarios gh
                    JOIN grupos g ON g.id = gh.grupo_id
                    JOIN aulas a ON a.id = gh.aula_id
                    WHERE gh.docente_usuario = ? AND g.activo = 1
                    ORDER BY g.clave_grupo ASC, gh.bloque ASC, gh.dia_semana ASC
                    """,
                    (target_doc,),
                ).fetchall()
            ]
        else:
            bloques = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT gh.*, g.clave_grupo, g.carrera, g.cuatrimestre, g.turno, g.plantel,
                           a.clave AS aula_clave, a.nombre AS aula_nombre
                    FROM grupo_horarios gh
                    JOIN grupos g ON g.id = gh.grupo_id
                    JOIN aulas a ON a.id = gh.aula_id
                    WHERE g.activo = 1
                    ORDER BY g.clave_grupo ASC, gh.bloque ASC, gh.dia_semana ASC
                    """
                ).fetchall()
            ]
        grupos_map: dict[int, dict[str, Any]] = {}
        for b in bloques:
            gid = int(b["grupo_id"])
            if gid not in grupos_map:
                alumnos_grp = [
                    dict(al)
                    for al in conn.execute(
                        """
                        SELECT al.matricula, al.nombre
                        FROM alumno_grupos ag JOIN alumnos al ON al.matricula = ag.matricula
                        WHERE ag.grupo_id = ?
                        ORDER BY al.matricula
                        """,
                        (gid,),
                    ).fetchall()
                ]
                grupos_map[gid] = {
                    "grupo_id": gid,
                    "clave_grupo": b["clave_grupo"],
                    "carrera": b["carrera"],
                    "cuatrimestre": b["cuatrimestre"],
                    "turno": b["turno"],
                    "plantel": b["plantel"],
                    "alumnos": alumnos_grp,
                    "bloques": [],
                }
            grupos_map[gid]["bloques"].append(b)
    return {"docente": target_doc, "grupos": list(grupos_map.values())}


@router.get("/bitacora", dependencies=[Depends(require_roles_dep("control_escolar", "coordinacion", "admin"))])
def listar_bitacora_global(
    matricula: str | None = None,
    herramienta: str | None = None,
    actor_rol: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Visor global paginado de eventos en `bitacora_agentes` para Control Escolar, Coordinación y Admin."""
    return obtener_bitacora_global(
        matricula=matricula,
        herramienta=herramienta,
        actor_rol=actor_rol,
        limit=limit,
        offset=offset,
    )
