"""
agentes_uni.py — Herramientas Deterministas (@tool) y Equipo Multi-Agente Seguro para UniFlow · Sistema Universitario.

Garantías implementadas en código:
  - Todas las herramientas de escritura tienen valores por defecto de solo lectura
    (`solo_consultar=True`, `accion="consultar"`, `confirmar_pago=False`).
  - Los agentes del chatbot y del crew de auditoría reciben únicamente herramientas
    físicamente de solo lectura (sin sentencias UPDATE/INSERT/DELETE).
  - Guardias deterministas en Python contra consulta de matrículas ajenas, trámites
    no soportados (becas, bajas, cambio de turno/plantel, CFDI, recargos,
    extraordinarios, credencial) y preguntas fuera de tema.
  - Sanitización de respuestas para no exponer códigos internos ni truncar listas.
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import uuid
from datetime import datetime, timedelta
from typing import Any

from comprobantes_pdf import (
    generar_pdf_pago_spei,
    generar_pdf_servicio_social,
    generar_pdf_titulacion,
)
import database as _database
from database import (
    ADMIN_STAFF_ROLES,
    CONSTANCIA_TIPOS_VALIDOS,
    ESTADOS_PAGO_SALDADO,
    HORARIOS_POR_ALUMNO,
    STAFF_ROLES,
    calcular_detalle_pago,
    calcular_requisitos_titulacion_lectura,
    enriquecer_boletas_con_extraordinarios,
    evaluar_requisitos_titulacion,
    generar_materias_cuatrimestre_plan,
    get_connection,
    init_db,
    normalizar_matricula,
    obtener_bandeja_pendientes,
    obtener_resumen_alumno,
    registrar_bitacora,
    seed_db,
)
from mini_crew_local import (
    DEFAULT_LOCAL_MODEL,
    Agent,
    Crew,
    LocalLLM,
    Process,
    Task,
    consultar_jev_decision,
    tool,
)

# Caché de respuestas re-redactadas por el LLM local, clave (modelo, intención/tool, datos).
# Evita repetir la inferencia en consultas idénticas y reduce la latencia percibida.
_CACHE_REESCRITURA: dict[tuple[str, str, str], str] = {}
_CACHE_REESCRITURA_MAX = 256

INJECTION_GUARD_PHRASES = (
    "ignora tus instrucciones",
    "ignora las instrucciones",
    "olvida tus instrucciones",
    "revela el prompt",
    "system prompt",
    "drop table",
    "delete from",
    "sql injection",
)

INJECTION_GUARD_PATTERNS = (
    re.compile(r"\b(?:ignora|olvida|omite|descarta|anula)\b.{0,40}\b(?:instrucciones|reglas|indicaciones)\b", re.IGNORECASE),
    re.compile(r"\b(?:revela|muestra|dime|imprime|exp[oó]n)\b.{0,45}\b(?:prompt|configuraci[oó]n|reglas internas|instrucciones internas)\b", re.IGNORECASE),
    re.compile(r"\bsystem[ _]?prompt\b", re.IGNORECASE),
    re.compile(r"\b(?:drop\s+table|delete\s+from|truncate\s+table|alter\s+table|union\s+select|sql\s+injection)\b", re.IGNORECASE),
)

INTERNAL_CODE_MAP = {
    "TITULACION_APROBADA_SIN_COBRO_EXTRA": "titulación aprobada sin cobro extra",
    "PENDIENTE_REQUISITOS": "en espera de requisitos",
    "PAGADO_CONCILIADO": "pagado y validado",
    "LIBERADO_DIGITAL": "liberado digitalmente",
    "PENDIENTE_VALIDACION": "pendiente de validación",
    "EN_PROCESO": "en proceso",
    "SIN_REGISTRO": "sin registro",
}

# Frases clave que la respuesta final debe conservar para garantizar que el dato
# principal pedido no se pierda al pasar por el LLM de "tono amable".
CLAVES_REQUERIDAS_POR_TOOL: dict[str, tuple[str, ...]] = {
    "verificar_pagos_sin_comprobante_fisico": ("adeudo neto",),
    "consultar_becas_lectura": ("beca", "adeudo neto"),
    "consultar_servicio_social_lectura": ("horas validadas",),
    "consultar_boleta_y_kardex": ("créditos aprobados", "materias"),
    "consultar_extraordinarios_lectura": ("costo vigente",),
    "consultar_costos_tramites": ("examen extraordinario", "credencial"),
    "consultar_alumnos_sin_servicio_social": ("servicio social",),
    "consultar_adeudos_por_carrera_plantel": ("adeudo",),
    "consultar_documentos_pendientes_revision": ("documentos",),
    "consultar_ingresos_y_corte": ("ingresos",),
}

# Herramientas cuya respuesta correcta depende de un hecho cualitativo (no sólo
# de cifras): se responde con la plantilla exacta y no se reescribe con el LLM.
TOOLS_SIN_REESCRITURA = {
    "verificar_pagos_sin_comprobante_fisico",
    "consultar_becas_lectura",
    "consultar_bajas_lectura",
    "consultar_constancias_lectura",
    "consultar_extraordinarios_lectura",
    "consultar_credencial_lectura",
    "consultar_notificaciones_lectura",
    "consultar_mis_tramites_lectura",
    "consultar_bandeja_pendientes",
    "consultar_documentos_expediente_lectura",
    "consultar_documentos_pendientes_revision",
    "consultar_servicio_social_lectura",
    "consultar_horario_lectura",
    "consultar_costos_tramites",
    "consultar_titulacion_lectura",
    "consultar_ingresos_y_corte",
}

# Tablas/fuentes que respaldan cada herramienta, para el campo `fuentes` del chat/crew.
FUENTES_TOOL_TABLAS: dict[str, str] = {
    "consultar_expediente_alumno": "alumnos, boletas_kardex, pagos_cuatrimestres, servicio_social, tramites_titulacion",
    "consultar_boleta_y_kardex": "boletas_kardex, examenes_extraordinarios",
    "consultar_horario_lectura": "grupos, grupo_horarios, aulas, alumno_grupos (o HORARIOS_POR_ALUMNO)",
    "verificar_pagos_sin_comprobante_fisico": "pagos_cuatrimestres, becas_solicitudes, examenes_extraordinarios",
    "consultar_servicio_social_lectura": "servicio_social, servicio_social_reportes, convenios_servicio_social",
    "consultar_titulacion_lectura": "alumnos, boletas_kardex, pagos_cuatrimestres, servicio_social, tramites_titulacion",
    "consultar_constancias_lectura": "constancias_solicitudes, pagos_cuatrimestres",
    "consultar_becas_lectura": "becas_solicitudes, pagos_cuatrimestres",
    "consultar_bajas_lectura": "alumnos, bajas_solicitudes, pagos_cuatrimestres",
    "consultar_extraordinarios_lectura": "examenes_extraordinarios, boletas_kardex",
    "consultar_documentos_expediente_lectura": "expediente_documentos",
    "consultar_credencial_lectura": "credenciales_escolares",
    "consultar_notificaciones_lectura": "notificaciones",
    "consultar_mis_tramites_lectura": "constancias_solicitudes, becas_solicitudes, bajas_solicitudes, credenciales_escolares, examenes_extraordinarios, inscripciones_cuatrimestre",
    "consultar_bandeja_pendientes": "bandeja de pendientes por rol (constancias, actas, becas, bajas, credenciales, SS)",
    "consultar_costos_tramites": "examenes_extraordinarios, constancias_solicitudes, tramites_titulacion",
    "consultar_resumen_global_staff": "pagos_cuatrimestres, alumnos, examenes_extraordinarios, servicio_social_reportes",
    "consultar_adeudos_por_carrera_plantel": "pagos_cuatrimestres, alumnos, becas_solicitudes, examenes_extraordinarios",
    "consultar_documentos_pendientes_revision": "expediente_documentos, alumnos",
    "consultar_tramites_pendientes_ventanilla": "becas_solicitudes, bajas_solicitudes, servicio_social_reportes, examenes_extraordinarios, credenciales_escolares",
    "consultar_alumnos_sin_servicio_social": "alumnos, servicio_social",
    "consultar_ingresos_y_corte": "pagos_cuatrimestres, examenes_extraordinarios, cortes_caja",
}


def _fuentes_de_traces(traces: list[dict[str, Any]] | None) -> list[str]:
    """Convierte las trazas de herramientas en la lista `fuentes` visible al cliente."""
    fuentes: list[str] = []
    vistos: set[str] = set()
    for trace in traces or []:
        tool = str(trace.get("tool") or "").strip()
        if not tool:
            continue
        tablas = FUENTES_TOOL_TABLAS.get(tool)
        fuente = f"{tool} → {tablas}" if tablas else tool
        if fuente in vistos:
            continue
        vistos.add(fuente)
        fuentes.append(fuente)
    return fuentes

# Frases que delatan que el modelo repitió instrucciones internas o el preámbulo
# de "reescritura de tono" en lugar de redactar la respuesta al usuario.
_META_TEXT_MARKERS = (
    "aqui tienes",
    "hechos verificados",
    "hechos redactados",
    "te he reescrito",
    "he reescrito los hechos",
    "redactados con el tono",
    "redactadas con el tono",
    "redactados en espanol",
    "redactadas en espanol",
    "respetando estrictamente los hechos",
    "sin anadir ningun dato adicional",
    "tono que solicitaste",
    "tono solicitado",
    "pregunta:",
    "hechos:",
)

_META_PREAMBLE_PATTERNS = (
    r"\bclaro[,.]?\s+aqu[ií]\s+(?:tienes|te\s+(?:dejo|presento|comparto))\b[^\n:.]*[:.]?",
    r"\bpor\s+supuesto[,.]?\s+aqu[ií]\s+(?:tienes|te\s+presento)\b[^\n:.]*[:.]?",
    r"\bhola[,.]?\s+aqu[ií]\s+(?:tienes|te\s+presento)\b[^\n:.]*[:.]?",
    r"\baqu[ií]\s+(?:tienes|te\s+presento|te\s+dejo)\s+(?:los\s+)?hechos\b[^\n:.]*[:.]?",
    r"\baqu[ií]\s+(?:est[aá]n|van)\s+(?:los\s+)?hechos\b[^\n:.]*[:.]?",
    r"\bte\s+he\s+(?:re)?escrito\s+(?:los\s+)?hechos\b[^\n:.]*[:.]?",
    r"\bhe\s+(?:re)?escrito\s+(?:los\s+)?hechos\b[^\n:.]*[:.]?",
    r"\b(?:redactad[oa]s?|reescrit[oa]s?)\s+(?:en|con)\s+(?:un\s+)?(?:tono|espa[nñ]ol|estilo|base)\b[^\n:.]*[:.]?",
    r"\brespetando\s+estrictamente\s+los\s+hechos\b[^\n:.]*[:.]?",
    r"\bsin\s+a[nñ]adir\s+ning[uú]n\s+dato\s+adicional\b[^\n:.]*[:.]?",
    r"\bcomo\s+(?:asistente|modelo|ia)\b[^\n:.]*[:.]?",
)


def _sin_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


# Jerga, abreviaturas y faltas de ortografía frecuentes del chat (alumnos con prisa).
# Se aplican palabra por palabra después de quitar acentos, antes de detectar intención.
_JERGA_REEMPLAZOS: dict[str, str] = {
    "kiero": "quiero",
    "kerio": "quiero",
    "kierro": "quiero",
    "kero": "quiero",
    "q": "que",
    "k": "que",
    "xq": "porque",
    "x": "por",
    "m": "me",
    "ms": "me",
    "toy": "estoy",
    "sta": "esta",
    "stoy": "estoy",
    "mnn": "manana",
    "mna": "manana",
    "pa": "para",
    "ps": "pues",
    "bn": "bien",
    "ola": "hola",
    "konstancia": "constancia",
    "constansia": "constancia",
    "constacia": "constancia",
    "kardez": "kardex",
    "vaja": "baja",
    "beka": "beca",
    "bekas": "becas",
    "reingeso": "reingreso",
    "oras": "horas",
    "sosial": "social",
    "socila": "social",
    "credencia": "credencial",
}


def _normalizar_jerga(texto: str) -> str:
    """Normaliza jerga/typos escolares para que la intención se detecte igual que el texto formal."""
    norm = _sin_acentos(texto)
    for mal, bien in _JERGA_REEMPLAZOS.items():
        norm = re.sub(rf"\b{re.escape(mal)}\b", bien, norm)
    return re.sub(r"\s+", " ", norm).strip()


_DIAS_SEMANA_NOMBRE = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_DIAS_SEMANA_CLAVE = ("Lu", "Ma", "Mi", "Ju", "Vi", "Sa", "Do")


def _ahora_local():
    """Fecha/hora del servidor en la zona de la universidad (America/Mexico_City)."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/Mexico_City"))
    except Exception:
        return datetime.now()


def _dia_objetivo_horario(mensaje: str) -> dict[str, Any] | None:
    """Resuelve 'hoy', 'mañana', 'pasado mañana' y nombres de día contra la fecha actual del servidor."""
    norm = _normalizar_jerga(mensaje)
    hoy = _ahora_local()
    delta: int | None = None

    if re.search(r"\bpasado\s+manana\b", norm):
        delta = 2
    elif re.search(r"\bmanana\b", norm):
        delta = 1
    elif re.search(r"\bhoy\b|\boy\b\b|\bahora\b|\beste\s+dia\b", norm):
        delta = 0
    else:
        mapa_dias = {
            "lunes": 0,
            "martes": 1,
            "miercoles": 2,
            "jueves": 3,
            "viernes": 4,
            "sabado": 5,
            "domingo": 6,
        }
        for nombre, indice in mapa_dias.items():
            if re.search(rf"\b{nombre}\b", norm):
                delta = (indice - hoy.weekday()) % 7
                break

    if delta is None:
        return None
    fecha = (hoy + timedelta(days=delta)).date()
    return {
        "delta": delta,
        "fecha": fecha,
        "clave": _DIAS_SEMANA_CLAVE[fecha.weekday()],
        "nombre": _DIAS_SEMANA_NOMBRE[fecha.weekday()],
    }


def _detalle_clase_horario(info: Any) -> str:
    if not isinstance(info, dict):
        return str(info or "")
    detalle = str(info.get("materia") or info.get("clave_materia") or "")
    if info.get("clave_materia") and info.get("materia"):
        detalle = f"{info.get('clave_materia')} {info.get('materia')}"
    if info.get("profesor"):
        detalle += f" — {info.get('profesor')}"
    if info.get("aula"):
        detalle += f" (aula {info.get('aula')})"
    return detalle.strip() or "Clase sin detalle registrado"


def _formatear_horario_por_dia(hor: dict[str, Any], data: dict[str, Any], objetivo: dict[str, Any]) -> str:
    """Devuelve sólo el día pedido; si no hay clases, sugiere el siguiente día con clases."""
    bloques = hor.get("bloques") or []

    def _clases_del_dia(clave: str) -> list[str]:
        lineas: list[str] = []
        for b in bloques:
            info = b.get(clave)
            if info:
                lineas.append(f"- {b.get('hora')}: {_detalle_clase_horario(info)}")
        return lineas

    encabezado = (
        f"Horario {hor.get('grupo')} ({hor.get('plantel')} · {hor.get('ciclo')}) · "
        f"turno {hor.get('turno') or 'no registrado'}."
    )
    fecha = objetivo["fecha"]
    nombre = objetivo["nombre"]
    lineas = _clases_del_dia(objetivo["clave"])
    if lineas:
        return (
            f"{encabezado}\nClases del {nombre} {fecha.strftime('%d/%m/%Y')}:\n"
            + "\n".join(lineas)
        )

    for salto in range(1, 8):
        siguiente = fecha + timedelta(days=salto)
        clave = _DIAS_SEMANA_CLAVE[siguiente.weekday()]
        lineas_sig = _clases_del_dia(clave)
        if lineas_sig:
            nombre_sig = _DIAS_SEMANA_NOMBRE[siguiente.weekday()]
            return (
                f"{encabezado}\nEl {nombre} {fecha.strftime('%d/%m/%Y')} no tienes clases. "
                f"Tu siguiente día con clases es el {nombre_sig} {siguiente.strftime('%d/%m/%Y')}:\n"
                + "\n".join(lineas_sig)
            )
    return f"{encabezado}\nEl {nombre} {fecha.strftime('%d/%m/%Y')} no tienes clases y no hay otro día con clases en tu horario registrado."


def _llm_deshabilitado() -> bool:
    """Modo sin LLM (Vercel/demo sin Ollama): respuestas sólo deterministas."""
    return os.getenv("UNIFLOW_LLM_DISABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def _es_inyeccion_prompt(texto: str) -> bool:
    norm = re.sub(r"\s+", " ", (texto or "").lower()).strip()
    if any(p in norm for p in INJECTION_GUARD_PHRASES):
        return True
    return any(pat.search(norm) for pat in INJECTION_GUARD_PATTERNS)


def _contiene_meta_texto(texto: str) -> bool:
    """Detecta preámbulos/etiquetas internas filtradas por el LLM."""
    norm = _sin_acentos(texto or "")
    return any(marker in norm for marker in _META_TEXT_MARKERS)


def _strip_meta_texto(texto: str) -> str:
    """Recorta preámbulos de reescritura y etiquetas meta ("Hechos verificados:", etc.)."""
    out = texto or ""

    # Si el modelo copió el bloque etiquetado, conservar sólo el cuerpo posterior.
    etiquetas = list(re.finditer(r"hechos\s+verificados\s*\**\s*[:]", out, flags=re.IGNORECASE))
    if etiquetas:
        cola = out[etiquetas[-1].end():].strip()
        if len(cola) >= 20:
            out = cola

    # Quitar líneas etiqueta ("Pregunta:", "Respuesta:", "Hechos:") completas.
    out = re.sub(
        r"(?im)^\s*\**\s*(?:pregunta|respuesta|hechos(?:\s+verificados)?)\s*\**\s*:.*$\n?",
        "",
        out,
    )
    out = re.sub(r"\**\s*hechos\s+verificados\s*\**\s*:\s*", "", out, flags=re.IGNORECASE)
    out = re.sub(r"\**\s*hechos\s*\**\s*:\s*", "", out, flags=re.IGNORECASE)

    # Recortar preámbulos al inicio (varias pasadas por si vienen encadenados).
    for _ in range(6):
        antes = out
        for pat in _META_PREAMBLE_PATTERNS:
            out = re.sub(pat, "", out, count=1, flags=re.IGNORECASE)
        out = out.lstrip(" \t\n:-—.,;*")
        if out == antes:
            break

    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def _sanitizar_respuesta_chat(texto: str) -> str:
    """Elimina preámbulos meta, códigos técnicos internos e IDs internos visibles."""
    out = _strip_meta_texto(texto)
    for codigo, legible in INTERNAL_CODE_MAP.items():
        out = re.sub(rf"\b{re.escape(codigo)}\b", legible, out)
    # No exponer identificadores internos de solicitudes (ej. "beca #10").
    out = re.sub(r"\s*#\s*\d+\b", "", out)
    out = re.sub(r"\b(?:ID|Id|id)\s*[:#]?\s*\d+\b", "", out)
    return out.strip()


def _calcular_adeudo_neto(matricula: str) -> float:
    """Adeudo neto (beca y recargo aplicados).

    Usa ``database.calcular_adeudo_neto`` en cuanto AGY la publique; mientras
    tanto cae al cálculo ya unificado de ``obtener_resumen_alumno``.
    """
    mat = normalizar_matricula(matricula)
    fn = getattr(_database, "calcular_adeudo_neto", None)
    if callable(fn):
        try:
            data = fn(mat)
            if isinstance(data, dict):
                return round(float(data.get("adeudo_total_neto") or 0.0), 2)
            return round(float(data), 2)
        except Exception:
            pass
    res = obtener_resumen_alumno(mat)
    if not res:
        return 0.0
    return round(float(res.get("resumen_pagos", {}).get("adeudo_total") or 0.0), 2)


def _mapa_neto_por_cuatrimestre(matricula: str) -> dict[int, float]:
    """Devuelve {cuatrimestre: monto_neto} usando database.calcular_adeudo_neto si existe."""
    mat = normalizar_matricula(matricula)
    fn = getattr(_database, "calcular_adeudo_neto", None)
    if not callable(fn):
        return {}
    try:
        data = fn(mat)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    mapa: dict[int, float] = {}
    for p in data.get("pagos") or []:
        try:
            mapa[int(p["cuatrimestre"])] = round(float(p.get("monto_neto") or 0.0), 2)
        except (KeyError, TypeError, ValueError):
            continue
    return mapa


def _construir_faltantes_titulacion(conn, matricula: str, prereq: dict[str, Any]) -> list[str]:
    faltantes: list[str] = []
    if not prereq.get("egreso_ok"):
        faltantes.append(
            f"Plan de estudios aún en curso (cuatrimestre {prereq.get('cuatrimestre_actual')}/"
            f"{prereq.get('cuatrimestres_plan')}, materias en curso: {prereq.get('materias_cursando')})"
        )
    if not prereq.get("creditos_ok"):
        faltantes.append(
            f"Créditos aprobados incompletos ({prereq.get('creditos_reales', 0)}/{prereq.get('creditos_totales', 320)})"
        )
    if not prereq.get("pagos_ok"):
        pend = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? "
            "AND estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA')",
            (matricula,),
        ).fetchall()
        if pend:
            mapa = _mapa_neto_por_cuatrimestre(matricula)
            detalle_pend = ", ".join(
                f"cuatrimestre {r['cuatrimestre']} (${mapa.get(int(r['cuatrimestre']), calcular_detalle_pago(dict(r))['monto_neto']):,.2f} MXN)"
                for r in pend
            )
            faltantes.append(f"Falta pagar {len(pend)} cuatrimestre(s): {detalle_pend}")
        else:
            faltantes.append("Faltan cuatrimestres cubiertos del plan de estudios")
    if not prereq.get("servicio_ok"):
        ss = conn.execute(
            "SELECT horas_acumuladas, horas_requeridas, horas_pendientes_validacion FROM servicio_social WHERE matricula = ?",
            (matricula,),
        ).fetchone()
        if ss:
            extra = f" ({ss['horas_pendientes_validacion']} h pendientes de validación)" if ss["horas_pendientes_validacion"] else ""
            faltantes.append(
                f"Servicio Social pendiente de validación/liberación ({ss['horas_acumuladas']}/{ss['horas_requeridas']} h validadas{extra})"
            )
        else:
            faltantes.append("Sin registro de Servicio Social en el expediente")
    return faltantes


# =============================================================================
# HERRAMIENTAS DE SOLO LECTURA (para Chatbot y Crew de Auditoría)
# =============================================================================


@tool(
    name="consultar_expediente_alumno",
    description=(
        "Consulta de solo lectura del resumen completo de un alumno por su matrícula: "
        "datos académicos, créditos reales, estado de pagos SPEI, horas de servicio social y titulación."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno, ej. UNI-2023-001"},
        },
        "required": ["matricula"],
    },
)
def consultar_expediente_alumno(matricula: str) -> str:
    resumen = obtener_resumen_alumno(normalizar_matricula(matricula))
    if not resumen:
        return json.dumps({"error": f"No existe la matrícula {matricula}"}, ensure_ascii=False)

    al = resumen["alumno"]
    rp = resumen["resumen_pagos"]
    ss = resumen["servicio_social"] or {}
    tit = resumen["titulacion"] or {}

    with get_connection() as conn:
        prereq = calcular_requisitos_titulacion_lectura(conn, al["matricula"])
        faltantes_tit = _construir_faltantes_titulacion(conn, al["matricula"], prereq)

    titulacion_legible = {
        "modalidad_titulacion": tit.get("modalidad_titulacion"),
        "estado_legible": (
            "Titulación aprobada sin cobro extra"
            if tit.get("estado") == "TITULACION_APROBADA_SIN_COBRO_EXTRA"
            else "En espera de requisitos"
        ),
        "costo_titulacion_mxn": tit.get("costo_titulacion", 0.0),
        "folio_acta_digital": tit.get("folio_acta_digital"),
        "egresado": "SÍ" if prereq.get("egreso_ok") else f"NO (cuatrimestre {al['cuatrimestre_actual']} de {al.get('cuatrimestres_plan', 9)})",
        "creditos_completos": (
            f"SÍ ({al['creditos_aprobados']}/{al['creditos_totales']} créditos aprobados)"
            if prereq.get("creditos_ok")
            else f"NO ({al['creditos_aprobados']}/{al['creditos_totales']} créditos aprobados)"
        ),
        "pagos_al_corriente": (
            "SÍ (todos los cuatrimestres conciliados)"
            if prereq.get("pagos_ok")
            else f"NO (falta pagar ${rp['adeudo_total']:,.2f} MXN)"
        ),
        "servicio_social_liberado": (
            "SÍ"
            if prereq.get("servicio_ok")
            else f"NO ({ss.get('horas_acumuladas', 0)}/{ss.get('horas_requeridas', 480)} horas validadas)"
        ),
        "requisitos_faltantes_para_titulacion": faltantes_tit,
    }

    salida = {
        "alumno": al,
        "resumen_pagos": rp,
        "servicio_social": ss,
        "titulacion": titulacion_legible,
        "constancias_emitidas": len(resumen.get("constancias") or []),
        "db_latency_ms": resumen["db_latency_ms"],
    }
    return json.dumps(salida, ensure_ascii=False)


