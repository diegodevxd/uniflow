# Auditoría de usabilidad — Coordinación Académica

**Persona:** “Lic. Martha”, 58 años, coordinadora académica. Laptop con letra grande, no técnica, teme “romper algo”. Necesita saber qué tiene pendiente hoy, aprobar/rechazar con un clic y confirmar que se guardó. Firma documentos junto con Rectoría.

**Proyecto:** UniFlow · Sistema Universitario · `http://localhost:8000`
**Ventana de prueba:** 01/12/2026, 14:05–14:19 (hora local)
**Método:** Chromium headless por CDP en 1366×768 (laptop) y 390×844 (celular); lectura de `static/index.html`, `static/app.js`, `static/styles.css`; llamadas a la API con el rol `coordinacion` y, para simular a otro compañero, con `control`; capturas en `/tmp/martha_shots/`.
**Datos de prueba:** creé la alumna `UXS1-MARTHA01` (prefijo asignado), su evidencia, una constancia, una beca y una baja. No toqué las matrículas de otros auditores.

> **Nota de estado (importante).** Mientras hacía esta auditoría, otro agente modificó el proyecto: a las 14:13–14:19 cambiaron `app.py`, `database.py`, `static/index.html`, `static/styles.css` y `static/app.js`. Al cierre aparecieron en el código una bandeja de pendientes (`/api/bandeja`), estados `PENDIENTE_FIRMA`, botones de confirmación y sondeo cada 10 s. **El servidor de `localhost:8000` seguía ejecutando la versión anterior (iniciado 14:02, sin reiniciar)**, por lo que `/api/bandeja` y `/api/constancias/{id}/revisar` respondían 404 y la nueva bandeja se veía vacía (“Pendientes 0”). Este informe describe la experiencia realmente probada por Martha en esa ventana; al integrar y reiniciar hay que volver a verificar los puntos 1, 2 y 4 del top 10.

---

## 1. Resumen

**¿Martha lograría hacer sus tareas sin ayuda? No.** Con acompañamiento podría aprobar una beca o una baja, pero no entendería cómo registrar horas de servicio social, no podría aprobar una constancia antes de que salga y no tendría una lista de pendientes del día. El sistema está pensado como “ventanilla técnica”, no como escritorio de una coordinadora.

**Calificación de usabilidad: 3/10.**

| Dimensión | Nota | Comentario breve |
|---|---:|---|
| Encontrar lo pendiente | 1/10 | No hay bandeja de tareas; la “bandeja” es un registro de acciones ya hechas. |
| Claridad del lenguaje | 3/10 | “SPEI”, “CEP”, “conciliado”, “bitácora auditada”, “SQLite”, “WAL”. |
| Confianza al guardar | 2/10 | Varias aprobaciones son de un clic, sin confirmación ni aviso de “guardado”. |
| Accesibilidad (letra grande) | 3/10 | Monitor a 11.8–12.8 px; con zoom 125–150 % el monitor queda debajo del pliegue. |
| Actualización en tiempo real | 1/10 | Sin F5 nada cambia; al recargar se pierde el alumno en foco. |

**Lo que sí funciona:** el login por rol, la vista dividida en laptop, la densidad de datos del monitor, la actualización inmediata después de una acción propia y el recibo del pago SPEI. La base técnica es sólida; el problema es la traducción a tareas humanas.

---

## 2. Tareas probadas

