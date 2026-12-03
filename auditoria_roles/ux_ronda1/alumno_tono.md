# Auditoría de usabilidad (UX) — Persona: Alumno que trabaja, “Toño”

**Proyecto:** UniFlow · Sistema Universitario · `http://localhost:8000`
**Rol auditado:** alumno · **Cuenta creada para la prueba:** `UXA2-TONO-01` / NIP `1234` (Antonio “Toño” Ejecutivo, 1.er cuatrimestre, Lic. en Administración, turno vespertino).
**Dispositivos:** celular 390×844 (Chromium headless) y laptop 1366×768.
**Fecha de la observación:** 1 de diciembre de 2026, 14:05–14:22 h.
**Versión ejecutada observada:** `static/app.js` del 13:12, `static/styles.css` del 13:12 e `index.html` que cambió de 526 a 582 líneas a las 14:15 **durante** la auditoría (otro agente está editando la interfaz). Al cierre del reporte (14:22) `static/app.js` ya había cambiado otra vez (14:19), por lo que los hallazgos corresponden a la versión que se estaba ejecutando en las pruebas (13:12), no necesariamente a la que se publique después.

> **Nota de vigencia (importante para quien lea este reporte):** la interfaz estaba siendo modificada en vivo. A las 14:15 aparecieron en `index.html` una vista “MIS TRÁMITES”, un chip “Actualizado hace 0 s”, la promesa de firma electrónica de Rectoría y una bandeja de pendientes. Sin embargo, al momento de la prueba: (a) `app.js` no tenía manejadores para esa vista, (b) “+ Pedir Constancia” no abría nada, (c) la lista de trámites estaba vacía (`innerHTML` de 0 caracteres) y (d) los endpoints nuevos (`/api/bandeja`, `/api/novedades`, `/api/constancias/{id}/revisar`, `/api/constancias/{id}/firmar`, `/api/titulacion/{mat}/firmar`) respondían **404** porque el servidor en ejecución no se había recargado. Por lo tanto, lo que aquí se describe es el comportamiento **realmente operable** en la ventana indicada; los puntos marcados “en construcción” deben revalidarse después de reiniciar el servidor y publicar el `app.js` nuevo.

---

## 1. Resumen

**¿Toño lograría hacer sus tareas sin ayuda?** **Parcialmente.** Puede entrar, ver su horario, sus calificaciones, su adeudo y solicitar una baja; pero **no** puede obtener una constancia válida para su trabajo (sale “emitida” al instante, sin revisión ni firma de Rectoría y sin decir quién la firma ni cuándo), **no** puede reinscribirse ni pedir su regreso después de una baja temporal, **no** puede pagar en línea un extraordinario y **no se entera de ningún cambio** si no da F5. El chat responde rápido y con datos reales, pero ignora justo las preguntas que Toño hace (“¿quién firma?”, “¿cuándo me la dan?”) y contesta con jerga interna.

**Calificación de usabilidad: 4.5 / 10.**

| Dimensión | Nota | Comentario breve |
|---|---:|---|
| Primera impresión y login | 8.0 | Claro, legible y rápido en celular; el aviso de “credenciales en el README” sobra para un alumno real. |
| Navegación y arquitectura de información | 5.5 | La barra inferior es clara, pero 7 trámites distintos viven apilados bajo “Constancias” y las notificaciones quedan debajo del chat. |
| Tareas críticas del rol | 3.0 | Constancia, reinscripción/regreso, extraordinario y avisos fallan o dependen de ventanilla. |
| Claridad de estados y mensajes | 3.0 | Estados en crudo (`BAJA_TEMPORAL`, `CURSANDO`, `TRAMITE`), etiquetas que contradicen la regla real (“evidencia opcional” vs. obligatoria). |
| Actualización en tiempo real | 1.0 | No hay polling, SSE, WebSocket ni push; solo F5. |
| Móvil (390×844) | 8.0 | Buen tamaño táctil, buena legibilidad, horario por día muy claro. |
| Laptop (1366×768) | 4.0 | Por defecto se ve una carcasa de teléfono de 420 px y el horario parte las palabras (“Matemát/icas/Financie/ras”); hay que descubrir “Vista Portal Web”. |
| Chat / asistente | 5.0 | Respuestas correctas en 0.2 s sobre horas y adeudos; no entiende la intención “firma/entrega”, muestra metadatos de desarrollador y pierde el historial al recargar. |

