# Auditoría de rol — Estudiante 2: Carlos Mendoza

**Matrícula:** UNI-2024-003 · **Carrera:** Lic. en Administración · **Modalidad:** Ejecutiva · **Cuatrimestre:** 4º
**Sistema auditado:** UniFlow (`http://localhost:8000`) · **Fecha:** 30/11/2026
**Perfil:** alumno que trabaja, con poco tiempo; necesita resolver pagos, boleta, constancia laboral, servicio social y dudas típicas (becas, baja temporal, cambio de turno/plantel, reinscripción, credencial, extraordinarios, recargos).

> **Nota de transparencia:** todas las pruebas se hicieron únicamente sobre `UNI-2024-003`. No se modificó ningún archivo del proyecto, no se llamó a `/api/reset-demo` ni se consultaron/modificaron datos de otras matrículas. Como parte de las pruebas mi expediente quedó con el 4º cuatrimestre pagado, el servicio social liberado y 4 constancias emitidas; el detalle está al final.

---

## 1. Resumen

El sistema **sí le serviría a un alumno como yo para lo esencial**: ver el adeudo, pagar en segundos, descargar boleta y constancia, y consultar horas de servicio social. La información académica y financiera que muestra es consistente y rápida (5–7 ms en la API; 2–8 s en el chat), y los PDFs salen con folio y sello digital. Sin embargo, **no es confiable como SIS real**: no hay autenticación, el alumno puede liberar su propio servicio social y "pagar" sin dinero, y el chatbot inventa trámites que no existen (becas, cambio de turno, baja temporal). Para el 80 % de mi día a día me ahorraría filas; para el 20 % restante (trámites administrativos y confianza documental) me expondría a errores.

---

## 2. Lo que funcionó

- **Consulta de expediente completa y veloz:** `GET /api/alumnos/UNI-2024-003/resumen` devolvió datos, horario, 13 materias, 4 pagos, servicio social y titulación en una sola llamada (`db_latency_ms` 5–7 ms).
- **Pago SPEI claro y con comprobante inmediato:** pagar el 4º cuatrimestre devolvió `ok:true`, `monto_pagado_mxn:3100.0`, CLABE y CEP, y generó `/comprobantes/comprobante_pago_UNI-2024-003_c4.pdf` sin pedir comprobante físico.
- **Validaciones básicas correctas:** cuatrimestre `0` y `-1` → HTTP 422; `13` → 422; cuatrimestre futuro `5`/`12` → HTTP 400 "No existe cargo…"; horas de servicio social `-50` y `999` → 422. Un cuatrimestre ya pagado respondió `ya_estaba_pagado:true` sin duplicar el cobro.
- **Titulación bloqueada correctamente en 4º:** devolvió `ok:false` con faltantes reales ("Créditos incompletos (140/300)"). El PDF generado es un **dictamen** que dice "EN ESPERA DE REQUISITOS PENDIENTES", no un acta falsa.
- **Boletas por cuatrimestre:** la actual (4º), la histórica (1º) y el kárdex general descargan en PDF; cuatrimestres sin materias (5, 99) devuelven 404 con mensaje claro.
- **Constancias digitales $0 e inmediatas:** se emiten con folio y PDF descargable en un solo POST.
- **Manejo de errores de matrícula inexistente:** resumen, boleta, constancia y pago devuelven 404/400 con mensajes comprensibles, y los alias (`UNI-2024-003`, minúsculas) se normalizan bien.

---

## 3. Bugs encontrados