| # | Tarea | Pasos que hizo Martha | ¿Lo logró? | Dónde se confundió | Qué vio en pantalla (texto exacto) |
|---|---|---|---|---|---|
| 1 | Ver su bandeja de pendientes del día | Entró como `coordinacion`, buscó “Bandeja”. Solo encontró el panel derecho. | **No** | La “bandeja” lista eventos pasados de todos los alumnos, no tareas por hacer. No hay “hoy”, vencimientos ni botón de atender. | `Bandeja de entrada en tiempo real (bitácora auditada)` · `Registra actor y rol` · `Consulta digital atendida automáticamente en plataforma.` |
| 2 | Registrar/validar horas de servicio social a Alejandro (UNI-2023-001) | Menú → `Constancias` → `✓ Validar horas (Personal)` → dejó las 40 que venían → `Validar Horas Ahora`. | **No** | No existe “Registrar horas” para personal; el botón valida, no registra. El campo venía prellenado con 40 aunque había 0 pendientes. El error solo vive dentro del modal. | `Horas validadas: 440 / 480 (92%) · Pendientes de validación: 0 h` → `No hay horas reportadas pendientes con evidencia documental para acreditar. El alumno debe reportar sus horas con evidencia primero.` → `Reintentar` |
| 3 | Aprobar una constancia antes de que llegue al alumno | `Constancias` → `Nueva solicitud` → eligió tipo → `Emitir Documento Oficial`. | **No** | No hay paso de aprobación ni de firma. Al pulsar, el documento ya se emite, se registra y se descarga. | `Constancia emitida con folio y QR verificable.` · `Descarga iniciada.` · En la lista: `Emitida Digital` · PDF: `Emitido por: Control Escolar Digital` |
| 4 | Dictaminar una beca | Enfocó a la alumna → `Finanzas` → vio la solicitud → `Aprobar`. | **Sí, con dudas** | No hubo confirmación, ni resumen de lo que cambiaría, ni aviso de “guardado”; solo cambió la fila. No puede ajustar el porcentaje ni revocar desde la pantalla. | `SOCIOECONOMICA · Sol: 20% / Aprob: 0%` · `Aprobar` / `Rechazar` → `Aprobada` · En finanzas: `Base: $3,400 · Beca: -$680 · Neto: $2,720` |
| 5 | Autorizar una baja | Enfocó a la alumna → `Constancias` → sección `Bajas y Reinscripción` → `Autorizar`. | **Sí, con dudas** | Un clic cambia el estado académico sin confirmación ni oficio firmado; no hay forma de deshacer desde la UI. | `Baja temporal · Motivos personales` · `Pendiente` → `Autorizada` · `Estatus académico actual: Baja temporal` |
| 6 | Revisar documentos del expediente | `Constancias` → `Revisión Documental del Expediente` → intentó revisar y aprobar/rechazar. | **No** | No puede ver la imagen del documento: solo el nombre. “Rechazar” abre un `prompt()` del navegador; si pulsa **Cancelar**, el documento **se rechaza igual**. Los documentos ya aprobados siguen mostrando `Aprobar` y `Rechazar`. | `Documentos del expediente: 3/5 aprobados · Faltantes o en revisión: 2` · `Sube el archivo antes de aprobar` · Al cancelar: `Documento rechazado · Revisó: coordinacion` |
| 7 | Encontrar a un alumno por nombre | Abrió el menú ☰ → `Expediente en foco (Personal)` → recorrió el `select` completo. | **Dudas** | No hay buscador. El `select` crece con todos los alumnos y las “píldoras” de arriba solo muestran los primeros 5, por nombre de pila (“Lupita”, sin distinguir Lupita 1/2/3). | `Expediente en foco (Personal):` · `UNI-2023-001 — CRUZ HERNANDEZ ALEJANDRO` · píldoras `Alejandro Valeria Sofía Carlos Lupita` |
| 8 | Entender el monitor | Leyó el panel derecho: tres tarjetas, una “bandeja” y una tabla. | **No** | No sabe qué hacer con “Pend: 0 h”, “Adeudo neto”, “Último CEP” ni “conciliados”. El verde “Acceso autorizado” parece decir que está en vivo, pero no lo está. | `Recepción Institucional en Tiempo Real` · `Validadas: 440 / 480 h (92%) · Pend: 0 h` · `Adeudo neto: $3,450 MXN` · `Último CEP: CEP-BANXICO-20260615-0016` · `Última actualización 14:05:59` |
| 9 | Saber si lo que hizo otro compañero ya se ve (sin F5) | Control Escolar validó 40 h de su alumna por API; Martha esperó 25 s mirando la tarjeta. | **No** | La tarjeta siguió en 0/480 y “Pend: 40 h”; la hora de “Última actualización” se quedó congelada. Tuvo que recargar; al recargar, el foco saltó a Alejandro. | Antes y 25 s después: `Horas validadas: 0 / 480 (0%) · Pendientes de validación: 40 h` · `Última actualización 14:09:45` |
| 10 | Dar de alta a una alumna nueva (UXS1-) | `🗄️ Base de Datos (Visor SQL)` → `➕ Registrar Nuevo Alumno (sin historial fabricado)` → llenó 7 campos → `Guardar en SQLite`. | **Sí, con dudas** | El alta no está en “Alumnos” ni en un botón “Nuevo alumno”: está dentro del visor SQL. “SQLite”, “sin historial fabricado” y “Modo WAL” la asustan. No hubo mensaje de “guardado”. | `SQLite Persistente en Disco` · `/tmp/uf_ux/uniflow.db · 344 KB · Modo WAL` · `Guardar en SQLite`; después: `Tabla 'alumnos': mostrando 10 registro(s)` (sin toast) |

### 2.1 El caso Alejandro: por qué la pantalla siguió en 440/480

Reproducción exacta (la que probablemente hizo el dueño):