**Las tres cosas que más lo confunden** (resumen para el coordinador):

1. **Servicio Social:** la pantalla dice “Evidencia (opcional…)” y “1 a 160 h”, pero el servidor exige evidencia y rechaza más de 40 h. Toño reintenta, la barra sigue en 440/480 y nadie le explica que sus horas quedaron “pendientes de validación”.
2. **Constancia para el trabajo:** se emite sola con “Emitir Documento Oficial”, el PDF dice “Emisión Digital Inmediata / Emitido por: Control Escolar Digital” y **no tiene firma de Rectoría**; la UI y el chat no responden “¿quién firma?” ni “¿cuándo me la entregan?”.
3. **Nada se actualiza sin F5:** no hay campana ni contador; las notificaciones están al final de la pestaña “Chat”, debajo del botón de envío, y solo aparecen al recargar.

---

## 2. Tareas probadas

| # | Tarea | Pasos que hizo Toño | ¿Lo logró? | Dónde se confundió | Qué vio en pantalla (texto exacto) |
|---|---|---|---|---|---|
| 1 | Entrar al portal (celular) | Abrir `localhost:8000` → escribir matrícula y NIP → “Entrar al Portal”. | **Sí** | El placeholder sugiere “Ej. UNI-2023-001 o control” (usuario de personal) y el aviso manda al README. | “Inicia sesión con tu matrícula y NIP (alumno) o usuario y contraseña (personal).” / “Entorno de demostración. Las credenciales demo están documentadas únicamente en el README…” |
| 2 | Ver el horario | Entrar → pestaña “Inicio”. | **Sí** | En laptop el horario se parte en columnas de 2–3 letras; no sabe que existe “Vista Portal Web”. | “HORARIO” · “🕒 16:00 - 16:50 · Bloque 1” · “Proceso Administrativo” · “👤 Mtro. Jorge Silva”. En laptop: “Matemát / icas / Financie / ras”. |
| 3 | **Constancia para su trabajo** (¿quién firma?, ¿cuándo?) | Menú “Más” → “Constancias, Evidencias y Titulación” → “Nueva solicitud” → tipo “Constancia de Estudios Digital” → “Emitir Documento Oficial”. | **No / con dudas** | Se emite al instante sin revisión, sin firma de Rectoría, sin fecha de entrega y sin decir quién firma. El botón dice “Emitir” (no “Solicitar”). | Modal: “Solicitar Constancia Digital Universitaria” · “Costo: $0.00 MXN (con QR verificable)” · botón “Emitir Documento Oficial”. Toast: “Constancia emitida con folio y QR verificable.” Lista: “Emitida Digital”. PDF: “Emisión Digital Inmediata” · “Emitido por: Control Escolar Digital” · **sin la palabra “Rector”**. |
| 4 | Reportar horas de Servicio Social | Misma pantalla → “📝 Reportar horas” → 40 h → “Enviar Reporte (Pendiente de Validación)”. | **No al primer intento; sí con evidencia** | La etiqueta dice que la evidencia es opcional, pero el servidor la exige; el campo de evidencia está vacío porque no hay archivo subido y no hay enlace para subirlo. El máximo visible (160 h) no coincide con el real (40 h). | “Horas a reportar (1 a 160 h)” · “Evidencia (opcional, recomendada; sin archivo el reporte queda solo con texto)” · Error: “Debes adjuntar evidencia documental (evidencia_id válido en capturas) al reportar horas.” · Con 41 h: “Límite semanal: máximo 40 horas por reporte de Servicio Social.” |
| 5 | Entender por qué la barra no avanza | Reportar 40 h correctamente → cerrar modal. | **Con dudas** | El recibo dice “Servicio Social Actualizado” pero “Validadas: 0 / 480”; solo una línea pequeña aclara “Pendientes de validación: 40 h”. No hay historial de reportes ni quién/cuándo los valida. | “Servicio Social Actualizado” · “Validadas: 0 / 480 h” · “Pendientes de validación: 40 h”. Tarjeta: “Horas validadas: 0 / 480 (0%) · Pendientes de validación: 40 h”. |
| 6 | Solicitar baja temporal | Misma pantalla → “Baja temporal” → “Solicitar Baja”. | **Sí (solicitud)** | No avisa cuánto tarda, quién resuelve ni qué pierde; después de autorizada, la pantalla sigue ofreciendo “Solicitar Baja”. | Toast: “Solicitud de baja enviada a Control Escolar.” Luego: “Tienes una solicitud de baja PENDIENTE. Espera la resolución de Control Escolar; no se permiten solicitudes simultáneas.” |
| 7 | **Regresar** después de la baja temporal | Buscar un botón de “regreso/reingreso/reinscripción”. | **No** | No existe acción para el alumno; solo el texto “La reinscripción la aplica Control Escolar”. Además, estando de baja, Finanzas bloquea el pago del adeudo que le impide reinscribirse: círculo cerrado. | “Estatus académico actual: Baja temporal” · “La reinscripción la aplica Control Escolar.” · Finanzas: “Pagos bloqueados mientras el alumno está en BAJA_TEMPORAL.” · “1 PAGO PENDIENTE $3,400 MXN (neto) Neto”. |
| 8 | Reinscribirse | Buscar “Reinscribir” en el portal del alumno. | **No** | No hay botón ni solicitud; el único botón existe para Control Escolar. No se muestran requisitos, fechas ni el adeudo que lo bloquea. | “La reinscripción la aplica Control Escolar.” (único texto disponible). |
| 9 | Solicitar un extraordinario | Misma pantalla → “+ Solicitar Proceso Administrativo (0.0)”. | **No** | La lista llama “reprobadas elegibles” a materias que está cursando con 0.0; al pulsar, el servidor lo rechaza. Después no hay pago en línea. | “Materias reprobadas elegibles (derecho a examen $450.00 MXN): + Solicitar Proceso Administrativo (0.0)…” · Toast: “No se pudo completar la operación: Solo se permiten extraordinarios para materias REPROBADAS (estatus actual: CURSANDO).” |
| 10 | Pedir credencial | Misma pantalla → “Solicitar Credencial”. | **Sí (solicitud)** | No hay confirmación con toast, ni fecha, ni lugar de entrega, ni credencial digital; solo “Espera su entrega”. Queda congelada hasta F5. | “Ya existe una credencial en trámite (Solicitada). Espera su entrega antes de solicitar otra.” · “NUEVA · CRED-UNI-2026-A4E0A3 · Vigencia: 2027-12-31 · Trámite escolar · Solicitada”. |
| 11 | **Enterarse de un cambio** (baja aprobada, horas validadas) | Dejar la app abierta 10 s mientras Control Escolar resolvía la baja y validaba 40 h. | **No** | No hay campana, contador ni refresco. Las notificaciones están al final de “Chat”, debajo del chat y del acordeón, tapadas por la barra inferior. | A los 10 s seguía viendo “Estatus académico actual: Activo”, “Pendiente” y “Horas validadas: 0/480”. Después de F5 (0.28 s) apareció “2 aviso(s) sin leer” y “Solicitud de BAJA_TEMPORAL: AUTORIZADA”. |
| 12 | Usar el chat para resolver dudas | “Chat” → preguntar por la firma, las horas, la baja y la reinscripción. | **Con dudas** | Responde en 0.2 s y acierta cifras, pero no contesta “quién firma / cuándo”, repite el mismo párrafo para baja y reinscripción, muestra “Fuente: consultar_… → tablas…” y pierde el historial al recargar. | “Para solicitar una constancia digital ($0.00 MXN, descarga inmediata con QR), ve a la pestaña 'Constancia'…” · “Fuente: consultar_constancias_lectura → constancias_solicitudes, pagos_cuatrimestres” · “confírmalos en ventanilla de Control Escolar”. |
| 13 | Abrir “Mis Trámites” (interfaz nueva, 14:15) | Menú lateral → “🗂️ Mis Trámites”. | **No (en construcción)** | La pantalla promete el flujo con Rectoría, pero la lista está vacía y “+ Pedir Constancia” no hace nada. | “MIS TRÁMITES” · “1. Envías tu solicitud → 2. Revisa Control Escolar (aprox. 1 día hábil) → 3. Firma electrónica de Rectoría → 4. Lista para descarga en PDF.” (sin ningún trámite debajo). |

