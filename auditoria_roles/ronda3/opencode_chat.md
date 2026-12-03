# Ronda 3 — Chatbot y Crew de auditoría (OpenCode-CHAT)

**Alcance:** `agentes_uni.py`, `mini_crew_local.py`, `tests/test_r3_chat.py`.
**Fuentes:** los 4 reportes de ronda 2 (`estudiante_1_alejandro.md`, `estudiante_2_carlos.md`, `servicios_escolares_1_control.md`, `servicios_escolares_2_finanzas.md`) y el encargo de Ronda 3 (`task_6bea5c7ff85d`).
**Servidor manual:** `http://localhost:8002` con `UNIFLOW_DB_PATH=/tmp/uf_chat.db` y `UNIFLOW_COMPROBANTES_DIR=/tmp/uf_chat_comp` (detenido al terminar). No se tocó el servidor del puerto 8000 ni `uniflow.db`.

## 1. Resumen

| Métrica | Resultado |
|---|---|
| Hallazgos de chat/crew listados | 20 filas (agrupan 30+ IDs de ronda 2) |
| ✅ Corregidos en `agentes_uni.py` / `mini_crew_local.py` | 18 filas (4 de ellas con una parte pendiente de AGY) |
| ⏭️ Requiere otro dueño (total o parcial) | 4 filas: 11, 17, 19 y 20 |
| ➖ Decisión de producto / fuera de alcance | 0 |
| Tests propios | `.venv/bin/pytest -q tests/test_r3_chat.py` → **13 passed** |
| Suite completa | `.venv/bin/pytest -q` → **50 passed** (incluye los 13 de chat/crew y los de AGY/FRONT) |

Principales cambios:
1. **Anti-fuga en dos capas:** prompt sin etiquetas internas + `_strip_meta_texto`/`_contiene_meta_texto` con lista de patrones; si el LLM insiste en meta-texto se usa la plantilla determinista. Las consultas cualitativas (becas, bajas, costos, constancias, titulación, etc.) ya no se reescriben con LLM (`TOOLS_SIN_REESCRITURA`).
2. **Adeudo neto:** `_calcular_adeudo_neto` consume `database.calcular_adeudo_neto` (ya publicada por AGY, retorna dict con `adeudo_total_neto`), con respaldo a `obtener_resumen_alumno`. Se aplica al chat de pagos, becas, titulación y cartera global.
3. **Modo ventanilla natural:** detección por intención (cartera/adeudos, documentos, alumnos sin SS, trámites), nuevas herramientas de solo lectura y bloqueo financiero para `docente`.
4. **Costos reales:** nueva herramienta `consultar_costos_tramites` lee el costo de extraordinario y constancias del sistema; la credencial se reporta como “sin costo configurado”, sin inventar.
5. **Crew:** reutiliza saneado, anti-fuga, validación numérica y plantilla determinista por etapa; no escribe en BD.

## 2. Tabla de hallazgos

