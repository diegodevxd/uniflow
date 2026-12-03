# Auditoría de usabilidad — Ronda 2
## Persona: “Don Ramón”, 63 años — Auxiliar de Control Escolar / Caja

**Fecha:** 1 de diciembre de 2026, 15:00–15:25 (hora local).
**Entorno:** `http://localhost:8000` (BD temporal nueva, compartida con los otros 3 auditores). No se reinició nada, no se tocó el 8010 y no se modificó ningún archivo del proyecto.
**Método:** lectura de `static/index.html`, `static/app.js`, `static/styles.css`; pruebas de API con `control`, `finanzas`, `rectoria` y alumnos propios; navegación real con Chromium headless por CDP en laptop 1366×768 y celular 390×844, midiendo `document.body.innerText`, tamaños de fuente/área táctil, estados de botones, tiempos de refresco y capturas en `/tmp/ramon2/`.
**Registros creados (prefijo del rol):** `UXS2R2-001` Ramon Prueba Dos Ventanilla (NIP 1234), `UXS2R2-002` Josefa Prueba Dos Caja (1234), `UXS2R2-003` Caja Prueba Dos Efectivo (2468), `UXS2R2-004` Pago Parcial Prueba (1357), `UXS2R2-005` Refresco Prueba Pago (8642), `UXS2R2-006` Minuscula Prueba (1111). Todos los cobros, constancias y la credencial de prueba se hicieron sobre estas matrículas. No se tocaron registros de otros auditores (`UXA2R2-*`, `UXA1R2-*`, `UXS1R2-*`).

> **Nota de método:** `docs/guia/capturar_pantallas.py` fue modificado por otro agente a las 15:06 (empezó a importar `pymupdf`, que no está instalado). Para no tocar el proyecto trabajé con una copia en `/tmp/ramon2/cap.py`.

---

## 1. Resumen: ¿Don Ramón lograría hacer sus tareas sin ayuda?

**Casi.** De las 7 tareas del puesto, 2 ya las completa solo (alta con NIP y cobro en caja con recibo), 4 las completa “con dudas” (emitir constancias —pero no registrar la entrega—, marcar credencial, consultar el corte del día y el chat, que se rompe con un typo) y **1 sigue sin poder hacerla**: corregir datos del alumno o restablecer su NIP. Además, para él —que entra como Control Escolar **y** como Finanzas— el sistema lo obliga a cerrar sesión y volver a entrar, y al hacerlo **pierde al alumno en foco**, así que tiene que buscarlo otra vez enfrente del alumno.

**Calificación de usabilidad: 3 / 10 → 6 / 10.**

| Aspecto | R1 | R2 | Comentario breve |
|---|---:|---:|---|
| Entiende dónde empezar | 4 | 7 | Hay accesos grandes “Alta de alumno / Cobrar en caja / Corte del día”, pero el inicio sigue siendo el **horario del alumno en foco**, no su bandeja. |
| Alta de alumno y entrega de NIP | 0 | 9 | Vista propia, formulario rotulado, NIP en grande, copiar e imprimir. Falla: el NIP viene **“1234” por defecto** y no hay “generar NIP”. |
| Cobrar en caja y dar recibo | 1 | 7 | Efectivo/tarjeta/transferencia, confirmación con nombre y monto, folio y recibo PDF. Falla: no acepta abonos parciales, el recibo no dice la forma de pago y el botón queda bajo el pliegue. |
| Emitir / entregar constancias firmadas | 4 | 7 | Flujo real Solicitud → Control → Rectoría → Lista, y el PDF ya trae “Firmado electrónicamente por Rectoría”. Falla: **no existe registrar la entrega** ni una cola de “listas para entregar”. |
| Marcar credencial entregada | 4 | 6 | Ya confirma. Falla: **sigue cambiando la vigencia** (2027-12-31 → 2027-08-31), no muestra quién/cuándo y no hay comprobante. |
| Capturar o corregir datos | 0 | 0 | **No existe ninguna pantalla**, aunque el backend ya tiene `editar` y `restablecer-nip`. |
| Consultar el corte del día | 1 | 5 | Ya es solo lectura del día y el total es correcto. Falla: no separa efectivo de SPEI/tarjeta, la columna “Método” sale vacía, no hay cierre de caja y el CSV “de hoy” trae 2025–2026. |
| Chat “¿quién debe en ISC?” | 2 | 6 | En singular y plural ya responde la cartera global. Falla: con **un typo** (“kien debe en isc”) vuelve a contestar del Servicio Social del alumno; sigue mostrando “GET /api/…” y “Fuente: consultar_…”. |
| Mensajes de éxito / error | 5 | 9 | Banner persistente con causa y solución, resultados que no se borran, confirmaciones con motivo. Muy bien. |
| Botones y letra para 63 años | 2 | 6 | Botones de 44 px y campos de 16 px en las pantallas de personal. Falla: la letra de las respuestas del chat es **12.96 px**, la barra superior 12.8 px y el login 35 px. |

**¿Qué falta para 10?** (1) pantalla de corrección de datos + restablecer NIP; (2) corte con desglose efectivo/tarjeta/SPEI, cierre de caja e impresión, y retirar el viejo “Generar Corte de Caja”; (3) registro de entrega de constancias y credenciales con nombre/fecha/quien entrega; (4) vista previa real de documentos y evidencias antes de aprobar; (5) chat a prueba de typos, sin rutas de API, con botones de ventanilla; (6) lenguaje y navegación de personal (no del alumno) y un solo inicio de sesión para Control + Caja.

---

## 1b. Verificación de TODOS los problemas de la ronda 1

Estado: ✅ corregido · ⚠️ parcial · ❌ sigue igual.

