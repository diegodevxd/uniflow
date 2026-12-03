# Ronda 4 — Correcciones de AGY (Núcleo: datos, reglas de negocio, API y PDF)

**Alcance propio:** `database.py`, `modulos_uni.py`, `app.py`, `comprobantes_pdf.py`, `tests/test_r4_core.py`, `tests/test_r3_core.py`, `tests/test_uniflow.py` y ajuste mínimo de documentación en `README.md`.  
**Fuentes:** `auditoria_roles/ronda3_auditoria/{estudiante_1_alejandro,estudiante_2_carlos,servicios_escolares_1_control,servicios_escolares_2_finanzas}.md` y pendientes cruzados de `auditoria_roles/ronda4/opencode_chat.md`.  
**Estado de BD / servidor demo:** No se detuvo el servidor del puerto `8000` (PID `80166`) ni se regeneró `uniflow.db` ni se tocó `.env`.

---

## 1. Resumen por estado

- **Total de filas en tabla R4 + R4b:** **22 filas** (agrupan todos los hallazgos nuevos/regresiones, parciales/no cerrados y observaciones relevantes de los 4 reportes de ronda 3, pendientes cruzados de `opencode_chat.md` y el cierre en R4b de grupos/aulas/horarios dinámicos + `fuentes` en UI)
  - **✅ Corregido en núcleo AGY / UI R4b (o cerrado en coordinación):** **18 filas** (`16` de R4 + `2` cerradas en R4b: `Control B18 / Carlos §4 Obs` y `UI fuentes`)
  - **⏭️ Exclusivo de otro dueño (`OpenCode-CHAT`):** **1 fila** (resuelta en `agentes_uni.py` / `tests/test_r4_chat.py`, ver `auditoria_roles/ronda4/opencode_chat.md`)
  - **➖ Decisión de producto / fuera de alcance:** **3 filas** (autoservicio de constancias con candados, firma PKCS#7 sin certificados ni librería en entorno, y pasarela Banxico/CFDI/titulación SEP-DGP).
- **Tests propios Ronda 4 + R4b:** `.venv/bin/pytest -q tests/test_r4_core.py` → **6 passed**; `.venv/bin/pytest -q tests/test_r4b_core.py` → **4 passed** (`4.35s`).
- **Suite completa (`.venv/bin/pytest -q`):** **72 passed** (`36.89s`).
- **Pruebas en vivo aisladas (puerto `8001`, `/tmp/uf_agy_r4*.db`):** `/api/system-info` oculta `hardware_objetivo`/`modelos_locales` al alumno (`False`) y los expone a personal (`True`); alta nueva `LIVE-R4B-01` asigna grupo dinámico `ISC 1A` con 4 bloques horarios no nulos (`HORARIO_NOT_NONE= True BLOQUES= 4`). Temporales eliminados.

---

## 2. Tabla completa de hallazgos (Ronda 3 → Ronda 4)

| Hallazgo (reporte + ID) | Resumen | Estado | Archivo:línea | Test que lo cubre |
|---|---|---|---|---|
| **Finanzas N3**, **Finanzas N19** (parcial), **Carlos N6** | Egresado nuevo con 320/320 créditos, SS liberado y adeudo $0 bloqueado en titulación por conteo de filas (`total_pagos >= 9`), mostrando `"Adeudo neto pendiente: $0.00 MXN"`. | ✅ Corregido: `calcular_requisitos_titulacion_lectura` evalúa `adeudo_total_neto == 0`, `cantidad_pendientes == 0` y cobertura del último cuatrimestre del plan (`max(cuatris_pagados) >= plan_cuatris`), sin conteo artificial de filas; `ejecutar_titulacion_db` nunca imprime `"$0.00 pendiente"`. | `database.py:859-910, 3082-3095` | `test_r4_titulacion_egresado_nuevo_y_sin_adeudo_cero` |
| **Finanzas N2** (Alta) | CSV de corte de caja (`/api/cortes-caja/{id}/csv`) leía toda la tabla `ceps_usados` sin filtro y no cuadraba con encabezado ni fecha. | ✅ Corregido: `_consultar_operaciones_corte` unifica la consulta por fecha/histórico/turno (`COMPLETO`/`MATUTINO`/`VESPERTINO`), `generar_corte_caja` persiste el snapshot exacto en `cortes_caja_detalle` y el CSV lee ese mismo detalle; `examenes_extraordinarios` registra `fecha_pago`. | `database.py:691-715`, `modulos_uni.py:1823-2010` | `test_r4_corte_caja_csv_coincide_condonacion_y_beca_pagada` |
| **Finanzas N1** (Alta), **Finanzas N8** (parcial) | `acreditar_horas` permitía acreditar 480 h de golpe con una sola evidencia de 40 h saltando el tope semanal. | ✅ Corregido: `acreditar_horas` solo acredita horas respaldadas por reportes `PENDIENTE_VALIDACION` con `evidencia_captura_id IS NOT NULL` (`<= pend_con_ev`) y aplica tope semanal `<= 40 h` en 7 días también al personal; `liberar` verifica `SUM(VALIDADO con evidencia) >= 480`; `seed_db` siembra respaldos históricos (>7 días). | `database.py:1600-1618, 2875-3025` | `test_r4_servicio_social_estricto_y_tope_semanal_personal`, `test_servicio_social_permisos_y_reglas` |
| **Alejandro R3-1**, **Carlos N1**, **Carlos N5**, **CHAT #4** | Boleta/documentos oficiales congelados tras cambios de calificaciones, dos folios compartiendo `archivo_pdf`, boleta sin `?cuatrimestre` servía cuatrimestre viejo y estatus truncado `"EN CURSO (PARCIA"`. | ✅ Corregido: `documentos_emitidos` agrega `version`, `reemplazado_por` y `contenido_hash`; si datos cambian se genera folio nuevo, archivo único con `{folio}`, `hash_sha256` real del PDF en disco y el folio previo pasa a `REEMPLAZADA`; `/api/verificar/{folio}` reporta `version`, `reemplazada` y `reemplazado_por` (sin PII); boleta sin truncar `"EN CURSO (PARCIAL)"` y sin caché `"Boleta General"` obsoleta. | `database.py:745-765, 951-1045`, `comprobantes_pdf.py:37-80, 197-900`, `app.py:580-660` | `test_r4_documentos_versionados_y_extraordinario_consistente`, `test_r3_ledger_y_folios_inmutables_y_verificacion_sin_pii` |
| **Alejandro R3-2**, **Control NN5** | Extraordinario acreditado (9.0) se reflejaba en promedio/créditos/kárdex, pero `resumen.boletas`, docente y boleta PDF seguían mostrando `5.0 REPROBADA`. | ✅ Corregido: helper único `enriquecer_boletas_con_extraordinarios` preserva `calificacion_ordinaria`/`estado_ordinario` del acta cerrada y proyecta `9.0` + `"ACREDITADA POR EXTRAORDINARIO"` en `obtener_resumen_alumno`, `/api/docente/alumnos/{mat}/academico` y `generar_pdf_boleta` (CHAT ya lo consume también). | `database.py:816-857, 1850`, `modulos_uni.py:950`, `comprobantes_pdf.py:228-310` | `test_r4_documentos_versionados_y_extraordinario_consistente` |
| **Control NN1** (Alta), **Carlos N2**, **Carlos N3** | Cierre de acta con materias `CURSANDO 0.0` las reprobaba irreversiblemente; reingreso desde `BAJA_TEMPORAL` exigía cerrar acta interrumpida. | ✅ Corregido: `cerrar_acta` bloquea `409` si existen `CURSANDO` con calificación `<= 0` en alumno `ACTIVO`; si está en `BAJA_TEMPORAL`/`BAJA_DEFINITIVA` pasan a estado neutro `"BAJA"` (`calificacion: None`, `creditos: 0`, sin impacto en GPA); `reinscribir_alumno` en `BAJA_TEMPORAL` ya no exige cerrar el acta interrumpida y pasa inconclusas a `"BAJA"`. | `database.py:778-857`, `modulos_uni.py:745-775, 1098-1215` | `test_r4_actas_cursando_no_reprobadas_y_reingreso_baja`, `test_modulos_bajas_y_reinscripcion` |
| **Control NN4**, **Finanzas N4**, **Finanzas N20** (parcial) | Deadlock de alumno nuevo sin materias: cerrar acta vacía devolvía `404` y reinscribir exigía acta cerrada (`409`). | ✅ Corregido: `cerrar_acta` sobre cuatrimestre sin materias marca `actas_cuatrimestres='CERRADA'` (`200`, `registros_cerrados: 0`) y `reinscribir_alumno` no bloquea cuando `total_mats == 0`, generando materias reales del siguiente cuatrimestre. | `modulos_uni.py:745-780, 1150-1195` | `test_r4_actas_cursando_no_reprobadas_y_reingreso_baja` |
| **Control NN2** (Media-Alta) | Revocar beca ya aplicada en pago conciliado devolvía `200`, ponía `porcentaje_aprobado=0` y dejaba adeudo `$0` sin reverso. | ✅ Corregido: `revocar_beca` rechaza con `409` cuando el periodo ya está `PAGADO_CONCILIADO` con descuento otorgado (conservando histórico y libro mayor inmutable); en revocación previa al pago conserva `porcentaje_aprobado` en observaciones y registra `REVOCACION_BECA` en `ledger_financiero`; al reinscribir concluye becas de periodos pagados (`CONCLUIDA`). | `database.py:705-715`, `modulos_uni.py:361-440, 770-780` | `test_r4_corte_caja_csv_coincide_condonacion_y_beca_pagada`, `test_r3_adeudo_neto_becas_vigencia_y_revocacion` |
| **Control NN3** (Media) | 5 solicitudes concurrentes de beca, credencial o baja generaban duplicados (`5×200` / `4×200`). | ✅ Corregido: índices `UNIQUE` parciales en BD (`uq_becas_activa_alumno`, `uq_bajas_pendiente_alumno`, `uq_credenciales_activa_alumno`, `uq_extra_activo_materia`) + `BEGIN IMMEDIATE` + `IntegrityError → 409`. | `database.py:766-774`, `modulos_uni.py:194-215, 608-625, 1234-1255, 1544-1565` | `test_r4_unicidad_concurrente_system_info_docente_asignacion_y_bitacora` |
| **Finanzas N6** (Media) | Reconfigurar recargo borraba `recargo_condonado=1` y `recargo_condonado_mxn` permitiendo re-cobrar un recargo ya condonado. | ✅ Corregido: `condonar_recargo` asienta evento inmutable `CONDONACION_RECARGO` en `ledger_financiero`; `configurar_recargo` devuelve `409` si existe condonación auditada vigente en ese cuatrimestre. | `database.py:705-715`, `modulos_uni.py:476-575` | `test_r4_corte_caja_csv_coincide_condonacion_y_beca_pagada` |
| **Alejandro R3-4**, **Carlos §4 Obs**, **Finanzas §2.1**, **CHAT #22** | `/api/system-info` devolvía hardware, modelos locales, benchmark y `jev_configurado` a tokens de alumno/docente. | ✅ Corregido: alumno y `docente` reciben solo estado mínimo del servicio (`sistema`, `estado`, `db_latency_ms`, catálogo); hardware/modelos/benchmark solo para `ADMIN_STAFF_ROLES`. | `app.py:367-395` | `test_r4_unicidad_concurrente_system_info_docente_asignacion_y_bitacora` |
| **Carlos §4 Obs**, **Control §6.1 #9**, **CHAT #21** | `POST /api/agentes/crew-auditoria` permitía a alumnos ejecutar auditoría LLM sin cota de costo. | ✅ Corregido: `docente` → `403`; alumno limitado exclusivamente a su matrícula con rate-limit de 5 ejecuciones / 15 min (`429` + `Retry-After`); personal administrativo sin tope. | `app.py:175, 834-852` | `test_r4_unicidad_concurrente_system_info_docente_asignacion_y_bitacora` |
| **Finanzas N9** (Baja) | NIP de alumnos nuevos en `POST /api/db/alumnos/crear` no estaba documentado en `README.md` ni devuelto explícitamente en respuesta. | ✅ Corregido: `crear_alumno_db` acepta `nip` (4–16 alfanuméricos, default `"1234"`) y devuelve `"nip_inicial"`; documentado brevemente en `README.md`. | `database.py:2385-2395`, `README.md:21-22` | `test_r4_titulacion_egresado_nuevo_y_sin_adeudo_cero` |
| **Control B12** (parcial) | `bitacora_agentes` carecía de `ip_origen`, `sesion_id` y `folio_documento`. | ✅ Corregido: columnas añadidas en `bitacora_agentes`, contexto automático vía middleware HTTP `_audit_context_middleware` y extracción de folio; expuestas en `obtener_resumen_alumno`. | `database.py:751-754, 1784-1820, 1943`, `app.py:178-190` | `test_r4_unicidad_concurrente_system_info_docente_asignacion_y_bitacora` |
| **Control NN7** (Baja-Media) | Toda alta nueva auto-asignaba a `docente` con `*`, haciendo nominal el aislamiento de `/api/docente/*`. | ✅ Corregido: `crear_alumno_db` ya no auto-asigna a `docente`; Control/Coordinación/Admin asignan explícitamente mediante `POST /api/docente/asignaciones`. | `database.py:2459`, `modulos_uni.py:966-1000` | `test_r4_unicidad_concurrente_system_info_docente_asignacion_y_bitacora` |
| **Control NN8** (Baja) + **Control N11 residual** | Límite 60/min en `/api/verificar/{folio}` saturaba fácilmente NAT/`localhost` y sin `Retry-After`; `security_guard` de staff se filtraba en resumen alumno. | ✅ Corregido: verificación pública elevada a `180/min` con cabecera `Retry-After: 60`; `obtener_resumen_alumno` excluye `security_guard` generado por personal (`actor_rol != 'alumno'`). | `app.py:346-365`, `database.py:1946-1951` | `test_r4_documentos_versionados_y_extraordinario_consistente` |
| **Alejandro R3-3**, **Carlos N4/N7**, **Control NN6**, **Finanzas N5/N7/N8/N10** | Enrutamiento del chat, listas sin truncar (`mats[:12]`), matrícula explícita de personal, ingresos/cortes, preguntas mixtas y deduplicación del crew. | ⏭️ Resuelto por **OpenCode-CHAT** en `agentes_uni.py` (ver `auditoria_roles/ronda4/opencode_chat.md`). | `agentes_uni.py` | `tests/test_r4_chat.py` (`10 passed`), `tests/test_r3_chat.py` (`13 passed`) |
| **Control §6.1 #9** (cita herramienta en UI chat) | Mostrar en la interfaz qué fuentes/herramientas usó el chatbot cuando `POST /api/agentes/chat` devuelve `fuentes`. | ✅ Corregido (R4b UI): `agregarBurbuja` renderiza línea discreta `"Fuente: …"` (`.chat-fuentes`) cuando `res.fuentes` es un arreglo no vacío; si no viene o viene vacío no muestra nada. | `static/app.js:2045-2056, 2110`, `static/styles.css:2057-2062` | `test_r4b_rbac_grupos_docente_y_ui_chat_fuentes` |
| **Control B10** (firma PKCS#7) | Firma electrónica `pdfsig` en PDFs oficiales. | ➖ Fuera de alcance: sin certificados PKI ni `pyhanko`/HSM en el entorno; se mantiene folio versionado, `hash_sha256` real del archivo PDF y QR verificable. | `comprobantes_pdf.py` | — |
| **Control N16** (autoservicio constancias) | Alumno solicita constancias digitales sin aprobación manual. | ➖ Decisión de producto: autoservicio protegido por catálogo cerrado, bloqueo en bajas (`409`), adeudo neto en No Adeudo y versionado de folios. | `app.py:597-670` | `test_constancias_catalogo_no_adeudo_registro_y_verificacion` |
| **Alejandro §2.1 #5/#19**, **Finanzas §2.1**, **Carlos §6** | Conciliación Banxico real, tarjeta, CFDI 4.0, título SEP-DGP, sinodales y Jev HTTP 401. | ➖ Fuera de alcance del prototipo cleanroom demo. | — | — |
| **Control B18**, **Carlos §4 Obs** | Horarios/aulas dinámicas y actualización automática de grupo por cuatrimestre (`horario: null` en altas nuevas y diccionarios hardcodeados). | ✅ Corregido (R4b): reemplazado `HORARIOS_POR_ALUMNO` por tablas dinámicas `aulas`, `grupos`, `grupo_horarios` y `alumno_grupos`; validación `409` de choques (grupo/aula/docente/alumno) y cupo; asignación automática en alta y reinscripción; endpoints RBAC y UI en `static/`. | `database.py:116-143, 608-654, 1590-1695, 2660-3090`, `modulos_uni.py:841, 2144-2445`, `comprobantes_pdf.py:341`, `static/app.js:517-715`, `static/index.html:168-171` | `test_r4b_tablas_dinamicas_y_reemplazo_horarios_hardcodeados`, `test_r4b_choques_aula_docente_grupo_y_cupo`, `test_r4b_alta_y_reinscripcion_asignan_grupo_y_horario_real` |

---

## 3. Verificación final ejecutada

```bash
.venv/bin/pytest -v tests/test_r4b_core.py
# 4 passed, 1 warning in 4.35s

.venv/bin/pytest -q
# 72 passed, 1 warning in 36.89s
```

- **Detalle de pruebas en verde (`72 passed`):**
  - `tests/test_r4b_core.py`: 4 passed
  - `tests/test_r4_core.py`: 6 passed
  - `tests/test_r3_core.py`: 6 passed
  - `tests/test_r4_chat.py`: 12 passed
  - `tests/test_r3_chat.py`: 13 passed
  - `tests/test_r3_front.py`: 15 passed
  - `tests/test_uniflow.py`: 16 passed
- **Integridad de entorno:** puerto `8000` (`uvicorn`), `uniflow.db` y `.env` sin modificar.

---

## 4. Sección R4b — Horarios, Grupos, Aulas Dinámicos y UI `fuentes`

1. **Modelo relacional dinámico (`database.py`):**
   - Nuevas tablas `aulas`, `grupos`, `grupo_horarios` (vincula materia, docente por materia-grupo, aula, día y bloque `HH:MM`) y `alumno_grupos` (`UNIQUE(matricula)`).
   - Se eliminaron `HORARIO_OFICIAL_ISC7A`, `HORARIO_SOFIA_LCP9A` y `HORARIO_CARLOS_LAD4A`; `HORARIOS_POR_ALUMNO` quedó como proxy dinámico `_DynamicHorariosProxy` sobre SQLite, manteniendo compatibilidad sin modificar `agentes_uni.py`.
   - `seed_db()` siembra 8 aulas reales (`A-101`, `A-L201`, `H-102`, `I-103`, `C-101..C-202`), los 3 grupos demo (`ISC 7A`, `LCP 9A`, `LAD 4A`) y sus bloques sin traslapes de aula ni docente.
2. **Validación de choques, cupo y asignación automática (`database.py`, `modulos_uni.py`):**
   - `validar_choques_bloque_db` rechaza con `409 Conflict` cualquier traslape en el mismo día por: (a) mismo grupo, (b) misma aula, (c) mismo docente o (d) alumnos inscritos.
   - `asignar_grupo_alumno_db` valida cupo máximo (`409` si está lleno) y permite cambios de grupo/turno.
   - `crear_alumno_db` y `reinscribir_alumno` invocan `asignar_o_crear_grupo_automatico` (creando grupo/bloques libres de choque si no existe cupo disponible), eliminando `horario: null` en alumnos nuevos y actualizando el grupo en boletas PDF al reinscribir.
   - `verificar_permiso_docente_materia` y `/api/docente/materias` autorizan también por asignación en `grupo_horarios` + `alumno_grupos`.
3. **Endpoints RBAC (`modulos_uni.py`):**
   - `GET /api/aulas`, `POST /api/aulas` (Control Escolar/Coordinación/Admin crean; alumno → `403`).
   - `GET /api/grupos`, `POST /api/grupos`, `POST /api/grupos/{grupo_id}/horarios`, `POST /api/grupos/{grupo_id}/asignar-alumno` (escritura exclusiva Control Escolar/Coordinación/Admin; alumno y docente → `403`).
   - `GET /api/horarios/{matricula}` (alumno solo el suyo, docente solo alumnos asignados, personal administrativo cualquiera).
   - `GET /api/docente/grupos` (docente ve exclusivamente los grupos/bloques donde imparte).
4. **UI (`static/index.html`, `static/app.js`, `static/styles.css`):**
   - `renderHorario` muestra plantel, turno, aula y bloques semanales con aula por materia.
   - `cargarPanelGruposControl` (`#control-grupos-card`, clase `admin-only` oculta a alumno/docente) permite crear grupo, agregar bloques con manejo de choques `409` y asignar grupo/turno al alumno activo; `cargarGruposDocente` muestra al docente sus grupos asignados.
   - `agregarBurbuja` renderiza `<div class="chat-fuentes">Fuente: …</div>` únicamente cuando `res.fuentes` llega con elementos; en caso contrario no muestra nada.
   - `node --check static/app.js` sin errores y `.venv/bin/pytest -q tests/test_r3_front.py` (`15 passed`).
