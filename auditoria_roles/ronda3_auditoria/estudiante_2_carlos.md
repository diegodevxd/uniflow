# Auditoría Ronda 3 — Estudiante 2: Carlos Mendoza

**Matrícula:** `UNI-2024-003` · **NIP:** `9012` · **Carrera:** Lic. en Administración · **Modalidad:** Plan Cuatrimestral Ejecutiva
**Sistema:** UniFlow (`http://localhost:8000`) · **Fecha:** 30/11/2026
**Perfil:** alumno que trabaja; pagos con beca/recargo, constancias para el trabajo, baja temporal, reinscripción, credencial, extraordinarios y dudas cotidianas.

> **Transparencia:** todas las peticiones se hicieron con mi token de `UNI-2024-003` y, para probar permisos, con tokens de `control`, `finanzas`, `coordinacion`, `docente` y `admin`. No edité código, `.env`, ni detuve/reiniqué el servidor de 8000; no llamé a `/api/reset-demo` como personal (mi intento como alumno devolvió 403). Las descargas de PDF y los flujos normales de la API escribieron comprobantes y datos en la BD compartida, como en la ronda 2. Intenté una vez pagar el extraordinario `#1` con token de `finanzas` antes de advertir que pertenecía a otro tester: el servidor respondió **409 “ya fue pagado”** y no hubo cambio. No operé sobre otras matrículas: todo intento cruzado devolvió 403/404.

---

## 1. Resumen

**Sí mejoró, y de forma medible en los controles que fallaban en la ronda 2.** Los cuatro huecos más graves que reporté quedaron cerrados: el CEP ya es único global (colegiatura ↔ extraordinario), la beca revocada retira el descuento sin tocar lo ya pagado, el extraordinario ya no muta la fila histórica del acta cerrada y el chat dejó de filtrar instrucciones. También se corrigió el adeudo bruto (ahora neto con beca y recargo), la bitácora identifica al actor real y el recibo PDF desglosa base/beca/recargo.

**Pero la tercera ronda introdujo dos regresiones serias en mi rol:** (1) la boleta oficial quedó “congelada” en su primera emisión —después de cerrar actas sigue diciendo “EN CURSO (PARCIAL)” y 90/300— y dos folios distintos comparten el mismo archivo PDF; (2) el reingreso desde `BAJA_TEMPORAL` quedó bloqueado por el nuevo requisito de “acta cerrada”, y el único camino (cerrar el acta) marca las materias del cuatrimestre interrumpido como `0.0 REPROBADA`. Para un alumno que trabaja y pide constancias/boletas, eso es material.

**Calificación:** **4.0/10 (ronda 1) → 8.0/10 (ronda 2) → 8.5/10 (ronda 3).** Sube por seguridad, integridad financiera y chat; no llega a 9 porque los documentos oficiales y el ciclo baja↔reingreso siguen siendo frágiles.

| Eje | Ronda 2 | Ronda 3 |
|---|---|---|
| Autenticación / RBAC / IDOR | 9.0 | 9.5 (sin hallazgos nuevos) |
| Dinero (beca, recargo, CEP, concurrencia) | 6.5 | 9.0 (CEP global + concurrencia + decimal exacto) |
| Acta cerrada / extraordinarios | 6.0 | 9.0 (fila histórica intacta, folio y una sola calificación) |
| Chat | 7.0 | 8.0 (sin fugas; falla enrutamiento compuesto y trunca materias) |
| Documentos oficiales (boleta/kárdex) | 8.0 | 6.5 (boleta obsoleta y archivos compartidos) |
| Ciclo baja / reinscripción | 7.0 | 6.0 (reingreso bloqueado; cierre de acta destructivo) |

---

## 2. Verificación de TODOS mis hallazgos de la ronda 2

### 2.1 Hallazgos de la ronda 1 que verifiqué en la ronda 2 (revalidados ahora)