---

## 3. Problemas de usabilidad

Severidad: **Bloquea** = impide terminar la tarea; **Confunde** = la termina mal o con miedo; **Molesta** = fricción evitable.

| # | Severidad | Pantalla | Problema | Por qué confunde a Toño | Propuesta concreta |
|---|---|---|---|---|---|
| P1 | **Bloquea** | Constancias → Servicio Social | La evidencia se anuncia “opcional” pero el backend la exige (`evidencia_id` obligatorio). | Toño llena 40 h, pulsa “Enviar Reporte” y recibe un error técnico; no hay un botón “subir evidencia” dentro del modal ni un enlace al formulario de arriba. Cree que el sistema “no guarda”. | Cambiar la etiqueta a **“Evidencia obligatoria (foto o PDF del reporte firmado)”**; añadir dentro del modal un botón **“📎 Subir evidencia ahora”** que abra el selector y, al terminar, vuelva al modal con la evidencia ya seleccionada. Si no hay evidencia, deshabilitar “Enviar” con el texto “Falta adjuntar evidencia”. |
| P2 | **Bloquea** | Constancias → Servicio Social | El máximo del formulario es 160 h; el servidor acepta 40 h por reporte y 40 h por semana. | Un adulto que trabaja reporta su mes (80–160 h); el sistema lo rechaza con “Límite semanal: máximo 40 horas…”. La barra no se mueve y parece que se perdió el registro. | Poner **“Horas de esta semana (máx. 40)”**, mostrar “Ya reportaste X h en los últimos 7 días; te quedan Y h” y, si intenta más, corregir el valor en el propio campo con un mensaje explicativo, no un error seco. |
| P3 | **Bloquea** | Constancia | Se emite “oficial” al instante, sin revisión ni firma de Rectoría. El PDF no tiene firmante ni cargo. | Para un empleador, una constancia sin firma de Rectoría ni sello de la dirección no es válida. Toño no sabe si sirve para su trabajo y no hay opción de “constancia certificada”. | Separar dos productos: **“Descarga inmediata (informativa, sin firma)”** y **“Constancia certificada para trámite laboral”** con flujo: Solicitud → Revisión de Control Escolar (1 día hábil) → **Firma electrónica de Rectoría** → PDF con nombre, cargo y sello. Mostrar en la lista el estado y el firmante: “Firmada por Mtra. … , Rectoría, 02/12/2026 10:14”. |
| P4 | **Bloquea** | Constancia / Chat | Ni la UI ni el chat responden “¿quién firma?” ni “¿cuándo me la entregan?”. | Es la primera pregunta de Toño; el chat contesta con el catálogo y “descarga inmediata”, como si no lo hubiera escuchado. | En la ficha de la constancia mostrar **“Firma: Rectoría”**, **“Estado: En revisión / En firma / Lista”** y **“Lista para descargar: 02/12/2026, 10:14”**. En el chat, una respuesta específica: “La firma Rectoría; el tiempo estimado es 1 día hábil; te avisaremos aquí y por campana”. |
| P5 | **Bloquea** | Bajas y Reinscripción | No existe “solicitar regreso/reinscripción” para el alumno; solo “La reinscripción la aplica Control Escolar”. | Toño entra de noche justo para no ir a ventanilla; el sistema lo obliga a ir. No ve requisitos, fechas ni un botón de solicitud. | Añadir **“Solicitar reinscripción / regreso”** con checklist: adeudo, documentos, materias, fecha límite; estado “Solicitud enviada → En revisión → Aprobada”; y un botón “Pagar adeudo para completar” cuando aplique. |
| P6 | **Bloquea** | Finanzas + Bajas | Estando en `BAJA_TEMPORAL`, Finanzas bloquea el pago (“Pagos bloqueados…”), pero la reinscripción exige no tener adeudo. | Es un callejón sin salida: para volver debe pagar; para pagar debe volver. Nadie le explica la salida. | Permitir el pago de adeudos estando de baja temporal **o** mostrar un aviso único: “Para regresar: 1) paga $3,400, 2) solicita reinscripción; si no puedes pagar en línea, agenda una cita”. Enlazar el pago desde el estado de baja. |
| P7 | **Confunde** | Extraordinarios | La lista marca como “reprobadas elegibles” materias `CURSANDO` con 0.0. | Un alumno de primer cuatrimestre cree que ya reprobó tres materias y que debe $1,350. Es alarmante y falso. | Filtrar solo `estado === 'REPROBADA'` (o calificación < 6 **con acta cerrada**). Si no hay reprobadas, mostrar **“No tienes materias reprobadas. Aquí aparecerán si el acta se cierra con calificación menor a 6.”** |
| P8 | **Confunde** | Extraordinarios | Tras solicitar, el alumno solo ve “Pago en ventanilla de Finanzas”; no puede pagar en línea como la colegiatura. | Rompe la promesa del portal (“resolver sin ventanilla”) y no hay instrucciones de horario/ubicación. | Habilitar **“Pagar $450 con SPEI”** en el mismo flujo, o mostrar “Paga en Finanzas, ventanilla 3, 9:00–18:00; tu examen se programa al confirmar el pago”. |
| P9 | **Confunde** | Bajas | Se puede enviar otra baja estando ya en baja temporal; el sistema la acepta y luego dice “no se permiten solicitudes simultáneas”. | Toño no sabe si su segunda solicitud canceló la primera o si ahora debe dos trámites. | Ocultar el formulario cuando `estado_academico === 'BAJA_TEMPORAL'` y mostrar **“Ya estás de baja temporal. ¿Quieres solicitar tu regreso?”** con el botón correspondiente. Si ya hay una pendiente, deshabilitar el envío en el cliente y en el servidor. |
| P10 | **Confunde** | Notificaciones / toda la app | No hay campana ni contador; las notificaciones viven al final de “Chat”, debajo del chat, del acordeón y de la barra inferior. | Toño no sabe que tiene avisos; al abrir “Chat” ve los botones de preguntas y el campo de texto, no los avisos. | Campana con badge en la barra inferior (o pestaña “Avisos” propia), contador grande, y **mover los avisos arriba del chat**. Deep link: “Ver mi baja”. |
| P11 | **Confunde** | Notificaciones | Nada se actualiza solo; el chip nuevo “Actualizado hace 0 s” es estático. | Toño cree que está viendo datos al día, pero pueden tener horas o días de antigüedad. Es peor que no mostrar nada. | Implementar refresco cada 20–30 s y al volver a la pestaña (`visibilitychange`/`focus`), actualizar el chip de verdad (“Actualizado hace 12 s”) y añadir botón **“↻ Actualizar”**. Si el chip es estático, retirarlo hasta que funcione. |
| P12 | **Confunde** | Mensajes de error | Errores con estados en crudo y sin siguiente paso: “BAJA_TEMPORAL”, “CURSANDO”, “REPROBADAS”. | Toño no sabe qué significa `BAJA_TEMPORAL` ni qué hacer después del error. | Mapa de errores a lenguaje humano + acción: “Estás de baja temporal. Para pedir tu constancia primero solicita tu regreso” [Solicitar regreso]. Nunca mostrar el enum; usar “Baja temporal”, “Materia en curso”. |
| P13 | **Confunde** | Chat | Respuestas con metadatos de desarrollador (“Fuente: consultar_bajas_lectura → alumnos, bajas_solicitudes…”), párrafos largos y CTA equivocado (“Ver Mis Calificaciones” al preguntar por baja). | Parece una consola, no un asistente; el botón lo lleva a otra cosa. | Ocultar “Fuente:” al alumno (o poner “Consulté tu expediente”), respuestas de 2–3 líneas con un botón correcto (“Solicitar regreso”, “Ver mi baja”). |
| P14 | **Confunde** | Chat | El historial se pierde al recargar; solo queda el saludo. | Si Toño cambia de pestaña o el móvil recarga, pierde el hilo y la respuesta que estaba leyendo. | Persistir los últimos 20 mensajes en `sessionStorage`/BD y restaurarlos; indicar “Continuar conversación”. |
| P15 | **Molesta** | Laptop 1366×768 | Por defecto se muestra una carcasa de 420 px centrada; el horario parte palabras; hay que descubrir “Vista Portal Web”. | En una laptop vieja, Toño ve una “app de teléfono” con texto cortado y cree que el portal está roto. | A partir de 1024 px abrir en modo web por defecto (o recordar la última preferencia); en modo móvil, usar `word-break: normal` y tarjetas por día también en laptop. |
| P16 | **Molesta** | Constancias | Siete trámites no relacionados (constancia, evidencias, SS, titulación, expediente, credencial, extraordinarios, bajas) apilados en una sola página de ~2,070 px. | Toño tiene que recorrer media página para encontrar “Bajas” o “Credencial”; el título “CONSTANCIAS” no describe el contenido. | Separar en “Mis Trámites” (tarjetas con estado) y “Servicios” (SS, credencial, extraordinarios, bajas), o usar acordeones con anclas. |
| P17 | **Molesta** | Toda la UI del alumno | Jerga técnica: “SQLite”, “Banxico mod-10”, “clave de rastreo CEP”, “README”, “panel técnico de IA”, selector de modelo. | No aporta nada a su tarea y le hace sentir que entró a una demo, no a su universidad. | Modo alumno sin jerga: “Pago en línea seguro”, “Verificación bancaria”, “Tu constancia está lista”. Mover el panel técnico solo a admin. |
| P18 | **Molesta** | Credencial | “Espera su entrega” sin fecha, lugar ni versión digital. | No sabe si tardará un día o un mes, ni dónde recogerla. | “Lista para recoger en Control Escolar, ventanilla 2, a partir del 05/12/2026” + credencial digital temporal con QR. |
| P19 | **Molesta** | Login | El placeholder “Ej. UNI-2023-001 o control” expone el usuario de personal y el aviso manda al README. | Un alumno no sabe qué es “control”; el README no existe para él. | Placeholder “Tu matrícula (ej. 20261234)”; ayuda “¿Olvidaste tu NIP?”; el aviso de demo solo en entorno de pruebas. |
| P20 | **Molesta** | Finanzas | “$3,400 MXN (neto) Neto” y “Estado: Baja temporal” en crudo. | Lectura confusa y aspecto de dato duplicado. | “$3,400 MXN neto” y “Baja temporal” (sin el enum). |

