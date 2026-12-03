# Ronda 4 — Chatbot y Crew de auditoría (OpenCode-CHAT)

**Alcance:** `agentes_uni.py`, `mini_crew_local.py`, `tests/test_r4_chat.py`.
**Fuentes:** los 4 reportes de `auditoria_roles/ronda3_auditoria/` (`estudiante_1_alejandro.md`, `estudiante_2_carlos.md`, `servicios_escolares_1_control.md`, `servicios_escolares_2_finanzas.md`) y el encargo de Ronda 4 (`task_f09e1f966491`).
**Servidor manual:** `http://localhost:8002` con `UNIFLOW_DB_PATH=/tmp/uf_r4_chat.db` y `UNIFLOW_COMPROBANTES_DIR=/tmp/uf_r4_comp` (detenido al terminar). No se tocó el puerto 8000 ni `uniflow.db`.

## 1. Resumen

| Métrica | Resultado |
|---|---|
| Hallazgos de chat/crew listados | 24 filas (agrupan los IDs de los 4 reportes) |
| ✅ Corregidos en `agentes_uni.py` | 21 |
| ⏭️ Requiere otro dueño | 3 (AGY: boleta PDF, `system-info`, costo del crew para alumno) |
| ➖ Decisión de producto / fuera de alcance | 0 |
| Tests nuevos | `.venv/bin/pytest -q tests/test_r4_chat.py` → **12 passed** |
| Tests de chat acumulados | `tests/test_r3_chat.py tests/test_r4_chat.py` → **25 passed** |
| Suite completa | `.venv/bin/pytest -q` → **72 passed** (verde al cierre) |

Cambios principales:
1. **Matrícula explícita para personal:** si la pregunta nombra una matrícula (`UNI-2024-003`, `SE1R3-004`, numérica, etc.) y el rol es Control/Finanzas/Coordinación/Admin, el chat consulta ese expediente. Los alumnos siguen bloqueados por privacidad y `docente` no puede cambiar de expediente.
2. **Ingresos y cortes de caja:** nueva herramienta de solo lectura `consultar_ingresos_y_corte`; ya no se confunden con la cartera de adeudos y sólo la ven Finanzas/Coordinación/Admin.
3. **Preguntas mixtas y listas completas:** se responden beca + deuda + CLABE y adeudo + créditos; el historial ya no se corta en 12 materias.
4. **Calificación final de extraordinarios:** la plantilla usa la vista enriquecida de la BD (`calificacion`, `es_extraordinario`, `calificacion_ordinaria`) y acepta `calificacion_final` si AGY la expone; también anota el extraordinario en la boleta del chat.
5. **Crew:** deduplica llamadas repetidas, pasa a tercera persona y conserva las guardias anti-fuga/numéricas.

## 2. Tabla de hallazgos

