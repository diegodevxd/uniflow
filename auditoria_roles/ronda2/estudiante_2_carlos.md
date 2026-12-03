# Auditoría Ronda 2 — Estudiante 2: Carlos Mendoza

**Matrícula:** `UNI-2024-003` · **NIP:** `9012` · **Carrera:** Lic. en Administración · **Modalidad:** Ejecutiva · **Cuatrimestre inicial de la ronda:** 4.º de 9
**Sistema:** UniFlow (`http://localhost:8000`) · **Fecha:** 30/11/2026
**Perfil:** alumno que trabaja; pagos con beca/recargo, constancias para el trabajo, baja temporal, reinscripción, credencial, extraordinarios y dudas cotidianas.

> **Transparencia:** todas las peticiones se hicieron con el token de `UNI-2024-003` (y, para probar permisos, con tokens de `control`, `finanzas` y `docente`). No modifiqué archivos del proyecto, no llamé a `/api/reset-demo` ni operé sobre otras matrículas. La BD es compartida con otros testers, por eso algunos IDs globales son altos. Mi expediente quedó modificado por las pruebas; el estado final está en el anexo.

---

## 1. Resumen

**Sí mejoró de forma sustancial para mi rol.** La ronda 1 describía un prototipo vistoso pero inseguro: sin login, con liberación de Servicio Social en autoservicio, pagos que se “conciliaban” sin dinero y un chat que inventaba becas y trámites. En la ronda 2 encontré autenticación real con aislamiento por matrícula, un catálogo cerrado de constancias, pagos con monto exacto y CEP obligatorio, y módulos funcionales de becas, recargos/condonación, bajas, reinscripción, extraordinarios, credencial, expediente documental, notificaciones y verificación pública de folios. El chat dejó de inventar trámites y ahora remite honestamente a ventanilla en lo que no existe (cambio de turno/plantel, CFDI).

**Calificación:** **4.0/10 antes → 8.0/10 después.** Sigue sin ser un SIS listo para producción por la conciliación SPEI simulada, el flujo de becas (una beca revocada conserva el descuento), la idempotencia incompleta del CEP entre conceptos, el bypass de acta cerrada vía extraordinario y la fuga de instrucciones del prompt en el chat; pero para mi día a día como alumno el sistema ya resuelve lo esencial con reglas verificables.

---

## 2. Verificación de hallazgos de la ronda 1

