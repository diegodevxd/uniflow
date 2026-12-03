"""
generar_pdf_explicacion.py — Genera la Guía Dual de Presentación UniFlow en PDF.

Crea un PDF profesional de 4 páginas con la identidad visual de la Sistema Universitario
(#16243b azul marino y #b7cc36 verde lima) para que Alejandro pueda explicar el proyecto
tanto a perfiles NO técnicos (directivos, administrativos, alumnos) como a perfiles
TÉCNICOS (profesor de Agentes de IA, ingenieros).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import fitz  # PyMuPDF

from comprobantes_pdf import (
    BASE_DIR,
    GREEN_OK,
    LIME,
    LIME_DARK,
    NAVY,
    SOFT_BG,
    TEXT_DARK,
    TEXT_MUTED,
    WHITE,
    get_comprobantes_dir,
)

PDF_FILENAME = "Guia_Explicacion_Proyecto_UniFlow.pdf"
BLUE_ACCENT = (37 / 255, 99 / 255, 235 / 255)
BORDER_GRAY = (210 / 255, 217 / 255, 226 / 255)
NAVY_SOFT = (34 / 255, 53 / 255, 84 / 255)
LIME_BG = (244 / 255, 248 / 255, 220 / 255)
BLUE_BG = (239 / 255, 246 / 255, 255 / 255)


_OVERFLOWS: list[str] = []


def _textbox(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    *,
    fontsize: float = 9.0,
    fontname: str = "helv",
    color: tuple[float, float, float] = TEXT_DARK,
    align: int = fitz.TEXT_ALIGN_LEFT,
) -> None:
    """Inserta texto en rect y registra desbordamiento si ocurre."""
    rc = page.insert_textbox(
        rect,
        text,
        fontsize=fontsize,
        fontname=fontname,
        color=color,
        align=align,
    )
    if rc < 0:
        _OVERFLOWS.append(
            f"Pág {page.number + 1} rc={rc:.2f} en {rect}: {text[:70]!r}"
        )


def _dibujar_encabezado(
    page: fitz.Page,
    subtitulo: str,
    badge_texto: str,
    badge_bg: tuple[float, float, float],
    badge_fg: tuple[float, float, float],
) -> None:
    page.draw_rect(fitz.Rect(0, 0, 595, 86), color=NAVY, fill=NAVY)
    page.draw_rect(fitz.Rect(0, 86, 595, 91), color=LIME, fill=LIME)

    page.insert_text((36, 30), "UNIFLOW · TALLER DE PROGRAMACIÓN", fontsize=12.6, fontname="hebo", color=WHITE)
    page.insert_text(
        (36, 47),
        "EXPOSICIÓN ACADÉMICA: SISTEMA ESCOLAR CON AGENTES DE IA (ISC 7A)",
        fontsize=8.8,
        fontname="helv",
        color=LIME,
    )
    page.insert_text(
        (36, 66),
        subtitulo,
        fontsize=8.4,
        fontname="hebo",
        color=(0.86, 0.90, 0.96),
    )

    badge_rect = fitz.Rect(422, 20, 559, 44)
    page.draw_rect(badge_rect, color=badge_bg, fill=badge_bg)
    _textbox(
        page,
        fitz.Rect(424, 25, 557, 42),
        badge_texto,
        fontsize=8.3,
        fontname="hebo",
        color=badge_fg,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    _textbox(
        page,
        fitz.Rect(400, 57, 559, 73),
        "Alumno: Alejandro Cruz (UNI-2023-001)",
        fontsize=7.9,
        fontname="helv",
        color=(0.82, 0.87, 0.94),
        align=fitz.TEXT_ALIGN_RIGHT,
    )


def _dibujar_pie(page: fitz.Page, num_pagina: int, total_paginas: int = 4) -> None:
    fecha = datetime.now().strftime("%d/%m/%Y")
    page.draw_line((36, 804), (559, 804), color=BORDER_GRAY, width=0.8)
    page.insert_text(
        (36, 819),
        f"Taller de Programación · UniFlow · CRUZ HERNANDEZ ALEJANDRO · {fecha}",
        fontsize=8.0,
        fontname="helv",
        color=TEXT_MUTED,
    )
    _textbox(
        page,
        fitz.Rect(450, 810, 559, 826),
        f"Página {num_pagina} de {total_paginas}",
        fontsize=8.0,
        fontname="hebo",
        color=NAVY,
        align=fitz.TEXT_ALIGN_RIGHT,
    )


def _dibujar_titulo_seccion(page: fitz.Page, y: float, numero: str, titulo: str) -> float:
    pill = fitz.Rect(36, y, 56, y + 19)
    page.draw_rect(pill, color=NAVY, fill=NAVY)
    _textbox(
        page,
        fitz.Rect(36, y + 2, 56, y + 20),
        numero,
        fontsize=9.5,
        fontname="hebo",
        color=LIME,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    page.insert_text((64, y + 13), titulo, fontsize=11.0, fontname="hebo", color=NAVY)
    return y + 25


def _dibujar_card(
    page: fitz.Page,
    x: float,
    y: float,
    w: float,
    h: float,
    titulo: str,
    cuerpo: str,
    *,
    accent: tuple[float, float, float] = LIME,
    fill: tuple[float, float, float] = SOFT_BG,
    border: tuple[float, float, float] = BORDER_GRAY,
    title_size: float = 9.2,
    body_size: float = 8.3,
) -> None:
    rect = fitz.Rect(x, y, x + w, y + h)
    page.draw_rect(rect, color=border, fill=fill, width=0.8)
    page.draw_rect(fitz.Rect(x, y, x + 4.5, y + h), color=accent, fill=accent)
    _textbox(
        page,
        fitz.Rect(x + 11, y + 4, x + w - 8, y + 22),
        titulo,
        fontsize=title_size,
        fontname="hebo",
        color=NAVY,
    )
    _textbox(
        page,
        fitz.Rect(x + 11, y + 20, x + w - 8, y + h - 4),
        cuerpo,
        fontsize=body_size,
        fontname="helv",
        color=TEXT_DARK,
    )


def _dibujar_tabla(
    page: fitz.Page,
    x: float,
    y: float,
    col_widths: list[float],
    headers: list[str],
    rows: list[list[str]],
    *,
    header_h: float = 24,
    row_heights: list[float] | None = None,
    body_size: float = 8.0,
) -> float:
    total_w = sum(col_widths)
    page.draw_rect(fitz.Rect(x, y, x + total_w, y + header_h), color=NAVY, fill=NAVY)
    cx = x
    for idx, head in enumerate(headers):
        w = col_widths[idx]
        _textbox(
            page,
            fitz.Rect(cx + 6, y + 6, cx + w - 6, y + header_h - 3),
            head,
            fontsize=8.4,
            fontname="hebo",
            color=WHITE,
        )
        cx += w

    cy = y + header_h
    for r_idx, row in enumerate(rows):
        rh = row_heights[r_idx] if row_heights else 34.0
        fill = WHITE if r_idx % 2 == 0 else SOFT_BG
        page.draw_rect(fitz.Rect(x, cy, x + total_w, cy + rh), color=BORDER_GRAY, fill=fill, width=0.6)
        cx = x
        for c_idx, cell in enumerate(row):
            w = col_widths[c_idx]
            if c_idx > 0:
                page.draw_line((cx, cy), (cx, cy + rh), color=BORDER_GRAY, width=0.5)
            font = "hebo" if c_idx == 0 else "helv"
            _textbox(
                page,
                fitz.Rect(cx + 6, cy + 5, cx + w - 6, cy + rh - 4),
                cell,
                fontsize=body_size,
                fontname=font,
                color=NAVY if c_idx == 0 else TEXT_DARK,
            )
            cx += w
        cy += rh
    return cy


def _construir_pagina_1(doc: fitz.Document) -> None:
    page = doc.new_page(width=595, height=842)
    _dibujar_encabezado(
        page,
        "PARTE 1 DE 2 · PLANTEAMIENTO DEL PROBLEMA Y COMPARATIVA FUNCIONAL",
        "PARA COORDINACIÓN",
        LIME,
        NAVY,
    )

    _dibujar_card(
        page,
        36,
        98,
        523,
        86,
        "Justificación Académica: ¿Por qué programar este prototipo si la institución ya tiene sistema?",
        (
            "- Objetivo de Taller de Programación: desarrollar de principio a fin un prototipo funcional aplicando bases de datos y "
            "agentes inteligentes sobre una problemática escolar real observada como estudiantes.\n"
            "- Entorno académico seguro (Cleanroom): un proyecto escolar nunca debe tocar el servidor real de producción; por eso "
            "programamos una réplica independiente con los colores oficiales para demostrar cómo automatizar trámites escolares."
        ),
        accent=NAVY,
        fill=LIME_BG,
        border=LIME_DARK,
        body_size=8.2,
    )

    y = _dibujar_titulo_seccion(page, 192, "1", "Comparativa: Proceso Actual vs. Prototipo de Taller de Programación")
    y = _dibujar_tabla(
        page,
        36,
        y,
        [102, 198, 223],
        ["Trámite Escolar", "Situación Observada como Alumno", "Solución Programada en el Prototipo"],
        [
            [
                "Horarios y Boletas",
                "En el portal actual la consulta llega a tardar >10 s cargando el horario.",
                "Carga en <10 ms con datos reales (ISC 7A) y genera Boleta PDF al instante.",
            ],
            [
                "Registro de Pagos\n(SPEI)",
                "Aunque se transfiera por banco, hay que enviar captura a pagos@universidad.edu.mx o ir a caja.",
                "Simula conciliación automática vía clave CEP ($3,450 MXN, CLABE ...009) con PDF.",
            ],
            [
                "Servicio Social y\nConstancias",
                "Seguimiento de horas y solicitud de constancias mediante fila física en ventanilla.",
                "Conteo digital (440 -> 480 h), Carta de Liberación y Constancia PDF al momento.",
            ],
            [
                "Trámite de\nTitulación",
                "Revisión manual de recibos anteriores al terminar la carrera y pagos extra.",
                "Valida en BD créditos (320/320), pagos (9/9) y SS (480 h) -> Acta PDF con $0.00.",
            ],
            [
                "Orientación al\nEstudiante",
                "El alumno busca por su cuenta en qué sección o ventanilla realizar cada trámite.",
                "Asistente con 4 Agentes orienta en lenguaje natural, abre el trámite y da PDF.",
            ],
        ],
        row_heights=[36, 40, 38, 40, 36],
        body_size=7.9,
    )

    y = _dibujar_titulo_seccion(page, y + 10, "2", "Los 4 Módulos con Agentes Programados (Explicación para Coordinación)")
    card_w = 256
    _dibujar_card(
        page,
        36,
        y,
        card_w,
        54,
        "1. Control Escolar y Boletas",
        "Muestra horario (DOC-08-A) y calificaciones reales al instante; genera Boleta y Constancia PDF.",
        accent=LIME_DARK,
        body_size=8.1,
    )
    _dibujar_card(
        page,
        303,
        y,
        card_w,
        54,
        "2. Finanzas SPEI Cero-Papel",
        "Detecta el adeudo pendiente (9° por $3,450 MXN), da CLABE SPEI y emite Recibo PDF sin correos.",
        accent=LIME_DARK,
        body_size=8.1,
    )
    y += 60
    _dibujar_card(
        page,
        36,
        y,
        card_w,
        54,
        "3. Servicio Social Digital",
        "Lleva el control de horas digitales (440 -> 480 h) sin ventanilla y descarga Carta de Liberación PDF.",
        accent=LIME_DARK,
        body_size=8.1,
    )
    _dibujar_card(
        page,
        303,
        y,
        card_w,
        54,
        "4. Titulación Directa ($0 Extra)",
        "Verifica créditos, pagos y servicio social en BD; libera el Acta de Titulación PDF con $0.00 extra.",
        accent=LIME_DARK,
        body_size=8.1,
    )

    y = _dibujar_titulo_seccion(page, y + 64, "3", "Guion sugerido para abrir la exposición ante Coordinadora y Profesor")
    pitch_box = fitz.Rect(36, y, 559, 792)
    page.draw_rect(pitch_box, color=NAVY, fill=SOFT_BG, width=1.1)
    page.draw_rect(fitz.Rect(36, y, 42, 792), color=LIME, fill=LIME)
    _textbox(
        page,
        fitz.Rect(50, y + 8, 548, 786),
        (
            "\"Buenas tardes, Coordinadora y Profesor. Para mi proyecto de Taller de Programación tomé como caso de estudio el sistema "
            "de Servicios Escolares de nuestra universidad. No buscamos reemplazar la plataforma actual ni tocamos datos reales de la "
            "institución: construimos un prototipo académico aislado (Cleanroom) para resolver problemas cotidianos que vivimos como "
            "alumnos, como la espera >10 s al cargar el horario o tener que enviar comprobantes a pagos@universidad.edu.mx.\n\n"
            "En este prototipo programamos 4 agentes digitales que no solo responden mensajes: consultan el expediente académico real en "
            "base de datos, simulan la conciliación SPEI sin papel, acreditan las 480 horas de servicio social, validan los requisitos de "
            "titulación con $0.00 extra y generan cada comprobante oficial en PDF al instante, incluso al cambiar entre distintos alumnos.\""
        ),
        fontsize=8.5,
        fontname="helv",
        color=TEXT_DARK,
    )
    _dibujar_pie(page, 1)


def _construir_pagina_2(doc: fitz.Document) -> None:
    page = doc.new_page(width=595, height=842)
    _dibujar_encabezado(
        page,
        "PARTE 1 DE 2 · ORDEN DE DEMOSTRACIÓN EN AULA Y PREGUNTAS DE COORDINACIÓN",
        "EXPOSICIÓN EN AULA",
        LIME,
        NAVY,
    )

    _dibujar_card(
        page,
        36,
        98,
        523,
        56,
        "Preparación previa antes de pasar a exponer",
        (
            "Abre http://127.0.0.1:8000 en la 'Vista Dividida (Alumno + Coordinación)' y presiona 'Reiniciar Demo'. Así a la "
            "izquierda ves el celular de Alejandro (UNI-2023-001) y a la derecha el Monitor de Coordinación sincronizado en tiempo real."
        ),
        accent=NAVY,
        fill=LIME_BG,
        border=LIME_DARK,
        body_size=8.2,
    )

    y = _dibujar_titulo_seccion(page, 162, "+", "Los 5 pasos para mostrar el prototipo en clase")

    pasos = [
        (
            "PASO 1 · Inicio y Calificación (Consulta rápida de Horario y Boleta PDF)",
            "Cómo explicarlo: Muestra que el horario semanal ISC 7A (DOC-08-A) carga de inmediato sin quedarse congelado y descarga "
            "la Boleta de Calificaciones en PDF directamente desde la pestaña Calificación.",
        ),
        (
            "PASO 2 · Finanzas (Conciliación SPEI simulada sin comprobante físico)",
            "Cómo explicarlo: Muestra los 8 cuatrimestres cubiertos y el 9° pendiente ($3,450 MXN). Abre la pasarela guiada con CLABE "
            "646180157000100009, confirma la transferencia simulada y descarga el Recibo CEP en PDF.",
        ),
        (
            "PASO 3 · Constancia y Servicio Social (Trámite sin filas en ventanilla)",
            "Cómo explicarlo: Solicita una Constancia de Estudios en PDF al momento; luego acredita las 40 horas faltantes (440 -> 480 h) "
            "en Servicio Social para generar la Carta de Liberación Digital en PDF.",
        ),
        (
            "PASO 4 · Titulación Directa (Validación automática de 3 requisitos con $0.00)",
            "Cómo explicarlo: Ya con pagos completos, 320/320 créditos y 480 horas liberadas, el sistema verifica automáticamente todo en "
            "base de datos y genera el Acta de Titulación en PDF sin requerir pagos adicionales.",
        ),
        (
            "PASO 5 · Asistente en Notificaciones + Cambio de Alumno (Alejandro / Sofía / Carlos)",
            "Cómo explicarlo: Pregunta al chat cómo pagar o qué falta para titularte; muestra cómo abre el botón exacto del trámite, "
            "entrega su PDF y cambia el expediente en el menú lateral a Sofía o Carlos para probar que es 100% dinámico.",
        ),
    ]

    cy = y
    for idx, (titulo, texto) in enumerate(pasos):
        _dibujar_card(
            page,
            36,
            cy,
            523,
            70,
            titulo,
            texto,
            accent=NAVY if idx % 2 == 0 else LIME_DARK,
            fill=SOFT_BG,
            body_size=8.1,
        )
        cy += 76

    y = _dibujar_titulo_seccion(page, cy + 4, "?", "Posibles preguntas de la Coordinadora Académica (y qué responder)")
    _dibujar_card(
        page,
        36,
        y,
        523,
        94,
        "Pregunta A: ¿Por qué hiciste un sistema aparte si la universidad ya cuenta con plataforma y app?",
        (
            "Respuesta: Como proyecto de Taller de Programación el objetivo es construir software completo resolviendo una necesidad real. "
            "No podíamos ni debíamos intervenir la base de datos oficial de la institución por seguridad; por eso creamos un prototipo "
            "académico independiente (Cleanroom) que muestra cómo la app actual podría automatizar trámites que hoy dependen de correos y filas."
        ),
        accent=LIME_DARK,
        fill=WHITE,
        border=NAVY,
        body_size=8.1,
    )
    _dibujar_card(
        page,
        36,
        y + 100,
        523,
        92,
        "Pregunta B: ¿Cómo saben en Servicio Social o Coordinación que el trámite sí les llegó?",
        (
            "Respuesta: Justo por eso incluimos la Vista Dividida en Tiempo Real: del lado derecho está la Ventanilla Digital de "
            "Coordinación y Servicio Social. Al acreditar las 40 h o pagar por SPEI en el celular, el trámite aparece al instante "
            "en su bandeja con hora exacta, folio oficial y el mismo comprobante PDF listo para auditoría."
        ),
        accent=NAVY,
        fill=WHITE,
        border=NAVY,
        body_size=8.1,
    )
    _dibujar_pie(page, 2)


def _construir_pagina_3(doc: fitz.Document) -> None:
    page = doc.new_page(width=595, height=842)
    _dibujar_encabezado(
        page,
        "PARTE 2 DE 2 · INGENIERÍA DE SOFTWARE: AGENTES @TOOL Y ARQUITECTURA",
        "PARA EL PROFESOR",
        WHITE,
        NAVY,
    )

    _dibujar_card(
        page,
        36,
        98,
        523,
        88,
        "1. Diferencia clave: ¿Por qué son Agentes reales y NO simples Skills o Prompts?",
        (
            "- Un Skill/Prompt estático únicamente redacta texto con base en instrucciones fijas; no consulta una BD ni ejecuta transacciones.\n"
            "- En UniFlow (agentes_uni.py + mini_crew_local.py), cada Agent recibe herramientas tipadas (@tool) en formato JSON Schema. "
            "Ante la petición del usuario, el enrutador selecciona el agente adecuado, el LLM invoca la @tool correcta vía Function Calling, "
            "ejecuta lógica determinista sobre SQLite, genera un documento PDF real en disco y redacta su respuesta con los datos devueltos."
        ),
        accent=BLUE_ACCENT,
        fill=BLUE_BG,
        border=BLUE_ACCENT,
    )

    y = _dibujar_titulo_seccion(page, 194, "2", "Arquitectura técnica por capas")
    cw = 256
    _dibujar_card(
        page,
        36,
        y,
        cw,
        112,
        "Capa A · Enrutador Híbrido y Seguridad",
        (
            "consultar_jev_decision() en mini_crew_local.py integra Jev (modelo jev-latest vía TYPESAFE_API_KEY) "
            "para clasificación tipada de intención y detección de Prompt Injection.\n"
            "Si la API externa falla (ej. HTTP 401 o sin red), aplica fallback automático al enrutador local "
            "(_seleccionar_agente_por_intencion) sin detener el servicio."
        ),
        accent=BLUE_ACCENT,
        fill=SOFT_BG,
    )
    _dibujar_card(
        page,
        303,
        y,
        cw,
        112,
        "Capa B · Motor Multi-Agente Local (Ollama)",
        (
            "LocalLLM, Tool, @tool, Agent, Task y Crew replican el patrón multi-agente 100% offline.\n"
            "Optimización crítica: LocalLLM.chat() usa el endpoint nativo /api/chat de Ollama con \"think\": False "
            "para bonsai-2:2b y qwen3 (evitando /v1/chat/completions que ignoraba el parámetro), reduciendo la latencia >60%. "
            "Incluye fallback determinista en Agent.execute_task()."
        ),
        accent=BLUE_ACCENT,
        fill=SOFT_BG,
    )
    y += 120
    _dibujar_card(
        page,
        36,
        y,
        cw,
        102,
        "Capa C · Backend REST y Persistencia SQLite WAL",
        (
            "app.py (FastAPI + Uvicorn) expone APIs REST y montaje estático /comprobantes.\n"
            "database.py usa SQLite en modo WAL (latencia medida < 10 ms por consulta; ej. 3.14 a 9.5 ms vs >10 s previos), "
            "normalizar_matricula() (UNI-2023-001 -> UNI-2023-001) y bitacora_agentes para trazabilidad."
        ),
        accent=NAVY,
        fill=SOFT_BG,
    )
    _dibujar_card(
        page,
        303,
        y,
        cw,
        102,
        "Capa D · Artefactos PDF y Frontend Contextual",
        (
            "comprobantes_pdf.py genera 5 tipos de documentos vectoriales %PDF-1.7 con PyMuPDF (fitz) y sello digital.\n"
            "static/app.js implementa detección contextual de acciones en el chat (botón directo a Pasarela SPEI, "
            "Servicio Social o Titulación), escapeHtml en plantillas y modales interactivos paso a paso."
        ),
        accent=NAVY,
        fill=SOFT_BG,
    )

    y = _dibujar_titulo_seccion(page, y + 110, "3", "Mapa de Agentes y las 6 Herramientas @tool (agentes_uni.py)")
    y = _dibujar_tabla(
        page,
        36,
        y,
        [130, 175, 218],
        ["Agente (role)", "Herramientas @tool asignadas", "Comportamiento y artefacto generado"],
        [
            [
                "Agente Control Escolar y Boletas",
                "- consultar_boleta_y_kardex\n- consultar_expediente_alumno",
                "Consulta kárdex, promedio y créditos en SQLite; genera Boleta PDF (/api/comprobantes/boleta) y Constancia vía /api/constancias/solicitar.",
            ],
            [
                "Agente Finanzas SPEI Cero-Papel",
                "- verificar_pagos_sin_comprobante_fisico\n- procesar_pago_spei_en_linea",
                "Verifica adeudos y CLABE SPEI (sin enviar correos); concilia pago CEP Banxico bajo demanda y emite Recibo SPEI PDF (/comprobantes/comprobante_pago_*.pdf).",
            ],
            [
                "Agente Servicio Social Digital",
                "- gestionar_servicio_social_digital",
                "Consulta/acredita horas (440 -> 480 h) y libera el trámite sin ventanilla; genera Carta de Liberación PDF (/comprobantes/servicio_social_*.pdf).",
            ],
            [
                "Agente Titulación Directa ($0 Pago Extra)",
                "- ejecutar_titulacion_sin_pago_extra",
                "Acotado a 1 tool para evitar desvíos de modelos 2B: valida créditos, pagos y SS, desglosa faltantes claros y emite Acta PDF ($0.00 extra).",
            ],
            [
                "Agente Coordinador Servicios Escolares · Sistema Universitario",
                "- ALL_TOOLS (las 6 @tool completas)",
                "Orquesta consultas generales o auditorías multi-área mediante Crew secuencial (ejecutar_crew_auditoria_completa) y audita en bitacora_agentes.",
            ],
        ],
        row_heights=[52, 62, 50, 56, 58],
        body_size=7.7,
    )
    _dibujar_pie(page, 3)


def _construir_pagina_4(doc: fitz.Document) -> None:
    page = doc.new_page(width=595, height=842)
    _dibujar_encabezado(
        page,
        "PARTE 2 DE 2 · PRUEBAS DE RENDIMIENTO, TESTING Y DEFENSA TÉCNICA",
        "EVALUACIÓN TÉCNICA",
        WHITE,
        NAVY,
    )

    y = _dibujar_titulo_seccion(page, 100, "1", "Benchmark real en laptop local (benchmark_results.json · Ollama 0.40.16)")
    y = _dibujar_tabla(
        page,
        36,
        y,
        [105, 65, 85, 130, 138],
        ["Modelo Ollama", "Peso VRAM", "Latencia Bench.", "Tool Calling verificado", "Evaluación y uso en proyecto"],
        [
            [
                "bonsai-2:2b",
                "0.85 GB",
                "13,991.5 ms\n(~12.0 s en vivo)",
                "verificar_pagos_sin_\ncomprobante_fisico",
                "GANADOR VELOCIDAD Y PESO.\nModelo por defecto (.env).",
            ],
            [
                "qwen2.5:1.5b",
                "0.92 GB",
                "31,655.0 ms",
                "verificar_pagos_sin_\ncomprobante_fisico",
                "2.26x más lento que bonsai-2:2b;\nmayor tendencia a alucinar UI.",
            ],
            [
                "qwen2.5:3b",
                "1.80 GB",
                "46,163.9 ms",
                "verificar_pagos_sin_\ncomprobante_fisico",
                "Buen español, pero 3.3x más\nlento para demo interactiva.",
            ],
            [
                "qwen3:4b-instruct",
                "2.33 GB",
                "76,125.6 ms",
                "verificar_pagos_sin_\ncomprobante_fisico",
                "GANADOR PRECISIÓN.\nSi priorizas calidad sobre tiempo.",
            ],
        ],
        row_heights=[38, 34, 34, 42],
        body_size=7.7,
    )

    y = _dibujar_titulo_seccion(page, y + 10, "2", "Verificación automatizada y Auditoría independiente")
    _dibujar_card(
        page,
        36,
        y,
        256,
        106,
        "Suite pytest -v: 6 / 6 Aprobadas (17.38 s)",
        (
            "- test_db_seed_and_latency (lectura rápida SQLite)\n"
            "- test_tools_flujo_completo_cero_comprobantes...\n"
            "- test_fastapi_endpoints (API REST y reset)\n"
            "- test_integracion_ollama_local_tool_calling (bonsai-2:2b)\n"
            "- test_jev_decision_y_fallback (resiliencia + Prompt Injection)\n"
            "- test_generacion_y_descarga_comprobantes_pdf (5 PDFs %PDF-)"
        ),
        accent=GREEN_OK,
        fill=SOFT_BG,
        body_size=7.8,
    )
    _dibujar_card(
        page,
        303,
        y,
        256,
        106,
        "Auditoría Ciega (Agente Flash sin contexto): 8.5 / 10",
        (
            "- 2 auditorías ciegas simulando a un alumno real navegando.\n"
            "- Verificó HTTP 200 y %PDF- válidos en los 5 comprobantes + PDFs del chat "
            "(5,598 B a 14,867 B) y flujo SPEI -> SS -> Titulación $0 -> Reset.\n"
            "- Correcciones post-auditoría aplicadas: saludo por primer nombre, "
            "escapeHtml, bloqueo de clics concurrentes y tool única en agente_titulacion."
        ),
        accent=BLUE_ACCENT,
        fill=SOFT_BG,
        body_size=7.8,
    )

    y = _dibujar_titulo_seccion(page, y + 118, "3", "Preguntas técnicas del Profesor de Taller de Programación")
    faqs = [
        (
            "P1. ¿Por qué eligieron bonsai-2:2b y cómo optimizaron su velocidad en laptop?",
            "R: Pesa solo 0.85 GB en VRAM y respondió el benchmark en 13.99 s (12.0 s en vivo para titulación). El cuello de botella inicial "
            "era el modo de pensamiento implícito; al cambiar LocalLLM.chat() del wrapper OpenAI (/v1/chat/completions) al endpoint nativo "
            "/api/chat con \"think\": False, eliminamos el razonamiento oculto sin sacrificar el tool calling.",
        ),
        (
            "P2. ¿Cómo controlan las alucinaciones en un modelo compacto de ~2B parámetros?",
            "R: Con tres barreras: 1) APP_UI_CONTEXT en el system prompt con los nombres exactos de pestañas/botones; 2) principio de menor "
            "herramienta por agente (dejar solo ejecutar_titulacion_sin_pago_extra en agente_titulacion evitó que eligiera consultar_expediente_alumno); "
            "3) redacción amigable en los JSON devueltos por las @tool para que no confunda '9°' con '9 cuatrimestres'.",
        ),
        (
            "P3. ¿Qué rol juega Jev y qué ocurre si la API externa falla en la presentación?",
            "R: consultar_jev_decision() actúa como router tipado y guardia anti-Prompt Injection. Si la API retorna HTTP 401 o no hay "
            "conexión, el sistema degrada elegantemente al clasificador determinista local y continúa atendiendo 100% offline.",
        ),
        (
            "P4. ¿Cómo garantizan que los PDFs reflejen el estado real y no sean archivos estáticos falsos?",
            "R: Cada @tool consulta y modifica SQLite dentro de transacciones (modo WAL), audita en bitacora_agentes e invoca comprobantes_pdf.py "
            "con PyMuPDF para regenerar el PDF al momento usando folios, montos, horas y claves CEP Banxico recién guardadas.",
        ),
    ]

    cy = y
    for titulo, resp in faqs:
        _dibujar_card(
            page,
            36,
            cy,
            523,
            74,
            titulo,
            resp,
            accent=NAVY,
            fill=BLUE_BG,
            border=BORDER_GRAY,
            title_size=8.8,
            body_size=7.9,
        )
        cy += 80

    _dibujar_pie(page, 4)


def generar_guia_explicacion_pdf() -> tuple[Path, Path]:
    """Genera el PDF de explicación dual en la raíz del proyecto y en comprobantes_generados/."""
    _OVERFLOWS.clear()
    doc = fitz.open()
    _construir_pagina_1(doc)
    _construir_pagina_2(doc)
    _construir_pagina_3(doc)
    _construir_pagina_4(doc)

    if _OVERFLOWS:
        doc.close()
        raise RuntimeError("Desbordamientos detectados:\n" + "\n".join(_OVERFLOWS))

    pdf_bytes = doc.tobytes(deflate=True)
    doc.close()

    root_dest = BASE_DIR / PDF_FILENAME
    comp_dest = get_comprobantes_dir() / PDF_FILENAME
    root_dest.write_bytes(pdf_bytes)
    comp_dest.write_bytes(pdf_bytes)
    return root_dest, comp_dest


if __name__ == "__main__":
    raiz, comp = generar_guia_explicacion_pdf()
    print(f"PDF generado en raíz: {raiz} ({raiz.stat().st_size} bytes)")
    print(f"PDF generado en comprobantes: {comp} ({comp.stat().st_size} bytes)")