| # | Problema de ronda 1 | Estado | Evidencia de ronda 2 |
|---|---|---|---|
| 1 | **Bloquea:** no existe “Alta de alumnos” en el menú | ✅ | Vista `ALTA DE ALUMNO`, en el menú “➕ Alta de alumno” y en “Acciones de ventanilla”. Alta real de `UXS2R2-002` en 7 campos. |
| 2 | **Bloquea:** alta sin confirmación y sin mostrar el NIP (volvía a “1234”) | ✅ | Resultado persistente: “Alumno dado de alta / Josefa Prueba Dos Caja · UXS2R2-002 / NIP inicial para entregar al alumno: **1234** / Copiar NIP / Imprimir comprobante” + banner “Listo: Alumno dado de alta correctamente.” |
| 3 | **Bloquea:** no hay cobro en caja, solo SPEI | ✅ | Vista “COBRAR EN CAJA”: búsqueda, adeudo, concepto, forma de pago (Efectivo/Tarjeta/Transferencia), monto, confirmación y “⬇ Descargar recibo PDF”. Cobro real con folio `CAJA-UNI-20261201-34A78B`. |
| 4 | **Bloquea:** “Generar Corte de Caja” duplica histórico ($86,650) en vez del día | ⚠️ | Nueva vista **“CORTE DEL DÍA”** de solo lectura y correcta; **pero el botón viejo sigue visible** en el panel derecho: “📊 Reportes y Cortes de Caja → 💵 Generar Corte de Caja” (envía `incluir_historico: true`, sin confirmación). Dos herramientas de corte contradictorias. |
| 5 | **Bloquea:** no hay edición de datos ni restablecer NIP | ❌ | Ningún botón “Editar/Corregir/Restablecer” en la app (búsqueda en el DOM: 0 resultados). El backend sí expone `POST /api/alumnos/{m}/editar` y `/restablecer-nip`. |
| 6 | **Bloquea:** “¿Quién debe en ISC?” respondía del alumno en foco | ✅ | Singular y plural devuelven la cartera global: “Adeudos encontrados (1 registro(s), suma $3,450.00 MXN): UNI-2023-001 · CRUZ HERNANDEZ ALEJANDRO…”. |
| 7 | **Confunde:** constancia se emitía al instante, sin revisión ni firma de Rectoría | ✅ | Flujo de 4 pasos; bandeja Control → “✔ Aprobar y enviar a Rectoría” → bandeja Rectoría → “✍ Firmar electrónicamente” → “Lista para descarga”. PDF: “Firmado electrónicamente por Rectoría · Dra. Laura Méndez Ríos, Rectora · 2026-12-01 15:09:10”. |
| 7b | **Confunde:** no hay acuse de entrega de la constancia | ❌ | La tarjeta lista solo tiene “⬇ Descargar PDF”; no hay “Marcar entregada”, ni fecha, ni quién la entregó, ni cola de “listas para entregar”. |
| 8 | **Confunde:** no se puede ver el documento/evidencia antes de aprobar (0 imágenes, 0 enlaces) | ❌ | `#card-expediente-docs`: **0 `<img>` y 0 `<a>`**; `#bandeja-cards-list`: **0 imágenes y 0 enlaces** (solo la etiqueta “✓ Con respaldo / evidencia”). Sigue aprobando a ciegas. |
| 9 | **Confunde:** “Validar horas” abría con 40 h por defecto aunque no hubiera pendientes | ⚠️ | Ya está deshabilitado “✓ Sin horas pendientes” y el modal dice “disponibles pendientes: 24 h”. **Pero** sigue siendo un campo libre de horas, no “Aprobar este reporte”, y no muestra la evidencia. |
| 10 | **Confunde:** “Entregar” credencial sin confirmar y cambiando la vigencia | ⚠️ | Ya pide “¿Confirmas que entregaste la credencial al alumno UXS2R2-002? Esta acción no se puede deshacer.” **Pero la vigencia sigue cambiando** de 2027-12-31 a 2027-08-31 y no muestra quién/cuándo (el dato `atendida_por: control` existe pero no se pinta). |
| 11 | **Confunde:** lenguaje de alumno en el portal de personal | ❌ | Persisten “Consultas sobre tu expediente”, “Mis Trámites”, “¿Cómo avanza tu constancia o trámite?”, “Pedir Constancia”, “NO TIENES ADEUDOS”, barra inferior “Boletas / Pagos” y la cabecera de la bandeja mostrando “Alejandro Cruz UNI-2023-001”. |
| 12 | **Confunde:** el monitor decía “en tiempo real” pero el reloj se congelaba | ⚠️ | El chip nuevo sí avanza (“Actualizado hace 3 s”) y el sondeo cada 10 s funciona. **Pero** el panel derecho sigue mostrando “Recepción Institucional en Tiempo Real · Última actualización 15:16:23” y a los 12 s seguía en 15:16:23. Dos relojes, uno vivo y otro muerto. |
| 13 | **Confunde:** tras un pago de otra persona, Finanzas seguía en “1 PAGO PENDIENTE” | ✅ | Con el alumno en foco, un pago externo por SPEI cambió la tarjeta a “AL CORRIENTE / NO TIENES ADEUDOS” a los ~16 s, sin recargar. |
| 14 | **Confunde:** al cambiar de rol quedaba visible el visor SQL del turno anterior | ✅ | Entré como `admin`, abrí el explorador SQL, cerré sesión y entré como `control`: `/SQLite|Visor SQL|Registrar Nuevo Alumno/` → `false`. |
| 15 | **Confunde:** en móvil el corte quedaba a 3,255 px y la tabla de alumnos se cortaba | ✅ | “Caja” y “Corte del día” ya son pantallas propias (accesibles desde “Más”). La tabla del corte es legible; solo desborda 26 px (356 vs 330). |
| 16 | **Confunde:** el chat mostraba Markdown crudo y rutas de API | ⚠️ | El Markdown de las respuestas deterministas ya no se ve… **pero** cuando cae al LLM vuelve el crudo (“**Nota sobre el expediente:**”) y siguen “Para el reporte CSV: GET /api/reportes/adeudos?formato=csv” y “Fuente: consultar_adeudos_por_carrera_plantel → pagos_cuatrimestres…”. |
| 17 | **Confunde:** las 5 preguntas rápidas son del alumno | ❌ | Sin cambios: “💳 ¿Cómo pago mi cuatrimestre?”, “📋 ¿Debo algún pago?”, “📄 Ver mis calificaciones”, “🤝 ¿Cómo va mi servicio social?”, “🎓 ¿Qué falta para titularme?”. |
| 18 | **Confunde:** Finanzas ve “Constancias” y al emitir recibe 403 | ❌ | Como `finanzas`, el botón “Solicitar Nueva Constancia (Gratuita)” sigue visible; al pulsar: “No se envió la solicitud / Tu rol no tiene permiso para esta acción. Solicita apoyo a Control Escolar o Coordinación.” (mensaje mejor, botón indebido). |
| 19 | **Confunde:** botones de 20–26 px y letra de 11–13 px | ⚠️ | Botones de 44 px y etiquetas de 16 px en las vistas de personal; **pero** la respuesta del chat mide **12.96 px**, la barra superior 12.8 px, el login 35 px de alto y 12 px de etiqueta, y el selector “Expediente en foco” 33 px. |
| 20 | **Confunde:** acciones exitosas sin mensaje y toasts de 5 s | ✅ | `mostrarBannerAccion` persistente + `mostrarResultado` que no se borra + confirmaciones. Los toasts de 5.2 s siguen, pero ya son un extra, no la única señal. |
| 21 | **Molesta:** jerga SPEI/CLABE/CEP para caja | ⚠️ | La caja ya no pide nada bancario (“Cobra en ventanilla sin pedir clave bancaria”). **Pero** la vista “Finanzas” de personal sigue explicando “CLABE de 18 dígitos”, “clave de rastreo del banco (CEP)” y “simulación demo”. |
| 22 | **Molesta:** recargo/condonación con `prompt()` del navegador | ❌ | `static/app.js:2109,2111` siguen usando `prompt("Porcentaje de recargo…")` y `prompt("Fecha de vencimiento…")`; la calificación de extraordinario también (`:2932`). |
| 23 | **Molesta:** login sin ver contraseña, sin aviso de mayúsculas ni “¿olvidó su NIP?” | ❌ | Pantalla igual: inputs de 36 px, sin ojo, sin Bloq Mayús, sin recuperación. Solo el aviso “Entorno de demostración…”. |
| 24 | **Molesta:** error de NIP corto en inglés | ✅ | “El NIP del alumno debe tener entre 4 y 16 caracteres alfanuméricos.” (en el alta). *Salvedad:* un 422 con campo extra sigue devolviendo “Extra inputs are not permitted” por API, fuera del flujo normal. |
| 25 | **Confunde:** al pulsar F5 el alumno en foco volvía a Alejandro | ✅ | Enfocué `UXS2R2-003`, recargué con F5 y siguió en `UXS2R2-003`. |
| 26 | **Confunde:** pasar de Control a Caja obliga a otra sesión y pierde el contexto | ❌ (nuevo) | Tras cerrar sesión como `control` (foco `UXS2R2-005`) y entrar como `finanzas`, el foco volvió a `UNI-2023-001` (Alejandro) y la vista a Inicio. |