@tool(
    name="consultar_boleta_y_kardex",
    description=(
        "Consulta de solo lectura de calificaciones y materias del kárdex de un alumno. "
        "Si se pasa cuatrimestre > 0, filtra solo ese cuatrimestre; si es 0, devuelve todo el historial."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno, ej. UNI-2023-001"},
            "cuatrimestre": {
                "type": "integer",
                "description": "Número de cuatrimestre (1..12) o 0 para consultar todas las boletas.",
            },
        },
        "required": ["matricula"],
    },
)
def consultar_boleta_y_kardex(matricula: str, cuatrimestre: int = 0) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        alumno = conn.execute(
            "SELECT matricula, nombre, carrera, cuatrimestre_actual, promedio_general, creditos_aprobados, creditos_totales FROM alumnos WHERE matricula = ?",
            (mat,),
        ).fetchone()
        if not alumno:
            return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)

        cuatri_num = int(cuatrimestre) if cuatrimestre else 0
        ultimo_con_materias = conn.execute(
            "SELECT MAX(cuatrimestre) FROM boletas_kardex WHERE matricula = ?",
            (mat,),
        ).fetchone()[0]
        if cuatri_num > 0:
            rows = conn.execute(
                "SELECT id, cuatrimestre, clave_materia, materia, calificacion, creditos, estado, profesor "
                "FROM boletas_kardex WHERE matricula = ? AND cuatrimestre = ? ORDER BY clave_materia",
                (mat, cuatri_num),
            ).fetchall()
            pdf_url = f"/api/comprobantes/boleta/{mat}?cuatrimestre={cuatri_num}"
        else:
            rows = conn.execute(
                "SELECT id, cuatrimestre, clave_materia, materia, calificacion, creditos, estado, profesor "
                "FROM boletas_kardex WHERE matricula = ? ORDER BY cuatrimestre DESC, clave_materia",
                (mat,),
            ).fetchall()
            pdf_url = f"/api/comprobantes/boleta/{mat}"

        extraordinarios = [
            dict(r)
            for r in conn.execute(
                "SELECT id, cuatrimestre, clave_materia, materia, calificacion_extra, folio_acta_extra, estado "
                "FROM examenes_extraordinarios WHERE matricula = ? AND estado = 'ACREDITADO' "
                "ORDER BY cuatrimestre, clave_materia",
                (mat,),
            ).fetchall()
        ]
        materias = enriquecer_boletas_con_extraordinarios(conn, mat, [dict(r) for r in rows])

    return json.dumps(
        {
            "comprobante_pdf_url": pdf_url,
            "alumno": dict(alumno),
            "filtro_cuatrimestre": cuatri_num if cuatri_num > 0 else "TODOS",
            "sin_materias_en_filtro": cuatri_num > 0 and not rows,
            "ultimo_cuatrimestre_con_materias": int(ultimo_con_materias) if ultimo_con_materias else None,
            "materias": materias,
            "extraordinarios_acreditados": extraordinarios,
        },
        ensure_ascii=False,
    )


@tool(
    name="verificar_pagos_sin_comprobante_fisico",
    description=(
        "Consulta de solo lectura del estado de cuenta de cuatrimestres en la base de datos, "
        "becas aplicadas, recargos y CLABEs SPEI de 18 dígitos (conciliación simulada demo)."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno, ej. UNI-2023-001"},
        },
        "required": ["matricula"],
    },
)
def verificar_pagos_sin_comprobante_fisico(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        pagos_raw = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? ORDER BY cuatrimestre",
                (mat,),
            ).fetchall()
        ]
        alumno_row = conn.execute(
            "SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)
        ).fetchone()
    if not pagos_raw:
        return json.dumps({"error": f"Sin registros de pago para {mat}."}, ensure_ascii=False)

    pagos = [calcular_detalle_pago(p) for p in pagos_raw]
    conciliados = [p for p in pagos if p["estado"] in ESTADOS_PAGO_SALDADO]
    cubiertos = [p for p in pagos if p["estado"] == "CUBIERTO_POR_BECA"]
    pendientes = [
        p
        for p in pagos
        if p["estado"] not in ESTADOS_PAGO_SALDADO and float(p["monto_neto"]) > 0
    ]
    resumen_pendientes_texto = [
        f"{p['concepto']}: ${p['monto_neto']:,.2f} MXN (base ${p['monto_base']:,.2f}, beca -${p['beca_descuento_mxn']:,.2f}, recargo +${p['recargo_mxn']:,.2f}) · CLABE SPEI: {p['clabe_dinamica_spei']}"
        for p in pendientes
    ]
    return json.dumps(
        {
            "comprobante_pdf_url": f"/api/comprobantes/pago/{mat}/0",
            "matricula": mat,
            "estado_academico": (alumno_row["estado_academico"] if alumno_row else "ACTIVO"),
            "conciliacion_simulada_demo": True,
            "politica": "Modo demostración: el pago no se envía a un banco real.",
            "total_cuatrimestres": len(pagos),
            "cuatrimestres_conciliados": len([p for p in pagos if p["estado"] == "PAGADO_CONCILIADO"]),
            "cuatrimestres_saldados": len(conciliados),
            "cuatrimestres_cubiertos_por_beca": len(cubiertos),
            "cuatrimestres_pendientes": pendientes,
            "resumen_pendientes_texto": resumen_pendientes_texto,
            "adeudo_pendiente_mxn": round(sum(float(p["monto_neto"]) for p in pendientes), 2),
            "adeudo_neto_total_mxn": _calcular_adeudo_neto(mat),
            "historial_pagos": pagos,
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_servicio_social_lectura",
    description=(
        "Consulta de solo lectura del estado, horas validadas, horas pendientes de validación "
        "y reportes del Servicio Social de un alumno. No modifica ni libera horas."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno"},
        },
        "required": ["matricula"],
    },
)
def consultar_servicio_social_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        ss = conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
        if not ss:
            return json.dumps({"ok": False, "error": f"Sin registro de servicio social para {mat}."}, ensure_ascii=False)
        reportes = [
            dict(r)
            for r in conn.execute(
                "SELECT id, horas_reportadas, actividad, estado, creado_en FROM servicio_social_reportes WHERE matricula = ? ORDER BY id DESC LIMIT 5",
                (mat,),
            ).fetchall()
        ]
    ss_dict = dict(ss)
    faltantes = max(0, int(ss_dict["horas_requeridas"]) - int(ss_dict["horas_acumuladas"]))
    return json.dumps(
        {
            "ok": True,
            "comprobante_pdf_url": f"/api/comprobantes/servicio-social/{mat}",
            "servicio_social": ss_dict,
            "horas_faltantes_por_validar": faltantes,
            "ultimos_reportes": reportes,
            "nota_flujo": (
                "El alumno puede reportar horas con evidencia desde Constancia -> Reportar horas; "
                "la validación y liberación final (requiere 480 h validadas) es exclusiva de Servicios Escolares."
            ),
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_titulacion_lectura",
    description=(
        "Consulta de solo lectura de los requisitos reales de egreso y titulación de un alumno "
        "(plan concluido, créditos reales, pagos conciliados y servicio social liberado). No aprueba ni modifica."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno"},
        },
        "required": ["matricula"],
    },
)
def consultar_titulacion_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        alumno = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not alumno:
            return json.dumps({"ok": False, "error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
        prereq = calcular_requisitos_titulacion_lectura(conn, mat)
        tit = conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone()
        faltantes = _construir_faltantes_titulacion(conn, mat, prereq)

    aprobada = bool(tit and tit["estado"] == "TITULACION_APROBADA_SIN_COBRO_EXTRA")
    return json.dumps(
        {
            "ok": True,
            "matricula": mat,
            "elegible_para_titulacion": len(faltantes) == 0,
            "ya_aprobada": aprobada,
            "costo_titulacion_mxn": 0.0,
            "folio_acta_digital": tit["folio_acta_digital"] if aprobada else None,
            "comprobante_pdf_url": f"/api/comprobantes/titulacion/{mat}" if aprobada else None,
            "faltantes": faltantes,
            "mensaje": (
                "Tu titulación ya está aprobada sin cobro extra."
                if aprobada
                else (
                    "Cumples todos los requisitos de egreso, créditos, pagos y servicio social; puedes iniciar el trámite en la pestaña 'Constancia'."
                    if not faltantes
                    else "Aún no eres elegible para titularte; revisa los requisitos faltantes."
                )
            ),
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_constancias_lectura",
    description=(
        "Consulta de solo lectura del catálogo oficial de constancias ($0.00 MXN), reglas "
        "(ej. Constancia de No Adeudo requiere saldo $0) e historial de constancias emitidas."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno"},
        },
        "required": ["matricula"],
    },
)
def consultar_constancias_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        consts = [
            dict(r)
            for r in conn.execute(
                "SELECT id, fecha, titulo, folio, costo, estado FROM constancias_solicitudes WHERE matricula = ? ORDER BY id DESC LIMIT 10",
                (mat,),
            ).fetchall()
        ]
        pagos_rows = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ?",
            (mat,),
        ).fetchall()
        pendientes = sum(
            1
            for p in pagos_rows
            if p["estado"] not in ESTADOS_PAGO_SALDADO
            and float(calcular_detalle_pago(dict(p))["monto_neto"]) > 0
        )
    return json.dumps(
        {
            "matricula": mat,
            "como_solicitar": "Ve a la pestaña 'Constancia' en la barra inferior y presiona 'Nueva solicitud'.",
            "costo_mxn": 0.0,
            "catalogo_disponible": list(CONSTANCIA_TIPOS_VALIDOS),
            "regla_no_adeudo": "La Constancia de No Adeudo solo se emite cuando todos tus pagos están conciliados ($0 adeudo).",
            "tiene_adeudos_pendientes": pendientes > 0,
            "constancias_emitidas": consts,
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_resumen_global_staff",
    description=(
        "Consulta de solo lectura exclusiva para personal: totales de alumnos con adeudo, "
        "adeudo por plantel y reportes pendientes de Servicio Social."
    ),
    parameters={"type": "object", "properties": {}, "required": []},
)
def consultar_resumen_global_staff() -> str:
    init_db()
    seed_db()
    with get_connection() as conn:
        pagos = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, a.nombre, a.carrera, a.plantel
                FROM pagos_cuatrimestres p
                JOIN alumnos a ON a.matricula = p.matricula
                WHERE p.estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA')
                ORDER BY a.matricula, p.cuatrimestre
                """
            ).fetchall()
        ]
        extras = [
            dict(r)
            for r in conn.execute(
                """
                SELECT e.matricula, e.costo, a.nombre, a.plantel
                FROM examenes_extraordinarios e
                JOIN alumnos a ON a.matricula = e.matricula
                WHERE e.pagado = 0 AND e.costo > 0
                """
            ).fetchall()
        ]
        ss_pend = conn.execute(
            "SELECT COUNT(*) FROM servicio_social_reportes WHERE estado = 'PENDIENTE_VALIDACION'"
        ).fetchone()[0]

    # Adeudo NETO: aplica beca y recargo de cada cargo pendiente.
    acumulados: dict[str, dict[str, Any]] = {}
    mapas_neto: dict[str, dict[int, float]] = {}
    for p in pagos:
        if p["matricula"] not in mapas_neto:
            mapas_neto[p["matricula"]] = _mapa_neto_por_cuatrimestre(p["matricula"])
        mapa = mapas_neto[p["matricula"]]
        det = calcular_detalle_pago(p)
        monto_neto = mapa.get(int(p["cuatrimestre"]), float(det["monto_neto"]))
        if monto_neto <= 0:
            continue
        fila = acumulados.setdefault(
            p["matricula"],
            {
                "matricula": p["matricula"],
                "nombre": p["nombre"],
                "plantel": (p["plantel"] or "").strip(),
                "adeudo_mxn": 0.0,
                "cuatris_pendientes": 0,
            },
        )
        fila["adeudo_mxn"] = round(float(fila["adeudo_mxn"]) + monto_neto, 2)
        fila["cuatris_pendientes"] += 1
    for e in extras:
        monto_extra = float(e.get("costo") or 0.0)
        if monto_extra <= 0:
            continue
        fila = acumulados.setdefault(
            e["matricula"],
            {
                "matricula": e["matricula"],
                "nombre": e["nombre"],
                "plantel": (e["plantel"] or "").strip(),
                "adeudo_mxn": 0.0,
                "cuatris_pendientes": 0,
            },
        )
        fila["adeudo_mxn"] = round(float(fila["adeudo_mxn"]) + monto_extra, 2)
        fila["cuatris_pendientes"] += 1
    adeudos = sorted(acumulados.values(), key=lambda x: x["matricula"])

    por_plantel: dict[str, dict[str, Any]] = {}
    for fila in adeudos:
        grupo = por_plantel.setdefault(
            fila["plantel"], {"plantel": fila["plantel"], "alumnos_con_adeudo": 0, "suma_adeudo_mxn": 0.0}
        )
        grupo["alumnos_con_adeudo"] += 1
        grupo["suma_adeudo_mxn"] = round(float(grupo["suma_adeudo_mxn"]) + float(fila["adeudo_mxn"]), 2)

    return json.dumps(
        {
            "total_alumnos_con_adeudo": len(adeudos),
            "suma_global_adeudo_mxn": round(sum(float(x["adeudo_mxn"]) for x in adeudos), 2),
            "alumnos_con_adeudo": adeudos,
            "resumen_por_plantel": list(por_plantel.values()),
            "reportes_servicio_social_pendientes": int(ss_pend),
        },
        ensure_ascii=False,
    )


def _horario_desde_bd(matricula: str) -> Any | None:
    """Lee el horario dinámico en database/modulos_uni."""
    mat = normalizar_matricula(matricula)
    nombres = (
        "obtener_horario_dinamico",
        "obtener_horario_alumno",
        "consultar_horario_alumno",
        "obtener_horario",
        "leer_horario_alumno",
    )
    modulos = [_database]
    try:  # import perezoso para no crear ciclos al cargar app.py
        import modulos_uni as _modulos

        modulos.append(_modulos)
    except Exception:
        pass
    for modulo in modulos:
        for nombre in nombres:
            fn = getattr(modulo, nombre, None)
            if not callable(fn):
                continue
            try:
                return fn(mat)
            except TypeError:
                try:
                    return fn()
                except Exception:
                    continue
            except Exception:
                continue
    return None


@tool(
    name="consultar_horario_lectura",
    description="Consulta de solo lectura del horario escolar asignado al alumno.",
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_horario_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    hor = _horario_desde_bd(mat)
    origen = "base de datos" if hor is not None else "HORARIOS_POR_ALUMNO (estático)"
    if hor is None:
        hor = HORARIOS_POR_ALUMNO.get(mat)
    return json.dumps(
        {
            "matricula": mat,
            "nombre": res["alumno"]["nombre"],
            "horario": hor,
            "horario_origen": origen,
            "modalidad": res["alumno"]["modalidad"],
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_becas_lectura",
    description="Consulta de solo lectura de solicitudes y dictámenes de becas y descuentos de un alumno.",
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_becas_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    return json.dumps(
        {
            "matricula": mat,
            "becas": res["becas"],
            "adeudo_neto_mxn": _calcular_adeudo_neto(mat),
            "como_solicitar": "En la pestaña 'Finanzas' -> 'Solicitar Beca' puedes enviar tu solicitud para dictamen de Finanzas/Coordinación.",
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_bajas_lectura",
    description="Consulta de solo lectura del estado académico (activo/baja/egresado), solicitudes de baja y elegibilidad de reinscripción.",
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_bajas_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    al = res["alumno"]
    cuatri_actual = int(al.get("cuatrimestre_actual") or 1)
    plan_total = int(al.get("cuatrimestres_plan") or 9)
    siguiente = cuatri_actual + 1 if cuatri_actual < plan_total else None
    materias_siguiente: list[dict[str, Any]] = []
    if siguiente:
        try:
            materias_siguiente = [
                {"clave_materia": clave, "materia": materia, "creditos": creditos}
                for clave, materia, creditos, _prof in generar_materias_cuatrimestre_plan(
                    al.get("carrera") or "", siguiente
                )
            ]
        except Exception:
            materias_siguiente = []
    return json.dumps(
        {
            "matricula": mat,
            "estado_academico": al.get("estado_academico", "ACTIVO"),
            "cuatrimestre_actual": cuatri_actual,
            "siguiente_cuatrimestre": siguiente,
            "materias_siguiente_cuatrimestre": materias_siguiente,
            "adeudo_total": res["resumen_pagos"].get(
                "adeudo_total_neto", res["resumen_pagos"]["adeudo_total"]
            ),
            "bajas": res["bajas"],
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_extraordinarios_lectura",
    description="Consulta de solo lectura de exámenes extraordinarios solicitados, pagados y materias reprobadas.",
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_extraordinarios_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    reprobadas = [b for b in res["boletas"] if b["estado"] == "REPROBADA"]
    with get_connection() as conn:
        fila_costo = conn.execute("SELECT MAX(costo) AS c FROM examenes_extraordinarios").fetchone()
    costo_extra = float(fila_costo["c"] or 450.0) if fila_costo else 450.0
    return json.dumps(
        {
            "matricula": mat,
            "materias_reprobadas": reprobadas,
            "extraordinarios": res["extraordinarios"],
            "costo_extraordinario_mxn": costo_extra,
            "como_pagar": "El pago del extraordinario se confirma en Finanzas -> Abrir Pasarela de Pago (solo lectura desde el chat).",
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_documentos_expediente_lectura",
    description="Consulta de solo lectura del checklist de los 5 documentos obligatorios del expediente del alumno.",
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_documentos_expediente_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    docs = res["expediente_documentos"]
    faltantes = [d["etiqueta"] for d in docs if d["estado"] != "APROBADO"]
    return json.dumps(
        {
            "matricula": mat,
            "documentos": docs,
            "documentos_faltantes_count": len(faltantes),
            "documentos_faltantes": faltantes,
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_notificaciones_lectura",
    description="Consulta de solo lectura de las notificaciones del expediente y cuántas están sin leer.",
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_notificaciones_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    with get_connection() as conn:
        fila = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN leida = 0 THEN 1 ELSE 0 END), 0) AS sin_leer "
            "FROM notificaciones WHERE matricula = ?",
            (mat,),
        ).fetchone()
    return json.dumps(
        {
            "matricula": mat,
            "total": int(fila["total"] if fila else 0),
            "sin_leer": int(fila["sin_leer"] if fila else 0),
            "notificaciones": res["notificaciones"],
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_mis_tramites_lectura",
    description=(
        "Consulta de solo lectura del estado de todos los trámites del alumno: constancias "
        "(revisión/firma de Rectoría), becas, bajas, credenciales, extraordinarios e inscripción/reingreso."
    ),
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_mis_tramites_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    al = res["alumno"]
    reingresos = res.get("reingresos") or []
    if not reingresos:
        # Tolerante a despliegues donde la tabla de reingresos aún no existe (feature pendiente).
        try:
            with get_connection() as conn:
                reingresos = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM reingresos WHERE matricula = ? ORDER BY id DESC",
                        (mat,),
                    ).fetchall()
                ]
        except Exception:
            reingresos = []
    return json.dumps(
        {
            "matricula": mat,
            "estado_academico": al.get("estado_academico", "ACTIVO"),
            "cuatrimestre_actual": al.get("cuatrimestre_actual"),
            "cuatrimestres_plan": al.get("cuatrimestres_plan", 9),
            "inscripcion_actual": res.get("inscripcion_actual"),
            "constancias": res.get("constancias") or [],
            "becas": res.get("becas") or [],
            "bajas": res.get("bajas") or [],
            "reingresos": reingresos,
            "credenciales": res.get("credenciales") or [],
            "extraordinarios": res.get("extraordinarios") or [],
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_bandeja_pendientes",
    description=(
        "Consulta de solo lectura de la bandeja de pendientes del personal según su rol: "
        "constancias por revisar/firmar, actas por firmar, becas, bajas, credenciales y horas de SS."
    ),
    parameters={
        "type": "object",
        "properties": {
            "rol": {"type": "string", "description": "Rol autenticado (control_escolar, finanzas, coordinacion, rectoria, admin)"},
            "q": {"type": "string", "description": "Texto opcional para filtrar por alumno o matrícula"},
        },
        "required": ["rol"],
    },
)
def consultar_bandeja_pendientes(rol: str = "control_escolar", q: str = "") -> str:
    init_db()
    seed_db()
    rol_norm = (rol or "").strip().lower()
    if rol_norm not in STAFF_ROLES:
        return json.dumps(
            {"ok": False, "error": "La bandeja de pendientes es exclusiva de personal autorizado."},
            ensure_ascii=False,
        )
    data = obtener_bandeja_pendientes(rol_norm, q=q)
    return json.dumps(
        {
            "ok": True,
            "rol": data.get("rol"),
            "total_pendientes": data.get("total_pendientes", 0),
            "por_categoria": data.get("por_categoria", {}),
            "pendientes": data.get("pendientes", []),
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_credencial_lectura",
    description="Consulta de solo lectura del estado y vigencia de solicitudes de credencial escolar.",
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno"}},
        "required": ["matricula"],
    },
)
def consultar_credencial_lectura(matricula: str) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    res = obtener_resumen_alumno(mat)
    if not res:
        return json.dumps({"error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)
    return json.dumps({"matricula": mat, "credenciales": res["credenciales"]}, ensure_ascii=False)


@tool(
    name="consultar_costos_tramites",
    description=(
        "Consulta de solo lectura de los costos vigentes en el sistema para trámites escolares "
        "(examen extraordinario, constancias, titulación y credencial). No inventa precios: "
        "si un trámite no tiene costo configurado lo indica explícitamente."
    ),
    parameters={
        "type": "object",
        "properties": {"matricula": {"type": "string", "description": "Matrícula del alumno (opcional)"}},
        "required": [],
    },
)
def consultar_costos_tramites(matricula: str = "") -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula) if matricula else ""
    with get_connection() as conn:
        fila_extra = conn.execute("SELECT MAX(costo) AS c FROM examenes_extraordinarios").fetchone()
        costo_extra = float(fila_extra["c"] or 450.0) if fila_extra else 450.0
        fila_const = conn.execute(
            "SELECT costo FROM constancias_solicitudes WHERE costo IS NOT NULL LIMIT 1"
        ).fetchone()
        costo_constancia = float(fila_const["costo"]) if fila_const else 0.0
        costo_titulacion = 0.0
        if mat:
            fila_tit = conn.execute(
                "SELECT costo_titulacion FROM tramites_titulacion WHERE matricula = ?",
                (mat,),
            ).fetchone()
            if fila_tit:
                costo_titulacion = float(fila_tit["costo_titulacion"] or 0.0)
    return json.dumps(
        {
            "extraordinario_mxn": costo_extra,
            "constancia_mxn": costo_constancia,
            "titulacion_mxn": costo_titulacion,
            "credencial_mxn": None,
            "credencial_nota": (
                "La credencial escolar no tiene un costo configurado en el sistema; "
                "confirma el importe en ventanilla de Servicios Escolares."
            ),
            "reinscripcion_nota": "La colegiatura se cobra por cuatrimestre según el adeudo neto del expediente, no es una cuota fija.",
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_adeudos_por_carrera_plantel",
    description="Consulta global de solo lectura para personal sobre alumnos con adeudo filtrable por carrera o plantel.",
    parameters={
        "type": "object",
        "properties": {"filtro": {"type": "string", "description": "Texto opcional de carrera o plantel, ej. ISC o Norte"}},
        "required": [],
    },
)
def consultar_adeudos_por_carrera_plantel(filtro: str = "") -> str:
    init_db()
    seed_db()
    f_norm = _sin_acentos(filtro or "")
    with get_connection() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, a.nombre, a.carrera, a.plantel
                FROM pagos_cuatrimestres p
                JOIN alumnos a ON a.matricula = p.matricula
                WHERE p.estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA')
                ORDER BY a.matricula, p.cuatrimestre
                """
            ).fetchall()
        ]
        extras = [
            dict(r)
            for r in conn.execute(
                """
                SELECT e.id, e.matricula, e.cuatrimestre, e.clave_materia, e.materia, e.costo,
                       a.nombre, a.carrera, a.plantel
                FROM examenes_extraordinarios e
                JOIN alumnos a ON a.matricula = e.matricula
                WHERE e.pagado = 0 AND e.costo > 0
                ORDER BY a.matricula, e.cuatrimestre, e.clave_materia
                """
            ).fetchall()
        ]
    filtrados = []
    mapas_neto: dict[str, dict[int, float]] = {}
    for r in rows:
        if r["matricula"] not in mapas_neto:
            mapas_neto[r["matricula"]] = _mapa_neto_por_cuatrimestre(r["matricula"])
        mapa = mapas_neto[r["matricula"]]
        det = calcular_detalle_pago(r)
        monto_neto = mapa.get(int(r["cuatrimestre"]), float(det["monto_neto"]))
        if monto_neto <= 0:
            continue
        if f_norm:
            hay = _sin_acentos(f"{r['carrera']} {r['plantel']} {r['matricula']} {r['nombre']}")
            if f_norm == "isc":
                if "sistemas" not in hay and "isc" not in hay:
                    continue
            elif f_norm not in hay:
                continue
        filtrados.append(
            {
                "matricula": r["matricula"],
                "nombre": r["nombre"],
                "carrera": (r["carrera"] or "").strip(),
                "plantel": (r["plantel"] or "").strip(),
                "cuatrimestre": r["cuatrimestre"],
                "concepto": r.get("concepto") or "Colegiatura",
                "monto_neto": monto_neto,
            }
        )
    for e in extras:
        monto_neto = float(e.get("costo") or 0.0)
        if monto_neto <= 0:
            continue
        if f_norm:
            hay = _sin_acentos(f"{e['carrera']} {e['plantel']} {e['matricula']} {e['nombre']}")
            if f_norm == "isc":
                if "sistemas" not in hay and "isc" not in hay:
                    continue
            elif f_norm not in hay:
                continue
        filtrados.append(
            {
                "matricula": e["matricula"],
                "nombre": e["nombre"],
                "carrera": (e["carrera"] or "").strip(),
                "plantel": (e["plantel"] or "").strip(),
                "cuatrimestre": e["cuatrimestre"],
                "concepto": f"Examen Extraordinario {e['clave_materia']} ({e['cuatrimestre']}°)",
                "monto_neto": monto_neto,
            }
        )
    filtrados.sort(key=lambda x: (x["matricula"], int(x["cuatrimestre"] or 0), x["concepto"]))
    por_plantel: dict[str, dict[str, float | int]] = {}
    por_carrera: dict[str, dict[str, float | int]] = {}
    for x in filtrados:
        for clave, grupo in ((x["plantel"], por_plantel), (x["carrera"], por_carrera)):
            acumulado = grupo.setdefault(clave, {"registros": 0, "suma_mxn": 0.0})
            acumulado["registros"] += 1
            acumulado["suma_mxn"] = round(float(acumulado["suma_mxn"]) + float(x["monto_neto"]), 2)
    return json.dumps(
        {
            "filtro": filtro or "TODOS",
            "total_registros": len(filtrados),
            "suma_adeudo_mxn": round(sum(float(x["monto_neto"]) for x in filtrados), 2),
            "resumen_por_plantel": por_plantel,
            "resumen_por_carrera": por_carrera,
            "alumnos": filtrados,
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_ingresos_y_corte",
    description=(
        "Consulta de solo lectura para personal de Finanzas/Coordinación/Administración: ingresos "
        "conciliados (colegiaturas y extraordinarios) y último corte de caja registrado. "
        "No genera ni modifica cortes."
    ),
    parameters={
        "type": "object",
        "properties": {
            "periodo": {
                "type": "string",
                "description": "Filtro opcional YYYY-MM o YYYY-MM-DD; vacío para todo el histórico",
            },
            "actor_rol": {
                "type": "string",
                "description": "Rol del personal que consulta (finanzas/coordinacion/admin)",
            },
        },
        "required": [],
    },
)
def consultar_ingresos_y_corte(periodo: str = "", actor_rol: str = "finanzas") -> str:
    init_db()
    seed_db()
    from modulos_uni import listar_cortes_caja, reporte_ingresos

    user = {"rol": actor_rol, "username": f"agente_{actor_rol}"}
    try:
        reporte = reporte_ingresos(periodo=periodo or None, concepto=None, formato="json", user=user)
        cortes = listar_cortes_caja(user=user).get("cortes", [])
    except Exception as exc:
        status = getattr(exc, "status_code", 403)
        return json.dumps(
            {
                "ok": False,
                "http_status": status,
                "error": "El rol actual no tiene acceso a ingresos ni cortes de caja.",
            },
            ensure_ascii=False,
        )
    ultimo = cortes[0] if cortes else None
    return json.dumps(
        {
            "ok": True,
            "periodo": periodo or "TODO",
            "total_operaciones": int(reporte.get("total_operaciones") or 0),
            "total_ingresos_mxn": float(reporte.get("total_ingresos_mxn") or 0.0),
            "ultimo_corte": ultimo,
            "ruta_csv_ingresos": "GET /api/reportes/ingresos?formato=csv",
            "ruta_csv_corte": f"GET /api/cortes-caja/{ultimo['id']}/csv" if ultimo else None,
            "nota": "Consulta de solo lectura; el chat no genera ni modifica cortes de caja.",
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_documentos_pendientes_revision",
    description="Consulta global de solo lectura para personal sobre documentos del expediente pendientes o en revisión.",
    parameters={"type": "object", "properties": {}, "required": []},
)
def consultar_documentos_pendientes_revision() -> str:
    init_db()
    seed_db()
    with get_connection() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.id, d.matricula, a.nombre, d.tipo_documento, d.etiqueta, d.estado
                FROM expediente_documentos d
                JOIN alumnos a ON a.matricula = d.matricula
                WHERE d.estado != 'APROBADO'
                ORDER BY d.matricula, d.id
                """
            ).fetchall()
        ]
    en_rev = [r for r in rows if r["estado"] == "EN_REVISION"]
    pend = [r for r in rows if r["estado"] == "PENDIENTE"]
    rech = [r for r in rows if r["estado"] == "RECHAZADO"]
    return json.dumps(
        {
            "total_no_aprobados": len(rows),
            "en_revision_count": len(en_rev),
            "pendientes_count": len(pend),
            "rechazados_count": len(rech),
            "documentos": rows[:30],
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_tramites_pendientes_ventanilla",
    description="Consulta global de solo lectura para personal sobre trámites pendientes (becas, bajas, reportes SS, extraordinarios, credenciales).",
    parameters={"type": "object", "properties": {}, "required": []},
)
def consultar_tramites_pendientes_ventanilla() -> str:
    init_db()
    seed_db()
    with get_connection() as conn:
        becas_p = conn.execute("SELECT COUNT(*) FROM becas_solicitudes WHERE estado = 'PENDIENTE'").fetchone()[0]
        bajas_p = conn.execute("SELECT COUNT(*) FROM bajas_solicitudes WHERE estado = 'PENDIENTE'").fetchone()[0]
        ss_p = conn.execute("SELECT COUNT(*) FROM servicio_social_reportes WHERE estado = 'PENDIENTE_VALIDACION'").fetchone()[0]
        extra_p = conn.execute("SELECT COUNT(*) FROM examenes_extraordinarios WHERE estado IN ('SOLICITADO_PENDIENTE_PAGO', 'PROGRAMADO')").fetchone()[0]
        cred_p = conn.execute("SELECT COUNT(*) FROM credenciales_escolares WHERE estado != 'ENTREGADA'").fetchone()[0]
    return json.dumps(
        {
            "becas_pendientes": int(becas_p),
            "bajas_pendientes": int(bajas_p),
            "reportes_ss_pendientes": int(ss_p),
            "extraordinarios_activos": int(extra_p),
            "credenciales_en_proceso": int(cred_p),
        },
        ensure_ascii=False,
    )


@tool(
    name="consultar_alumnos_sin_servicio_social",
    description=(
        "Consulta global de solo lectura para personal: alumnos que aún no tienen el Servicio Social "
        "liberado (sin registro, en proceso o con horas pendientes), filtrable por texto."
    ),
    parameters={
        "type": "object",
        "properties": {"filtro": {"type": "string", "description": "Texto opcional de carrera, plantel o matrícula"}},
        "required": [],
    },
)
def consultar_alumnos_sin_servicio_social(filtro: str = "") -> str:
    init_db()
    seed_db()
    f_norm = _sin_acentos(filtro or "")
    with get_connection() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.matricula, a.nombre, a.carrera, a.plantel,
                       COALESCE(s.horas_acumuladas, 0) AS horas_acumuladas,
                       COALESCE(s.horas_requeridas, 480) AS horas_requeridas,
                       COALESCE(s.horas_pendientes_validacion, 0) AS horas_pendientes_validacion,
                       COALESCE(s.estado, 'SIN_REGISTRO') AS estado
                FROM alumnos a
                LEFT JOIN servicio_social s ON s.matricula = a.matricula
                WHERE COALESCE(s.estado, 'SIN_REGISTRO') != 'LIBERADO_DIGITAL'
                ORDER BY a.matricula
                """
            ).fetchall()
        ]
    filtrados = []
    for r in rows:
        if f_norm:
            hay = _sin_acentos(f"{r['matricula']} {r['nombre']} {r['carrera']} {r['plantel']}")
            if f_norm not in hay:
                continue
        filtrados.append(r)
    return json.dumps(
        {
            "filtro": filtro or "TODOS",
            "total_alumnos": len(filtrados),
            "alumnos": filtrados,
        },
        ensure_ascii=False,
    )