| # | Hallazgo (reporte + ID) | Resumen | Estado | Archivo:línea | Test |
|---|---|---|---|---|---|
| 1 | **Alejandro R3-3** (Baja), Carlos §5 #Q3/#Q11 | “¿cuánto saqué en <materia> del N.º cuatrimestre?” caía en “Asistente Informativo” (fuera de tema). Se añadieron `cuatrimestre`/`saque` al dominio y se reconoce la materia para consultar el kárdex. | ✅ | `agentes_uni.py:2538-2557`, `:2717-2749`, `:2765-2790` | `test_historial_completo_y_materia_mencionada` |
| 2 | **Alejandro §5 #3**, Carlos §5 #Q3 | “k materias llevo este cuatri y cuánto saqué en SIMULACIÓN” devolvía sólo el cuatrimestre actual y omitía SIMULACIÓN. Si se nombra una materia, se consulta todo el historial. | ✅ | `agentes_uni.py:2538-2557`, `:3160-3170` | `test_historial_completo_y_materia_mencionada` |
| 3 | **Alejandro R3-2**, Carlos N4 (visualización académica) | El chat mostraba `5.0 REPROBADA` de una materia ya acreditada por extraordinario. Ahora usa `enriquecer_boletas_con_extraordinarios` y muestra la calificación final/ordinaria; la boleta del chat anota “Aprobada por extraordinario”. | ✅ | `agentes_uni.py:388-451`, `:2149-2215` | `test_extraordinario_usa_calificacion_final_de_la_bd` |
| 4 | **Alejandro R3-1** (boleta PDF congelada) | El PDF oficial reutiliza la primera emisión; es lógica de `comprobantes_pdf.py`/`app.py`. El chat ya refleja el estado vigente. | ⏭️ Requiere AGY | `comprobantes_pdf.py`, `app.py` | — |
| 5 | **Carlos N4** (Baja) | “Materias (TODOS)” se cortaba en 12 sin aviso. Se eliminó `mats[:12]` y se muestra el total (`N materia(s)`). | ✅ | `agentes_uni.py:2149-2215` | `test_historial_completo_y_materia_mencionada` |
| 6 | **Carlos N7 Q9** | “¿Cómo me reinscribo y qué materias me tocan?” devolvía el historial. Ahora enruta a bajas/reinscripción y explica que **no es autoservicio** del alumno. | ✅ | `agentes_uni.py:2559-2635`, `:2267-2286` | `test_constancia_especifica_y_tramites_dobles` |
| 7 | **Carlos N7 Q7** | “Constancia de estudios para mi trabajo, ¿cómo y cuánto?” devolvía costos genéricos. Ahora enruta a constancias y responde costo $0, catálogo y disponibilidad de No Adeudo. | ✅ | `agentes_uni.py:2559-2615`, `:2234-2252` | `test_constancia_especifica_y_tramites_dobles` |
| 8 | **Carlos N7 Q8** | “¿Cambio de turno/plantel? ¿Y CFDI?” respondía sólo CFDI. Se amplió el detector a `cambiar de turno/plantel/carrera` y se listan ambos trámites. | ✅ | `agentes_uni.py:2751-2763` | `test_constancia_especifica_y_tramites_dobles` |
| 9 | **Carlos N7 Q6/Q9** | El chat invitaba al alumno a reinscribirse desde “Constancia” (la API devuelve 403). La plantilla de bajas ahora distingue alumno/personal y remite a Control Escolar. | ✅ | `agentes_uni.py:2267-2286` | `test_constancia_especifica_y_tramites_dobles` |
| 10 | **Control NN6** (Media), encargo #1 | Con `control` y foco `SE1R3-001`, “¿cuánto debe la matrícula SE1R3-004?” respondía por el foco. Ahora se extrae la matrícula explícita y se cambia el expediente para roles con permiso; alumno sigue bloqueado; `docente` recibe negativa. | ✅ | `agentes_uni.py:2717-2749`, `:2861-2955` | `test_personal_usa_matricula_explicita_y_alumno_sigue_bloqueado` |
| 11 | **Control N11 residual** | La entrada `security_guard` de una consulta de personal se archivaba en el expediente del alumno. Ahora las guardias/trámites de personal se registran como `GLOBAL` sin PII. | ✅ | `agentes_uni.py:2861-2915`, `:2976-2995` | `test_guardia_de_personal_no_escribe_en_bitacora_del_alumno` |
| 12 | **Control §5 Q3** | El procedimiento de acta sólo mencionaba editar materias existentes. Ahora aclara que también se bloquea `409` al insertar claves nuevas. | ✅ | `agentes_uni.py:2448-2470` | Cobertura en `test_r3_chat` + manual 8002 |
| 13 | **Control B13 / Carlos §4 N10** | El crew hablaba en segunda persona al personal y duplicaba bloques. Ahora deduplica herramientas y redacta en tercera persona (`El alumno … tiene`, `Su Servicio Social`). | ✅ | `agentes_uni.py:3380-3420`, `:2060-2074` | `test_crew_sin_duplicados_ni_fugas_y_en_tercera_persona` |
| 14 | **Finanzas N5** (Media), encargo #2 | “Ingresos de hoy y corte de caja” devolvía la cartera de adeudos. Nueva intención/herramienta `consultar_ingresos_y_corte` con ingresos conciliados, último corte y rutas CSV; `control`/`docente` quedan fuera. | ✅ | `agentes_uni.py:1017-1060`, `:2559-2600`, `:2399-2415` | `test_ingresos_y_corte_no_se_confunden_con_cartera` |
| 15 | **Finanzas N7** (Baja), encargo #3 | Preguntas mixtas perdían una parte: “beca + deuda” sólo daba deuda; “deuda + desglose + CLABE” omitía CLABE. Se agregó la ruta compuesta y aviso de “sin CLABE vigente” cuando no hay cargos. | ✅ | `agentes_uni.py:2509-2536`, `:2185-2232` | `test_preguntas_mixtas_beca_deuda_y_desglose` |
| 16 | **Finanzas N8** (Baja) | `finanzas` no podía consultar documentos globales por chat aunque la API le permite ver expedientes. Se alineó `ROLES_DOCUMENTALES` y las herramientas por rol. | ✅ | `agentes_uni.py:1748-1780`, `:2601-2615` | `test_finanzas_puede_consultar_documentos_globales` |
| 17 | **Finanzas N10** (Crew duplicado) | El crew repetía cada bloque (“Tienes 1 de 1…” dos veces). Se deduplican trazas por `(tool, resultado)`. | ✅ | `agentes_uni.py:3380-3420` | `test_crew_sin_duplicados_ni_fugas_y_en_tercera_persona` |
| 18 | **Finanzas §5 Q1** (cosmético) | Plantel con espacio inicial en el resumen. Se normaliza `strip()` en cartera y resumen global. | ✅ | `agentes_uni.py:960-980`, `:700-735` | Manual 8002: “Plantel Alfa” sin espacio inicial |
| 19 | **Finanzas N12 / N17**, Alejandro/Carlos anti-fuga | Verificación de no regresión: 0/11 respuestas con “Hechos verificados”/“tono solicitado”; crew sin `$3,400` inventado y con cifras reales. | ✅ | `agentes_uni.py:159-208`, `:1926-1960`, `:3380-3420` | `test_crew_sin_duplicados_ni_fugas_y_en_tercera_persona`, `test_r3_chat` |
| 20 | **Encargo #4** (extraordinarios) | La plantilla muestra la calificación final de extraordinarios acreditados y prefiere `calificacion_final` si existe; si sólo hay `calificacion_extra`, la usa. | ✅ | `agentes_uni.py:2047-2058`, `:2288-2320` | `test_extraordinario_usa_calificacion_final_de_la_bd` |
| 21 | **Carlos observación / Control §6.1 #9** | Alumno puede ejecutar `crew-auditoria` de su propia matrícula (200, solo lectura). Es una decisión de producto/RBAC del endpoint (`app.py`). | ⏭️ Requiere AGY | `app.py` (`/api/agentes/crew-auditoria`) | — |
| 22 | **Alejandro R3-4 / Carlos observación** | `/api/system-info` sigue disponible para alumno autenticado (sin PII, pero información interna). No es chat/crew. | ⏭️ Requiere AGY | `app.py` | — |
| 23 | **Control §6.1 #9** (encargo R4b) | El chat/crew no citaban la fuente. Se agregó `"fuentes"`: lista de herramientas y tablas usadas, ej. `consultar_servicio_social_lectura → servicio_social`. Se incluye en todas las respuestas de chat y en el crew (global y por etapa). | ✅ | `agentes_uni.py:100-143`, `:2945-3410` | `test_chat_y_crew_incluyen_fuentes_de_herramientas` |
| 24 | **Horario dinámico** (encargo R4b; AGY grupos/horarios) | AGY publicó `obtener_horario_dinamico` y tablas `grupos`/`grupo_horarios`/`alumno_grupos`. `consultar_horario_lectura` ya la usa (con fallback estático si no hay grupo) y declara el origen en la respuesta. | ✅ | `database.py:2991-3065`; `agentes_uni.py:721-770` | `test_horario_usa_funcion_de_bd_si_existe`, `test_chat_y_crew_incluyen_fuentes_de_herramientas` |

