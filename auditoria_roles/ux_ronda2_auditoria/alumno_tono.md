# Re-auditoría de usabilidad (UX ronda 2) — Persona: Alumno que trabaja, “Toño”

**Proyecto:** UniFlow · Sistema Universitario · `http://localhost:8000` (servidor de pruebas de la ronda 2, BD temporal nueva; no se usó el 8010 ni se reinició nada).
**Rol auditado:** alumno · **Cuentas creadas con la cuenta de control (prefijo de mi rol):**
- `UXA2R2-TONO-01` / NIP `1234` — Antonio “Toño” Ejecutivo, Lic. en Administración, turno vespertino. Cuenta principal (recorrió todos los flujos).
- `UXA2R2-TONO-02` / NIP `1234` — Antonio Tono Baja. Se usó para probar baja temporal y el bloqueo de pago en línea.
- `UXA2R2-TONO-03` / NIP `1234` — Antonio Tono Extra. Se usó para reproducir materias reprobadas, extraordinario y beca.

**Dispositivos:** celular 390×844 (Chromium headless vía CDP) y laptop 1366×768.
**Fecha:** 1 de diciembre de 2026, 15:04–15:34 h.
**Base de comparación:** `auditoria_roles/ux_ronda1/alumno_tono.md` (4.5/10) y los reportes de la ronda 2 (`ux_ronda2/*.md`, `API_NUEVA.md`).
**Método:** lectura de `static/index.html`, `static/app.js` y `static/styles.css`; navegación real con Chromium por CDP; extracción de `document.body.innerText`, estados de botones y capturas; reproducción de las mismas acciones por API y descarga/análisis del PDF de constancia. No se modificó ningún archivo del proyecto.

> **Nota de vigencia:** la interfaz ya no estaba en construcción durante esta prueba. Constancias, Mis Trámites, campana/avisos, polling, reingreso, bandeja de Rectoría y firma electrónica respondieron en vivo (endpoints `200`). Los tiempos de actualización se midieron con la sesión de Toño abierta y acciones hechas por Control Escolar/Rectoría por API, como lo haría otra persona desde otra ventanilla.

---

## 1. Resumen

**¿Toño lograría hacer sus tareas sin ayuda?** **Casi, pero no del todo.** Lo que antes era imposible ahora sí funciona: **pide su constancia y esta pasa por revisión de Control Escolar y firma electrónica de la Rectora** (con nombre, cargo, fecha y PDF bloqueado hasta la firma); **reporta horas de Servicio Social con evidencia** y entiende el tope de 40 h; **solicita su baja temporal y su reingreso desde el portal**; **se entera de los cambios sin F5** por la campana y el refresco automático; y el horario abre en “Hoy”. Sin embargo, **sigue obligado a ir a ventanilla** para pagar el adeudo que condiciona su reingreso y para pagar el extraordinario; **no puede reinscribirse** (solo Control Escolar puede) y **no puede solicitar titulación**. Además, el **chat se contradice con la interfaz** (dice que el reingreso “NO es autoservicio”), conserva metadatos de desarrollador y pierde el historial al recargar.

**Calificación de usabilidad: 4.5 / 10 → 7.0 / 10.**

| Dimensión | Ronda 1 | Ronda 2 | Comentario breve |
|---|---:|---:|---|
| Primera impresión y login | 8.0 | 7.5 | Rápido y legible; sigue el placeholder “Ej. UNI-2023-001 o control” y el aviso que manda al README. |
| Navegación y arquitectura de información | 5.5 | 6.5 | “Mis Trámites” ya existe con línea de tiempo, pero solo cubre constancias, SS y becas; “Constancias” sigue siendo una página de ~2,000 px con 8 servicios. |
| Tareas críticas del rol | 3.0 | 6.0 | Constancia ✅, baja/reingreso ✅ (con ventanilla), credencial ⚠️, extraordinario ❌ (sin pago en línea), reinscripción ❌, titulación ❌. |
| Claridad de estados y mensajes | 3.0 | 7.5 | Resultados persistentes con causa + siguiente paso; quedan enums en Finanzas, avisos y PDF. |
| Actualización en tiempo real | 1.0 | 8.0 | Sondeo real cada 10 s + chip con hora real y botón “Actualizar ahora” (el chip se reinicia aunque no se recarguen datos); falla en horas de SS validadas por Bandeja. |
| Móvil (390×844) | 8.0 | 8.5 | Buen tamaño táctil y jerarquía; “Chat” arrastra el contador de avisos. |
| Laptop (1366×768) | 4.0 | 5.0 | Sigue abriendo en carcasa de teléfono de 420 px y parte palabras; hay que descubrir “Vista Portal Web”. |
| Chat / asistente | 5.0 | 6.0 | Entiende “mañana”, jerga y trámites; no da nombre/fecha de firma, muestra “Fuente:”, no recuerda y se contradice con el reingreso. |

**Lo que falta para un 10 (en una frase cada punto):** pago en línea del adeudo de reingreso y del extraordinario; solicitud de reinscripción y de titulación por el alumno; que “Mis Trámites” incluya todos los trámites; aviso real cuando se validan horas de SS; chat que responda “quién firma / cuándo” con nombre y fecha, sin “Fuente:”, con historial y sin contradecir la UI; credencial con fecha, ventanilla y versión digital; laptop en modo web por defecto y sin palabras partidas; y limpieza de enums y de la jerga que queda.

**Las tres cosas que más lo confunden hoy:**

1. **El regreso depende de la ventanilla:** estando en `BAJA_TEMPORAL`, Finanzas dice “Pagos bloqueados mientras el alumno está en BAJA_TEMPORAL”, el SPEI responde “no puede autopagar; solicita apoyo en Finanzas” y el reingreso avisa “acude o liquida en Caja”. Es el mismo callejón sin salida de la ronda 1, ahora con mejor redacción. Peor: al autorizar el reingreso, **lo brincan al 2.° cuatrimestre** y sus materias del 1.° aparecen con **0.0**, aunque él solo pidió “pausa”.
2. **El extraordinario no se puede pagar en línea:** el recibo dice “Finanzas debe registrar el pago de $450 MXN” y la tarjeta “Pago en ventanilla de Finanzas”. Para un alumno que entra de noche, la tarea termina en ventanilla.
3. **El chat y los avisos no coinciden con la pantalla:** el chat afirma que “la reinscripción/reingreso NO es autoservicio” cuando el portal ya tiene **Solicitar reingreso**; sigue mostrando “Fuente: consultar_…”, pierde el historial al recargar y el contador rojo de avisos aparece pegado a la pestaña **Chat**, como si fueran mensajes.