| # | Hallazgo (reporte + ID / ronda 1) | Resumen | Estado | Archivo:línea | Test que lo cubre |
|---|---|---|---|---|---|
| 1 | **E2-N4** (Media), **SE2-N12** (Media), fuga transversal en SE1 §5 / SE2 §5; encargo R3 #1 | 4/10 respuestas filtraban “Claro, aquí tienes los hechos redactados con el tono que solicitaste”, “**Hechos verificados:**”, “Te he reescrito los hechos…”. Se eliminó el preámbulo del prompt, se agregó post-procesado por patrones y rechazo del meta-texto; si persiste, se responde con la plantilla determinista. | ✅ Corregido | `agentes_uni.py:159-208` (detección/recorte), `:1923-1956` (validador), `:2842-2869` (prompt + fallback) | `test_sanitizar_elimina_preambulos_meta_y_no_corrompe_materias`, `test_chat_descarta_fuga_de_prompt_y_usa_plantilla`, `test_crew_reutiliza_guardias_antifuga_y_numericas` |
| 2 | **E1-N2** (Media-Alta), **E2-N5** (Media-baja), encargo R3 #2 | El chat/titulación usaban `pagos_cuatrimestres.monto` bruto ($3,450) en vez del neto con beca/recargo ($2,415). Ahora `_construir_faltantes_titulacion` y la plantilla de pagos usan `calcular_adeudo_neto`/`calcular_detalle_pago` y muestran “adeudo neto”. | ✅ Corregido (chat y titulación) | `agentes_uni.py:210-251`, `:253-282`, `:2000-2038` | `test_adeudo_neto_con_beca_y_recargo_y_pregunta_mixta` |
| 2b | **E1-N2**, misma fila, lado documento | La Constancia de No Adeudo ya usa el adeudo neto: AGY la corrigió en `app.py` con `calcular_adeudo_neto` (respuesta 409 incluye el neto). Verificado en código; no se editó por regla de propiedad. | ✅ Corregido por AGY | `app.py:592-597` | Cobertura de AGY (`tests` de núcleo) |
| 3 | **E2-N6** (Baja), encargo R3 #3 | “¿Cuánto debo ahora, ya con mi beca aplicada?” devolvía la lista de becas sin monto. El enrutador ahora prioriza adeudo/pagos sobre “beca”; la plantilla siempre incluye el monto neto y el desglose beca/recargo. | ✅ Corregido | `agentes_uni.py:2328-2478` (orden de intenciones), `:2000-2038` | `test_adeudo_neto_con_beca_y_recargo_y_pregunta_mixta`, `test_adeudo_indica_si_no_hay_recargos` |
| 4 | **E2-N9** (Baja, parte chat), **E1-N12** (Baja) | El chat listaba todas las becas con IDs internos (`#10`, `#9`) incluidas rechazadas y no explicaba cómo solicitar otra. Ahora la plantilla resume sólo aprobadas/en trámite, elimina `#id`, incluye adeudo neto y la ruta “Finanzas → Solicitar Beca”. | ✅ Corregido (presentación); la unicidad de becas es de AGY | `agentes_uni.py:2091-2119`, `:199-208` | `test_becas_incluye_adeudo_neto_y_guia_sin_ids_internos` |
| 5 | **E1-N7** (Baja-Media) | `_sanitizar_respuesta_chat` reemplazaba “base de datos” por “tu expediente”, corrompiendo materias (“ISC-704 tu expediente II”). Se eliminó el reemplazo global; los códigos internos siguen mapeados. | ✅ Corregido | `agentes_uni.py:199-208` | `test_sanitizar_elimina_preambulos_meta_y_no_corrompe_materias` |
| 6 | **E1-N4/N7** (chat), encargo R3 #3 | En 9.º sin materias, el chat decía sólo “No hay materias registradas para el filtro (9)”. Ahora añade el último cuatrimestre con materias registradas para orientar al alumno. La causa de fondo (reinscripción sin materias) sigue en AGY. | ✅ Corregido (chat) | `agentes_uni.py:383-430`, `:2039-2073` | Manual puerto 8002: “k materias llevo este cuatri…” devolvió 7.º y SIMULACIÓN 9.4 |
| 7 | **E2 §5 Q1**, **SE2 §5 Q6** | Preguntas de “¿cuánto debo?” no respondían recargos, y “beca + recargo” se confundía. La plantilla indica explícitamente si hay o no recargos por mora y su importe en el desglose. | ✅ Corregido | `agentes_uni.py:2000-2038` | `test_adeudo_indica_si_no_hay_recargos` |
| 8 | **SE2-N13** (Media), encargo R3 #4 | Preguntas naturales de cartera (“Necesito la cartera total por plantel…”) caían al expediente individual. Se amplió la detección por intención (cartera, morosos, “cuánto suman”, “alumnos con adeudo”, ingresos) y se agregó resumen por plantel/carrera. | ✅ Corregido | `agentes_uni.py:913-1005`, `:2328-2420` | `test_ventanilla_lenguaje_natural_y_roles` |
| 9 | **SE1-B13 / §5 P2**, encargo R3 #4 | “Documentos pendientes de revisión” sólo daba conteos. La plantilla ahora lista los primeros 10 documentos con matrícula, nombre, etiqueta y estado. | ✅ Corregido | `agentes_uni.py:2216-2229`, `:739-770` | `test_ventanilla_documentos_incluye_detalle` |
| 10 | Encargo R3 #4 (nuevo) | No había consulta de “alumnos sin servicio social”. Se agregó `consultar_alumnos_sin_servicio_social` (solo lectura) con filtro por carrera/plantel/matrícula y gating de rol. | ✅ Corregido | `agentes_uni.py:1047-1115`, `:2185-2199` | `test_ventanilla_lenguaje_natural_y_roles` |
| 11 | **SE1-B13 / §5 P5**, **SE2-N10** (parte chat), encargo R3 #4 | `docente` podía recibir herramientas globales financieras en la ruta general y consultar cartera. Se filtró `STAFF_VENTANILLA_TOOLS` por rol: `docente` no recibe herramientas globales y la intención financiera responde “no tiene permisos”. El resumen HTTP de docente (`app.py`) sigue siendo de AGY. | ✅ Corregido (chat/crew); endpoint ⏭️ Requiere AGY | `agentes_uni.py:1683-1697`, `:2328-2365` | `test_ventanilla_lenguaje_natural_y_roles` |
| 12 | **SE1 §5 P3/P7/P9/P10** | Preguntas de procedimiento (“¿cómo cierro el acta?”, “¿puedo emitir no adeudo con deuda?”, “baja definitiva y reinscripción”, “quién autorizó un pago / bitácora”) devolvían datos de un alumno o el saldo. Se agregó respuesta determinista de procedimiento/política, sin herramientas y sin PII. | ✅ Corregido | `agentes_uni.py:2246-2306`, `:2738-2760` | `test_ventanilla_procedimientos_no_devuelven_datos_de_un_alumno` |
| 13 | **SE1 §5 P6** | Pregunta compuesta “cuánto debe y cuántos créditos lleva” omitía el adeudo (o truncaba). Se agregó ruta compuesta que ejecuta pagos + boleta y une ambas plantillas. | ✅ Corregido | `agentes_uni.py:2308-2326`, `:2762-2795` | `test_consulta_compuesta_adeudo_y_creditos_responde_ambos` |
| 14 | **SE1 §5 P8**, encargo R3 #5 | “Reporte CSV de adeudos” no indicaba cómo obtenerlo. La plantilla de adeudos incluye la ruta `GET /api/reportes/adeudos?formato=csv` y la respuesta procedimental para CSV. | ✅ Corregido | `agentes_uni.py:2164-2184` (adeudos), `:2291-2299` | `test_ventanilla_procedimientos_no_devuelven_datos_de_un_alumno` (+ manual) |
| 15 | **E2 §5 Q7/Q8**, **SE2 §5 Q7**, encargo R3 #5 | El chat no daba el costo del extraordinario ($450) ni aclaraba el de la credencial. Nueva herramienta `consultar_costos_tramites` lee el costo de extraordinario y constancias del sistema; la credencial se reporta “sin costo configurado”, sin inventar precio. | ✅ Corregido | `agentes_uni.py:869-911`, `:2200-2215`, `:2121-2141` | `test_costos_tramites_desde_datos_del_sistema` |
| 16 | **E2 §5 Q4/Q9** | Respuestas de baja temporal no explicaban efectos ni fechas. La plantilla indica que la baja temporal bloquea pagos/constancias y que el sistema no registra fechas ni periodos de reinscripción (se remite a ventanilla). | ✅ Corregido | `agentes_uni.py:2111-2120` | Manual + `test_ventanilla_lenguaje_natural_y_roles` (ruta de bajas) |
| 17 | **SE1-N11** (Media, parte chat), encargo R3 #7 | Las consultas globales de ventanilla se registraban en la bitácora del alumno enfocado y copiaban nombres/matrículas de terceros en `detalle`. Ahora se registran como `GLOBAL` con detalle redactado (sin PII). El resumen HTTP sigue devolviendo bitácora al alumno (AGY). | ✅ Corregido (chat/crew); resumen ⏭️ Requiere AGY | `agentes_uni.py:1645-1653`, `:1694-1716`, `:2886-2906` | `test_ventanilla_global_no_escribe_bitacora_del_alumno_ni_filtra_pii` |
| 18 | **SE2-N17** (Baja), encargo R3 #6 | El crew alucinaba (“Horas pendientes de validación: 480”, “requiere pago de $3,400”) y reutilizaba el generador sin validaciones. Ahora cada etapa pasa por anti-fuga + validación numérica + claves obligatorias y cae a la plantilla determinista. | ✅ Corregido | `agentes_uni.py:2969-3080` | `test_crew_reutiliza_guardias_antifuga_y_numericas`, `test_crew_y_chat_no_escriben_en_bd` |
| 19 | **E2-N1/N14** (CEP cruzado y tolerancia de 1 centavo), referidos a `agentes_uni.py` | La herramienta de escritura del agente validaba CEP sólo contra colegiaturas y usaba tolerancia `>0.01`. Se endureció: CEP único global (colegiaturas + extraordinarios), comparación exacta a 2 decimales y `UPDATE … WHERE estado != 'PAGADO_CONCILIADO'` con `rowcount`. El endpoint HTTP usa `database.ejecutar_pago_spei_db` (AGY). | ✅ Corregido en la herramienta; endpoint ⏭️ Requiere AGY | `agentes_uni.py:1174-1239` | Cobertura indirecta (la herramienta no la usan chat/crew); validado con `py_compile` y suite |
| 20 | **E1-N4/N7** (datos 8º/9º sin materias), **E2-N9** (becas múltiples), **SE2-N10** (docente en resumen), **SE1-N11** (resumen expone bitácora) | Causas de fondo en `modulos_uni.py`/`app.py`/`database.py`. El chat ya mitiga su parte (fallback de cuatrimestre, presentación de becas, rol y bitácora), pero la corrección definitiva requiere a AGY. | ⏭️ Requiere AGY | `modulos_uni.py`, `app.py`, `database.py` | — |