**Conteo: 11 corregidos (✅), 7 parciales (⚠️), 9 siguen (❌) — 27 puntos verificados.**

---

## 2. Tareas probadas

| Tarea | Pasos que hizo Don Ramón | ¿Lo logró? | Dónde se confundió | Qué vio en pantalla (texto exacto) |
|---|---|---|---|---|
| **1. Dar de alta a un alumno y entregarle su NIP** | Entró como `control` → “➕ Alta de alumno” (menú o tarjeta “Acciones de ventanilla”) → llenó Matrícula, Nombre, Carrera, Cuatrimestre, Plantel, Turno → “Guardar alumno”. | **Sí** | El campo “NIP inicial” ya trae **1234** y no dice que se usará tal cual; no hay botón “Generar NIP”. Después de guardar, “Copiar NIP” e “Imprimir comprobante” quedan **debajo del pliegue** (hay que bajar). | “Alta de alumno / Registra a un alumno nuevo / Llena los datos y guarda. Al terminar verás el **NIP inicial** en grande…”. Resultado: “Alumno dado de alta / Josefa Prueba Dos Caja · UXS2R2-002 / Licenciatura en Administracion · 1° cuatrimestre · MATUTINO · Plantel Central / NIP inicial para entregar al alumno: **1234** / Copiar NIP / Imprimir comprobante”. Banner: “Listo: Alumno dado de alta correctamente. / Matrícula UXS2R2-002. Entrega el NIP que aparece en pantalla.” |
| **1b. Alta con matrícula repetida / NIP corto** | Volvió a capturar `UXS2R2-002`; luego un NIP “12”. | **Sí** (entiende el error) | El mensaje es claro, pero el error se queda pegado hasta que vuelve a guardar; nada le dice “cambia la matrícula”. | “No se pudo dar de alta al alumno / La matrícula UXS2R2-002 ya existe en la base de datos.” · “El NIP del alumno debe tener entre 4 y 16 caracteres alfanuméricos.” |
| **2. Cobrar en caja y dar recibo** | Entró como `finanzas` → “💵 Cobrar en caja” → buscó “UXS2R2-003” → revisó “Adeudo neto: $3,400 MXN” → forma de pago **Efectivo** → “Registrar cobro y generar recibo” → confirmó. | **Sí** | Al abrir la vista, **sin buscar nada**, ya está seleccionado Alejandro (`UNI-2023-001`) con su adeudo y el monto cargado: riesgo de cobrar al alumno equivocado. El botón de cobro queda a 1,039 px (móvil) / bajo el pliegue (laptop). | Confirmación: “¿Registrar un cobro de $3,400 MXN (efectivo) a Caja Prueba Dos Efectivo por el 2° cuatrimestre? Esta acción no se puede deshacer.” Resultado: “Cobro registrado / Cobro en caja registrado con folio CAJA-UNI-20261201-34A78B por $3,400.00 MXN (EFECTIVO). / Folio: CAJA-UNI-20261201-34A78B / Forma de pago: EFECTIVO / ⬇ Descargar recibo PDF”. Banner: “Listo: Cobro registrado correctamente. / Folio CAJA-UNI-… Entrega el recibo al alumno.” |
| **2b. Cobro parcial (abono de $1,000)** | Escribió 1000 en “Monto a cobrar”. | **No** | No hay abonos: el sistema exige el monto exacto; el mensaje no ofrece alternativa. | “El monto ingresado ($1,000.00) no coincide con el monto neto a cobrar ($3,400.00 MXN).” |
| **3. Emitir / entregar una constancia ya firmada** | Como `control`: enfocó a `UXS2R2-002` → “Solicitar Nueva Constancia (Gratuita)” → “Enviar Solicitud de Constancia” → fue a “Pendientes” → “✔ Aprobar y enviar a Rectoría” → confirmó. Cerró sesión, entró como `rectoria` → “✍ Firmar electrónicamente” → confirmó. Volvió como `control` y descargó el PDF. | **Sí para emitir y descargar; no para entregar** | Para entregar tiene que **recordar la matrícula y buscarla**; no hay cola de “constancias listas para entregar” ni botón “Marcar entregada”. El PDF dice “Emisión Digital Inmediata”, lo que contradice el flujo de 4 pasos. | Solicitud: “Pasos: 1. Envías solicitud → 2. Revisa Control Escolar → 3. Firma Rectoría → 4. Descargas PDF.” Bandeja: “¿Confirmas que el expediente de UXS2R2-002 está completo y listo para firma electrónica de Rectoría?” Rectoría: “Al firmar, el documento oficial de UXS2R2-002 quedará habilitado inmediatamente para descarga con sello institucional y código QR.” Tarjeta final: “Lista para descarga / ⬇ Descargar PDF” (**sin** “Entregada”). |
| **4. Marcar la credencial como entregada** | Como alumno `UXS2R2-002` solicitó credencial; como `control` enfocó al alumno → “Credencial Escolar” → “Entregar” → confirmó. | **Con dudas** | Los tres botones “Imprimir / Lista / Entregar” son iguales y se puede saltar de “Solicitada” a “Entregada”. La vigencia cambia sola y no hay comprobante. | Antes: “Vigencia: 2027-12-31 · Trámite escolar / Solicitada”. Confirmación: “¿Confirmas que entregaste la credencial al alumno UXS2R2-002? Esta acción no se puede deshacer.” Después: “Vigencia: 2027-08-31 / Entregada”, sin fecha ni quién. |
| **5. Capturar o corregir datos** | Buscó “Editar”, “Corregir”, “Restablecer NIP” en expediente, menú y monitor. | **No** | No existe en la interfaz. Solo puede pedir apoyo a admin/SQL. | No aparece ningún botón de edición (0 coincidencias en el DOM). El expediente solo permite aprobar/rechazar documentos y avanzar estados. |
| **6. Consultar el corte de caja del día** | Como `finanzas` → “📊 Corte del día”. | **Con dudas** | El total es correcto, pero **no dice cuánto es efectivo y cuánto tarjeta/SPEI**, la columna “Método” sale vacía, no hay “Cerrar caja” ni impresión, y el botón “Descargar CSV de ingresos de hoy” baja **todo el histórico**. | “Corte del día (solo lectura). / Muestra únicamente las operaciones de hoy… / Total del día: $6,800 MXN / 2 operación(es) registrada(s) hoy. / COLEGIATURA_VENTANILLA: $6,800 / ⬇ Descargar CSV de ingresos de hoy”. Tabla: “Hora · Alumno · Concepto · Método · Monto / 15:07 · UXS2R2-003 · COLEGIATURA_VENTANILLA · (vacío) · $3,400”. |
| **7. Chat de ventanilla: “¿quién debe en ISC?”** | Como `control`, con `UXS2R2-003` en foco, abrió “Chat” y escribió “¿Quién debe en ISC?”. | **Sí** | La respuesta es correcta, pero habla como “Agente Finanzas SPEI Cero-Papel”, termina con una ruta de API y muestra “Fuente:”. | “Adeudos encontrados (1 registro(s), suma $3,450.00 MXN): - UNI-2023-001 · CRUZ HERNANDEZ ALEJANDRO (INGENIERÍA EN SISTEMAS COMPUTACIONALES / Plantel Alfa)… Para el reporte CSV: GET /api/reportes/adeudos?formato=csv (requiere sesión de personal).” |
| **7b. La misma pregunta con un typo** (“kien debe en isc”) | La escribió como teclea él, rápido y con faltas. | **No** | Vuelve al expediente en foco y responde del Servicio Social; aparece Markdown crudo y jerga de Banxico. | “El alumno **UXS2R2-001** tiene un estado de **Servicio Social en "en proceso"**… **Nota sobre el expediente:** … La conciliación SPEI con Banxico no se ha realizado… Fuente: consultar_servicio_social_lectura → servicio_social, servicio_social_reportes, convenios_servicio_social”. |