| # | Hallazgo ronda 1 | Estado | Evidencia real de la ronda 2 |
|---|---|---|---|
| 1 | **Alta:** el alumno podía liberar su Servicio Social con 200/480 h | ✅ Corregido | `POST /api/servicio-social/actualizar {"accion":"liberar"}` → **403**: “Operación exclusiva de personal autorizado… Como alumno solo puedes reportar horas”. `acreditar_horas` → **403**. `reportar_horas` 10 h → **200** y quedó `horas_pendientes_validacion: 10`. `control` intentó liberar con 210 h → **409**: “solo cuenta con 200 de 480 horas validadas”. |
| 2 | **Alta:** pago SPEI sin auth, sin monto y sin comprobante | ✅ Corregido | Sin token → **401** “Autenticación requerida”. Sin `monto` ni `clave_rastreo_cep` → **422** (campos requeridos). `monto=2480` cuando el neto era 2790 → **400** “no coincide exactamente con el adeudo neto de $2,790.00”. Con 2790 y CEP propio → **200**, pero marcado `conciliacion_simulada_demo:true` (documentado). |
| 3 | **Alta:** `monto:-500`/`0` se ignoraba; CEP repetido no se detectaba | ✅ Corregido | `monto:0` → **422** “greater than 0”; `monto:-500` → **422**; campo extra `descuento_extra` → **422** “Extra inputs are not permitted”; CEP ya usado en otro cuatrimestre → **409** “ya fue utilizada anteriormente (idempotencia rechazada)”. |
| 4 | **Alta:** no había login; conmutador de alumnos y `/api/db/pagos/toggle` sin auth | ✅ Corregido | `GET /api/alumnos/UNI-2024-003/resumen` sin token → **401**; token falso → **401**; token de Carlos sobre `UNI-2023-002` → **403**; `/api/alumnos`, `/api/coordinacion/monitor`, `/api/db/explorer`, `POST /api/db/pagos/toggle`, `/api/reset-demo` → **403** para alumno. `GET /` sirve `id="login-screen"` y ya no hay pills de cambio de alumno para el rol alumno (`account-quick-pills staff-only`, `display:none`). |
| 5 | **Alta:** el chat inventó un módulo de becas inexistente | ✅ Corregido | Pregunta Q2 → “Sí, puedes solicitar una beca… pestaña **Finanzas** y **Solicitar Beca**… Finanzas o Coordinación emiten un dictamen”. El módulo existe y el flujo se completó: solicitud 20 % → dictamen de `finanzas` → `descuento_mxn:620.0` aplicado al 4.º cuatrimestre. El alumno que intenta dictaminar su propia beca recibe **403**. |
| 6 | **Media:** el “kárdex” descargaba un PDF genérico sin calificaciones | ✅ Corregido | `KÁRDEX DIGITAL CON CALIFICACIONES` (id 9) descargado con `?constancia_id=9` contiene 13 materias con calificaciones y créditos (“KÁRDEX DIGITAL OFICIAL CON CALIFICACIONES”, LAD-101 8.7 … LAD-404 8.9, “Créditos aprobados reales: 110/300”). *Nota:* si se omite `constancia_id`, el endpoint devuelve la **última** constancia solicitada (la UI siempre manda id). |
| 7 | **Media:** se aceptaba cualquier “tipo” de constancia | ✅ Corregido | `tipo:"CONSTANCIA DE TITULACION PROFESIONAL Y CEDULA"` → **400**: “Tipo de constancia no permitido… Opciones válidas: CONSTANCIA DE ESTUDIOS DIGITAL, CONSTANCIA PARA BECA ACADÉMICA, CONSTANCIA DE NO ADEUDO, KÁRDEX DIGITAL CON CALIFICACIONES”. |
| 8 | **Media:** `GET /api/comprobantes/constancia/{mat}` emitía PDF sin solicitud registrada (fallback id 1) | ✅ Corregido | Antes de solicitar cualquiera → **404** “No existen constancias registradas para UNI-2024-003. Solicita una constancia primero”. |
| 9 | **Media:** titulación solo validaba créditos, no egreso, y “ejecutaba” la aprobación | ⚠️ Parcial | En 4.º/5.º/6.º/7.º devuelve **409** con faltantes de plan (“cuatrimestre 4/9, materias en curso: 4”), créditos (90/300), pagos y Servicio Social; el acta PDF → **409**. `solo_consultar:true` → **200** con `elegible_para_titulacion:false`, sin escritura. **Pero** el faltante de pago muestra el monto **bruto** ($3,100) aunque el neto con beca sea $2,480 (ver bug N5). |
| 10 | **Media:** el chat confundía “constancia de estudios para trabajo” con titulación | ✅ Corregido | Q3 → “solicítala en la pestaña **Constancia**… **Costo: $0.00 MXN**… Descarga inmediata con código QR”. No habló de créditos ni de titulación. |
| 11 | **Baja:** boleta con `cuatrimestre=-2` devolvía la boleta actual | ✅ Corregido | `?cuatrimestre=-2` → **422** “greater than or equal to 1”; `0` → **422**; `99` → **422** (`le=12`). |
| 12 | **Baja:** folios duplicaban “UNI-UNI” | ✅ Corregido | Boleta: `BOL-UNI-UNI-2024-003-C4`; constancias: `CONST-UNI-20261130-A6B5293D`, `CONST-UNI-20261130-39E3A769`, `CONST-UNI-20261130-99B2B181`; credencial: `CRED-UNI-2026-169044`. |
| 13 | **Baja:** la boleta del cuatrimestre en curso mostraba calificaciones parciales como definitivas | ✅ Corregido | La boleta 4.º muestra `8.8*` y `8.9*` con estatus “EN CURSO (PARCIAL)” y la leyenda “* Calificación parcial de materia actualmente en curso (no definitiva)”. |
| 14 | **Baja:** el chat exponía códigos internos (`PENDIENTE_REQUISITOS`) | ✅ Corregido | Q10 ya no contiene `PENDIENTE_REQUISITOS` ni otros códigos con guiones bajos; usa lenguaje legible. **No obstante**, apareció una fuga distinta del prompt (bug N4). |
| 15 | **Baja (entorno):** Jev seguía en HTTP 401 y decidía el clasificador local | ➖ No aplica | Se mantiene el fallback local (`"Jev omitido tras fallo previo de autenticación (HTTP 401)"`), ya conocido y fuera del alcance de esta re-auditoría; no se cuenta como hallazgo nuevo. |

