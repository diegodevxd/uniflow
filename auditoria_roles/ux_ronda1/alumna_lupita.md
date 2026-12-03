# Auditoría UX — “Lupita” · alumna de 3.er cuatrimestre (vista celular 390×844)

**Persona:** Lupita, 20 años, 3.er cuatrimestre. Usa el celular con prisa entre clases, no lee instrucciones largas, toca lo primero que ve, se frustra si algo no responde y escribe con faltas (“cuanto debo”, “kiero mi constancia”, “ya mande mis horas?”).

**Entorno auditado:** `http://localhost:8000` (BD temporal compartida con los otros auditores), Chromium headless vía CDP con viewport **390×844**, sesión real, clics reales y lectura de `document.body.innerText`. También usé la API para simular a la “otra persona” (Finanzas, Control Escolar, Rectoría) sin tocar sus pantallas.

**Corte del build (importante):** la interfaz estaba siendo editada mientras auditaba. Este reporte describe el estado observado entre **14:05 y 14:25 del 1-dic-2026**, con `static/app.js` de **14:19** (`?v=10`) y el proceso backend arrancado a las **14:02** (sin recarga). Es un **build mixto**: frontend nuevo + backend anterior. Lo señalo donde cambia el veredicto.

**Cuentas usadas (solo lectura):** Carlos `UNI-2024-003/9012`, Alejandro `UNI-2023-001/1234`. **Para escribir** creé `UXA1-001` … `UXA1-005` (NIP `4321`) con la cuenta `control`, como indica el rol. No modifiqué archivos del proyecto. Capturas en `/tmp/lupita/out/`.

---

## 1. Resumen

**¿Lupita lograría sus tareas sin ayuda? No del todo.** Paga y pide constancia/beca, pero se pierde al ver el horario de “mañana”, al entender si sus horas ya fueron aprobadas y al creer que su constancia ya está firmada.

**Calificación de usabilidad: 6 / 10** (en el entorno servido hoy). El diseño nuevo que ya está en el código —“Mis Trámites”, evidencia dentro del modal de horas, explicación al personal— apunta a **8/10** cuando se despliegue el backend y se corrijan los dos bloqueos de la sección 3.

> **Para el coordinador:** otras auditorías de esta misma ronda vieron el `app.js` de 13:12 y calificaron 4.5–5/10. Mi nota es sobre el `app.js` de **14:19**, que ya corrigió la evidencia “opcional”, el botón de constancia muerto y la explicación al personal. La diferencia es de build, no de criterio: si se reinicia el servidor con el backend nuevo, la nota real debería subir; si se publica el frontend sin backend, el bloqueo #1 (firma falsa) empeora.

**Lo que sí funciona bien (conservar):**
- El monto y el botón de pago son imposibles de no ver: “1 PAGO PENDIENTE”, “$3,100 MXN (neto)”, botón grande y confirmación explícita. Pagué en 4 toques y la pantalla pasó sola a “AL CORRIENTE / NO TIENES ADEUDOS”.
- La nueva pantalla **“Mis Trámites”** (dentro de ⋯ Más) es la mejor idea del rediseño: línea de tiempo “1. Solicitada → 2. Control Escolar → 3. Firma Rectoría → 4. Lista PDF” y textos “Qué sigue / tiempo estimado”.
- La tarjeta de Servicio Social ahora separa los números que antes se confundían: “0 h Validadas (de 480) / 40 h Por validar / 440 h Faltan para meta” e historial “Reportes recientes de horas”.
- El modal de reportar horas ya permite adjuntar la foto ahí mismo y dice “Evidencia obligatoria”.
- Los avisos post-acción (banner verde/rojo + toast) son visibles y en español claro.

**Lo que la bloquea o la engaña:**
1. **La constancia dice que ya la firmó Rectoría cuando nadie la revisó** (build mixto y datos legacy). Es una mentira visible en pantalla.
2. **Nada se actualiza solo en el entorno servido**: el chip dice “Actualizado hace 15 s”, pero una beca aprobada o 40 h validadas por otra persona no aparecen hasta F5.
3. **El chat no entiende “mañana”** y devuelve el horario del lunes; tampoco responde “¿ya me las aprobaron?” con un sí/no.