---

## 3. Problemas de usabilidad de la ronda 2

Severidad: **Bloquea** = no termina la tarea · **Confunde** = la termina mal o con miedo · **Molesta** = fricción evitable.

| Severidad | Pantalla | Problema | Por qué confunde a Don Ramón | Propuesta concreta |
|---|---|---|---|---|
| **Bloquea** | Expediente (todas) | **No hay “Corregir datos” ni “Restablecer NIP”**, aunque el backend ya lo soporta. | Es su tarea diaria: un apellido mal, un turno equivocado, un alumno que olvidó su NIP. Hoy tiene que pedir ayuda. | Botón grande **“✏ Corregir datos del alumno”** en el expediente, con campos editables, “Motivo del cambio” obligatorio y bitácora; **“🔑 Restablecer NIP”** con confirmación y comprobante imprimible. |
| **Bloquea** | Corte del día | **No se puede cerrar la caja** ni imprimir el corte; no hay desglose efectivo vs. tarjeta vs. SPEI. | Para cuadrar la caja necesita el total **en efectivo**, no solo el total del día. Sin cierre no hay corte firmado del turno. | Añadir “💵 Efectivo: $X · 💳 Tarjeta: $Y · 🏦 SPEI: $Z”, selector de turno, nombre del cajero, **“🖨 Imprimir corte”** y **“🔒 Cerrar caja del día”** con confirmación y folio. |
| **Bloquea** | Corte del día (CSV) | El botón “⬇ Descargar CSV de ingresos **de hoy**” descarga **todo el histórico** (41 filas de 2025 y 2026), aunque el archivo se llame `corte_dia_2026-12-01.csv`. | Si lo entrega a la dirección, manda cifras de dos años creyendo que son del día. | Generar el CSV con filtro `fecha=hoy` (o renombrar el botón a “Histórico completo”). |
| **Bloquea** | Panel derecho · Reportes | Sigue vivo el botón viejo **“💵 Generar Corte de Caja”** que crea un corte con `incluir_historico: true`, sin confirmación, a 3,348 px de scroll y con letra de 11.52 px. | Tiene dos “cortes”: uno correcto y uno que duplica el histórico. Va a pulsar el equivocado. | **Retirar** “Generar Corte de Caja” del panel de Finanzas o convertirlo en “Ver cortes anteriores (solo lectura)”; dejar un único camino: “Corte del día”. |
| **Confunde** | Cobrar en caja | Al abrir la vista **ya está seleccionado el primer alumno** (Alejandro) con monto y formulario listos. | Con fila en ventanilla puede cobrar al alumno equivocado sin notarlo; solo la confirmación lo salva. | Selector vacío con “Selecciona o busca al alumno…” y el formulario bloqueado hasta elegir; mostrar foto/nombre en grande. |
| **Confunde** | Cobrar en caja | No acepta **abonos parciales** (monto exacto obligatorio). | En ventanilla es normal que el alumno pague una parte; Don Ramón no puede registrarlo. | Permitir “Pago parcial”, mostrar “Abono $1,000 · Saldo $2,400” y emitir recibo de abono. |
| **Confunde** | Recibo de caja (PDF) | El recibo no indica la **forma de pago** ni quién lo recibió. | No sirve para comprobar el efectivo contra la caja. | Añadir “Forma de pago: EFECTIVO”, “Recibió: [cajero]”, fecha/hora y línea de firma del alumno. |
| **Confunde** | Cobrar en caja | Después de un pago hecho por otra persona, la caja **sigue mostrando el adeudo** y el formulario listo (14 s después seguía “Adeudo neto: $3,400”). | Puede intentar cobrar dos veces; el backend lo rechaza y él cree que el sistema falla. | Refrescar la caja con `/api/novedades` (como la bandeja) y avisar “Este alumno acaba de pagar en línea”. |
| **Confunde** | Constancias | No hay **registro de entrega** ni cola de “listas para entregar”; solo “Descargar PDF”. | Su tarea es entregar en ventanilla y dejar acuse; hoy no puede demostrar que entregó. | Estado **ENTREGADA** con “Entregué a [nombre], fecha, quién entrega”, comprobante de entrega y bandeja “Constancias listas para entregar”. |
| **Confunde** | Constancias (PDF) | El PDF firmado todavía dice **“Emisión Digital Inmediata”**. | Contradice el flujo de 4 pasos que acaba de ver; parece que no pasó por Rectoría. | Cambiar a “Documento emitido previa revisión de Control Escolar y firmado por Rectoría”. |
| **Confunde** | Credencial | “Entregar” **reescribe la vigencia** (2027-12-31 → 2027-08-31) y no muestra fecha/quién. | El alumno recibe una credencial con vigencia distinta a la solicitada y Don Ramón no sabe por qué. | Conservar la vigencia; mostrar “Entregada el 01/12/2026 por control (Ventanilla)” y un comprobante. |
| **Confunde** | Chat | Un **typo** (“kien”) hace que vuelva a responder del alumno en foco, con Markdown crudo y “Banxico”. | Él teclea despacio y con faltas; el chat “se rompe” justo con la pregunta de la fila. | Normalizar más variantes o mostrar “No entendí, ¿quisiste decir ‘¿quién debe en ISC?’” con botón; nunca caer al expediente en foco para preguntas globales. |
| **Confunde** | Chat | Sigue mostrando **rutas de API** (“GET /api/reportes/adeudos?formato=csv”) y **“Fuente: consultar_…”**. | Parecen errores del sistema y no puede hacer clic. | Reemplazar por botón “⬇ Descargar lista” y ocultar “Fuente” en un “Ver detalle técnico” plegado. |
| **Confunde** | Chat vs. Bandeja | Como `finanzas`, la bandeja dice **2 becas pendientes**, pero el chat responde “0 beca(s), 1 baja(s), 1 reporte(s) de Servicio Social…”. | Dos números distintos para “pendientes”; no sabe cuál creer. | Que el chat use exactamente `GET /api/bandeja` del rol y diga “Tienes 2 becas por dictaminar”. |
| **Confunde** | Campana / Avisos | La campana muestra **avisos del alumno en foco** (“Pago recibido en Caja… Ya puedes descargar tu recibo”, “Sube los 5 documentos…”). | Cree que son tareas suyas; son mensajes para el joven que tiene enfrente. | En modo personal, la campana debe mostrar avisos del personal y, si se quiere, “Avisos del alumno en foco” en una pestaña aparte. |
| **Confunde** | Inicio | El inicio de personal es el **horario del alumno en foco** (Alejandro), no la bandeja ni la ventanilla. | Cada vez que entra ve clases de un alumno que no le importan. | Inicio de personal = **Bandeja** + accesos grandes; el horario solo al abrir un expediente. |
| **Confunde** | Cabecera | La cabecera muestra “Alejandro Cruz UNI-2023-001” también en Bandeja, Alta y Caja. | Cree que la bandeja o el alta son “de Alejandro”. | Mostrar “Ventanilla · Control Escolar” y, aparte, “Alumno en foco: …” solo donde aplique. |
| **Confunde** | Login / cambio de rol | Para pasar de Control a Caja hay que **cerrar sesión**; al volver, el foco se pierde y regresa a Alejandro. | Es la misma persona en la misma ventanilla; pierde al alumno y tiene que buscarlo otra vez. | Permitir un usuario con ambos roles (Control + Caja) o conservar el foco al cambiar de sesión en la misma máquina. |
| **Confunde** | Barra inferior (móvil) | Etiquetas de alumno: “Boletas”, “Pagos”, “Chat”; “Salir” está **al mismo nivel que los nombres de alumnos**. | Puede pulsar “Salir” creyendo que cierra el expediente y cierra la sesión. | En personal: “Bandeja · Alumnos · Caja · Chat · Más”, y “Salir” separado en el menú de perfil con confirmación. |
| **Molesta** | Bandeja | 5 pendientes visibles ≈ 20 botones; sin vista previa de la evidencia; la página mide 6,547 px en celular. | Se pierde entre tarjetas; aprueba sin ver el documento. | Tarjeta con miniatura del documento (clic para ampliar), una acción primaria y el resto en “⋯”. |
| **Molesta** | Cobrar en caja | El botón “Registrar cobro y generar recibo” queda a 1,039 px (móvil) y bajo el pliegue (laptop), porque el panel derecho ocupa media pantalla. | Cada cobro exige bajar; en una fila de 20 alumnos es lento. | Caja/Corte a **ancho completo** (sin panel derecho) y botón de cobro fijo al pie. |
| **Molesta** | Corte del día | La columna “Método” está **vacía** y el concepto sale como “COLEGIATURA_VENTANILLA”. | No puede conciliar efectivo/tarjeta. | Devolver `metodo_pago` en `/api/cortes-caja/hoy` y traducir a “Colegiatura en ventanilla”. |
| **Molesta** | Barra superior y chat | Letra de 12.8 px en la barra y **12.96 px en las respuestas del chat**; login de 35 px. | A 63 años la respuesta del chat es lo más importante y es lo más chico. | 16 px mínimo en burbujas y barra; login con campos y botón de 44 px. |
| **Molesta** | Finanzas (personal) | Sigue mostrando la explicación SPEI (“CLABE de 18 dígitos”, “CEP”, “simulación demo”) y el botón “Pagar”. | El cajero no usa SPEI; puede confundir “Pagar” con “Cobrar”. | En modo personal, ocultar la pasarela SPEI y dejar solo “Cobrar en caja”. |
| **Molesta** | Recargos / extraordinarios | `prompt()` del navegador para “Recargo %”, fecha y calificación. | Los cuadros del navegador parecen errores y no muestran el efecto en el recibo. | Modal con monto resultante, motivo y confirmación. |
| **Molesta** | Buscador de expediente | No hay buscador de alumnos en el expediente; solo un `<select>` con todos (33 px) y 5 accesos fijos (Alejandro, Valeria…). | Con cientos de alumnos no puede llegar al suyo si no viene de una tarjeta. | Campo “Buscar alumno por nombre o matrícula” en la cabecera del expediente, como el de Caja. |