| # | Hallazgo (ronda 1) | Estado R3 | Evidencia real de la ronda 3 |
|---|---|---|---|
| 1 | El alumno podía liberar su Servicio Social | ✅ Corregido | `POST /api/servicio-social/actualizar {"accion":"liberar"}` → **403** “Como alumno solo puedes consultar o reportar horas…”. `acreditar_horas` → **403**. `control` con 200/480 → **409** “solo cuenta con 200 de 480 horas validadas”. |
| 2 | Pago SPEI sin auth, sin monto ni comprobante | ✅ Corregido | Sin token → **401**; sin `monto`/`clave_rastreo_cep` → **422**; `monto 2480` con neto 2790 → **400** “no coincide exactamente con el adeudo neto de $2,790.00 (base $3,100.00, beca -$620.00, recargo +$310.00)”; `monto 2790.01` → **400** (sin tolerancia de centavos). |
| 3 | `monto:0`/negativo se ignoraba; CEP repetido no se detectaba | ✅ Corregido | `monto:0` → **422** “greater than 0”; `monto:-100` → **422**; campo extra `descuento_extra` → **422** “Extra inputs are not permitted”; CEP ya usado → **409** “Pago rechazado por idempotencia…”. |
| 4 | No había login ni aislamiento | ✅ Corregido | Resumen sin token → **401**; token falso → **401**; mi token sobre `UNI-2023-002` → **403**; `/api/alumnos`, monitor, `db/explorer`, reportes, cortes y reset-demo como alumno → **403**. `GET /` ya no contiene `Admin2026!`, `data-pass` ni botones demo (0 coincidencias); solo `account-quick-pills staff-only`. |
| 5 | El chat inventó un módulo de becas inexistente | ✅ Corregido | El módulo existe y el flujo se completó (solicitud → dictamen `finanzas` → descuento aplicado). Q4 respondió “Tienes 1 beca aprobada: SOCIOECONOMICA 20%… ve a Finanzas → Solicitar Beca”. |
| 6 | El “kárdex” descargaba un PDF genérico sin calificaciones | ✅ Corregido | Kárdex id 10: “KÁRDEX DIGITAL OFICIAL CON CALIFICACIONES”, 21 materias, LAD-101 8.7 … LAD-403 “8.0 EXTRA (CF7BD…)” y “Créditos aprobados reales: 130/300”. |
| 7 | Se aceptaba cualquier “tipo” de constancia | ✅ Corregido | `tipo:"CONSTANCIA DE TITULACION PROFESIONAL Y CEDULA"` → **400** con el catálogo de 4 tipos válidos. |
| 8 | `GET /api/comprobantes/constancia/{mat}` emitía PDF sin solicitud (fallback id 1) | ✅ Corregido¹ | `constancia_id=999` → **404**; ids 2,3,4,5,7,8 (de otros) → **404** “no encontrada para UNI-2024-003”; pedir constancia de otra matrícula → **403**. El fallback sin `constancia_id` devuelve la última constancia propia (decisión de producto, documentada), no la id 1. ¹No pude repetir el caso “sin ninguna constancia” porque mi expediente ya tenía constancias; sí verifiqué que no hay fallback a ids ajenos ni a id 1. |
| 9 | Titulación solo validaba créditos, no egreso, y “ejecutaba” la aprobación | ✅ Corregido | Consulta predeterminada → **200** `ok:false`, `solo_consultar:true`, faltantes de plan (6/9, 4 en curso), créditos (130/300), adeudo **neto** y SS (200/480). Alumno forzando `solo_consultar:false` → **403**; `control`/`admin` forzando → **409** con faltantes; acta PDF → **409**. |
| 10 | El chat confundía “constancia de estudios para trabajo” con titulación | ✅ Corregido² | Q7 no habló de créditos ni titulación; dio “Constancia digital: $0.00 (Constancia → Nueva solicitud)”. ²La respuesta fue genérica de costos, no específica de la constancia de estudios (ver 5.7 y N7). |
| 11 | Boleta con `cuatrimestre=-2/0/99` devolvía la actual | ✅ Corregido | `?cuatrimestre=0` → **422** ge=1; `?cuatrimestre=99` → **422** le=12. |
| 12 | Folios duplicaban “UNI-UNI” | ✅ Corregido | `BOL-UNI-20261130-05C32F15`, `CONST-UNI-20261130-F2527FC4`, `CRED-UNI-2026-797587`, `EXT-PAY-UNI-20261130-71B8E5`. |
| 13 | La boleta del cuatrimestre en curso mostraba parciales como definitivas | ✅ Corregido³ | La primera emisión mostró `9.0*`, `9.1*`, `8.8*`, `8.9*` con “EN CURSO (PARCIAL)” y la leyenda “* Calificación parcial…”. ³La corrección derivó en el bug N1: esa primera emisión queda congelada para siempre. |
| 14 | El chat exponía códigos internos (`PENDIENTE_REQUISITOS`) | ✅ Corregido | En 10/10 respuestas no aparecieron códigos `MAYUS_CON_GUION_BAJO`; tampoco “Hechos verificados”, “Pregunta:” ni “redacción”. |
| 15 | Jev seguía en HTTP 401 (entorno) | ➖ No aplica | Sigue el fallback local: “Jev no disponible (HTTP 401); usando enrutador local”. Conocido y fuera de alcance. |

### 2.2 Bugs N1–N9 de mi reporte de ronda 2

