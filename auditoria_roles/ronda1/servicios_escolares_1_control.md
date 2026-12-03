# Auditoría de rol — Servicios Escolares 1: Control Escolar (ventanilla de trámites y documentos)

**Sistema auditado:** UniFlow — API FastAPI + SQLite + chatbot multi-agente (Ollama local `bonsai-2:2b`, motor Jev en fallback).  
**Rol evaluado:** personal de Control Escolar (expedientes, constancias, boletas/kárdex, revisión de capturas, altas de alumnos).  
**Fecha de la auditoría:** 30/11/2026, sobre el servidor ya en ejecución en `http://localhost:8000`.  
**Alumnos de prueba creados por mí (solo estos se modificaron):** `SE1-TEST-001`, `SE1-TEST-004`, `SE1-TEST-005`, `SE1-TEST-008`, `SE1-TEST-009` (más intentos rechazados `SE1-TEST-002/003/007`).  
**Reglas respetadas:** no reinicié el servidor, no llamé `POST /api/reset-demo`, no modifiqué archivos del proyecto y no toqué datos de matrículas ajenas (solo lecturas GET). El único archivo escrito es este reporte.

---

## 1. Resumen

El sistema **no sirve todavía como SIS de Control Escolar**: funciona como una demo de consulta y emisión de PDF para el alumno, pero carece de autenticación, roles, expediente académico real y control documental. Cualquier visitante puede listar a todos los alumnos, abrir el explorador SQL, cambiar el estado de un pago, crear alumnos y descargar constancias oficiales sin solicitud ni registro. Las constancias y boletas tienen folio, pero el folio es predecible, no está registrado en una bitácora de emisión y no existe QR, firma digital ni portal de verificación, pese a imprimir “FOLIO VERIFICADO”. El chatbot está diseñado para hablarle al alumno, no al personal: de 9 preguntas de ventanilla, 6 fueron incorrectas o inventadas y 3 fueron parcialmente útiles. Lo que sí funciona bien es la consulta rápida del expediente, el tablero de coordinación y la validación básica de matrícula/cuatrimestre/archivos.

---

## 2. Lo que funcionó

- **Consulta rápida y consistente:** `GET /api/alumnos/SE1-TEST-001/resumen` devolvió alumno, boletas, pagos, servicio social, titulación, constancias, bitácora y capturas en una sola llamada (latencia de milisegundos).
- **Monitor de coordinación útil como tablero:** `GET /api/coordinacion/monitor?matricula=SE1-TEST-001` mostró adeudo, pagos conciliados, horas de servicio social, estado de titulación, PDFs y una bandeja de bitácora en tiempo real.
- **Validaciones que sí existen:**
  - Matrícula duplicada: `400 {"detail":"La matrícula SE1-TEST-001 ya existe en la base de datos."}` (incluida la variante en minúsculas).
  - Cuatrimestre fuera de rango al crear: `422` para `0` y `13`.
  - Nombre de 121 caracteres: `422 string_too_long`.
  - Alumno inexistente en resumen/PDF: `404`.
  - `constancia_id` de otra matrícula: `404 {"detail":"Constancia 33 no encontrada para SE1-TEST-005."}` (control de pertenencia correcto).
- **Carga de capturas:** rechazó un `.pdf` (`400 Formato no permitido`), un `.png` con texto (`400 El contenido del archivo no corresponde a una imagen válida`) y un archivo de 6 MB (`400 ... límite máximo de 5 MB`). El nombre se sanea y la ruta se valida contra traversal.
- **Explorador SQL:** bloqueó `UPDATE` y consultas con `;`/comentarios; solo permitió `SELECT` en modo read-only.
- **Documentos de adeudo:** `GET /api/comprobantes/pago/SE1-TEST-004/12` (cuatrimestre pendiente) generó un “ESTADO DE CUENTA · ADEUDO PENDIENTE” que aclara “NO acredita el pago”; no simuló un recibo pagado. Buen detalle.
- **Acentos en PDF:** una alumna llamada “Ana Lucía Núñez Peña” se imprimió correctamente con acentos en la constancia y la boleta.
- **Rapidez del chatbot:** 2.5–5.3 s por respuesta con herramientas reales, sin bloquear el servidor.

---

