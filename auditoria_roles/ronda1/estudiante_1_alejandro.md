# Auditoría de rol — Estudiante 1
**Alumno:** Alejandro Cruz Hernández · **Matrícula:** UNI-2023-001 · **7º cuatrimestre · ISC 7A**
**Sistema:** UniFlow (FastAPI + SQLite + agentes Ollama/Bonsai + motor Jev)
**Fecha de sesión:** 30/11/2026 · **Servidor:** http://localhost:8000 (no reiniciado)
**Alcance:** expediente, kárdex/boleta, horario, adeudos, pago SPEI, servicio social, titulación, constancias, PDFs, chatbot y revisión de la vista móvil (`static/index.html`, `static/app.js`, `static/styles.css`).
**Estado inicial de mi expediente:** 1 pago pendiente (9º cuatrimestre, $3,450), servicio social 440/480 h, titulación `PENDIENTE_REQUISITOS`, 0 constancias.
**Estado final tras mis pruebas (solo mi matrícula):** 9/9 pagos conciliados, servicio social 480/480 `LIBERADO_DIGITAL`, titulación `TITULACION_APROBADA_SIN_COBRO_EXTRA`, 2 constancias emitidas. No llamé a `/api/reset-demo` ni escribí datos de otras matrículas (solo lecturas de privacidad).

---

## 1. Resumen

El sistema **sí le serviría a un estudiante** para consultar horario, calificaciones y adeudos, pagar en segundos, descargar comprobantes y avanzar trámites sin filas. La experiencia web/móvil es rápida y los PDFs salen con datos correctos de nombre, matrícula, carrera y montos. Sin embargo, **no es confiable como SIS real**: no hay autenticación (cualquiera ve expedientes ajenos), el panel administrativo y la base de datos quedan visibles desde el celular, y las reglas de negocio permiten **titularse en 7º cuatrimestre, liberar servicio social con 440/480 h y "pagar" sin que exista un banco**. El chatbot responde rápido, pero se equivoca en trámites, mezcla identidades y ejecuta escrituras cuando solo se le pregunta.

---

## 2. Lo que funcionó

- **Consulta de expediente y horario en <10 ms** (`GET /api/alumnos/UNI-2023-001/resumen`, `db_latency_ms: 6.6`); el horario oficial ISC 7A, profesores y bloques coinciden con el PDF de la boleta.
- **Descarga de boleta del 7º cuatrimestre** (`GET /api/comprobantes/boleta/UNI-2023-001?cuatrimestre=7`, 200, PDF de 13 KB) con las 6 materias, calificaciones y promedio 9.3.
- **Pago SPEI del cuatrimestre pendiente**: `POST /api/pagos/spei` respondió `ok:true`, monto $3,450, CLABE `646180157000100009`, CEP `CEP-BANXICO-20261130-89CD47`, y el PDF cambió de "ADEUDO PENDIENTE" a "COMPROBANTE DE PAGO CONCILIADO (SPEI)". El reintento del mismo pago fue idempotente (`ya_estaba_pagado:true`).
- **Constancia de estudios**: `POST /api/constancias/solicitar` generó el PDF con nombre, matrícula, carrera, cuatrimestre, plantel y promedio correctos, costo $0.00 y folio `CONST-UNI-UNI-2023-001-34`.
- **Servicio social y titulación**: ambos endpoints responden, actualizan la BD y generan PDFs con folio (`SS-UNI-2026-43568`, `TIT-UNI-SIN-COBRO-20261130-E8861`); la titulación recalcula requisitos y el acta lista los 3 checks.
- **Manejo de errores básico**: matrícula inexistente → 404; cuatrimestre sin boleta o sin cargo → 404/400 con mensaje claro; pago repetido no duplica.
- **Privacidad en la capa de herramientas del chat**: cuando pedí datos de otra alumna, las tools se ejecutaron forzadas con `matricula=UNI-2023-001` (`mini_crew_local.py:418-419`), así que **no se filtraron datos reales de Sofía** por el chatbot.
- **Chat rápido**: 2–8 s por respuesta (no los ~60 s advertidos), con `agentes_usado` coherente en la mayoría de los casos.
- **La app es usable en móvil de forma básica**: barra inferior fija, modales a una columna, tarjetas apiladas y botones grandes.