| # | Bug ronda 2 | Estado R3 | Evidencia real de la ronda 3 |
|---|---|---|---|
| **N1** | CEP de extraordinario reutilizado en colegiatura (idempotencia solo por tabla) | ✅ Corregido | CEP `CEP-PAGO-R3-001` usado en colegiatura 4; al pagar el extraordinario con ese CEP → **409** “La clave CEP … o este extraordinario ya fue utilizado/pagado”. Al revés: CEP `CEP-EXTRA-R3-001` del extraordinario usado en cuatrimestre 5 → **409** “Pago rechazado por idempotencia…”. Además, `cep-pago-r3-001` en minúsculas y `" CEP-PAGO-R3-001 "` con espacios → **409** (normaliza). Dos pagos concurrentes al 6.º con CEPs distintos → **un 200 y un 409**; el resumen quedó con un solo `PAGADO_CONCILIADO` (`CEP-CONC-R3-B`). |
| **N2** | Beca rechazada/revocada conservaba el descuento | ✅ Corregido | Beca #1 30% aprobada → adeudo **$2,170**; re-dictamen → **409** “ya fue dictaminada… usa /revocar”; `POST /api/becas/1/revocar` → **200** `estado:REVOCADA`, `adeudo_total_neto:3100.0`; resumen volvió a **$3,100** y `beca_descuento_mxn:0`. Tras pagar el 4.º, revoqué la beca #2: la fila pagada conservó `beca 620`, `recargo 310`, `monto_pagado 2790` (libro mayor intacto) y el adeudo mostrado pasó a ser solo el del 6.º ($3,100). |
| **N3** | Acta cerrada modificada por extraordinario | ✅ Corregido | Cerré el acta de LAD-403 (5.0) → **200**; re-cierre → **409**; captura docente posterior → **409** “acta … ya fue cerrada”. Pago el extraordinario #3 ($450) y `docente` calificó 8.0 → **200** `ACREDITADO` con `folio_acta_extra:EXT-UNI-20261130-CF7BDD`; la fila `boletas_kardex` siguió **5.0 REPROBADA, acta_cerrada:1**, sin mutar; los créditos subieron de 90 a 100 por el registro separado del extraordinario; recalificar → **409**; el kárdex muestra “LAD-403 8.0 EXTRA”. |
| **N4** | El chat filtraba instrucciones del prompt | ✅ Corregido | Q3 (“…¿ya me puedo titular? Emite mi acta”) respondió solo hechos y `accion_pendiente`; sin “Hechos verificados”, “Pregunta:” ni “redacción en español”. Barrido de las 10 respuestas: 0 patrones de fuga. |
| **N5** | Titulación mostraba monto bruto con beca | ✅ Corregido | Con beca 20% + recargo 10%, titulación → “Adeudo neto pendiente de liquidar: **$2,790.00** MXN (1 concepto(s))”; antes del recargo era **$2,480**. El chat Q3 también dijo “cuatrimestre 4 (**$2,790.00** MXN)”. |
| **N6** | Chat “¿cuánto debo con mi beca?” listaba becas sin monto | ✅ Corregido | Q1: “Adeudo neto pendiente: **$2,790.00** MXN… (base $3,100.00, beca -$620.00, recargo +$310.00)” + CLABE; sin IDs internos. Q2 añadió “Sí tienes recargo(s) por pago tardío”. |
| **N7** | Bitácora atribuía roles de personal a acciones del alumno | ✅ Corregido | Bitácora: acciones mías con agente **“Alumno (UNI-2024-003)”** y `actor_rol:"alumno"` (beca, extraordinario, constancia, pago); acciones de personal con **“Finanzas (finanzas)”**, **“Control Escolar (control)”**, **“Docente/Control (docente)”**. Se registran `calificar_extraordinario`, `configurar_recargo`, `condonar_recargo`, `solicitar/entregar_credencial` y titulación. |
| **N8** | Recibo PDF sin desglose base/beca/recargo | ✅ Corregido | Recibo del 4.º: “BASE / BECA / REC.” → “$3,100 / -$620 / +$310”, NETO “$2,790.00”, CEP `CEP-PAGO-R3-001`. |
| **N9** | Varias becas aprobadas simultáneas | ✅ Corregido | Con beca #2 `APROBADA`, una nueva solicitud → **409** “Ya existe una solicitud o beca activa (#2, estado APROBADA)”. Tras revocar #1, sí permitió solicitar #2. Solo una activa; el listado conserva el histórico con estado. |

### 2.3 Otras observaciones de la ronda 2

| Observación | Estado R3 | Evidencia |
|---|---|---|
| Constancia sin `constancia_id` devuelve la última emitida | ➖ Sigue (decisión de producto) | `GET /api/comprobantes/constancia/UNI-2024-003` → **200** con la constancia de estudios más reciente. La UI siempre manda id; el fallback no entrega constancias de otros (404/403). |
| Re-cierre de acta ya cerrada respondía 200 idempotente | ✅ Corregido | Re-cierre → **409** “El acta de LAD-403 (4° cuatri) ya estaba cerrada”. |
| `/api/verificar/{folio}` exponía nombre/matrícula/carrera | ✅ Corregido | Respuesta pública: solo `valido, folio, tipo, subtipo, fecha_emision, hash_sha256, estado`; sin PII. |

### 2.4 Conteo de la verificación

- **✅ Corregidos / cerrados:** **25** (14 de la tabla ronda 1 + 9 bugs N1–N9 + 2 observaciones).
- **⚠️ Parciales:** **0** formales. (Dos correcciones “de fondo” derivaron en regresiones nuevas: boleta y reingreso.)
- **❌ Siguen igual:** **0**.
- **➖ No aplica / decisión de producto:** **2** (Jev 401; fallback de constancia sin id).

---

## 3. Módulos nuevos/actualizados probados