## 3. Detalle de decisiones

- **Plantilla determinista para datos cualitativos:** becas, bajas, constancias, extraordinarios, credencial, documentos, horario, costos y titulación no se reescriben con el LLM (`TOOLS_SIN_REESCRITURA`). Así se garantiza que nunca se pierda el dato principal ni se expongan IDs internos.
- **LLM sólo para tono en consultas numéricas:** pagos, servicio social, boleta y cartera siguen pudiendo reescribirse, pero se rechazan si aparece meta-texto, si cambia un número o si falta una clave obligatoria (`CLAVES_REQUERIDAS_POR_TOOL`).
- **Costos sin invención:** extraordinario y constancias se leen de la BD; titulación de `tramites_titulacion.costo_titulacion`; la credencial no tiene columna de costo, por lo que se responde explícitamente “sin costo configurado en el sistema”.
- **Crew determinista:** además de `solo_lectura`, cada etapa se compara contra la salida real de la herramienta; si el LLM alucina o filtra, se sustituye por la plantilla. El snapshot de BD en pruebas confirma cero escrituras.

## 4. Pruebas ejecutadas

### 4.1 Tests propios (en verde)

```bash
.venv/bin/pytest -q tests/test_r3_chat.py
# 13 passed
```

Cubre: anti-fuga, saneado sin corromper materias, adeudo neto con beca/recargo, pregunta mixta “debo + beca”, becas con adeudo y sin IDs, ventanilla natural (cartera, documentos, alumnos sin SS, rol docente), procedimientos de ventanilla, consulta compuesta adeudo+créditos, costos, bitácora global sin PII, crew anti-alucinación y no-escritura.