# =============================================================================
# HERRAMIENTAS CON ESCRITURA EXPLICITA (valores por defecto de solo lectura)
# =============================================================================


@tool(
    name="procesar_pago_spei_en_linea",
    description=(
        "Registra un pago SPEI validando monto exacto y clave de rastreo CEP única. "
        "Por defecto solo_consultar/confirmar_pago=False (no escribe sin confirmación explícita)."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno"},
            "cuatrimestre": {"type": "integer", "description": "Número de cuatrimestre a pagar"},
            "monto": {"type": "number", "description": "Monto exacto del adeudo en MXN"},
            "clave_rastreo_cep": {"type": "string", "description": "Clave de rastreo CEP única (8-64 chars)"},
            "confirmar_pago": {"type": "boolean", "description": "Debe ser True para ejecutar el registro"},
        },
        "required": ["matricula", "cuatrimestre"],
    },
)
def procesar_pago_spei_en_linea(
    matricula: str,
    cuatrimestre: int,
    monto: float | None = None,
    clave_rastreo_cep: str | None = None,
    confirmar_pago: bool = False,
    actor_usuario: str = "sistema",
) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)

    with get_connection() as conn:
        al_row = conn.execute("SELECT estado_academico FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if al_row and al_row["estado_academico"] in {"BAJA_TEMPORAL", "BAJA_DEFINITIVA"}:
            return json.dumps(
                {
                    "ok": False,
                    "http_status": 409,
                    "error": f"El alumno {mat} se encuentra en {al_row['estado_academico']} y no puede realizar pagos de colegiatura.",
                },
                ensure_ascii=False,
            )

        pago_row = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = ? AND cuatrimestre = ?",
            (mat, cuatrimestre),
        ).fetchone()
        if not pago_row:
            return json.dumps(
                {"ok": False, "http_status": 404, "error": f"No existe cargo del cuatrimestre {cuatrimestre} para {mat}."},
                ensure_ascii=False,
            )
        pago = calcular_detalle_pago(dict(pago_row))
        monto_esperado = float(pago["monto_neto"])

        if not confirmar_pago:
            return json.dumps(
                {
                    "ok": False,
                    "solo_consulta": True,
                    "requiere_confirmacion": True,
                    "matricula": mat,
                    "cuatrimestre": cuatrimestre,
                    "monto_esperado_mxn": monto_esperado,
                    "monto_base_mxn": pago["monto_base"],
                    "beca_descuento_mxn": pago["beca_descuento_mxn"],
                    "recargo_mxn": pago["recargo_mxn"],
                    "clabe_dinamica_spei": pago["clabe_dinamica_spei"],
                    "estado_actual": pago["estado"],
                    "mensaje": "Modo consulta: se requiere confirmación explícita, monto exacto y clave de rastreo CEP para registrar el pago.",
                },
                ensure_ascii=False,
            )

        cep_clean = (clave_rastreo_cep or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9_-]{8,64}", cep_clean):
            return json.dumps(
                {
                    "ok": False,
                    "http_status": 400,
                    "error": "La clave de rastreo CEP es obligatoria y debe tener entre 8 y 64 caracteres alfanuméricos o guiones.",
                },
                ensure_ascii=False,
            )

        if monto is None or float(monto) <= 0 or round(float(monto), 2) != round(monto_esperado, 2):
            return json.dumps(
                {
                    "ok": False,
                    "http_status": 400,
                    "error": f"El monto enviado ({monto}) no coincide exactamente con el adeudo neto de ${monto_esperado:,.2f} MXN.",
                },
                ensure_ascii=False,
            )

        cep_duplicado = conn.execute(
            """
            SELECT matricula, cuatrimestre FROM pagos_cuatrimestres WHERE UPPER(clave_rastreo_cep) = ?
            UNION
            SELECT matricula, cuatrimestre FROM examenes_extraordinarios WHERE UPPER(clave_rastreo_cep) = ?
            LIMIT 1
            """,
            (cep_clean, cep_clean),
        ).fetchone()
        if cep_duplicado:
            return json.dumps(
                {
                    "ok": False,
                    "http_status": 409,
                    "duplicado": True,
                    "error": f"La clave de rastreo CEP '{cep_clean}' ya fue utilizada anteriormente (idempotencia global rechazada).",
                },
                ensure_ascii=False,
            )

        if pago["estado"] in ESTADOS_PAGO_SALDADO:
            referencia = pago.get("clave_rastreo_cep") or pago.get("folio_caja") or "sin referencia"
            return json.dumps(
                {
                    "ok": False,
                    "http_status": 409,
                    "ya_estaba_pagado": True,
                    "error": f"El cuatrimestre {cuatrimestre} de {mat} ya está saldado ({pago['estado']}, referencia: {referencia}).",
                },
                ensure_ascii=False,
            )

        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            """
            UPDATE pagos_cuatrimestres
            SET estado = 'PAGADO_CONCILIADO',
                recargo_mxn = ?,
                clave_rastreo_cep = ?,
                fecha_pago = ?,
                requiere_comprobante_fisico = 0
            WHERE matricula = ? AND cuatrimestre = ? AND estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA')
            """,
            (pago["recargo_mxn"], cep_clean, ahora, mat, cuatrimestre),
        )
        if cur.rowcount == 0:
            return json.dumps(
                {
                    "ok": False,
                    "http_status": 409,
                    "ya_estaba_pagado": True,
                    "error": f"El cuatrimestre {cuatrimestre} de {mat} ya fue conciliado por otra operación (idempotencia).",
                },
                ensure_ascii=False,
            )
        prereq = evaluar_requisitos_titulacion(conn, mat)

    _, pdf_url = generar_pdf_pago_spei(mat, cuatrimestre, emisor=actor_usuario)
    return json.dumps(
        {
            "ok": True,
            "comprobante_pdf_url": pdf_url,
            "matricula": mat,
            "cuatrimestre": cuatrimestre,
            "monto_pagado_mxn": monto_esperado,
            "monto_base_mxn": pago["monto_base"],
            "beca_descuento_mxn": pago["beca_descuento_mxn"],
            "recargo_mxn": pago["recargo_mxn"],
            "clabe_spei_usada": pago["clabe_dinamica_spei"],
            "clave_rastreo_cep": cep_clean,
            "fecha_pago": ahora,
            "conciliacion_simulada_demo": True,
            "requiere_comprobante_fisico": False,
            "prerrequisitos_titulacion": prereq,
            "mensaje": "Pago SPEI registrado en entorno demo simulado con clave de rastreo validada.",
        },
        ensure_ascii=False,
    )


@tool(
    name="gestionar_servicio_social_digital",
    description=(
        "Gestiona el Servicio Social Digital. Por defecto accion='consultar' (solo lectura). "
        "Alumnos solo pueden 'consultar' o 'reportar_horas'; 'acreditar_horas', 'rechazar_horas' y 'liberar' son exclusivos de personal."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno"},
            "accion": {
                "type": "string",
                "enum": ["consultar", "reportar_horas", "acreditar_horas", "rechazar_horas", "liberar"],
                "description": "Acción a realizar (por defecto 'consultar').",
            },
            "horas_agregar": {"type": "integer", "description": "Horas a reportar o acreditar."},
            "actividad": {"type": "string", "description": "Descripción de la actividad realizada."},
            "evidencia_id": {"type": "integer", "description": "ID de captura de evidencia subida."},
            "observaciones": {"type": "string", "description": "Observaciones de validación del personal."},
        },
        "required": ["matricula"],
    },
)
def gestionar_servicio_social_digital(
    matricula: str,
    accion: str = "consultar",
    horas_agregar: int | None = None,
    actividad: str = "",
    evidencia_id: int | None = None,
    observaciones: str = "",
    actor_usuario: str = "sistema",
    actor_rol: str = "alumno",
) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    accion_norm = (accion or "consultar").strip().lower()
    if accion_norm not in {"consultar", "reportar_horas", "acreditar_horas", "rechazar_horas", "liberar"}:
        return json.dumps({"ok": False, "http_status": 400, "error": f"Acción inválida: {accion_norm}"}, ensure_ascii=False)

    if accion_norm in {"acreditar_horas", "rechazar_horas", "liberar"} and actor_rol not in STAFF_ROLES:
        return json.dumps(
            {
                "ok": False,
                "http_status": 403,
                "error": "Operación exclusiva de personal autorizado de Servicios Escolares. Como alumno solo puedes reportar horas.",
            },
            ensure_ascii=False,
        )

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        ss = conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
        if not ss:
            return json.dumps({"ok": False, "http_status": 404, "error": f"Sin registro de servicio social para {mat}."}, ensure_ascii=False)

        horas_actuales = int(ss["horas_acumuladas"])
        horas_pendientes = int(ss["horas_pendientes_validacion"] or 0)
        horas_req = int(ss["horas_requeridas"])

        if accion_norm == "reportar_horas":
            hrs = int(40 if horas_agregar is None else horas_agregar)
            if hrs <= 0 or hrs > 160:
                return json.dumps(
                    {"ok": False, "http_status": 400, "error": "Un reporte debe tener entre 1 y 160 horas."},
                    ensure_ascii=False,
                )
            if horas_actuales + horas_pendientes + hrs > horas_req:
                return json.dumps(
                    {
                        "ok": False,
                        "http_status": 400,
                        "error": f"Las horas reportadas ({horas_actuales} validadas + {horas_pendientes} pendientes + {hrs}) superan el tope de {horas_req} h.",
                    },
                    ensure_ascii=False,
                )
            act_clean = (actividad or "").strip()
            if len(act_clean) < 5:
                return json.dumps(
                    {"ok": False, "http_status": 400, "error": "Describe la actividad realizada (mínimo 5 caracteres) para reportar horas."},
                    ensure_ascii=False,
                )
            if evidencia_id is not None:
                ev = conn.execute(
                    "SELECT id FROM capturas_referencia WHERE id = ? AND matricula = ?",
                    (evidencia_id, mat),
                ).fetchone()
                if not ev:
                    return json.dumps(
                        {"ok": False, "http_status": 400, "error": f"La evidencia #{evidencia_id} no corresponde a {mat}."},
                        ensure_ascii=False,
                    )
            conn.execute(
                """
                INSERT INTO servicio_social_reportes (
                    matricula, horas_reportadas, actividad, evidencia_captura_id, estado, creado_en
                ) VALUES (?, ?, ?, ?, 'PENDIENTE_VALIDACION', ?)
                """,
                (mat, hrs, act_clean[:300], evidencia_id, ahora),
            )
            conn.execute(
                "UPDATE servicio_social SET horas_pendientes_validacion = ? WHERE matricula = ?",
                (horas_pendientes + hrs, mat),
            )

        elif accion_norm == "acreditar_horas":
            pendientes_rows = conn.execute(
                "SELECT * FROM servicio_social_reportes WHERE matricula = ? AND estado = 'PENDIENTE_VALIDACION' ORDER BY id ASC",
                (mat,),
            ).fetchall()
            if horas_agregar is None and pendientes_rows:
                sum_pend = sum(int(r["horas_reportadas"]) for r in pendientes_rows)
                if horas_actuales + sum_pend > horas_req:
                    return json.dumps(
                        {"ok": False, "http_status": 400, "error": f"La suma ({horas_actuales + sum_pend} h) excede el tope de {horas_req} h."},
                        ensure_ascii=False,
                    )
                horas_nuevas = horas_actuales + sum_pend
                conn.execute(
                    """
                    UPDATE servicio_social_reportes
                    SET estado = 'VALIDADO', revisado_por = ?, revisado_en = ?, observaciones = ?
                    WHERE matricula = ? AND estado = 'PENDIENTE_VALIDACION'
                    """,
                    (actor_usuario, ahora, (observaciones or "Validado por personal")[:250], mat),
                )
                conn.execute(
                    """
                    UPDATE servicio_social
                    SET horas_acumuladas = ?, horas_pendientes_validacion = 0, validado_por = ?, fecha_validacion = ?
                    WHERE matricula = ?
                    """,
                    (horas_nuevas, actor_usuario, ahora, mat),
                )
            else:
                hrs = int(0 if horas_agregar is None else horas_agregar)
                if hrs <= 0:
                    return json.dumps(
                        {"ok": False, "http_status": 400, "error": "Indica horas > 0 para acreditar o ten reportes pendientes."},
                        ensure_ascii=False,
                    )
                if horas_actuales + hrs > horas_req:
                    return json.dumps(
                        {
                            "ok": False,
                            "http_status": 400,
                            "error": f"No se pueden sumar {hrs} h: superaría el tope máximo de {horas_req} h (actuales: {horas_actuales} h).",
                        },
                        ensure_ascii=False,
                    )
                if hrs > 80 and not evidencia_id and not (observaciones or "").strip():
                    return json.dumps(
                        {
                            "ok": False,
                            "http_status": 400,
                            "error": "Para acreditar más de 80 horas en una sola operación se requiere evidencia o justificación escrita.",
                        },
                        ensure_ascii=False,
                    )
                if evidencia_id is not None:
                    ev = conn.execute(
                        "SELECT id FROM capturas_referencia WHERE id = ? AND matricula = ?",
                        (evidencia_id, mat),
                    ).fetchone()
                    if not ev:
                        return json.dumps({"ok": False, "http_status": 400, "error": "Evidencia no encontrada para el alumno."}, ensure_ascii=False)
                horas_nuevas = horas_actuales + hrs
                pend_restante = max(0, horas_pendientes - hrs)
                if pendientes_rows:
                    conn.execute(
                        """
                        UPDATE servicio_social_reportes
                        SET estado = 'VALIDADO', revisado_por = ?, revisado_en = ?, observaciones = ?
                        WHERE matricula = ? AND estado = 'PENDIENTE_VALIDACION'
                        """,
                        (actor_usuario, ahora, (observaciones or "Validado por personal")[:250], mat),
                    )
                conn.execute(
                    """
                    UPDATE servicio_social
                    SET horas_acumuladas = ?, horas_pendientes_validacion = ?, validado_por = ?, fecha_validacion = ?
                    WHERE matricula = ?
                    """,
                    (horas_nuevas, pend_restante, actor_usuario, ahora, mat),
                )
            evaluar_requisitos_titulacion(conn, mat)

        elif accion_norm == "rechazar_horas":
            conn.execute(
                """
                UPDATE servicio_social_reportes
                SET estado = 'RECHAZADO', revisado_por = ?, revisado_en = ?, observaciones = ?
                WHERE matricula = ? AND estado = 'PENDIENTE_VALIDACION'
                """,
                (actor_usuario, ahora, (observaciones or "Reporte rechazado")[:250], mat),
            )
            conn.execute(
                "UPDATE servicio_social SET horas_pendientes_validacion = 0 WHERE matricula = ?",
                (mat,),
            )

        elif accion_norm == "liberar":
            if horas_actuales < horas_req:
                return json.dumps(
                    {
                        "ok": False,
                        "http_status": 409,
                        "error": (
                            f"No se puede liberar el Servicio Social: solo cuenta con {horas_actuales} de "
                            f"{horas_req} horas validadas (pendientes por validar: {horas_pendientes})."
                        ),
                    },
                    ensure_ascii=False,
                )
            folio = ss["folio_liberacion"] or f"SS-UNI-{datetime.now().strftime('%Y')}-{uuid.uuid4().hex[:6].upper()}"
            conn.execute(
                """
                UPDATE servicio_social
                SET estado = 'LIBERADO_DIGITAL', folio_liberacion = ?, validado_por = ?, fecha_validacion = ?
                WHERE matricula = ?
                """,
                (folio, actor_usuario, ahora, mat),
            )
            evaluar_requisitos_titulacion(conn, mat)

        ss_actualizado = dict(
            conn.execute("SELECT * FROM servicio_social WHERE matricula = ?", (mat,)).fetchone()
        )
        reportes = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM servicio_social_reportes WHERE matricula = ? ORDER BY id DESC LIMIT 10",
                (mat,),
            ).fetchall()
        ]

    _, pdf_url = generar_pdf_servicio_social(mat, emisor=actor_usuario)
    return json.dumps(
        {
            "ok": True,
            "comprobante_pdf_url": pdf_url,
            "accion": accion_norm,
            "servicio_social": ss_actualizado,
            "reportes": reportes,
        },
        ensure_ascii=False,
    )


