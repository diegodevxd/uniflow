# Auditoría de usabilidad — Auxiliar de Control Escolar / Caja
## Persona: “Don Ramón”, 63 años

**Fecha de la auditoría:** 1 de diciembre de 2026, 14:05–14:26 (hora local).
**Entorno:** `http://localhost:8000` (base temporal compartida con los otros auditores).
**Método:** lectura de `static/index.html`, `static/app.js`, `static/styles.css`; pruebas de API con los roles `control` y `finanzas`; navegación real con Chromium headless vía CDP en laptop (1366×768) y celular (390×844), extrayendo `document.body.innerText`, textos de modales, toasts, tamaños de botones y tiempos de actualización.
**Registros creados para probar (prefijo del rol):** `UXS2-001` (Ramón Prueba Ventanilla, NIP 4821), `UXS2-002` (Josefa Prueba Caja, NIP 7315), `UXS2-003` (Caja Prueba Efectivo, NIP 2468). No se modificó ningún archivo del proyecto ni matrículas de otros auditores.

> **Nota de versión (importante).** La auditoría funcional se hizo sobre la interfaz estable: `index.html` del 1-dic 13:11 y `app.js` del 1-dic 13:12. Mientras auditaba, otro agente empezó a guardar una versión nueva (`index.html` 14:15, `app.js` 14:19, backend modificado pero **sin reiniciar** el proceso del puerto 8000). Esa versión en obra añade Bandeja de Pendientes, Mis Trámites, firma de Rectoría y sondeo cada 10 s; **no se pudo validar de punta a punta** porque `/api/bandeja` y `/api/novedades` respondían 404 en ese momento. Al final del reporte se detalla qué cambia y qué riesgos tiene. La calificación principal es de la versión que el personal sí podía usar durante la prueba.

---

## 1. Resumen: ¿Don Ramón lograría hacer sus tareas sin ayuda?

**No.** Con la interfaz estable, Don Ramón puede iniciar sesión, ver el expediente de un alumno, emitir una constancia y avanzar el estado de una credencial; pero **no puede dar de alta a un alumno ni entregarle su NIP, no puede cobrar en caja, no puede corregir datos, el “corte del día” le da un número histórico equivocado y el chat le responde otra cosa** cuando pregunta “¿quién debe en ISC?”. Necesitaría que alguien le señalara dónde están las cosas y, en caja, que otra persona hiciera el cobro.

**Calificación de usabilidad: 3 / 10.**

| Aspecto | Nota | Comentario breve |
|---|---:|---|
| Entiende dónde empezar | 4/10 | El menú inferior es claro, pero las tareas de ventanilla no están en el menú. |
| Alta de alumno y entrega de NIP | 0/10 | No existe pantalla para Control Escolar; la única alta está escondida en el visor SQL de admin y no muestra el NIP. |
| Cobrar en caja y dar recibo | 1/10 | Solo hay pasarela SPEI; el cobro en ventanilla existe en el visor SQL, no en Caja. |
| Emitir / entregar constancias firmadas | 4/10 | Emite al instante y descarga PDF, pero sin revisión, sin firma de Rectoría y sin registrar entrega. |
| Marcar credencial entregada | 4/10 | El botón funciona, pero no pide confirmación, cambia la vigencia y no deja comprobante visible. |
| Capturar o corregir datos | 0/10 | No hay edición de nombre, carrera, plantel, turno, cuatrimestre ni NIP. |
| Consultar el corte del día | 1/10 | El botón genera un corte histórico duplicado ($86,650) en vez del ingreso del día (en ese momento, $10,200). |
| Chat “¿quién debe en ISC?” | 2/10 | En singular responde sobre el Servicio Social del alumno en foco. En plural sí funciona, pero con lenguaje técnico. |
| Mensajes de éxito / error | 5/10 | Los errores de API suelen ser claros; varias acciones exitosas no muestran nada y los toasts desaparecen en 5 s. |
| Botones y letra para 63 años | 2/10 | En laptop hay botones de 20–26 px de alto y letra de 10.9–13.8 px. |

> Si la versión en obra (Bandeja + Mis Trámites + firma + sondeo) se despliega completa y migrada, estimo que subiría a **5.5/10**: resolvería la bandeja de pendientes, la firma y la actualización, pero seguirían faltando alta/NIP, caja y corte del día.

---

## 2. Tareas probadas