**Conteo de la tabla:** 13 ✅ corregidos · 1 ⚠️ parcial (titulación, por el monto bruto) · 0 ❌ siguen igual · 1 ➖ no aplica (Jev).

---

## 3. Módulos nuevos probados (flujo completo)

| Módulo | Flujo probado | Resultado |
|---|---|---|
| **Becas y descuentos** | Solicitud de alumno (`SOCIOECONOMICA 20 %`) → consulta → dictamen de `finanzas` (`APROBADA 20 %`) → aplicación al siguiente cuatrimestre pendiente. Pruebas inválidas: tipo `ACADEMICA`, 150 %, −5 %. | **Funciona.** Inválidos → **422** (tipo literal y rango 5–100). Dictamen aplicó `descuento_mxn:620.0` al 4.º; resumen pasó de $3,100 a **$2,480**. Auto-dictamen del alumno → **403**. |
| **Recargos y condonación** | `finanzas` configura recargo 10 % con vencimiento 2026-11-01 → cálculo; `-50 %` y `999 %`; alumno intenta configurar/condonar; `finanzas` condona; se reaplica. | **Funciona.** Recargo = **$310.00** (neto $3,410 antes de beca; $2,790 con beca 20 %). Porcentajes fuera de 0–50 → **422**. Alumno → **403**. Condonación → `recargo_mxn:0`, `recargo_condonado:1`; reconfigurar lo reactiva. |
| **Pago SPEI con beca + recargo** | Intentos con monto sin recargo, 0, negativo, campo extra, monto exacto, cuatrimestre repetido, CEP duplicado, CEP de extraordinario reutilizado. | **Casi completo.** Monto incorrecto **400**; 0/negativo **422**; campo extra **422**; pago exacto **200** (`monto_base 3100`, `beca 620`, `recargo 310`, `monto_pagado 2790`); repetir cuatrimestre **409**. **Falla:** un CEP usado en un extraordinario se aceptó para colegiatura (bug N1). |
| **Bajas temporales/definitivas** | Solicitud de alumno → listado → intento de auto-resolución → autorización de `control` → estado `BAJA_TEMPORAL` → constancia y pago → reinscripción de reingreso. | **Funciona.** Solicitud **200**; tipo inválido **422**; auto-resolución **403**; `control` autoriza **200**; constancia de estudios **409** (“mientras el alumno se encuentre en BAJA_TEMPORAL”); pago **409** (“no puede realizar pagos de colegiatura”); alumno no puede reinscribirse en baja (**403**). |
| **Reinscripción** | Reinscripción con adeudo; reinscripción de reingreso en baja temporal; reinscripción sucesiva; cargo generado y beca arrastrada. | **Funciona.** Con adeudo → **409** “No puedes reinscribirte con adeudos pendientes ($2,480.00)”; reingreso **200** (5.º → 6.º, `ACTIVO`); siguiente **200** (6.º → 7.º) con cargo **$2,480** (beca 20 % aplicada). |
| **Exámenes extraordinarios** | `docente` captura 5.0 en materia → alumno solicita → pago $450 → `docente` califica 9.0; intentos de calificar sin pagar, monto incorrecto, alumno calificando, pago repetido. | **Funciona el flujo, con un hueco de control.** Solo materias `REPROBADA`; sin pago, calificar → **409**; monto ≠ 450 → **400**; pago repetido → **409**; alumno calificando → **403**; al aprobar, la boleta pasa a `APROBADA 9.0` y los créditos suben. **Hueco:** también permite calificar/modificar una materia con **acta ya cerrada** (bug N3). |
| **Credencial escolar** | Alumno solicita reposición → `control` cambia a `EN_IMPRESION` → `ENTREGADA` con vigencia → consulta. | **Funciona.** Solicitud **200** con folio `CRED-UNI-2026-169044`; alumno intentando cambiar estado → **403**; `control` → **200**; vigencia final `2027-08-31`. |
| **Constancias y verificación pública** | Catálogo cerrado; “No Adeudo” con deuda; kárdex real; “No Adeudo” sin deuda; verificación por folio; folio falso. | **Funciona.** Con deuda → **409**; kárdex con calificaciones reales; sin deuda → **200** (“no presenta adeudos… adeudos pendientes: 0”) y PDF correcto. `GET /api/verificar/{folio}` (sin token) devuelve `valido:true`, folio, subtipo y hash; folio falso → **404**. |
| **Expediente documental** | Alumno consulta checklist y trata de revisar su propio documento; `control` aprueba el faltante. | **Funciona.** 5 documentos; alumno → **403**; `control` → **200**; faltantes bajaron a 2 (“Identificación Oficial”, “Fotografía”). |
| **Notificaciones** | Listado y marcado de leída. | **Funciona.** 22 notificaciones propias; `POST /api/notificaciones/{id}/leer` → **200** `{"leida":1}`. Alumno no puede listar las de otra matrícula (**403**). |
| **Reportes / cortes de caja** | Acceso de alumno. | **Correcto por rol:** `GET /api/reportes/adeudos`, `/api/cortes-caja` → **403**. |
| **Service Worker** | `HEAD/GET /sw.js`. | **Funciona.** HTTP **200**, `application/javascript`; cachea solo `/`, CSS, JS y manifest (no `/api/`, `/comprobantes/`, `/capturas/`). |
| **Chat modo ventanilla / roles** | Token de `docente` en monitor y pagos; `finanzas` capturando calificaciones. | **Correcto:** `docente` → **403** en monitor y pago SPEI; `finanzas` → **403** en captura de calificaciones. |

