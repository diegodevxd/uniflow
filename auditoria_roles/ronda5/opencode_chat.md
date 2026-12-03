# Ronda 5 — Chatbot y Crew de auditoría (OpenCode-CHAT)

**Alcance:** `agentes_uni.py`, `mini_crew_local.py`, `tests/test_r5_chat.py`.
**Fuentes:** los 4 reportes de `auditoria_roles/ronda4_auditoria/` (`estudiante_1_alejandro.md`, `estudiante_2_carlos.md`, `servicios_escolares_1_control.md`, `servicios_escolares_2_finanzas.md`) y el encargo de Ronda 5 (`task_dbd77ab98583`).
**Nota 4b:** esta auditoría corrió antes de la ronda 4b; el campo `fuentes` y el horario dinámico ya están implementados y se verificaron de nuevo.
**Servidor manual:** `http://localhost:8002` con `UNIFLOW_DB_PATH=/tmp/uf_r5_chat.db` y `UNIFLOW_COMPROBANTES_DIR=/tmp/uf_r5_comp` (detenido al terminar). No se tocó el 8000 ni `uniflow.db`.

## 1. Resumen

| Métrica | Resultado |
|---|---|
| Hallazgos de chat/crew listados | 17 filas |
| ✅ Corregidos en `agentes_uni.py` | 16 |
| ⏭️ Requiere otro dueño | 1 en tabla (FRONT: render de `fuentes`) + 8 de AGY listados en §3 |
| ➖ Decisión de producto / fuera de alcance | 0 |
| Tests nuevos | `.venv/bin/pytest -q tests/test_r5_chat.py` → **6 passed** |
| Tests de chat acumulados | R3 + R4 + R5 → **31 passed** |
| Suite completa | `.venv/bin/pytest -q` → **78 passed** (verde) |

Cambios principales:
1. **Becas por estado real:** `CONCLUIDA`, `APROBADA`, `SOLICITADA`, `PENDIENTE`, `RECHAZADA` y `REVOCADA` se listan con su estado y periodo; ya no se afirma “no tienes becas” cuando existe historial o trámite.
2. **Reingreso correcto:** la plantilla de bajas eliminó “tras cerrar el acta”, explica que el reingreso desde `BAJA_TEMPORAL` ya no exige cerrar el acta interrumpida y lista las materias del siguiente cuatrimestre del plan.
3. **Listas sin truncamiento silencioso:** cartera y documentos muestran el total y “Mostrando N de M”; también alumnos sin SS.
4. **Crew uniforme en tercera persona:** se amplió `_redactar_para_personal` (“no tienes” → “no tiene”, “aún no eres” → “aún no es”, “ve a” → “debe acudir a”, etc.).
5. **Ventanilla completa:** CSV con columnas, bitácora con `ip_origen`/`sesion_id`, negativa de `docente` a cartera+ingresos y preguntas compuestas ingresos+corte+cartera.

## 2. Tabla de hallazgos

