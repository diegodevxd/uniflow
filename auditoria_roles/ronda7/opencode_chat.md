# Ronda 7 — Chatbot y Crew de auditoría (OpenCode-CHAT)

**Alcance:** `agentes_uni.py`, `mini_crew_local.py`, `tests/test_r7_chat.py`.
**Fuentes:** los 4 reportes de `auditoria_roles/ronda6_auditoria/` (`estudiante_1_alejandro.md`, `estudiante_2_carlos.md`, `servicios_escolares_1_control.md`, `servicios_escolares_2_finanzas.md`) y el encargo de Ronda 7 (`task_f4368562d1be`), incluido el cambio de marca institucional.
**Servidor manual:** `http://localhost:8002` con `UNIFLOW_DB_PATH=/tmp/uf_r7_chat.db` y `UNIFLOW_COMPROBANTES_DIR=/tmp/uf_r7_comp` (detenido al terminar). No se tocó el 8000 ni `uniflow.db`.

## 1. Resumen

| Métrica | Resultado |
|---|---|
| Hallazgos de chat/crew listados | 16 filas |
| ✅ Corregidos en `agentes_uni.py` / `mini_crew_local.py` | 11 |
| ⏭️ Requiere otro dueño | 5 (AGY: datos académicos/documentos; FRONT: confirmación de reinscripción) |
| ➖ Decisión de producto / fuera de alcance | 0 |
| Tests nuevos | `.venv/bin/pytest -q tests/test_r7_chat.py` → **8 passed** |
| Tests de chat acumulados | R3–R7 → **46 passed** |
| Suite completa | `.venv/bin/pytest -q` → **111 passed** (verde al cierre) |

Cambios principales:
1. **Baja definitiva:** el chat informa el estado y no ofrece “Abrir Pasarela de Pago”; tampoco genera `accion_pendiente` de pago.
2. **Ruteo compuesto:** “materias + modalidad + turno” devuelve kárdex y horario; documentos + notificaciones usa la nueva herramienta `consultar_notificaciones_lectura`.
3. **Matrículas con “CSV”:** la matrícula explícita se detecta antes que la intención CSV.
4. **Cartera completa:** incluye exámenes extraordinarios pendientes, igual que `/api/reportes/adeudos`.
5. **Exactitud:** sin “salgados”, “no hay pagos” cuando aplica, `fuentes` reales para bitácora y marca institucional actualizada.

## 2. Tabla de hallazgos

| # | Hallazgo (reporte + ID) | Resumen | Estado | Archivo:línea | Test |
|---|---|---|---|---|---|
| 1 | **Carlos N2**, encargo R7 #1 | En `BAJA_DEFINITIVA` el chat mostraba adeudo con CLABE y “Abrir Pasarela de Pago” aunque la API responde 409. Ahora declara el estado, el monto sólo informativo y remite a ventanilla; no hay `accion_pendiente` de pago. | ✅ | `agentes_uni.py:511-570`, `:2353-2380`, `:3250-3275` | `test_baja_definitiva_no_ofrece_pasarela` |
| 2 | **Carlos N4**, encargo R7 #2 | “Materias en total + modalidad + turno” sólo devolvía horario. Se agregó compuesta boleta+horario y la modalidad a la plantilla de horario. | ✅ | `agentes_uni.py:2472-2520`, `:2926-3025` | `test_materias_modalidad_y_turno_responde_las_tres` |
| 3 | **Alejandro R6-2**, encargo R7 #2 | “Documentos + notificaciones” descartaba notificaciones. Nueva herramienta de lectura `consultar_notificaciones_lectura`, template y compuesta. | ✅ | `agentes_uni.py:1020-1050`, `:2637-2665`, `:2926-3025` | `test_notificaciones_en_pregunta_compuesta` |
| 4 | **Control N6**, **Finanzas NB-R6-2**, encargo R7 #2 | `SE1R6-CSV` activaba la intención CSV y no respondía la matrícula. `_extraer_matriculas` se evalúa primero y `pide_csv` se desactiva si hay matrícula. | ✅ | `agentes_uni.py:2803-2870`, `:3209-3230` | `test_matricula_que_contiene_csv_no_activa_reporte` |
| 5 | **Control N4**, **Finanzas NB-R6-3**, encargo R7 #3 | La cartera del chat omitía extraordinarios pendientes. `consultar_adeudos_por_carrera_plantel` y `consultar_resumen_global_staff` suman `examenes_extraordinarios` con `pagado=0`. | ✅ | `agentes_uni.py:704-760`, `:1120-1240` | `test_cartera_incluye_extraordinarios` |
| 6 | **Carlos N5**, encargo R7 #4 | El LLM de tono corrompía “saldados” → “salgados”. La plantilla de pagos ya no se reescribe (`TOOLS_SIN_REESCRITURA`). | ✅ | `agentes_uni.py:103-118`, `:2353-2380` | `test_no_aparece_typo_salgados` |
| 7 | **Control N5**, encargo R7 #4 | La bitácora decía “no hay operaciones” al filtrar pagos. Ahora “No hay pagos” si la consulta es de pagos. | ✅ | `agentes_uni.py:2803-2870` | `test_bitacora_con_fuentes_y_pagos` |
| 8 | **Control N7**, **Finanzas NB-R6-7**, encargo R7 #4 | La rama de bitácora devolvía `fuentes: []`. Ahora declara `bitacora_agentes` (y `reportes_institucionales` si hay CSV). | ✅ | `agentes_uni.py:3540-3575` | `test_bitacora_con_fuentes_y_pagos` |
| 9 | **Finanzas NB-R6-5** (parte chat) | El conteo `conciliados` se usaba como “saldados”. El tool expone `cuatrimestres_saldados` (pagados + cubiertos) y la plantilla lo usa; el campo `resumen_pagos.conciliados` de BD queda para AGY. | ✅ (chat) / ⏭️ AGY (BD) | `agentes_uni.py:540-560`, `:2353-2380` | `tests/test_r6_chat.py::test_cubierto_por_beca_no_cuenta_como_adeudo` |
| 10 | **Crew ronda 5/6** | Verificación de no regresión: crew en tercera persona, un solo adeudo neto, sin duplicados y con `fuentes`. | ✅ | `agentes_uni.py:3888-3970` | `tests/test_r6_chat.py::test_crew_usa_un_solo_adeudo_neto` |
| 11 | **Cambio de marca institucional** | Se retiró el acrónimo anterior de prompts, plantillas, mensajes, docstrings y folios visibles (`SS-UNI-`, `TIT-UNI-`, `CAJA-UNI-`). `grep -ri` sobre mis archivos sólo muestra nombres de módulo (`agentes_uni`, `modulos_uni`). | ✅ | `agentes_uni.py:2`, `:1747`, `:1860`, `:1998-2102`, `:3473-3497` | `test_marca_institucional_retirada_en_textos_visibles` |
| 12 | **Alejandro R6-3** | La confirmación de reinscripción no muestra grupo/plantel/turno (la API sí los devuelve). Es UI. | ⏭️ Requiere OpenCode-FRONT | `static/app.js` | — |
| 13 | **Alejandro R6-1**, **Finanzas NB-R6-1** | Modalidad con grupo obsoleto y “GRADO” del cuatrimestre actual en boletas/constancias históricas. Es generación documental. | ⏭️ Requiere AGY | `database.py`, `comprobantes_pdf.py` | — |
| 14 | **Carlos N1** | Becas y recargos siguen operando en `BAJA_DEFINITIVA`. El chat ya no invita a pagar, pero el bloqueo de escritura es de AGY. | ⏭️ Requiere AGY | `modulos_uni.py` | — |
| 15 | **Carlos N3** | El kárdex se emite en `BAJA_DEFINITIVA` mientras otras constancias se bloquean. | ⏭️ Requiere AGY | `app.py` | — |
| 16 | **Finanzas NB-R6-6** | El CSV del corte no trae columna `folio_caja`. | ⏭️ Requiere AGY | `modulos_uni.py` | — |