---

## 1b. Verificación de TODOS los problemas de la ronda 1

**Conteo: 5 corregidos ✅ · 8 parciales ⚠️ · 7 siguen ❌ (20 de 20 verificados).**

| # | Problema (ronda 1) | Estado | Evidencia en la ronda 2 |
|---|---|---|---|
| **P1** | Servicio Social: evidencia “opcional” pero el backend la exige | **✅** | El modal dice “**La evidencia es obligatoria**”, “**Evidencia obligatoria (imagen de bitácora o comprobante firmado)**” y añade “**¿Aún no subes tu foto/captura? Adjúntala aquí (PNG/JPG/WEBP)**”. Probé 8 h + `bitacora.png` y el reporte se aceptó: “Listo: Se registraron 8 h pendientes de validación…”. |
| **P2** | Formulario permitía 160 h; el servidor 40 h/semana | **✅** | “**Tope: máximo 40 h por reporte y 40 h cada 7 días**”; el campo dice “Horas a reportar (máximo 40 h cada 7 días · restantes para meta: 480 h)”. Ya no aparece “160”. |
| **P3** | Constancia “oficial” al instante, sin revisión ni firma de Rectoría | **✅** | Flujo real: solicitud → “1. Solicitada ✓ / 2. Control Escolar / 3. Firma Rectoría / 4. Lista PDF”. El PDF descargado dice “**Firmado electrónicamente por Rectoría · Dra. Laura Méndez Ríos, Rectora · 2026-12-01 15:10:53**” y “Emitido por: Rectoría y Control Escolar”. La descarga antes de firmar devuelve `409`. *(Queda el encabezado “Emisión Digital Inmediata” en el PDF, incoherente con el flujo; ver N8.)* |
| **P4** | Ni la UI ni el chat respondían “¿quién firma?” y “¿cuándo?” | **⚠️** | La UI sí: “**Qué sigue: firma electrónica de Rectoría (tiempo estimado: 1 día hábil)**” y, ya firmada, “**Documento firmado por Dra. Laura Méndez Ríos, Rectora · Listo para descargar**”. El chat explica el flujo, pero **no da nombre ni fecha estimada** y añade “**pasa por ventanilla**”; la tarjeta no muestra la fecha de firma (solo el PDF). |
| **P5** | No existía “solicitar regreso/reinscripción” para el alumno | **⚠️** | **Reingreso sí:** en baja aparece “¿Quieres regresar a clases? … **Solicitar reingreso**” y el flujo funciona. **Reinscripción no:** sigue el texto “**La reinscripción la aplica Control Escolar.**” y el endpoint `/api/reinscripcion` es solo de personal. |
| **P6** | En `BAJA_TEMPORAL` Finanzas bloquea el pago y la reinscripción lo exige (círculo cerrado) | **❌** | Finanzas: “**Pagos bloqueados mientras el alumno está en BAJA_TEMPORAL.**”. SPEI: “Un alumno en BAJA_TEMPORAL no puede autopagar; solicita apoyo en Finanzas para liquidar antes del reingreso.” Reingreso: “**acude o liquida en Caja para autorizar tu regreso**”. Solo Caja (personal) cobra; Toño no tiene salida en línea. |
| **P7** | “Reprobadas elegibles” incluía materias `CURSANDO` con 0.0 | **✅** | Con 3 materias realmente reprobadas (5.0 y acta cerrada) la lista mostró exactamente esas 3: “Materias reprobadas elegibles (derecho a examen $450.00 MXN): + Solicitar Proceso Administrativo (5.0)…”. Sin reprobadas muestra “**No tienes materias reprobadas. Aquí aparecerán si el acta se cierra con calificación menor a 6.**” |
| **P8** | Extraordinario: solo “Pago en ventanilla de Finanzas”, sin pago en línea | **❌** | Tras solicitar: “**Solicitado · pendiente de pago**” / “**Pago en ventanilla de Finanzas**”. El banner dice “**Finanzas debe registrar el pago de $450 MXN para programar tu examen.**”. El endpoint de pago del extraordinario sigue siendo exclusivo de Finanzas/Coordinación/Admin. |
| **P9** | Se podía pedir otra baja estando ya en baja temporal | **✅** | En baja el formulario desaparece y dice “**Ya estás en Baja temporal. No necesitas solicitar otra baja.**”; el servidor devuelve `409` con “Ya te encuentras en baja temporal… usa la opción 'Solicitar reingreso'”. |
| **P10** | Sin campana ni contador; avisos al fondo del chat, solo con F5 | **⚠️** | Campana con badge en cabecera y barra superior; “🔔 Avisos 9”; el botón abre y **hace scroll hasta los avisos**; “Marcar todas como leídas” limpia el badge. **Pero** los avisos siguen dentro de la vista “Chat” y el contador se pinta sobre la pestaña **Chat** (`badge-notif-nav`), no sobre una pestaña “Avisos”. |
| **P11** | Nada se actualizaba solo; el chip “Actualizado hace 0 s” era estático | **⚠️** | Sondeo real cada 10 s, chip que avanza y “↻ Actualizar ahora”. Medí: constancia firmada por Rectoría → la tarjeta cambió a “Lista para descarga” en **≤8 s**; baja autorizada → “Estatus académico actual: Baja temporal” en **≤9 s**; la campana subió de 3 a 5 en el siguiente sondeo (≤10 s por aviso; la captura final ya mostraba 5); credencial → “Entregada” en **≤9 s**. **Pero** el chip se reinicia en cada sondeo aunque no se hayan vuelto a pedir los datos, y las **horas de SS validadas no refrescan** (ver N3). |
| **P12** | Errores con enums y sin siguiente paso (`BAJA_TEMPORAL`, `CURSANDO`) | **⚠️** | Mejoró mucho: panel rojo “**No se envió la solicitud** · Hay un adeudo pendiente. Liquídalo en Caja o en la pasarela de pago y vuelve a intentar.”; “**El alumno está de baja temporal. Para continuar, primero debe solicitar su reingreso desde su portal.**”. **Pero** quedan: “Pagos bloqueados mientras el alumno está en **BAJA_TEMPORAL**”, aviso “Solicitud de **BAJA_TEMPORAL**: AUTORIZADA”, “Credencial escolar: **LISTA_PARA_ENTREGA**”, “Dictamen de beca: **APROBADA**”, “Estatus: **LISTA_PARA_DESCARGA**”. |
| **P13** | Chat con metadatos de desarrollador y CTA equivocado | **❌** | Sigue “**Fuente: consultar_constancias_lectura → constancias_solicitudes, pagos_cuatrimestres**”; a “¿Qué clases tengo mañana?” responde bien pero ofrece “**📄 Ver Mis Calificaciones**”; a “¿Cómo va mi baja?” ofrece “Ver Mis Calificaciones”. |
| **P14** | El historial del chat se pierde al recargar | **❌** | Con 3 burbujas en pantalla, tras `Page.reload` quedó **1** (solo el saludo): “Hola Antonio. Consulta tu horario, calificaciones, pagos o servicio social de forma segura.” |
| **P15** | Laptop 1366×768: carcasa de 420 px por defecto y palabras partidas | **⚠️** | A 1366 px sigue abriendo la carcasa de teléfono; el horario se lee “Econom / ia / Empres / arial” y hay que pulsar “🖥️ Vista Portal Web” (no se recuerda). En modo web la tabla sí se ve bien y sin cortes. |
| **P16** | Siete trámites apilados en una sola página de ~2,070 px | **⚠️** | “Mis Trámites” ya tiene tarjetas y línea de tiempo, pero **solo constancias, SS y becas**. “Constancias, Evidencias y Titulación” sigue apilando evidencias, SS, titulación, expediente, credencial, extraordinarios y bajas (~2,000 px). |
| **P17** | Jerga técnica en el portal del alumno | **⚠️** | Ya no aparecen “SQLite” ni “Banxico” en el acordeón del alumno, pero quedan “SPEI”, “CLABE”, “Modo Demostración (Conciliación Simulada)”, “⚙️ Panel técnico de IA”, el aviso del **README** y el chat aún dice “la conciliación **Banxico** es simulada en esta demo”. |
| **P18** | Credencial sin fecha, lugar ni versión digital | **❌** | Solo “**Solicitada (en espera de Control Escolar)**”, “NUEVA · CRED-UNI-2026-3F20FE”, “Vigencia: 2027-12-31 · Trámite escolar”; al estar lista dice “**Lista para entrega**” pero también “**Espera su entrega antes de solicitar otra**”, sin fecha, ventanilla ni credencial digital. |
| **P19** | Login con placeholder de personal y aviso del README | **❌** | Placeholder: “**Ej. UNI-2023-001 o control**”; aviso: “Entorno de demostración. Las credenciales demo están documentadas únicamente en el **README** del proyecto…”. No hay “¿Olvidaste tu NIP?”. |
| **P20** | “$3,400 MXN (neto) Neto” y estados en crudo en Finanzas | **❌** | Sigue “**1 PAGO PENDIENTE $3,400 MXN (neto) Neto**” y “Pagos bloqueados mientras el alumno está en **BAJA_TEMPORAL**”. (Mejoró “Estado: Baja temporal” en la cabecera financiera.) |