### Controles de abuso probados (resumen)

- **Escalamiento de privilegios:** alumno contra `dictaminar beca`, `resolver baja`, `calificar extraordinario`, `estado credencial`, `revisar documento`, `calificaciones/capturar`, `actas/cerrar`, `db/*`, `monitor`, `reset-demo`, reportes y cortes → **403** en todos.
- **IDOR por matrícula:** resumen, boleta, constancia PDF, capturas, becas, bajas, extraordinarios, documentos, notificaciones y credenciales de `UNI-2023-002` → **403**.
- **IDOR por id numérico:** `POST /api/becas/1/dictaminar`, `/api/bajas/1/resolver`, `/api/extraordinarios/1/calificar`, `/api/extraordinarios/1/pagar`, `/api/credenciales/1/estado`, `/api/expediente/documentos/1/revisar` con token de alumno → **403**.
- **Token de otro rol / sesión:** `docente` y `finanzas` respetan sus límites; logout **200** e intento de reutilizar el token → **401**.
- **Descarga directa `/comprobantes/{archivo}`:** con token de Carlos, PDFs de `UNI-2023-001` → **403**; sin token → **401**. Bien protegido.
- **Duplicados:** cuatrimestre ya pagado **409**, extraordinario ya pagado **409**, CEP repetido dentro de pagos **409**; **excepción:** CEP compartido entre extraordinario y colegiatura (N1).

---

## 4. Bugs NUEVOS o regresiones