---

## 2. Tareas probadas

| Tarea | Pasos que hizo Lupita | ¿Lo logró? | Dónde se confundió | Qué vio en pantalla (texto exacto) |
|---|---|---|---|---|
| **Ver cuánto debe y pagar** | Entra con `UNI-2024-003/9012` → toca **Pagos** → toca el botón grande azul → toca **Confirmar Pago** | **Sí** | “SPEI”, “CLABE”, “CEP”, “neto” y el badge “Neto” no significan nada para ella; el campo de monto es editable (si lo cambia, error). | “1 PAGO PENDIENTE” · “$3,100 MXN (neto) **Neto**” · “⚡ Abrir Pasarela de Pago SPEI (4° Cuatri) · $3,100” · “Confirmar Pago $3,100 MXN” · después: “AL CORRIENTE / NO TIENES ADEUDOS”. Con monto parcial: “El monto enviado (1000.0) no coincide exactamente con el adeudo neto de $1,700.00 MXN…”. |
| **Ver horario de mañana** | Entra → **Inicio** → ve el día de hoy (Ma) → toca **“Mi”** | **Con dudas** | No hay “Hoy” ni “Mañana” ni fechas: solo “Lu Ma Mi Ju Vi”. Si el día de hoy no tiene clases, la app salta en silencio a otro día (a UXA1-004 le mostró **Lu** un martes). Para “mañana” tiene que deducir qué día es hoy. | “Lu Ma Mi Ju Vi” · “🕒 18:00 - 18:50 · Bloque 3” · encabezado “PLANTEL INDEPENDENCIA · VESPERTINO · Aula I-103 · **PERIODO-2024-C4**” mientras el menú dice “**Periodo: 2026-2**”. |
| **Reportar horas de servicio social** | **⋯ Más → Constancias…** → baja hasta “Servicio Social en Línea” → **Reportar horas (con evidencia)** → adjunta foto (o elige una) → **Enviar Reporte** | **Sí** (reportar) | La acción no está en “Mis Trámites”, donde ella ve el avance; tiene que saber que vive dos pantallas abajo. Después del envío, el modal sigue mostrando el encabezado viejo. | “0 h Validadas (de 480) / 40 h Por validar / 440 h Faltan para meta” · “Tope semanal de reporte: 40 h cada 7 días con evidencia adjunta obligatoria” · recibo: “Validadas: 0 / 480 h · Pendientes de validación: 40 h”. |
| **Saber si ya le aprobaron las horas** | Pregunta al chat: “ya mande mis horas?”; mira la tarjeta; recarga a mano | **Con dudas** | La validación de Control Escolar **no llega sola** a su pantalla (probado: 13 s después seguía “0 h validadas”); solo al recargar vio “Validado”. No hay fecha ni quién aprobó, y el chat le contesta “te faltan 440”, que suena a “no te las contaron”. | Chat: “Tienes 40 de 480 horas validadas… Te faltan 440 horas… Las horas pendientes de validación son 0.” Tarjeta tras F5: “40 h Validadas / 0 h Por validar / 440 h Faltan para meta”; historial: “40 h · … **Validado**”. |
| **Pedir constancia y saber cuándo estará lista** | **⋯ Más → Constancias…** → **Solicitar Nueva Constancia (Gratuita)** → **Enviar Solicitud de Constancia** → cae en **Mis Trámites** | **No** (por contradicción) | La app promete 4 pasos con firma de Rectoría, pero al instante muestra los 4 pasos en verde, “Emitida Digital” y “ya está firmado por Rectoría” con descarga habilitada. Nadie revisó ni firmó: el PDF dice “Emitido por: Control Escolar Digital”. | “1. Solicitada ✓ · 2. Control Escolar · 3. Firma Rectoría · 4. Lista PDF” · “**Tu documento ya está firmado por Rectoría y listo para descargar.**” · “⬇ Descargar Constancia Oficial PDF” · “Emitida Digital”. |
| **Pedir beca y saber si la aceptaron** | **Pagos** → baja a “Becas y Descuentos” → elige tipo, 50 %, motivo → **Solicitar Beca** → espera dictamen | **Con dudas** | La solicitud se envía, pero el dictamen no aparece sin recargar; no hay campana ni badge. Al aprobarse, el aviso sigue diciendo “espera el dictamen” y la cuota muestra “Beca (0 %)” con −$1,700. | “Solicitud de beca enviada a dictamen.” · tarjeta: “Ya tienes una beca en estado **Solicitada (en espera de Control Escolar)**… espera el dictamen” · tras F5: “**Aprobada** · Sol: 50% / Aprob: 50%” pero el mismo texto “espera el dictamen” · cargo: “**Beca (0%): -$1,700**”. |
| **Preguntar todo al chat** | “cuanto debo” / “kiero mi constancia” / “ya mande mis horas?” / “k m toca mañana” / “cuando estara lista mi constancia” | **Con dudas** | Acierta dinero y constancia, pero “mañana” cae en el fallback genérico; “cuándo estará lista” no responde la fecha; las respuestas largas quedan tapadas por la barra inferior. | “cuanto debo” → correcto ($3,100). “kiero mi constancia” → “ve a la pestaña **'Constancia' -> botón 'Nueva solicitud'**” (ya no existe así). “k m toca mañana” → “Soy el asistente… solo puedo ayudarte con dudas sobre tu horario…”. “cuando estara lista mi constancia” → no da fecha. |