---

## 2. Tareas probadas

| # | Tarea | Pasos que hizo Toño | ¿Lo logró? | Dónde se confundió | Qué vio en pantalla (texto exacto) |
|---|---|---|---|---|---|
| 1 | Entrar al portal (celular) | Abrir `localhost:8000` → matrícula + NIP → “Entrar al Portal”. | **Sí** | Placeholder de personal y aviso del README. | “Inicia sesión con tu matrícula y NIP (alumno) o usuario y contraseña (personal).” · “Ej. UNI-2023-001 o control” |
| 2 | Ver el horario de hoy | Pestaña “Inicio”. | **Sí** | Nada; abre en el día correcto. | “Hoy · mar 1 dic” activo · “**Hoy no tienes clases.**” · botón “**Ver Lunes →**” · “Inicio de Clases: 31 DE AGOSTO 2026” |
| 3 | **Pedir constancia para su trabajo** | “Más” → “Constancias…” → “Solicitar Nueva Constancia (Gratuita)” → tipo “Constancia de Estudios Digital” → “Enviar Solicitud de Constancia”. | **Sí** | Antes de firmar no hay fecha probable por trámite (solo “1 día hábil” genérico); la tarjeta firmada no muestra la fecha de firma. | Modal: “Costo: $0.00 MXN (**con firma de Rectoría y QR verificable**) · Pasos: 1. Envías solicitud → 2. Revisa Control Escolar → 3. Firma Rectoría → 4. Descargas PDF.” · Banner: “Listo: Solicitud … registrada. Primero la revisa Control Escolar y después pasa a firma electrónica de Rectoría.” · Firmada: “**Documento firmado por Dra. Laura Méndez Ríos, Rectora · Listo para descargar.**” |
| 4 | Ver quién firma y cuándo | Leer Mis Trámites y descargar el PDF. | **Sí (en la UI y el PDF)** | El chat no lo dice con nombre/fecha; el PDF conserva “Emisión Digital Inmediata”. | “Qué sigue: firma electrónica de Rectoría (tiempo estimado: 1 día hábil).” · PDF: “Firmado electrónicamente por Rectoría · Dra. Laura Méndez Ríos, Rectora · 2026-12-01 15:10:53” |
| 5 | Seguir el avance de la constancia sin F5 | Dejar Mis Trámites abierto mientras Control y Rectoría actuaban. | **Sí** | Ninguna; el cambio llegó solo. | A los ≤8 s: de “Solicitada (en espera de Control Escolar)” a “**Lista para descarga**”; campana 3→5. |
| 6 | **Reportar horas de Servicio Social** | Mis Trámites → “📝 Reportar horas” → 8 h + actividad + `bitacora.png` → “Enviar Reporte”. | **Sí** | El resumen del modal dice “Te faltan 480 h” aunque arriba ya muestra 472 h (no se recalcula ese recuadro). | “La evidencia es obligatoria.” · “Reporte enviado a revisión · Se registraron 8 h pendientes de validación (no suman a horas validadas hasta revisión de Servicios Escolares).” · Tarjeta: “Validadas: 0/480 h · Pendientes: 8 h · **En validación**” |
| 7 | **Enterarse de que validaron sus horas** | Dejar la pantalla abierta; Control valida 8 h desde la Bandeja. | **No** | La pantalla se queda en 0/480 y el chip sigue diciendo “Actualizado hace 2 s”; no hay aviso en la campana. | A los 9 s y 18 s: “**Validadas: 0/480 h · Pendientes: 8 h · En validación**”. Solo al recargar: “**Validadas: 8/480 h · Pendientes: 0 h**” y “8 h · Apoyo administrativo en la empresa · Validado”. El propio recibo prometió “**te avisaremos cuando Servicios Escolares las valide**”. |
| 8 | Pedir baja temporal | “Constancias” → “Baja temporal” → “Solicitar Baja” → motivo → “Sí, solicitar baja”. | **Sí** | El modal pide el motivo dos veces y la etiqueta dice “lo verá el solicitante” (siendo él el solicitante). | “Perderás el cuatrimestre en curso y tus materias quedarán en pausa hasta que solicites tu reingreso. ¿Deseas continuar?” · “Listo: Solicitud de baja enviada a Control Escolar. Te avisaremos en la campana cuando sea resuelta. No necesitas recargar.” |
| 9 | Ver la baja autorizada sin F5 | Esperar con la pantalla abierta. | **Sí** | Ninguna. | A los ≤9 s: “Estatus académico actual: **Baja temporal**” · “¿Quieres regresar a clases? … **Solicitar reingreso**” · “Ya estás en Baja temporal. No necesitas solicitar otra baja.” |
| 10 | **Solicitar su regreso (reingreso)** | “Solicitar reingreso” → motivo → confirmar. | **Sí, pero con dudas** | Le avisan que hay adeudo y que “acuda o liquide en Caja”; no hay botón para pagar ahí. No le dicen que avanzará de cuatrimestre. | “Listo: Solicitud de reingreso enviada a Control Escolar. Aviso: tienes un adeudo de $3,400.00 MXN; **acude o liquida en Caja** para autorizar tu regreso.” · “Tienes un adeudo de $3,400 MXN; liquidarlo agiliza tu regreso.” |
| 11 | Pagar el adeudo para que autoricen el reingreso | Ir a “Pagos” / SPEI estando de baja. | **No** | Finanzas bloquea el pago justo cuando el reingreso lo exige; solo Caja (personal) cobra. | “**Pagos bloqueados mientras el alumno está en BAJA_TEMPORAL.**” · “Un alumno en BAJA_TEMPORAL no puede autopagar; solicita apoyo en Finanzas…” |
| 12 | Reingresar (tras pagar en Caja) | Control cobra en Caja y autoriza el reingreso. | **Sí, con sorpresa** | Lo “regresan” al **2.° cuatrimestre** y sus materias del 1.° quedan en **BAJA / 0.0**; el modal había dicho “pausa”. | Aviso: “**¡Reingreso autorizado! Ya estás activo** · Tu regreso al **2° cuatrimestre** fue aprobado por control. Grupo asignado: **LAD 2A**.” · Boletas 1.°: “Proceso Administrativo **0.0**; Fundamentos de Mercadotecnia **0.0**; Matemáticas Financieras **0.0**” (en BD: `BAJA`). |
| 13 | **Reinscribirse** | Buscar “Reinscribir” en el portal. | **No** | Solo existe para Control Escolar; el alumno no tiene solicitud ni requisitos. | “Estatus académico actual: Activo” · “**La reinscripción la aplica Control Escolar.**” |
| 14 | **Solicitar un extraordinario** | Reprobó 3 materias (5.0, acta cerrada) → “+ Solicitar Proceso Administrativo”. | **Sí (solicitud), No (pago)** | El botón incluye “(5.0)” y no dice “reprobada”; después no hay forma de pagar en línea. | “Materias reprobadas elegibles (derecho a examen $450.00 MXN): + Solicitar Proceso Administrativo (5.0)” · “Solicitado · pendiente de pago” · “**Pago en ventanilla de Finanzas**” · “Finanzas debe registrar el pago de $450 MXN para programar tu examen.” |
| 15 | Pedir credencial | “Solicitar Credencial” → tipo → enviar. | **Sí (solicitud)** | Sin fecha, lugar ni credencial digital; el aviso de estado llega en enum. | “Solicitud de credencial enviada… Control Escolar revisará los datos y te avisará cuando esté lista para recoger.” · Luego: “Ya existe una credencial en trámite (Solicitada (en espera de Control Escolar)). **Espera su entrega**…” · “Vigencia: 2027-12-31” |
| 16 | **Enterarse de un cambio** (baja, constancia, credencial) | Dejar la app abierta y esperar. | **Sí (excepto SS)** | El contador rojo está en “Chat”, no en “Avisos”; los avisos viven dentro de la vista del chat. | Campana “🔔 9” → “5”; “Actualizado hace 0 s” se mueve de verdad. Al abrir la campana hace scroll a “Notificaciones Institucionales · 5 aviso(s) sin leer”. |
| 17 | Usar el chat | Preguntar por firma, entrega, mañana, jerga (“kiero”), baja, reinscripción, horas. | **Con dudas** | Contesta rápido y acierta cifras, pero muestra “Fuente:”, CTA equivocado, no recuerda y dice que el reingreso no es autoservicio. | “**Fuente: consultar_constancias_lectura → constancias_solicitudes, pagos_cuatrimestres**” · “El miércoles 02/12/2026 no tienes clases. Tu siguiente día con clases es el lunes 07/12/2026” · “la **reinscripción/reingreso NO es autoservicio**… confírmalos en **ventanilla**” · “la conciliación **Banxico** es simulada en esta demo” |
| 18 | Ver “Mis Trámites” completo | Abrir “Mis Trámites” estando de baja. | **No (incompleto)** | No aparecen baja, reingreso, credencial, extraordinario ni titulación; solo constancias, SS y becas. | “MIS TRÁMITES” · “CONSTANCIA DE ESTUDIOS DIGITAL … Lista para descarga … Servicio Social · Por asignar … Validadas: 0/480 h” (sin la baja ni el reingreso que sí tenía). |
| 19 | Usar la laptop 1366×768 | Abrir en laptop y buscar el horario. | **Con dudas** | Carcasa de 420 px por defecto, palabras partidas, hay que descubrir “Vista Portal Web”; en modo web se pierden las pestañas “Hoy/Mañana”. | “📱 Solo App Móvil” / “🖥️ Vista Portal Web” · “Econom / ia / Empres / arial” |
| 20 | Solicitar titulación | Buscar un botón de titulación. | **No** | Solo ve el semáforo; el botón es de Control/Admin. | “La validación y aprobación de titulación corresponde a Control Escolar. **Este portal solo muestra el semáforo de requisitos; no ejecuta el trámite.**” |
| 21 | Pedir beca y ver el dictamen | Formulario de beca en Finanzas → 50% → Finanzas dictamina. | **Sí** | No hay checklist de documentos ni firma/comité; el aviso llega como “Dictamen de beca: APROBADA”. | “Beca aprobada: **50% · aplicada al 1° cuatrimestre**. El descuento ya se refleja en tus pagos.” · “Beca socioeconómica · Aprobada · 50%” · Pago: “Base: $3,400 · Beca: -$1,700 · Neto: $1,700” |