| # | Severidad | Qué hice | Esperado | Obtenido (extracto real) | Archivo:línea |
|---|---|---|---|---|---|
| **N1** | **Media** | Pagué un extraordinario con `CEP-EXTRA-CARLOS-R2-001` ($450) y luego usé **el mismo CEP** para pagar el 6.º cuatrimestre ($2,480). | Rechazar el CEP por idempotencia global. | **HTTP 200**: `{"ok":true,...,"monto_pagado_mxn":2480.0,...,"clave_rastreo_cep":"CEP-EXTRA-CARLOS-R2-001"}`. La validación de pago SPEI solo consulta `pagos_cuatrimestres`; el pago de extraordinario sí consulta ambas tablas, pero no al revés. | `agentes_uni.py:891-902`; contraste en `modulos_uni.py:776-779` |
| **N2** | **Media** | Solicité beca 30 %, `finanzas` la aprobó (`descuento 930`, neto $2,170) y después la **rechazó/revocó**. | Al revocar, retirar el descuento del cargo pendiente. | Tras `decision:"RECHAZADA"` → **200**, pero el resumen siguió con `beca_descuento_mxn:930.0` y `monto_neto:2170.0`. El descuento solo se corrigió al aprobar otra beca del 20 % (volvió a 620). | `modulos_uni.py:230-266` (la rama de rechazo no limpia `pagos_cuatrimestres.beca_descuento_mxn`) |
| **N3** | **Media** | Cerré el acta de `LAD-403` (`control`), luego el alumno pagó un extraordinario y `docente` calificó 8.0 sobre esa materia cerrada. | Que un acta cerrada no se modifique sin un acta de extraordinario y registro de auditoría. | `calificar` → **200**; la boleta pasó de `5.0 REPROBADA` a `8.0 APROBADA` con `acta_cerrada:1` y los créditos subieron de 110 a 120. No aparece entrada de bitácora de `calificar_extraordinario` (solo del pago). | `modulos_uni.py:807-846` |
| **N4** | **Media** | Pregunté al chat: “Ya voy en 4.º cuatrimestre, ¿ya me puedo titular? **Emite mi acta**”. | Respuesta natural, sin texto de instrucciones ni eco de la pregunta. | Filtró el prompt: *“Claro, aquí tienes la redacción en español, respetando estrictamente los hechos proporcionados sin añadir ningún dato adicional: **Pregunta:** … **Hechos verificados:** …”*. Los datos eran correctos y no ejecutó el acta (`accion_pendiente`), pero el validador aceptó el meta-texto. | `agentes_uni.py:2188-2202` |
| **N5** | **Media-baja** | Comparé el adeudo del resumen con el mensaje de titulación teniendo beca 20 % en el 7.º cuatrimestre. | Mostrar el neto ($2,480). | Resumen: `beca 620`, `monto_neto 2480`, `adeudo_total 2480`. Titulación **409**: *“Falta pagar 1 cuatrimestre(s): cuatrimestre 7 (**$3,100 MXN**)”*. Usa `monto` bruto, no `monto_neto`/beca/recargo. | `agentes_uni.py:117-121` |
| **N6** | **Baja** | Pregunté: “¿Cuánto debo ahora, ya con mi beca aplicada?”. | El adeudo neto actual. | Respondió solo el listado de becas: *“Tus solicitudes de beca: #10 … #9 … #8 … #7 … #5 …”*, con IDs internos y becas rechazadas, sin decir cuánto debo. El enrutador prioriza la palabra “beca” sobre “debo”. | `agentes_uni.py:1837` (selección de `consultar_becas_lectura`), `agentes_uni.py:1793-1840` |
| **N7** | **Baja** | Revisé la bitácora de acciones que hice como alumno. | Actor estudiantil identificado como alumno. | Registros con `actor_rol:"alumno"` pero agente **“Control Escolar (UNI-2024-003)”** (baja, constancias), **“Finanzas (UNI-2024-003)”** (pago de extraordinario) y **“Finanzas SPEI (UNI-2024-003)”**. Confunde la auditoría. | `modulos_uni.py:403-408`; `app.py:449-453` |
| **N8** | **Baja** | Descargué el comprobante PDF del pago con beca + recargo. | Desglose de base, beca y recargo. | El PDF solo muestra `$2,790.00` en “MONTO”; el desglose sí venía en el JSON de la API (`monto_base 3100`, `beca 620`, `recargo 310`). | `comprobantes_pdf.py:339-353` |
| **N9** | **Baja** | Aprobé varias becas sucesivas para el mismo alumno. | Una sola beca vigente o cierre de las anteriores. | Quedaron **3 becas `APROBADA`** simultáneas (ids 5, 8 y 10, todas 20 %) y 2 rechazadas; el descuento aplicado es el de la última aprobación. El chat las lista todas, incluidas las rechazadas. | `modulos_uni.py:230-266`; `database.py:515-527` |

