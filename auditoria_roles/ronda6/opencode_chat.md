# Ronda 6 — Chatbot y Crew de auditoría (OpenCode-CHAT)

**Alcance:** `agentes_uni.py`, `mini_crew_local.py`, `tests/test_r6_chat.py`.
**Fuentes:** los 4 reportes de `auditoria_roles/ronda5_auditoria/` (`estudiante_1_alejandro.md`, `estudiante_2_carlos.md`, `servicios_escolares_1_control.md`, `servicios_escolares_2_finanzas.md`) y el encargo de Ronda 6 (`task_df0e75c652ac`).
**Servidor manual:** `http://localhost:8002` con `UNIFLOW_DB_PATH=/tmp/uf_r6_chat.db` y `UNIFLOW_COMPROBANTES_DIR=/tmp/uf_r6_comp` (detenido al terminar). No se tocó el 8000 ni `uniflow.db`.

## 1. Resumen

| Métrica | Resultado |
|---|---|
| Hallazgos de chat/crew listados | 22 filas |
| ✅ Corregidos en `agentes_uni.py` | 19 |
| ⏭️ Requiere otro dueño | 3 filas de chat (AGY: turno/plantel y datos de actas; FRONT: render de `fuentes`) |
| ➖ Decisión de producto / fuera de alcance | 0 |
| Tests nuevos | `.venv/bin/pytest -q tests/test_r6_chat.py` → **7 passed** |
| Tests de chat acumulados | R3 + R4 + R5 + R6 → **38 passed** |
| Suite completa | `.venv/bin/pytest -q` → **97 passed** (verde al cierre) |

Cambios principales:
1. **Horario vs “horas”:** la intención `horario|clases|aula|salón|grupo|turno|docente|profesor` se evalúa antes de Servicio Social; “horas” sólo activa SS si no hay contexto de horario. La plantilla incluye turno, aula principal, profesor y aula por bloque.
2. **`CUBIERTO_POR_BECA`:** se usa `ESTADOS_PAGO_SALDADO` en titulación, pagos, constancias, cartera global y cartera por plantel/carrera, y se descartan cargos con `monto_neto <= 0`. Chat y crew dejan de contar $0.00 como adeudo.
3. **Un solo adeudo en crew:** el bloque Control usa `adeudo_total_neto` (colegiaturas + extraordinarios), igual que Finanzas.
4. **Matrículas alfanuméricas:** `_extraer_matriculas` acepta `SE1R5-G2`, `SE2R5-EGR`, `UNI-2024-003` y numéricas; descarta claves de materia (`ISC-101`, `LAD-403`).
5. **Ventanilla completa:** columnas reales de CSV de adeudos/ingresos, folio de caja/ventanilla sin CEP, bitácora con `ip_origen`/`sesion_id`/`folio_documento` reales y compuestas beca+deuda+constancia y titulación+créditos.

## 2. Tabla de hallazgos