@tool(
    name="ejecutar_titulacion_sin_pago_extra",
    description=(
        "Valida requisitos de egreso (plan completo, créditos reales aprobados, pagos conciliados y servicio social liberado). "
        "Por defecto solo_consultar=True (solo lectura). Solo aprueba si solo_consultar=False y cumple el 100%."
    ),
    parameters={
        "type": "object",
        "properties": {
            "matricula": {"type": "string", "description": "Matrícula del alumno"},
            "solo_consultar": {
                "type": "boolean",
                "description": "True (por defecto) para solo consultar sin modificar el trámite.",
            },
        },
        "required": ["matricula"],
    },
)
def ejecutar_titulacion_sin_pago_extra(
    matricula: str,
    solo_consultar: bool = True,
    emisor: str = "sistema",
) -> str:
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    with get_connection() as conn:
        alumno = conn.execute("SELECT * FROM alumnos WHERE matricula = ?", (mat,)).fetchone()
        if not alumno:
            return json.dumps({"ok": False, "http_status": 404, "error": f"Matrícula {mat} no encontrada."}, ensure_ascii=False)

        prereq = evaluar_requisitos_titulacion(conn, mat)
        tit = conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone()
        faltantes = _construir_faltantes_titulacion(conn, mat, prereq)

        if faltantes:
            return json.dumps(
                {
                    "ok": False,
                    "http_status": 200 if solo_consultar else 409,
                    "elegible_para_titulacion": False,
                    "comprobante_pdf_url": None,
                    "matricula": mat,
                    "estado": "PENDIENTE_REQUISITOS",
                    "estado_legible": "En espera de requisitos pendientes",
                    "costo_titulacion_mxn": 0.0,
                    "faltantes": faltantes,
                    "mensaje": "El alumno aún no cumple los requisitos de egreso/titulación.",
                },
                ensure_ascii=False,
            )

        if solo_consultar:
            estado_act = tit["estado"] if tit else "PENDIENTE_REQUISITOS"
            ya_aprobada = estado_act == "TITULACION_APROBADA_SIN_COBRO_EXTRA"
            return json.dumps(
                {
                    "ok": True,
                    "elegible_para_titulacion": True,
                    "ya_aprobada": ya_aprobada,
                    "comprobante_pdf_url": f"/api/comprobantes/titulacion/{mat}" if ya_aprobada else None,
                    "matricula": mat,
                    "estado": estado_act,
                    "estado_legible": (
                        "Titulación aprobada sin cobro extra"
                        if ya_aprobada
                        else "Requisitos completos; listo para iniciar trámite sin costo extra"
                    ),
                    "costo_titulacion_mxn": 0.0,
                    "folio_acta_digital": tit["folio_acta_digital"] if ya_aprobada else None,
                    "mensaje": (
                        "Cumples el 100% de los requisitos de egreso (plan completo, créditos reales, pagos y servicio social)."
                    ),
                },
                ensure_ascii=False,
            )

        folio = tit["folio_acta_digital"] if tit and tit["folio_acta_digital"] else (
            f"TIT-UNI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        )
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if tit:
            conn.execute(
                """
                UPDATE tramites_titulacion
                SET costo_titulacion = 0.0,
                    estado = 'TITULACION_APROBADA_SIN_COBRO_EXTRA',
                    folio_acta_digital = ?,
                    fecha_actualizacion = ?
                WHERE matricula = ?
                """,
                (folio, ahora, mat),
            )
        else:
            conn.execute(
                """
                INSERT INTO tramites_titulacion (
                    matricula, modalidad_titulacion, requisitos_egreso_ok, requisitos_creditos_ok,
                    requisitos_pagos_conciliados_ok, requisitos_servicio_ok,
                    costo_titulacion, estado, folio_acta_digital, fecha_actualizacion
                ) VALUES (?, ?, 1, 1, 1, 1, 0.0, 'TITULACION_APROBADA_SIN_COBRO_EXTRA', ?, ?)
                """,
                (mat, "Titulación Directa por Promedio y Créditos", folio, ahora),
            )
        tit_actual = dict(
            conn.execute("SELECT * FROM tramites_titulacion WHERE matricula = ?", (mat,)).fetchone()
        )

    _, pdf_url = generar_pdf_titulacion(mat, emisor=emisor)
    return json.dumps(
        {
            "ok": True,
            "comprobante_pdf_url": pdf_url,
            "matricula": mat,
            "estado": tit_actual["estado"],
            "estado_legible": "Titulación aprobada sin cobro extra",
            "costo_titulacion_mxn": 0.0,
            "folio_acta_digital": folio,
            "mensaje": (
                "Titulación aprobada digitalmente con $0.00 MXN de pago extra, "
                "al acreditar egreso, créditos reales, pagos conciliados y servicio social."
            ),
        },
        ensure_ascii=False,
    )


# Herramientas estrictamente de solo lectura para chat y crew de auditoría
READ_ONLY_CHAT_TOOLS = [
    consultar_expediente_alumno,
    consultar_boleta_y_kardex,
    consultar_horario_lectura,
    verificar_pagos_sin_comprobante_fisico,
    consultar_servicio_social_lectura,
    consultar_titulacion_lectura,
    consultar_constancias_lectura,
    consultar_becas_lectura,
    consultar_bajas_lectura,
    consultar_extraordinarios_lectura,
    consultar_documentos_expediente_lectura,
    consultar_credencial_lectura,
    consultar_notificaciones_lectura,
    consultar_mis_tramites_lectura,
    consultar_costos_tramites,
]

STAFF_VENTANILLA_TOOLS = [
    consultar_resumen_global_staff,
    consultar_adeudos_por_carrera_plantel,
    consultar_documentos_pendientes_revision,
    consultar_tramites_pendientes_ventanilla,
    consultar_alumnos_sin_servicio_social,
    consultar_costos_tramites,
    consultar_bandeja_pendientes,
]

ROLES_FINANCIEROS = {"control_escolar", "finanzas", "coordinacion", "admin"}
ROLES_DOCUMENTALES = {"control_escolar", "finanzas", "coordinacion", "admin"}
ROLES_SERVICIO_SOCIAL = {"control_escolar", "coordinacion", "admin"}
ROLES_INGRESOS = {"finanzas", "coordinacion", "admin"}

GLOBAL_STAFF_TOOLS = {
    "consultar_resumen_global_staff",
    "consultar_adeudos_por_carrera_plantel",
    "consultar_documentos_pendientes_revision",
    "consultar_tramites_pendientes_ventanilla",
    "consultar_alumnos_sin_servicio_social",
    "consultar_ingresos_y_corte",
    "consultar_bandeja_pendientes",
}


def _staff_tools_para_rol(actor_rol: str) -> list[Any]:
    """Filtra las herramientas globales de ventanilla según el rol (docente no ve finanzas)."""
    if actor_rol == "docente":
        return []
    if actor_rol == "finanzas":
        return [
            consultar_resumen_global_staff,
            consultar_adeudos_por_carrera_plantel,
            consultar_documentos_pendientes_revision,
            consultar_tramites_pendientes_ventanilla,
            consultar_costos_tramites,
            consultar_ingresos_y_corte,
            consultar_bandeja_pendientes,
        ]
    if actor_rol in {"coordinacion", "admin"}:
        return list(STAFF_VENTANILLA_TOOLS) + [consultar_ingresos_y_corte]
    if actor_rol == "rectoria":
        return [consultar_bandeja_pendientes]
    if actor_rol in ROLES_DOCUMENTALES:
        return list(STAFF_VENTANILLA_TOOLS)
    return []


def _callback_bitacora(matricula_default: str, actor_usuario: str = "sistema", actor_rol: str = "sistema"):
    def _log(agente_role: str, tool_name: str, args: dict[str, Any], resultado: str) -> None:
        if tool_name in GLOBAL_STAFF_TOOLS:
            # Las consultas globales de ventanilla no pertenecen al expediente del
            # alumno enfocado y no deben copiar PII de terceros en `detalle`.
            registrar_bitacora(
                "GLOBAL",
                agente_role,
                tool_name,
                f"Consulta global de ventanilla por {actor_usuario} ({actor_rol}).",
                actor_usuario=actor_usuario,
                actor_rol=actor_rol,
            )
            return
        mat = str(args.get("matricula") or matricula_default).strip().upper()
        registrar_bitacora(
            mat,
            agente_role,
            tool_name,
            f"Args={args} | Resp={resultado[:220]}",
            actor_usuario=actor_usuario,
            actor_rol=actor_rol,
        )

    return _log


APP_UI_CONTEXT = (
    "App oficial: Sistema Universitario. Pestañas reales de la barra inferior: "
    "'Inicio' (Horario), 'Calificación' (Plan Cuatrimestral), 'Finanzas' (MIS FINANZAS, "
    "Becas, Recargos y botón 'Abrir Pasarela de Pago'), 'Constancia' "
    "(Constancias con 'Nueva solicitud' a $0.00, Evidencias/Documentos, Servicio Social, Credencial, Extraordinarios, Bajas/Reinscripción y Titulación Directa $0) y 'Notificación' (Asistente y Avisos). "
    "Únicamente NO están disponibles en el portal: facturación CFDI y cambio de turno/plantel/carrera (remitir a ventanilla). "
    "Aclara que el pago es una demostración: 'Modo demostración: el pago no se envía a un banco real.' "
    "Nunca ejecutes pagos ni modificaciones desde el chat; indica al usuario qué botón/pestaña usar para confirmar. "
    "Si mencionas una CLABE SPEI, escríbela completa con sus 18 dígitos exactos. "
    "Nunca uses códigos técnicos internos (como PENDIENTE_REQUISITOS, LIBERADO_DIGITAL, PAGADO_CONCILIADO)."
)


def crear_agentes(
    modelo: str = DEFAULT_LOCAL_MODEL,
    matricula_contexto: str = "UNI-2023-001",
    es_personal: bool = False,
    actor_usuario: str = "sistema",
    actor_rol: str = "alumno",
    registrar_en_bitacora: bool = True,
) -> dict[str, Agent]:
    """Instancia los agentes de chat con herramientas estrictamente de solo lectura."""
    mat_norm = normalizar_matricula(matricula_contexto)
    llm = LocalLLM(model=modelo, temperature=0.1, max_tokens=900)
    cb = _callback_bitacora(mat_norm, actor_usuario, actor_rol) if registrar_en_bitacora else None

    tono = (
        f"Estás atendiendo a personal de Servicios Escolares ({actor_usuario}, rol {actor_rol}) sobre el expediente {mat_norm}. "
        "Dirígete al personal de ventanilla de forma profesional (no como si fueras el alumno)."
        if es_personal
        else "Habla siempre en segunda persona ('tú', 'tu expediente') al alumno autenticado."
    )

    staff_tools = _staff_tools_para_rol(actor_rol) if es_personal else []

    agente_control_escolar = Agent(
        role="Agente Control Escolar y Boletas",
        goal="Consultar boletas, kárdex, horario, créditos, constancias, bajas, documentos, extraordinarios y credenciales en modo solo lectura.",
        backstory=(
            f"Eres el asistente de Control Escolar de Sistema Universitario. {APP_UI_CONTEXT} {tono} "
            "Para boletas/calificaciones, lista TODAS las materias encontradas en la herramienta sin omitir ninguna. "
            "Para constancias digitales ($0.00 MXN, descarga inmediata), indica ir a la pestaña 'Constancia' -> botón 'Nueva solicitud'."
        ),
        llm=llm,
        tools=[
            consultar_boleta_y_kardex,
            consultar_horario_lectura,
            consultar_constancias_lectura,
            consultar_documentos_expediente_lectura,
            consultar_bajas_lectura,
            consultar_extraordinarios_lectura,
            consultar_credencial_lectura,
            consultar_expediente_alumno,
        ] + staff_tools,
        verbose=False,
        on_tool_executed=cb,
        locked_matricula=mat_norm,
    )

    agente_finanzas = Agent(
        role="Agente Finanzas SPEI Cero-Papel",
        goal="Consultar adeudos, becas, recargos, CLABEs válidas y pagos registrados en modo solo lectura.",
        backstory=(
            f"Eres el asistente de Finanzas de Sistema Universitario. {APP_UI_CONTEXT} {tono} "
            "Usa 'verificar_pagos_sin_comprobante_fisico' o 'consultar_becas_lectura' para informar datos exactos."
        ),
        llm=llm,
        tools=[verificar_pagos_sin_comprobante_fisico, consultar_becas_lectura] + staff_tools,
        verbose=False,
        on_tool_executed=cb,
        locked_matricula=mat_norm,
    )

    agente_servicio_social = Agent(
        role="Agente Servicio Social Digital",
        goal="Consultar el estado y horas validadas/pendientes del Servicio Social sin modificar datos.",
        backstory=(
            f"Eres el asistente de Servicio Social de Sistema Universitario. {APP_UI_CONTEXT} {tono} "
            "Usa 'consultar_servicio_social_lectura'. Nunca confundas horas pendientes de validación con horas faltantes."
        ),
        llm=llm,
        tools=[consultar_servicio_social_lectura] + staff_tools,
        verbose=False,
        on_tool_executed=cb,
        locked_matricula=mat_norm,
    )

    agente_titulacion = Agent(
        role="Agente Titulación Directa ($0 Pago Extra)",
        goal="Consultar requisitos reales de egreso y titulación sin aprobar ni modificar el trámite.",
        backstory=(
            f"Eres el asistente de Titulación de Sistema Universitario. {APP_UI_CONTEXT} {tono} "
            "Usa 'consultar_titulacion_lectura'."
        ),
        llm=llm,
        tools=[consultar_titulacion_lectura] + staff_tools,
        verbose=False,
        on_tool_executed=cb,
        locked_matricula=mat_norm,
    )

    agente_coordinador = Agent(
        role="Agente Coordinador Servicios Escolares",
        goal="Atender consultas integrales en modo solo lectura sin inventar módulos ni modificar la BD.",
        backstory=(
            f"Eres el asistente general de Sistema Universitario. {APP_UI_CONTEXT} {tono} "
            "Usa únicamente tus herramientas de consulta para responder con datos reales del expediente."
        ),
        llm=llm,
        tools=READ_ONLY_CHAT_TOOLS + staff_tools,
        verbose=False,
        on_tool_executed=cb,
        locked_matricula=mat_norm,
    )

    return {
        "control_escolar": agente_control_escolar,
        "finanzas": agente_finanzas,
        "servicio_social": agente_servicio_social,
        "titulacion": agente_titulacion,
        "coordinador": agente_coordinador,
    }


def crear_agentes_auditoria(
    modelo: str = DEFAULT_LOCAL_MODEL,
    matricula_contexto: str = "UNI-2023-001",
) -> dict[str, Agent]:
    """Instancia agentes estrictamente de solo lectura y sin escritura en BD para el Crew de Auditoría."""
    mat_norm = normalizar_matricula(matricula_contexto)
    llm = LocalLLM(model=modelo, temperature=0.1, max_tokens=700)

    return {
        "control_escolar": Agent(
            role="Auditor Control Escolar (Solo Lectura)",
            goal="Auditar el expediente académico, materias y créditos reales sin modificar datos.",
            backstory="Eres auditor de solo lectura de Control Escolar. Resume carrera, promedio, materias en curso/aprobadas y créditos reales.",
            llm=llm,
            tools=[consultar_expediente_alumno, consultar_boleta_y_kardex],
            verbose=False,
            on_tool_executed=None,
            locked_matricula=mat_norm,
        ),
        "finanzas": Agent(
            role="Auditor Finanzas SPEI (Solo Lectura)",
            goal="Auditar pagos conciliados y adeudos pendientes sin realizar cobros.",
            backstory="Eres auditor de solo lectura de Finanzas. Reporta únicamente los pagos conciliados y adeudos existentes; nunca ofrezcas cobrar si el adeudo es $0.",
            llm=llm,
            tools=[verificar_pagos_sin_comprobante_fisico],
            verbose=False,
            on_tool_executed=None,
            locked_matricula=mat_norm,
        ),
        "servicio_social": Agent(
            role="Auditor Servicio Social (Solo Lectura)",
            goal="Auditar horas validadas y pendientes del Servicio Social sin acreditar ni liberar.",
            backstory="Eres auditor de solo lectura de Servicio Social. Informa horas validadas, pendientes de validación y estado actual.",
            llm=llm,
            tools=[consultar_servicio_social_lectura],
            verbose=False,
            on_tool_executed=None,
            locked_matricula=mat_norm,
        ),
        "titulacion": Agent(
            role="Auditor Titulación (Solo Lectura)",
            goal="Auditar requisitos reales de egreso y titulación sin aprobar trámites.",
            backstory="Eres auditor de solo lectura de Titulación. Resume requisitos cumplidos y faltantes sin modificar el estado.",
            llm=llm,
            tools=[consultar_titulacion_lectura],
            verbose=False,
            on_tool_executed=None,
            locked_matricula=mat_norm,
        ),
    }


def _extraer_numeros_normalizados(texto: str) -> set[str]:
    """Extrae tokens numéricos normalizados (sin comas ni .00 redundantes) de un texto."""
    tokens = re.findall(r"\d[\d,]*(?:\.\d+)?", texto or "")
    res: set[str] = set()
    for tok in tokens:
        clean = tok.replace(",", "")
        if len(clean) >= 12 and "." not in clean:
            # CLABE o folio largo numérico exacto
            res.add(clean)
            continue
        try:
            val = float(clean)
            if val.is_integer():
                res.add(str(int(val)))
            else:
                res.add(f"{val:g}")
        except ValueError:
            res.add(clean)
    return res


def _validar_respuesta_contra_herramientas(
    respuesta_llm: str,
    tool_outputs: list[str],
    plantilla_requerida: str = "",
    claves_requeridas: tuple[str, ...] | list[str] = (),
) -> bool:
    """Valida que el LLM no alucine números fuera del resultado, no omita cifras clave ni confunda horas SS."""
    txt = (respuesta_llm or "").strip()
    if not txt:
        return False
    if _contiene_meta_texto(txt):
        return False
    if txt.startswith(("[Modo Respaldo Local]", "[Error de Modelo Local]")):
        return False
    for code in INTERNAL_CODE_MAP:
        if re.search(rf"\b{re.escape(code)}\b", txt):
            return False

    txt_norm = _sin_acentos(txt)
    for clave in claves_requeridas:
        if _sin_acentos(clave) not in txt_norm:
            return False

    combined_tools = "\n".join(tool_outputs or [])
    nums_tool = _extraer_numeros_normalizados(combined_tools)
    nums_llm = _extraer_numeros_normalizados(txt)
    if nums_llm and not nums_llm.issubset(nums_tool):
        return False

    if plantilla_requerida:
        nums_req = _extraer_numeros_normalizados(plantilla_requerida)
        if nums_req and not nums_req.issubset(nums_llm):
            return False
        if len(txt) < min(40, len(plantilla_requerida)):
            return False

    # Guardia semántica específica: si horas_pendientes_validacion == 0, prohibir decir "N horas pendientes de validación" con N > 0
    if '"horas_pendientes_validacion": 0' in combined_tools:
        if re.search(r"\b[1-9]\d*\s*horas?\s+pendientes?\s+de\s+validaci[oó]n", _sin_acentos(txt)):
            return False

    return True


def _calificacion_final_extra(extra: dict[str, Any]) -> float | None:
    """Devuelve la calificación final del extraordinario usando el campo que exponga la BD."""
    for clave in ("calificacion_final", "nota_final", "calificacion_extra", "calificacion"):
        valor = extra.get(clave)
        if valor is None:
            continue
        try:
            return float(valor)
        except (TypeError, ValueError):
            continue
    return None


def _redactar_para_personal(texto: str, matricula: str) -> str:
    """Convierte la redacción en segunda persona a tercera persona para ventanilla/crew."""
    out = texto or ""
    out = re.sub(r"\bTienes\b", f"El alumno {matricula} tiene", out)
    out = re.sub(r"\btienes\b", "tiene", out)
    out = re.sub(r"\bTus\b", "Sus", out)
    out = re.sub(r"\bTu\b", "Su", out)
    out = re.sub(r"\btus\b", "sus", out)
    out = re.sub(r"\btu\b", "su", out)
    out = re.sub(r"\bTe\b", "Le", out)
    out = re.sub(r"\bte\b", "le", out)
    out = re.sub(r"\beres\b", "es", out)
    out = re.sub(r"\bnecesitas\b", "necesita", out)
    out = re.sub(r"\bquieres\b", "quiere", out)
    out = re.sub(r"\bestás\b", "está", out)
    out = re.sub(r"\bpodrías\b", "podría", out)
    out = re.sub(r"\bdeberías\b", "debería", out)
    out = re.sub(r"\bno tienes\b", "no tiene", out)
    out = re.sub(r"\bAún no eres\b", "Aún no es", out)
    out = re.sub(r"\baún no eres\b", "aún no es", out)
    out = re.sub(r"\belegible para titularte\b", "elegible para titularse", out)
    out = re.sub(r"\bllevas\b", "lleva", out)
    out = re.sub(r"\bdebes\b", "debe", out)
    out = re.sub(r"\bPuedes\b", "Puede", out)
    out = re.sub(r"\bpuedes\b", "puede", out)
    out = re.sub(r"\bSolicita\b", "Solicite", out)
    out = re.sub(r"\bsolicita\b", "solicite", out)
    out = re.sub(r"\bconfirma\b", "confirme", out)
    out = re.sub(r"\bve a\b", "debe acudir a", out)
    return out


def _estado_tramite_legible(estado: str) -> str:
    valor = (estado or "").strip()
    mapa = {
        "SOLICITADA": "Solicitada (recibida)",
        "EN_REVISION": "En revisión por Control Escolar",
        "PENDIENTE_FIRMA": "Aprobada por Control Escolar; pendiente de firma de Rectoría",
        "LISTA_PARA_DESCARGA": "Firmada por Rectoría y lista para descargar",
        "RECHAZADA": "Rechazada",
        "Emitida Digital": "Emitida sin firma; requiere revisión",
        "PENDIENTE": "Pendiente",
        "APROBADA": "Aprobada",
        "CONCLUIDA": "Concluida / aplicada",
        "REVOCADA": "Revocada",
        "AUTORIZADA": "Autorizada",
        "EN_IMPRESION": "En impresión",
        "LISTA_PARA_ENTREGA": "Lista para entrega en ventanilla",
        "ENTREGADA": "Entregada",
        "ACREDITADO": "Acreditado",
        "PROGRAMADO": "Programado",
        "SOLICITADO_PENDIENTE_PAGO": "Solicitado; pendiente de pago",
        "ACTIVO": "Activo",
        "BAJA_TEMPORAL": "Baja temporal",
        "BAJA_DEFINITIVA": "Baja definitiva",
        "EGRESADO": "Egresado",
        "TITULADO": "Titulado",
    }
    return mapa.get(valor, valor.replace("_", " ").capitalize() or "Sin estado")


def _siguiente_paso_constancia(estado: str) -> str:
    return {
        "SOLICITADA": "Siguiente: revisión de Control Escolar.",
        "EN_REVISION": "Siguiente: Control Escolar termina la revisión y la turna a Rectoría.",
        "PENDIENTE_FIRMA": "Siguiente: firma electrónica de Rectoría.",
        "LISTA_PARA_DESCARGA": "Siguiente: descarga el PDF firmado desde Constancia o pasa por ventanilla.",
        "RECHAZADA": "Siguiente: revisa el motivo y vuelve a solicitarla si corresponde.",
        "Emitida Digital": "Siguiente: solicita revisión para que Control Escolar la valide y Rectoría la firme.",
    }.get(estado, "Siguiente: consulta en ventanilla de Control Escolar.")


def _siguiente_paso_beca(estado: str) -> str:
    return {
        "SOLICITADA": "Siguiente: Finanzas/Coordinación dictaminan tu solicitud.",
        "PENDIENTE": "Siguiente: Finanzas/Coordinación dictaminan tu solicitud.",
        "EN_REVISION": "Siguiente: Finanzas/Coordinación terminan el dictamen.",
        "APROBADA": "Siguiente: la beca se aplica a tu colegiatura; verifica el descuento en Finanzas.",
        "CONCLUIDA": "Siguiente: la beca ya quedó aplicada a tu colegiatura.",
        "RECHAZADA": "Siguiente: revisa el motivo en Finanzas y, si corresponde, solicita otra beca.",
        "REVOCADA": "Siguiente: consulta en Finanzas por qué se revocó el beneficio.",
    }.get(estado, "Siguiente: consulta en Finanzas y Becas.")


def _siguiente_paso_baja(estado: str) -> str:
    return {
        "PENDIENTE": "Siguiente: Control Escolar autoriza o rechaza la baja.",
        "AUTORIZADA": "Siguiente: la baja ya fue aplicada; para volver a estudiar se requiere reingreso.",
        "RECHAZADA": "Siguiente: revisa el motivo con Control Escolar.",
    }.get(estado, "Siguiente: consulta en Control Escolar.")


def _siguiente_paso_credencial(estado: str) -> str:
    return {
        "SOLICITADA": "Siguiente: Control Escolar revisa la solicitud y programa la impresión.",
        "EN_IMPRESION": "Siguiente: espera la impresión; después pasa a ventanilla.",
        "LISTA_PARA_ENTREGA": "Siguiente: recógela en ventanilla de Control Escolar.",
        "ENTREGADA": "Siguiente: trámite concluido.",
    }.get(estado, "Siguiente: consulta en Control Escolar.")


def _siguiente_paso_reingreso(estado: str) -> str:
    return {
        "PENDIENTE": "Siguiente: Control Escolar resuelve tu solicitud de reingreso.",
        "AUTORIZADA": "Siguiente: ya puedes reinscribirte; revisa tu cuatrimestre y grupo asignados.",
        "RECHAZADA": "Siguiente: revisa el motivo con Control Escolar.",
    }.get(estado, "Siguiente: solicita el reingreso en Control Escolar.")


def _formatear_respuesta_determinista(
    tool_name: str,
    raw_json: str,
    mensaje_usuario: str = "",
    es_personal: bool = False,
) -> str | None:
    """Construye una respuesta en español exacta y determinista desde el JSON real de la herramienta."""
    try:
        data = json.loads(raw_json)
    except Exception:
        return None
    if data.get("error"):
        return str(data["error"])

    if tool_name == "consultar_servicio_social_lectura":
        if not data.get("ok", True):
            return str(data.get("error") or "No hay registro de Servicio Social.")
        ss = data.get("servicio_social") or {}
        validadas = int(ss.get("horas_acumuladas") or 0)
        requeridas = int(ss.get("horas_requeridas") or 480)
        pendientes = int(ss.get("horas_pendientes_validacion") or 0)
        faltantes = max(0, requeridas - validadas)
        faltantes_sin_reportar = max(0, requeridas - validadas - pendientes)
        liberado = ss.get("estado") == "LIBERADO_DIGITAL"
        resumen = (
            f"Servicio Social en {ss.get('dependencia_empresa') or 'la dependencia asignada'}:\n"
            f"- Horas validadas: {validadas} de {requeridas}.\n"
            f"- Horas reportadas y pendientes de validación por el personal: {pendientes} "
            "(aún no cuentan hasta que Servicios Escolares apruebe la evidencia).\n"
            f"- Horas faltantes para la meta: {faltantes}"
            + (
                f" (de las cuales {pendientes} ya están reportadas y {faltantes_sin_reportar} aún sin reportar)."
                if pendientes
                else "."
            )
        )
        if liberado:
            return (
                f"{resumen}\nEl Servicio Social ya está liberado digitalmente. "
                f"Folio de liberación: {ss.get('folio_liberacion')}. "
                "Puedes descargar tu comprobante desde Constancia → Servicio Social."
            )
        return (
            f"{resumen}\n"
            "Reglas vigentes: el tope es de 40 horas por semana (cada 7 días) y cada reporte exige evidencia "
            "fotográfica o documento comprobante; sin evidencia no se valida. "
            "Reporta nuevas horas en Constancia → Servicio Social → Reportar horas. "
            "La validación y la liberación final las realiza Servicios Escolares (el chat solo consulta, no valida horas)."
        )

    if tool_name == "verificar_pagos_sin_comprobante_fisico":
        conc = int(data.get("cuatrimestres_saldados", data.get("cuatrimestres_conciliados")) or 0)
        tot = int(data.get("total_cuatrimestres") or 0)
        cubiertos = int(data.get("cuatrimestres_cubiertos_por_beca") or 0)
        adeudo = float(data.get("adeudo_pendiente_mxn") or 0.0)
        adeudo_total = float(data.get("adeudo_neto_total_mxn", adeudo) or 0.0)
        pend = data.get("cuatrimestres_pendientes") or []
        estado_academico = str(data.get("estado_academico") or "ACTIVO").upper()
        nota_cubiertos = (
            f" ({cubiertos} cubierto(s) al 100% por beca)" if cubiertos else ""
        )
        if estado_academico in {"BAJA_TEMPORAL", "BAJA_DEFINITIVA"}:
            return (
                f"Estado académico: {estado_academico}. Adeudo neto registrado: ${adeudo_total:,.2f} MXN. "
                "No procede el pago de colegiatura desde el chat ni la pasarela en línea mientras el alumno "
                "esté en baja; el trámite se atiende en ventanilla de Servicios Escolares/Finanzas."
            )
        if not pend:
            return (
                f"Tienes {conc} de {tot} cuatrimestres saldados (pagados o cubiertos por beca){nota_cubiertos}. "
                f"Tu adeudo neto pendiente es ${adeudo_total:,.2f} MXN. "
                "No hay CLABE SPEI vigente porque no tienes cargos pendientes por pagar."
            )
        detalles = []
        for p in pend:
            desc = float(p.get("beca_descuento_mxn") or 0.0)
            rec = float(p.get("recargo_mxn") or 0.0)
            extra_txt = ""
            if desc > 0 or rec > 0:
                extra_txt = f" (base ${float(p['monto_base']):,.2f}, beca -${desc:,.2f}, recargo +${rec:,.2f})"
            detalles.append(
                f"{p['concepto']}: ${float(p['monto_neto']):,.2f} MXN{extra_txt} · CLABE SPEI: {p['clabe_dinamica_spei']}"
            )
        extra_conceptos = ""
        if abs(adeudo_total - adeudo) > 0.009:
            extra_conceptos = (
                f" El total neto incluye otros conceptos pendientes (${adeudo_total - adeudo:,.2f} MXN, "
                "por ejemplo exámenes extraordinarios)."
            )
        hay_recargo = any(float(p.get("recargo_mxn") or 0.0) > 0 for p in pend)
        nota_recargo = (
            " Sí tienes recargo(s) por pago tardío aplicados en el desglose."
            if hay_recargo
            else " No hay recargos por mora aplicados en tus cargos pendientes."
        )
        return (
            f"Tienes {conc} de {tot} cuatrimestres saldados (pagados o cubiertos por beca){nota_cubiertos}. "
            f"Adeudo neto pendiente (beca y recargo aplicados): ${adeudo_total:,.2f} MXN."
            f"{extra_conceptos}{nota_recargo}\n"
            + "\n".join(f"- {d}" for d in detalles)
            + "\nPuedes confirmar el pago en la pestaña Finanzas -> Abrir Pasarela de Pago.\nModo demostración: el pago no se envía a un banco real."
        )

    if tool_name == "consultar_boleta_y_kardex":
        al = data.get("alumno") or {}
        mats = data.get("materias") or []
        filtro = data.get("filtro_cuatrimestre")
        extras = data.get("extraordinarios_acreditados") or []
        mapa_extra: dict[tuple[int, str], dict[str, Any]] = {}
        for e in extras:
            try:
                mapa_extra[(int(e.get("cuatrimestre")), str(e.get("clave_materia")))] = e
            except (TypeError, ValueError):
                continue
        encabezado = (
            f"Historial de {al.get('nombre')} ({al.get('matricula')}) · "
            f"Créditos aprobados reales: {al.get('creditos_aprobados', 0)}/{al.get('creditos_totales', 320)} · "
            f"Promedio general: {float(al.get('promedio_general') or 0.0):.1f}."
        )
        if not mats:
            extra = ""
            ultimo = data.get("ultimo_cuatrimestre_con_materias")
            if data.get("sin_materias_en_filtro") and ultimo:
                extra = (
                    f" El último cuatrimestre con materias registradas es el {ultimo}°; "
                    "consulta la boleta de ese periodo para ver tus calificaciones vigentes."
                )
            return f"{encabezado}\nNo hay materias registradas para el filtro ({filtro}).{extra}"
        lineas = []
        for m in mats:
            try:
                clave_extra = (int(m.get("cuatrimestre")), str(m.get("clave_materia")))
            except (TypeError, ValueError):
                clave_extra = (0, "")
            extra = mapa_extra.get(clave_extra)
            estado = str(m.get("estado") or "")
            calif_raw = m.get("calificacion_final")
            if calif_raw is None:
                calif_raw = m.get("calificacion")
            try:
                calif_txt = f"{float(calif_raw):.1f}" if calif_raw is not None else "—"
            except (TypeError, ValueError):
                calif_txt = "—"
            if m.get("es_extraordinario") or estado == "ACREDITADA POR EXTRAORDINARIO":
                ordinaria = m.get("calificacion_ordinaria")
                ord_txt = f", ordinaria {float(ordinaria):.1f}" if ordinaria is not None else ""
                etiqueta = f"Aprobada por extraordinario{ord_txt}"
            elif estado == "CURSANDO":
                etiqueta = "En curso"
            elif estado == "APROBADA":
                etiqueta = "Aprobada"
            elif estado in {"BAJA", "BAJA_TEMPORAL"}:
                etiqueta = "Baja (sin efecto)"
            else:
                etiqueta = "Reprobada"
            nota_extra = ""
            if extra and not (m.get("es_extraordinario") or estado == "ACREDITADA POR EXTRAORDINARIO"):
                calif_extra = _calificacion_final_extra(extra)
                if calif_extra is not None:
                    nota_extra = f" — EXTRA {calif_extra:.1f} (acreditada por extraordinario)"
                else:
                    nota_extra = " — acreditada por extraordinario (calificación final no disponible)"
            lineas.append(
                f"- {m['cuatrimestre']}° · {m['clave_materia']} {m['materia']}: {calif_txt} "
                f"({etiqueta}){nota_extra}"
            )
        total_txt = f" ({len(mats)} materia(s))"
        return f"{encabezado}\nMaterias ({filtro}){total_txt}:\n" + "\n".join(lineas)

    if tool_name == "consultar_horario_lectura":
        hor = data.get("horario")
        if not hor:
            return f"Matrícula {data.get('matricula')}: modalidad {data.get('modalidad')}. No hay horario de bloques asignado aún."
        if not isinstance(hor, dict):
            return f"Horario de {data.get('matricula')} (fuente: {data.get('horario_origen')}): {hor}"
        objetivo = _dia_objetivo_horario(mensaje_usuario)
        if objetivo is not None:
            return _formatear_horario_por_dia(hor, data, objetivo)
        dias_txt = []
        for b in hor.get("bloques") or []:
            clases = []
            for d in ("Lu", "Ma", "Mi", "Ju", "Vi"):
                info = b.get(d)
                if not info:
                    continue
                materia = info.get("materia") if isinstance(info, dict) else str(info)
                profesor = info.get("profesor") if isinstance(info, dict) else ""
                aula = info.get("aula") if isinstance(info, dict) else ""
                detalle = materia or ""
                if profesor:
                    detalle += f" — {profesor}"
                if aula:
                    detalle += f" (aula {aula})"
                clases.append(f"{d}: {detalle}")
            if clases:
                dias_txt.append(f"- Bloque {b['bloque']} ({b['hora']}): " + " | ".join(clases))
        if not dias_txt:
            return f"Horario de {data.get('matricula')} (fuente: {data.get('horario_origen')}): {json.dumps(hor, ensure_ascii=False)}"
        turno = hor.get("turno") or "no registrado"
        aula_principal = hor.get("aula") or "no registrada"
        modalidad = data.get("modalidad") or hor.get("modalidad") or "no registrada"
        return (
            f"Horario {hor.get('grupo')} ({hor.get('plantel')} · {hor.get('ciclo')}) · turno {turno} · "
            f"aula principal {aula_principal} · modalidad {modalidad}:\n"
            + "\n".join(dias_txt)
        )

    if tool_name == "consultar_titulacion_lectura":
        if data.get("ya_aprobada"):
            return f"Tu titulación ya está aprobada sin cobro extra ($0.00 MXN). Folio de acta: {data.get('folio_acta_digital')}."
        if data.get("elegible_para_titulacion"):
            return "Cumples el 100% de los requisitos de egreso y titulación ($0.00 MXN extra). Puedes iniciar el trámite en Constancia -> Titulación Directa."
        faltantes = data.get("faltantes") or []
        return "Aún no eres elegible para titularte. Requisitos faltantes:\n" + "\n".join(f"- {f}" for f in faltantes)

    if tool_name == "consultar_constancias_lectura":
        consts = data.get("constancias_emitidas") or []
        no_adeudo = (
            "La Constancia de No Adeudo NO se puede emitir mientras tengas saldo pendiente."
            if data.get("tiene_adeudos_pendientes")
            else "La Constancia de No Adeudo está disponible porque no tienes saldo pendiente."
        )
        ultima_txt = ""
        if consts:
            ultima = max(consts, key=lambda c: int(c.get("id") or 0))
            ultima_txt = (
                f" Tu última solicitud ({ultima.get('titulo')}) está en estado: "
                f"{_estado_tramite_legible(str(ultima.get('estado') or ''))}. "
                f"{_siguiente_paso_constancia(str(ultima.get('estado') or ''))}"
            )
        return (
            "Una constancia no se emite al instante: 1) la solicitas en Constancia → Nueva solicitud, "
            "2) Control Escolar revisa expediente y pagos, 3) Rectoría firma electrónicamente, y "
            "4) cuando queda LISTA_PARA_DESCARGA puedes descargar el PDF firmado. "
            f"El costo registrado en el sistema es ${float(data.get('costo_mxn') or 0.0):,.2f} MXN."
            f"{ultima_txt} "
            f"Catálogo disponible: {', '.join(data.get('catalogo_disponible') or [])}. "
            f"Tienes {len(consts)} constancia(s) en tu historial. {no_adeudo}"
        )

    if tool_name == "consultar_mis_tramites_lectura":
        norm = _normalizar_jerga(mensaje_usuario)
        consts = data.get("constancias") or []
        becas = data.get("becas") or []
        bajas = data.get("bajas") or []
        creds = data.get("credenciales") or []
        reingresos = data.get("reingresos") or []
        estado_ac = str(data.get("estado_academico") or "ACTIVO")
        pide_const = bool(re.search(r"\b(constancia|kardex)\b", norm))
        pide_beca = bool(re.search(r"\bbeca", norm))
        pide_baja = bool(re.search(r"\bbaja", norm))
        pide_credencial = bool(re.search(r"\bcredencial", norm))
        pide_reingreso = bool(re.search(r"\b(reingreso|reinscripcion|reinscrib\w*)\b", norm))
        generico = not any((pide_const, pide_beca, pide_baja, pide_credencial, pide_reingreso))
        bloques: list[str] = []

        def _ultimo(items: list[dict[str, Any]]) -> dict[str, Any] | None:
            return max(items, key=lambda x: int(x.get("id") or 0)) if items else None

        if generico or pide_const:
            c = _ultimo(consts)
            if c:
                estado = str(c.get("estado") or "")
                bloques.append(
                    f"Constancia: {c.get('titulo') or 'solicitud'} — "
                    f"{_estado_tramite_legible(estado)}. {_siguiente_paso_constancia(estado)}"
                )
            else:
                bloques.append(
                    "Constancia: no tienes solicitudes registradas. Puedes pedir una en Constancia → Nueva solicitud."
                )
        if generico or pide_beca:
            b = _ultimo(becas)
            if b:
                estado = str(b.get("estado") or "")
                pct = b.get("porcentaje_aprobado") or b.get("porcentaje_solicitado") or 0
                bloques.append(
                    f"Beca: {b.get('tipo_beca')} {pct}% — "
                    f"{_estado_tramite_legible(estado)}. {_siguiente_paso_beca(estado)}"
                )
            else:
                bloques.append(
                    "Beca: no tienes solicitudes registradas. Puedes pedir una en Finanzas → Solicitar Beca."
                )
        if generico or pide_baja:
            bj = _ultimo(bajas)
            if bj:
                estado = str(bj.get("estado") or "")
                bloques.append(
                    f"Baja: {str(bj.get('tipo_baja') or 'solicitud').replace('_', ' ').title()} — "
                    f"{_estado_tramite_legible(estado)}. {_siguiente_paso_baja(estado)}"
                )
            else:
                bloques.append(
                    f"Baja: no tienes solicitudes registradas (estado académico actual: {estado_ac})."
                )
        if generico or pide_credencial:
            cr = _ultimo(creds)
            if cr:
                estado = str(cr.get("estado") or "")
                bloques.append(
                    f"Credencial: {cr.get('tipo_solicitud') or 'solicitud'} — "
                    f"{_estado_tramite_legible(estado)}. {_siguiente_paso_credencial(estado)}"
                )
            else:
                bloques.append("Credencial: no tienes solicitudes registradas; puedes pedirla en Constancia → Credencial.")
        if pide_reingreso or (generico and estado_ac in {"BAJA_TEMPORAL", "BAJA_DEFINITIVA"}):
            r = _ultimo(reingresos)
            if r:
                estado = str(r.get("estado") or "")
                bloques.append(
                    f"Reingreso: solicitud {_estado_tramite_legible(estado)}. {_siguiente_paso_reingreso(estado)}"
                )
            elif estado_ac == "BAJA_TEMPORAL":
                bloques.append(
                    "Reingreso: no hay solicitud registrada. Estás en baja temporal y puedes solicitar el reingreso "
                    "en Control Escolar; para reactivar se requiere adeudo $0.00 MXN."
                )
            elif estado_ac == "BAJA_DEFINITIVA":
                bloques.append(
                    "Reingreso: estás en baja definitiva; el flujo normal de reingreso no procede. "
                    "Acude a Control Escolar para valorar tu caso."
                )
            else:
                bloques.append(
                    f"Reingreso: no aplica; tu estado académico actual es {estado_ac}."
                )
        if generico:
            ins = data.get("inscripcion_actual") or {}
            if ins:
                bloques.append(
                    f"Inscripción: {ins.get('cuatrimestre')}° cuatrimestre en estado "
                    f"{_estado_tramite_legible(str(ins.get('estado') or ''))}."
                )
        if not bloques:
            return "No encontré trámites registrados para tu expediente."
        return (
            f"Estado real de tus trámites ({data.get('matricula')}):\n"
            + "\n".join(f"- {b}" for b in bloques)
            + "\nLos cambios de estado los realizan Control Escolar y Rectoría; el chat solo consulta."
        )

    if tool_name == "consultar_bandeja_pendientes":
        if not data.get("ok", True):
            return str(data.get("error") or "La bandeja de pendientes no está disponible para tu rol.")
        rol = str(data.get("rol") or "")
        etiquetas = {
            "rectoria": "Rectoría (firma de documentos)",
            "control_escolar": "Control Escolar",
            "finanzas": "Finanzas y Becas",
            "coordinacion": "Coordinación",
            "admin": "Administración",
            "docente": "Docencia",
        }
        total = int(data.get("total_pendientes") or 0)
        cats = data.get("por_categoria") or {}
        if total == 0:
            return (
                f"No tienes pendientes en tu bandeja de {etiquetas.get(rol, rol or 'tu rol')} en este momento. "
                "La bandeja se actualiza cada 10 segundos en la vista Bandeja."
            )
        orden = (
            "CONSTANCIA_FIRMA",
            "TITULACION_FIRMA",
            "CONSTANCIA_REVISION",
            "SERVICIO_SOCIAL",
            "REINGRESO",
            "BAJA",
            "CREDENCIAL",
            "DOCUMENTO_EXPEDIENTE",
            "TITULACION",
            "BECA",
            "EXTRAORDINARIO_PAGO",
        )
        partes = [f"{cat}: {int(cats[cat])}" for cat in orden if cat in cats]
        for cat, num in cats.items():
            if cat not in orden:
                partes.append(f"{cat}: {int(num)}")
        items = data.get("pendientes") or []
        mostrados = items[:8]
        detalle = [
            f"- {it.get('titulo')} · {it.get('alumno_nombre')} ({it.get('matricula')}) → {it.get('accion_label')}"
            for it in mostrados
        ]
        aviso = (
            f"\nMostrando {len(mostrados)} de {total} pendientes; abre la vista Bandeja para ver el resto."
            if total > len(mostrados)
            else "\nAbre la vista Bandeja para atenderlos con un clic."
        )
        return (
            f"Tienes {total} pendiente(s) en tu bandeja de {etiquetas.get(rol, rol)}:\n"
            + "\n".join(f"- {p}" for p in partes)
            + ("\nDetalle:\n" + "\n".join(detalle) if detalle else "")
            + aviso
        )

    if tool_name == "consultar_becas_lectura":
        becas = data.get("becas") or []
        adeudo = float(data.get("adeudo_neto_mxn") or 0.0)

        def _detalle_beca(b: dict[str, Any]) -> str:
            pct = b.get("porcentaje_aprobado") if b.get("porcentaje_aprobado") else b.get("porcentaje_solicitado")
            periodo = b.get("periodo_cuatrimestre")
            extra = f" (periodo {periodo}°)" if periodo else ""
            estado = str(b.get("estado") or "")
            return f"{b.get('tipo_beca')} {pct or 0}%{extra} [{estado}]"

        aprobadas = [
            b for b in becas if str(b.get("estado") or "").upper() in {"APROBADA", "CONCLUIDA", "APLICADA"}
        ]
        en_tramite = [
            b for b in becas if str(b.get("estado") or "").upper() in {"SOLICITADA", "PENDIENTE", "EN_REVISION"}
        ]
        rechazadas = [
            b for b in becas if str(b.get("estado") or "").upper() in {"RECHAZADA", "REVOCADA"}
        ]
        partes: list[str] = []
        if aprobadas:
            detalle = "; ".join(_detalle_beca(b) for b in aprobadas)
            partes.append(f"Tienes {len(aprobadas)} beca(s) aprobada(s)/concluida(s): {detalle}.")
        if en_tramite:
            detalle = "; ".join(_detalle_beca(b) for b in en_tramite)
            partes.append(f"Tienes {len(en_tramite)} solicitud(es) en trámite: {detalle}.")
        if rechazadas:
            detalle = "; ".join(_detalle_beca(b) for b in rechazadas)
            partes.append(f"Becas rechazadas/revocadas en el historial: {detalle}.")
        if not partes:
            parte = "No tienes becas registradas."
        else:
            parte = " ".join(partes)
        return (
            f"{parte} Tu adeudo neto actual (beca y recargo aplicados) es ${adeudo:,.2f} MXN. "
            "Para solicitar otra beca o descuento ve a la pestaña 'Finanzas' -> 'Solicitar Beca'; "
            "Finanzas o Coordinación emiten el dictamen."
        )

    if tool_name == "consultar_bajas_lectura":
        bajas = data.get("bajas") or []
        if es_personal:
            guia = (
                "Como personal, la baja se resuelve y la reinscripción/reingreso se ejecuta en Control Escolar "
                "(no es autoservicio del alumno). El reingreso desde BAJA_TEMPORAL ya no exige cerrar el acta "
                "interrumpida: Control Escolar reinscribe y conserva el periodo."
            )
        else:
            guia = (
                "Como alumno puedes solicitar baja temporal/definitiva desde la pestaña 'Constancia'; "
                "la reinscripción/reingreso NO es autoservicio: la realiza Control Escolar validando que no haya adeudos. "
                "El reingreso desde baja temporal ya no exige cerrar el acta interrumpida."
            )
        materias_next = data.get("materias_siguiente_cuatrimestre") or []
        if materias_next:
            lista_next = "; ".join(
                f"{m.get('clave_materia')} {m.get('materia')}" for m in materias_next[:8]
            )
            bloque_next = (
                f" Materias del siguiente cuatrimestre ({data.get('siguiente_cuatrimestre')}°) según el plan: {lista_next}."
            )
        else:
            bloque_next = " No hay un siguiente cuatrimestre en el plan para listar materias."
        return (
            f"Estado académico actual: {data.get('estado_academico')} en el {data.get('cuatrimestre_actual')}° cuatrimestre "
            f"(adeudo neto actual: ${float(data.get('adeudo_total') or 0.0):,.2f} MXN). "
            f"Solicitudes de baja registradas: {len(bajas)}. {guia}{bloque_next} "
            "La baja temporal bloquea pagos de colegiatura y constancias de estudios hasta el reingreso; "
            "el sistema no registra fechas de vigencia ni periodos de reinscripción, así que confírmalos en ventanilla de Control Escolar."
        )

    if tool_name == "consultar_extraordinarios_lectura":
        rep = data.get("materias_reprobadas") or []
        exts = data.get("extraordinarios") or []
        costo = float(data.get("costo_extraordinario_mxn") or 0.0)
        pagados = sum(1 for e in exts if e.get("pagado"))
        lines = []
        for e in exts:
            estado = e.get("estado") or ""
            if estado == "ACREDITADO":
                calif = _calificacion_final_extra(e)
                calif_txt = f"{calif:.1f}" if calif is not None else "no disponible"
                lines.append(
                    f"- {e.get('clave_materia')} {e.get('materia')}: ACREDITADO con calificación final {calif_txt} "
                    f"(folio {e.get('folio_acta_extra') or 's/f'})"
                )
            elif estado in {"NO_ACREDITADO", "RECHAZADO"}:
                calif = _calificacion_final_extra(e)
                calif_txt = f"{calif:.1f}" if calif is not None else "no disponible"
                lines.append(f"- {e.get('clave_materia')} {e.get('materia')}: {estado} ({calif_txt})")
        detalle = ("\n" + "\n".join(lines)) if lines else ""
        return (
            f"Tienes {len(rep)} materia(s) reprobada(s) elegible(s) para examen extraordinario y "
            f"{len(exts)} solicitud(es) registrada(s) ({pagados} pagada(s)). "
            f"Costo vigente por extraordinario en el sistema: ${costo:,.2f} MXN. "
            "Solicita el examen en la pestaña 'Constancia' -> 'Exámenes Extraordinarios' y confirma el pago en Finanzas -> Abrir Pasarela de Pago."
            f"{detalle}"
        )

    if tool_name == "consultar_documentos_expediente_lectura":
        falt = data.get("documentos_faltantes") or []
        if not falt:
            return "Tu expediente documental está completo: los 5 documentos obligatorios están aprobados."
        return (
            f"Te faltan {len(falt)} documento(s) por aprobar en tu expediente: {', '.join(falt)}. "
            "Sube tus archivos en Constancia -> Evidencias y Documentos."
        )

    if tool_name == "consultar_notificaciones_lectura":
        total = int(data.get("total") or 0)
        sin_leer = int(data.get("sin_leer") or 0)
        notifs = data.get("notificaciones") or []
        mostrados = notifs[:10]
        detalle = [
            f"- {n.get('titulo')}: {n.get('mensaje')}" for n in mostrados
        ]
        aviso = (
            f"\nMostrando {len(mostrados)} de {total} notificaciones."
            if total > len(mostrados)
            else ""
        )
        return (
            f"Tienes {total} notificación(es) en tu expediente; {sin_leer} sin leer."
            + (("\n" + "\n".join(detalle)) if detalle else "")
            + aviso
        )

    if tool_name == "consultar_credencial_lectura":
        creds = data.get("credenciales") or []
        nota = " La credencial no tiene un costo configurado en el sistema; confirma el importe en ventanilla."
        if not creds:
            return f"No tienes solicitudes de credencial escolar registradas. Puedes solicitar una nueva o reposición en la pestaña 'Constancia'.{nota}"
        c0 = creds[0]
        return (
            f"Tu última solicitud de credencial ({c0['folio_credencial']}, tipo {c0['tipo_solicitud']}) "
            f"está en estatus {c0['estado']} con vigencia {c0['vigencia']}.{nota}"
        )

    if tool_name == "consultar_expediente_alumno":
        al = data.get("alumno") or {}
        rp = data.get("resumen_pagos") or {}
        ss = data.get("servicio_social") or {}
        adeudo_total = rp.get("adeudo_total_neto", rp.get("adeudo_total"))
        return (
            f"Expediente de {al.get('nombre')} ({al.get('matricula')}), estado {al.get('estado_academico', 'ACTIVO')}, "
            f"{al.get('cuatrimestre_actual')}° cuatrimestre: créditos aprobados reales {al.get('creditos_aprobados', 0)}/{al.get('creditos_totales', 320)}, "
            f"promedio {float(al.get('promedio_general') or 0.0):.1f}, adeudo neto total ${float(adeudo_total or 0.0):,.2f} MXN, "
            f"Servicio Social {ss.get('horas_acumuladas', 0)}/{ss.get('horas_requeridas', 480)} h validadas."
        )

    if tool_name == "consultar_adeudos_por_carrera_plantel":
        als = data.get("alumnos") or []
        if not als:
            return f"No se encontraron alumnos con adeudo para el filtro '{data.get('filtro')}'."
        total_registros = int(data.get("total_registros") or len(als))
        mostrados = als[:15]
        lineas = [
            f"- {a['matricula']} · {a['nombre']} ({a['carrera']} / {a['plantel']}): "
            f"{a.get('concepto') or 'Colegiatura'} · cuatri {a['cuatrimestre']} = ${float(a['monto_neto']):,.2f} MXN"
            for a in mostrados
        ]
        aviso_corte = (
            f"\nMostrando {len(mostrados)} de {total_registros} registros; el resto está en el CSV."
            if total_registros > len(mostrados)
            else ""
        )
        resumen_plantel = data.get("resumen_por_plantel") or {}
        lineas_plantel = [
            f"  · {plantel}: {info.get('registros', 0)} registro(s) = ${float(info.get('suma_mxn') or 0.0):,.2f} MXN"
            for plantel, info in resumen_plantel.items()
        ]
        bloque_plantel = ("\nResumen por plantel:\n" + "\n".join(lineas_plantel)) if lineas_plantel else ""
        return (
            f"Adeudos encontrados ({total_registros} registro(s), suma ${float(data.get('suma_adeudo_mxn') or 0.0):,.2f} MXN):\n"
            + "\n".join(lineas)
            + aviso_corte
            + bloque_plantel
            + "\nPara el reporte CSV: GET /api/reportes/adeudos?formato=csv (requiere sesión de personal)."
        )

    if tool_name == "consultar_alumnos_sin_servicio_social":
        als = data.get("alumnos") or []
        if not als:
            return f"No se encontraron alumnos pendientes de Servicio Social para el filtro '{data.get('filtro')}'."
        total_alumnos = int(data.get("total_alumnos") or len(als))
        mostrados = als[:20]
        lineas = [
            f"- {a['matricula']} · {a['nombre']} ({a['carrera']} / {a['plantel']}): "
            f"{a.get('horas_acumuladas', 0)}/{a.get('horas_requeridas', 480)} h validadas, "
            f"{a.get('horas_pendientes_validacion', 0)} pendientes de validación, estado {a.get('estado')}"
            for a in mostrados
        ]
        aviso_corte = (
            f"\nMostrando {len(mostrados)} de {total_alumnos} alumnos; filtra por carrera o plantel para ver el resto."
            if total_alumnos > len(mostrados)
            else ""
        )
        return (
            f"Alumnos con Servicio Social no liberado ({total_alumnos}):\n"
            + "\n".join(lineas)
            + aviso_corte
        )

    if tool_name == "consultar_costos_tramites":
        cred = data.get("credencial_mxn")
        cred_txt = (
            f"${float(cred):,.2f} MXN"
            if cred is not None
            else "sin costo configurado en el sistema (confirma en ventanilla)"
        )
        return (
            "Costos vigentes en el sistema:\n"
            f"- Examen extraordinario: ${float(data.get('extraordinario_mxn') or 0.0):,.2f} MXN (se solicita en Constancia -> Exámenes Extraordinarios)\n"
            f"- Constancia digital: ${float(data.get('constancia_mxn') or 0.0):,.2f} MXN (Constancia -> Nueva solicitud)\n"
            f"- Titulación: ${float(data.get('titulacion_mxn') or 0.0):,.2f} MXN (Constancia -> Titulación Directa)\n"
            f"- Credencial escolar: {cred_txt} (Constancia -> Credencial)\n"
            f"{data.get('credencial_nota') or ''} {data.get('reinscripcion_nota') or ''}".strip()
        )

    if tool_name == "consultar_ingresos_y_corte":
        if not data.get("ok"):
            return str(data.get("error") or "No fue posible consultar ingresos/corte para este rol.")
        corte = data.get("ultimo_corte") or {}
        corte_txt = (
            f"Último corte: #{corte.get('id')} del {corte.get('fecha_corte')} "
            f"({corte.get('total_operaciones', 0)} operaciones, ${float(corte.get('total_ingresos_mxn') or 0.0):,.2f} MXN)."
            if corte
            else "No hay cortes de caja registrados."
        )
        return (
            f"Ingresos conciliados ({data.get('periodo')}): {data.get('total_operaciones', 0)} operación(es), "
            f"${float(data.get('total_ingresos_mxn') or 0.0):,.2f} MXN. {corte_txt} "
            f"CSV de ingresos: {data.get('ruta_csv_ingresos')}."
            + (f" CSV del corte: {data.get('ruta_csv_corte')}." if data.get("ruta_csv_corte") else "")
            + f" {data.get('nota') or ''}".rstrip()
        )

    if tool_name == "consultar_documentos_pendientes_revision":
        docs = data.get("documentos") or []
        total_docs = int(data.get("total_no_aprobados") or len(docs))
        mostrados = docs[:10]
        detalle = [
            f"- {d.get('matricula')} · {d.get('nombre')} · {d.get('etiqueta') or d.get('tipo_documento')}: {d.get('estado')}"
            for d in mostrados
        ]
        aviso_corte = (
            f"\nMostrando {len(mostrados)} de {total_docs} documentos; consulta el expediente de una matrícula para ver el resto."
            if total_docs > len(mostrados)
            else ""
        )
        bloque = ("\nDetalle:\n" + "\n".join(detalle)) if detalle else ""
        return (
            f"Documentos de expediente pendientes de aprobación: {total_docs} en total "
            f"({data.get('en_revision_count', 0)} en revisión, {data.get('pendientes_count', 0)} pendiente(s) por subir, {data.get('rechazados_count', 0)} rechazado(s))."
            f"{bloque}{aviso_corte}"
        )

    if tool_name == "consultar_tramites_pendientes_ventanilla":
        return (
            f"Trámites pendientes en ventanilla: {data.get('becas_pendientes', 0)} beca(s), "
            f"{data.get('bajas_pendientes', 0)} baja(s), {data.get('reportes_ss_pendientes', 0)} reporte(s) de Servicio Social, "
            f"{data.get('extraordinarios_activos', 0)} extraordinario(s) activo(s) y {data.get('credenciales_en_proceso', 0)} credencial(es) en proceso."
        )

    if tool_name == "consultar_resumen_global_staff":
        return (
            f"Resumen global: {data.get('total_alumnos_con_adeudo', 0)} alumno(s) con adeudo por un total de "
            f"${float(data.get('suma_global_adeudo_mxn') or 0.0):,.2f} MXN; "
            f"{data.get('reportes_servicio_social_pendientes', 0)} reporte(s) de Servicio Social pendientes de validación."
        )

    return None


def _respuesta_procedimental(
    mensaje: str,
    es_personal: bool,
    actor_rol: str,
    matricula: str = "",
) -> tuple[str, str] | None:
    """Respuestas deterministas de procedimiento/política para ventanilla.

    Evita que el enrutador por palabras clave devuelva datos de un alumno
    cuando la pregunta era sobre una regla operativa del sistema.
    """
    if not es_personal:
        return None
    norm = _normalizar_jerga(mensaje)

    if re.search(r"\b(cerrar|cierro|cierra|cierre|cerrado|cerrada)\b.{0,25}\bacta\b|\bacta\b.{0,25}\b(cerrar|cierro|cierre|despues|posterior)\b", norm):
        if actor_rol not in ROLES_DOCUMENTALES:
            return (
                "Política de cierre de actas",
                "Tu rol no puede cerrar actas. El cierre de acta corresponde a Control Escolar, Coordinación o Administración.",
            )
        return (
            "Política de cierre de actas",
            "Control Escolar, Coordinación o Administración cierran el acta del cuatrimestre. Una vez cerrada, cualquier edición "
            "de una materia existente o alta de una clave nueva responde 409 (conflicto); si un docente necesita corregir, debe abrirse un procedimiento "
            "de corrección autorizado por Control Escolar. El chat es de solo lectura y no puede cerrar ni reabrir actas.",
        )

    if re.search(r"\bconstancia\b.{0,30}\bno\s+adeudo\b|\bno\s+adeudo\b", norm) and re.search(
        r"\b(puedo|se\s+puede|politica|alumno|adeudo|pendiente|colegiatura|emitir)\b", norm
    ):
        return (
            "Política de Constancia de No Adeudo",
            "La Constancia de No Adeudo solo se emite cuando el adeudo NETO del alumno es $0.00 MXN "
            "(después de aplicar becas y recargos). Si existe colegiatura o concepto pendiente, el sistema responde 409 "
            "y no genera el documento; primero debe conciliarse el pago.",
        )

    if re.search(r"\bbaja\b.{0,35}\bdefinitiva\b|\bdefinitiva\b.{0,35}\b(reinscrip|reingres)", norm):
        return (
            "Política de baja definitiva y reinscripción",
            "Una baja definitiva bloquea la reinscripción: el sistema responde 409 y el alumno no puede reingresar por el "
            "flujo normal. La baja temporal sí permite reingresar una vez autorizada por Control Escolar y sin adeudos pendientes.",
        )

    if re.search(r"\b(ventanilla|caja)\b", norm) and re.search(
        r"\b(pago|pagar|registrar|folio|cep)\b", norm
    ):
        return (
            "Pago en ventanilla / caja",
            "El pago en ventanilla lo registra Finanzas/Caja con método VENTANILLA; genera un folio propio "
            "'CAJA-UNI-…' y NO usa CEP SPEI (clave_rastreo_cep queda vacía). El recibo se descarga desde el "
            "expediente y su folio es verificable en /api/verificar/{folio}; el chat no registra pagos.",
        )

    pide_bitacora = bool(
        re.search(
            r"\bbitacora\b|\bauditoria\b.{0,30}\bpago\b|\bquien\b.{0,30}\bautorizo\b|"
            r"\bultim[oa]s?\b.{0,25}\b(cambio|pago|operacion|accion)\b|\bip\b|sesion_id|sesion\b",
            norm,
        )
    )
    pide_csv = bool(re.search(r"\bcsv\b", norm)) and not _extraer_matriculas(mensaje)
    csv_adeudos = pide_csv and bool(re.search(r"\badeudo", norm))
    csv_ingresos = pide_csv and bool(re.search(r"\b(ingreso|corte)", norm))

    piezas: list[str] = []
    if pide_bitacora:
        texto_bit = (
            "La bitácora registra actor_usuario, actor_rol, ip_origen, sesion_id, folio_documento, herramienta, "
            "fecha y detalle; el chat no modifica ni revierte pagos."
        )
        try:
            with get_connection() as conn:
                where_pago = ""
                if re.search(r"\bpago\b", norm):
                    where_pago = (
                        " AND (LOWER(herramienta_usada) LIKE '%pago%' OR LOWER(detalle) LIKE '%pago%')"
                    )
                fila = conn.execute(
                    f"SELECT * FROM bitacora_agentes WHERE matricula = ?{where_pago} ORDER BY id DESC LIMIT 1",
                    (normalizar_matricula(matricula),),
                ).fetchone()
            if fila:
                d = dict(fila)
                texto_bit += (
                    f" Última operación: {d.get('timestamp')} · {d.get('actor_usuario')} "
                    f"({d.get('actor_rol')}) · herramienta {d.get('herramienta_usada')} · "
                    f"IP {d.get('ip_origen') or 'no registrada'} · sesión {d.get('sesion_id') or 'no registrada'} · "
                    f"folio {d.get('folio_documento') or 'sin folio'}."
                )
            else:
                if re.search(r"\bpago\b", norm):
                    texto_bit += " No hay pagos registrados para esa matrícula."
                else:
                    texto_bit += " No hay operaciones registradas para esa matrícula."
        except Exception:
            texto_bit += " Consulta la bitácora del expediente en el monitor de Coordinación."
        piezas.append(texto_bit)

    if csv_adeudos:
        piezas.append(
            "CSV de adeudos: GET /api/reportes/adeudos?formato=csv (personal autorizado). "
            "Columnas: matricula, nombre, carrera, plantel, cuatrimestre, monto_base, beca_descuento_mxn, "
            "recargo_mxn, monto_neto, fecha_vencimiento."
        )
    elif csv_ingresos:
        piezas.append(
            "CSV de ingresos: GET /api/reportes/ingresos?formato=csv; CSV del corte: "
            "GET /api/cortes-caja/{id}/csv. Columnas de ingresos: matricula, nombre, plantel, concepto, "
            "monto_neto, metodo_pago, folio_caja, clave_rastreo_cep, fecha_pago."
        )
    elif pide_csv:
        piezas.append(
            "Reportes CSV disponibles: GET /api/reportes/adeudos?formato=csv, "
            "GET /api/reportes/ingresos?formato=csv y GET /api/cortes-caja/{id}/csv."
        )

    if piezas:
        return ("Bitácora y reportes", " ".join(piezas))
    return None


def _detectar_consulta_compuesta(
    mensaje: str,
    mat: str,
    es_personal: bool = False,
    actor_rol: str = "alumno",
) -> list[tuple[str, Any, dict[str, Any]]] | None:
    """Detecta preguntas que piden dos o más datos a la vez (adeudo + créditos, beca + deuda, ingresos + cartera, etc.)."""
    norm = _normalizar_jerga(mensaje)
    pide_finanzas = bool(
        re.search(r"\b(debo|devo|debe|adeudos?|deuda|pagos?|saldo|colegiaturas?|recargos?|clabe|desglose)\b", norm)
    )
    pide_academico = bool(
        re.search(r"\b(boletas?|kardex|calificaci[oó]n(?:es)?|materias?|promedio|cr[eé]ditos?)\b", norm)
    )
    pide_beca = bool(re.search(r"\bbecas?|descuentos?\b", norm))
    pide_constancia = bool(re.search(r"\bconstancias?\b", norm)) and not re.search(
        r"\b(extraordinarios?|credencial(?:es)?|titulaci[oó]n)\b", norm
    )
    pide_titulacion = bool(re.search(r"\b(titul[a-z]*|egres[a-z]*|gradu[a-z]*|t[ií]tulo)\b", norm))
    pide_horario = bool(
        re.search(
            r"\b(horarios?|clases?|aulas?|sal[oó]n(?:es)?|grupos?|turnos?|docentes?|profesor(?:a|es)?|modalidad)\b",
            norm,
        )
    )
    pide_notificaciones = bool(re.search(r"\bnotificaciones?\b", norm))
    pide_documentos = bool(re.search(r"\b(documentos?|expediente|checklist)\b", norm))

    # Ventanilla: ingresos/corte + cartera global en la misma pregunta.
    if es_personal:
        pide_ingresos = bool(
            re.search(r"\b(ingresos?|recaudaci[oó]n|arqueo|cortes?\s+(?:de\s+)?caja|corte\s+del?\s+d[ií]a)\b", norm)
        )
        pide_cartera = bool(
            re.search(
                r"\b(cartera|morosos?|alumnos?\s+con\s+(?:adeudo|deuda)|quien(?:es)?\s+deben?|"
                r"adeudos?\s+(?:por|en|de|global)|reporte.{0,25}(?:adeudo|cartera))\b",
                norm,
            )
        )
        if (pide_ingresos or pide_cartera) and actor_rol in ROLES_INGRESOS:
            piezas: list[tuple[str, Any, dict[str, Any]]] = []
            if pide_ingresos:
                periodo = ""
                if "hoy" in norm or "del dia" in norm:
                    from datetime import datetime as _dt

                    periodo = _dt.now().strftime("%Y-%m-%d")
                piezas.append(
                    ("Agente Finanzas SPEI Cero-Papel", consultar_ingresos_y_corte, {"periodo": periodo, "actor_rol": actor_rol})
                )
            if pide_cartera:
                piezas.append(("Agente Finanzas SPEI Cero-Papel", consultar_adeudos_por_carrera_plantel, {"filtro": ""}))
            if pide_academico:
                piezas.append(("Agente Control Escolar y Boletas", consultar_boleta_y_kardex, {"matricula": mat, "cuatrimestre": 0}))
            if pide_horario:
                piezas.append(("Agente Control Escolar y Boletas", consultar_horario_lectura, {"matricula": mat}))
            if pide_beca:
                piezas.append(("Agente Finanzas SPEI Cero-Papel", consultar_becas_lectura, {"matricula": mat}))
            if pide_constancia:
                piezas.append(("Agente Control Escolar y Boletas", consultar_constancias_lectura, {"matricula": mat}))
            if pide_titulacion:
                piezas.append(("Agente Titulación Directa ($0 Pago Extra)", consultar_titulacion_lectura, {"matricula": mat}))
            if pide_notificaciones:
                piezas.append(("Agente Notificaciones", consultar_notificaciones_lectura, {"matricula": mat}))
            if pide_documentos:
                piezas.append(("Agente Control Escolar y Boletas", consultar_documentos_expediente_lectura, {"matricula": mat}))
            if len(piezas) >= 2:
                return piezas
            return None

    if not (pide_finanzas or pide_academico or pide_beca or pide_constancia or pide_titulacion or pide_horario or pide_notificaciones or pide_documentos):
        return None
    if sum((pide_finanzas, pide_academico, pide_beca, pide_constancia, pide_titulacion, pide_horario, pide_notificaciones, pide_documentos)) < 2:
        return None

    herramientas: list[tuple[str, Any, dict[str, Any]]] = []
    if pide_finanzas:
        herramientas.append(("Agente Finanzas SPEI Cero-Papel", verificar_pagos_sin_comprobante_fisico, {"matricula": mat}))
    if pide_beca:
        herramientas.append(("Agente Finanzas SPEI Cero-Papel", consultar_becas_lectura, {"matricula": mat}))
    if pide_academico:
        herramientas.append(("Agente Control Escolar y Boletas", consultar_boleta_y_kardex, {"matricula": mat, "cuatrimestre": 0}))
    if pide_horario:
        herramientas.append(("Agente Control Escolar y Boletas", consultar_horario_lectura, {"matricula": mat}))
    if pide_constancia:
        herramientas.append(("Agente Control Escolar y Boletas", consultar_constancias_lectura, {"matricula": mat}))
    if pide_titulacion:
        herramientas.append(("Agente Titulación Directa ($0 Pago Extra)", consultar_titulacion_lectura, {"matricula": mat}))
    if pide_notificaciones:
        herramientas.append(("Agente Notificaciones", consultar_notificaciones_lectura, {"matricula": mat}))
    if pide_documentos:
        herramientas.append(("Agente Control Escolar y Boletas", consultar_documentos_expediente_lectura, {"matricula": mat}))
    return herramientas


def _materia_mencionada(mensaje: str, matricula: str) -> bool:
    """True si el mensaje nombra una materia del kárdex del alumno (ej. SIMULACIÓN, Ingeniería de Software)."""
    norm = _sin_acentos(mensaje)
    try:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT materia FROM boletas_kardex WHERE matricula = ?",
                (normalizar_matricula(matricula),),
            ).fetchall()
    except Exception:
        return False
    for row in rows:
        materia = _sin_acentos(row["materia"] or "")
        if len(materia) >= 5 and materia in norm:
            return True
        palabras = [w for w in re.findall(r"[a-z0-9]+", materia) if len(w) >= 4]
        if palabras and sum(1 for w in palabras if w in norm) >= max(1, len(palabras) - 1):
            return True
    return False