---

## 3. Problemas de usabilidad

Severidad: **Bloquea** = no puede terminar o se le dice algo falso; **Confunde** = termina pero con duda o riesgo; **Molesta** = fricción menor.

| # | Severidad | Pantalla | Problema | Por qué confunde a Lupita | Propuesta concreta |
|---|---|---|---|---|---|
| 1 | **Bloquea** | Mis Trámites / Constancias | Una constancia **sin revisión ni firma** se muestra como “firmado por Rectoría”, con los 4 pasos en verde y descarga inmediata. Pasa con las 7 constancias que hoy existen en la BD (estado legacy “Emitida Digital”) y con las nuevas, porque el backend servido aún auto-emite. | Lupita necesita una constancia para una beca; si la entrega y luego le dicen que no tiene firma, pierde el trámite y la confianza. Es peor que un error: es una afirmación falsa. | Mapear `Emitida Digital` a “**Emitida sin firma de Rectoría**” (ámbar, sin descarga) o migrar esas filas a `LISTA_PARA_DESCARGA` solo si tienen `firmado_por`. Bloquear “Descargar” hasta que exista firma. Mostrar “Revisó: … · Firmó: … · Fecha: …”. |
| 2 | **Bloquea** | Todas (Pagos, Mis Trámites, Servicio Social, Avisos) | Los cambios de **otra persona** no llegan solos. El chip “Actualizado hace X s” sube (4 s, 15 s…) pero no refresca: `/api/novedades` responde **404** en el servidor actual. Beca aprobada y 40 h validadas siguieron invisibles 13 s después; solo con F5. | Ella cierra la app y vuelve entre clases: ve “Solicitada” o “0 h validadas” y concluye que le negaron o no le contaron las horas. No hay botón “Actualizar” y, instalada como PWA (`display: standalone`), no tiene botón de recargar del navegador. | Desplegar el backend con `/api/novedades` o, si falla, refrescar con `cargarResumen()` cada 15–20 s. Añadir **“↻ Actualizar ahora”** visible en Inicio y Mis Trámites. Si el polling falla, cambiar el chip a “**Sin conexión de actualización · Reintentar**” (no dejarlo contando). |
| 3 | **Confunde** | Pagos / Becas | Beca aprobada al 50 %, pero: (a) el aviso sigue diciendo “espera el dictamen”; (b) el cargo dice “**Beca (0%)**: -$1,700”; (c) el tipo se muestra crudo “SOCIOECONOMICA”. | Tres datos se contradicen. Lupita no sabe si le aprobaron 0 %, 50 % o nada, y no puede explicárselo a su mamá. | Si está aprobada: “**Beca aprobada: 50 % · −$1,700 · aplicada al 3.er cuatrimestre**” y quitar “espera el dictamen”. Si falta el porcentaje pero hay monto: “Beca aplicada: −$1,700” (sin “0 %”). Traducir “SOCIOECONOMICA” → “Beca socioeconómica”. |
| 4 | **Confunde** | Inicio (Horario) y Chat | No hay “Hoy/Mañana” ni fechas; el día por defecto puede ser otro (si hoy no hay clases, salta al primer día con clases sin avisar). En el chat, “mañana” devuelve el **lunes** (día equivocado). | “Ma” puede ser martes o “mañana”; si hoy es martes y no tiene clases, ve lunes y cree que es hoy. Pregunta “k m toca mañana” y recibe materias del lunes: planea mal el día. | Tabs: “**Hoy · mar 1 dic**”, “**Mañana · mié 2 dic**”, luego “Jue 3”, “Vie 4”. Si hoy no hay clases: “**Hoy no tienes clases** · ver mañana →”. En el chat, resolver “mañana” como fecha +1 y responder solo ese día. |
| 5 | **Confunde** | Chat | Las respuestas largas quedan **tapadas por la barra inferior** y la conversación arranca a media frase; los 5 botones de sugerencia ocupan ~500 px y empujan el cuadro de texto. Además imprime “Fuente: consultar_servicio_social_lectura → servicio_social, servicio_social_reportes…”. | Ella no ve el final de la respuesta ni el botón “Ver Servicio Social” (quedan bajo la barra). El jargon de tablas SQL la hace sentir que “esto no es para ella”. | Colapsar las sugerencias después del primer mensaje; al responder, hacer `scrollIntoView` del inicio de la burbuja y dejar 90 px de margen sobre la barra; mover “Fuente” a un acordeón “Ver detalles técnicos” (cerrado por defecto). |
| 6 | **Confunde** | Constancias → Exámenes Extraordinarios | Muestra “Materias reprobadas elegibles” con materias **CURSANDO** en 0.0; al tocar “Solicitar” el servidor responde 409. | Le dice que reprobó 3 materias y que puede comprar exámenes; cuando acepta, le rebota. Es miedo + frustración gratis. | Filtrar solo `estado === "REPROBADA"`. Para 0.0/CURSANDO mostrar “**Aún sin calificación**” y ocultar el botón. Si no hay reprobadas: “No tienes materias reprobadas”. |
| 7 | **Confunde** | Chat | Las instrucciones del chat quedaron viejas: manda a “pestaña 'Constancia' → 'Nueva solicitud'”, pero ahora es “Mis Trámites” y “Solicitar Nueva Constancia (Gratuita)”. | Lupita busca una pestaña que no existe y un botón con otro nombre. Es justo la instrucción que sigue al pie de la letra. | Generar las instrucciones desde el DOM real o unificar nombres: “Toca **⋯ Más → Mis Trámites → + Pedir Constancia**”. |
| 8 | **Confunde** | Servicio Social / Chat | El historial de horas solo dice “Validado”, sin fecha ni quién validó; el chat no contesta sí/no a “¿ya me las aprobaron?”. | Su pregunta es binaria y con fecha (“¿ya?”). “40/480, te faltan 440” suena a “todavía no”, aunque ya estén aprobadas. | En cada reporte: “**40 h aprobadas el 1 dic por Control Escolar**” (verde) o “En revisión desde el 1 dic (1–2 días hábiles)”. En el chat, primera línea: “**Sí: tus 40 h ya fueron aprobadas el 1/12.**” |
| 9 | **Confunde** | Navegación / Avisos | No hay campana ni badge de avisos para alumnos; “Notificaciones Institucionales” vive hasta abajo de la pestaña Chat. | Cuando aprueban su beca o sus horas, no se entera: no hay señal en Inicio, Pagos ni en la barra inferior. | Ícono 🔔 con badge en la cabecera o en “Más”; mover “Avisos” a su propia entrada; marcar leído al abrir. |
| 10 | **Confunde** | Mis Trámites | La tarjeta de Servicio Social dice “Te faltan 440 h. Sube tu bitácora…” pero **no tiene botón** para reportar; la acción está en otra pantalla. | Ella ve el pendiente en la pantalla de avance y busca el botón ahí; no lo hay. | Añadir “**📝 Reportar horas**” dentro de esa tarjeta (abre el mismo modal con el alumno ya cargado). |
| 11 | **Molesta** | Global | Jargon: “neto/Neto”, “SPEI”, “CLABE”, “CEP”, “evidencia_id”, “Requiere AGY”, “Expediente Financiero”, “Abonar”. | No son palabras de una alumna de 20 años; tiene que adivinar si “neto” es lo que debe pagar. | Primera línea en lenguaje llano: “**Debes $3,100**”; “Neto” y “CLABE” en “Detalles de pago”. Cambiar “Requiere AGY” por “Monto pendiente de actualizar”. |
| 12 | **Molesta** | Constancias → Bajas | “Solicitar Baja” se envía con **un toque**, con motivo prellenado “Motivos personales”, sin confirmar consecuencias. | Es la acción más destructiva y está al alcance del pulgar; Lupita toca lo primero que ve. | Modal de confirmación: “¿Solicitar baja temporal? Perderás el cuatrimestre en curso y deberás reinscribirte. Motivo obligatorio.” Botón rojo “Sí, solicitar baja” + “Cancelar”. Quitar el texto prellenado. |
| 13 | **Molesta** | Inicio / Menú | Tres periodos distintos: “Periodo: 2026-2” (menú), “PERIODO-2024-C4” (horario Carlos), “PERIODO-2025-C7” (Alejandro), “20271” (Alejandro en menú). “Inicio de Clases: 31 DE AGOSTO 2026” en diciembre. | No sabe en qué periodo está ni si su horario es el vigente. | Un solo periodo, en un solo formato (“2026-2 · sep–dic 2026”), y “Inicio de clases” solo si el periodo no ha empezado. |
| 14 | **Molesta** | Login | Error genérico “Credenciales inválidas…” y no hay “¿Olvidaste tu NIP?” ni a quién acudir. | Si olvida el NIP, se queda fuera y no sabe si es su matrícula, su NIP o el sistema. | Debajo del botón: “¿Olvidaste tu NIP? Acude a Control Escolar o ventanilla”. Diferenciar “matrícula no encontrada” de “NIP incorrecto”. |
| 15 | **Molesta** | Modal de horas | Tras enviar, el encabezado del modal sigue en “Pendientes por validar: 0 h” mientras el recibo dice “40 h”. | Duda si se guardó o no; justo la sensación que queremos evitar. | Re-renderizar el modal con `data.servicio_social` o cerrarlo y llevar a la tarjeta actualizada con banner “Tus 40 h quedaron en revisión”. |