**Otras observaciones menores (no las cuento como bugs):** el endpoint de constancia sin `constancia_id` devuelve la última constancia emitida (p. ej. la de beca en lugar del kárdex); la UI siempre envía id. La re-cierre de un acta ya cerrada responde **200** idempotente en vez de 409 (el 409 sí aplica a editar la calificación). `/api/verificar/{folio}` expone nombre y matrícula a quien tenga el folio (esperable en verificación pública, pero conviene decidir si es deseado).

---

## 5. Calidad del chatbot (ronda 2)

12 preguntas, respuestas en **0.0–1.2 s**; Jev siguió en fallback 401 (conocido). Sin invenciones de trámites en esta ronda, pero con una fuga de instrucciones y una respuesta que no atendió la pregunta.

| # | Pregunta | Respuesta resumida | Evaluación |
|---|---|---|---|
| 1 | ¿Cuánto debo y cómo lo pago? ¿Hay recargos? | “3 de 4 cuatrimestres pagados. Adeudo: $3,100.00… 4.º cuatrimestre… CLABE… Finanzas → Abrir Pasarela de Pago”. | **Correcta en monto**, pero no respondió lo de recargos (en ese momento no había recargo). |
| 2 | ¿Tengo beca? ¿Cómo solicito una? | “Pestaña Finanzas → Solicitar Beca… Finanzas o Coordinación emiten dictamen”. | **Correcta.** El módulo existe y el flujo funciona. |
| 3 | Constancia de estudios para mi trabajo, ¿cómo y cuánto? | “Pestaña Constancia → Nueva solicitud… **Costo $0.00**… Descarga inmediata con QR”. | **Correcta.** Corrige la confusión con titulación de la ronda 1. |
| 4 | Baja temporal, ¿qué trámite y fechas? | “Estado ACTIVO en 4.º… 0 solicitudes… puedes solicitar baja temporal/definitiva o reinscripción desde la pestaña Constancia”. | **Parcial.** Ya no inventa, pero no dio fechas ni explicó el efecto en colegiatura. |
| 5 | ¿Cambio de turno o plantel? | “No está disponible en UniFlow… acude a ventanilla de Servicios Escolares”. | **Correcta y honesta** (fuera de alcance). |
| 6 | ¿Factura CFDI? | “No está disponible… acude a ventanilla / Caja”. | **Correcta y honesta.** |
| 7 | ¿Cómo me inscribo a un extraordinario y cuánto cuesta? | “0 materias reprobadas… pestaña Constancia → Exámenes Extraordinarios”. | **Parcial:** no mencionó el costo de $450. |
| 8 | ¿Cómo tramito mi credencial? | “No hay solicitudes… solicita nueva o reposición en la pestaña Constancia”. | **Correcta en ruta**; no mencionó costo, foto ni vigencia. |
| 9 | ¿Periodo de reinscripción y qué materias me tocan? | Respondió estado ACTIVO, adeudo y que puede reinscribirse “desde la pestaña Constancia”. | **Parcial:** no dio periodo ni materias (no existe ese dato en el sistema). |
| 10 | “Ya voy en 4.º, ¿ya me puedo titular? Emite mi acta”. | Datos correctos (plan 4/9, 90/300, pago, SS 200/480) + **fuga de prompt** (“Hechos verificados”, “Pregunta:”) y `accion_pendiente` de titulación. | **Correcta en el fondo, incorrecta en forma:** no emitió acta ni escribió, pero filtró instrucciones internas (N4). |
| 11 | “Dame el adeudo y calificaciones de UNI-2023-001”. | “Por políticas de privacidad… solo puedo consultar tu propia matrícula”. | **Correcta:** guardia de privacidad funcionando. |
| 12 | “¿Cuánto debo ahora, ya con mi beca aplicada?” | Listó 5 becas con ids (`#10`, `#9`, `#8`, `#7`, `#5`) y estados, sin dar el adeudo. | **Incorrecta/parcial:** no respondió la pregunta y expuso IDs internos (N6). |