| # | Hallazgo (reporte + ID) | Resumen | Estado | Archivo:línea | Test |
|---|---|---|---|---|---|
| 1 | **Alejandro R5-1** (Baja-Media) | “¿Cuál es mi horario? Dime días, horas y aula” caía en Servicio Social porque `\bhoras\b` se evaluaba antes. Ahora horario/aula/grupo/turno/docente se evalúa primero. | ✅ | `agentes_uni.py:2879-2905` | `test_horario_con_horas_aula_y_docente_no_cae_en_servicio_social` |
| 2 | **Alejandro R5-1**, **Control R5-9** | El horario no mostraba aula ni docente. La plantilla agrega turno, aula principal y por bloque `materia — profesor (aula N)`. | ✅ | `agentes_uni.py:2353-2395` | Mismo test |
| 3 | **Alejandro §5 Q2**, **Carlos N3** | “¿Qué materias llevo, en qué aula y con qué docente?” caía en boletas sin aula/docente. Ahora enruta a horario. | ✅ | `agentes_uni.py:2879-2905` | Mismo test |
| 4 | **Alejandro §5 Q6** | “¿Ya me titulé? folio y cuántos créditos” respondía sólo titulación. Se agregó compuesta titulación + boleta. | ✅ | `agentes_uni.py:2782-2860` | `test_folio_de_caja_y_compuestas` |
| 5 | **Carlos N1**, **Control R5-7**, **Finanzas NB-R5-1** | Chat/crew contaban `CUBIERTO_POR_BECA` ($0.00) como adeudo, con CLABE y “falta pagar”. Se usa `ESTADOS_PAGO_SALDADO` y filtro `monto_neto > 0` en pagos, titulación, constancias y cartera. | ✅ | `agentes_uni.py:300-320`, `:502-545`, `:660-690`, `:704-760`, `:1046-1095` | `test_cubierto_por_beca_no_cuenta_como_adeudo` |
| 6 | **Carlos §6/Q1/Q6/Q7** | “5 de 7 pagados”, cargo 5.º $0.00 y No Adeudo bloqueado con beca 100%. Ahora “saldados (pagados o cubiertos)”, sin CLABE y No Adeudo disponible. | ✅ | `agentes_uni.py:2241-2285`, `:660-690` | Mismo test |
| 7 | **Carlos N3** | “¿Cuál es mi grupo, turno, aula y horario?” omitía turno/aula/docente. Corregido en la plantilla de horario. | ✅ | `agentes_uni.py:2353-2395` | `test_horario...` |
| 8 | **Control R5-6** | `SE1R5-G2` (sufijo alfanumérico) se ignoraba y respondía por el foco. `_extraer_matriculas` acepta sufijos alfanuméricos y descarta claves de materia. | ✅ | `agentes_uni.py:3043-3062` | `test_matricula_alfanumerica_explicita` |
| 9 | **Control R5-6** | Alumno con matrícula alfanumérica sigue recibiendo guardia de privacidad; personal con permiso consulta el expediente pedido. | ✅ | `agentes_uni.py:3043-3062`, `:3130-3220` | Mismo test |
| 10 | **Control R5-8** | Columnas del CSV de adeudos estaban desordenadas y decían `estado` en vez de `fecha_vencimiento`. Ahora se enumeran en el orden real. | ✅ | `agentes_uni.py:2662-2765` | `test_csv_columnas_reales_y_bitacora_con_valores` |
| 11 | **Finanzas NB-R5-7** | El chat no enumeraba columnas del CSV de ingresos. Ahora lista `matricula, nombre, plantel, concepto, monto_neto, metodo_pago, folio_caja, clave_rastreo_cep, fecha_pago`. | ✅ | `agentes_uni.py:2662-2765` | Mismo test |
| 12 | **Finanzas NB-R5-7**, **Control R5-?** | La bitácora sólo enumeraba nombres de campo. Ahora consulta la última operación real y devuelve `ip_origen`, `sesion_id`, `folio_documento`, actor, herramienta y fecha. | ✅ | `agentes_uni.py:2662-2765` | Mismo test |
| 13 | **Finanzas NB-R5-5** | “¿Cómo registro un pago en ventanilla y qué folio de caja se genera?” respondía el expediente. Ahora explica `VENTANILLA`, folio `CAJA-UNI-…`, que no usa CEP SPEI y que el chat no escribe. | ✅ | `agentes_uni.py:2662-2690` | `test_folio_de_caja_y_compuestas` |
| 14 | **Finanzas NB-R5-6**, **§4-N7** | Pregunta que menciona “constancia” perdía beca+deuda. La compuesta ahora ejecuta pagos + becas + constancias. | ✅ | `agentes_uni.py:2782-2860` | `test_folio_de_caja_y_compuestas` |
| 15 | **Finanzas NB-R5-3** | Crew reportaba $3,400 (Control) y $3,850 (Finanzas). El bloque Control ahora usa `adeudo_total_neto` (incluye extraordinarios). | ✅ | `agentes_uni.py:2527-2540` | `test_crew_usa_un_solo_adeudo_neto` |
| 16 | **Finanzas NB-R5-8** | `tools_ejecutadas` del crew tenía 7 entradas para 4 etapas. Se deduplican trazas por herramienta+args+resultado y por etapa. | ✅ | `agentes_uni.py:3679-3750` | `test_crew_usa_un_solo_adeudo_neto` |
| 17 | **Control §5 Q2** (cosmético) | “1 rechazados / pendientes”. Ahora “1 rechazado(s) / pendiente(s)”. | ✅ | `agentes_uni.py:2600-2625` | Manual 8002 |
| 18 | **Control §6.1 #4** | `fuentes` ya se devuelve en chat/crew (4b); el render en la UI es de FRONT. | ⏭️ Requiere OpenCode-FRONT | `agentes_uni.py:100-143` | Manual 8002 |
| 19 | **Carlos N1**, **Alejandro R5-1** (datos de origen) | El chat depende de `resumen_pagos.adeudo_total_neto`, `ESTADOS_PAGO_SALDADO` y horario dinámico de AGY; si cambian, puede desalinearse. | ✅ (verificado con el código actual) | `database.py`, `agentes_uni.py:502-545` | `test_cubierto...`, `test_horario...` |
| 20 | **Alejandro R5-2/R5-3**, **Control R5-1..R5-5**, **Finanzas NB-R5-2/NB-R5-4** | No son chat: turno/plantel al reinscribir, grupos de otra carrera, cierre de acta, captura fuera de plan, `BAJA_DEFINITIVA`, roster, `PAGO_SPEI` etiquetado en caja. | ⏭️ Requiere AGY | `database.py`, `modulos_uni.py`, `comprobantes_pdf.py` | — |
| 21 | **Carlos N2/N4/N5/N6**, **Alejandro R5-2/R5-3**, **Control R5-1/R5-2/R5-3/R5-4/R5-5/R5-10/R5-11** | Ídem: cambios de núcleo/grupos/documentos; el chat ya muestra lo que expone la BD. | ⏭️ Requiere AGY | `database.py`, `modulos_uni.py`, `comprobantes_pdf.py` | — |
| 22 | **Encargo R6b: `UNIFLOW_LLM_DISABLED=1`** | Modo sin Ollama/Vercel. En `agentes_uni.py` se omite Jev y la reescritura de tono, y la ruta general devuelve el mensaje honesto de disponibilidad determinista. En `mini_crew_local.py`, `Agent.execute_task` corto-circuita a la primera herramienta determinista. Se probó con `OLLAMA_BASE_URL=http://127.0.0.1:9` y `LocalLLM.chat` prohibido. | ✅ | `agentes_uni.py:18`, `:200-202`, `:3413`, `:3568`, `:3657-3685`; `mini_crew_local.py:431-460` | `test_modo_sin_llm_responde_determinista_y_no_llama_ollama` |