---

## 4. Flujos de aprobación: quién inicia, quién debería aprobar y qué hace hoy el sistema

| Trámite | Quién lo inicia (hoy) | Quién debería aprobarlo en la vida real | Qué hace hoy el sistema | Qué falta |
|---|---|---|---|---|
| **Constancias** (estudios, no adeudo, kárdex, beca) | Alumno desde su portal o Control Escolar desde “Solicitar Nueva Constancia”. | Control Escolar revisa expediente y adeudo; **Rectoría firma**; ventanilla entrega y recoge acuse. | Flujo completo: `SOLICITADA → (Control) APROBAR_PARA_FIRMA → (Rectoría) FIRMAR → LISTA_PARA_DESCARGA`; PDF con “Firmado electrónicamente por Rectoría · Dra. Laura Méndez Ríos, Rectora”. El botón de la bandeja dice “✔ Aprobar y enviar a Rectoría” y Rectoría ve solo su bandeja. | Acuse de entrega (quién/cuándo), cola “listas para entregar”, vista previa del documento antes de aprobar/firmar, y cambiar “Emisión Digital Inmediata” del PDF. Rectoría firma sin ver el documento. |
| **Horas de Servicio Social** | Alumno reporta horas con evidencia (obligatoria). | Coordinación/Departamento de Servicio Social revisa **cada reporte y su evidencia**, valida y firma la liberación a las 480 h. | Control ve el reporte pendiente en la bandeja (“Validar 24 h de Servicio Social”), el modal muestra “disponibles pendientes: 24 h” y topes (40 h/7 días); “Liberar (480 h)” está deshabilitado hasta llegar a la meta. | Aprobar/rechazar **por reporte** con vista previa de la evidencia (hoy 0 imágenes/0 enlaces), firma/folio de quien libera y aviso al alumno. |
| **Becas** | Alumno solicita (tipo, % y motivo). | Comité de Becas / Finanzas dictamina; descuentos altos los autoriza Dirección/Rectoría; se emite acuerdo firmado. | Finanzas ve la beca en su bandeja y dictamina con confirmación (“¿Seguro que deseas aprobar la beca de 25% a Carlos Mendoza (UNI-2024-003)?…”); el rechazo exige motivo ≥ 5 caracteres. | Dictamen con documento firmado, vigencia del beneficio y, si aplica, **firma de Rectoría**; hoy no hay comité ni oficio. |
| **Bajas** (temporal / definitiva) | Alumno solicita con motivo; confirmación que advierte consecuencias. | Tutor/Coordinación académica opina; Control Escolar autoriza; la **definitiva** requiere Dirección/Rectoría. | Control autoriza/rechaza desde la bandeja con confirmación por nombre y motivo obligatorio al rechazar. La baja definitiva no tiene paso adicional de Rectoría. | Visto bueno previo de tutor/coordinación, oficio firmado y bloqueo de trámites según el tipo. |
| **Credencial** | Alumno solicita (nueva/reposición). | Control Escolar imprime, entrega en ventanilla y recoge firma del alumno; no requiere Rectoría. | Control avanza “Imprimir → Lista → Entregar”; “Entregar” ya confirma, pero **cambia la vigencia** y no muestra fecha/quién; se puede saltar directo de “Solicitada” a “Entregada”. | Conservar vigencia, mostrar “Entregada el … por …”, comprobante de entrega y bloquear saltos de etapa. |
| **Exámenes extraordinarios** | Alumno solicita sobre materia reprobada (ya solo `REPROBADA`). | Control/Coordinación autoriza; Finanzas cobra el derecho; Academia programa y aplica; **docente y Control firman el acta**. | El alumno solicita; Finanzas pulsa “Pagar $450” y se marca pagado al instante; el docente captura la calificación con `prompt()`. | Autorización previa, programación (fecha/aula), recibo del derecho y acta firmada; eliminar `prompt()`. |
| **Reinscripción** | Control Escolar (no el alumno) pulsa “🔄 Aplicar reinscripción”. | El alumno solicita/acepta; Control valida adeudo; Coordinación autoriza grupo/plantel; se entrega constancia de inscripción. | Un clic con confirmación avanza al siguiente cuatrimestre, asigna grupo y genera el cargo; no hay solicitud del alumno ni autorización previa. | Solicitud del alumno, resumen de materias/grupo/monto, aceptación, validación de adeudo y constancia de inscripción. |
| **Titulación** | Control Escolar pulsa “Aprobar Titulación ($0)” → “Solicitar Aprobación de Titulación”. | El alumno inicia; Control verifica requisitos; **Rectoría firma el Acta**; la cédula la registra la SEP (fuera del sistema). | La UI sigue llamando a `POST /api/titulacion/ejecutar`: al aprobar Control se genera el Acta. La bandeja de Rectoría tiene “✍ Firmar Acta”, pero **la UI nunca usa `/api/titulacion/solicitar`**, así que en la práctica el acta se emite sin pasar por la cola de firma. | Conectar el botón a `/api/titulacion/solicitar`, mostrar la solicitud del alumno, impedir que Control genere el acta antes de la firma de Rectoría y dar seguimiento a la cédula. |