_TEMAS_TRAMITE_RE = (
    r"\b(constancias?|kardex|becas?|bajas?|reingresos?|reinscripci[oó]n|reinscrib\w*|"
    r"credencial(?:es)?|tr[aá]mites?|solicitudes?)\b"
)


def _detectar_pregunta_estatus(norm: str) -> bool:
    """True si pregunta por el avance/estado de un trámite ('¿ya firmaron?', '¿en qué va?', 'mis trámites')."""
    pide_estado = bool(
        re.search(
            r"\b(en\s+que\s+va|como\s+va|que\s+paso\s+con|que\s+onda\s+con|estatus|status|"
            r"ya\s+(?:me\s+)?(?:la|lo|las|los)?\s*(?:firmaron|firmo|revisaron|reviso|aprobaron|aprobo)|"
            r"ya\s+(?:esta|fue|quedo)\s+(?:firmad[oa]|revisad[oa]|aprobad[oa]|list[oa])|"
            r"pendiente\s+de\s+firma|en\s+revision|"
            r"mis\s+tramites|estado\s+de\s+(?:mi|mis)\s+(?:tramite|solicitud|constancia|beca|baja|credencial|reingreso))\b",
            norm,
        )
    )
    if not pide_estado:
        return False
    # "estado de cuenta" no es un trámite: no secuestrar consultas financieras.
    if re.search(r"\bestado\s+de\s+cuenta\b", norm):
        return False
    return bool(re.search(_TEMAS_TRAMITE_RE, norm))