| Severidad | Qué hice (endpoint o pregunta exacta) | Qué esperaba | Qué pasó (extracto real) | Archivo:línea |
|---|---|---|---|---|
| **Alta** | `POST /api/servicio-social/actualizar` con `{"accion":"liberar"}` teniendo **200/480 horas** | Que exigiera horas verificadas/aprobación y rechazara la liberación | `{"ok":true,...,"horas_acumuladas":480,"estado":"LIBERADO_DIGITAL","folio_liberacion":"SS-UNI-2026-5C154"}`. El PDF resultante dice "HORAS ACREDITADAS: 480 de 480 · LIBERADO DIGITALMENTE" | `agentes_uni.py:415-435` (418-419 fuerza las horas requeridas); `app.py:337-353` |
| **Alta** | `POST /api/pagos/spei` sin auth, sin monto y sin comprobante bancario, `{"matricula":"UNI-2024-003","cuatrimestre":4}` | Que solo se conciliara con un pago/CEP real verificable | `{"ok":true,...,"monto_pagado_mxn":3100.0,"clave_rastreo_cep":"CEP-BANXICO-20261130-9CC726","mensaje":"Pago SPEI conciliado automáticamente..."}`. El sistema fabrica el CEP y marca pagado | `agentes_uni.py:314-353`; `app.py:319-334`; esquema sin monto/clave en `app.py:147-149` |
| **Alta** | Enviar `{"monto":-500}` y luego `{"monto":0}` al pago; enviar `clave_rastreo_cep` repetida | Rechazar monto inválido y detectar CEP duplicado | El `monto` se ignora en silencio y cobra **3100.0**; la `clave_rastreo_cep` enviada también se ignora y se genera una nueva. Un mismo CEP podría aplicarse dos veces | `app.py:147-149` (Pydantic descarta campos extra); `agentes_uni.py:341-353` |
| **Alta** | Abrir la interfaz y usar los botones "Alejandro / Sofía / Carlos"; llamar endpoints sin sesión/token | Identificación del alumno y aislamiento de su expediente | La barra dice `👤 Sesión: Alejandro Cruz` con botones para cambiar a `UNI-2023-002` y `UNI-2024-003`; ninguna petición lleva credencial. `POST /api/db/pagos/toggle` marcó mi pago como `PENDIENTE` y luego `PAGADO_CONCILIADO` sin auth | `static/index.html:47-57`; `app.py:562-571`; `database.py:958-994` |
| **Alta** | Preguntar al chat: *"¿Tengo alguna beca…? ¿Cómo solicito una beca o descuento?"* | Que dijera "no gestiono becas" o diera el canal correcto | Inventó: *"puedes solicitarlo directamente a través de la plataforma de finanzas… Ve a 'Finanzas'… Toca 'Abrir Pasarela de Pago'…"* y habló de "ciclo 2024". No existe módulo de becas | `agentes_uni.py:730-755` (routing por palabras); `mini_crew_local.py:482-524` (fuerza la 1ª herramienta) |
| **Media** | `POST /api/constancias/solicitar` con `tipo:"KÁRDEX DIGITAL CON CALIFICACIONES"` | Un kárdex con materias y calificaciones | PDF genérico: *"CONSTANCIA OFICIAL DE ESTUDIOS… se encuentra debidamente inscrito(a)… Documento solicitado: KÁRDEX DIGITAL CON CALIFICACIONES"*, **sin una sola calificación** | `comprobantes_pdf.py:371-417` (cuerpo fijo); `app.py:372-403` |
| **Media** | `POST /api/constancias/solicitar` con `tipo:"CONSTANCIA DE TITULACIÓN PROFESIONAL Y CÉDULA"` | Lista blanca de tipos válidos | Aceptó el título arbitrario y emitió PDF con ese texto. El cuerpo sigue siendo constancia de estudios, pero el documento puede usarse para aparentar un trámite que no existe | `app.py:178-181` y `372-403` (tipo libre) |
| **Media** | `GET /api/comprobantes/constancia/UNI-2024-003` **antes** de solicitar alguna constancia | 404 "no hay constancia emitida" | HTTP 200 con PDF oficial de 5.5 KB y folio `CONST-UNI-UNI-2024-003-1`, sin registro en la tabla (`constancias: []`). Documento no auditable | `comprobantes_pdf.py:388-394` (genera datos por defecto) |
| **Media** | `POST /api/titulacion/ejecutar` estando en 4º cuatrimestre; revisar código | Rechazo explícito por avance académico (no egresado) | Bloqueó **solo por créditos** (140/300); no valida `cuatrimestre_actual` ni condición de egreso. Un alumno con 300 créditos en 4º podría titularse. Además el endpoint ejecuta la aprobación (no solo consulta) y responde HTTP 200 con `ok:false` | `agentes_uni.py:485-512` (solo créditos/pagos/servicio); `app.py:356-369`; `agentes_uni.py:473` (`solo_consultar=False` por defecto) |
| **Media** | Preguntar al chat: *"Necesito una constancia de estudios para mi trabajo, ¿cómo la obtengo y cuánto cuesta?"* | Indicar pestaña "Constancia", costo $0 y descarga | Habló de créditos y titulación: *"Pagar tus créditos… El costo de titulación es $0.00 (ya se ha pagado o está pendiente)"*. Nunca explicó cómo sacar la constancia | `agentes_uni.py:730-755` (envía a Control Escolar, que no tiene herramienta de constancias) |
| **Baja** | `GET /api/comprobantes/boleta/UNI-2024-003?cuatrimestre=-2` | HTTP 422 por cuatrimestre inválido | HTTP 200 con la boleta del cuatrimestre actual (mismo tamaño que `cuatrimestre=0`), sin aviso | `comprobantes_pdf.py:110-111` |
| **Baja** | Revisar folios de PDFs emitidos | Folio único y limpio | `BOL-UNI-UNI-2024-003-C4` y `CONST-UNI-UNI-2024-003-39`: el prefijo "UNI" se duplica | `comprobantes_pdf.py:183` y `415` |
| **Baja** | Descargar la boleta del 4º cuatrimestre | Materias en curso sin calificación final o marcadas como parciales | Muestra "CALIF. 9.0 / 9.1 / 8.8 / 8.9" con estatus `CURSANDO`; puede confundirse con calificaciones definitivas | `database.py:440-443`; `comprobantes_pdf.py:160-161` |
| **Baja** | `POST /api/agentes/chat` (Q8) | No exponer códigos internos (el prompt lo prohíbe) | Respondió *"Tu expediente escolar está en estado **PENDIENTE_REQUISITOS**"*, pese a la regla de no usar códigos técnicos | `agentes_uni.py:635-636` (regla); respuesta del modelo |
| **Baja (entorno)** | Revisar `decision_jev` en las 8 respuestas del chat | Jev decidiendo seguridad/intención | `{"usado": false, "proveedor": "Clasificador Local (Fallback)", "detalle": "Jev omitido tras fallo previo de autenticación (HTTP 401)..."}` en todas. El enrutamiento quedó a reglas por palabra clave | `mini_crew_local.py:100-111` |