---

## 4. Flujos de aprobación (situación real vs. sistema)

| Trámite | Quién lo inicia | Quién debería aprobarlo / firmarlo en la vida real | Qué hace hoy el sistema | Qué falta |
|---|---|---|---|---|
| **Constancias** | Alumno | Control Escolar revisa el expediente → **Rectoría firma** (o Dirección de Servicios Escolares con sello de Rectoría) → entrega/descarga | El alumno pulsa “Emitir Documento Oficial” y se inserta la constancia + PDF al instante, con folio, QR y “SELLO DIGITAL UNIVERSITARIO · Emitido por: Control Escolar Digital”. No hay revisión, ni firma, ni estado intermedio. | Estados “Solicitada → En revisión → Aprobada para firma → Firmada → Disponible”; cola de Rectoría; nombre/cargo/fecha del firmante en el PDF; SLA (“1 día hábil”); opción “constancia certificada para mi trabajo” y versión sin datos financieros. |
| **Horas de Servicio Social** | Alumno reporta horas + evidencia | Coordinación de Servicio Social valida; Dirección/Control Escolar libera al completar 480 h; la carta la firma la coordinación y la dependencia | El reporte queda `PENDIENTE_VALIDACION`; solo `control_escolar`, `coordinacion` o `admin` pueden “Validar horas” y “Liberar (480 h)”. La UI dice que la evidencia es opcional y permite 160 h, pero el backend exige evidencia y limita a 40 h/semana. | Etiqueta correcta de evidencia obligatoria; límite semanal visible; historial “Mis reportes” con estado y validador; explicar que la barra no avanza hasta la validación; notificar la validación; firma de la carta de liberación visible. |
| **Becas** | Alumno (formulario en Finanzas) | Comité de Becas / Finanzas dictamina; Dirección Académica o Rectoría autoriza porcentajes altos o excepciones | El alumno solicita tipo y porcentaje; Finanzas/Admin ve “Aprobar/Rechazar” y dictamina; se aplica al pago. No hay comité, documentación ni firma. | Checklist de documentos, reglas por tipo de beca, comité y resolución firmada para casos institucionales; notificación y vigencia. |
| **Bajas** | Alumno | Tutor/Coordinación académica opina; **Control Escolar autoriza**; la baja definitiva suele requerir Dirección | El alumno solicita; queda `PENDIENTE`; Control Escolar “Autorizar/Rechazar”. Permite una segunda solicitud estando ya de baja. No hay fechas de vigencia ni cancelación. | Una sola solicitud activa; advertencia de efectos (materias, pagos, constancias); fechas de inicio/fin; cancelación; resolución notificada; flujo de regreso. |
| **Credencial** | Alumno | Control Escolar valida expediente/fotografía, imprime y entrega | El alumno solicita; el personal mueve estados “Solicitada → En impresión → Lista → Entregada”. Sin fecha, lugar ni versión digital. | Fecha estimada, ventanilla de entrega, credencial digital temporal con QR, aviso al cambiar de estado. |
| **Extraordinarios** | Alumno (materia reprobada) | Academia/Docente autoriza el examen; Finanzas cobra; Control Escolar programa; Docente califica y firma acta | El alumno solicita; Finanzas cobra “en ventanilla” (el alumno no puede pagar en línea); Docente captura calificación. La lista incluye materias `CURSANDO` con 0.0 como “reprobadas elegibles”. | Filtrar solo reprobadas con acta cerrada; pago SPEI en línea; calendario y aula; autorización docente; acta con firma. |
| **Reinscripción** | Alumno (debería) | Control Escolar valida requisitos académicos y financieros; Dirección Académica autoriza el periodo | **Solo** Control/Coordinación/Admin pueden pulsar “Aplicar reinscripción”. Exige cero adeudo; si el alumno está en baja temporal, el pago está bloqueado. Al reingresar desde baja, las materias `CURSANDO` se cierran como `BAJA` sin avisar. | Solicitud del alumno, checklist de adeudo/documentos, fechas del periodo, advertencia de que se cierran las materias, y una salida para pagar estando de baja. |
| **Titulación** | Alumno (debería solicitar) | Control Escolar valida los 4 requisitos; Comité/Academia revisa; **Rectoría firma el acta** | Solo Control/Admin ven “Aprobar Titulación ($0)”; el sistema valida egreso, créditos, pagos y SS, y genera el acta. El alumno solo ve el semáforo; no puede solicitar ni ve firma de Rectoría. | Botón “Solicitar titulación”, estados, revisión, firma de Rectoría, fecha de ceremonia/entrega y notificaciones. |