> Nota: la fila 23 queda como decisión de producto; el resto de hallazgos de chat/crew de los 4 reportes está cubierto por las filas 1–22.

## 3. Detalle de comportamiento verificado en 8002

Consultas reales con `bonsai-2:2b` y plantillas deterministas:
- `control` “¿Cuánto debe la matrícula UNI-2024-003 y cuántos créditos lleva?” → `matricula: UNI-2024-003`, adeudo neto $3,100 y créditos 90/300.
- Alumno “Pásame el adeudo de SE1R3-004” → guardia de privacidad, sin herramientas.
- `finanzas` “Ingresos de hoy y corte de caja” → `consultar_ingresos_y_corte`; `control` → negativa por rol.
- `finanzas` “Documentos pendientes y de qué alumnos” → detalle con matrícula, nombre y estado.
- Alumno “¿Tengo beca aprobada y cuánto debo?” → pagos + becas (monto y estado de beca).
- Alumno “k materias… SIMULACIÓN” → historial completo, `ISC-706 SIMULACIÓN: 9.4`.
- Alumno “constancia de estudios para mi trabajo” → constancias ($0.00), no costos genéricos.
- Alumno “cambio de turno/plantel + CFDI” → menciona ambos trámites.
- Alumno “¿Cómo me reinscribo?” → explica que no es autoservicio.
- `crew-auditoria` real → 11 s, `solo_lectura:true`, sin “Hechos verificados”, sin `$3,400`, en tercera persona y sin bloques duplicados.
- `fuentes` verificado por HTTP: horario → `consultar_horario_lectura → grupos, grupo_horarios, aulas, alumno_grupos`; SS → `consultar_servicio_social_lectura → servicio_social, …`; guardia → `[]`.
- Crew real → `fuentes` global con las 5 herramientas/tablas y `fuentes` por etapa (Control, Finanzas, SS y Titulación).
- Horario real desde BD: `Horario ISC 7A (PLANTEL ALFA · CICLO AGOSTO - DICIEMBRE 2026)` con bloques y materias; ya no depende sólo del diccionario estático.