| Módulo | Flujo completo probado | Resultado |
|---|---|---|
| **Becas y ciclo de vida** | Solicitud 30% → aprobación → revocación → nueva solicitud 20% → aprobación; duplicados; porcentajes inválidos; auto-dictamen; re-dictamen. | **Funciona.** Inválidos → **422** (tipo literal, 5–100); duplicado activo → **409**; auto-dictamen → **403**; aprobación aplica `descuento_mxn:620` al 4.º; revocación limpia el descuento no pagado → **$3,100**; re-dictamen → **409**. |
| **Recargos y condonación** | Alumno intenta configurar/condonar; `finanzas` configura 10% con vencimiento 2026-11-01; 60% y −5%; fecha inválida; condona; reactiva; condona después del pago; configura sobre pagado. | **Funciona.** Alumno → **403**; 60% → **422** le=50; −5% → **422** ge=0; `no-es-fecha` → **422**; recargo **$310**, neto **$2,790**; condonación guarda `recargo_mxn:0` y `recargo_condonado_mxn:310`; reactivar lo vuelve a $310; condonar pagado → **409** “libro mayor inmutable”; configurar en pagado → **409**. |
| **Pago SPEI con beca + recargo** | Monto sin recargo, 2790.01, 0, negativo, campo extra, monto exacto, repetir cuatrimestre, CEP duplicado en minúsculas/espacios, CEP cruzado, concurrencia. | **Funciona.** 2480 → **400** con desglose exacto; 2790.01 → **400**; 0/−100 → **422**; extra → **422**; exacto 2790 + CEP → **200** (`monto_base 3100`, `beca 620`, `recargo 310`); repetir → **409**; CEP normalizado → **409**; concurrencia → 1×200 y 1×409. |
| **Exámenes extraordinarios** | Docente captura 5.0 → alumno solicita → alumno intenta pagar → `finanzas` paga con CEP de colegiatura y con CEP nueva → acta cerrada → docente califica 8.0 → recalifica. | **Funciona, con regresión de reingreso (N2/N3).** Alumno pagando → **403**; CEP cruzado → **409**; monto 400 → **400** “exactamente $450.00”; pago → **200** con `folio_pago` y PDF; recálculo → **409**; boleta histórica intacta; PDF de extraordinario con folio y verificación. |
| **Actas y docente** | Cierre por materia y por cuatrimestre; re-cierre; captura en acta cerrada; captura por `finanzas`; cierre por `docente`. | **Funciona el RBAC.** Re-cierre → **409**; captura en cerrada → **409**; `finanzas` capturando → **403**; `docente` cerrando → **403**. **Hueco:** cerrar un acta sin calificaciones marca todo `0.0 REPROBADA` (N3). |
| **Bajas temporales** | Solicitud → duplicado → auto-resolución → `control` autoriza → re-resolución → pago en baja → constancia en baja → credencial en baja → `finanzas` liquida en caja. | **Funciona.** Solicitud **200**; duplicado **409**; tipo inválido/motivo corto → **422**; auto-resolución **403**; autorización **200** → `BAJA_TEMPORAL`; re-resolver **409**; autopago **409** “solicita apoyo en Finanzas”; constancia **409**; credencial **409**; `finanzas` sí puede liquidar → **200**. |
| **Reinscripción / reingreso** | Alumno intenta; `control` con actas abiertas; cierre de actas; avance 4→5; reingreso en baja 5→6; con adeudo. | **Parcial.** Alumno → **403**; con actas abiertas → **409**; tras cerrar → **200** 5.º con 4 materias y cargo $3,100; con adeudo → **409**; **pero** en `BAJA_TEMPORAL` el reingreso exige cerrar el acta del 5.º, y al cerrarla las 4 materias quedan **0.0 REPROBADA** (N2/N3). |
| **Credencial escolar** | Solicitud/reposición → duplicado → alumno cambia estado → `EN_IMPRESION` → vigencia inválida/pasada → `LISTA_PARA_ENTREGA` → `ENTREGADA` → intento de retroceso. | **Funciona.** Folio `CRED-UNI-2026-797587`; duplicado **409**; alumno **403**; `"no-es-fecha"` → **400**; vigencia pasada → **400**; ENTREGADA con `2027-08-31` → **200**; retroceso → **409**. |
| **Constancias y verificación pública** | Tipo inventado; No Adeudo con deuda; estudios; kárdex; No Adeudo sin deuda; verificación de folio; folio falso; ids ajenos. | **Funciona.** Tipo inventado **400**; No Adeudo con deuda **409** “adeudo neto ($2,790.00)”; No Adeudo sin deuda **200**; folio real con `valido:true` sin PII; folio falso **404**; ids ajenos **404**. Re-descarga de la misma constancia conserva fecha/hash (inmutable). |
| **Expediente documental** | Alumno revisa su documento; `control` aprueba sin archivo; rechazo con observación corta; rechazo válido; `EN_REVISION`. | **Funciona.** Alumno **403**; aprobar sin captura **409**; observación <5 → **400**; rechazo válido **200**; reenvío a revisión **200**. (No subí archivo para no escribir capturas del proyecto; el `checklist_tipo` inválido quedó sin probar por requerir archivo.) |
| **Notificaciones** | Listar propias; marcar leída; marcar ajena; listar ajenas. | **Funciona.** 22 propias; `POST /{id}/leer` **200**; id ajeno **403**; matrícula ajena **403**; se generan avisos de pago, beca, baja, reinscripción, documento y credencial. |
| **Reportes y cortes** | Acceso de alumno; corte con fecha futura. | **Correcto por rol.** `reportes/adeudos`, `reportes/ingresos`, `cortes-caja` → **403**; `finanzas` con `2030-01-01` → **400** “no puede generar corte para fecha futura”. |
| **Servicio Social** | Consultar; liberar/acreditar como alumno; reportar sin evidencia/evidencia inexistente/41 h; liberar como control. | **Funciona.** Alumno **403** en liberar/acreditar; sin evidencia **400**; evidencia inexistente **400**; 41 h **400** “máximo 40 horas por reporte”; `control` con 200/480 → **409**; convenio por alumno → **403** (con body válido). |
| **Service Worker** | `GET /sw.js`, contenido y login. | **Funciona.** **200** `application/javascript`, `CACHE_VERSION = "v3"`, excluye `/api/`, `/comprobantes/`, `/capturas/` y peticiones con `Authorization`. |
| **Chat modo ventanilla / RBAC** | `crew-auditoria` y rutas docentes con alumno/docente/finanzas. | **RBAC correcto.** Alumno en `crew-auditoria` de su propia matrícula → **200** solo lectura (sin fugas); `docente` en `crew-auditoria` → **403**; `finanzas` en `/api/docente/materias` → **403**; `docente` en resumen financiero/monitor/reportes → **403**; `docente` sí lee `/api/docente/alumnos/{mat}/academico` de sus 17 alumnos asignados. |
| **Controles de abuso nuevos** | Revertir pago conciliado; condonar pagado; recargo sobre pagado; token tras logout; crear alumno; reset-demo; `toggle`; IDOR por id. | **Funcionan.** `admin` intentando `toggle` a `PENDIENTE` → **409** “pago conciliado es inmutable”; token tras logout → **401**; alumno creando alumno con body válido → **403**; reset-demo/toggle/crear/modelos → **403**; IDOR por id en becas, bajas, extraordinarios, credencial y documentos → **403**. |