---

## 5. Actualización en tiempo real

**Resultado:** el portal del alumno **no se actualiza solo**. No hay `setInterval`, SSE, WebSocket ni `push` en el service worker. Solo se recargan datos al iniciar sesión, al completar una acción propia (`cargarResumen()`), al recuperar conexión (`online`) y al dar F5. Cambiar de pestaña o volver a la app no refresca.

**Prueba realizada:** con la sesión de Toño abierta en “Constancias”, Control Escolar autorizó su baja y validó 40 h de Servicio Social por API. Se esperaron **10 s** sin tocar la app:

| Pantalla | Lo que debía cambiar | Lo que Toño seguía viendo a los 10 s | Tiempo en verse tras F5 |
|---|---|---|---|
| Bajas y Reinscripción | “Baja temporal · Autorizada” y estatus “Baja temporal” | “Estatus académico actual: Activo” · “Pendiente” | 0.28 s |
| Servicio Social | “Horas validadas: 40 / 480 (8%) · Pendientes: 0 h” | “Horas validadas: 0 / 480 (0%) · Pendientes de validación: 40 h” | 0.28 s |
| Notificaciones | 2 avisos sin leer, incluido “Solicitud de BAJA_TEMPORAL: AUTORIZADA” | “1 aviso(s) sin leer” y solo “Expediente creado” | 0.28 s |
| Inicio / resumen | Nuevo estado académico | Sin cambios | 0.28 s |
| Calificaciones | (si el docente captura) | Sin cambios | Solo con F5 |
| Finanzas | (si Finanzas condona, beca o paga) | Sin cambios | Solo con F5 |
| Constancias | (si se revisa/firma) | Sin cambios | Solo con F5 |
| Titulación / Expediente / Credencial / Extraordinarios | Cambios de estado del personal | Sin cambios | Solo con F5 |