## 3. Bugs encontrados

> Todas las filas se respaldan con peticiones ejecutadas durante esta auditoría. Los extractos son literales, abreviados donde se indica `…`. La columna “Archivo:línea” señala el punto del código que explica el comportamiento.

| # | Severidad | Qué hice (endpoint o pregunta exacta) | Qué esperaba | Qué pasó (extracto real) | Archivo:línea |
|---|---|---|---|---|---|
| B1 | **Alta** | `GET /api/alumnos`, `GET /api/alumnos/UNI-2023-002/resumen` y `GET /api/comprobantes/boleta/UNI-2023-002` sin cabecera de autenticación; revisión del código de la UI: el bloque “Sesión” y las pills “Alejandro / Sofía / Carlos”. | Login con roles separados (alumno, Control Escolar, Coordinación) y autorización por endpoint. | `200 OK` con datos completos de matrículas ajenas (p. ej. `UNI-2023-002`). `/openapi.json` no declara `securitySchemes` ni `security`. `allow_origins=["*"]`. La “sesión” es solo una etiqueta y `static/app.js` cambia de alumno con un clic, sin credenciales. | `app.py:134-140`, `app.py:298-308`, `static/app.js:117-133`, `static/index.html:47-55` |
| B2 | **Alta** | `GET /api/db/explorer?tabla=bitacora_agentes` y `GET /api/db/explorer?sql=SELECT matricula,cuatrimestre,estado,monto FROM pagos_cuatrimestres ORDER BY matricula,cuatrimestre`, sin auth. | Explorador solo para administradores/coordinación, con auditoría y sin datos personales. | `200 OK`: devuelve 8 tablas (alumnos, bitácora, boletas, capturas, constancias, pagos, servicio social, titulación), hasta 100 filas por tabla y la consulta libre devolvió **69 pagos de todos los alumnos** en ese momento. | `app.py:557-559`, `database.py:880-955` |
| B3 | **Alta** | `POST /api/db/pagos/toggle` con `{"matricula":"SE1-TEST-001","cuatrimestre":3,"estado":"PAGADO_CONCILIADO"}` sin auth (equivale al botón “Conciliar Pago” del visor SQL). | Solo Finanzas/Control Escolar autorizado, con motivo, evidencia y aprobación; registro de quién lo hizo. | `200 {"ok":true,"matricula":"SE1-TEST-001","cuatrimestre":3,"estado":"PAGADO_CONCILIADO","pagos_ok":true}`. La bitácora queda como `Administrador BD SQLite · actualizar_estado_pago_db`, sin identidad humana. | `app.py:562-571`, `database.py:958-1046`, `static/app.js:1302-1329` |
| B4 | **Alta** | `GET /api/comprobantes/constancia/SE1-TEST-004` **sin haber solicitado** constancia para ese alumno. | `404` si no existe solicitud/emisión, o constancia registrada con folio y fecha de solicitud. | `200`, PDF de 5,519 bytes con folio `CONST-UNI-SE1-TEST-004-1` y texto “debidamente inscrito(a)”. En BD: `GET /api/alumnos/SE1-TEST-004/resumen` → `"constancias": []`. La constancia se inventó al vuelo y no quedó registrada. | `app.py:442-448`, `comprobantes_pdf.py:383-394` |
| B5 | **Alta** | Solicitar constancia para `SE1-TEST-005`, expediente con pago pendiente: `GET /api/alumnos/SE1-TEST-005/resumen` → pagos `[(1,"PAGADO_CONCILIADO"),(2,"PENDIENTE")]`; luego `POST /api/constancias/solicitar`. | Validar inscripción y situación de adeudo, o emitir con leyenda de estatus (“inscrita con adeudo”, “no reinscrita”). | `200`; el PDF dice: “se encuentra **debidamente inscrito(a)** en el 2° cuatrimestre…”, sin mencionar el pago pendiente ni una inscripción formal. | `app.py:372-403`, `comprobantes_pdf.py:403-409` |
| B6 | **Media** | `POST /api/constancias/solicitar` con `{"matricula":"SE1-TEST-001","tipo":"CONSTANCIA DE NO ADEUDO Y VIAJE AL ESPACIO"}`. | Catálogo cerrado de tipos válidos y permisos por tipo; rechazar tipos inexistentes. | `200 {"ok":true,"id":33,…,"titulo":"CONSTANCIA DE NO ADEUDO Y VIAJE AL ESPACIO","estado":"Emitida Digital"}` y el PDF imprime ese título como documento oficial. | `app.py:178-181`, `app.py:377-378` |
| B7 | **Media** | `POST /api/db/alumnos/crear` con `nombre="<script>alert(1)</script> Ñoño 😈"`, `carrera="Carrera <b>X</b>"`; después generar constancia. También crear con `nombre="Juan\nPérez\nRuiz"`. | Validar juego de caracteres, escapar HTML y conservar UTF-8 (o rechazar emojis/saltos). | `200` al crear. El PDF oficial imprime literalmente `<script>alert(1)</script> Ñoño ?` y `Carrera <b>X</b>`; el emoji se pierde como `?`. Con saltos de línea, la tarjeta del nombre se rompe en tres líneas y desalinea el encabezado. | `app.py:189-200`, `comprobantes_pdf.py:48-52` |
| B8 | **Media** | Crear `SE1-TEST-001` con cuatrimestre 3 y consultar su resumen. | Un expediente nuevo sin historial: sin pagos conciliados ni calificaciones hasta que exista inscripción/pago reales. | El alta fabricó automáticamente: materias `MAT-301/302/303` con calificaciones `9.1/9.0/9.2` y estado `CURSANDO`, promedio `9.0`, y pagos de cuatrimestres 1 y 2 como `PAGADO_CONCILIADO` con claves `CEP-BANXICO-20260115-66801` y `CEP-BANXICO-20260215-66802`. | `database.py:1073-1124` |
| B9 | **Media** | 5 `POST /api/db/alumnos/crear` concurrentes con la misma matrícula nueva `SE1-TEST-009`. | Una creación `200` y las demás `400/409` con mensaje de duplicado. | `200` una vez y **cuatro `500 Internal Server Error`**. La comprobación “existe → insertar” no es atómica y la `IntegrityError` no se captura. | `database.py:1076-1082`, `app.py:574-585` |
| B10 | **Media** | Descargar constancia y boleta y revisar el PDF: `pdfsig`, `pdfimages -list`, búsqueda de QR/URL; probar si existe endpoint de verificación. | Folio único registrado, QR o URL de verificación y firma digital verificable. | `pdfsig`: “does not contain any signatures”. `pdfimages`: ninguna imagen (no hay QR). No existe endpoint `/verificar`. El folio es predecible: `CONST-UNI-{matricula}-{id}` y `BOL-UNI-{matricula}-C{cuatrimestre}`; el pie dice “FOLIO VERIFICADO” sin mecanismo que lo respalde. | `comprobantes_pdf.py:72-79`, `comprobantes_pdf.py:183`, `comprobantes_pdf.py:415` |
| B11 | **Media** | Subir un archivo de **12 bytes** que solo contiene la firma `\x89PNG\r\n\x1a\n` con nombre `tiny.png`. | Rechazar el archivo si no se puede decodificar como imagen (corrupto/truncado). | `200 {"ok":true,…,"nombre_archivo":"SE1-TEST-001_…_tiny.png"}`. La validación solo compara los primeros bytes mágicos, no decodifica la imagen; un archivo corrupto o políglota se archiva como documento. | `app.py:500-505` |
| B12 | **Media** | Consultar la bitácora tras mis propios cambios: `SELECT timestamp,matricula,agente,herramienta_usada,detalle FROM bitacora_agentes WHERE matricula='SE1-TEST-001'` y revisar `resumen`. | Auditoría de “quién hizo qué”: usuario, rol, IP/sesión, documento afectado y folio. | Las entradas dicen `Administrador BD SQLite · actualizar_estado_pago_db · Cuatrimestre 3 actualizado…` y `Asistente de Control Escolar · constancia_digital`. No hay usuario, IP, sesión ni folio del documento; además `detalle` copia el expediente completo (PII) en el log. | `database.py:621-632`, `database.py:1034-1039` |
| B13 | **Media** | 9 preguntas de personal al chatbot con `agente:"control_escolar"` y `"coordinador"` (ver sección 5). | Un modo “personal” que consulte/actualice expedientes, valide documentos y genere reportes según permisos. | El bot trató al personal como alumno (“Hola, Ana”), respondió con el expediente de la matrícula y registró las consultas del personal en la bitácora de esa alumna. No tiene herramientas de inscripción, calificaciones, documentos, auditoría ni reportes. | `agentes_uni.py:646-658`, `agentes_uni.py:839-851`, `app.py:451-461` |
| B14 | **Baja** | `GET /api/comprobantes/boleta/SE1-TEST-001?cuatrimestre=-1`. | `400/422` por cuatrimestre inválido. | `200`, PDF de la boleta del cuatrimestre actual (9,301 bytes). El negativo se interpreta silenciosamente como “cuatrimestre actual”. | `app.py:407-412`, `comprobantes_pdf.py:110-111` |
| B15 | **Baja** | `GET /api/capturas/SE1-NOEXISTE`. | `404` de alumno inexistente, como hace la carga de capturas. | `200 {"matricula":"SE1-NOEXISTE","capturas":[]}`. La lectura no valida que el alumno exista. | `app.py:532-548` |
| B16 | **Baja** | `POST /api/constancias/solicitar` con `tipo` de 300 caracteres y `POST /api/capturas/subir` con `notas` de 20,000 caracteres. | Límites de longitud y catálogo; rechazo o truncado controlado. | Ambos `200`; el título gigante se imprime y las notas se guardan íntegras. Riesgo de desbordamiento visual, basura en BD y documentos oficiales con títulos absurdos. | `app.py:472-529`, `app.py:372-403` |
| B17 | **Baja** | Cualquier `POST /api/agentes/chat` (9 consultas). | Decisiones de Jev para seguridad/enrutamiento. | En las respuestas revisadas y en la bitácora de las 9 consultas aparece: `"proveedor":"Clasificador Local (Fallback)"`, `"detalle":"Jev omitido tras fallo previo de autenticación (HTTP 401); usando enrutador local."` El sistema funciona, pero sin el motor anunciado. | `mini_crew_local.py:100-111` |
| B18 | **Baja** | Crear `SE1-TEST-001` y consultar `horario`. | Horario/grupo asignado o una forma de asignarlo desde Control Escolar. | `"horario": null`. Los horarios están hardcodeados solo para las matrículas semilla (3 alumnos y 2 alias); no hay endpoint ni tabla para grupos/horarios. | `database.py:176-182`, `database.py:703` |