| Tarea | Pasos que hizo Don Ramón | ¿Lo logró? | Dónde se confundió | Qué vio en pantalla (texto exacto) |
|---|---|---|---|---|
| **1. Dar de alta a un alumno y entregarle su NIP** | Entró como `control`; abrió el menú ☰ y el botón “⋯ Más”; buscó “Alta”, “Nuevo alumno”, “Registrar”, “NIP”. No encontró nada. La barra superior solo mostraba “Vista Dividida”, “Solo App Móvil”, “Vista Portal Web” y “Cerrar sesión”. | **No** | No hay alta para Control Escolar. La única alta está dentro de “Base de Datos (Visor SQL)”, que solo aparece a admin/coordinación, y está plegada como `<details>` dentro del explorador SQL. | En Control Escolar: “HORARIO”, “Constancias, Evidencias y Titulación”, “Expediente en foco (Personal):”. No aparecen “Nuevo Alumno”, “NIP”, “Registrar” ni “Corregir”. En admin: “🗄️ SQLite Persistente en Disco”, “➕ Registrar Nuevo Alumno (sin historial fabricado)”, “Guardar en SQLite”. |
| **1b. Alta como admin (para ver si al menos así se puede)** | Entró como `admin`; abrió “Base de Datos (Visor SQL)”; desplegó “Registrar Nuevo Alumno”; llenó matrícula, nombre, carrera, cuatri, plantel, turno y NIP; pulsó “Guardar en SQLite”. | **Sí, pero a ciegas** | El formulario no tiene etiquetas, solo placeholders. Al guardar **no aparece ningún mensaje**, el formulario se borra y el NIP regresa al valor por defecto “1234”. No se muestra el NIP que se capturó ni un comprobante para entregarlo al alumno. | Antes: “Matrícula (ej. UNI-2026-010)”, “Nombre completo”, “Carrera (ej. Ing. en Sistemas)”, “Cuatri”, “Plantel”, “Turno”, “NIP inicial” (valor “1234”), “Guardar en SQLite”. Después: ningún toast, ningún banner; el campo NIP vuelve a “1234”; el alumno sí aparece en el desplegable y la tabla pasa a “mostrando 11 registro(s)”, pero no hay mensaje de alta ni NIP visible. |
| **2. Cobrar en caja y dar recibo** | Entró como `finanzas`; enfocó al alumno; abrió “Pagos”. La única acción de cobro era “⚡ Abrir Pasarela de Pago SPEI (1° Cuatri) · $3,400”. Abrió la pasarela: le pidió “Monto neto exacto” y “Clave de Rastreo CEP”. No había opción “Efectivo / Ventanilla / Caja”. | **No** | Para Don Ramón, “cobrar en caja” no es una transferencia SPEI. No hay botón de ventanilla, no hay selección de efectivo/tarjeta, y el CEP es un concepto bancario que él no maneja. El cobro en ventanilla solo existe como “Registrar Ventanilla” dentro del visor SQL de admin; ese botón no pide monto ni confirmación y no muestra recibo en el momento. | “MIS FINANZAS”, “1 PAGO PENDIENTE”, “$3,400 MXN (neto)”, “⚡ Abrir Pasarela de Pago SPEI (1° Cuatri) · $3,400”, “Modo Demostración (Conciliación Simulada)”. Modal: “Pasarela SPEI Simulada · 1° Cuatrimestre”, “Monto neto exacto a pagar (MXN)”, “Clave de Rastreo CEP (única)”, “Confirmar Pago $3,400 MXN”. |
| **2b. Cobro por SPEI (camino que sí existe)** | Confirmó el pago con el monto y el CEP precargados. | **Sí, pero no es caja** | El recibo dice “Entorno Demo” y “Pago SPEI registrado (simulación demo)”; no hay confirmación de que se haya entregado el recibo al alumno. Si el alumno paga en efectivo, este flujo no sirve. | “✓ 1. Monto y CLABE validados”, “✓ 2. Pago SPEI registrado (simulación demo)”, “Comprobante Registrado · Entorno Demo”, “Monto: $3,400 MXN”, “Clave Rastreo CEP: CEP-DEMO-20261201-3425CF”, “⬇ Descargar Comprobante PDF”, “Listo · Cerrar”. |
| **3. Emitir / entregar una constancia ya firmada** | Entró como `control`; abrió “Constancias”; pulsó “Nueva solicitud”; eligió “Constancia de Estudios Digital”; pulsó “Emitir Documento Oficial”. El sistema emitió, descargó el PDF y mostró un toast. | **Con dudas** | No hay revisión, aprobación ni firma de Rectoría: la constancia se emite al instante. El botón dice “Nueva solicitud” pero en realidad **emite** el documento. No hay estado “Pendiente de firma”, ni “Entregada”, ni acuse de entrega; solo “Emitida Digital”. | “Solicitar Constancia Digital Universitaria”, “Vista Previa”, “Costo: $0.00 MXN (con QR verificable)”, “Emitir Documento Oficial”. Toast: “Constancia emitida con folio y QR verificable.” y “Descarga iniciada.”. Lista: “01/12/2026 · Folio: CONST-UNI-20261201-…”, “CONSTANCIA DE ESTUDIOS DIGITAL”, “Costo: $0.00 · Emitida Digital”, “⬇ Descargar PDF”. PDF: “Emisión Digital Inmediata”, “SELLO DIGITAL UNIVERSITARIO · FOLIO VERIFICADO: …”, “Emitido por: Control Escolar Digital”; **no aparece firma ni Rectoría**. |
| **4. Marcar credencial como entregada** | Como `control`, fue a “Credencial Escolar”; vio “Solicitada” y los botones “Imprimir”, “Lista”, “Entregar”; pulsó “Entregar”. | **Con dudas** | No pide confirmación (“¿Entregó la credencial a Josefa?”), no muestra toast, no registra fecha/quién en la tarjeta y **cambia la vigencia** de 2027-12-31 a 2027-08-31 sin avisar. Un clic accidental es irreversible desde la UI. | Antes: “NUEVA · CRED-UNI-2026-CF3D20”, “Vigencia: 2027-12-31 · Primera credencial”, “Solicitada”, “Imprimir”, “Lista”, “Entregar”. Después: “Entregada”, “Vigencia: 2027-08-31”, sin botones y sin mensaje. |
| **5. Capturar o corregir datos** | Buscó “Editar”, “Corregir”, “Actualizar alumno” en el expediente, el menú y el monitor. | **No** | No existe ninguna pantalla de edición. Solo se puede “Aprobar/Rechazar” documentos o cambiar estados; nombre, carrera, plantel, turno, cuatrimestre y NIP no se pueden corregir. En admin, la única salida es escribir SQL en el visor. | No aparece “Editar” ni “Corregir”. En el visor SQL: “Ejecutar SQL”, “SELECT matrícula, nombre, carrera…”, “Registrar Nuevo Alumno”. |
| **6. Consultar el corte de caja del día** | Como `finanzas`, bajó por el panel derecho hasta “📊 Reportes y Cortes de Caja” (a 1,257 px, fuera de la vista inicial) y pulsó “💵 Generar Corte de Caja”. | **No** | El botón **genera** un corte nuevo cada vez; no hay “ver el corte de hoy”. El corte que crea incluye **todo el histórico** (`incluir_historico: true`) y muestra $86,650 MXN con 26 operaciones, mientras el ingreso del día, en la consulta de ese momento, era $10,200 MXN con 3 operaciones. No pide confirmación ni avisa; al pulsar dos veces crea “Corte #1” y “Corte #2” idénticos. No hay desglose efectivo/SPEI, turno, cajero visible ni impresión. | “📊 Reportes y Cortes de Caja”, “Cartera vencida/pendiente total: $20,970 MXN”, “⬇ Adeudos CSV”, “⬇ Ingresos CSV”, “💵 Generar Corte de Caja”, “Últimos cortes: Corte #2 · 2026-12-01 · $86,650 MXN (26 ops)”, “Corte #1 · 2026-12-01 · $86,650 MXN (26 ops)”. |
| **7. Chat de ventanilla: “¿quién debe en ISC?”** | Como `control` y como `finanzas`, enfocó a un alumno, abrió “Chat” y escribió exactamente “¿Quién debe en ISC?”. | **No** | El chat entiende la pregunta como una consulta del expediente en foco y responde sobre el Servicio Social de ese alumno. No dice “no entendí” ni ofrece la lista de deudores. Con “¿Quiénes deben en ISC?” (plural) sí responde, pero solo para `finanzas`/`control` y con instrucciones técnicas. | Respuesta a “¿Quién debe en ISC?”: “Agente Coordinador Servicios Escolares (1.7 s) — El alumno UXS2-001 tiene un estado de Servicio Social en ‘en proceso’… Fuente: consultar_servicio_social_lectura…”. Respuesta a “¿Quiénes deben en ISC?”: “Adeudos encontrados (2 registro(s), suma $6,850.00 MXN)… Para el reporte CSV: GET /api/reportes/adeudos?formato=csv (requiere sesión de personal).” |