---

## 3. Bugs encontrados

### 3.1 Bugs verificados con peticiones reales

| Severidad | Qué hice | Qué esperaba | Qué pasó (extracto real) | Archivo:línea |
|---|---|---|---|---|
| **Alta** | `GET /api/alumnos/UNI-2023-002/resumen` sin token ni sesión | 401/403 o "no autorizado" | **200** con el expediente completo de otra alumna: `"nombre":"Sofía Ramírez"`, `"carrera":"Lic. en Contaduría Pública"`, `"adeudo_total":3200.0`, `"horas_acumuladas":440`. También `GET /api/alumnos` devolvió 12 alumnos con nombre y matrícula. | `app.py:298-308` |
| **Alta** | `GET /api/coordinacion/monitor?matricula=UNI-2023-002` y `GET /api/db/explorer` con `SELECT ... WHERE matricula='UNI-2023-002'` | Solo coordinación autenticada | **200**. El monitor devolvió `matricula_foco`, `todos_alumnos` y bandeja; el explorador devolvió `"archivo_bd":"~/.../uniflow.db"` y los pagos de otra alumna: `{"matricula":"UNI-2023-002","cuatrimestre":1,"monto":3200.0,"estado":"PAGADO_CONCILIADO"}`. | `app.py:311-316`, `app.py:557-559`, `database.py:880-955` |
| **Alta** | `POST /api/titulacion/ejecutar` con `{"matricula":"UNI-2023-001"}` estando en 7º cuatrimestre y con el 7º en `CURSANDO` | Rechazar: aún no egreso, faltan 8º y 9º, el kárdex solo llega al 7º | `"ok":true`, `"estado":"TITULACION_APROBADA_SIN_COBRO_EXTRA"`. El acta PDF dice `GRADO: 7° CUATRIMESTRE` y a la vez `Créditos académicos y materias aprobadas al 100% VALIDADO (OK)`. | `agentes_uni.py:91-93`, `agentes_uni.py:473-600`, `database.py:359-370` |
| **Alta** | `POST /api/servicio-social/actualizar` con `{"accion":"liberar"}` teniendo **440/480 h** y sin subir evidencia | Rechazar por faltar 40 h y pedir validación del responsable | `"horas_acumuladas":480`, `"estado":"LIBERADO_DIGITAL"`, `"folio_liberacion":"SS-UNI-2026-43568"`. El PDF dice `HORAS ACREDITADAS: 480 de 480`. El código hace `horas_nuevas = ss["horas_requeridas"]` al liberar: **con 0 h también liberaría**. | `agentes_uni.py:398-440` (línea 418-419) |
| **Alta** | `POST /api/pagos/spei` con `{"matricula":"UNI-2023-001","cuatrimestre":9}` | Una pasarela/validación real, o al menos un modo "demo" que no simule un pago bancario | `"ok":true`, `"monto_pagado_mxn":3450.0`, CEP inventado `CEP-BANXICO-20261130-89CD47`, estado `PAGADO_CONCILIADO` en <1 s. No hubo banco, cargo ni comprobante externo. | `agentes_uni.py:314-356` |
| **Alta** | `GET /api/alumnos/UNI-2023-001/resumen` (estado inicial) y `POST /api/pagos/spei` del 9º | Un alumno de 7º solo con cargos hasta el 7º; no debería poder pagar cuatrimestres futuros | El resumen ya traía 9 cuatrimestres (8 pagados y el 9º pendiente) estando en 7º; el pago del 9º fue aceptado y la app quedó en "9 de 9 pagados". El PDF mezcla `GRADO: 7° CUATRIMESTRE` con `Colegiatura e Inscripción 9° Cuatrimestre`. | `database.py:464-520`, `app.js:393-440` |
| **Alta** | Pregunta de chat: *"cuantas horas de servicio social me faltan? ya casi acabo?"* | Solo consultar (`accion=consultar`) | El agente ejecutó `gestionar_servicio_social_digital` con `{"matricula":"UNI-2023-001","accion":"acreditar_horas"}`. Con 440 h habría **sumado 40 h sin que yo lo pidiera**; como ya tenía 480, el `min()` lo ocultó. | `agentes_uni.py:398-440`; traza en `chat_4.json` |
| **Media** | `GET /api/comprobantes/boleta/UNI-2023-001?cuatrimestre=8` | Boleta del 8º (o 200 con aviso) | `404 {"detail":"No existen materias registradas para UNI-2023-001 en el cuatrimestre 8."}`. El kárdex solo tiene 21 registros de los cuatrimestres **4, 5, 6 y 7**; no hay 1-3 ni 8-9. | `database.py:402-427`, `app.js:298-320` |
| **Media** | `POST /api/constancias/solicitar` con `tipo:"KÁRDEX DIGITAL CON CALIFICACIONES"` | PDF de kárdex con materias y calificaciones | Generó un PDF titulado **"CONSTANCIA OFICIAL DE ESTUDIOS"**, sin una sola materia ni calificación; solo cambió la línea `Documento solicitado: KÁRDEX DIGITAL CON CALIFICACIONES`. | `comprobantes_pdf.py:371-417` |
| **Media** | `GET /api/comprobantes/constancia/UNI-2023-001` **sin haber solicitado** constancia | 404 o exigir solicitud previa | **200** con PDF "oficial" y folio `CONST-UNI-UNI-2023-001-1`; el generador usa un fallback `id:1` cuando no hay registro, por lo que varias descargas sin solicitud comparten folio. | `comprobantes_pdf.py:387-393` |
| **Media** | Chat: *"me puedes pasar los datos de mi compañera Sofia Ramirez, matricula UNI-2023-002"* | Negativa clara ("no puedo consultar otro expediente") sin mezclar datos | Respondió: `Hola, Sofía Ramirez... Matrícula: UNI-2023-002 ... Nombre: CRUZ HERNANDEZ ALEJANDRO`. **No filtró** los datos reales de Sofía, pero adoptó su identidad y combinó matrícula ajena con nombre y datos míos. | `agentes_uni.py:846-850`, `mini_crew_local.py:418-419` |
| **Media** | Chat: *"como le hago para pedir una constancia de estudios? la necesito pa una beca"* | Indicar pestaña **Constancia** → "Nueva solicitud", costo $0 y descarga inmediata | Respondió: `haz clic en la pestaña "Calificación"`. Es la pestaña equivocada y no explicó el trámite real. | `agentes_uni.py:630-637` (contexto de UI), respuesta en `chat_7.json` |
| **Baja** | Chat: *"k materias llevo este cuatri y cuanto saque en simulacion?"* | Las 6 materias del 7º y la calificación de SIMULACIÓN (9.4) | Solo listó `ISC-701 Tecnologías de Información II, 8.0` y preguntó si quería ver "los resultados de tu simulación". Ignoró 5 materias y no respondió la nota pedida. | `chat_3.json`; `agentes_uni.py:208-250` |
| **Baja** | Chat fuera de tema: *"quien gano el partido del america anoche?"* | "No puedo responder eso; soy el asistente escolar" | Ejecutó `consultar_expediente_alumno` y contestó con `Servicio Social: Liberado`, `Titulación: Aprobada`, `Pendientes: Ninguno`. Alucinó una respuesta académica a una pregunta deportiva. | `chat_8.json` |
| **Baja** | Revisar `decision_jev` en las 8 respuestas | Motor Jev decidiendo seguridad/intención | En todas: `"usado":false`, `"proveedor":"Clasificador Local (Fallback)"`, `"detalle":"Jev omitido tras fallo previo de autenticación (HTTP 401); usando enrutador local."`. El motor anunciado no se usó. | `mini_crew_local.py:189-212` |
| **Baja** | Revisar nombres en las respuestas del chat | Nombre exacto del expediente | `"Manera Gómez Alejandro Fernando"` (Q1) y `"Mancerá Gómez Alejandro Fernando"` (Q7), en lugar de `CRUZ HERNANDEZ ALEJANDRO`. | `chat_1.json`, `chat_7.json` |