**Resumen de firmas:** hoy solo **constancias** y (si se usa la API nueva) **actas de titulación** pasan por Rectoría. **Becas, bajas definitivas, extraordinarios y liberación de Servicio Social no tienen firma de Rectoría**, aunque en la vida real la requieren.

---

## 5. Actualización en tiempo real

El sondeo a `/api/novedades` corre cada **10 s** (se pausa con la pestaña oculta). El chip “Actualizado hace N s” avanza con cada respuesta del servidor. **Pero el chip es engañoso**: mide que el sondeo respondió, no que la pantalla que está viendo se haya vuelto a consultar.

| Pantalla | ¿Se actualiza sola tras una acción propia? | Tras una acción de otra persona | Tiempo medido |
|---|---|---|---|
| Bandeja de pendientes | Sí | **Sí** | Total 2→3, badge 2→3 y tarjetas 4→6 a los **10 s**; sin mensaje que explique qué llegó. |
| Constancia del alumno en foco | Sí | **Sí** | “Solicitada” → “Lista para descarga” a los **6 s**; **sin aviso visible**. |
| Finanzas del alumno en foco | Sí | **Sí** | Pago SPEI externo: “1 PAGO PENDIENTE” → “AL CORRIENTE” a los **16 s**. |
| **Corte del día** | Solo al pulsar “↻ Actualizar ahora” o al volver a entrar | **No** | Cobro externo de $3,400: seguía en **$6,800 / 2 ops** a los 15 s, con el chip en verde (“Actualizado hace 4 s”); el servidor ya tenía **$10,200 / 3 ops**. |
| **Caja / Cobrar** | Sí, tras cobrar | **No** | Pago externo: 14 s después seguía “Adeudo neto: $3,400 MXN” y el formulario listo para cobrar. |
| Monitor derecho (“Recepción Institucional en Tiempo Real”) | No | No | “Última actualización **15:16:23**”; 12 s después, **15:16:23**. El reloj sigue congelado. |
| Avisos / campana | Sí al marcar leído | Sí, con el sondeo | El contador cambia, pero los avisos son del **alumno en foco**, no del personal. |
| Credencial | Sí | Sí (con el sondeo) | Cambia el estado al refrescar; sin aviso. |
| Mis Trámites | Sí | Sí | Cambia con el sondeo; sin aviso al personal. |