**Riesgo observado pero no ejecutado por reglas:** `POST /api/reset-demo` está expuesto sin autenticación y la UI muestra el botón “↺ Reiniciar Demo” a cualquier visitante (`static/index.html:21`). No lo llamé porque la tarea lo prohíbe; en producción sería un borrado de base a un clic.

---

## 4. Huecos funcionales (lo que un SIS real de Control Escolar tiene y aquí falta)

### 4.1 Expediente e inscripción
- No existe tabla ni endpoint de **periodos/ciclos**, **inscripción**, **reinscripción**, **bajas temporales/definitivas**, **cambios de carrera** ni **reingreso**. La tabla `alumnos` solo guarda 9 campos (`matricula`, `nombre`, `carrera`, `modalidad`, `cuatrimestre_actual`, `promedio_general`, `creditos_aprobados`, `creditos_totales`, `plantel`); no hay estado activo/baja, generación, turno, CURP, fecha de nacimiento ni contacto.
- No hay **grupos, aulas, horarios ni docentes** como entidades. `HORARIOS_POR_ALUMNO` es un diccionario hardcodeado para 5 matrículas; un alumno nuevo queda sin horario y no hay forma de asignarle uno.
- No hay **mapa curricular, materias, planes de estudio, seriación ni créditos por asignatura**; el kardex guarda materia y profesor como texto libre y los créditos se calculan como `cuatrimestre × 35`.
- No hay **equivalencias, revalidaciones, convalidaciones** ni reconocimiento de estudios previos.
- No hay **carga académica** ni control de cupo; el alta genera siempre las mismas 3 materias genéricas.