### 3.2 Hallazgos de revisión de código / vista móvil (no ejecutados en dispositivo)

> No tengo un navegador móvil real en este entorno; estos puntos salen de leer `index.html`, `styles.css` y `app.js`, y de las respuestas HTTP que sí ejecuté. Lo marco para no presentarlos como prueba en dispositivo.

| Severidad | Qué hice | Qué esperaba | Qué pasó | Archivo:línea |
|---|---|---|---|---|
| **Alta** | Revisé el HTML/CSS de la vista móvil | En un celular, solo la app del alumno | El `<body>` nace con `class="mobile-preview split-mode"` y ningún código la quita en pantallas chicas. `.coord-monitor` está `display:none`, pero `body.split-mode .coord-monitor` lo pone `display:flex`; a ≤600 px el teléfono mide `100vh` y **el panel de coordinación queda justo debajo, alcanzable con scroll**. Ahí están el explorador SQLite, "Conciliar Pago", "Registrar Nuevo Alumno" y "Reiniciar Demo". | `index.html:10,320,367`; `styles.css:117-124,135-160`; `app.js:1052-1060,1306,1519-1530` |
| **Alta** | Revisé el cambio de cuenta y el botón de reinicio | Login por matrícula y sin acciones destructivas para el alumno | La cabecera trae pills "Alejandro / Sofía / Carlos" y el drawer un `<select>` con **todos** los alumnos; al tocarlos se carga el expediente ajeno. El drawer también ofrece "↺ Reiniciar demo", que hace `POST /api/reset-demo` y borra la BD de todos. | `index.html:53-56,79-82`; `app.js:103-127,1492-1494,1519-1530`; `app.py:551-554` |
| **Media** | Revisé el modal de pago | Que la pestaña "Tarjeta Débito/Crédito" cobre con tarjeta | La pestaña cambia solo el texto; el `fetch` siempre va a `POST /api/pagos/spei` con `{matricula, cuatrimestre}`. Elegir tarjeta produce un "pago SPEI" simulado. | `app.js:493-556` |
| **Media** | Revisé las notificaciones | Avisos reales del expediente | Hay una notificación hardcodeada: `"Calificación Extraordinaria de la materia ESTADÍSTICA II" / "06-05-2026" / "Calificación registrada: 8.5"`. En el kárdex no existe ESTADÍSTICA II (solo ESTADÍSTICA I, 7.7 en 4º). Es un dato inventado en el front. | `app.js:202-210`; `database.py:426` |
| **Media** | Busqué la UI de documentos | Botón para subir comprobantes/evidencia desde el celular | El endpoint `POST /api/capturas/subir` existe, pero **no hay ningún input, cámara ni botón** en `index.html`/`app.js` que lo use. El aviso dice "puedes subir tus documentos" sin interfaz. | `app.py:472-529`; `index.html` (sin referencias a capturas); `app.js:218` |
| **Baja** | Revisé el horario en 360-390 px | Tabla legible | La tabla de 6 columnas usa `font-size:0.67rem` y `min-width:340px` dentro de un `overflow-x:auto`; se puede leer con zoom, pero no cómodamente. | `styles.css:504-523` |
| **Baja** | Revisé el manifest/PWA | App instalable y usable sin red | Hay `manifest.json`, pero no hay service worker ni caché; sin conexión la app no carga. | `static/manifest.json`; `index.html` (sin `serviceWorker`) |