**Ya se corrigió durante la auditoría (no volver a reportarlo):** el texto “Evidencia (opcional)” que contradecía al backend (ahora “Evidencia obligatoria” + input de archivo dentro del modal); el botón “Validar horas” que fallaba sin explicar (ahora muestra “No hay horas por validar todavía… el alumno debe subir su bitácora” y se deshabilita); el botón “+ Pedir Constancia” que no hacía nada (quedó conectado a las 14:19); y los números grandes de horas (“validadas / por validar / faltan”) en la tarjeta de Servicio Social.

---

## 4. Flujos de aprobación

Leyenda: **Hoy** = lo que hace el sistema servido en `:8000` al momento del corte. **Código nuevo** = lo que ya está escrito en `app.py`/`database.py`/`static` pero aún no está cargado en ese proceso.

| Trámite | Quién lo inicia | Quién debería aprobarlo en la vida real | Qué hace hoy el sistema | Qué falta |
|---|---|---|---|---|
| **Constancias** | Alumno | Control Escolar revisa el expediente → Dirección de Servicios Escolares valida → **firma electrónica de Rectoría** → sello/folio → disponible para descarga. | **Hoy:** auto-emite (“Emitida Digital”), genera PDF al instante con “Emitido por: Control Escolar Digital”; la UI nueva lo pinta como “firmado por Rectoría”. **Código nuevo:** `SOLICITADA → EN_REVISION → PENDIENTE_FIRMA → LISTA_PARA_DESCARGA`, rol `rectoria`, endpoints `/revisar` y `/firmar`, PDF solo si hay firma. | Desplegar el backend; migrar las 7 filas legacy “Emitida Digital”; no permitir descarga sin `firmado_por`; mostrar revisor/firmante/fecha; aviso “tu constancia está lista”; plazo real (hoy promete “1 día hábil” y a la vez “descarga inmediata”). |
| **Horas de Servicio Social** | Alumno reporta con evidencia (máx. 40 h por 7 días) | Control Escolar / Coordinación de Servicio Social valida la bitácora; **libera** al llegar a 480 h. Rectoría no interviene. | **Hoy:** reporte con evidencia obligatoria (nuevo modal con archivo inline), queda `PENDIENTE_VALIDACION`; el personal acredita y libera; genera folio/PDF. Funciona. La tarjeta muestra “por validar / validadas / faltan” e historial. | Fecha y validador en cada reporte; aviso al aprobar; botón “Reportar horas” en Mis Trámites; que “Validar” no se ofrezca si no hay pendientes (ya corregido en el código nuevo); notificación al alumno. |
| **Becas** | Alumno (pestaña Pagos) | Comité de Becas / Finanzas dictamina; según el reglamento, **Rectoría autoriza** montos altos. | **Hoy:** Finanzas/Coordinación/Admin dictamina con un clic; aplica el descuento al cargo; crea notificación. Sin comité ni firma. | Documento de dictamen con motivo/fecha/quien; estado visible sin F5; corregir “espera el dictamen” y “Beca (0%)”; badge/aviso; si el monto supera un umbral, paso de Rectoría. |
| **Bajas** | Alumno | Control Escolar resuelve; la **baja definitiva** suele requerir autorización de Rectoría/Secretaría Académica. | **Hoy:** solicitud `PENDIENTE`; Control autoriza/rechaza y cambia el estado académico. Un solo toque para solicitarla, sin confirmación (código). | Confirmación con consecuencias y motivo obligatorio; acuse/PDF firmado; aviso al alumno; distinguir temporal vs definitiva en el flujo. |
| **Credencial** | Alumno | Control Escolar valida datos y foto, imprime y entrega. Rectoría no firma. | **Hoy:** solicitud `SOLICITADA → EN_IMPRESION → LISTA_PARA_ENTREGA → ENTREGADA` por Control. No pide foto, costo ni punto de entrega. | Subir foto; costo (si aplica); “recógela en … del … al …”; aviso cuando esté lista. |
| **Extraordinarios** | Alumno (materia reprobada) | Academia/Docente programa la fecha; Finanzas cobra; Docente califica; Control Escolar cierra acta. | **Hoy:** solicitud solo para `REPROBADA`; el pago lo hace Finanzas/ventanilla (el alumno ve “Pago en ventanilla de Finanzas”); Docente califica. La UI ofrece materias `CURSANDO` por error. | Corregir elegibilidad; pago en línea o instrucciones claras; fecha/hora/aula del examen; aviso de calificación; firma del acta por Control. |
| **Reinscripción** | Alumno (debería) | Control Escolar valida adeudo/documentos y aplica; Rectoría autoriza el periodo. | **Hoy:** solo el personal tiene el botón “Aplicar reinscripción”; el alumno lee “La reinscripción la aplica Control Escolar”, sin solicitud ni estado. | Botón “Solicitar reinscripción” con requisitos (sin adeudo, documentos), estado y fecha límite; aviso de costo y grupo. |
| **Titulación** | Alumno solicita; Control valida requisitos | Control Escolar → Consejo/Academia → **firma de Rectoría** → registro/acta. | **Hoy:** solo Control/Coord/Admin ejecuta “Aprobar Titulación ($0)” y genera acta; el alumno solo ve el semáforo. El rol `rectoria` existe en el código nuevo y en el seed (`firmado_por`), pero **no** en el servidor (login 401). | Solicitud y estado para el alumno; firma de Rectoría visible; fecha de ceremonia/entrega; comprobante de registro profesional. |