| # | Hallazgo (reporte + ID) | Resumen | Estado | Archivo:línea | Test |
|---|---|---|---|---|---|
| 1 | **Alejandro R4-2** (Baja, chat), Alejandro “qué falta para 10” #2 | El chat sólo consideraba `APROBADA`/`PENDIENTE`; con becas `SOLICITADA`/`CONCLUIDA` decía “No tienes becas aprobadas registradas”. Ahora agrupa por estado real y lista cada beca con `[ESTADO]`, porcentaje y periodo. | ✅ | `agentes_uni.py:2355-2400` | `test_becas_muestra_solicitada_concluida_rechazada_y_revocada` |
| 2 | **Alejandro §5 Q2/Q11** | Misma causa que R4-2: Q2 omitía la beca 20% `CONCLUIDA` y Q11 la solicitud `SOLICITADA`. Cubierto por la fila 1. | ✅ | `agentes_uni.py:2355-2400` | `test_becas_...` |
| 3 | **Carlos N3** (Baja), Carlos “qué falta para 10” #3 | La plantilla de bajas decía “Control Escolar tras cerrar el acta” (obsoleto desde R3-N2). Ahora dice que el reingreso desde baja temporal **no** exige cerrar el acta interrumpida. | ✅ | `agentes_uni.py:855-887`, `:2395-2425` | `test_bajas_actualiza_regla_de_reingreso_y_lista_siguiente_cuatrimestre` |
| 4 | **Carlos N3** (parte “materias”) | El chat decía que no listaba materias del siguiente cuatrimestre. Ahora lista el plan del siguiente cuatrimestre (`generar_materias_cuatrimestre_plan`). | ✅ | `agentes_uni.py:862-887`, `:2395-2420` | Mismo test |
| 5 | **Carlos N4** (Muy baja), Finanzas NB9 / N10 residual | El crew mezclaba “El alumno … tiene” con “no tienes”, “Aún no eres elegible”, “ve a Constancia” y “Solicita/confirma”. Se amplió la conversión a tercera persona. | ✅ | `agentes_uni.py:2155-2180`, `:3630-3645` | `test_crew_en_tercera_persona_y_sin_fugas` |
| 6 | **Control R4-4 Q6** | El chat daba la ruta del CSV pero no las columnas. Ahora enumera las 10 columnas (`matricula`, `nombre`, `plantel`, `carrera`, `cuatrimestre`, `monto_base`, `beca_descuento_mxn`, `recargo_mxn`, `monto_neto`, `estado`). | ✅ | `agentes_uni.py:2660-2690` | `test_csv_columnas_bitacora_ip_y_negativa_docente` |
| 7 | **Control R4-4 Q9** | La bitácora no mencionaba la IP/sesión. Ahora cita `ip_origen`, `sesion_id` y `folio_documento`. | ✅ | `agentes_uni.py:2648-2668` | Mismo test |
| 8 | **Control R4-4 Q10** | La negativa de `docente` sólo cubría ingresos/cortes. Ahora aclara que tampoco ve cartera/adeudos globales. | ✅ | `agentes_uni.py:2760-2790` | Mismo test |
| 9 | **Control §5 Q2** (lista de documentos) | Se mostraban 10 documentos de 91 sin avisar. Ahora “Mostrando 10 de N; consulta el expediente de una matrícula para ver el resto”. | ✅ | `agentes_uni.py:2572-2595` | `test_listas_no_se_truncan_en_silencio` |
| 10 | **Finanzas NB4**, **N13 salvedad** | Cartera: 15 viñetas de 16 sin aviso. Ahora muestra “Mostrando 15 de 16; el resto está en el CSV”. | ✅ | `agentes_uni.py:2486-2530` | `test_listas_no_se_truncan_en_silencio` |
| 11 | **Finanzas NB5** | Documentos: 10 viñetas de 86 sin aviso. Corregido con el aviso de la fila 9. | ✅ | `agentes_uni.py:2572-2595` | `test_listas_no_se_truncan_en_silencio` |
| 12 | **Finanzas NB7**, Finanzas §5 Q1 | “Ingresos de hoy + corte + cartera” respondía sólo ingresos/corte. Se agregó la ruta compuesta staff que ejecuta ingresos/corte **y** cartera. | ✅ | `agentes_uni.py:2673-2750`, `:3316-3360` | `test_ingresos_mas_cartera_en_la_misma_pregunta` |
| 13 | **Finanzas NB9 / N10 residual** | Misma causa que la fila 5: “no tienes cargos” en el bloque Finanzas del crew. Cubierto por la conversión a tercera persona. | ✅ | `agentes_uni.py:2155-2180`, `:3630-3645` | `test_crew_en_tercera_persona_y_sin_fugas` |
| 14 | **Alejandro §5 Q3/Q4** (lista completa) | Verificación de no regresión: el historial completo sigue mostrándose (33 materias en el seed de prueba) sin `mats[:12]`. | ✅ | `agentes_uni.py:2270-2340` | `tests/test_r4_chat.py::test_historial_completo_y_materia_mencionada` |
| 15 | **Carlos §5 Q11** (lista completa) | Verificación de no regresión: “Materias (TODOS) (N materia(s))” con todas las líneas. | ✅ | `agentes_uni.py:2270-2340` | `tests/test_r4_chat.py` |
| 16 | **Control Q3 / Finanzas Q3** (matrícula explícita) | Verificación de no regresión 4b: el personal con permiso consulta la matrícula explícita y el alumno sigue bloqueado. | ✅ | `agentes_uni.py:3160-3250` | `tests/test_r4_chat.py::test_personal_usa_matricula_explicita...` |
| 17 | **Control §6.1 #4** (citar herramienta/fuente en UI) | El API ya entrega `fuentes` (4b); el render en la interfaz es de FRONT. | ⏭️ Requiere OpenCode-FRONT | `agentes_uni.py` (fuentes) / `static/` | Manual 8002: `fuentes` en chat y crew |