**Otros hallazgos de “frescura”:**
- No hay indicador de “última actualización” real en el portal del alumno. El nuevo chip “Actualizado hace 0 s” (visible a las 14:15) es texto fijo, no se recalcula: es engañoso.
- No hay campana ni badge: el aviso nuevo no se ve en la barra inferior; la única pista es abrir “Chat” y bajar ~150 px.
- El chat no persiste: al recargar desaparecen las respuestas y solo queda el saludo. Toño pierde el hilo justo cuando el móvil recarga.
- En laptop, el botón “Vista Portal Web” sí re-renderiza, pero tampoco vuelve a pedir datos: solo cambia el ancho.

**Recomendación técnica mínima:** `setInterval(cargarResumen, 25000)` + `document.addEventListener('visibilitychange', …)` + `focus`, y un `badge` con `notificaciones.filter(n => !n.leida).length`. Para la bandeja de personal, SSE o polling de 10 s. El chip debe mostrar la hora del último fetch, no “0 s” fijo.

---

## 6. Top 10 cambios priorizados para Toño

1. **Campana + badge + refresco automático (30 s y al volver a la pestaña) + chip real de “Actualizado hace X”.** Es el cambio que más valor le da: resuelve “que me avisen cuando algo cambia” y elimina el F5. Impacto alto, esfuerzo medio.
2. **Constancia certificada con revisión y firma de Rectoría, y estados visibles.** Dos opciones: “informativa inmediata” vs. “certificada para mi trabajo”; mostrar firmante, fecha estimada y “Lista para descargar”. Sin esto, la constancia no le sirve para su empleo.
3. **Arreglar Servicio Social:** evidencia **obligatoria** con botón para subirla dentro del modal; límite **40 h/semana** (no 160); historial “Mis reportes” con estado; mensaje “Tu reporte se sumará cuando Servicios Escolares lo valide”. Explicar la barra.
4. **Reinscripción y regreso autoservicio:** solicitud con checklist (adeudo, documentos, fechas), estado y notificación; permitir pagar estando de baja o indicar exactamente cómo salir del bloqueo; advertir que las materias en curso se cierran.
5. **Corregir Extraordinarios:** listar solo materias reprobadas con acta cerrada; mensaje claro si no hay; pago SPEI en línea como la colegiatura.
6. **Errores humanos con acción:** mapear 409/400 a mensajes tipo “Estás de baja temporal → Solicitar regreso”; eliminar enums y jerga (`SQLite`, `Banxico`, `CEP`, `README`) de la vista del alumno.
7. **Notificaciones visibles y en lenguaje simple:** pestaña “Avisos” o sección arriba del chat; “Se autorizó tu baja temporal”, “Se validaron tus 40 h”, “Tu constancia está firmada”; deep links y “marcar como leída” sin recargar toda la página.
8. **Credencial con entrega clara:** fecha estimada, ventanilla, credencial digital temporal y aviso al estar lista.
9. **Laptop:** abrir en modo web ≥1024 px (o recordar la elección) y corregir el corte de palabras del horario; hoy parece una app de teléfono en 1366×768.
10. **Chat que escucha y recuerda:** responder “quién firma / cuándo”, no repetir el mismo párrafo para baja y reinscripción, ocultar “Fuente: …”, usar el CTA correcto y persistir el historial.