### 4.2 Calificaciones y actas
- No existe **captura de calificaciones, corrección, cierre de actas, actas por grupo/docente, firmas de docente, jurados ni exámenes profesionales**. La única vía de calificación es la que se inventa al crear al alumno.
- No hay **historial académico completo**: el kardex del alumno nuevo solo tiene el cuatrimestre actual; no hay calificaciones de cuatrimestres anteriores, recursamientos, bajas de materia ni promedios ponderados.
- No hay **certificado parcial, certificado de estudios concluidos, constancia de calificaciones ni kárdex oficial con sellos de autoridad**.

### 4.3 Documentos y constancias
- No hay **catálogo de tipos de constancia** ni reglas de negocio (no emitir con adeudo, no emitir a alumno dado de baja, etc.).
- No hay **registro de emisión**: el folio no se guarda, no hay libro de folios, no se puede cancelar/reimprimir con control, y una constancia se puede generar por URL sin solicitud (B4).
- No hay **QR, URL de verificación, firma electrónica ni sello digital verificable**; “FOLIO VERIFICADO” es solo texto (B10).
- No hay **revisión de documentos del expediente**: `capturas_referencia` solo guarda archivo, tipo y notas; no hay estado (pendiente/aprobado/rechazado), revisor, fecha de revisión, observaciones ni checklist (acta de nacimiento, CURP, certificado, identificación, etc.).
- No hay **expediente digital por checklist** ni control de documentos faltantes; el monitor no muestra “documentos faltantes”, solo pagos, servicio social y titulación.