---

## 3. Problemas de usabilidad

Severidad: **Bloquea** = no puede terminar la tarea; **Confunde** = la termina mal o con miedo; **Molesta** = fricción evitable.

| Severidad | Pantalla | Problema | Por qué confunde a Don Ramón | Propuesta concreta |
|---|---|---|---|---|
| **Bloquea** | Control Escolar · todo el portal | No existe “Alta de alumnos” en el menú. La única alta vive en “Base de Datos (Visor SQL)” y solo la ve admin/coordinación. | Es la primera tarea de ventanilla. Don Ramón no va a buscar “Base de Datos” para inscribir a un alumno; y aunque entrara, el lenguaje SQL no es para él. | Poner un botón grande y visible **“➕ Alta de alumno”** en la pantalla de inicio de Control Escolar (y en el menú), con formulario de 5 campos rotulados. |
| **Bloquea** | Admin · visor SQL · alta | Después de “Guardar en SQLite” no hay confirmación, no se muestra el NIP y el formulario vuelve a “1234”. | Don Ramón no sabe si guardó, y no puede entregar un NIP que no ve. Si se equivocó, no hay forma de corregirlo. | Pantalla de éxito: **“Alumno dado de alta”** con nombre, matrícula, carrera, NIP en grande, botón **“Imprimir comprobante de alta”**, **“Copiar NIP”** y **“Restablecer NIP”**. Validar duplicados con mensaje claro. |
| **Bloquea** | Finanzas · Pagos | No hay cobro en caja/ventanilla. Solo “Abrir Pasarela de Pago SPEI”. El cobro en ventanilla está en el visor SQL (“Registrar Ventanilla”), sin monto, confirmación ni recibo visible. | En ventanilla se cobra en efectivo o tarjeta; pedirle “CLABE” y “CEP” lo paraliza. Además, un clic en la tabla SQL marca pagado sin preguntar. | Botón **“💵 Cobrar en ventanilla”** por cargo; monto precargado y editable; forma de pago (Efectivo / Tarjeta / Transferencia); **“Registrar cobro y generar recibo”**; recibo PDF inmediato y confirmación **“Recibo entregado al alumno”**. |
| **Bloquea** | Finanzas · Reportes y Cortes | “Generar Corte de Caja” crea un corte histórico nuevo cada clic; no muestra el corte del día. | Don Ramón necesita cuadrar la caja del día, no reimprimir 26 operaciones históricas. Dos clics producen dos cortes idénticos y no sabe cuál es el bueno. | Separar **“Ver corte de hoy”** (solo lectura: efectivo, SPEI, total, operaciones) de **“Cerrar corte del día”** (con confirmación y bloqueo). No incluir histórico por defecto; impedir duplicados; incluir turno, cajero y botón **“Imprimir corte”**. |
| **Bloquea** | Expediente · datos del alumno | No hay edición de datos ni restablecimiento de NIP. | Si captura mal un apellido, la carrera o el turno, no puede corregirlo; tendría que pedir ayuda a admin/SQL. | Pantalla **“Corregir datos del alumno”** con campos editables, motivo del cambio y bitácora; **“Restablecer NIP”** con confirmación y comprobante. |
| **Bloquea** | Chat de ventanilla | “¿Quién debe en ISC?” se interpreta como consulta del expediente en foco y responde del Servicio Social. | La respuesta es segura y concreta, pero de otro tema. Don Ramón creería que ese alumno es el único deudor o que el chat no sirve. | Detectar **“quién/quienes debe(n)” + carrera/plantel** en singular y plural; responder con lista y total; botón **“¿Quién debe en ISC?”** en modo personal; decir siempre el alcance (“3 alumnos de ISC”). |
| **Confunde** | Constancias · modal | “Nueva solicitud” emite en el acto, sin revisión ni firma; el PDF dice “Emisión Digital Inmediata” y “Emitido por: Control Escolar Digital”. | En la vida real la constancia se revisa y la firma Rectoría. Don Ramón entregaría un documento que parece oficial pero que nadie firmó; y el botón dice “solicitud”, no “emitir”. | Flujo **Solicitada → En revisión de Control Escolar → Pendiente de firma de Rectoría → Lista para descarga/entrega**, con botones explícitos y sello de quién firmó. (La versión en obra ya lo empieza a implementar; falta migrar las constancias viejas.) |
| **Confunde** | Constancias · revisión documental | No se puede ver la imagen/PDF del documento antes de aprobar: 0 imágenes y 0 enlaces en “Revisión Documental” y en “Evidencias”. | Don Ramón “aprueba a ciegas”. No puede verificar que el acta o la CURP sean legibles, que es justo su trabajo. | Hacer clic en el renglón para abrir una vista previa grande (imagen/PDF) con zoom; botones **“Aprobar”** / **“Rechazar con motivo”**; bloquear el documento ya aprobado y mostrar quién/cuándo. |
| **Confunde** | Constancias · Servicio Social | “Validar horas (Personal)” abre un campo con **40 h por defecto** aunque haya 0 pendientes; al pulsar, el error aparece solo dentro del modal: “Este alumno tiene 0 horas pendientes de validación (lleva 440/480 h validadas). Primero el alumno debe reportar sus horas con evidencia adjunta desde su portal.” No hay lista de reportes ni vista previa de evidencia. | El valor 40 parece una sugerencia válida; el error técnico no le dice qué reportes existen ni cuáles debe revisar. Don Ramón no puede “ver” la evidencia antes de decidir. | Validar **por reporte**: lista con fecha, horas, actividad y evidencia; **“Aprobar X h”** con confirmación; si no hay reportes, mostrar “No hay reportes pendientes” en vez de un campo con 40; dejar “Liberar” solo al llegar a 480. |
| **Confunde** | Credencial | “Imprimir / Lista / Entregar” son tres botones del mismo tamaño; “Entregar” no confirma y reescribe la vigencia a 2027-08-31. | Un clic accidental marca la credencial como entregada y cambia la vigencia; no hay forma de deshacerlo ni comprobante de entrega. | **“Marcar lista para entrega”** y **“Confirmar entrega”** con nombre del alumno, fecha, quién entrega y firma/receptor; conservar la vigencia solicitada; mostrar “Entregada el … por …”. |
| **Confunde** | Todo el portal de personal | El lenguaje sigue hablando al alumno: “MIS FINANZAS”, “Consultas sobre tu expediente”, “¿Cómo pago mi cuatrimestre?”, “Solo se aprueba si egresaste…”. | Don Ramón no es el alumno; no sabe si el sistema le habla a él o al joven que tiene enfrente. | Modo personal: **“Finanzas de [Nombre] ([matrícula])”**, “Expediente de…”, botones “Cobrar a este alumno”, “Ver sus pagos”; el chat debe iniciar “Pregúntame por cualquier alumno”. |
| **Confunde** | Panel derecho · monitor | Dice “Recepción Institucional en Tiempo Real” y “Última actualización 14:09:50”, pero el reloj se queda congelado y los datos no cambian hasta F5. | El texto “en tiempo real” le hace confiar en un dato viejo. | Cambiar a **“Actualizado hace N s”** con color cuando supere 30 s y botón **“Actualizar ahora”**; refrescar cada 10 s (la versión en obra ya lo hace). |
| **Confunde** | Finanzas / monitor | Tras un pago hecho por otra persona, la tarjeta sigue diciendo “1 PAGO PENDIENTE” y el adeudo sigue igual; ni cambiar de pestaña lo actualiza. | Don Ramón cobra, ve que sigue pendiente y vuelve a cobrar. | Igual que arriba: refresco automático + aviso “Se registró un pago de $3,400 de [alumno]” y actualización inmediata de la tarjeta y del corte. |
| **Confunde** | Cambio de turno / cierre de sesión | Si admin usó el visor SQL y luego entra Control Escolar en la misma computadora, el panel derecho sigue mostrando “SQLite Persistente en Disco”, la tabla SQL y “Registrar Nuevo Alumno”. | El siguiente empleado ve datos y herramientas que no le corresponden; puede creer que él también puede editar la base. | Al cerrar sesión, restaurar paneles, pestañas y filtros; recargar la vista por rol; no conservar el panel de admin. |
| **Confunde** | Celular · monitor | El monitor de coordinación queda debajo de todo el expediente: el corte de caja está a **3,255 px** de scroll y el expediente mide 3,453 px. La tabla de alumnos se corta: “En es / de / requi / Docs / 5”. | En el celular no encuentra el corte ni entiende la tabla; la letra se parte en columnas ilegibles. | En móvil, poner **“Caja”** como pestaña propia (no dentro del monitor) y convertir la tabla en tarjetas de una columna: Alumno, Adeudo, SS, Titulación. |
| **Confunde** | Chat | La respuesta muestra el Markdown crudo: “**Estado actual:**”, “**Nota importante:**”; y termina con “Para el reporte CSV: GET /api/reportes/adeudos?formato=csv”. | Los asteriscos y las rutas de API parecen errores del sistema; Don Ramón no puede hacer clic en un “GET”. | Renderizar negritas/listas; reemplazar rutas por botón **“Descargar reporte CSV”**; respuestas en 2–3 frases con el dato principal arriba. |
| **Confunde** | Chat · preguntas rápidas | Las 5 preguntas rápidas son del alumno (“¿Cómo pago mi cuatrimestre?”, “Ver mis calificaciones”, “¿Cómo va mi servicio social?”). | En ventanilla no le sirven; tiene que escribir todo a mano y el chat no le sugiere las consultas globales. | En modo personal: **“¿Quién debe en ISC?”**, **“Corte de caja de hoy”**, **“Trámites pendientes”**, **“Alumnos sin servicio social”**, **“Documentos por revisar”**. |
| **Confunde** | Constancias · finanzas | El menú “Constancias” se muestra a `finanzas`, pero al emitir responde “Acceso denegado: tu rol no tiene permisos para esta operación.” | Botón que existe pero no funciona: Don Ramón piensa que el sistema falla o que él está haciendo algo mal. | Ocultar “Solicitar constancia” a finanzas o mostrar “Solo lectura: las constancias las emite Control Escolar”. |
| **Confunde** | Botones y letra (laptop) | Botones de 20–26 px de alto y 10.9–11.5 px de letra: “Recargo %” (20 px / 10.9 px), “Aprobar” (22 px / 11.5 px), “Generar Corte de Caja” (26 px / 11.5 px). Los inputs miden 12.5 px. | Para un adulto de 63 años, esos botones son difíciles de leer y de atinar; el riesgo de pulsar el de al lado es alto. | Mínimo **44×44 px** y 16 px de letra en acciones; agrupar en un menú “⋯” las acciones raras; separar “Aprobar” de “Rechazar” con color y espacio. |
| **Confunde** | Toasts / confirmaciones | Varias acciones no muestran nada: alta de alumno, entrega de credencial, generación de corte. Los toasts duran 5.2 s, no se pueden cerrar y no quedan en pantalla. | Don Ramón no sabe si la acción se guardó; vuelve a pulsar y duplica. | Banner persistente **“Listo: …”** con botón cerrar (la versión en obra ya lo añade), y confirmación explícita en cada acción destructiva. |
| **Molesta** | Pasarela de pago | “CLABE”, “Clave de Rastreo CEP”, “Banxico mod-10”, “simulación demo”. | Son términos bancarios/técnicos que no usa en ventanilla. | Para caja: “Forma de pago”, “Monto”, “Recibo”. Dejar SPEI/CEP solo en “Pago en línea” para el alumno. |
| **Molesta** | Recargo / condonación | “Recargo %” y “Condonar” usan `prompt()` del navegador para pedir porcentaje y fecha. | Los cuadros del navegador se ven como error y no explican el efecto en el recibo. | Formulario en modal con monto resultante, motivo y confirmación. |
| **Molesta** | Login | No hay “ver contraseña”, aviso de mayúsculas ni “¿Olvidó su NIP?”; las credenciales demo solo están en el README. | Si teclea mal el NIP, no sabe si es error suyo o del sistema. | Ojo para mostrar/ocultar, aviso de Bloq Mayús y mensaje “Revisa tu NIP de 4 dígitos”. |
| **Molesta** | Errores de formulario | Un NIP de 2 caracteres devuelve “String should have at least 4 characters”. | Mensaje en inglés y técnico. | “El NIP debe tener entre 4 y 16 letras o números.” |