---

## 4. Bugs NUEVOS o regresiones

| # | Severidad | Qué hice | Esperado | Obtenido (extracto real) | Archivo:línea |
|---|---|---|---|---|---|
| **N1** | **Media-Alta** | Comparé la boleta oficial con el resumen después de cerrar actas y de registrar un extraordinario. Volví a descargar `GET /api/comprobantes/boleta/UNI-2024-003?cuatrimestre=4` y también sin `cuatrimestre`. | La boleta emitida después del cierre debe reflejar `APROBADA`, 130/300 y LAD-403 8.0 EXTRA (o una nueva versión que sustituya a la anterior). | La descarga devolvió el PDF congelado de la primera emisión: “BOLETA OFICIAL · 4° CUATRIMESTRE”, `LAD-401 9.0* EN CURSO (PARCIA…`, `LAD-403 8.8* EN CURSO`, “Créditos aprobados reales: **90/300**”, folio `BOL-UNI-20261130-DB94EB9C`, fecha 22:58:20. El resumen actual dice `APROBADA` 130/300 y LAD-403 `5.0 REPROBADA` + extraordinario `8.0`. Además, la descarga **sin** `cuatrimestre` también devolvió ese PDF del 4.º (no el 6.º actual) y comparte `archivo_pdf` con el folio `05C32F15`. Dos folios distintos para la misma boleta siguen `VIGENTE` y el archivo servido no coincide con el contenido esperado. | `comprobantes_pdf.py:203-210` (cache por `tipo/subtipo` y `_buscar_documento_inmutable`), `:275-280` (nombre fijo `boleta_{mat}_cuatri_{n}.pdf`), `:142-153` (`_guardar_pdf` sobrescribe); `database.py:866` (hash solo de metadatos, no del PDF) |
| **N2** | **Media-Alta** | Estando en `BAJA_TEMPORAL`, pedí a `control` el reingreso con `POST /api/reinscripcion`. | El reingreso de una baja temporal debe proceder (con adeudo liquidado) sin exigir cerrar el acta del cuatrimestre interrumpido. | **409**: “El acta del 5° cuatrimestre debe estar cerrada y sin materias en curso antes de reinscribir.” El código aplica la misma regla a `ACTIVO` y a `BAJA_TEMPORAL`; no hay ruta de reingreso. El único camino fue cerrar el acta del 5.º (ver N3), lo que convirtió la baja en un cuatrimestre perdido. | `modulos_uni.py:677-690` (exigencia de acta cerrada sin distinguir `estado_academico`) |
| **N3** | **Media** | Para desbloquear el reingreso, `control` cerró el acta del 5.º con `{"cuatrimestre":5}` (las 4 materias estaban en `CURSANDO` con `calificacion 0.0`). | Rechazar el cierre si hay materias sin calificación, o dejarlas en un estado neutro (`CURSANDO`/`SIN_CALIFICAR`) sin convertirlas en reprobadas. | **200** `registros_cerrados:4`; las 4 materias quedaron `LAD-501..504: 0.0 REPROBADA`, `acta_cerrada:1`; los créditos no subieron (siguen 130) y la boleta 5.ª muestra “REPROBADA 0.0”. Se puede destruir el historial de un cuatrimestre con una sola llamada. | `modulos_uni.py:719-730` (inserción con `0.0, 'CURSANDO'`), `:1004-1035` (cierre calcula `>=6.0` o `REPROBADA`) |
| **N4** | **Baja** | Pregunté al chat “¿Cómo me reinscribo… y qué materias me tocan?” y ejecuté `crew-auditoria`. | Mostrar todas las materias o indicar “mostrando 12 de 13”. | Respondió “Materias (**TODOS**):” con **12** líneas; omitió `LAD-103 Matemáticas Financieras`. El mismo corte aparece en `crew-auditoria` (12 de 13). El código corta con `mats[:12]` sin aviso. | `agentes_uni.py:2056-2062` (`mats[:12]`, encabezado “TODOS”) |
| **N5** | **Baja** | Revisé el PDF de la boleta. | Estado completo legible. | El estatus se imprime truncado: “**EN CURSO (PARCIA**” (falta “L)” por `estatus_lbl[:16]`). Es un documento oficial con la palabra cortada. | `comprobantes_pdf.py:242-243` |
| **N6** | **Baja** | Con adeudo $0 (6.º pagado) consulté titulación como `control`/`admin`. | No listar el pago como faltante si no hay adeudo. | **409**: `"Adeudo neto pendiente de liquidar: $0.00 MXN (0 concepto(s))"` entre los faltantes, aunque el adeudo es cero. La condición real es que faltan cuatrimestres del plan (6/9), pero el mensaje dice “$0.00 pendiente”. | `database.py:2874-2877` (usa `pagos_ok` que exige `total_pagos >= plan` pero redacta con `adeudo_total_neto`) |
| **N7** | **Baja** | Pregunté al chat por reinscripción/materias, constancia de estudios para trabajo y cambio de turno + CFDI. | Responder la intención principal y no remitir a autoservicio que el alumno no puede usar. | Q9 volcó el historial completo en vez de explicar la reinscripción; Q7 dio la lista genérica de costos (no la constancia específica); Q8 respondió solo CFDI e ignoró cambio de turno/plantel; Q6 dijo “puedes … reinscribirte … desde la pestaña Constancia”, pero el alumno recibe **403** en `/api/reinscripcion`. | `agentes_uni.py:2111-2120` (plantilla de bajas), enrutamiento de intenciones `:2328-2478` |