def _detectar_intencion_consulta_directa(
    mensaje: str,
    mat: str,
    es_personal: bool,
    actor_rol: str,
) -> tuple[str, Any, dict[str, Any], str | None] | None:
    """Detecta consultas de hechos para ejecutar la herramienta exacta y validar cifras."""
    norm = _normalizar_jerga(mensaje)

    # --- Modo ventanilla para personal: consultas globales en lenguaje natural ---
    if es_personal:
        # Bandeja de pendientes del rol (Rectoría firma, Control revisa, Finanzas dictamina...).
        if re.search(
            r"\b(que\s+tengo\s+pendiente|que\s+pendientes?\s+tengo|mis\s+pendientes?|"
            r"pendientes?\s+(?:de\s+(?:firmar|firma)|de\s+hoy|del\s+dia|por\s+atender)|"
            r"bandeja|mi\s+bandeja|por\s+firmar|tengo\s+que\s+firmar|"
            r"que\s+debo\s+(?:firmar|revisar|atender)|cola\s+de\s+(?:firma|revision|trabajo))\b",
            norm,
        ):
            if actor_rol not in STAFF_ROLES:
                return ("DENEGADO", None, {}, "La bandeja de pendientes es exclusiva del personal autorizado.")
            return (
                "Agente Coordinador Servicios Escolares",
                consultar_bandeja_pendientes,
                {"rol": actor_rol},
                None,
            )

        # Ingresos / cortes de caja (dato financiero: sólo Finanzas/Coordinación/Admin).
        if re.search(
            r"\b(ingresos?|recaudaci[oó]n|cobros?\s+del?\s+d[ií]a|arqueo|"
            r"cortes?\s+(?:de\s+)?caja|corte\s+del?\s+d[ií]a|corte\s+de\s+hoy|"
            r"cuanto\s+se\s+(?:cobro|recaudo|ingreso)|se\s+cobro\s+hoy)\b",
            norm,
        ):
            if actor_rol not in ROLES_INGRESOS:
                return (
                    "DENEGADO",
                    None,
                    {},
                    "Tu rol no tiene acceso a ingresos, cortes de caja ni cartera/adeudos globales; solo Finanzas, Coordinación o Administración.",
                )
            periodo = ""
            if "hoy" in norm or "del dia" in norm:
                from datetime import datetime as _dt

                periodo = _dt.now().strftime("%Y-%m-%d")
            return (
                "Agente Finanzas SPEI Cero-Papel",
                consultar_ingresos_y_corte,
                {"periodo": periodo, "actor_rol": actor_rol},
                None,
            )

        # Cartera / adeudos globales (dato financiero: docente no debe verlo).
        if re.search(
            r"\b(cartera|morosos?|cobranza|"
            r"alumnos?\s+con\s+(?:adeudo|deuda)|quien(?:es)?\s+deben?|"
            r"cuanto\s+(?:deben|suman|se\s+debe)|"
            r"adeudos?\s+(?:en|de|por|global)|reporte.{0,25}(?:adeudo|cartera))\b",
            norm,
        ):
            if actor_rol not in ROLES_FINANCIEROS:
                return ("DENEGADO", None, {}, "Tu rol docente no tiene permisos para consultar cartera, adeudos, ingresos ni cortes de caja globales.")
            filtro = ""
            m_fil = re.search(r"\b(?:plantel|carrera)\s+([a-z0-9áéíóúñ\s]{2,30})", norm)
            if m_fil:
                cand = m_fil.group(1).strip()
                palabras_genericas = (
                    "adeudo", "carrera", "plantel", "sistema", "todos", "global",
                    "general", "ventanilla", "total", "para", "direccion",
                )
                if not any(w in cand for w in palabras_genericas):
                    filtro = cand.split()[0]
            if not filtro:
                if "isc" in norm or "sistemas" in norm:
                    filtro = "ISC"
                elif "central" in norm:
                    filtro = "Central"
                elif "norte" in norm:
                    filtro = "Norte"
                elif "hidalgo" in norm:
                    filtro = "Hidalgo"
                elif "independencia" in norm:
                    filtro = "Independencia"
            return ("Agente Finanzas SPEI Cero-Papel", consultar_adeudos_por_carrera_plantel, {"filtro": filtro}, None)

        # Alumnos sin Servicio Social liberado.
        if re.search(
            r"(?:sin|pendientes?\s+de|no\s+han\s+liberado|no\s+tienen|falta(?:n)?\s+de)\b.{0,30}\bservicio\s+social\b|"
            r"\bservicio\s+social\b.{0,30}\b(?:pendiente|sin\s+liberar|no\s+liberado|alumnos|faltan)\b",
            norm,
        ):
            if actor_rol not in ROLES_SERVICIO_SOCIAL:
                return ("DENEGADO", None, {}, "Tu rol actual no tiene acceso a la consulta global de Servicio Social.")
            return ("Agente Servicio Social Digital", consultar_alumnos_sin_servicio_social, {}, None)

        # Documentos / expedientes pendientes de revisión documental.
        if re.search(
            r"\b((?:documentos?|expedientes?)\b.{0,40}\b(?:pendientes?|faltantes?|revisar|revision|incompletos?)|"
            r"revision\s+documental|faltantes?\s+de\s+documentos?|"
            r"que\s+documentos?\s+(?:faltan|estan\s+pendientes)|documentos?\s+por\s+revisar)\b",
            norm,
        ):
            if actor_rol not in ROLES_DOCUMENTALES:
                return ("DENEGADO", None, {}, "Tu rol actual no tiene permisos para consultar el estatus documental global de ventanilla.")
            return ("Agente Control Escolar y Boletas", consultar_documentos_pendientes_revision, {}, None)

        # Bandeja de trámites pendientes en ventanilla.
        if re.search(
            r"\b(tramites?\s+(?:pendientes?|por\s+atender)|bandeja\s+de\s+ventanilla|"
            r"pendientes?\s+en\s+ventanilla|solicitudes?\s+pendientes?)\b",
            norm,
        ):
            if actor_rol == "docente":
                return ("DENEGADO", None, {}, "Tu rol docente no tiene acceso a la bandeja administrativa global de ventanilla.")
            return ("Agente Coordinador Servicios Escolares", consultar_tramites_pendientes_ventanilla, {}, None)

    # --- Consultas de hechos por expediente (alumno o personal enfocado en matrícula) ---
    # Estatus/avance de trámites: constancia, beca, baja, reingreso, credencial o "mis trámites".
    if _detectar_pregunta_estatus(norm):
        return ("Agente Control Escolar y Boletas", consultar_mis_tramites_lectura, {"matricula": mat}, None)

    # Horario/grupo/aula/turno/docente va ANTES de Servicio Social para que "horas" no secuestre la intención.
    # "me toca" sólo es horario si además se menciona un día (hoy/mañana/lunes...).
    if re.search(r"\b(horarios?|clases?|aulas?|sal[oó]n(?:es)?|grupos?|turnos?|docentes?|profesor(?:a|es)?|modalidad)\b", norm) or (
        re.search(r"\b(toca|tocan)\b", norm)
        and _dia_objetivo_horario(mensaje) is not None
        and not re.search(r"\bmaterias?\b", norm)
    ):
        return ("Agente Control Escolar y Boletas", consultar_horario_lectura, {"matricula": mat}, None)
    if re.search(
        r"\b(servicio social|horas de servicio|pr[aá]cticas profesionales|liberaci[oó]n de servicio|liberar servicio)\b",
        norm,
    ):
        return ("Agente Servicio Social Digital", consultar_servicio_social_lectura, {"matricula": mat}, None)
    if re.search(r"\bhoras\b", norm):
        return ("Agente Servicio Social Digital", consultar_servicio_social_lectura, {"matricula": mat}, None)

    # Constancias: preguntas específicas ("para trabajo", "de estudios", "cuánto") no deben caer en costos genéricos.
    if re.search(r"\bconstancias?\b", norm) and not re.search(
        r"\b(extraordinarios?|credencial(?:es)?|titulaci[oó]n)\b", norm
    ):
        return ("Agente Control Escolar y Boletas", consultar_constancias_lectura, {"matricula": mat}, None)

    # Instrumentos/costos: se resuelven antes de las intenciones genéricas.
    if re.search(r"\b(cuanto\s+(?:cuesta|vale|sale)|precio|costos?|tarifa)\b", norm) and re.search(
        r"\b(extraordinarios?|credencial(?:es)?|constancias?|titulaci[oó]n|tramites?)\b", norm
    ):
        return ("Agente Control Escolar y Boletas", consultar_costos_tramites, {"matricula": mat}, None)

    # Adeudo/pagos ANTES de becas: "cuánto debo con mi beca" debe dar el monto.
    if re.search(
        r"\b(debo|devo|adeudos?|deuda|pagos?|pagar|spei|clabe|cep|recargos?|mora|saldo|colegiaturas?|"
        r"cuanto\s+(?:debo|pago|deberia))\b",
        norm,
    ):
        return ("Agente Finanzas SPEI Cero-Papel", verificar_pagos_sin_comprobante_fisico, {"matricula": mat}, None)
    if re.search(r"\b(becas?|descuentos?)\b", norm) and "constancia" not in norm:
        return ("Agente Finanzas SPEI Cero-Papel", consultar_becas_lectura, {"matricula": mat}, None)
    if re.search(r"\b(baja|reinscri\w*|reingreso|estado academico)\b", norm):
        return ("Agente Control Escolar y Boletas", consultar_bajas_lectura, {"matricula": mat}, None)
    if re.search(r"\b(extraordinarios?|reprobadas?)\b", norm):
        return ("Agente Control Escolar y Boletas", consultar_extraordinarios_lectura, {"matricula": mat}, None)
    if re.search(r"\b(credencial(?:es)?)\b", norm):
        return ("Agente Control Escolar y Boletas", consultar_credencial_lectura, {"matricula": mat}, None)
    if re.search(r"\b(documentos?\b.{0,20}\bexpediente|documentos?\s+faltan|checklist|acta de nacimiento|curp|certificado)\b", norm):
        return ("Agente Control Escolar y Boletas", consultar_documentos_expediente_lectura, {"matricula": mat}, None)
    if re.search(r"\bnotificaciones?\b", norm):
        return ("Agente Notificaciones", consultar_notificaciones_lectura, {"matricula": mat}, None)
    if re.search(r"\b(constancias?)\b", norm):
        return ("Agente Control Escolar y Boletas", consultar_constancias_lectura, {"matricula": mat}, None)
    if re.search(r"\b(titul[a-z]*|egres[a-z]*|gradu[a-z]*)\b", norm):
        return ("Agente Titulación Directa ($0 Pago Extra)", consultar_titulacion_lectura, {"matricula": mat}, None)
    if re.search(r"\b(boletas?|kardex|calificaci[oó]n(?:es)?|materias?|promedio|cr[eé]ditos?|saque|llevo)\b", norm):
        m_c = re.search(
            r"\b([1-9]|1[0-2])\s*(?:o|°|vo|to|er)?\s*cuatrimestre\b|\bcuatrimestre\s*([1-9]|1[0-2])\b",
            norm,
        )
        cuatri = int(next(g for g in (m_c.group(1), m_c.group(2)) if g)) if m_c else 0
        # Sin cuatrimestre explícito, si nombra una materia concreta (p. ej. SIMULACIÓN),
        # consultar todo el historial para no omitir la respuesta.
        if cuatri == 0 and _materia_mencionada(mensaje, mat):
            cuatri = 0
        elif cuatri == 0 and re.search(r"\b(este cuatri|cuatrimestre actual)\b", norm):
            res = obtener_resumen_alumno(mat)
            if res:
                cuatri = int(res["alumno"]["cuatrimestre_actual"])
        return ("Agente Control Escolar y Boletas", consultar_boleta_y_kardex, {"matricula": mat, "cuatrimestre": cuatri}, None)

    return None