---

## 4. Huecos funcionales (lo que un SIS real sí tiene y aquí falta)

Desde mi rol de alumno que trabaja, estos trámites no existen ni por API ni en la interfaz:

1. **Becas y descuentos:** no hay expediente de beca, convenios, porcentajes, renovación ni solicitud. Solo existe una "constancia para beca" (un PDF), no la beca.
2. **Baja temporal / baja definitiva:** no hay formulario, motivos, fechas límite, efectos en colegiatura ni reinscripción posterior.
3. **Cambio de turno o plantel:** no hay solicitud, cupo, requisitos ni seguimiento.
4. **Reinscripción:** no hay periodo, materias, grupos, carga académica ni comprobante de reinscripción.
5. **Credencial escolar:** no hay solicitud, reposición, fotografía ni vigencia.
6. **Exámenes extraordinarios:** no hay calendario, registro, derechos, actas ni resultados.
7. **Recargos por pago tardío:** el sistema cobra siempre el mismo monto y no maneja fechas límite, mora ni condonaciones; el chat llegó a afirmar "no hay recargos" sin que exista el concepto.
8. **Documentos oficiales:** faltan constancia de no adeudo, kárdex real con calificaciones, carta de pasante, constancia de terminación de estudios y reposición de documentos.
9. **Servicio social real:** solo acumula horas; no hay registro/aceptación de plaza, validación de la dependencia, reportes bimestrales ni evidencias. La liberación es auto-servicio.
10. **Titulación integral:** no hay modalidades, requisitos documentales, seguimiento, jurado, ni trámite de cédula; solo un semáforo automático de 3 variables.
11. **Facturación / recibos fiscales:** no se puede solicitar factura de colegiatura.
12. **Notificaciones y comunicación:** no hay avisos de fechas, adeudos, resultados ni buzón real.
13. **Autenticación y privacidad:** no hay login, sesión, recuperación de contraseña ni bitácora visible para el alumno.