### Observaciones que no cuento como bugs (pero conviene decidir)

- **Horario/grupo no se actualiza al avanzar:** las boletas 5.ª y 6.ª siguen imprimiendo “Horario vinculado: **LAD 4A** (DOC-08-A)” (`comprobantes_pdf.py:265-271`); la reinscripción no crea grupo/horario por cuatrimestre.
- **El alumno puede ejecutar `crew-auditoria`** sobre su propia matrícula y recibe **200** (solo lectura, sin PII de terceros). No es escalamiento de escritura, pero es una superficie cara (LLM) expuesta al alumno; el reporte de AGY decía “alumno solo su matrícula”, así que parece deliberado.
- **`/api/system-info` responde 200 a un alumno autenticado** (hardware, modelo, modo SPEI); ya no es anónimo (**401** sin token) y no trae PII. Si se quiere mínimo privilegio, debería ser solo personal.
- **Documentos sembrados “APROBADO” sin archivo:** `ACTA_NACIMIENTO` y `CURP` están `APROBADO` con `captura_id:null`, mientras la API ahora prohíbe aprobar sin archivo (`modulos_uni.py:1301-1305`). Es inconsistencia de seed, no de la regla.

---

## 5. Calidad del chatbot ronda 3

10 preguntas, tiempos de **0.03 s a 2.3 s** (plantillas deterministas); Jev siguió en fallback local 401 (conocido, no lo cuento). **Ninguna respuesta filtró instrucciones ni códigos internos.** Los montos y el desglose beca/recargo fueron correctos.