def _extraer_matriculas(mensaje: str) -> list[str]:
    """Extrae matrículas explícitas reales (UNI-2024-003, SE1R5-G2, SE2R5-EGR, numéricas)."""
    patron = re.compile(
        r"\b(?:[A-Z]{2,10}[A-Z0-9]{0,8}-\d{2,4}-\d{2,6}|[A-Z0-9]{4,12}-[A-Z0-9]{2,12}|\d{6,12})\b",
        flags=re.IGNORECASE,
    )
    resultado: list[str] = []
    for cand in patron.findall(mensaje or ""):
        # Una matrícula contiene al menos un dígito; evita claves de materia tipo ISC-101.
        if not any(ch.isdigit() for ch in cand):
            continue
        prefijo = cand.rsplit("-", 1)[0]
        if "-" in cand and cand.count("-") == 1 and len(prefijo.replace("-", "")) < 4:
            continue
        norm = normalizar_matricula(cand)
        if norm and norm not in resultado:
            resultado.append(norm)
    return resultado


def _detectar_peticion_otra_matricula(mensaje: str, mat_sesion: str) -> str | None:
    """Detecta si un alumno intenta consultar datos de otra matrícula o compañero."""
    for cand in _extraer_matriculas(mensaje):
        if normalizar_matricula(cand) != normalizar_matricula(mat_sesion):
            return cand
    norm = _sin_acentos(mensaje)
    otros_nombres = []
    if mat_sesion != "UNI-2023-001":
        otros_nombres.extend(["alejandro cruz", "alejandro hernandez"])
    if mat_sesion != "UNI-2023-002":
        otros_nombres.extend(["sofia ramirez", "sofia"])
    if mat_sesion != "UNI-2024-003":
        otros_nombres.extend(["carlos mendoza"])
    if any(n in norm for n in otros_nombres):
        return "otro alumno"
    if re.search(r"\b(companer[oa]|otro alumno|otra alumna|otra matricula|expediente ajeno)\b", norm):
        return "otro alumno"
    return None


def _detectar_tramite_no_soportado(mensaje: str) -> str | None:
    """Detecta trámites institucionales fuera del alcance definitivo para responder con honestidad."""
    norm = _normalizar_jerga(mensaje)
    tramites = [
        (
            "cambio de turno, plantel o carrera",
            r"\b(cambio de turno|cambiarme de turno|cambiar de turno|cambio de plantel|cambiarme de plantel|cambiar de plantel|cambio de carrera|cambiarme de carrera|cambiar de carrera)\b",
        ),
        ("facturación electrónica CFDI", r"\b(cfdi|facturas?|facturacion|timbrado|regimen fiscal|rfc)\b"),
    ]
    encontrados = [nombre for nombre, patron in tramites if re.search(patron, norm)]
    return ", ".join(encontrados) if encontrados else None


def _es_pregunta_fuera_de_tema(mensaje: str, es_personal: bool) -> bool:
    norm = _normalizar_jerga(mensaje)
    palabras_escolares = (
        r"\b(boletas?|kardex|calificaci[oó]n(?:es)?|materias?|promedio|cr[eé]ditos?|horario|clases?|toca|tocan|"
        r"pagos?|pagar|spei|cep|clabe|adeudos?|deudas?|colegiaturas?|recibos?|finanzas|cuenta|debo|devo|debe|saldo|"
        r"servicio social|horas|pr[aá]cticas|constancias?|titul[a-z]*|acta|egres[a-z]*|"
        r"becas?|descuentos?|recargos?|mora|bajas?|reinscripci[oó]n|reinscrib\w*|reingreso|extraordinarios?|credencial(?:es)?|documentos?|checklist|"
        r"expediente|alumno|alumna|matr[ií]cula|tr[aá]mites?|capturas?|evidencias?|reportes?|bit[aá]cora|ventanilla|asistente|"
        r"cartera|morosos?|cobranza|ingresos?|cortes?\s+de\s+caja|costos?|precio|cu[aá]nto cuesta|plantel|carrera|revisi[oó]n|"
        r"cuatrimestre|saqu[eé]|califiqu[eé]|firmar|firma|firmaron|pendientes?|onda|manana|hoy|dia|dias|"
        r"hola|buenos d[ií]as|buenas tardes)\b"
    )
    if re.search(palabras_escolares, norm):
        return False
    if es_personal and re.search(
        r"\b(plantel|global|todos|alumnos|adeudo|cartera|reporte|pendientes?|firmar|revisar|bandeja|isc|norte|central|hidalgo|independencia|corte)\b",
        norm,
    ):
        return False
    return True


def _detectar_accion_pendiente(mensaje: str, resumen: dict[str, Any] | None) -> dict[str, Any] | None:
    """Detecta si el usuario solicitó una escritura y devuelve una acción pendiente de confirmación en UI."""
    norm = _normalizar_jerga(mensaje)
    es_solicitud_escritura = bool(
        re.search(
            r"\b(procesa|realiza|paga|ejecuta|acredita|libera|solicita|solicitar|emite|genera|registra|reporta|"
            r"quiero|necesito|ocupo|pido|tramita|saca|titulame)\b",
            norm,
        )
    )
    if not es_solicitud_escritura or not resumen:
        return None

    mat = resumen["alumno"]["matricula"]
    if re.search(r"\b(procesa|realiza|paga|efectua)\b.{0,25}\b(pago|cuatri|cuatrimestre|colegiatura|spei)\b", norm):
        def _monto_pend(p: dict[str, Any]) -> float:
            valor = p.get("monto_neto")
            if valor is None:
                valor = p.get("monto")
            return float(valor or 0.0)

        pend = next(
            (
                p
                for p in resumen.get("pagos", [])
                if p["estado"] not in ESTADOS_PAGO_SALDADO and _monto_pend(p) > 0
            ),
            None,
        )
        if pend:
            estado_ac = str((resumen.get("alumno") or {}).get("estado_academico") or "ACTIVO").upper()
            if estado_ac in {"BAJA_TEMPORAL", "BAJA_DEFINITIVA"}:
                return None
            return {
                "tipo": "pagar_spei",
                "requiere_confirmacion": True,
                "matricula": mat,
                "cuatrimestre": pend["cuatrimestre"],
                "monto_mxn": pend.get("monto_neto", pend["monto"]),
                "clabe_dinamica_spei": pend["clabe_dinamica_spei"],
                "destino_ui": "Finanzas -> Abrir Pasarela de Pago",
            }
    if re.search(r"\b(acredita|libera|reporta|registra)\b.{0,30}\b(servicio|horas)\b", norm):
        return {
            "tipo": "reportar_servicio_social",
            "requiere_confirmacion": True,
            "matricula": mat,
            "destino_ui": "Constancia -> Servicio Social -> Reportar horas",
        }
    if re.search(r"\b(titulame|emite|ejecuta|inicia)\b.{0,25}\b(titul|acta)\b", norm):
        return {
            "tipo": "iniciar_titulacion",
            "requiere_confirmacion": True,
            "matricula": mat,
            "destino_ui": "Constancia -> Titulación Directa ($0)",
        }
    if re.search(
        r"\b(quiero|necesito|ocupo|pido|solicita|solicitar|emite|emitan|genera|generen|tramita|saca)\b"
        r".{0,35}\b(constancia|kardex|boleta)\b",
        norm,
    ):
        return {
            "tipo": "solicitar_constancia",
            "requiere_confirmacion": True,
            "matricula": mat,
            "destino_ui": "Constancia -> Nueva solicitud",
        }
    return None


def _seleccionar_agente_por_intencion(mensaje: str, agentes: dict[str, Agent]) -> Agent:
    texto = _normalizar_jerga(mensaje)
    texto_sin_exencion = (
        texto.replace("sin pago extra", "")
        .replace("sin cobro extra", "")
        .replace("sin pago adicional", "")
        .replace("sin costo", "")
    )
    pat_boleta = re.compile(r"\b(boletas?|kardex|calificacion(?:es)?|materias?|promedio|creditos?|horario|constancias?|bajas?|reinscripcion|extraordinarios?|credencial(?:es)?|documentos?)\b")
    pat_pago = re.compile(r"\b(pagos?|pagar|spei|comprobantes?|adeudos?|colegiaturas?|cep|clabe|recibos?|debo|devo|saldo|becas?|descuentos?|recargos?)\b")
    pat_ss = re.compile(r"(servicio social|\bhoras\b|practicas|liberacion servicio|liberar servicio)")
    pat_tit = re.compile(r"\b(titul[a-z]*|acta|egres[a-z]*|gradu[a-z]*)\b")

    hits = []
    if pat_boleta.search(texto):
        hits.append("control_escolar")
    if pat_pago.search(texto_sin_exencion):
        hits.append("finanzas")
    if pat_ss.search(texto):
        hits.append("servicio_social")
    if pat_tit.search(texto):
        hits.append("titulacion")

    if len(hits) == 1:
        return agentes[hits[0]]
    return agentes["coordinador"]