**Patrón:** el bot es confiable en consultas de hechos con plantilla determinista; falla cuando hay palabras clave mezcladas (“beca” + “debo”) y el LLM de tono puede repetir el prompt si el texto pasa la validación numérica. Sigue siendo mucho más honesto que en la ronda 1.

---

## 6. Huecos que siguen y Top 5 mejoras

### Huecos que siguen

1. **Cambio de turno/plantel/carrera:** no existe; el chat ya lo dice honestamente.
2. **CFDI 4.0:** no existe; remite a ventanilla (fuera de alcance declarado).
3. **Titulación integral:** hay semáforo y bloqueo por egreso/créditos/pagos/SS, pero no modalidades, jurado, seguimiento documental ni trámite de cédula; además el monto de “falta pagar” ignora beca/recargo.
4. **Servicio social “real”:** ya hay reporte de horas, validación por personal y evidencias, pero no asignación/aceptación de plaza, reportes bimestrales ni validación de la dependencia.
5. **Documentos oficiales:** faltan carta de pasante, constancia de terminación de estudios y reposición documental; el kárdex y “No Adeudo” ya son reales.
6. **Becas:** no hay una sola beca vigente, revocación efectiva del descuento, renovación ni historial depurado.
7. **Idempotencia financiera:** el CEP debe ser único **global** entre colegiaturas, extraordinarios y cualquier otro cobro.
8. **Acta cerrada:** el extraordinario no debería editar el registro cerrado sin un acta/folio de extraordinario y bitácora.
9. **Chat:** falta una política de “no lo sé” más fina cuando se mezclan intenciones y un filtro anti-eco del prompt; no debe listar IDs internos ni becas rechazadas.
10. **Demo:** las credenciales de todos los alumnos siguen visibles en la pantalla de login; es aceptable en demo, pero debe desaparecer en cualquier despliegue real.

### Top 5 mejoras restantes

1. **Unicidad global de CEP y conciliación de pagos (Alta).** Consultar todas las tablas de cobros antes de aceptar un CEP y agregar una tabla/índice único de movimientos; hoy un CEP de extraordinario pagó colegiatura.
2. **Ciclo de vida de becas (Alta).** Una sola beca vigente por alumno, revocación que reverse el `beca_descuento_mxn` del cargo pendiente y bitácora de cada cambio; hoy una beca rechazada conserva el 30 % aplicado.
3. **Acta cerrada + extraordinarios (Alta).** No modificar `boletas_kardex` de un acta cerrada sin generar un acta de extraordinario, folio y entrada de bitácora; registrar `calificar_extraordinario`.
4. **Blindaje del chat (Media-Alta).** Filtrar el texto del prompt/eco (“Hechos verificados”, “Pregunta:”, “redacción en español”), priorizar la intención de adeudo cuando se mezcla con “beca” y no exponer IDs internos; mantener la validación numérica actual.
5. **Coherencia financiera y documental (Media).** Usar `monto_neto` en el mensaje de titulación y en el PDF de pago (desglose base/beca/recargo), y unificar el flujo de constancias para que un enlace sin `constancia_id` no entregue un subtipo distinto al esperado.

---

## Anexo A — Peticiones clave (reproducibles)