1. Entra como `coordinacion` (el portal abre en el expediente de Alejandro, UNI-2023-001).
2. Va a `Constancias` → `Servicio Social en Línea`.
3. Ve `Horas validadas: 440 / 480 (92%) · Pendientes de validación: 0 h` y pulsa `✓ Validar horas (Personal)`.
4. El modal abre `Validar Horas de Servicio Social (Personal)` con el campo **ya lleno con 40** y la ayuda `Horas a validar/acreditar (deja vacío para validar pendientes)`.
5. Pulsa `Validar Horas Ahora`.

**Lo que vio:** un recuadro rojo dentro del modal con

> `No hay horas reportadas pendientes con evidencia documental para acreditar. El alumno debe reportar sus horas con evidencia primero.`

El botón cambió a `Reintentar`. Al cerrar el modal, la tarjeta seguía exactamente igual: `Horas validadas: 440 / 480 (92%) · Pendientes de validación: 0 h`. No hubo toast ni aviso fuera del modal.

**Por qué pasó, exactamente:**

- **El botón no registra: valida.** Para personal, la pantalla no ofrece “Reportar/Registrar horas”; solo “Validar horas”. La validación consume reportes que el alumno ya envió y que están en `PENDIENTE_VALIDACION` **con evidencia** (`evidencia_captura_id` obligatorio). Alejandro tiene **0 h pendientes**, así que no hay nada que validar.
- **El 40 era un valor por defecto, no un dato real.** El formulario usa `${ss.horas_pendientes_validacion || 40}`: si hay 0 pendientes, muestra 40. Para Martha, “40” parece una cantidad válida y refuerza la idea de que está registrando.
- **Registrar por API también exige evidencia.** Si se intenta `reportar_horas` sin evidencia, la respuesta es `Debes adjuntar evidencia documental (evidencia_id válido en capturas) al reportar horas.`
- **Hay topes que la UI no explica antes de enviar.** Máximo 40 h por reporte y 40 h en 7 días. Al intentar reportar 10 h después de 40 h recientes, la respuesta es `Límite semanal excedido (máximo 40 h en 7 días; ya acumulaste 40 h recientes).` Si se pasa de 480: `El total reportado excede las 480 horas requeridas.`
- **El contador solo sube cuando hay validación exitosa.** Por eso “registrar” (aunque hubiera funcionado como reporte) habría dejado `horas_acumuladas` en 440 y solo habría movido `horas_pendientes_validacion`; el número grande sigue en 440/480. La pantalla no distingue “reportado” de “validado” con suficiente jerarquía.
- **El único diagnóstico desaparece al cerrar el modal.** No queda un aviso persistente en la tarjeta ni un “no se guardó”. Para una persona que teme romper algo, la conclusión es “lo hice mal” o “el sistema no sirve”.

**Cómo debería verse:** un bloque de servicio social con dos acciones separadas — `Registrar horas a nombre del alumno` (con motivo y evidencia) y `Validar reportes pendientes` (lista por reporte, con evidencia y botones Validar/Rechazar). Si no hay pendientes, el botón de validar debe estar deshabilitado y decir `No hay horas por validar`; el campo no debe venir con 40. Después de cualquier intento, un aviso persistente: `No se guardó: el alumno no tiene horas reportadas con evidencia. Envía esta indicación al alumno` + botón `Notificar al alumno`.

---

## 3. Problemas de usabilidad