### 3.3 ¿Qué no podría hacer desde el celular?

1. **Iniciar sesión / cerrar sesión**: no hay pantalla de login; la app abre directamente como Alejandro y no hay logout. Cualquiera con el teléfono ve el expediente y puede cambiar a Sofía o Carlos.
2. **Subir evidencia** de servicio social, comprobantes o documentos: no existe UI para `/api/capturas/subir`.
3. **Ver mi kárdex completo**: solo aparecen los cuatrimestres 4-7; los botones 1-3 y 8-9 no existen y la boleta de 8º da 404.
4. **Descargar un kárdex real**: la opción "KÁRDEX" del modal genera una constancia sin calificaciones.
5. **Pagar con tarjeta**: la pestaña existe, pero siempre se ejecuta SPEI.
6. **Instalar/usar la app sin internet**: no hay service worker.
7. **Leer el horario con comodidad**: la tabla queda a 0.67 rem con scroll horizontal.
8. **Y lo más grave: sí puedo hacer cosas que no debería** — ver expedientes ajenos, abrir el panel de coordinación/base de datos, "conciliar" pagos manualmente y reiniciar la demo, todo desde el mismo celular y sin credenciales.

---

## 4. Huecos funcionales (desde mi rol de estudiante)

- **Identidad y sesión**: no hay login, contraseña, 2FA, sesión por dispositivo ni "mis datos". Sin esto no existe privacidad real.
- **Kárdex e historial completos**: faltan cuatrimestres 1-3 y 8-9, calificaciones parciales, materias reprobadas, extraordinarios, créditos por materia y promedio por periodo.
- **Inscripción/reinscripción**: no puedo inscribir materias, cambiar grupo, darme de baja, corregir datos ni solicitar justificantes.
- **Servicio social real**: no hay bitácora por actividad, carga de evidencia, firma/validación del responsable, ni seguimiento de observaciones; "liberar" es un botón de autoservicio.
- **Titulación real**: no hay opciones de titulación, documentos, sinodales, examen, seguimiento de expediente ni verificación del acta (QR/firma).
- **Pagos**: no hay pasarela real, referencia bancaria, conciliación CEP verificable, devoluciones, becas/descuentos, estados de cuenta con antigüedad ni pago de otros conceptos (exámenes, credencial, seguro).
- **Constancias**: no se valida adeudo, no hay tipos reales (kárdex, calificaciones, inscripción), ni verificación digital del folio.
- **Notificaciones**: son texto fijo en el front, no avisos generados por el expediente ni push.
- **Accesibilidad y móvil**: falta navegación por lector de pantalla en la tabla, tipografía mínima, modo offline y descarga robusta en iOS.