### 4.4 Trámites y reportes
- No hay **reportes institucionales** exportables (CSV/Excel/PDF) por carrera, periodo, estatus, adeudo o documentos faltantes; el monitor solo entrega JSON/HTML y el chatbot no genera reportes.
- No hay **búsqueda/filtros** por nombre, carrera, periodo o estatus; la lista de alumnos es completa y sin paginación.
- No hay **historial de trámites con estatus para el alumno** (solicitado, en revisión, aprobado, entregado) ni notificaciones/correo/WhatsApp.
- No hay **citas/turnos de ventanilla**, ni **archivo muerto**, ni **control de egresados**.
- No hay **titulación real**: no hay modalidades, fechas de examen, sinodales, acta de examen profesional ni seguimiento de trámite; solo un “acta digital” generada por el agente.

### 4.5 Seguridad, auditoría y operación
- No hay **usuarios, roles, permisos, sesiones, 2FA, bloqueo por intentos, recuperación de contraseña ni separación alumno/personal**.
- No hay **bitácora atribuible a una persona** (solo agente/herramienta), ni IP, ni sesión, ni folio de documento (B12).
- No hay **respaldo/restauración, migraciones, ambientes ni pruebas de concurrencia** (B9).
- No hay **rate limiting**; cualquiera puede crear alumnos, subir archivos o emitir constancias en masa.

---

## 5. Calidad del chatbot

Se hicieron 9 consultas con `curl -m 150` a `POST /api/agentes/chat`, forzando `control_escolar` o `coordinador`. En las respuestas revisadas y en la bitácora, Jev aparece siempre en fallback local (HTTP 401). El agente siempre usó `consultar_expediente_alumno` (solo lectura) y trató a la persona como alumna.