## 3. Detalle verificado en 8002

- Alumno en `BAJA_DEFINITIVA`: “Estado académico: BAJA_DEFINITIVA… No procede el pago…”; sin pasarela y `accion_pendiente: null`.
- “Materias en total + modalidad + turno” → `consultar_boleta_y_kardex` + `consultar_horario_lectura`; respuesta con 33 materias, modalidad y turno.
- “Documentos + notificaciones” → `consultar_documentos_expediente_lectura` + `consultar_notificaciones_lectura`; incluye “3 notificación(es)… 3 sin leer”.
- `SE1R6-CSV` → responde su adeudo neto y créditos, no el reporte CSV.
- Cartera → incluye línea “Examen Extraordinario ISC-701 (7°) · $450.00” y cuadra con el reporte.
- Bitácora → “Última operación… IP 127.0.0.1 · sesión … · folio …” y `fuentes: ["bitacora_agentes"]`.
- Ventanilla → `CAJA-UNI-…`, sin CEP SPEI.
- Crew real → tercera persona, un solo adeudo y sin duplicados.

## 4. Pruebas

```bash
.venv/bin/pytest -q tests/test_r7_chat.py
# 8 passed

.venv/bin/pytest -q tests/test_r3_chat.py tests/test_r4_chat.py tests/test_r5_chat.py tests/test_r6_chat.py tests/test_r7_chat.py
# 46 passed

.venv/bin/pytest -q
# 111 passed
```

## 5. Requiere otro dueño

| Dueño | Pendiente |
|---|---|
| **AGY** | `resumen_pagos.conciliados` vs `saldados` (NB-R6-5), modalidad/grado histórico (R6-1/NB-R6-1), becas/recargos y kárdex en `BAJA_DEFINITIVA` (Carlos N1/N3), columna `folio_caja` en CSV de corte (NB-R6-6) y resto de marca en sus archivos. |
| **OpenCode-FRONT** | Mostrar grupo/plantel/turno en la confirmación de reinscripción (R6-3). |

## 6. Archivos modificados

- `agentes_uni.py` — baja definitiva, compuestas materias+horario y documentos+notificaciones, cartera con extraordinarios, matrículas CSV, typo, fuentes de bitácora y marca.
- `mini_crew_local.py` — sin cambios funcionales en esta ronda (mantiene el corto-circuito sin LLM de R6).
- `tests/test_r7_chat.py` — 8 pruebas nuevas.
- `auditoria_roles/ronda7/opencode_chat.md` — este reporte.