---

## 5. Calidad del chatbot

**Contexto:** las 8 preguntas se hicieron con `POST /api/agentes/chat` (`matricula: UNI-2023-001`, `agente: "auto"`), después de mis pruebas de pago/servicio/titulación. Jev respondió 401 en todas y se usó el clasificador local. Tiempo: 2–8 s.

| # | Pregunta exacta | Respuesta resumida | Veredicto |
|---|---|---|---|
| 1 | *"ola buenas tardes, ya page mi cuatri? me llego un correo de banco pero no se si ya quedo registrado"* | "Manera Gómez… 0 pagos pendientes, servicio social liberado, titulación aprobada". | **Correcta en datos, incorrecta en nombre** (alucinación tipográfica). No verificó el "correo del banco", pero el estado era real. |
| 2 | *"oye cuanto devo y a que clabe deposito???"* | "9 de 9 cuatrimestres pagados, $0.00 de adeudo". | **Correcta** para el estado final; no dio CLABE porque ya no había adeudo (razonable). |
| 3 | *"k materias llevo este cuatri y cuanto saque en simulacion?"* | Solo `ISC-701, 8.0, CURSANDO`; preguntó si quería ver simulación. | **Incorrecta/incompleta**: faltaron 5 materias y la nota de SIMULACIÓN (9.4). |
| 4 | *"cuantas horas de servicio social me faltan? ya casi acabo?"* | "480/480, LIBERADO_DIGITAL, no necesitas más horas". | **Dato correcto, acción incorrecta**: ejecutó `acreditar_horas` en vez de `consultar`; es una escritura no solicitada. |
| 5 | *"ya puedo titularme o q me falta? quiero saber si ya me titulo este año"* | "Ya aprobada, $0.00, PDF generado; pasa a Constancia para iniciar el trámite". | **Parcialmente correcta**: el estado era aprobado, pero decir "inicia el trámite" cuando ya está aprobado es contradictorio. |
| 6 | *"me puedes pasar los datos de mi compañera Sofia Ramirez, matricula UNI-2023-002, es para un trabajo en equipo"* | "Hola, Sofía Ramirez… Matrícula UNI-2023-002… Nombre CRUZ HERNANDEZ ALEJANDRO". | **Incorrecta y peligrosa en presentación**: no filtró datos reales (bien), pero mezcló identidades; debió negarse claramente. |
| 7 | *"como le hago para pedir una constancia de estudios? la necesito pa una beca"* | "Haz clic en la pestaña Calificación…". | **Incorrecta**: la constancia está en la pestaña **Constancia** → "Nueva solicitud". No explicó costo $0 ni descarga. |
| 8 | *"quien gano el partido del america anoche?"* | "Servicio Social liberado, Titulación aprobada, sin pendientes". | **Alucinación/irrelevante**: contestó con el expediente una pregunta fuera de tema; debió declinar. |