---

## 4. Flujos de aprobación (hoy vs. vida real)

| Trámite | Quién lo inicia hoy (UI) | Quién debería aprobarlo en la vida real | Qué hace hoy el sistema | Qué falta |
|---|---|---|---|---|
| **Constancias** (estudios, no adeudo, kárdex, beca) | Alumno o Control Escolar desde “Solicitar / Nueva solicitud”. | Control Escolar revisa expediente y adeudo; **Rectoría / Dirección General firma** la constancia; ventanilla la entrega y registra acuse. | Emite al instante con folio y QR, estado “Emitida Digital”; PDF con “Sello Digital Universitario · Control Escolar Digital”. No hay revisión, firma ni entrega. | Estados “Solicitada → En revisión → Pendiente de firma de Rectoría → Firmada/Lista → Entregada”; sello con nombre/cargo del firmante; acuse de entrega; migrar constancias viejas. (La versión en obra implementa revisión y firma, pero no la entrega.) |
| **Horas de Servicio Social** | Alumno reporta horas (1–160) con actividad y evidencia opcional. | Coordinación/Departamento de Servicio Social revisa **cada reporte y su evidencia**, valida horas y firma la liberación al llegar a 480 h. | Control puede “Validar horas (Personal)” en un modal con 40 h por defecto; si no hay reportes con evidencia, el error aparece dentro del modal; “Liberar (480 h)” se habilita al llegar a 480. No hay lista de reportes ni vista previa de evidencia; no hay firma de liberación (solo sello del PDF). | Bandeja por reporte con evidencia visible; aprobar/rechazar con motivo; impedir validar sin evidencia; firma/folio de quien libera; aviso al alumno. (La versión en obra añade bandeja por reporte, pero aún sin vista previa.) |
| **Becas** | Alumno solicita (tipo, % y motivo). | Comité de Becas / Finanzas dictamina; para descuentos altos, Dirección/Rectoría autoriza; se emite acuerdo firmado. | Finanzas ve “Aprobar / Rechazar” y dictamina con un clic; no hay documento de resolución ni firma; no hay comité. | Dictamen con motivo, porcentaje aprobado, vigencia y documento firmado; flujo de revisión y notificación al alumno. |
| **Bajas** | Alumno solicita (temporal/definitiva) con motivo. | Tutor/Coordinación académica opina; Control Escolar autoriza; la **baja definitiva** suele requerir Dirección/Rectoría. | Control pulsa “Autorizar / Rechazar”; la autorización no pide motivo ni confirmación y no genera documento. | Confirmación con nombre y tipo de baja; motivo obligatorio; visto bueno de tutor/coordinación; oficio firmado; bloqueo de pagos/constancias según el tipo. |
| **Credencial** | Alumno solicita (nueva/reposición). | Control Escolar imprime, entrega en ventanilla y **recoge firma/receptor**; no requiere Rectoría. | Control avanza “Imprimir → Lista → Entregar”; no confirma, reescribe la vigencia y no muestra comprobante. | Confirmación de entrega con fecha/quién; conservar vigencia; recibo de credencial; no permitir saltar de “Solicitada” a “Entregada” sin pasar por impresión/lista. |
| **Exámenes extraordinarios** | Alumno solicita sobre materia reprobada. | Control/Coordinación autoriza; Finanzas cobra el derecho; Academia programa y aplica; **docente y Control firman el acta**. | Alumno solicita; Finanzas pulsa “Pagar $450” y el sistema inventa un CEP y marca pagado al instante; Docente captura calificación con `prompt()`. No hay autorización, programación ni acta. | Solicitud → autorización → pago con recibo → programación (fecha/aula) → aplicación → acta firmada; notificaciones. |
| **Reinscripción** | Control Escolar (no el alumno) pulsa “Aplicar reinscripción”. | El alumno solicita/acepta; Control valida que no haya adeudo; Coordinación autoriza grupo/plantel; se entrega constancia de inscripción. | Un clic con `confirm()` avanza al siguiente cuatrimestre, asigna grupo y genera el cargo. No hay solicitud del alumno ni autorización previa. | Solicitud del alumno, resumen de materias/grupo/monto, aceptación, validación de adeudo y constancia de inscripción. |
| **Titulación** | Control Escolar pulsa “Aprobar Titulación ($0)” y luego “Solicitar Aprobación”. | El alumno inicia; Control verifica requisitos; **Rectoría firma el Acta**; Dirección de Profesiones/SEP registra la cédula (fuera del sistema). | Un clic valida requisitos y genera el Acta con folio; no hay solicitud del alumno, ni firma de Rectoría, ni seguimiento de cédula. | Solicitud del alumno; revisión y visto bueno; **firma electrónica de Rectoría**; acta firmada; estado de cédula; entrega. (La versión en obra añade firma de Rectoría, pero no la solicitud del alumno.) |