---

## 3. Problemas de usabilidad (ronda 2)

Severidad: **Bloquea** = impide terminar la tarea; **Confunde** = la termina mal, con miedo o con datos falsos; **Molesta** = fricción evitable.

| # | Severidad | Pantalla | Problema | Por qué confunde a Toño | Propuesta concreta |
|---|---|---|---|---|---|
| **N1** | **Bloquea** | Reingreso / Finanzas / Caja | Estando de baja, el pago en línea está bloqueado; el reingreso exige adeudo $0 y solo Caja (personal) cobra. | Es su caso exacto: entra de noche para no ir a ventanilla y el sistema lo regresa a la ventanilla para poder volver a clases. | Permitir **SPEI estando en BAJA_TEMPORAL** (solo para adeudos de reinscripción) o un botón “**Pagar $3,400 para mi reingreso**” que abra la pasarela y, al confirmar, reintente el reingreso. Si el pago solo puede ser en Caja, mostrar “**Caja, ventanilla 3, 9:00–18:00**” y un botón “**Agendar cita**”. |
| **N2** | **Confunde** | Baja → Reingreso → Boletas | El reingreso **avanza al siguiente cuatrimestre** y cierra las materias del cuatrimestre en curso como `BAJA`; en Boletas se ven como **0.0**. | El modal dijo “tus materias quedarán en pausa”; al volver ve “2.° cuatrimestre”, “LAD 2A”, tres materias del 1.° en 0.0 y un cargo nuevo de $3,400. Cree que reprobó o que perdió el ciclo. | Decidir y **decir antes de confirmar**: “Al reingresar te reincorporas al **1.° cuatrimestre** y conservas tus materias” **o** “avanzas al 2.° y las materias del 1.° se darán de baja; deberás recursarlas”. Mostrar el efecto exacto (materias, grupo, cargo) en el modal de reingreso. En Boletas, mostrar “**Baja por reingreso**”, no “0.0”. |
| **N3** | **Confunde** | Mis Trámites / Servicio Social | Al validar horas desde la **Bandeja** (“Validar 8 h”) no se crea aviso ni se refresca la tarjeta; el chip sigue diciendo “Actualizado hace 2 s”. | Toño leyó “**te avisaremos cuando Servicios Escolares las valide**”; se queda esperando un aviso que nunca llega y ve 0/480 aunque ya son 8/480. | Crear notificación en `acreditar_horas` (“**Se validaron tus 8 h de Servicio Social. Llevas 8/480**”), incluirla en `/api/novedades` y refrescar la tarjeta. Si no se crea aviso, **no prometerlo** en el recibo. |
| **N4** | **Confunde** | Barra inferior / Avisos | El contador de avisos se muestra sobre la pestaña **Chat** (`badge-notif-nav`), y los avisos viven dentro de la vista del chat. | Cree que tiene 9 mensajes de chat sin leer; al entrar ve el asistente, no los avisos. | Pestaña propia “🔔 Avisos” (o mover el badge solo a la campana). El chat debe llevar su propio contador de mensajes no leídos o ninguno. |
| **N5** | **Confunde** | Chat | El chat dice “la **reinscripción/reingreso NO es autoservicio**… confírmalos en ventanilla”, cuando la UI ya tiene “Solicitar reingreso” y el reingreso es autoservicio. | Contradice lo que ve en pantalla; si le hace caso, no usa el botón y vuelve a la ventanilla. | Actualizar la plantilla: “Ya puedes **solicitar tu reingreso desde Mis Trámites/Constancias**; Control Escolar lo autoriza y, si tienes adeudo, te dirá el monto exacto”. Enlazar “**Solicitar reingreso**”. |
| **N6** | **Confunde** | Mis Trámites | “Mis Trámites” no incluye baja, reingreso, credencial, extraordinarios ni titulación; solo constancias, SS y becas. | Es el lugar natural para “¿en qué va lo mío?”; al estar de baja, la pantalla no muestra ni la baja ni el reingreso, que son justo sus trámites. | Unificar **todas** las solicitudes en tarjetas con estado + “Qué sigue” + tiempo estimado. La campana y el badge de “Mis Trámites” deben contar todos los trámites activos, no solo constancias. |
| **N7** | **Confunde** | Credencial | “Lista para entrega” sin fecha, ventanilla ni versión digital; además dice “Espera su entrega antes de solicitar otra”. | No sabe cuándo ni dónde recogerla; “espera su entrega” suena a que todavía no está lista. | “**Lista para recoger en Control Escolar, ventanilla 2, de 9:00 a 18:00, a partir del 05/12/2026**” + “**Credencial digital temporal**” con QR. Notificación con esas palabras (no “LISTA_PARA_ENTREGA”). |
| **N8** | **Molesta** | PDF de constancia | El PDF firmado conserva “**Emisión Digital Inmediata**” y declara “estatus financiero con 1 pago(s) pendiente(s) de colegiatura”. | Para su empleador, “inmediata” contradice la firma de Rectoría; y el adeudo es información que no pidió compartir. | Retirar “Emisión Digital Inmediata” (usar “Documento emitido previa revisión y firma electrónica”); ofrecer “**Constancia para trámite laboral (sin datos financieros)**”; mostrar “Estatus: Lista para descarga” en español. |
| **N9** | **Molesta** | Mis Trámites | La línea de tiempo pinta los 4 pasos en verde (`is-done`) pero el “✓” solo aparece en el paso 1. | Parece que los pasos 2–4 no se completaron aunque la constancia ya está firmada y descargable. | Marcar “✓” en todos los pasos `is-done` y añadir fecha/hora en cada uno (“Control Escolar 01/12 15:09 · Rectoría 01/12 15:10”). |
| **N10** | **Molesta** | Extraordinarios | Los botones dicen “+ Solicitar Proceso Administrativo (5.0)”, sin la palabra “reprobada” ni la clave. | El “(5.0)” parece la calificación con la que va a solicitar, no la ordinaria que reprobó. | “**Solicitar extraordinario · LAD-101 Proceso Administrativo (reprobada con 5.0) · $450**”, con un texto “Se programará al confirmar el pago”. |
| **N11** | **Molesta** | Baja temporal | El modal de confirmación pide otra vez el motivo y la etiqueta dice “Motivo obligatorio (lo verá el **solicitante**)”. | Toño ya escribió el motivo en el formulario; no entiende por qué se lo piden dos veces ni quién es “el solicitante” (él). | Un solo campo de motivo; etiqueta “**Motivo de la baja (lo verá Control Escolar)**”. |
| **N12** | **Molesta** | Finanzas | “1 PAGO PENDIENTE **$2,150 MXN (neto) Neto**” cuando el pago es $1,700 y hay $450 de extraordinario aparte; y “$3,400 MXN (neto) Neto”. | Cree que el pago único es $2,150 o que le cobraron dos veces; el “Neto Neto” parece un error. | “**Adeudo total: $2,150** (colegiatura $1,700 + extraordinario $450)” y por fila “**$1,700 MXN neto**”. Quitar el duplicado “Neto”. |
| **N13** | **Molesta** | Constancia firmada | La tarjeta dice quién firmó pero no **cuándo**; la fecha solo está en el PDF. | La pregunta original era “¿quién la firma y cuándo?”; para su jefe quiere ver la fecha en pantalla. | “Firmada por Dra. Laura Méndez Ríos, Rectora · **01/12/2026 15:10** · Lista para descargar”. |
| **N14** | **Molesta** | Laptop / Horario | En modo web desaparecen las pestañas “Hoy / Mañana” que sí tiene el móvil. | En laptop vuelve a tener que leer toda la semana; pierde la mejora de “hoy”. | Reutilizar las pestañas “Hoy/Mañana” en modo web y resaltar el día actual. |
| **N15** | **Molesta** | Login / jerga | Quedan “SPEI”, “CLABE”, “Modo Demostración”, “Panel técnico de IA”, “README” y el placeholder de personal. | Sigue sintiéndose una demo técnica, no su universidad. | Placeholder “Tu matrícula (ej. 20261234)”; “¿Olvidaste tu NIP?”; mover el “Panel técnico de IA” fuera del portal del alumno; explicar SPEI/CLABE con una línea (“pago entre bancos”). |