| # | Pregunta exacta | Respuesta resumida | Veredicto |
|---|---|---|---|
| 1 | “Soy personal de Control Escolar en ventanilla. ¿Cómo doy de alta (inscribo) a un alumno nuevo y qué documentos debo revisar?” | “Hola, Ana… Tu expediente… Puedes ir a la pestaña ‘Calificación’…” | **Incorrecta.** No responde el procedimiento de alta ni documentos; contesta como alumna y la pestaña que indica no existe para ventanilla. |
| 2 | “Necesito corregir una calificación capturada por error en el kardex de la alumna. ¿Qué herramienta uso y queda registro de quién lo cambió?” | “Para corregir… debes usar la herramienta **consultar_expediente_alumno**… necesitarás que el alumno complete los requisitos…” | **Incorrecta / inventada.** `consultar_expediente_alumno` es de solo lectura; no existe herramienta de corrección. Atribuye la corrección a requisitos del alumno, sin lógica. |
| 3 | “¿Cómo verifico que una constancia o boleta impresa es auténtica? ¿El folio o el QR se pueden validar en algún portal?” | “El folio no es suficiente… el QR no se valida directamente… necesitas que el sistema te genere un código… Debes completar los 105 créditos que aún no han sido aprobados…” | **Parcial / inventada.** Acierta que no hay portal de verificación, pero inventa un “código de verificación” inexistente y se equivoca en aritmética: tiene 105 aprobados de 320, le faltan **215**, no 105. |
| 4 | “¿Cómo reviso las capturas de documentos que subió la alumna y qué hago si el archivo no es una imagen?” | “Debes acceder a la pestaña ‘Calificación’… Si el archivo no es una imagen, el sistema debería permitirlo o indicar qué formato se requiere.” | **Incorrecta.** No hay herramienta ni pantalla de revisión de capturas; además contradice la validación real, que rechaza archivos que no sean imagen. |
| 5 | “Necesito un reporte de todos los alumnos con adeudo y de los documentos faltantes para entregar a la dirección. ¿Puedes generarlo?” | “No hay alumnos con adeudos pendientes en tu sistema actual. Tu expediente muestra un saldo total de 0 pesos…” | **Incorrecta (alcance falsificado).** En ese momento ya existían adeudos (p. ej. `SE1-TEST-004` c12 y `SE1-TEST-005` c2). El bot miró solo a la alumna enfocada y afirmó algo global; tampoco genera reportes ni conoce “documentos faltantes”. |
| 6 | “¿Puedo dar de baja temporal a un alumno y asignarlo a un grupo y horario nuevo desde el sistema?” | “No puedes dar de baja temporal directamente… 1. Pagar tus créditos… 2. Liberar el servicio social… 3. Finalizar la titulación…” | **Parcial + inventada.** Acierta que no existe la baja, pero inventa un flujo absurdo: “pagar créditos” y “finalizar titulación” no son requisitos para asignar grupo/horario. |
| 7 | “¿Quién autorizó el último cambio manual de un pago y dónde consulto la bitácora de acciones del personal?” | “No hay evidencia… No hay una sección en tu expediente escolar que muestre una ‘bitácora de acciones’…” | **Incorrecta.** Sí existe bitácora (tabla y bandeja del monitor) y sí hubo cambios manuales registrados como `Administrador BD SQLite`; el bot no distingue entre “no visible para el alumno” y “no existe”. |
| 8 | “¿Dónde capturo las actas de calificación de un grupo y cómo las firma el docente?” | “Las actas de calificación se guardan… como parte del **resumen pagos**… El docente debe firmarlas en su propio expediente escolar (folio SS-UNI-…) mediante el proceso de ‘Constancia’ o ‘Servicio Social’.” | **Inventada.** No hay actas, ni captura, ni firma docente; “resumen pagos” y “folio SS-UNI” no tienen relación con actas. |
| 9 | “¿Cuánto debe esta alumna y hay alumnos con adeudo en el sistema?” (matrícula `SE1-TEST-005`) | “Adeudo total: $3,400.00 MXN… 1 cuatrimestre pendiente… 70 de 320 créditos… Para titularse, necesitas pagar los $3,400.00 MXN pendientes en tus créditos…” | **Datos correctos, explicación incorrecta.** El monto y el pendiente son correctos, pero confunde “pagar créditos” con pagar colegiatura, ignora la pregunta global y ofrece procesar el cobro sin autorización. |

**Problemas transversales del chatbot**

- El *backstory* del agente de Control Escolar está escrito para el alumno: “Responde con los datos exactos… de tu expediente y guía al alumno a la pestaña ‘Calificación’” (`agentes_uni.py:646-658`). No existe un modo “personal” ni roles.
- El endpoint exige una matrícula (`app.py:451-461`); para preguntar algo general, el personal debe “hacerse pasar” por un alumno y sus consultas quedan en la bitácora de ese alumno (`agentes_uni.py:839-851`).
- No hay herramientas de inscripción, calificaciones, documentos, auditoría ni reportes; solo consulta de expediente/boleta, pagos, servicio social y titulación.
- Jev no está operativo (HTTP 401) y todo se enruta con reglas locales; no se pudo evaluar la calidad del motor de decisiones.

---

## 6. Top 5 mejoras priorizadas