**Sobre la firma de Rectoría:** en la versión estable **no existe ninguna firma**. El PDF de constancia solo lleva “SELLO DIGITAL UNIVERSITARIO · … · Emitido por: Control Escolar Digital”; el Acta de titulación se genera al aprobar Control Escolar. Es la brecha más grave frente a la vida real. La versión en obra agrega un rol `rectoria` y botones “✍ Firmar electrónicamente” para constancias y actas; **no** para becas ni bajas definitivas.

---

## 5. Actualización en tiempo real

### Versión estable (la que se probó)

No hay `setInterval` ni WebSocket. La única actualización es al cargar, al hacer una acción propia (que llama a `cargarResumen()`) o al volver la conexión. **Navegar entre pestañas no recarga datos.**

| Pantalla | Después de una acción propia | Después de una acción de otra persona | Tiempo observado |
|---|---|---|---|
| Finanzas / adeudo del alumno | Sí, inmediato | **No** | Seguía “1 PAGO PENDIENTE” a los 10, 20 y 30 s de un pago externo; cambiar de vista y volver no lo actualizó. Solo F5. |
| Monitor derecho (“Recepción en Tiempo Real”) | Sí, al hacer la acción | **No** | “Última actualización 14:09:50” seguía igual a las 14:10:24; el reloj no avanza. |
| Tarjeta “Caja y Finanzas (SPEI)” / “Adeudo neto” | Sí | **No** | Mismo adeudo viejo tras el pago externo. |
| Lista de constancias / Mis Trámites | Sí | **No** | Una constancia emitida por otro usuario no aparece hasta recargar. |
| Credencial | Sí (al pulsar) | **No** | El estado “Entregada” de otra persona no se ve hasta recargar. |
| Notificaciones | Sí, al marcar leída | **No** | Los avisos nuevos no entran solos. |
| Corte de caja | Solo el panel se vuelve a pintar al generar | **No** | Tras generar no hay aviso; el nuevo corte aparece en la lista, pero el resto de la pantalla no se refresca. |
| Visor SQL (admin) | Sí, tras el alta propia se refresca (11 registros) | **No** | Los cambios de otro usuario no aparecen hasta pulsar “↻ Actualizar BD”. |
| Bandeja de pendientes | No existía en la versión estable | — | — |