**Pantallas que quedan viejas:** **Corte del día** y **Caja** son las dos críticas para Don Ramón. En ambas el chip dice “actualizado” mientras el dato sigue viejo. Además, **no hay ningún aviso** cuando otra persona firma una constancia o cuando entra una solicitud nueva: la lista cambia en silencio.

---

## 6. Top 10 cambios priorizados para Don Ramón

1. **“✏ Corregir datos” y “🔑 Restablecer NIP” en el expediente**, con motivo, bitácora, confirmación y comprobante. *Es la única tarea que hoy no puede hacer y el backend ya la soporta.*
2. **Corte de caja de verdad:** desglose **efectivo / tarjeta / SPEI**, turno, cajero, **imprimir** y **cerrar caja** con folio; quitar el viejo “Generar Corte de Caja” del panel. *Hoy no puede cuadrar el efectivo ni cerrar el día.*
3. **Arreglar el CSV “de hoy”** (que filtre la fecha) y devolver `metodo_pago` en `/api/cortes-caja/hoy`. *Hoy baja 41 operaciones de 2025–2026 con nombre de “corte del día”.*
4. **Registro de entrega de constancias**: cola “listas para entregar” y botón “Entregué a [nombre]”, con fecha y quién entrega. *Hoy solo puede descargar el PDF; no hay acuse.*
5. **Vista previa de documentos y evidencias** (miniatura + ampliar) antes de aprobar en Bandeja, Expediente y Servicio Social. *Hoy aprueba a ciegas: 0 imágenes y 0 enlaces.*
6. **Chat a prueba de Don Ramón:** tolerar “kien/quien”, nunca caer al alumno en foco para preguntas globales, quitar rutas de API y “Fuente”, y poner botones de ventanilla (“¿Quién debe en ISC?”, “Corte de hoy”, “Pendientes de hoy”). *Un typo hoy devuelve la respuesta equivocada.*
7. **Caja sin alumno precargado, con abonos parciales y recibo con forma de pago y firma.** *Hoy abre con Alejandro listo para cobrar y no acepta abonos.*
8. **Credencial: conservar la vigencia, mostrar “Entregada el … por …” y no permitir saltos de etapa.** *Hoy cambia la vigencia sin avisar.*
9. **Un solo inicio para Control + Caja (o conservar el alumno en foco al cambiar de rol)** y **quitar “Salir” de la fila de alumnos**. *Hoy pierde el expediente cada vez que cambia de rol.*
10. **Lenguaje y navegación de personal:** inicio = Bandeja (no el horario), campana con avisos del personal, “Mis Trámites” → “Trámites del alumno”, barra “Bandeja · Alumnos · Caja · Chat · Más”, y 16 px en chat/barra. *Hoy el sistema le habla como si fuera el alumno.*