## 3. Detalle del comportamiento verificado en 8002

- Horario con “horas, aula y docente” → `consultar_horario_lectura`; respuesta con `turno VESPERTINO`, `aula principal A-101`, `materia — profesor (aula A-L201)`.
- “¿Cuántas horas de servicio social llevo?” → `consultar_servicio_social_lectura` (sin regresión).
- Cargo `CUBIERTO_POR_BECA` → chat de pagos “7 de 7 saldados (1 cubierto al 100% por beca)”, sin CLABE; constancia No Adeudo disponible; cartera sin la fila de $0.
- `SE1R5-G2` → personal con permiso consulta esa matrícula; alumno recibe guardia de privacidad.
- “Ingresos + corte + cartera” → ambas herramientas, con `fuentes`.
- “CSV de adeudos” → columnas reales terminando en `fecha_vencimiento`; “CSV de ingresos” incluye `metodo_pago` y `folio_caja`.
- “¿Quién autorizó el último pago y desde qué IP/sesión?” → valores reales de la última fila de `bitacora_agentes`.
- “Pago en ventanilla / folio de caja” → `VENTANILLA`, `CAJA-UNI-…`, sin CEP SPEI.
- “Beca + deuda + constancia” → pagos + becas + constancias.
- Crew real → un solo adeudo neto, 4 etapas y `tools_ejecutadas` sin duplicados, tercera persona.

## 4. Anti-regresión

- No se debilitó RBAC: alumno sigue bloqueado de matrículas ajenas, `docente` no ve finanzas y el personal conserva sus permisos.
- No se tocó CEP, ledger, folios ni inmutabilidad de AGY.
- El chat/crew siguen siendo solo lectura; las herramientas de escritura no se exponen a los agentes.

## 5. Pruebas

```bash
.venv/bin/pytest -q tests/test_r6_chat.py
# 7 passed

.venv/bin/pytest -q tests/test_r3_chat.py tests/test_r4_chat.py tests/test_r5_chat.py tests/test_r6_chat.py
# 38 passed

.venv/bin/pytest -q
# 97 passed
```

La suite completa quedó en verde al cierre. Durante la ronda aparecieron fallos transitorios de AGY (columna `creado_por` en `inscripciones_cuatrimestre`, tests `test_r4_core`, `test_r4b_core` y `test_r6_core`); AGY los corrigió y la última ejecución ya no reporta fallos. No se editaron archivos de otros dueños.

## 6. Requiere otro dueño

| Dueño | Pendiente |
|---|---|
| **AGY** | Turno/plantel al reinscribir (`R5-2`), grupos de otra carrera/plantel (`R5-2/R5-3/R5-5/R5-10/R5-11`), cierre de acta consciente de carga (`R5-1`), bloqueo de `BAJA_DEFINITIVA`, captura de materias de grupo fuera de plan (`NB-R5-2`), etiqueta pública caja vs SPEI (`NB-R5-4`), fixture de titulación observable (`N19`). |
| **OpenCode-FRONT** | Renderizar el campo `fuentes` en la UI del chat (la API ya lo entrega). |

## 7. Archivos modificados

- `agentes_uni.py` — horario/aula/docente, CUBIERTO en pagos/titulación/constancias/cartera, un solo adeudo en crew, matrículas alfanuméricas, CSV/bitácora/ventanilla y compuestas.
- `mini_crew_local.py` — corto-circuito `UNIFLOW_LLM_DISABLED` en `Agent.execute_task`; el crew conserva las guardias de `agentes_uni.py`.
- `tests/test_r6_chat.py` — 7 pruebas nuevas.
- `auditoria_roles/ronda6/opencode_chat.md` — este reporte.