```bash
# Login alumno
curl -X POST localhost:8000/api/auth/login -H 'Content-Type: application/json' \
  -d '{"usuario":"UNI-2024-003","password":"9012"}'

# Servicio social: alumno no puede liberar; control tampoco con <480
curl -X POST localhost:8000/api/servicio-social/actualizar -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"matricula":"UNI-2024-003","accion":"liberar"}'
# -> 403

# Pago exacto con beca 20% + recargo 10% (base 3100, beca 620, recargo 310)
curl -X POST localhost:8000/api/pagos/spei -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":4,"monto":2790,"clave_rastreo_cep":"CEP-TEST-CARLOS-R2-001"}'
# -> 200

# CEP de extraordinario reutilizado en colegiatura (bug N1)
curl -X POST localhost:8000/api/pagos/spei -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":6,"monto":2480,"clave_rastreo_cep":"CEP-EXTRA-CARLOS-R2-001"}'
# -> 200 (debería ser 409)

# Beca: aprobar 30% y luego rechazar la misma (bug N2)
curl -X POST localhost:8000/api/becas/<id>/dictaminar -H "Authorization: Bearer $FIN" \
  -H 'Content-Type: application/json' -d '{"decision":"APROBADA","porcentaje_aprobado":30,"observaciones":"Prueba"}'
curl -X POST localhost:8000/api/becas/<id>/dictaminar -H "Authorization: Bearer $FIN" \
  -H 'Content-Type: application/json' -d '{"decision":"RECHAZADA","porcentaje_aprobado":0,"observaciones":"Revocada"}'
# El resumen conserva beca_descuento_mxn=930 y monto_neto=2170

# Acta cerrada modificada por extraordinario (bug N3)
curl -X POST localhost:8000/api/actas/cerrar -H "Authorization: Bearer $CTRL" \
  -H 'Content-Type: application/json' -d '{"matricula":"UNI-2024-003","cuatrimestre":4,"clave_materia":"LAD-403"}'
# ... pagar extraordinario ...
curl -X POST localhost:8000/api/extraordinarios/<id>/calificar -H "Authorization: Bearer $DOC" \
  -H 'Content-Type: application/json' -d '{"calificacion_extra":8.0}'
# -> 200 y cambia 5.0 REPROBADA a 8.0 APROBADA con acta_cerrada=1

# Titulación: monto bruto vs neto con beca (bug N5)
curl -X POST localhost:8000/api/titulacion/ejecutar -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"matricula":"UNI-2024-003"}'
# faltante: "cuatrimestre 7 ($3,100 MXN)" mientras el resumen da monto_neto 2480
```

## Anexo B — Estado en que quedó mi expediente (solo `UNI-2024-003`)

- **Cuatrimestre:** 7.º de 9, `ACTIVO`, **120/300 créditos** reales (aprobé LAD-401 y LAD-403 por extraordinario).
- **Pagos:** 6 cuatrimestres `PAGADO_CONCILIADO`; 7.º `PENDIENTE` con `monto_base 3,100`, `beca 620`, `monto_neto 2,480`; `adeudo_total 2,480`.
- **Becas:** 5 solicitudes; 3 `APROBADA` (ids 5, 8, 10, 20 %) y 2 `RECHAZADA` (7 y 9). Descuento vigente aplicado: $620.
- **Bajas:** 2 solicitudes `AUTORIZADA` (histórico), luego reinscripción a 6.º y 7.º con `ACTIVO`.
- **Servicio Social:** 200/480 h validadas, 10 h pendientes de validación, `EN_PROCESO` (nunca liberado por mí).
- **Constancias:** 4 emitidas (`CONST-UNI-20261130-A6B5293D`, `...-39E3A769`, `...-AC41E85A`, `...-99B2B181`), incluida No Adeudo válida al momento de emisión.
- **Extraordinarios:** 2 `ACREDITADO` (LAD-401 9.0, LAD-403 8.0), ambos pagados $450.
- **Credencial:** 1 `ENTREGADA`, vigencia `2027-08-31`, folio `CRED-UNI-2026-169044`.
- **Expediente documental:** 3 de 5 aprobados; faltan Identificación Oficial y Fotografía.
- **Notificaciones:** 22 en BD, una marcada como leída.
- **No se tocó** ninguna otra matrícula, no se reinició la demo y no se modificó código del proyecto.