**Transversal:** (a) Rectoría no existe en el backend servido (401), así que ninguna firma es verificable hoy; (b) no hay bandeja de firmas usable (404) ni rastro “quién aprobó / cuándo / con qué motivo” en la vista del alumno; (c) ningún trámite avisa al alumno cuando cambia de estado (sin polling real, sin badge).

---

## 5. Actualización en tiempo real

**Regla observada:** una acción **propia** refresca todo de inmediato (`cargarResumen` + banner/toast). Un cambio hecho por **otra persona** no llega hasta que Lupita recarga (F5) o hace otra acción exitosa.

| Pantalla | Cambio propio | Cambio de otra persona (medido) | Qué ve Lupita |
|---|---|---|---|
| Pagos / adeudo | 0 s | Indefinido (sin sondeo real en el build servido) | Sigue “1 PAGO PENDIENTE” aunque Finanzas condone o aplique beca. |
| Mis Trámites / Constancias | 0 s al enviar | Indefinido; probado 13 s y seguía “Solicitada/Emitida” | Cree que su trámite no avanzó. |
| Servicio Social | 0 s al reportar (40 h) | **13 s → seguía “0 h validadas”**; solo F5 mostró “40 h validadas / Validado” | Cree que no le contaron las horas. |
| Becas | 0 s al solicitar | **13 s → seguía “Solicitada”**; solo F5 mostró “Aprobada” | Cree que no le aceptaron la beca. |
| Avisos / Notificaciones | Solo al abrir o marcar leída | Indefinido; sin badge | No se entera del dictamen. |
| Horario / Calificaciones | Solo login/F5 | Indefinido | Puede ver un grupo/aula viejo. |
| Chip “Actualizado hace X s” | Se reinicia con cada fetch propio | **Sube 4 s, 15 s… sin refrescar**; `/api/novedades` = 404 | Cree que está al día porque el chip dice “hace 4 s”. |