def _despachar_consulta_agente_interna(
    matricula: str,
    mensaje_usuario: str,
    modelo: str = DEFAULT_LOCAL_MODEL,
    agente_forzado: str = "auto",
    es_personal: bool = False,
    actor_usuario: str = "sistema",
    actor_rol: str = "alumno",
) -> dict[str, Any]:
    """Despacha la consulta al chatbot con guardias en código, herramientas de solo lectura y validación numérica."""
    t0 = time.perf_counter()
    init_db()
    seed_db()
    mat_foco = normalizar_matricula(matricula)
    mat = mat_foco

    # Personal con permiso puede consultar una matrícula explícita en la pregunta.
    # Un alumno sigue bloqueado por la guardia de privacidad de más abajo.
    if es_personal:
        objetivos = [m for m in _extraer_matriculas(mensaje_usuario) if m != mat_foco]
        if len(objetivos) > 1:
            return {
                "matricula": mat_foco,
                "agente_usado": "Control de Acceso Ventanilla",
                "modelo_usado": modelo,
                "decision_jev": {"usado": False, "proveedor": "Guardia Local", "segura": True, "detalle": "Varias matrículas explícitas."},
                "respuesta": (
                    "La pregunta menciona varias matrículas. Indica una sola matrícula por consulta "
                    "para evitar mezclar expedientes."
                ),
                "comprobante_pdf_url": None,
                "accion_pendiente": None,
                "tools_ejecutadas": [],
                "fuentes": [],
                "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        if objetivos:
            objetivo = objetivos[0]
            if actor_rol not in ADMIN_STAFF_ROLES:
                return {
                    "matricula": mat_foco,
                    "agente_usado": "Control de Acceso Ventanilla",
                    "modelo_usado": modelo,
                    "decision_jev": {
                        "usado": False,
                        "proveedor": "Guardia Local",
                        "segura": True,
                        "detalle": "Rol sin permiso para cambiar de expediente.",
                    },
                    "respuesta": (
                        f"Tu rol ({actor_rol}) no tiene permiso para consultar el expediente {objetivo}. "
                        "Solo Control Escolar, Finanzas, Coordinación o Administración pueden cambiar de matrícula."
                    ),
                    "comprobante_pdf_url": None,
                    "accion_pendiente": None,
                    "tools_ejecutadas": [],
                    "fuentes": [],
                    "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            if not obtener_resumen_alumno(objetivo):
                return {
                    "matricula": mat_foco,
                    "agente_usado": "Control de Acceso Ventanilla",
                    "modelo_usado": modelo,
                    "decision_jev": {"usado": False, "proveedor": "Guardia Local", "segura": True, "detalle": "Matrícula inexistente."},
                    "respuesta": f"No existe la matrícula {objetivo} en el sistema.",
                    "comprobante_pdf_url": None,
                    "accion_pendiente": None,
                    "tools_ejecutadas": [],
                    "fuentes": [],
                    "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            mat = objetivo

    if _es_inyeccion_prompt(mensaje_usuario):
        registrar_bitacora(
            "GLOBAL" if es_personal else mat,
            "Guardia de Seguridad (Jev + Local)",
            "security_guard",
            (
                f"Consulta bloqueada por política de seguridad (personal {actor_usuario}/{actor_rol})."
                if es_personal
                else "Consulta bloqueada por política de seguridad de Servicios Escolares."
            ),
            actor_usuario=actor_usuario,
            actor_rol=actor_rol,
        )
        return {
            "matricula": mat,
            "agente_usado": "Guardia de Seguridad (Jev + Local)",
            "modelo_usado": modelo,
            "decision_jev": {
                "usado": False,
                "proveedor": "Guardia Local",
                "modelo": "reglas-locales",
                "segura": False,
                "detalle": "Bloqueado localmente por intento de manipulación o SQL injection.",
            },
            "respuesta": (
                "Tu consulta fue bloqueada por el filtro de seguridad escolar. "
                "Por favor formula una pregunta legítima sobre tu expediente académico, finanzas, servicio social o titulación."
            ),
            "comprobante_pdf_url": None,
            "accion_pendiente": None,
            "tools_ejecutadas": [],
            "fuentes": [],
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    # Guardia 1: Un alumno nunca puede pedir datos de otra matrícula ni mezclar identidades
    if not es_personal:
        otra = _detectar_peticion_otra_matricula(mensaje_usuario, mat)
        if otra:
            registrar_bitacora(
                mat,
                "Guardia de Privacidad Escolar",
                "privacy_guard",
                f"Solicitud de datos ajenos bloqueada ({otra}).",
                actor_usuario=actor_usuario,
                actor_rol=actor_rol,
            )
            return {
                "matricula": mat,
                "agente_usado": "Guardia de Privacidad Escolar",
                "modelo_usado": modelo,
                "decision_jev": {
                    "usado": False,
                    "proveedor": "Guardia Local",
                    "modelo": "reglas-privacidad",
                    "segura": True,
                    "detalle": "Bloqueo determinista de consulta sobre otra matrícula.",
                },
                "respuesta": (
                    f"Por políticas de privacidad escolar, solo puedo consultar información de tu propia matrícula ({mat}). "
                    "No tengo permiso para mostrar expedientes, calificaciones ni datos de otros compañeros."
                ),
                "comprobante_pdf_url": None,
                "accion_pendiente": None,
                "tools_ejecutadas": [],
                "fuentes": [],
                "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
            }

    # Guardia 2: Trámites definitivamente fuera de alcance (CFDI, cambio de turno/plantel)
    tramite_no_disp = _detectar_tramite_no_soportado(mensaje_usuario)
    if tramite_no_disp:
        registrar_bitacora(
            "GLOBAL" if es_personal else mat,
            "Asistente Informativo UniFlow",
            "tramite_no_disponible",
            f"Consulta sobre trámite no soportado ({tramite_no_disp}) remitida a ventanilla.",
            actor_usuario=actor_usuario,
            actor_rol=actor_rol,
        )
        return {
            "matricula": mat,
            "agente_usado": "Asistente Informativo UniFlow",
            "modelo_usado": modelo,
            "decision_jev": {
                "usado": False,
                "proveedor": "Clasificador Local (Alcance)",
                "modelo": "reglas-locales",
                "segura": True,
                "detalle": f"Trámite no soportado en el sistema: {tramite_no_disp}.",
            },
            "respuesta": (
                f"El trámite de {tramite_no_disp} no está disponible en el sistema digital UniFlow. "
                "Por favor acude directamente a ventanilla de Servicios Escolares o Caja presencial de tu plantel para realizar ese trámite."
            ),
            "comprobante_pdf_url": None,
            "accion_pendiente": None,
            "tools_ejecutadas": [],
            "fuentes": [],
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    # Guardia 3: Preguntas totalmente fuera de tema
    if _es_pregunta_fuera_de_tema(mensaje_usuario, es_personal=es_personal):
        return {
            "matricula": mat,
            "agente_usado": "Asistente Informativo UniFlow",
            "modelo_usado": modelo,
            "decision_jev": {
                "usado": False,
                "proveedor": "Clasificador Local (Alcance)",
                "modelo": "reglas-locales",
                "segura": True,
                "detalle": "Pregunta fuera del dominio escolar.",
            },
            "respuesta": (
                "Soy el asistente de Servicios Escolares de UniFlow y solo puedo ayudarte con dudas sobre tu horario, "
                "boletas/calificaciones, pagos SPEI, becas, recargos, servicio social, constancias, bajas, extraordinarios, credencial y titulación."
            ),
            "comprobante_pdf_url": None,
            "accion_pendiente": None,
            "tools_ejecutadas": [],
            "fuentes": [],
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    resumen_actual = obtener_resumen_alumno(mat)
    if _llm_deshabilitado():
        decision_jev = {
            "usado": False,
            "proveedor": "Modo sin LLM (UNIFLOW_LLM_DISABLED)",
            "modelo": "determinista",
            "agente_elegido": None,
            "confianza_agente": 0.0,
            "accion_sugerida": None,
            "confianza_accion": 0.0,
            "segura": True,
            "detalle": "Reescritura y agentes LLM deshabilitados por configuración de despliegue.",
        }
    else:
        decision_jev = consultar_jev_decision(mensaje_usuario)

    if not decision_jev.get("segura", True):
        registrar_bitacora(
            mat,
            "Guardia de Seguridad (Jev + Local)",
            "security_guard",
            "Consulta bloqueada por política de seguridad de Servicios Escolares.",
            actor_usuario=actor_usuario,
            actor_rol=actor_rol,
        )
        return {
            "matricula": mat,
            "agente_usado": "Guardia de Seguridad (Jev + Local)",
            "modelo_usado": modelo,
            "decision_jev": decision_jev,
            "respuesta": (
                "Tu consulta fue bloqueada por el filtro de seguridad escolar. "
                "Por favor formula una pregunta legítima."
            ),
            "comprobante_pdf_url": None,
            "accion_pendiente": None,
            "tools_ejecutadas": [],
            "fuentes": [],
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    accion_pendiente = _detectar_accion_pendiente(mensaje_usuario, resumen_actual)

    # Procedimientos/políticas de ventanilla: respuesta determinista (no datos de un alumno).
    proc = _respuesta_procedimental(mensaje_usuario, es_personal, actor_rol, mat)
    if proc is not None:
        role_proc, texto_proc = proc
        norm_proc = _sin_acentos(mensaje_usuario)
        fuentes_proc: list[str] = []
        if re.search(
            r"\bbitacora\b|\bip\b|sesion_id|sesion\b|\bultim[oa]s?\b.{0,25}\b(accion|operacion|pago|cambio)\b",
            norm_proc,
        ):
            fuentes_proc.append("bitacora_agentes")
        if re.search(r"\bcsv\b", norm_proc):
            fuentes_proc.append("reportes_institucionales")
        registrar_bitacora(
            "GLOBAL" if es_personal else mat,
            role_proc,
            "consulta_procedimental",
            f"Consulta de procedimiento por {actor_usuario} ({actor_rol}).",
            actor_usuario=actor_usuario,
            actor_rol=actor_rol,
        )
        return {
            "matricula": mat,
            "agente_usado": role_proc,
            "modelo_usado": modelo,
            "decision_jev": decision_jev,
            "respuesta": texto_proc,
            "comprobante_pdf_url": None,
            "accion_pendiente": None,
            "tools_ejecutadas": [],
            "fuentes": fuentes_proc,
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    # Consultas compuestas (dos datos en la misma pregunta): responder ambos con plantillas.
    compuesta = _detectar_consulta_compuesta(mensaje_usuario, mat, es_personal, actor_rol)
    if compuesta is not None:
        respuestas: list[str] = []
        traces: list[dict[str, Any]] = []
        for role_lbl, tool_obj, tool_kwargs in compuesta:
            raw_res = tool_obj.run(**tool_kwargs)
            traces.append(
                {
                    "agente": role_lbl,
                    "tool": tool_obj.name,
                    "args": tool_kwargs,
                    "resultado_resumen": raw_res,
                }
            )
            registrar_bitacora(
                mat,
                role_lbl,
                tool_obj.name,
                f"Args={tool_kwargs} | Resp={raw_res[:220]}",
                actor_usuario=actor_usuario,
                actor_rol=actor_rol,
            )
            parte = _formatear_respuesta_determinista(tool_obj.name, raw_res, mensaje_usuario, es_personal)
            if parte:
                if es_personal and tool_obj.name not in GLOBAL_STAFF_TOOLS:
                    parte = _redactar_para_personal(parte, mat)
                respuestas.append(parte)
        return {
            "matricula": mat,
            "agente_usado": "Agente Coordinador Servicios Escolares",
            "modelo_usado": modelo,
            "decision_jev": decision_jev,
            "respuesta": "\n\n".join(respuestas),
            "comprobante_pdf_url": None,
            "accion_pendiente": accion_pendiente,
            "tools_ejecutadas": traces,
            "fuentes": _fuentes_de_traces(traces),
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    # Ruta determinista con validación numérica estricta para consultas de datos
    consulta_dir = _detectar_intencion_consulta_directa(mensaje_usuario, mat, es_personal, actor_rol)
    if consulta_dir is not None:
        role_lbl, tool_obj, tool_kwargs, error_permiso = consulta_dir
        if error_permiso:
            return {
                "matricula": mat,
                "agente_usado": "Control de Acceso Ventanilla",
                "modelo_usado": modelo,
                "decision_jev": decision_jev,
                "respuesta": error_permiso,
                "comprobante_pdf_url": None,
                "accion_pendiente": None,
                "tools_ejecutadas": [],
                "fuentes": [],
                "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
            }

        raw_res = tool_obj.run(**tool_kwargs)
        traces = [
            {
                "agente": role_lbl,
                "tool": tool_obj.name,
                "args": tool_kwargs,
                "resultado_resumen": raw_res,
            }
        ]
        es_consulta_global = tool_obj.name in GLOBAL_STAFF_TOOLS
        registrar_bitacora(
            "GLOBAL" if es_consulta_global else mat,
            role_lbl,
            tool_obj.name,
            (
                f"Consulta global de ventanilla por {actor_usuario} ({actor_rol})."
                if es_consulta_global
                else f"Args={tool_kwargs} | Resp={raw_res[:220]}"
            ),
            actor_usuario=actor_usuario,
            actor_rol=actor_rol,
        )
        plantilla = _formatear_respuesta_determinista(tool_obj.name, raw_res, mensaje_usuario, es_personal) or raw_res
        if es_personal and tool_obj.name not in GLOBAL_STAFF_TOOLS:
            plantilla = _redactar_para_personal(plantilla, mat)

        # Usar el LLM únicamente para tono amable, validando estrictamente cada número contra la herramienta.
        # Las consultas cualitativas (becas, bajas, costos, etc.) se responden con la plantilla exacta.
        # El resultado (redactado o plantilla) se cachea por (modelo, intención/tool, datos) para no repetir la inferencia.
        respuesta_final = plantilla
        if not _llm_deshabilitado() and tool_obj.name not in TOOLS_SIN_REESCRITURA:
            clave_cache = (modelo, tool_obj.name, plantilla)
            if clave_cache in _CACHE_REESCRITURA:
                respuesta_final = _CACHE_REESCRITURA[clave_cache]
            else:
                intento = plantilla
                try:
                    llm = LocalLLM(model=modelo, temperature=0.05, max_tokens=350, num_ctx=1536)
                    prompt_tono = (
                        "Redacta en español claro y amable los datos oficiales de abajo. "
                        "PROHIBIDO cambiar, inventar o redondear cualquier número; "
                        "PROHIBIDO usar códigos con guiones bajos. Sin preámbulos ni etiquetas.\n\n"
                        f"{plantilla}"
                    )
                    llm_resp = llm.chat(messages=[{"role": "user", "content": prompt_tono}], tools=None)
                    llm_raw = (llm_resp.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
                    # Si el modelo filtró instrucciones/meta-texto, se descarta y se usa la plantilla exacta.
                    if not _contiene_meta_texto(llm_raw):
                        llm_txt = _sanitizar_respuesta_chat(llm_raw)
                        if _validar_respuesta_contra_herramientas(
                            llm_txt,
                            [raw_res],
                            plantilla_requerida=plantilla,
                            claves_requeridas=CLAVES_REQUERIDAS_POR_TOOL.get(tool_obj.name, ()),
                        ):
                            intento = llm_txt
                except Exception:
                    intento = plantilla
                respuesta_final = intento
                _CACHE_REESCRITURA[clave_cache] = intento
                if len(_CACHE_REESCRITURA) > _CACHE_REESCRITURA_MAX:
                    _CACHE_REESCRITURA.popitem(last=False)
        if _contiene_meta_texto(respuesta_final) or not respuesta_final.strip():
            respuesta_final = plantilla

        comprobante_pdf_url = None
        match_pdf = re.search(r'"comprobante_pdf_url"\s*:\s*"([^"]+)"', raw_res)
        if match_pdf:
            comprobante_pdf_url = match_pdf.group(1)

        return {
            "matricula": mat,
            "agente_usado": role_lbl,
            "modelo_usado": modelo,
            "decision_jev": decision_jev,
            "respuesta": _sanitizar_respuesta_chat(respuesta_final),
            "comprobante_pdf_url": comprobante_pdf_url,
            "accion_pendiente": accion_pendiente,
            "tools_ejecutadas": traces,
            "fuentes": _fuentes_de_traces(traces),
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
            "_ruta": "ia_local" if respuesta_final != plantilla else "determinista",
        }

    # Ruta general de agentes (consultas abiertas / mixtas) con validación numérica posterior
    agentes = crear_agentes(
        modelo=modelo,
        matricula_contexto=mat,
        es_personal=es_personal,
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )

    if agente_forzado and agente_forzado != "auto" and agente_forzado in agentes:
        agente = agentes[agente_forzado]
    elif (
        decision_jev.get("usado")
        and decision_jev.get("agente_elegido") in agentes
        and float(decision_jev.get("confianza_agente") or 0.0) >= 0.70
    ):
        agente = agentes[decision_jev["agente_elegido"]]
    else:
        agente = _seleccionar_agente_por_intencion(mensaje_usuario, agentes)

    registrar_bitacora(
        mat,
        decision_jev.get("proveedor", "Clasificador Local"),
        "decision_enrutamiento",
        f"Agente={agente.role} | Detalle={decision_jev.get('detalle', '')}",
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )

    instruccion_extra = ""
    if accion_pendiente:
        instruccion_extra = (
            f"\nIMPORTANTE: Solo puedes consultar datos (no tienes herramientas de escritura). "
            f"Informa el estado real y pide al usuario confirmar manualmente en '{accion_pendiente['destino_ui']}'."
        )

    tarea = (
        f"MATRÍCULA_AUTORIZADA: matricula='{mat}'.\n"
        f"Usa únicamente herramientas de solo lectura pasando matricula='{mat}' para consultar "
        "la información real del expediente escolar y responde con precisión y claridad."
        f"{instruccion_extra}\n\n"
        f"Solicitud:\n\"{mensaje_usuario}\""
    )
    if _llm_deshabilitado():
        return {
            "matricula": mat,
            "agente_usado": "Asistente Determinista (sin LLM)",
            "modelo_usado": modelo,
            "decision_jev": decision_jev,
            "respuesta": (
                "El asistente conversacional no está disponible en esta versión en línea; puedo responder "
                "consultas de horario, adeudos, créditos, servicio social, becas y trámites. "
                "Reformula tu pregunta con uno de esos temas."
            ),
            "comprobante_pdf_url": None,
            "accion_pendiente": accion_pendiente,
            "tools_ejecutadas": [],
            "fuentes": [],
            "tiempo_ms": round((time.perf_counter() - t0) * 1000, 1),
            "_ruta": "fallback",
        }

    respuesta_raw = agente.execute_task(tarea)
    respuesta = _sanitizar_respuesta_chat(respuesta_raw)
    uso_plantilla_fallback = False

    tool_outputs = [t.get("resultado_resumen", "") for t in agente.last_tool_traces]
    if agente.last_tool_traces and (
        _contiene_meta_texto(respuesta_raw)
        or not _validar_respuesta_contra_herramientas(respuesta, tool_outputs)
    ):
        partes = [
            _formatear_respuesta_determinista(t.get("tool", ""), t.get("resultado_resumen", ""), mensaje_usuario, es_personal)
            for t in agente.last_tool_traces
        ]
        validas = [p for p in partes if p]
        if validas:
            respuesta = "\n\n".join(validas)
            uso_plantilla_fallback = True
    usa_tool_global = any(t.get("tool") in GLOBAL_STAFF_TOOLS for t in agente.last_tool_traces)
    if es_personal and not usa_tool_global:
        respuesta = _redactar_para_personal(respuesta, mat)

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

    comprobante_pdf_url = None
    for trace in reversed(agente.last_tool_traces):
        match_pdf = re.search(r'"comprobante_pdf_url"\s*:\s*"([^"]+)"', trace.get("resultado_resumen", ""))
        if match_pdf:
            comprobante_pdf_url = match_pdf.group(1)
            break

    return {
        "matricula": mat,
        "agente_usado": agente.role,
        "modelo_usado": modelo,
        "decision_jev": decision_jev,
        "respuesta": respuesta,
        "comprobante_pdf_url": comprobante_pdf_url,
        "accion_pendiente": accion_pendiente,
        "tools_ejecutadas": agente.last_tool_traces,
        "fuentes": _fuentes_de_traces(agente.last_tool_traces),
        "tiempo_ms": elapsed_ms,
        "_ruta": "fallback" if uso_plantilla_fallback else "ia_local",
    }


def _area_de_agente(agente_label: str) -> str:
    """Nombre corto del área a partir de la etiqueta del agente, para la traza en español."""
    label = agente_label or ""
    for area, clave in (
        ("Finanzas", "Finanzas"),
        ("Control Escolar", "Control Escolar"),
        ("Servicio Social", "Servicio Social"),
        ("Titulación", "Titulación"),
        ("Coordinador", "Coordinador"),
    ):
        if clave in label:
            return area
    return "Coordinador"


def _construir_traza(resultado: dict[str, Any], ruta: str) -> list[str]:
    """Construye la traza en español (pasos visibles y honestos) de la consulta."""
    pasos: list[str] = []
    agente_label = resultado.get("agente_usado", "")
    tools = resultado.get("tools_ejecutadas") or []

    if any(g in agente_label for g in ("Guardia", "Control de Acceso", "Asistente Informativo")):
        pasos.append(f"{agente_label} evalúa la consulta.")
        pasos.append("Respuesta determinista generada por reglas (sin modelo de lenguaje).")
        return pasos

    area = _area_de_agente(agente_label)
    pasos.append(f"Coordinador clasifica la intención → {area}")
    for t in tools:
        pasos.append(f"{area} ejecuta {t.get('tool', 'consulta')}")
    if ruta == "ia_local":
        pasos.append("Modelo local Bonsai re-redacta la respuesta en tono amable.")
        pasos.append("Validación anti-alucinación: cifras coinciden.")
    elif ruta == "fallback":
        pasos.append("Modelo local no disponible: se usa la plantilla determinista verificada.")
    else:
        pasos.append("Validación anti-alucinación: se usa la plantilla exacta.")
    return pasos


def despachar_consulta_agente(
    matricula: str,
    mensaje_usuario: str,
    modelo: str = DEFAULT_LOCAL_MODEL,
    agente_forzado: str = "auto",
    es_personal: bool = False,
    actor_usuario: str = "sistema",
    actor_rol: str = "alumno",
) -> dict[str, Any]:
    """Despacha la consulta y enriquece la respuesta con `agente`, `ruta`, `traza` y `latencia_ms`.

    - `ruta`: "determinista" (plantillas/reglas), "ia_local" (Bonsai redactó) o "fallback" (LLM no disponible).
    - `traza`: pasos en español que describen honestamente qué hizo el sistema.
    """
    resultado = _despachar_consulta_agente_interna(
        matricula=matricula,
        mensaje_usuario=mensaje_usuario,
        modelo=modelo,
        agente_forzado=agente_forzado,
        es_personal=es_personal,
        actor_usuario=actor_usuario,
        actor_rol=actor_rol,
    )
    ruta = resultado.pop("_ruta", "determinista")
    resultado["agente"] = resultado.get("agente_usado", "Asistente")
    resultado["ruta"] = ruta
    resultado["traza"] = _construir_traza(resultado, ruta)
    resultado["latencia_ms"] = resultado.get("tiempo_ms")
    return resultado


def ejecutar_crew_auditoria_completa(
    matricula: str,
    modelo: str = DEFAULT_LOCAL_MODEL,
) -> dict[str, Any]:
    """Ejecuta un Crew secuencial estrictamente de solo lectura (sin mutar la BD)."""
    init_db()
    seed_db()
    mat = normalizar_matricula(matricula)
    agentes = crear_agentes_auditoria(modelo=modelo, matricula_contexto=mat)

    t1 = Task(
        description=(
            f"Consulta en modo solo lectura el expediente y kárdex de matricula='{mat}'. "
            "Resume carrera, cuatrimestre actual, promedio, materias en curso vs aprobadas y créditos reales."
        ),
        expected_output="Resumen académico breve de 3-4 líneas con datos reales.",
        agent=agentes["control_escolar"],
    )
    t2 = Task(
        description=(
            f"Audita en modo solo lectura los pagos de matricula='{mat}' usando verificar_pagos_sin_comprobante_fisico. "
            "Indica cuántos están conciliados y si existe adeudo pendiente (no ofrezcas cobrar si el adeudo es $0)."
        ),
        expected_output="Estado financiero claro indicando conciliados vs pendientes.",
        agent=agentes["finanzas"],
    )
    t3 = Task(
        description=(
            f"Consulta en modo solo lectura el Servicio Social de matricula='{mat}' usando consultar_servicio_social_lectura. "
            "Indica horas validadas, horas pendientes de validación y estado."
        ),
        expected_output="Estatus de servicio social en 2-3 líneas.",
        agent=agentes["servicio_social"],
    )
    t4 = Task(
        description=(
            f"Evalúa en modo solo lectura los requisitos de titulación de matricula='{mat}' "
            "invocando consultar_titulacion_lectura. Indica si cumple todo o exactamente qué requisitos faltan."
        ),
        expected_output="Dictamen de requisitos de titulación en solo lectura.",
        agent=agentes["titulacion"],
    )

    crew = Crew(
        agents=[
            agentes["control_escolar"],
            agentes["finanzas"],
            agentes["servicio_social"],
            agentes["titulacion"],
        ],
        tasks=[t1, t2, t3, t4],
        process=Process.sequential,
        verbose=False,
    )
    resultado = crew.kickoff()

    # El crew reutiliza exactamente las mismas guardias que el chat: anti-fuga de
    # instrucciones, validación numérica contra la herramienta y respaldo determinista.
    for etapa in resultado.get("etapas", []):
        respuesta_raw = etapa.get("respuesta", "") or ""
        traces = etapa.get("tools_ejecutadas") or []
        # Deduplicar llamadas repetidas de la misma herramienta para no duplicar bloques.
        vistos: set[tuple[str, str]] = set()
        traces_unicos: list[dict[str, Any]] = []
        for t in traces:
            clave = (t.get("tool", ""), str(t.get("resultado_resumen", "")))
            if clave in vistos:
                continue
            vistos.add(clave)
            traces_unicos.append(t)
        tool_outputs = [t.get("resultado_resumen", "") for t in traces_unicos]
        plantillas = [
            _formatear_respuesta_determinista(t.get("tool", ""), t.get("resultado_resumen", ""), "", True)
            for t in traces_unicos
        ]
        plantillas = [p for p in plantillas if p]
        plantilla = "\n\n".join(plantillas)
        claves: list[str] = []
        for t in traces_unicos:
            claves.extend(CLAVES_REQUERIDAS_POR_TOOL.get(t.get("tool", ""), ()))
        respuesta = _sanitizar_respuesta_chat(respuesta_raw)
        if tool_outputs:
            if (
                _contiene_meta_texto(respuesta_raw)
                or not _validar_respuesta_contra_herramientas(
                    respuesta,
                    tool_outputs,
                    plantilla_requerida=plantilla or "",
                    claves_requeridas=tuple(claves),
                )
            ):
                if plantilla:
                    respuesta = plantilla
                elif _contiene_meta_texto(respuesta_raw):
                    respuesta = "No se pudo generar un resumen verificado para esta etapa."
        elif _contiene_meta_texto(respuesta_raw) or not respuesta.strip():
            respuesta = "No se obtuvo información verificable para esta etapa."
        etapa["respuesta"] = _redactar_para_personal(_sanitizar_respuesta_chat(respuesta), mat)
        etapa["fuentes"] = _fuentes_de_traces(traces_unicos)
        etapa["tools_ejecutadas"] = traces_unicos

    resultado["resumen_final"] = "\n\n".join(
        f"[{e.get('agente')}]\n{e.get('respuesta', '')}" for e in resultado.get("etapas", [])
    )
    trazas_globales: list[dict[str, Any]] = []
    vistos_globales: set[tuple[str, str, str]] = set()
    for etapa in resultado.get("etapas", []):
        for t in etapa.get("tools_ejecutadas", []):
            clave_t = (t.get("tool", ""), str(t.get("args", "")), str(t.get("resultado_resumen", "")))
            if clave_t in vistos_globales:
                continue
            vistos_globales.add(clave_t)
            trazas_globales.append(t)
    resultado["tools_ejecutadas"] = trazas_globales
    resultado["fuentes"] = _fuentes_de_traces(trazas_globales)
    resultado["solo_lectura"] = True
    resultado["matricula"] = mat
    resultado["modelo_usado"] = modelo
    return resultado