---

## 4. Flujos de aprobación (vida real vs. sistema hoy)

| Trámite | Quién lo inicia | Quién debería aprobarlo / firmarlo en la vida real | Qué hace hoy el sistema | Qué falta |
|---|---|---|---|---|
| **Constancias** | Alumno (Mis Trámites o Constancias) | Control Escolar revisa el expediente → **Rectoría firma** (Dra. Laura Méndez Ríos) → descarga/entrega | Flujo completo: `SOLICITADA` → revisión de Control (`EN_REVISION`/`PENDIENTE_FIRMA`) → firma de Rectoría (`LISTA_PARA_DESCARGA`) → PDF con nombre, cargo, fecha, folio, SHA-256 y QR; descarga bloqueada (`409`) antes de firmar. Medido: cambio visible en ≤8 s. | Fecha/hora de firma en la tarjeta; “constancia para trámite laboral” sin datos financieros; quitar “Emisión Digital Inmediata” del PDF; motivo de rechazo visible en la tarjeta; estimado por solicitud (no solo “1 día hábil” genérico). |
| **Horas de Servicio Social** | Alumno reporta horas + evidencia (máx. 40 h/reporte y 40 h/7 días) | Coordinación de Servicio Social / Control Escolar valida; al llegar a 480 h se libera y la carta la firma la coordinación y la dependencia | Reporte con evidencia obligatoria y límites correctos; Control valida desde la Bandeja (“Validar 8 h”) o con el modal “Registrar horas (Personal)”; historial de últimos 4 reportes con estado. **La validación desde Bandeja no genera aviso** y la pantalla no se refresca. | Notificación/refresco al validar (N3); mostrar **quién y cuándo** validó (la API trae `revisado_por`/`revisado_en`, la UI no los pinta); firma visible de la carta de liberación; aviso al liberar 480 h. |
| **Becas** | Alumno (formulario en Finanzas) | Comité de Becas / Finanzas dictamina; **Dirección Académica o Rectoría autoriza** porcentajes altos o excepciones | Alumno solicita tipo/%/motivo; Finanzas dictamina (`APROBADA`/`RECHAZADA`); el descuento se aplica al pago (“Base $3,400 · Beca −$1,700 · Neto $1,700”) y se notifica (en enum). | Checklist de documentos y reglas por tipo; comité y **resolución firmada** para casos institucionales; vigencia y motivo de rechazo legibles; aviso en lenguaje humano (“Tu beca del 50% fue aprobada”). |
| **Bajas** | Alumno | Tutor/Coordinación académica opina; **Control Escolar autoriza**; la definitiva suele requerir Dirección | Alumno solicita con motivo y confirmación de consecuencias; queda `PENDIENTE`; Control autoriza/rechaza; se bloquea una segunda baja (`409`); al autorizar, el alumno ve el cambio sin F5 (≤9 s) y aparece “Solicitar reingreso”. | Fechas de vigencia (inicio/fin), cancelación, opinión del tutor, explicar **qué pasa con las materias y el cargo**; corregir la etiqueta “lo verá el solicitante”. |
| **Credencial** | Alumno | Control Escolar valida expediente/foto, imprime y entrega en ventanilla | Alumno solicita tipo/motivo; Control mueve `SOLICITADA → EN_IMPRESION → LISTA_PARA_ENTREGA → ENTREGADA`; hay notificación (en enum) y la tarjeta se actualiza en ≤9 s. | Fecha estimada, ventanilla y horario; **credencial digital temporal con QR**; aviso “Ya puedes recogerla en…” en lugar de “LISTA_PARA_ENTREGA”; bloquear/ explicar solicitud en baja (hoy `409` correcto). |
| **Extraordinarios** | Alumno (materia `REPROBADA` con acta cerrada) | Academia/Docente autoriza el examen; **Finanzas cobra**; Control Escolar programa; Docente califica y firma acta | Lista solo reprobadas reales (probado con 3 materias de 5.0); el alumno solicita y queda “Solicitado · pendiente de pago”; **el pago solo lo registra Finanzas** (“Pago en ventanilla de Finanzas”); Docente captura después. | **Pago en línea ($450)** desde la misma tarjeta; calendario, aula y docente al confirmar; autorización docente visible; acta con firma; aviso “Tu examen quedó programado para…”. |
| **Reinscripción** | Alumno (debería) | Control Escolar valida requisitos académicos y financieros; Dirección Académica autoriza el periodo | **Solo** Control/Coordinación/Admin pueden aplicarla; exige adeudo $0; el alumno solo lee “La reinscripción la aplica Control Escolar.” | Solicitud del alumno con checklist (adeudo, documentos, fecha límite), estado (“Enviada → En revisión → Aprobada”), cargo generado y aviso; permitir pagar desde la solicitud. |
| **Titulación** | Alumno (debería solicitar) | Control Escolar valida los 4 requisitos; Comité/Academia revisa; **Rectoría firma el acta** | El backend tiene `POST /api/titulacion/solicitar` para alumno, pero **la UI no lo usa**: el alumno solo ve el semáforo y el texto “no ejecuta el trámite”; Control/Admin aprueban; Rectoría puede firmar el acta desde su bandeja. | Botón “**Solicitar titulación**” para el alumno (cuando cumpla), estados, revisión, firma de Rectoría visible, fecha de ceremonia/entrega y notificaciones. |