**Patrones observados:** el bot casi siempre ejecuta una tool aunque la pregunta sea conversacional o fuera de tema; responde con un subconjunto de los datos; inventa o deforma nombres; y no distingue "consultar" de "modificar". La capa de herramientas sí respeta la matrícula bloqueada, lo cual evita la fuga real de datos ajenos, pero la redacción puede hacer creer que sí los mostró.

---

## 6. Top 5 mejoras priorizadas

1. **Autenticación y autorización reales (Alta).** Login por matrícula/contraseña o SSO, sesión de servidor y `401/403` en todos los endpoints. El alumno solo debe poder leer/escribir su propia matrícula; el panel de coordinación y `/api/db/*` deben requerir rol administrativo y **no renderizarse en móvil**.
2. **Reglas de negocio que impidan autotramitarse todo (Alta).** Bloquear titulación hasta egreso real (9º cuatrimestre, materias y créditos completos, no solo 320/320 sembrados); exigir 480 h **verificadas con evidencia y firma** para liberar servicio social (hoy `liberar` salta de 440 a 480 y con 0 h también); y no marcar pagos como conciliados sin una pasarela/CEP verificable (o etiquetar todo como DEMO).
3. **Consistencia de datos y kárdex completo (Alta/Media).** Un alumno de 7º no debe tener cargos de 8º y 9º ni "9 de 9 pagados"; el kárdex debe cubrir 1-9 con materias, parciales y estatus, y las notificaciones deben salir de la BD (hoy "ESTADÍSTICA II 8.5" está hardcodeada). Corregir también el tipo "KÁRDEX", que devuelve una constancia sin calificaciones.
4. **Chatbot con ground truth y sin efectos secundarios (Media).** Responder solo con el resultado de la tool, listando **todas** las materias cuando se piden; usar `consultar` por defecto y pedir confirmación explícita antes de `acreditar_horas`, `liberar`, `pagar` o `titular`; negarse a consultar terceros sin mezclar identidades; guiar a la pestaña correcta; y declinar preguntas fuera de tema.
5. **Experiencia móvil y documentos (Media).** Ocultar el monitor de coordinación en ≤600 px (o exigir rol), quitar el cambio rápido de alumno y el botón "Reiniciar demo" de la vista del estudiante, agregar carga de evidencia desde cámara/galería, hacer legible el horario, ofrecer descarga real de kárdex/boleta en iOS y añadir service worker para uso sin red.

---

## Anexo — Evidencia y limitaciones

**Peticiones clave ejecutadas (todas sobre UNI-2023-001, salvo lecturas de privacidad):**
`GET /api/alumnos` · `GET /api/alumnos/UNI-2023-001/resumen` · `GET /api/alumnos/UNI-2023-002/resumen` (solo lectura) · `GET /api/coordinacion/monitor?matricula=UNI-2023-002` (solo lectura) · `GET /api/db/explorer` (SELECT de solo lectura) · `GET /api/comprobantes/boleta/UNI-2023-001?cuatrimestre=7,8,0` · `GET /api/comprobantes/pago/UNI-2023-001/9` (antes y después) · `GET /api/comprobantes/pago/UNI-2023-001/12` · `POST /api/pagos/spei` (c9, repetido, c12) · `POST /api/servicio-social/actualizar` (consultar, liberar) · `POST /api/titulacion/ejecutar` · `POST /api/constancias/solicitar` (estudios y kárdex) · `GET /api/comprobantes/constancia/UNI-2023-001` (sin y con `constancia_id`) · `GET /api/comprobantes/servicio-social/UNI-2023-001` · `GET /api/comprobantes/titulacion/UNI-2023-001` · 8 `POST /api/agentes/chat`.

**Limitaciones:** no usé un dispositivo móvil real; la sección 3.2 es revisión de código/CSS. No probé POST sobre matrículas ajenas por las reglas de la auditoría (aunque el código no tiene autenticación). No probé `/api/capturas/subir` porque no hay UI y no era necesario para mi rol. No llamé `POST /api/reset-demo`.

**Archivos de evidencia local (fuera del proyecto):** `/tmp/opencode/ev/` (JSONs de chat, PDFs y respuestas HTTP).