**Complementos (11–14):** ocultar “Solicitar constancia” a Finanzas; retirar la pasarela SPEI del modo personal; sustituir `prompt()` de recargo/condonación por modales; login con ojo para ver la contraseña, aviso de Bloq Mayús y “¿Olvidó su NIP?” con campos de 44 px.

---

## 7. Anexo: evidencia, mediciones y límites

### Capturas (en `/tmp/ramon2/`)
- `01_control_inicio.png` — inicio de Control: horario del alumno en foco y accesos de ventanilla.
- `02_alta_vacia.png`, `03_alta_resultado.png` — alta y NIP “1234” en grande (botones de copiar/imprimir bajo el pliegue).
- `04_alta_duplicada.png`, `05_alta_nip_corto.png` — errores claros en español.
- `10_caja_inicial.png`, `11_caja_alumno.png`, `12_caja_confirmacion.png`, `13_caja_cobro_ok.png` — caja con Alejandro precargado, confirmación y recibo.
- `20_corte.png`, `21_corte_movil.png` — corte del día con “Método” vacío y panel derecho con reloj congelado.
- `30_constancia_modal.png`, `40_bandeja_control.png`, `42_bandeja_rectoria.png`, `43_rectoria_firmada.png`, `50_constancia_firmada_control.png` — flujo completo de constancia.
- `60_credencial_control.png`, `61_credencial_entregada.png` — vigencia 2027-12-31 → 2027-08-31.
- `70_chat_control_isc.png` — respuesta correcta con rutas de API y “Fuente”.
- `200_chat_typo.png` — typo “kien”: respuesta equivocada, Markdown crudo y Banxico.
- `80_corte_tras_cobro_externo.png`, `180_finanzas_tras_pago_externo.png`, `210_caja_stale.png` — pantallas viejas con chip en verde.
- `100_movil_inicio_control.png`, `101_movil_mas_control.png`, `102_movil_alta.png`, `110_movil_mas_finanzas.png`, `111_movil_caja.png`, `112_movil_corte.png`, `170_movil_bandeja.png`, `171_movil_chat.png` — vista celular.
- `160_login.png`, `161_login_error.png` — login y error.

### Mediciones
- **Botones/áreas táctiles (personal):** 44 px de alto en acciones y campos; etiquetas de 16 px. Barra superior **12.8 px**; acciones de tarjeta 15.36 px; meta de bandeja 15.2 px; **burbuja de chat 12.96 px**; selector “Expediente en foco” 33 px.
- **Login:** inputs 36 px / 14.4 px; botón “Entrar al Portal” 35 px / 13.76 px; etiquetas 12 px.
- **Móvil (390×844):** bandeja 6,547 px de alto; alta 6,247 px; caja y corte 4,802 px; botón de cobro a 1,039 px del inicio; tabla del corte desborda 26 px (356 vs 330).
- **Corte:** a las 15:09 la pantalla mostraba **$6,800 / 2 ops** y el API **$10,200 / 3 ops** en el mismo minuto; 15 s después seguía en $6,800.
- **CSV “de hoy”:** 41 filas, 15 de 2025 y 26 de 2026.
- **Caja:** pago externo a las 15:20; a las 15:20:14 seguía “Adeudo neto: $3,400 MXN · 1 cargo(s) pendiente(s)”.
- **Finanzas:** pago externo → tarjeta actualizada a los ~16 s.
- **Bandeja:** nueva solicitud → contador 2→3 a los 10 s (sin aviso).
- **Constancia en foco:** firma externa de Rectoría → “Lista para descarga” a los 6 s (sin aviso).
- **Monitor derecho:** “Última actualización 15:16:23” sin cambios 12 s después.
- **PDF de constancia:** 44,306 bytes, incluye “Firmado electrónicamente por Rectoría · Dra. Laura Méndez Ríos, Rectora · 2026-12-01 15:09:10” y todavía “Emisión Digital Inmediata”.
- **Recibo de caja:** 45,251 bytes, “COMPROBANTE DE PAGO EN VENTANILLA”, folio `CAJA-UNI-…`; no imprime la forma de pago.

### Límites
- No se modificó ningún archivo del proyecto; solo se creó este reporte.
- No se reinició el servidor ni se tocó el puerto 8010. La BD es compartida: durante la auditoría aparecieron registros de otros auditores (`UXA2R2-*`, `UXA1R2-*`, `UXS1R2-*`) que no se modificaron.
- La “entrega de constancia” se verificó por ausencia de UI y de endpoint (`grep`: sin `entregar_constancia` ni `acuse` en `app.js`, `app.py`, `database.py`).
- La titulación no se ejecutó para no generar un acta irreversible; se verificó por código que la UI sigue llamando a `/api/titulacion/ejecutar` y no a `/api/titulacion/solicitar`.
- El alta, el cobro, la constancia, la credencial y los pagos SPEI se probaron sobre matrículas propias `UXS2R2-*`.