| # | Severidad | Pantalla | Problema | Por qué confunde a Martha | Propuesta concreta |
|---|---|---|---|---|---|
| 1 | **Bloquea** | Monitor / “Bandeja” | No existe una bandeja de pendientes del día. La “Bandeja de entrada en tiempo real (bitácora auditada)” es un log de acciones ya realizadas, de todos los alumnos, y se corta a 8 elementos. | Busca “qué tengo que hacer hoy” y encuentra “lo que ya se hizo”. No hay forma de saber cuántas constancias, becas, bajas o documentos esperan su firma. | Convertir el inicio de personal en `Pendientes de hoy`: contador grande, tarjetas por trámite con alumno, fecha, estado y botón `Atender`. Usar la bandeja ya existente en el backend (`/api/bandeja`) con búsqueda y filtros. Estado vacío: `No tienes pendientes para hoy`. |
| 2 | **Bloquea** | Constancias | La constancia se emite al instante, sin revisión ni firma de Rectoría. El PDF dice `Emitido por: Control Escolar Digital` y no tiene bloque de firma. El alumno no recibe aviso. | En la vida real ella firma junto con Rectoría; aquí no hay ningún paso que le permita decir “aprobado” o “rechazado”. No puede cumplir su responsabilidad. | Flujo `Solicitada → En revisión de Control Escolar → Pendiente firma de Rectoría → Lista para descarga`, con botones `Aprobar y enviar a Rectoría` y `Firmar electrónicamente` (Rectoría). Bloquear la descarga hasta la firma y mostrar el nombre de quien firma en el PDF. |
| 3 | **Bloquea** | Servicio Social | Personal solo puede “validar” un agregado; no puede registrar horas a nombre del alumno, no ve la lista de reportes y el campo viene con 40 aunque no haya pendientes. | Cree que está registrando; el error es técnico y el número no cambia. No sabe si el problema es la evidencia, el tope semanal o que el alumno no reportó. | Pantalla por alumno: reportes pendientes con horas, fecha, actividad y miniatura de evidencia; `Validar`/`Rechazar` por reporte; `Registrar horas a nombre del alumno` con motivo; validar deshabilitado si no hay pendientes; explicar “máximo 40 h por reporte y 40 h en 7 días” junto al campo. |
| 4 | **Bloquea** | Beca / Baja / Documentos / Titulación | Aprobaciones de un solo clic, sin confirmación, sin resumen de consecuencias y sin “guardado” visible. Beca y baja no se pueden revocar desde la UI. | Teme equivocarse y no hay “deshacer”. Al no haber toast, no sabe si se guardó o solo cambió la pantalla. | Diálogo de confirmación: “Vas a aprobar la beca del 20 % a X. El pago del 3.º cuatrimestre bajará de $3,400 a $2,720. ¿Confirmas?”. Después: banner `Guardado a las 14:08 · Folio …` y opción `Deshacer` durante unos minutos. |
| 5 | **Bloquea** | Revisión documental | No hay vista previa del documento; “Rechazar” usa `prompt()` del navegador y **Cancelar rechaza igual**; los documentos aprobados siguen con botones `Aprobar`/`Rechazar`; el texto del revisor dice “Control Escolar” aunque apruebe Coordinación. | No puede revisar lo que aprueba. Un clic accidental en Cancelar rechaza el documento del alumno. | Visor de imagen en el mismo panel; modal de rechazo con motivo obligatorio y botones `Cancelar` / `Rechazar`; cancelar no debe ejecutar nada; ocultar acciones cuando el estado ya es APROBADO/RECHAZADO; usar el nombre y rol reales. |
| 6 | **Bloquea** | Barra superior | `↺ Reiniciar Demo` está a un clic, junto a `Cerrar sesión`, sin confirmación; borra la base compartida. | Es exactamente el botón que una persona que teme “romper algo” puede pulsar por curiosidad. Borraría el trabajo de todos. | Moverlo a una `Zona técnica` fuera de la vista de Coordinación; exigir escribir `REINICIAR` y una segunda confirmación; o quitarlo para su rol. |
| 7 | **Bloquea** | Vista móvil / zoom | En `Solo App Móvil` el monitor tiene `display:none`; el botón `Ir al Monitor de Coordinación` no hace nada. Con zoom 125–150 % (viewport ~910 px) el monitor cae debajo del pliegue (y≈797) y el horario se encima. | En su laptop con letra grande no encuentra el monitor; el menú le promete una pantalla que no aparece. | Diseño de una columna para personal: `Pendientes` y monitor primero, horario después; eliminar el enlace muerto; probar a 150 % de zoom y en 390 px. |
| 8 | **Confunde** | Barra de sesión | La cabecera muestra `👤 Alejandro Cruz UNI-2023-001 coordinacion`: parece que Alejandro es la coordinadora o que Martha entró al expediente equivocado. Las notificaciones del alumno dicen “tu adeudo”, “tu Fotografía”. | No distingue “mi sesión” de “expediente que estoy revisando”. | `Sesión: Coordinación Académica (Martha)` y, aparte, `Expediente en revisión: Alejandro Cruz · UNI-2023-001`; en notificaciones, `Del alumno: …` en lugar de “tu”. |
| 9 | **Confunde** | Monitor | Texto de 11.8–12.8 px, tablas de 12 px, tarjetas en 3 columnas dentro de ~600 px, scroll anidado y toasts que tapan la tabla. | Con “letra grande” no puede leer; el scroll interno la desorienta; el aviso tapa justo la fila que quiere ver. | Mínimo 16 px en el panel de personal, tarjetas a 2 o 1 columna, botones de 44 px, sin scroll anidado, toasts fuera del área de la tabla. |
| 10 | **Confunde** | Búsqueda de alumnos | No hay buscador por nombre/matrícula; el `select` del menú crece sin filtro; las píldoras muestran solo 5 y por nombre de pila. | “Encontrar a un alumno” se vuelve recorrer una lista; con 30 alumnos ya es inviable y con 300 ni se intenta. | Buscador visible `Buscar alumno por nombre o matrícula` (el backend ya lo soporta en `/api/bandeja?q=`), resultados con nombre + matrícula + carrera, y “recientes”. |
| 11 | **Confunde** | Todo el portal | Jerga técnica: `SPEI`, `CEP`, `conciliado`, `bitácora auditada`, `SQLite`, `WAL`, `Visor SQL`, `Expediente en foco en ventanilla`. | No son palabras de su trabajo diario; tiene que adivinar qué significan y evita tocar. | Renombrar: `Pagos`, `Registro de actividad`, `Base de datos (solo administración)`. Mover la jerga a una ayuda contextual “¿Qué significa?”. |
| 12 | **Confunde** | Monitor / todas las vistas | Nada se actualiza solo: no hay polling/SSE. “Última actualización” muestra la hora del servidor y se queda congelada; el punto verde parece indicar conexión en vivo. Al recargar, el foco vuelve a Alejandro. | Cree que está viendo el estado actual cuando ve datos de hace minutos; al recargar, pierde el alumno que estaba atendiendo y ve 440/480 de Alejandro, lo que puede hacerle creer que su acción se aplicó a otro. | Sondear cada 10–30 s, mostrar `Actualizado hace X s` + botón `Actualizar ahora`, y **conservar el alumno en foco** tras recargar (guardarlo en la URL o en `sessionStorage`). |
| 13 | **Confunde** | Modales | Los errores solo se ven dentro del modal; al cerrarlo desaparecen; no dicen “no se guardó” ni “qué hacer ahora”. | Se queda con la duda de si el sistema falló, si ella falló o si ya quedó. | Banner persistente en la tarjeta con el motivo, la acción recomendada y un botón `Notificar al alumno`/`Reintentar`; texto explícito `No se guardó`. |
| 14 | **Molesta** | Servicio Social / Titulación | `Liberar (480 h)` está deshabilitado sin explicación; `Aprobar Titulación ($0)` está habilitado aunque falten los 4 requisitos (y al pulsar da error). | Un botón que no responde y otro que promete algo imposible; no sabe qué falta ni por qué. | Deshabilitar con texto `Faltan 40 h validadas` y `Faltan 2 requisitos`; mostrar el checklist al lado; habilitar solo cuando proceda. |
| 15 | **Molesta** | Constancia / Baja / Documentos | El actor real se pierde: el PDF dice `Control Escolar Digital`, la notificación de baja dice `Control Escolar resolvió` aunque firmó Coordinación, y la observación del documento dice `Documento validado por Control Escolar`. | Rompe la confianza: no sabe quién firmó ni quién es responsable. | Usar `usuario.nombre` y `rol` reales en PDF, notificaciones y bitácora; bloque `Revisó / Autorizó / Firmó` con nombre y fecha. |