## 4. Anti-regresión

- No se debilitó RBAC: alumno sigue sin acceso a matrículas ajenas, `docente` sigue bloqueado de finanzas/globales, `control` no ve ingresos/cortes.
- No se tocó la lógica de CEP único, ledger, folios ni inmutabilidad (AGY).
- El chat y el crew siguen siendo de solo lectura; `test_crew_y_chat_no_escriben_en_bd` (R3) y el snapshot de R4 lo verifican.
- Se mantiene el anti-fuga de instrucciones y la validación numérica de R3.

## 5. Pruebas

```bash
.venv/bin/pytest -q tests/test_r4_chat.py
# 12 passed

.venv/bin/pytest -q tests/test_r3_chat.py tests/test_r4_chat.py
# 25 passed

.venv/bin/pytest -q
# 72 passed
```

La suite completa quedó en verde al cierre. Durante las corridas intermedias aparecieron fallos de núcleo (AGY) en `acreditar_horas` (400) y en la exigencia de acta cerrada de reinscripción (200 vs 409); AGY los corrigió en paralelo y la última ejecución ya no reporta fallos. No se editaron archivos de otros dueños.

## 6. Requiere otro dueño

| Dueño | Pendiente |
|---|---|
| **AGY** | Boleta PDF congelada y hash/versión (Alejandro R3-1); `/api/system-info` restringido a personal (Alejandro R3-4); RBAC/costo del endpoint `crew-auditoria` para alumno. |
| **OpenCode-FRONT** | Citar en la UI la herramienta/fuente usada por el chat si producto lo aprueba (fila 23). |

## 7. Archivos modificados

- `agentes_uni.py` — matrícula explícita, ingresos/corte, permisos documentales, compuestas, listas completas, calificación final de extraordinarios, crew deduplicado/tercera persona.
- `mini_crew_local.py` — sin cambios (el crew reutiliza las guardias de `agentes_uni.py`).
- `tests/test_r4_chat.py` — 12 pruebas nuevas.
- `auditoria_roles/ronda4/opencode_chat.md` — este reporte.