### 4.2 Prueba real en puerto 8002 (Ollama `bonsai-2:2b`)

Se levantó el servidor con BD propia y se hicieron 8 consultas reales (5 de chat + 2 de seguimiento + 1 crew). Resultados destacados:
- “cuanto debo y a que clabe deposito” → `Adeudo neto pendiente: $3,450.00 MXN`, CLABE 18 dígitos, “No hay recargos por mora”.
- “cuantas horas de servicio social…” → 440/480, 40 faltantes, 0 pendientes de validación.
- “tengo alguna beca aprobada y cómo solicito otra” → “No tienes becas aprobadas… adeudo neto $3,450… Finanzas → Solicitar Beca”.
- “cuanto cuesta un examen extraordinario y la credencial” → $450.00; credencial “sin costo configurado en el sistema”.
- “k materias llevo este cuatri…” → 7.º completo, `ISC-704 BASE DE DATOS II: 9.8`, `ISC-706 SIMULACIÓN: 9.4`.
- `crew-auditoria` real → `solo_lectura: true`, resumen sin “Hechos verificados”, 440/480 y 0 pendientes, sin $3,400 inventado; 8.2 s.
- En ninguna respuesta aparecieron los prefijos de fuga ni “base de datos” corrompido.

### 4.3 Suite completa

```bash
.venv/bin/pytest -q
# 50 passed
```

La suite quedó completamente en verde al cierre de la ronda. Durante las corridas intermedias aparecieron fallos de núcleo (AGY: servicio social, titulación, reinscripción, extraordinarios, revisión documental) y uno de FRONT; AGY y FRONT los corrigieron en paralelo y la última ejecución ya no reporta fallos. No se modificaron archivos de otros dueños.

## 5. Requiere otro dueño

Al cierre de la ronda, el núcleo y el front quedaron en verde y AGY ya había corregido la Constancia de No Adeudo y el acceso de `docente` al resumen. Quedan como seguimiento (no bloquean chat/crew):

| Dueño | Pendiente |
|---|---|
| **AGY** | Verificación final de la bitácora devuelta en `GET /api/alumnos/{mat}/resumen` (el chat ya no escribe consultas globales ahí); RBAC fino del endpoint `crew-auditoria` si se desea impedir que `docente` audite expedientes ajenos; revisión de la idempotencia global de CEP en el endpoint HTTP de pagos (la herramienta del agente ya se endureció). |
| **OpenCode-FRONT** | Credenciales demo publicadas en la pantalla de login (E1-N1); cualquier ajuste visual para citar la herramienta/fuente usada por el chat. |

## 6. Archivos modificados

- `agentes_uni.py` — anti-fuga, adeudo neto, nuevas herramientas de ventanilla y costos, enrutamiento natural/compuesto, procedimientos, bitácora global y guardias del crew.
- `mini_crew_local.py` — sin cambios funcionales (el crew reutiliza las guardias desde `agentes_uni.py`); se verificó que no hay escrituras.
- `tests/test_r3_chat.py` — 13 pruebas nuevas.
- `auditoria_roles/ronda3/opencode_chat.md` — este reporte.