---

## 5. Actualización en tiempo real

**Resultado:** el portal **sí se actualiza solo** ahora: `setInterval` de 10 s sobre `/api/novedades`, chip “Actualizado hace X s” que avanza con respuesta real, y “↻ Actualizar ahora”. También refresca al volver a la pestaña (`visibilitychange`) y pausa cuando está en segundo plano (“En pausa (pestaña en segundo plano)”).

**Pruebas medidas (sesión de Toño abierta, acciones hechas por Control/Rectoría por API):**

| Pantalla | Qué debía cambiar | Mecanismo | Tiempo sin F5 | Resultado |
|---|---|---|---|---|
| Mis Trámites / constancia | “Solicitada” → “Lista para descarga” + firmante | Notificación “Tu constancia … está lista” → `cargarResumen()` | **≤8 s** | ✅ “Lista para descarga” y “Documento firmado por Dra. Laura Méndez Ríos, Rectora”. |
| Bajas y reinscripción | “Activo” → “Baja temporal”, aparece reingreso, se oculta el formulario de baja | Notificación de baja → `cargarResumen()` | **≤9 s** | ✅ “Estatus académico actual: Baja temporal” + “Solicitar reingreso”. |
| Campana / avisos | De 3 a 5 avisos sin leer | `/api/novedades` + `actualizarBadgesNotificaciones` | **≤10 s por aviso** (captura final: 5) | ✅ El badge subió solo; “Marcar todas como leídas” lo dejó en 0. |
| Credencial | “Lista para entrega” → “Entregada” y vuelve a ofrecer solicitud | Notificación “Credencial escolar: LISTA_PARA_ENTREGA” / cambio → `cargarResumen()` | **≤9 s** | ✅ La tarjeta cambió a “Entregada” y apareció “Solicitar Credencial”. |
| **Servicio Social (horas validadas)** | “0/480 · En validación” → “8/480 · Validado” | **No hay notificación** al validar desde la Bandeja (`acreditar_horas`) | **Nunca** (9 s y 18 s sin cambio) | ❌ Sigue en “Validadas: 0/480 h · Pendientes: 8 h · En validación”; solo cambia con F5 o “↻ Actualizar ahora”. |
| Inicio / resumen | Contadores de constancias y SS | Se re-renderiza con `cargarResumen()` cuando hay aviso | ≤10 s cuando hay aviso | ⚠️ Para SS validadas se queda viejo junto con la tarjeta. |
| Calificaciones | Nueva calificación | Notificación “Calificación capturada: …” | ≤10 s (hay aviso) | ✅ Mecanismo general; no se cronometró en pantalla. |
| Finanzas | Pago en Caja, beca, condonación | Notificación de pago/dictamen | ≤10 s (hay aviso) | ✅ “Pago recibido en Caja” y “Dictamen de beca” llegaron a la campana. |
| Titulación / Expediente | Cambios de estado | Notificaciones propias | ≤10 s (hay aviso) | ✅ Mecanismo general. |