---

## 4. Flujos de aprobación

| Trámite | Quién lo inicia hoy | Quién debería aprobarlo en la vida real | Qué hace hoy el sistema | Qué falta |
|---|---|---|---|---|
| **Constancias** | Alumno o personal, con `Nueva solicitud` | Alumno solicita → Control Escolar revisa datos → **Rectoría firma** → se entrega/descarga | Emite al instante: folio, PDF, `Emitida Digital` y descarga automática. Sin revisión, sin firma, sin aviso al alumno. | Separar solicitud de emisión; estados `Solicitada / En revisión / Pendiente firma / Lista`; botones `Aprobar y enviar a Rectoría` y `Firmar`; bloquear PDF hasta firma; incluir nombre de la Rectora y fecha en el PDF; notificar al alumno. |
| **Horas de servicio social** | Alumno reporta con evidencia | Alumno reporta con firma del supervisor → Coordinación revisa evidencia → Servicios Escolares valida → se libera con oficio firmado | El alumno reporta; el personal solo ve `Validar horas (Personal)` sobre el agregado. No hay “registrar a nombre del alumno”, ni lista de reportes, ni rechazo por reporte. `Liberar` queda deshabilitado sin motivo. | Bandeja de reportes pendientes por alumno con evidencia; `Validar`/`Rechazar` por reporte; `Registrar horas a nombre del alumno` con motivo; explicar topes; liberación con firma de Coordinación/Servicios Escolares. |
| **Becas** | Alumno (formulario `Solicitar Beca`) | Alumno solicita → Finanzas/Comité de Becas revisa estudio socioeconómico → **Rectoría firma el dictamen** → se aplica | `Aprobar`/`Rechazar` de un clic con el % solicitado; aplica descuento al pago y manda notificación. Sin confirmación, sin documentos, sin motivo, sin revocación en UI. | Expediente de beca; confirmación con resumen; porcentaje editable; motivo/dictamen; firma de Rectoría/Comité; botón `Revocar`; historial. |
| **Bajas** | Alumno (`Solicitar Baja`) | Alumno/tutor solicita → Tutoría/Coordinación revisa → Control Escolar autoriza → **Rectoría firma** si es definitiva | `Autorizar`/`Rechazar` de un clic; cambia `estado_academico` al instante; notifica. Sin confirmación, sin motivo, sin oficio, sin reversión. | Solicitud con motivo; confirmación; checklist de efectos (pagos, constancias, servicio social); oficio firmado; `Cancelar baja` mientras no esté firme. |
| **Credencial** | Alumno (`Solicitar Credencial`) | Alumno solicita → Control Escolar revisa foto/documentos y pago de reposición → imprime → entrega | Estados `Imprimir / Lista / Entregar` con botones pequeños; no pide foto ni pago de reposición; no hay aprobación. | Captura de foto, pago de reposición si aplica, revisión, confirmación de entrega y acuse. |
| **Extraordinarios** | Alumno (`+ Solicitar …` sobre materia reprobada) | Alumno solicita → Control Escolar autoriza → paga $450 → Docente aplica y califica → acta firmada | La solicitud crea el cargo al instante; Finanzas paga con CEP automático de un clic; el docente califica con `prompt()`. Sin autorización previa ni acta. | Autorización de Control Escolar, comprobante de pago, programación del examen, captura con confirmación y acta firmada. |
| **Reinscripción** | Personal (`🔄 Aplicar reinscripción`) | Alumno solicita → Control Escolar verifica adeudos y baja → autoriza → genera cargo y grupo | Un clic con `window.confirm`; genera cargo y asigna grupo. No hay solicitud del alumno ni comprobante. | Solicitud del alumno, verificación visible (adeudo, baja, plan), autorización con folio, comprobante de reinscripción. |
| **Titulación** | Personal (`Aprobar Titulación ($0)`, aunque el modal dice “Solicitar”) | Alumno solicita → Control Escolar valida requisitos → **Rectoría firma el acta** → entrega | Botón habilitado aunque falten requisitos; al pulsar y fallar muestra `No es posible aprobar la titulación porque aún existen requisitos pendientes.` Si cumple, el acta se emite sin firma de Rectoría. | Solicitud del alumno; botón deshabilitado con checklist; firma de Rectoría; registro del acta y fecha; notificación. |
| **Expediente documental** | Alumno sube evidencia; personal revisa | Alumno entrega → Control Escolar revisa el archivo → aprueba/rechaza con motivo | `Aprobar`/`Rechazar` sin ver el archivo; rechazo con `prompt()`; cancelar rechaza; se puede “aprobar” lo ya aprobado. | Visor del archivo, motivo obligatorio, estados bloqueados, historial de revisión. |