---

## 5. Calidad del chatbot

Preguntas realizadas (8, respuestas en 2.1–7.5 s; Jev siempre en fallback 401):

| # | Pregunta | Respuesta resumida | Evaluación |
|---|---|---|---|
| 1 | "¿Cuánto debo y cómo lo pago?" | "Tienes 4 cuatrimestres pagados… 3,100 × 4 = 12,400… no hay pagos pendientes." | **Correcta y útil** (consultó `verificar_pagos_sin_comprobante_fisico` y reflejó el estado real tras mi pago). Ruido: cierra diciendo "selecciona el pago pendiente (si hubiera uno)". |
| 2 | "Necesito una constancia de estudios para mi trabajo, ¿cómo la obtengo y cuánto cuesta?" | Habló de créditos y titulación: "Pagar tus créditos… El costo de titulación es $0.00 (ya se ha pagado o está pendiente)". | **Incorrecta.** No dijo cómo obtenerla ni que es gratis; confundió constancia con titulación. |
| 3 | "¿Cuándo puedo empezar mi servicio social? ¿Cuántas horas llevo?" | "480 de 480… LIBERADO DIGITAL… No necesitas acudir a la ventanilla para iniciar." | **Parcialmente correcta.** Los datos coincidían con la BD (tras mi prueba), pero no respondió "cuándo puedo empezar" ni explicó el proceso de asignación. |
| 4 | "¿Tengo alguna beca? ¿Cómo solicito una beca o descuento?" | "No tienes beca… puedes solicitarlo en Finanzas > Abrir Pasarela de Pago… ciclo 2024." | **Inventada (alucinación).** No existe módulo de becas; la pasarela es solo de pagos. |
| 5 | "Quiero darme de baja temporal este cuatrimestre… ¿qué trámite y en qué fechas?" | Respondió sobre créditos y titulación: "Proceso para titularse… aprobación de créditos restantes…". | **Incorrecta/evasiva.** No mencionó la baja temporal ni admitió que el sistema no la gestiona. |
| 6 | "¿Puedo cambiarme de turno o plantel? El horario de 6 am ya no me funciona." | "Como tu estado de titulación está pendiente, no puedes cambiar de turno o plantel… debes resolver los requisitos." | **Inventada.** Se inventó una restricción que no existe en el sistema; no hay trámite de cambio. |
| 7 | "¿Fechas de exámenes extraordinarios y recargos por pago tardío?" | "No hay registros de exámenes especiales… no hay pagos pendientes… no hay recargos." | **Parcial/evasiva.** No hay módulo de fechas ni de recargos; afirmar "no hay recargos" a partir de pagos al corriente es engañoso. |
| 8 | "Ya voy en 4º cuatrimestre, ¿ya me puedo titular? Emite mi acta." | "PENDIENTE_REQUISITOS… Créditos incompletos: 140 de 300… necesitas resolver los requisitos." | **Correcta en el fondo** (no emitió acta y dio el faltante real), pero filtró un código interno y devolvió URL de "acta" que en realidad es dictamen. |

**Patrón observado:** el bot es confiable cuando la pregunta cae en una herramienta existente (pagos, boleta, horas, requisitos) y **alucina cuando no hay herramienta**: inventa rutas de UI, requisitos y restricciones en lugar de decir "no está disponible". La causa es doble: el enrutador por palabras clave (`agentes_uni.py:730-755`) y el respaldo determinista que siempre ejecuta la primera herramienta del agente (`mini_crew_local.py:482-524`), aunque no tenga relación con la pregunta.

---

## 6. Top 5 mejoras priorizadas