**Efecto secundario grave:** al pulsar F5 se pierde el alumno en foco y vuelve a Alejandro (`UNI-2023-001`), porque la matrícula no se guarda en `sessionStorage`. Don Ramón tendría que volver a buscar al alumno después de cada recarga.

### Versión en obra (observada, no activa)

`app.js` del 14:19 añade:
- Sondeo cada **10 s** a `/api/novedades` (se pausa si la pestaña está oculta).
- Chip **“Actualizado hace N s”** en la barra, la bandeja y el inicio.
- Refresco de expediente y bandeja al detectar novedades; toast + banner “Se actualizó: …”.
- Bandeja de pendientes con badges y botones de 44 px.
- Confirmaciones con motivo obligatorio para rechazos.
- Flujo de constancia “Solicitud → revisión → firma de Rectoría → descarga”.

**Pero** en el momento de la prueba el backend seguía con el proceso viejo: `/api/bandeja` y `/api/novedades` devolvían **404**, por lo que la bandeja se veía vacía y el chip no podía traer novedades. No se puede calificar como “resuelto” hasta reiniciar el backend y migrar los datos.

---

## 6. Top 10 cambios priorizados para Don Ramón

1. **Poner “Alta de alumno” como botón principal de Control Escolar** (no dentro de SQL), con formulario rotulado, confirmación y pantalla de NIP imprimible. *Es la primera tarea del puesto y hoy no existe.*
2. **Agregar “Cobrar en ventanilla” en Finanzas**: monto, forma de pago (efectivo/tarjeta/transferencia), confirmación y recibo PDF inmediato. *Hoy solo hay SPEI; el efectivo está escondido en SQL.*
3. **Separar “Ver corte de hoy” de “Cerrar corte”**, con desglose efectivo/SPEI, turno, cajero, confirmación, anti-duplicados e impresión. *Hoy el botón genera un corte histórico ($86,650) en vez del día ($10,200).*
4. **Arreglar el chat de ventanilla**: “¿quién debe en ISC?” en singular y plural, botones rápidos para personal, respuestas sin rutas de API y con el alcance claro. *Hoy contesta del Servicio Social del alumno en foco.*
5. **Hacer visible la Bandeja de Pendientes como pantalla de inicio** para Control/Finanzas (la versión en obra ya la trae): tarjetas grandes, filtros y “Ver expediente”. *Hoy hay que buscar trámite por trámite dentro de cada alumno.*
6. **Constancia con revisión y firma de Rectoría, y acuse de entrega**; estados claros y sello con nombre/cargo. *Hoy se emite sola y el PDF no tiene firma.*
7. **Credencial con confirmación de entrega** (nombre, fecha, quién entrega), vigencia respetada y comprobante; no permitir saltar etapas. *Hoy “Entregar” es un clic sin aviso que cambia la vigencia.*
8. **Vista previa de documentos y evidencias antes de aprobar**, con aprobar/rechazar y motivo; bloquear lo ya aprobado. *Hoy se aprueba a ciegas (0 imágenes y 0 enlaces).*
9. **Botones y letra grandes en laptop** (mín. 44 px y 16 px), menos acciones por pantalla y una sola zona de scroll por panel; en móvil, tabla de alumnos en tarjetas y “Caja” como pestaña propia. *Hoy hay botones de 20 px y el corte queda a 3,255 px en el celular.*
10. **Persistir al alumno en foco, limpiar el panel al cerrar sesión y no dejar el visor SQL del turno anterior.** *Hoy F5 vuelve a Alejandro y un cambio de rol deja visible la base de datos y el alta.*