### 4.1 Firma de Rectoría: hallazgo específico

- En la base semilla existe el usuario `rectoria` (“Dra. Laura Méndez Ríos, Rectora”), pero **no puede iniciar sesión**: `POST /api/auth/login` con `rectoria / Rectoria2026!` devuelve **401**. Tampoco aparece en el README ni en la UI.
- El PDF de constancia que emitió Coordinación dice `Emitido por: Control Escolar Digital` y solo tiene `SELLO DIGITAL UNIVERSITARIO`; no hay bloque de firma de Rectoría.
- El acta de titulación de la alumna demo tampoco muestra firma de Rectoría, aunque la tabla `tramites_titulacion` guarda `firmado_por` y `firmado_nombre`.
- **En el código en disco** ya existen `firmar_constancia_db`, `firmar_titulacion_db` y rutas `/api/constancias/{id}/firmar`, `/api/titulacion/{matricula}/firmar`, además de estados `PENDIENTE_FIRMA` y `LISTA_PARA_DESCARGA`. **Pero la UI no tiene ningún botón que las use** y el servidor de 8000 aún no las expone. Es la brecha más importante entre “lo que el sistema puede hacer” y “lo que Martha puede hacer”.

---

## 5. Actualización en tiempo real

**Resultado: sin F5, los cambios de otra persona no se ven nunca.** No hay `setInterval`, SSE ni WebSocket en la versión probada; `cargarResumen()` solo corre al iniciar sesión, al cambiar de alumno, al completar una acción propia o al volver la conexión. El monitor se refresca solo cuando se vuelve a llamar `cargarResumen()`.

Prueba cronometrada:

| Momento | Acción | Lo que ve Martha |
|---|---|---|
| 14:09:45 | Abre el expediente de UXS1-MARTHA01 | `Horas validadas: 0 / 480 (0%) · Pendientes de validación: 40 h` · `Última actualización 14:09:45` |
| 14:09:48 | Control Escolar valida 40 h por API | (nada cambia en la pantalla de Martha) |
| 14:10:13 | 25 segundos después | Sigue `0 / 480` y `Pend: 40 h`; la hora sigue en `14:09:45` |
| 14:10:13 | F5 | Aparece `40 / 480`, pero **el foco salta a Alejandro** (`UNI-2023-001 · CRUZ HERNANDEZ ALEJANDRO`, `440/480`) |
| 14:10:15 | Vuelve a seleccionar a UXS1-MARTHA01 | Recién ahí ve `40 / 480` |

**Pantallas que quedan viejas después de una acción ajena:** tarjetas del monitor (servicio social, pagos, titulación/constancias), bandeja de eventos, tabla “Matrícula escolar supervisada”, y en el portal del alumno: constancias, documentos, notificaciones, becas y bajas. Todas requieren F5 o volver a seleccionar al alumno.

**Tiempo:** indefinido (nunca) hasta que alguien recarga; después de F5, 1–2 segundos. El texto `Última actualización` no es un reloj vivo: es la hora del servidor al momento de la última consulta. El punto verde `Acceso autorizado para Personal / Administración` no indica conexión en vivo.

**Efecto secundario peligroso:** al recargar, `state.matricula` se reinicia a `me.usuario.matricula || "UNI-2023-001"`, es decir, Alejandro. Martha puede creer que el cambio que hizo se aplicó a Alejandro porque la pantalla vuelve a mostrar 440/480.

> El código nuevo que estaba entrando al cierre agrega sondeo cada 10 s (`/api/novedades`), `Actualizado hace X s`, banner de novedades y una bandeja. Hay que verificar que el sondeo no pierda el foco, que no muestre “Pendientes 0” falso cuando la API falla y que el servidor se reinicie con las rutas nuevas.

---

## 6. Top 10 cambios priorizados para Martha

1. **P0 — “Pendientes de hoy” como pantalla de inicio.** Contador grande y tarjetas por trámite (constancia, horas, beca, baja, documento, titulación) con alumno, fecha, estado y botón `Atender`. Usar `/api/bandeja`, búsqueda por nombre/matrícula y filtros. Sin pendientes: `No tienes pendientes para hoy`. Elimina la necesidad de “adivinar” qué alumno abrir.
2. **P0 — Constancia con revisión y firma de Rectoría.** Estados visibles `Solicitada → En revisión → Pendiente firma → Lista`; botones `Aprobar y enviar a Rectoría` y `Firmar electrónicamente`; PDF bloqueado hasta la firma y con nombre/fecha de la Rectora; aviso al alumno solo al estar lista.
3. **P0 — Servicio Social por reporte, no por agregado.** Lista de reportes pendientes con evidencia; `Validar`/`Rechazar` por reporte; `Registrar horas a nombre del alumno` con motivo; validar deshabilitado si no hay pendientes; quitar el 40 precargado; explicar “máx. 40 h por reporte / 40 h en 7 días” antes de enviar. Es la corrección directa del caso Alejandro.
4. **P0 — Confirmación y “guardado” en toda aprobación.** Beca, baja, documento, titulación y liberación deben abrir un resumen de consecuencias, pedir confirmación y cerrar con banner `Guardado a las 14:08 · Folio …` + `Deshacer` cuando sea posible.
5. **P0 — Revisión documental real.** Vista previa del archivo; rechazo con modal y motivo obligatorio; **Cancelar = cancelar** (nunca rechazar); ocultar acciones en documentos ya resueltos; usar el nombre/rol real del revisor.
6. **P1 — Tiempo real y foco persistente.** Sondeo cada 10–30 s o SSE, `Actualizado hace X s`, botón `Actualizar ahora`; conservar el alumno en foco tras F5/recarga; no volver a Alejandro.
7. **P1 — Buscador de alumnos en todas partes.** Campo `Buscar por nombre o matrícula` en el menú, la bandeja y el monitor; resultados con matrícula y carrera; “recientes”. Las píldoras deben incluir matrícula, no solo el nombre de pila.
8. **P1 — Accesibilidad para letra grande.** Mínimo 16 px en el panel de personal; botones de 44 px; tarjetas a 2/1 columna; sin scroll anidado; probar a 150 % de zoom y en 390 px. En `Solo App Móvil`, el monitor debe ser accesible o el botón debe desaparecer.
9. **P1 — Quitar lo técnico y lo destructivo de su vista.** `Reiniciar Demo` y `Base de Datos (Visor SQL)` fuera del alcance de Coordinación (o en “Zona técnica” con doble confirmación y palabra `REINICIAR`). Traducir `SPEI/CEP/conciliado/bitácora/WAL` a lenguaje escolar.
10. **P2 — Identidad y autoría claras.** `Sesión: Coordinación Académica` separada de `Expediente: Alejandro Cruz`; notificaciones “Del alumno: …”; PDF, notificaciones y bitácora con el nombre y rol de quien revisó/autorizó/firmó. Incluye habilitar de verdad el acceso de Rectoría.