**Código nuevo (no cargado):** `iniciarPollingNovedades()` consulta `/api/novedades` cada **10 s**, pausa con la pestaña oculta y, si hay novedades, refresca y muestra banner/toast. Con el backend desplegado, el retraso máximo sería ~10 s (más el tiempo en segundo plano). Hoy no funciona porque el endpoint no existe; el error se traga en silencio (`catch (_) {}`) y el chip sigue contando.

**Recomendación:** además del polling, un botón “↻ Actualizar ahora” y refrescar al cambiar de pestaña/volver del segundo plano. Para Lupita, un cambio silencioso cada 10 s es aceptable si además hay un aviso explícito (“Se actualizó: tu beca fue aprobada”).

---

## 6. Top 10 cambios priorizados para Lupita

1. **Que la constancia nunca mienta.** Migrar `Emitida Digital` y mostrar “Emitida sin firma de Rectoría” en ámbar, sin descarga, hasta que exista `firmado_por`; mostrar revisor/firmante/fecha. *(Bloquea su trámite de beca y la confianza.)*
2. **Desplegar el backend nuevo y hacer real la actualización.** `/api/novedades` + `/api/bandeja`; si falla, refrescar cada 15 s y enseñar “Sin conexión de actualización · Reintentar”; añadir “↻ Actualizar ahora” en Inicio y Mis Trámites. *(Hoy todo depende de F5.)*
3. **Arreglar la beca de punta a punta.** Quitar “espera el dictamen” cuando ya está aprobada; mostrar “Beca aprobada: 50 % · −$1,700 · 3.er cuatrimestre”; eliminar “Beca (0 %)”; traducir “SOCIOECONOMICA”; badge/aviso al dictaminar.
4. **Poner “Hoy” y “Mañana” con fecha en el horario** (“Hoy · mar 1 dic”, “Mañana · mié 2 dic”) y decir “Hoy no tienes clases” en vez de saltar a otro día. En el chat, resolver “mañana” como el día siguiente.
5. **Humanizar el chat:** primera línea con la respuesta directa (“Sí: tus 40 h ya fueron aprobadas el 1/12”), colapsar las 5 sugerencias tras el primer mensaje, llevar la respuesta a la vista (sin quedar bajo la barra) y esconder “Fuente: …tablas…” en “Ver detalles”.
6. **Campana/badge de avisos para alumnos** en la cabecera o en “Más”, y mover “Notificaciones” fuera del fondo del Chat. Que el badge se apague al leer.
7. **Servicio Social con historia y acción:** “40 h aprobadas el 1 dic por Control Escolar” en el historial, y botón “📝 Reportar horas” dentro de la tarjeta de Mis Trámites; actualizar el encabezado del modal después de enviar.
8. **Extraordinarios honestos:** listar solo `REPROBADA`; para 0.0/CURSANDO, “Aún sin calificación” y sin botón; explicar pago en ventanilla o habilitarlo en línea; mostrar fecha/hora/aula.
9. **Baja en dos pasos:** modal de confirmación con consecuencias, motivo obligatorio y sin texto prellenado; alejar “Solicitar Baja” de los botones de uso diario.
10. **Lenguaje y ayuda de entrada:** “Debes $3,100” como titular (SPEI/CLABE/CEP en “Detalles”), “¿Olvidaste tu NIP? Acude a Control Escolar”, y un solo periodo (“2026-2 · sep–dic 2026”) en menú, horario y boletas.