## 3. Hallazgos ajenos que impactan los datos del chat (⏭️ Requiere AGY)

No se editaron archivos de AGY; se listan para que el coordinador los cierre:

| Hallazgo | Impacto en chat | Estado |
|---|---|---|
| **Carlos N1** (beca 100% deja cargo $0 pendiente) | El chat reporta adeudo neto $0 pero el cargo sigue `PENDIENTE`; reinscripción/No Adeudo se bloquean. | ⏭️ Requiere AGY |
| **Carlos N2** (plan de materias repite nombres 5.º–8.º) | El chat lista el plan del siguiente cuatrimestre; los nombres repetidos vienen de `generar_materias_cuatrimestre_plan`. | ⏭️ Requiere AGY |
| **Alejandro R4-3** (acta futura pre-cerrada) | El chat explica el cierre, pero la regla de temporalidad es del endpoint. | ⏭️ Requiere AGY |
| **Finanzas NB1** (hash del PDF de SS no coincide) | El chat no genera PDFs; la verificación del folio es del núcleo. | ⏭️ Requiere AGY |
| **Finanzas NB2/NB3** (condonación $0 y fecha `2026-13-45`) | El chat informa recargos con los datos que devuelve la BD; la validación es del endpoint. | ⏭️ Requiere AGY |
| **Finanzas NB6** (solicitud de beca sobre periodo pagado) | El chat lista la beca `SOLICITADA`; la regla de no solicitar sobre pagado es del núcleo. | ⏭️ Requiere AGY |
| **Finanzas NB8** (toggle de caja crea CEP sintético) | El chat muestra el CEP que exista en BD; el medio de pago es del núcleo. | ⏭️ Requiere AGY |
| **Control R4-1/R4-2/R4-3** (captura en periodo no inscrito, re-condonación, acta interrumpida ABIERTA) | Sin cambio en chat; son reglas de actas/recargos. | ⏭️ Requiere AGY |

## 4. Verificación real en 8002

- Beca `CONCLUIDA` + `SOLICITADA` + `RECHAZADA` → el chat lista las tres con `[CONCLUIDA]`, `[SOLICITADA]` y `[RECHAZADA]`.
- “¿Cómo me reinscribo y qué materias me tocan?” → “ya no exige cerrar el acta interrumpida” + materias del 8.º (`ISC-801…804`).
- “Ingresos de hoy + corte + cartera” → `consultar_ingresos_y_corte` **y** `consultar_adeudos_por_carrera_plantel`, con ambas secciones.
- CSV → columnas completas; bitácora → `ip_origen` y `sesion_id`; `docente` → negativa que cubre cartera e ingresos.
- Crew real → sin “Tienes”, “no tienes”, “eres” ni “ve a”; todo en tercera persona y sin fugas.
- `fuentes` sigue presente en chat y crew (4b).

## 5. Pruebas

```bash
.venv/bin/pytest -q tests/test_r5_chat.py
# 6 passed

.venv/bin/pytest -q tests/test_r3_chat.py tests/test_r4_chat.py tests/test_r5_chat.py
# 31 passed

.venv/bin/pytest -q
# 78 passed
```

## 6. Archivos modificados

- `agentes_uni.py` — becas por estado, plantilla de bajas/reingreso, listas con aviso, tercera persona, CSV/bitácora, negativa docente y compuesta ingresos+cartera.
- `mini_crew_local.py` — sin cambios (el crew reutiliza las guardias y la redacción de `agentes_uni.py`).
- `tests/test_r5_chat.py` — 6 pruebas nuevas.
- `auditoria_roles/ronda5/opencode_chat.md` — este reporte.