**Bonus (rápidos):** impedir una segunda baja estando de baja; quitar el “Neto Neto”; corregir el placeholder del login; mover el panel técnico de IA fuera del portal del alumno.

---

## Anexo A — Evidencia y reproducción

- **Capturas (celular y laptop):** `/tmp/ux_tono/01_login_movil.png` … `34_constancias_nuevo.png` (incluye `06_modal_ss.png` con la etiqueta “opcional”, `11_ss_41h_error.png`, `17_constancia_baja.png`, `20_laptop_inicio_default.png`, `24_chat_arriba_notif_abajo.png`, `33_mis_tramites.png`).
- **Scripts de sondeo:** `/tmp/ux_probe1.py` … `/tmp/ux_probe12.py` y cliente CDP `/tmp/ux_tono_cdp.py` (no se modificó ningún archivo del proyecto).
- **PDF analizado:** `/tmp/ux_tono/constancia.pdf` (texto extraído con PyMuPDF): “Emisión Digital Inmediata”, “Emitido por: Control Escolar Digital”, sin la cadena “Rector”.
- **Cuenta y datos de prueba:** `UXA2-TONO-01` (NIP `1234`). Durante la prueba se generaron: 1 constancia (`CONST-UNI-20261201-09A6BD4E`), 1 evidencia (`#20`), 1 credencial (`CRED-UNI-2026-A4E0A3`), 1 baja autorizada, 1 baja duplicada rechazada y 40 h de SS validadas. El expediente quedó en `BAJA_TEMPORAL` con adeudo de $3,400 y 40/480 h, para que otros auditores no lo confundan con datos base.
- **Estado del servidor:** el proceso en `:8000` sirve `app.py` anterior a los cambios de las 14:13; las rutas nuevas de Rectoría/bandeja devuelven 404. **Revalidar después de reiniciar** (no se reinició por instrucción expresa).

## Anexo B — Criterios de la calificación

- **4.5/10** = portal visualmente cuidado y rápido, pero la persona no completa sus tareas críticas sin ayuda ni se entera de los cambios; varias reglas del backend contradicen lo que la UI promete. Con los puntos 1–4 del Top 10 implementados, la calificación subiría a ~7.5; con 1–7, a ~8.5.