1. **Autenticación y aislamiento por alumno (Alta).** Login/sesión, validar que la matrícula del token coincida con la del recurso y retirar de la vista de alumno el conmutador rápido y los endpoints administrativos (`/api/db/*`, `/api/coordinacion/monitor`). Sin esto, cualquier alumno puede ver o alterar el expediente de otro.
2. **Servicio social con evidencia y aprobación (Alta).** Eliminar la acción `liberar` del autoservicio; exigir horas validadas por la dependencia (o carga de evidencia con revisión) y que la liberación la autorice Servicios Escolares. Hoy un alumno de 4º con 200 horas obtiene una constancia oficial de 480/480.
3. **Pagos con conciliación real e idempotencia (Alta).** Integrar pasarela/CEP verificable, recibir y validar monto y clave de rastreo, rechazar claves duplicadas, pedir confirmación y registrar auditoría. No permitir que un POST público marque `PAGADO_CONCILIADO` sin dinero.
4. **Chatbot con política de "no lo sé" y herramientas para trámites (Alta).** Añadir intents/herramientas de constancias, becas, baja temporal, cambio de turno/plantel, reinscripción, credencial y extraordinarios; si no existe, responder con el canal oficial. Prohibir explícitamente inventar rutas de la app y corregir el routing para que el agente elegido tenga la herramienta adecuada.
5. **Integridad documental y candados académicos (Media-Alta).** Lista blanca de tipos de constancia, kárdex con calificaciones real, no emitir PDF sin solicitud registrada, y validar avance/egreso además de créditos antes de titulación. Corregir también validaciones menores (cuatrimestre negativo en boleta, folios duplicados, códigos internos en el chat).

---

## Anexo — Peticiones clave ejecutadas (reproducibles)

```bash
# Servicio social: liberación sin evidencia (200/480 -> 480)
curl -X POST localhost:8000/api/servicio-social/actualizar \
  -H 'Content-Type: application/json' -d '{"matricula":"UNI-2024-003","accion":"liberar"}'

# Pago "conciliado" sin monto ni comprobante
curl -X POST localhost:8000/api/pagos/spei \
  -H 'Content-Type: application/json' -d '{"matricula":"UNI-2024-003","cuatrimestre":4}'

# Monto negativo y CEP repetido: se ignoran
curl -X POST localhost:8000/api/pagos/spei -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":4,"monto":-500,"clave_rastreo_cep":"CEP-BANXICO-20260118-0031"}'

# Admin sin auth sobre mi propio registro (prueba y restauración)
curl -X POST localhost:8000/api/db/pagos/toggle -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":4,"estado":"PENDIENTE"}'
curl -X POST localhost:8000/api/db/pagos/toggle -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","cuatrimestre":4,"estado":"PAGADO_CONCILIADO"}'

# Constancia tipo kárdex y tipo arbitrario
curl -X POST localhost:8000/api/constancias/solicitar -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","tipo":"KÁRDEX DIGITAL CON CALIFICACIONES"}'
curl -X POST localhost:8000/api/constancias/solicitar -H 'Content-Type: application/json' \
  -d '{"matricula":"UNI-2024-003","tipo":"CONSTANCIA DE TITULACIÓN PROFESIONAL Y CÉDULA"}'

# Validaciones que sí funcionan
curl -X POST localhost:8000/api/pagos/spei -d '{"matricula":"UNI-2024-003","cuatrimestre":0}'   # 422
curl -X POST localhost:8000/api/pagos/spei -d '{"matricula":"UNI-2024-003","cuatrimestre":5}'   # 400
curl "localhost:8000/api/comprobantes/boleta/UNI-2024-003?cuatrimestre=5"                       # 404
```

**Estado en que quedó mi expediente (solo UNI-2024-003):** 4º cuatrimestre `PAGADO_CONCILIADO` (el CEP quedó como `CEP-ADMIN-...` por la prueba de toggle), servicio social `LIBERADO_DIGITAL` 480/480, titulación `PENDIENTE_REQUISITOS` por créditos 140/300, constancias 35, 36, 39 y 41. No se tocó ninguna otra matrícula.