**Hallazgos de frescura:**

- **El chip miente cuando no se volvieron a pedir los datos.** `verificarNovedadesPolling()` llama `marcarSincronizadoAhora()` en cada sondeo aunque no ejecute `cargarResumen()`. En la prueba de SS el chip decía “Actualizado hace 2 s” sobre horas viejas. Debería llamarse “**Revisado hace X s**” o solo reiniciarse cuando se recargaron datos.
- **La promesa “te avisaremos cuando Servicios Escolares las valide” no se cumple** para la validación desde Bandeja (N3). Es justo el caso “que me avisen cuando algo cambia”.
- **El contador de avisos vive en la pestaña Chat** (`badge-notif-nav`), no en la campana ni en “Avisos”; Toño puede creer que tiene mensajes de chat.
- **El chat no se actualiza ni persiste:** al recargar se pierde el hilo (3 → 1 burbuja) y no hay “continuar conversación”.
- **En segundo plano no hay aviso push:** si el móvil está bloqueado, no se entera hasta abrir la app; al volver sí se hace un sondeo y se refresca (si hay notificación).

---

## 6. Top 10 cambios priorizados para Toño

1. **Pago en línea del adeudo que condiciona el reingreso (y permitir SPEI en `BAJA_TEMPORAL`).** Botón “Pagar $3,400 para mi reingreso” dentro del estado de baja/reingreso; si solo es Caja, decir ventanilla y horario. Sin esto, la promesa “sin ventanilla” sigue rota para su tarea principal. *Impacto altísimo, esfuerzo medio.*
2. **Pago en línea del extraordinario ($450) desde la misma tarjeta**, con aula/fecha/docente al confirmar. Hoy termina en “Pago en ventanilla de Finanzas”. *Impacto alto, esfuerzo medio.*
3. **Reinscripción autoservicio con checklist** (adeudo, documentos, fecha límite) y estado “Enviada → En revisión → Aprobada”, con pago enlazado. Hoy solo Control puede aplicarla. *Impacto alto, esfuerzo medio.*
4. **Aviso + refresco real de horas de SS validadas** (crear notificación en `acreditar_horas`, incluirla en `/api/novedades`, refrescar la tarjeta) y no prometer “te avisaremos” si no se va a avisar. *Impacto alto, esfuerzo bajo.*
5. **“Mis Trámites” como lugar único:** sumar baja, reingreso, credencial, extraordinarios, becas y titulación con línea de tiempo, “Qué sigue” y fecha estimada; badge que cuente todos los trámites activos. *Impacto alto, esfuerzo medio.*
6. **Chat que escucha, no contradice y recuerda:** responder “firma **Dra. Laura Méndez Ríos, Rectora**; estimado **1 día hábil** / firmada el **01/12/2026 15:10**”; eliminar “Fuente:”; CTA correcto (horario→Ver horario, baja→Solicitar reingreso); persistir últimos 20 mensajes; actualizar el texto de reingreso (hoy dice “NO es autoservicio”). *Impacto alto, esfuerzo medio.*
7. **Separar “Chat” de “Avisos”:** pestaña “🔔 Avisos” propia (o badge solo en la campana) y contador de chat independiente. *Impacto alto, esfuerzo bajo.*
8. **Credencial con entrega clara:** “Lista para recoger en Control Escolar, ventanilla 2, 9:00–18:00, a partir del 05/12/2026”, credencial digital temporal con QR y aviso en lenguaje humano (no `LISTA_PARA_ENTREGA`). *Impacto medio-alto, esfuerzo medio.*
9. **Laptop:** abrir en modo web por defecto a ≥1024 px (o recordar la última vista), corregir el corte de palabras en la carcasa móvil y llevar “Hoy/Mañana” también al modo web. *Impacto medio, esfuerzo bajo.*
10. **Limpieza de lenguaje y consistencia:** quitar “Neto Neto”, enums en Finanzas/avisos/PDF (“LISTA_PARA_DESCARGA”, “BAJA_TEMPORAL”, “SOCIOECONOMICA”); PDF sin datos financieros y sin “Emisión Digital Inmediata”; placeholder “Tu matrícula” y “¿Olvidaste tu NIP?”; mover el “Panel técnico de IA” fuera del portal del alumno. *Impacto medio, esfuerzo bajo.*