---

### Anexo · Evidencia y estado de las pruebas

- **Capturas (390×844):** `/tmp/lupita/out/01_login_390.png`, `02_carlos_inicio.png`, `03_carlos_pagos.png`, `05_modal_pago.png`, `07_carlos_constancias.png`, `12_uxa2_ss_error.png`, `14_uxa2_reporte_ok.png`, `20_uxa3_beca_solicitada.png`, `22_uxa3_beca_con_f5.png`, `25_uxa2_extraordinarios.png`, `28_chat_horas.png`, `35_staff_validar_error.png`, `36_chat_tras_respuesta.png`, `45_v2_const_solicitada.png`, `46_v2_const_en_firma_sin_f5.png`, `48_v2_beca_aprobada.png`, `49_v2_ss_error.png`, `51_v2_ss_con_f5.png`, `52_v2_final_tramites.png`.
- **Build:** `static/app.js` 14:19 (`?v=10`), `static/index.html` 14:15, backend PID 163424 iniciado 14:02; `/api/novedades` 404, `/api/bandeja` 404, login `rectoria` 401, `/api/constancias/{id}/revisar` 404. La UI nueva y el backend viejo conviven; por eso el reporte separa “Hoy” de “Código nuevo”.
- **Cuentas creadas:** `UXA1-001` (pago exitoso), `UXA1-002` (reporte 40 h + validación), `UXA1-003` (beca 50 % + constancia legacy), `UXA1-004` (constancia solicitada), `UXA1-005` (beca 50 % + 40 h reportadas/validadas). NIP `4321`.
- **Pruebas de lectura:** Carlos y Alejandro (login, horario, pagos, constancias, servicio social, chat). Alejandro conserva 440/480; a UXA1-004 no se le revisó ni firmó ninguna constancia.
- **No se modificó** ningún archivo del proyecto; solo se creó este reporte.