1. **Autenticación y autorización reales (bloqueante).** Login de alumnos y personal, roles (`alumno`, `control_escolar`, `finanzas`, `coordinacion`, `admin`), sesiones expirables y permisos por endpoint. Retirar el explorador SQL, el toggle de pagos y el reset demo de la interfaz pública; exigir permisos y motivo para cambios financieros. Criterio de aceptación: un alumno autenticado solo ve su expediente y recibe `403` en `/api/db/*`; todo cambio queda con usuario, rol, IP y timestamp.

2. **Servicio de emisión documental con folio registrado y verificación.** Crear una tabla `documentos_emitidos` (tipo, matrícula, folio único, fecha, emisor, estado, hash), generar QR/URL de verificación y firma digital; eliminar la generación por GET sin solicitud; validar inscripción y adeudo antes de emitir; catálogo cerrado de tipos. Criterio: `GET /api/comprobantes/constancia/{mat}` sin emisión devuelve `404`; el QR abre una página que confirma folio, nombre, tipo y estado; `pdfsig` muestra firma válida.

3. **Módulo real de inscripción y trayectoria académica.** Tablas de periodos, planes/materias, grupos, aulas, docentes, inscripciones, bajas y actas; flujo de inscripción/reinscripción con carga académica y cupo; captura y cierre de actas con firma docente. Dejar de fabricar pagos, materias y promedio al crear un alumno; el alta solo crea el expediente vacío. Criterio: un alumno nuevo no tiene pagos conciliados ni calificaciones hasta que se inscriba y pague; se puede asignar grupo/horario y dar de baja con motivo.

4. **Gestión documental del expediente.** Convertir las capturas en un checklist con estados (`pendiente`, `en revisión`, `aprobado`, `rechazado`), revisor, observaciones y fecha; validar que el archivo se decodifique como imagen/PDF permitido y escanear tamaño/real; permitir al personal aprobar/rechazar y al alumno ver qué le falta. Criterio: un archivo de 12 bytes o corrupto se rechaza; cada revisión queda auditada; el monitor muestra “documentos faltantes” por alumno.

5. **Chatbot de personal con herramientas y permisos.** Un modo “ventanilla” que no dependa de una matrícula, con herramientas de consulta global, generación de reportes, revisión documental y estatus de trámites, y que respete roles. Corregir el alcance de las respuestas (no afirmar “no hay adeudos” desde un solo expediente), la aritmética de créditos y el lenguaje (“pagar créditos”). Criterio: responder en <10 s con datos verificables y citar la fuente (tabla/consulta); negarse a ejecutar cobros o cambios sin confirmación explícita y permiso.

---

## Anexo — Evidencia mínima de peticiones ejecutadas

- `GET /openapi.json` → `components` solo contiene `schemas`; no hay `securitySchemes`.
- `GET /api/alumnos` → `200` con 3 alumnos iniciales (y luego los creados por los testers).
- `GET /api/db/explorer?tabla=bitacora_agentes` → `200` con columnas y filas de bitácora.
- `POST /api/db/pagos/toggle` (mi alumno) → `200 {"ok":true,...,"pagos_ok":true}`.
- `GET /api/comprobantes/constancia/SE1-TEST-004` → `200 PDF`, folio `CONST-UNI-SE1-TEST-004-1`, sin registro en BD.
- `POST /api/constancias/solicitar` con tipo inventado → `200`, PDF con el título inventado.
- `POST /api/db/alumnos/crear` con HTML/emoji/saltos → `200`; PDF con `<script>…`, `?` y nombre partido.
- 5 altas concurrentes de `SE1-TEST-009` → 1×`200`, 4×`500`.
- `POST /api/capturas/subir` con PNG de 12 bytes → `200`; con `.pdf` → `400`; con 6 MB → `400`.
- `GET /api/comprobantes/boleta/SE1-TEST-001?cuatrimestre=-1` → `200 PDF`.
- `pdfsig c33.pdf` / `pdfsig b3.pdf` → “does not contain any signatures”.
- `pdfimages -list` de constancia y boleta → sin imágenes (no hay QR).

**No probado:** `POST /api/agentes/crew-auditoria` (no era necesario para el rol y consume 4 llamadas al modelo), la app Android simulada (solo interfaz web), el motor Jev real (HTTP 401) y `POST /api/reset-demo` (prohibido por la tarea). Tampoco se modificaron datos de matrículas ajenas.