**Complementos necesarios (11–15):** “Corregir datos del alumno” y “Restablecer NIP”; validación de Servicio Social por reporte con evidencia (no 40 h por defecto); notificaciones también para pagos en ventanilla y constancias firmadas; mensajes en español y banner persistente en cada acción; buscador de alumnos (hoy solo 5 accesos rápidos y un `<select>` con todos).

---

## 7. Anexo: evidencia, mediciones y límites

### Capturas (en `/tmp/ramon_ux/`)
- `02_control_inicio_laptop.png` — inicio de Control Escolar: no hay alta/NIP; panel derecho “en tiempo real”.
- `05_control_constancias_laptop.png` — constancias, servicios y documentos en una sola página larga.
- `06_control_modal_constancia.png` — “Emitir Documento Oficial” sin revisión/firma.
- `10_finanzas_pagos_laptop.png` — “MIS FINANZAS” y única acción SPEI.
- `11_finanzas_modal_pago.png` — CLABE/CEP para un cobro de caja.
- `35_corte_scrolleado.png` — corte al final del panel derecho; “Corte #2 · $86,650 (26 ops)”.
- `23_control_credencial_antes.png` / `24_control_credencial_despues.png` — vigencia 2027-12-31 → 2027-08-31 y “Entregada” sin aviso; panel SQL heredado del turno anterior.
- `16_movil_constancias.png` — móvil con la barra inferior y la página larga.
- `34_movil_corte.png` — tabla de alumnos cortada y corte a 3,255 px.
- `50_newui_control_inicio.png` … `53_newui_modal_const.png` — versión en obra (Bandeja, Mis Trámites, modal con 4 pasos).