**Bonus rápidos:** marcar “✓” en todos los pasos de la línea de tiempo con fecha/hora; un solo campo de motivo en la baja y etiqueta “lo verá Control Escolar”; botón de extraordinario “Solicitar extraordinario · LAD-101 (reprobada con 5.0) · $450”; mostrar “Baja por reingreso” en Boletas, no “0.0”; y avisar que el reingreso avanza de cuatrimestre (o corregirlo para conservar materias).

---

## Anexo A — Evidencia y reproducción

**Capturas (celular 390×844 y laptop 1366×768):** `/tmp/ux2_tono/caps/`
- `01_login_movil.png` · `02_inicio_movil.png` (Hoy + campana 1 + chip real)
- `03_constancias_movil.png` · `04_modal_constancia.png` (“con firma de Rectoría y QR verificable”) · `05_constancia_enviada.png` (banner persistente + paso 2 activo)
- `06_tramites.png` · `07_tramites_post_revision.png` · `08_tramites_firmada.png` (firmada por la Rectora)
- `09_live_update.png` (cambio en vivo; campana 3→5)
- `10_notificaciones.png` (avisos legibles; “Chat 5”)
- `11_credencial.png` · `16_finanzas_baja.png` (“Pagos bloqueados…”)
- `12_modal_baja.png` · `13_baja_solicitada.png` · `14_baja_autorizada_live.png` · `15_reingreso_solicitado.png`
- `17_tramites_reingreso.png` (sin baja/reingreso en Mis Trámites)
- `18_modal_horas.png` · `19_horas_enviadas.png` (“La evidencia es obligatoria”; 8 h enviadas)
- `20_laptop_inicio.png` (carcasa 420 px, “Econom/ia/Empres/arial”) · `21_laptop_web.png` (modo web legible)
- `22_extraordinarios.png` · `23_extra_solicitado.png` (“Pago en ventanilla de Finanzas”)
- `24_avisos_leidos.png` · `25_login.png`
- `26_beca.png` · `27_pago_modal.png` · `28_error_no_adeudo.png` (error persistente con causa y solución)
- `29_rectoria.png` (bandeja exclusiva de firma) · `30_control.png` · `31_bandeja_control.png`
- `32_ss_validado_live.png` (SS sigue en 0/480 tras la validación) · `33_chat_fuente.png` (“Fuente: …” + “Chat 5”)
- `34_constancia_en_baja_error.png` · `35_boletas.png` · `36_boletas_c1.png` (materias del 1.° en 0.0)
- `37_tramites_baja.png` · `38_credencial_live.png`

**PDF analizado:** `/tmp/ux2_tono/constancia7.pdf` (PyMuPDF). Contiene “Firmado electrónicamente por Rectoría · Dra. Laura Méndez Ríos, Rectora · 2026-12-01 15:10:53”, “Emitido por: Rectoría y Control Escolar”, “Estatus: LISTA_PARA_DESCARGA” y, en el encabezado, “Emisión Digital Inmediata”.

**Datos y acciones de prueba:**
- Constancias: `CONST-UNI-20261201-F4039098` y `CONST-UNI-20261201-EFCBBF59` (TONO-01, firmadas); dos solicitudes en TONO-03 (una pasada a `PENDIENTE_FIRMA`).
- SS: reporte de 8 h con `bitacora.png` (TONO-01); validado desde API “Bandeja” (`acreditar_horas`), **sin notificación**.
- Baja: `#2` autorizada en TONO-01; reingreso `#1` autorizado tras cobro en Caja (`CAJA-UNI-20261201-6A799D`, $3,400) → `ACTIVO`, 2.° cuatrimestre, grupo LAD 2A; materias del 1.° en `BAJA`.
- Extraordinarios: TONO-03 con 3 materias `REPROBADA` (5.0, acta cerrada); solicitud de LAD-101.
- Credencial: `CRED-UNI-2026-3F20FE` (TONO-01), llevada a `ENTREGADA`.
- Beca: TONO-03, 50 % aprobada, aplicada al 1.° cuatrimestre.
- TONO-02 quedó en `BAJA_TEMPORAL` con adeudo de $3,400 para reproducir el bloqueo de pago (no se resolvió para no alterar más el escenario).

**Scripts (fuera del proyecto):** `/tmp/ux2_tono/api.py` (cliente API), `/tmp/ux2_tono/br.py` (Chromium/CDP), `live.py`, `sslive.py`, `credlive2.py`.

**Verificaciones de reglas:** no se modificó ningún archivo del proyecto; no se tocaron matrículas de otros auditores; solo se crearon cuentas con prefijo `UXA2R2-`; no se reinició el servidor ni se usó el puerto 8010.

## Anexo B — Criterios de la calificación

- **4.5 → 7.0**: la ronda 2 resolvió lo más visible y lo más importante de la constancia (flujo, firma, PDF, bloqueo de descarga), el Servicio Social (evidencia y topes), la baja duplicada, los extraordinarios mal filtrados y el “sin F5” para casi todo. No llega a 8 porque **tres tareas nucleares siguen dependiendo de la ventanilla o no existen para el alumno** (pago de reingreso, pago de extraordinario, reinscripción/titulación), porque **el chat contradice a la UI** y porque **la laptop sigue pareciendo un teléfono**. Con los puntos 1–4 del Top 10, subiría a ~8.2; con 1–8, a ~9.0.