**Extra (si hay tiempo):** explicar por qué `Liberar (480 h)` está deshabilitado (`Faltan 40 h`), deshabilitar `Aprobar Titulación` hasta cumplir requisitos y evitar que los toasts tapen la tabla del monitor.

---

## Anexo A. Textos exactos útiles para la corrección

- Servicio Social (tarjeta): `Horas validadas: 440 / 480 (92%) · Pendientes de validación: 0 h`
- Modal de validación: `Validar Horas de Servicio Social (Personal)` · `Horas a validar/acreditar (deja vacío para validar pendientes)` · `Validar Horas Ahora`
- Error de validación: `No hay horas reportadas pendientes con evidencia documental para acreditar. El alumno debe reportar sus horas con evidencia primero.`
- Error de reporte sin evidencia: `Debes adjuntar evidencia documental (evidencia_id válido en capturas) al reportar horas.`
- Error de tope semanal: `Límite semanal excedido (máximo 40 h en 7 días; ya acumulaste 40 h recientes).`
- Error de tope total: `El total reportado excede las 480 horas requeridas.`
- Constancia: `Solicitar Constancia Digital Universitaria` · `Emitir Documento Oficial` · `Constancia emitida con folio y QR verificable.` · `Emitida Digital`
- Beca: `SOCIOECONOMICA · Sol: 20% / Aprob: 0%` · `Aprobar` / `Rechazar` → `Aprobada`
- Baja: `Baja temporal · Motivos personales` · `Pendiente` → `Autorizada` · `Estatus académico actual: Baja temporal`
- Documentos: `Documentos del expediente: 3/5 aprobados · Faltantes o en revisión: 2` · `Sube el archivo antes de aprobar`
- Titulación: `Aprobar Titulación ($0)` · `No es posible aprobar la titulación porque aún existen requisitos pendientes.`
- Alta de alumno: `SQLite Persistente en Disco` · `Guardar en SQLite` · `Tabla 'alumnos': mostrando 10 registro(s)`
- Monitor: `Recepción Institucional en Tiempo Real` · `Bandeja de entrada en tiempo real (bitácora auditada)` · `Registra actor y rol` · `Última actualización`

## Anexo B. Evidencia, alcance y limitaciones

- Capturas en `/tmp/martha_shots/` (si el entorno las conserva): `01_coord_laptop_inicio.png`, `04_coord_error_ss.png`, `09_coord_beca_pendiente.png`, `11_coord_constancia_emitida.png`, `12_coord_baja_autorizada.png`, `14_realtime_25s_sin_cambios.png`, `15_realtime_tras_f5.png`, `20_alumno_error_tope_semanal.png`, `22_coord_movil.png`, `26_coord_1024.png`, `27_coord_910.png`.
- La base es compartida con otros tres auditores; los datos cambiaron durante la prueba (por ejemplo, aparecieron `UXA1-*` y `UXS2-*`). No reinicié el servidor ni modifiqué archivos del proyecto.
- Para probar “Aprobar sobre un documento ya aprobado” usé el Acta de Nacimiento de Alejandro: solo cambió `Revisó: control` → `Revisó: coordinacion` y la observación genérica; no toqué sus horas ni sus pagos. Ese efecto es, en sí mismo, evidencia del problema 5 (aprobaciones silenciosas y texto de revisor incorrecto).
- La alumna `UXS1-MARTHA01` quedó con una constancia emitida, una beca aprobada al 20 %, una baja temporal autorizada, 40 h de servicio social validadas y un documento rechazado por la prueba de “Cancelar = rechazar”. Son datos de prueba, no de la demo principal.
- **Limitación principal:** la interfaz cambió mientras auditaba. Las propuestas 1, 2, 4 y 6 ya tienen trabajo iniciado en el código (bandeja, firmas, confirmaciones, sondeo); hay que validar la versión integrada con el servidor reiniciado, porque al cierre `Pendientes` mostraba `0` por un 404 de `/api/bandeja`.