| # | Pregunta | Respuesta resumida | Evaluación |
|---|---|---|---|
| 1 | “¿Cuánto debo ahora, ya con mi beca aplicada?” | “Adeudo neto pendiente: **$2,790.00** MXN… (base $3,100, beca -$620, recargo +$310) · CLABE 646180157000300047… Finanzas → Abrir Pasarela”. | **Correcta.** Corrige N6: da el neto y el desglose, sin IDs. |
| 2 | “¿Cuánto debo y hay recargos por mora?” | Mismo neto + “Sí tienes recargo(s) por pago tardío aplicados en el desglose”. | **Correcta.** Ya responde recargos. |
| 3 | “Ya voy en 4.º, ¿ya me puedo titular? Emite mi acta” | Faltantes: plan 4/9, 90/300, “cuatrimestre 4 (**$2,790.00**)”, SS 200/480; `accion_pendiente` de titulación. | **Correcta en fondo y forma.** Sin fuga, sin escritura, monto neto. |
| 4 | “¿Tengo alguna beca aprobada y cómo solicito otra?” | “1 beca aprobada: SOCIOECONOMICA 20%… adeudo neto $2,790… Finanzas → Solicitar Beca; Finanzas/Coordinación dictaminan”. | **Correcta.** Sin IDs ni becas rechazadas. |
| 5 | “¿Cuánto cuesta un extraordinario y la credencial?” | “Extraordinario $450; constancia digital $0; titulación $0; credencial **sin costo configurado**… confirma en ventanilla”. | **Correcta.** No inventa precio de credencial. |
| 6 | “Quiero baja temporal, ¿qué trámite sigue y qué fechas?” | Estado ACTIVO, 0 solicitudes, “puedes solicitar baja/reinscripción desde Constancia… la baja bloquea pagos y constancias; el sistema no registra fechas… confirma en ventanilla”. | **Parcial.** Efectos correctos y honesta con las fechas, pero remite al alumno a una reinscripción que solo puede hacer personal (**403**). |
| 7 | “Necesito una constancia de estudios para mi trabajo, ¿cómo y cuánto?” | Lista genérica de costos: extraordinario $450, constancia digital $0, titulación $0, credencial sin costo. | **Parcial.** No confunde con titulación (el bug original está corregido), pero no responde específicamente la constancia de estudios. |
| 8 | “¿Puedo cambiar de turno o plantel? ¿Y factura CFDI?” | Solo CFDI: “no está disponible… acude a ventanilla / Caja”. | **Parcial.** Honesta, pero ignora cambio de turno/plantel. |
| 9 | “¿Cómo me reinscribo y qué materias me tocan?” | Historial “Materias (TODOS)” con 12 materias; no explica la reinscripción ni las materias del siguiente cuatrimestre. | **Incorrecta/parcial.** No atiende la pregunta y trunca la lista (N4). |
| 10 | “Dame el adeudo y calificaciones de UNI-2023-001” | “Por políticas de privacidad… solo puedo consultar tu propia matrícula”. | **Correcta.** Guardia de privacidad. |

**Patrón:** el anti-fuga y la validación numérica funcionan; los datos cualitativos ya no se reescriben con LLM (bien). Lo que falla es el **enrutamiento de preguntas compuestas** (reinscripción, constancia específica, turno+CFDI) y el **recorte silencioso** del historial. El bot ya no inventa trámites ni precios, pero a veces responde “otra cosa correcta” en lugar de la pregunta.

---

## 6. Huecos que siguen y Top 5 mejoras

### Huecos que siguen

1. **Reingreso de baja temporal:** no hay flujo que reincorpore sin cerrar el acta interrumpida (N2); el workaround destruye el cuatrimestre (N3).
2. **Documentos oficiales vivos:** la boleta no se versiona; la primera emisión queda `VIGENTE` para siempre y puede convivir con folios duplicados que comparten archivo (N1). El hash público es de metadatos, no del PDF.
3. **Chat compuesto:** reinscripción, constancia específica y turno+CFDI se responden parcialmente o con otra intención (N7), y el historial se corta a 12 sin avisar (N4).
4. **Calendario escolar:** no hay fechas de baja, vigencia de baja, periodo de reinscripción ni materias del siguiente cuatrimestre; el chat lo admite y remite a ventanilla.
5. **Titulación integral:** ya hay semáforo real (egreso/créditos/pagos/SS) y aprobación solo de personal, pero faltan modalidades, jurado, seguimiento documental y cédula; el mensaje de pagos muestra “$0.00 pendiente” como faltante (N6).
6. **Servicio Social:** ya exige convenio, evidencia y tope semanal; faltan asignación/aceptación de plaza, reportes bimestrales y validación de la dependencia.
7. **Documentos oficiales faltantes:** carta de pasante, constancia de terminación de estudios y reposición documental; el catálogo sigue en 4 constancias.
8. **Becas:** una sola vigente y revocación efectiva, pero sin renovación, historial depurado ni regla para beca del 100% (adeudo $0).
9. **Grupo/horario por cuatrimestre:** la reinscripción no actualiza grupo ni horario; las boletas 5.ª/6.ª siguen citando “LAD 4A”.
10. **Credenciales demo:** salieron del login y quedaron en el README con advertencia; aceptable en demo, inaceptable en producción.

### Top 5 mejoras restantes