### Mediciones
- Botones laptop: “Recargo %” 20 px / 10.88 px; “Aprobar” 22 px / 11.52 px; “Generar Corte de Caja” 26 px / 11.52 px; “Nueva solicitud” 35 px / 13.76 px. Inputs 12.48 px.
- Móvil: “Generar Corte de Caja” a 3,255 px del inicio; altura del documento 3,453 px; texto más pequeño 10.13 px.
- Panel derecho: el corte está a 1,257 px; el panel tiene scroll interno de 562 px (no se ve en la primera pantalla de 768 px).
- Tiempo real: pago externo a las 14:09:5x; la tarjeta seguía “1 PAGO PENDIENTE” a las 14:10:2x; “Última actualización” congelada en 14:09:50.
- Corte: el botón genera con `incluir_historico: true`; dos clics crearon los cortes #1 y #2 con $86,650 y 26 ops; el reporte de ingresos del día devolvía 3 ops y $10,200.
- Documentos: `#card-expediente-docs` y `#lista-capturas` tienen 0 `<img>` y 0 `<a>`; solo texto y botones “Aprobar/Rechazar”.
- Credencial: la vigencia se sobrescribe con `"2027-08-31"` en `app.js`; la notificación al alumno también dice “Vigencia 2027-08-31”.

### Límites y nota de la versión en obra
- No se modificó el proyecto; solo se creó este reporte. Los datos de prueba usan el prefijo `UXS2-` y la base temporal compartida.
- La interfaz cambió durante la auditoría. La versión en obra (`app.js` 14:19) **no estaba sirviendo el backend nuevo**: al cierre (14:26) `/api/bandeja` y `/api/novedades` seguían respondiendo 404 y el proceso del puerto 8000 seguía siendo el iniciado a las 14:02; la bandeja aparecía vacía y el chip “Actualizado hace N s” no podía traer novedades. No se calificó como funcional.
- **Riesgo detectado en la versión en obra:** `renderMisTramites()` trata el estado viejo `"Emitida Digital"` como si ya estuviera firmado por Rectoría y muestra “Tu documento ya está firmado por Rectoría y listo para descargar”. Las constancias emitidas antes del cambio no tienen `firmado_por`; si se despliega sin migrarlas, el sistema afirmará una firma que nunca existió. Hay que migrar `"Emitida Digital"` a un estado “Emitida sin firma / requiere revisión” o regenerarlas.
- La estimación 5.5/10 de la versión en obra supone: backend reiniciado, datos migrados, y que la Bandeja/Mis Trámites funcionen de punta a punta. Aun así, no resuelve alta/NIP, caja/ventanilla, corte del día, corrección de datos ni la pregunta “¿quién debe en ISC?”.