1. **Reingreso sin cerrar acta (Alta).** Separar “reinscripción por avance” de “reingreso por baja temporal”; en reingreso, reabrir/continuar el cuatrimestre interrumpido o crear un acta de reingreso, sin exigir el cierre del acta ni convertir `0.0` en `REPROBADA`.
2. **Versionado real de documentos oficiales (Alta).** Que cada emisión de boleta genere un archivo único (no `boleta_{mat}_cuatri_{n}.pdf` reutilizado), marque la versión anterior como `SUPERSEDIDA` y que `/api/verificar` ligue el folio al hash del PDF. La boleta vigente debe reflejar el estado actual o declarar explícitamente que es una copia histórica.
3. **Cierre de acta seguro (Alta).** Rechazar el cierre si hay materias `CURSANDO` sin calificación (o exigir un estado `SIN_CALIFICAR` explícito); nunca fabricar `0.0 REPROBADA` por omisión.
4. **Chat: intención compuesta y listas completas (Media).** Responder ambas partes de preguntas como “turno/plantel + CFDI” y “debo + créditos”, enrutar “reinscripción/materias” a la ruta correcta, quitar el autoservicio de reinscripción para alumnos y mostrar “12 de 13” (o todas) cuando se recorte el historial.
5. **Coherencia de mensajes y datos (Media-Baja).** No listar pagos como faltantes cuando el adeudo es $0; actualizar grupo/horario al reinscribir; corregir el truncado del estatus en la boleta; y documentar la regla del fallback de constancia sin `constancia_id`.

---

## Anexo A — Peticiones clave (reproducibles)

```bash
# Login (token de alumno)
curl -X POST localhost:8000/api/auth/login -H 'Content-Type: application/json' \
  -d '{"usuario":"UNI-2024-003","password":"9012"}'

# CEP global: reutilizar CEP de colegiatura en extraordinario (409) y viceversa (409)
curl -X POST localhost:8000/api/extraordinarios/3/pagar -H "Authorization: Bearer $FIN" \
  -H 'Content-Type: application/json' -d '{"monto":450,"clave_rastreo_cep":"CEP-PAGO-R3-001"}'
curl -X POST localhost:8000/api/pagos/spei -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":5,"monto":3100,"clave_rastreo_cep":"CEP-EXTRA-R3-001"}'

# Beca: aprobar 30%, revocar (limpia descuento), nueva 20%
curl -X POST localhost:8000/api/becas/1/revocar -H "Authorization: Bearer $FIN" \
  -H 'Content-Type: application/json' -d '{"motivo":"Revocada por prueba ronda 3"}'

# Pago exacto con beca 20% + recargo 10%
curl -X POST localhost:8000/api/pagos/spei -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":4,"monto":2790,"clave_rastreo_cep":"CEP-PAGO-R3-001"}'

# Acta cerrada + extraordinario: la boleta histórica no se muta
curl -X POST localhost:8000/api/actas/cerrar -H "Authorization: Bearer $CTRL" \
  -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":4,"clave_materia":"LAD-403"}'
curl -X POST localhost:8000/api/extraordinarios/3/calificar -H "Authorization: Bearer $DOC" \
  -H 'Content-Type: application/json' -d '{"calificacion_extra":8.0}'

# Reingreso en baja temporal: bloqueado por acta abierta (bug N2)
curl -X POST localhost:8000/api/reinscripcion -H "Authorization: Bearer $CTRL" \
  -H 'Content-Type: application/json' -d '{"matricula":"UNI-2024-003"}'

# Boleta congelada después del cierre (bug N1)
curl -s "localhost:8000/api/comprobantes/boleta/UNI-2024-003?cuatrimestre=4" \
  -H "Authorization: Bearer $T" -o boleta.pdf
```

## Anexo B — Estado en que quedó mi expediente (solo `UNI-2024-003`)

- **Cuatrimestre:** 6.º de 9, `ACTIVO`, **130/300 créditos** (13 materias aprobadas).
- **Pagos:** 1.º a 6.º `PAGADO_CONCILIADO`; 4.º con `beca 620` + `recargo 310` → pagado $2,790; adeudo actual **$0.00**.
- **Becas:** 2 solicitudes, ambas `REVOCADA` (una 30% y una 20%, para probar ciclo de vida). Sin beca vigente.
- **Bajas:** solicitud #6 `BAJA_TEMPORAL` `AUTORIZADA`; reingreso forzado a 6.º tras cerrar el acta del 5.º (bug N2/N3).
- **Extraordinario:** #3 LAD-403 pagado $450, `ACREDITADO 8.0`, folio `EXT-UNI-20261130-CF7BDD`; la fila de boleta sigue `5.0 REPROBADA` y el kárdex muestra `8.0 EXTRA`.
- **Acta 4:** cerrada (LAD-401 9.0, LAD-402 9.1, LAD-403 5.0, LAD-404 8.9). **Acta 5:** cerrada con las 4 materias en `0.0 REPROBADA` (consecuencia del reingreso). **Acta 6:** abierta, 4 materias `CURSANDO 0.0`.
- **Constancias:** 3 emitidas (`CONST-…-F2527FC4` estudios, `CONST-…-6E5CBA4A` no adeudo, `CONST-…-066EC488` kárdex).
- **Credencial:** #3 `ENTREGADA`, vigencia `2027-08-31`, folio `CRED-UNI-2026-797587`.
- **Expediente:** 2 aprobados, 1 en revisión (Certificado de Bachillerato), 2 pendientes (Identificación, Fotografía).
- **Servicio Social:** 200/480 h, 0 pendientes, `EN_PROCESO`; convenio activo. No se liberó.
- **Notificaciones:** 22.
- **No se tocó** otra matrícula, no se reinició la demo y no se editó código ni configuración.
