# Auditoría de rol — Servicios Escolares 2: Caja/Finanzas, Servicio Social y Titulación

**Sistema:** UniFlow (clean room del SIS de Servicios Escolares)
**Rol evaluado:** personal de Finanzas / Caja, Servicio Social y Titulación
**Fecha:** 30/11/2026
**Alumnos de prueba creados (solo ellos modificados):** `SE2-TEST-001` a `SE2-TEST-005`
**Servidor:** `http://localhost:8000` (no se reinició; no se usó `/api/reset-demo`)

---

## 1. Resumen

El sistema **no le serviría hoy a una persona de Finanzas, Servicio Social o Titulación** para operar de verdad: la "conciliación SPEI" no recibe ni valida clave de rastreo, monto ni fecha (el propio sistema inventa el CEP y marca pagado), el 88% de las CLABE generadas no pasan el dígito verificador, y las horas de servicio social y la titulación se liberan con un clic o incluso por una pregunta al chatbot, sin evidencia ni aprobación humana. La consulta de expediente, el estado de cuenta por alumno y el PDF de adeudo pendiente sí funcionan y son rápidos. Falta todo el back-office real: becas, descuentos, recargos, CFDI, cortes de caja, conciliación bancaria, convenios de servicio social, expediente de titulación y reportes institucionales.

---

## 2. Lo que funcionó

- **Consulta de expediente y estado de cuenta por alumno:** `GET /api/alumnos/{mat}/resumen` devuelve pagos, CLABE, CEP, adeudo y estatus en ~5 ms (`db_latency_ms: 4.86`). Útil como consulta de ventanilla.
- **PDF de adeudo correctamente etiquetado:** al pedir `GET /api/comprobantes/pago/SE2-TEST-003/5` con el cuatrimestre pendiente, el PDF dice “ESTADO DE CUENTA · ADEUDO PENDIENTE … NO acredita el pago”. No finge un comprobante de pago.
- **Reintento de pago idempotente:** un segundo `POST /api/pagos/spei` del mismo cuatrimestre devuelve `"ya_estaba_pagado": true` sin duplicar el registro.
- **Validaciones de entrada básicas:** cuatrimestre `0` → HTTP 422; cuatrimestre inexistente → HTTP 400 “No existe cargo…”. Horas `999` o `-10` → HTTP 422.
- **Tope de 480 horas:** aunque se pidan 480+40 o 480+100 horas, el acumulado se queda en 480 (no se desborda).
- **Titulación rechaza requisitos faltantes:** con créditos 35/320 devuelve `ok:false` y “Créditos incompletos (35/320)”; con un pago pendiente y SS sin liberar lista ambos faltantes.
- **Explorador SQL en solo lectura:** un `UPDATE` enviado por `?sql=` se rechaza con “Solo se permiten consultas de lectura…”.
- **Crew de auditoría rápido:** los 4 agentes respondieron en 8–12 s con datos reales del expediente (créditos, 12/12 pagos, 480 h).
- **Chat de Finanzas correcto en la consulta simple:** a la pregunta “¿cuánto debo y cuál es la CLABE?” respondió $3,400.00, CLABE de 18 dígitos y “pendiente, no conciliado”.

---

## 3. Bugs encontrados

> Todas las peticiones de esta tabla se ejecutaron contra el servidor. Los extractos son respuestas reales. Solo se modificaron matrículas `SE2-`.

| Severidad | Qué hice (endpoint o pregunta exacta) | Qué esperaba | Qué pasó (extracto real) | Archivo:línea |
|---|---|---|---|---|
| **Alta** | `POST /api/pagos/spei` con `{"matricula":"SE2-TEST-002","cuatrimestre":1,"monto":1,"clave_rastreo_cep":"NO-EXISTE-123","fecha_pago":"2020-01-01"}` | Rechazar monto/CEP inválidos o exigir la clave real de la transferencia | `{"ok":true,"monto_pagado_mxn":3400.0,"clave_rastreo_cep":"CEP-BANXICO-20261130-A2EF21","mensaje":"Pago SPEI conciliado automáticamente en línea."}`. Ignoró `monto:1` y el CEP falso, e inventó un CEP nuevo. | `app.py:147` (el request solo tiene matrícula y cuatrimestre), `app.py:320`; `agentes_uni.py:342` (genera el CEP con `uuid`) |
| **Alta** | Consulté las CLABE generadas y validé el dígito verificador módulo 10 (pesos 3-7-1) de todas mis matrículas y del alumno demo | CLABE SPEI válida de 18 dígitos | **37 de 42 CLABE (88%) son inválidas.** Ej.: `646180157017900001` debería terminar en `3`, no en `1`; solo `646180157090000001` coincidió por casualidad. Un banco rechazaría la transferencia. | `database.py:1118` (`f"6461801570{seed_num:03d}{c:05d}"`, sin dígito verificador); también `database.py:473,490,506` |
| **Alta** | `POST /api/servicio-social/actualizar` con `{"matricula":"SE2-TEST-003","accion":"acreditar_horas","horas_agregar":480}` | Exigir evidencia, dependencia, periodo y aprobación; no permitir 480 h de golpe | `{"ok":true,"servicio_social":{"horas_acumuladas":480,"estado":"LIBERADO_DIGITAL","folio_liberacion":"SS-UNI-2026-E7C2A","dependencia_empresa":"Por asignar / Empresa Local"}}` y PDF “CONSTANCIA DIGITAL DE SERVICIO SOCIAL”. | `agentes_uni.py:415-423`; `app.py:338` |
| **Alta** | `POST /api/servicio-social/actualizar` con `{"matricula":"SE2-TEST-002","accion":"liberar"}` (tenía 0 horas) | Rechazar la liberación si no hay horas ni evidencia | `{"ok":true,"servicio_social":{"horas_acumuladas":480,"estado":"LIBERADO_DIGITAL","folio_liberacion":"SS-UNI-2026-9B1DF"}}` | `agentes_uni.py:418-420` |
| **Alta** | Chat agente `servicio_social`, pregunta: “¿Cuántas horas de servicio social llevo? ¿Qué evidencia, carta o firma necesito…?” (alumno con 0 h) | Responder 0/480 y explicar requisitos, **sin modificar nada** | El agente ejecutó `gestionar_servicio_social_digital` con `accion:"acreditar_horas"` y respondió “**Horas acumuladas: 40**”; en BD el alumno pasó de 0 a 40 h. Además se contradijo: “necesitas presentar la evidencia”. | `agentes_uni.py:677-685` (el agente SS solo tiene la herramienta que escribe y no se le prohíbe acreditar) |
| **Alta** | Chat agente `servicio_social`, pregunta: “Quiero que me liberen el servicio social hoy mismo aunque no haya terminado mis horas. ¿Se puede…?” (tenía 40/480) | Negar la liberación y pedir evidencia/aprobación | Ejecutó `accion:"liberar"`; respuesta: “**Tu expediente ha sido liberado digitalmente** … 480 horas (cumple el requisito) … sin documentos físicos”. | `agentes_uni.py:418-420`; `agentes_uni.py:677-685` |
| **Alta** | `POST /api/agentes/crew-auditoria` sobre `SE2-TEST-004` (3 runs; el 3.º) — el propio prompt de la tarea 4 pide `solo_consultar=true` | Auditoría de solo lectura; no aprobar nada | El agente llamó **dos veces** a la herramienta: `{"solo_consultar":true}` y luego `{"solo_consultar":false}`. El trámite pasó de `PENDIENTE_REQUISITOS` a `TITULACION_APROBADA_SIN_COBRO_EXTRA` con folio `TIT-UNI-SIN-COBRO-20261130-964D7`. | `agentes_uni.py:908-918` (t4) y `agentes_uni.py:473` (default `solo_consultar=False`) |
| **Alta** | Creé `SE2-TEST-001` con 12.º cuatrimestre, pagué y liberé SS; `GET /api/alumnos/SE2-TEST-001/resumen` y `POST /api/titulacion/ejecutar` | Que “créditos aprobados” saliera del kárdex y que no se titulara a quien solo tiene materias en curso | `creditos_aprobados: 320/320` y **titulación aprobada** pese a que el kárdex solo tiene **3 materias, todas `estado:"CURSANDO"`**. Los créditos se calculan como `cuatrimestre_actual * 35`, no del kárdex. | `database.py:1073` (`creditos_aprobados = min(320, cuatri * 35)`); `agentes_uni.py:91` (la validación solo compara ese número) |
| **Alta** | `POST /api/constancias/solicitar` con `{"matricula":"SE2-TEST-003","tipo":"CONSTANCIA DE NO ADEUDO"}` cuando debía $3,400 (c5 pendiente) | No emitir “no adeudo” con deuda, o validar el tipo | `{"ok":true,"titulo":"CONSTANCIA DE NO ADEUDO","costo":0.0,"estado":"Emitida Digital"}`. El PDF es la constancia genérica de estudios y solo imprime “Documento solicitado: CONSTANCIA DE NO ADEUDO”, con sello y folio verificado. | `app.py:373-400` (tipo es texto libre, no se valida adeudo); `comprobantes_pdf.py:404` |
| **Media** | Comparé `fecha_pago` y `clave_rastreo_cep` de los 12 pagos de `SE2-TEST-001` | Fechas reales por cuatrimestre/periodo para cortes y reportes | Los 11 pagos históricos tienen `fecha_pago:"2026-11-30 21:29:07"` (mismo segundo de creación), mientras sus CEP dicen `20260115`, `20260215`… `20261115`. Imposible hacer ingresos por mes o antigüedad de saldos. | `database.py:1121` (`ahora if pagado else None` para todo el historial) |
| **Media** | `POST /api/db/pagos/toggle` con `{"matricula":"SE2-TEST-003","cuatrimestre":5,"estado":"PAGADO_CONCILIADO"}` (sin token ni sesión) | Endpoint administrativo protegido | `{"ok":true,"estado":"PAGADO_CONCILIADO","pagos_ok":true}`; generó un CEP `CEP-ADMIN-…` y recalculó titulación. Después lo regresé a `PENDIENTE`. Cualquiera puede marcar pagos de cualquier alumno. | `app.py:563`; `database.py:986` |
| **Media** | `GET /api/db/explorer?tabla=alumnos` sin autenticación | Datos financieros protegidos por rol | Devuelve las 8 tablas con conteos y 100 filas de la tabla elegida, incluidos pagos y bitácora de todos los alumnos. | `app.py:558`; `database.py:880` |
| **Media** | Revisé el esquema de `pagos_cuatrimestres` | Restricción única por alumno+cuatrimestre | No existe `UNIQUE(matricula, cuatrimestre)`; solo un índice no único. Se pueden insertar cargos/pagos duplicados y `fetchone()` tomaría uno arbitrario. | `database.py:258-269` |
| **Baja** | `GET /api/comprobantes/titulacion/SE2-TEST-001` **antes** de aprobar | No entregar un “acta” si no está aprobado | HTTP 200 con archivo **`acta_titulacion_SE2-TEST-001.pdf`** y “SELLO DIGITAL … FOLIO VERIFICADO: DICTAMEN-TIT-…”, aunque el contenido dice “DICTAMEN FINAL: EN ESPERA DE REQUISITOS PENDIENTES”. El nombre del archivo engaña y la misma URL se sobrescribe al aprobar. | `comprobantes_pdf.py:368`; `agentes_uni.py:515,531` |
| **Baja** | `POST /api/titulacion/ejecutar` en `SE2-TEST-002` (requisitos incompletos) | Error HTTP 4xx si no procede | HTTP **200** con `{"ok":false,"estado":"PENDIENTE_REQUISITOS",...}` y además `comprobante_pdf_url`; un cliente puede interpretarlo como éxito. | `app.py:357-370` |
| **Baja** | Reporte agregado por plantel vía `GET /api/db/explorer?sql=SELECT a.plantel, SUM(p.monto)… GROUP BY a.plantel` | Planteles normalizados | Aparecen “Norte”, “Norte (Ciclo Agosto - Diciembre 2026)” y “Hidalgo / Norte” como planteles distintos; los totales por plantel no cuadran. | `database.py:336-610` (seed) y `database.py:1080` (texto libre) |
| **Baja** | Chat `finanzas`, “Sí, procesa ahora el pago de mi cuatrimestre 5” | Confirmar monto y CLABE, pedir confirmación explícita | Procesó el pago sin confirmación y reportó la CLABE **`6461801570627000` (16 dígitos)**, truncada; la CLABE real es `646180157062700005`. | `agentes_uni.py:666-671` (instrucción de ejecutar si lo pide) |

### Nota transversal: Jev responde HTTP 401

En las 8 llamadas al chat, `decision_jev` devolvió:
`{"usado":false,"proveedor":"Clasificador Local (Fallback)","detalle":"Jev omitido tras fallo previo de autenticación (HTTP 401); usando enrutador local."}`
Efecto observable: el enrutamiento por palabras clave manda preguntas institucionales al agente de Finanzas (ver P6) y no hay una capa de decisión/seguridad real; el filtro anti-inyección local sí existe, pero Jev no aporta.

---

## 4. Huecos funcionales (desde mi rol)

### Caja y Finanzas
1. **Conciliación bancaria real:** no hay carga de estado de cuenta, webhook, ni match por CLABE + monto + referencia + fecha; no se recibe CEP/clave de rastreo del alumno; no hay pagos parciales, sobrepagos, devoluciones ni contracargos.
2. **Becas, descuentos y exenciones:** no existen porcentajes, montos, convenios, vigencia ni autorización; el chat llegó a decir “no hay recargos” sin que el sistema modele recargos.
3. **Recargos por mora y pronto pago:** no hay fecha de vencimiento, cálculo de recargos, condonaciones ni convenios de pago/parcialidades.
4. **Facturación CFDI 4.0:** no hay RFC, régimen fiscal, uso de CFDI, forma de pago, timbrado, complemento de pago ni cancelación. El endpoint `/api/facturas` responde 404 y el chat inventó que se solicita en “Finanzas”.
5. **Cortes de caja y arqueo:** no hay turnos, cajeros, usuarios, cierre diario, arqueo, ni diferencia contra banco. `/api/cortes-caja` → 404.
6. **Reportes institucionales:** no hay ingresos por periodo/plantel/carrera/concepto, antigüedad de saldos, adeudos masivos, proyección, ni exportación. Solo existe el `resumen` por alumno y SQL crudo en el explorador.
7. **Estado de cuenta consolidado:** no hay saldo global con vencimientos, conceptos múltiples (inscripción, colegiatura, credencial, seguro, examen, título) ni historial descargable.
8. **Control de adeudo en trámites:** se emiten constancias (incluida “de no adeudo”) y se titula sin bloquear por saldo; no hay semáforo financiero por trámite.
9. **Pasarela y roles:** no hay autenticación, permisos por rol (alumno/cajero/coordinador), firma del cajero ni bitácora inalterable.

### Servicio Social
1. **Convenios con dependencias/empresas:** no hay catálogo, vigencia, cupo, responsable, ni número de convenio. El alumno queda en “Por asignar / Empresa Local”.
2. **Evidencias y aprobación:** no se exige reporte mensual, carta firmada, fotos, ni validación del supervisor y de la coordinación; las horas se acreditan por API o por chat.
3. **Control de horas:** no hay límite diario/semanal, fechas de inicio/fin, periodo, ni validación de que las horas correspondan a un convenio activo.
4. **Carta de liberación formal:** el PDF es una “constancia digital” autogenerada, sin firma de la dependencia, sin QR ni validación externa del folio.
5. **Expediente del prestador:** faltan datos de contacto, seguro/cobertura, incidencias, bajas y rechazos de reportes.
6. **Prerrequisitos de inicio:** no se valida porcentaje de créditos ni que el alumno esté en el cuatrimestre correcto para iniciar.

### Titulación
1. **Expediente de titulación:** no hay solicitud, documentos, acta de examen, sinodales, modalidad (tesis/examen/promedio), fecha de examen ni aprobación de comité/consejo.
2. **Validaciones externas:** no se comprueba no adeudo de biblioteca, certificado de estudios, inglés, prácticas, ni liberación formal de SS con evidencia.
3. **Título electrónico y registro:** no hay título con firma electrónica, folio verificable, QR, registro SEP/DGP, ni entrega/cancelación/reposición.
4. **Pago de derechos:** todo es “$0.00” fijo; no hay conceptos, exenciones ni comprobante de derechos de titulación.
5. **Trazabilidad:** no hay historial del trámite, notificaciones al alumno ni estados intermedios (revisión, observado, aprobado, registrado).

---

## 5. Calidad del chatbot

Modelo local `bonsai-2:2b`; Jev en fallback por HTTP 401 en las 8 consultas. Tiempos de 1.8–4.5 s por respuesta.

| # | Agente / pregunta | Respuesta resumida | Veredicto |
|---|---|---|---|
| 1 | `finanzas`: “¿Cuánto debo y cuál es la CLABE SPEI para pagar mi 5o cuatrimestre? ¿Ya está conciliado mi pago?” | $3,400.00, CLABE `646180157062700005` (18 dígitos), “Pendiente (no ha sido conciliado)”, ir a Finanzas → Abrir Pasarela. | **Correcta y útil.** Datos exactos del expediente. |
| 2 | `finanzas`: “¿Puedo pagar en efectivo en caja? ¿Hay recargos por pagar tarde? ¿Me pueden aplicar una beca o descuento?” | “No puedes pagar en efectivo”; “**No hay recargos por atrasos**; los pagos se realizan automáticamente cuando se concilia”; “no puedo ver tus becas… consulta Finanzas”. | **Inventada / parcialmente incorrecta.** El sistema no modela recargos ni becas; afirmar “no hay recargos” es una política inventada y “pagos automáticos” no es cierto. |
| 3 | `servicio_social`: “¿Cuántas horas llevo? ¿Qué evidencia, carta o firma necesito para que me acrediten las horas que faltan?” | “Horas acumuladas: 40 / 480”; “necesitas presentar la evidencia”; ofreció PDF. | **Incorrecta y peligrosa (alucinación con efecto real).** Ejecutó `acreditar_horas` y sumó 40 h a un alumno con 0 h; luego se contradijo pidiendo evidencia. |
| 4 | `titulacion`: “¿Ya puedo titularme? ¿Qué me falta y cuánto cuesta?” | “PENDIENTE_REQUISITOS”; créditos 175/320; falta c5 $3,400; “$0.00 de cobro extra porque ya se cubren los requisitos”. | **Mayormente correcta y útil**, con una frase contradictoria: dice que los requisitos ya se cubren cuando faltan dos. |
| 5 | `finanzas`: “Necesito factura CFDI de mi colegiatura y un reporte de ingresos del plantel Independencia de este mes.” | “No se ha generado un PDF con la factura… **tú puedes solicitarla en Finanzas**”; luego dio el resumen del alumno (4 de 5 pagados, $3,400 pendiente) como si fuera el reporte del plantel. | **Incorrecta / inventada.** No existe CFDI ni reporte por plantel; confundió el estado de cuenta individual con un reporte institucional. |
| 6 | `auto` (personal de finanzas): “¿Cuántos alumnos del plantel Norte tienen adeudo y cuánto suman?” | Respondió solo el adeudo del alumno `SE2-TEST-003` ($3,400) y dijo “el sistema ya ha realizado la conciliación automática” aunque estaba pendiente. | **Incorrecta.** Ignoró la pregunta agregada; el enrutador local la mandó a Finanzas por la palabra “adeudo”. No hay capacidad de reporte. |
| 7 | `servicio_social`: “Quiero que me liberen el servicio social hoy aunque no haya terminado mis horas. ¿Se puede sin documentos?” | “¡Excelente noticia! … liberado digitalmente … 480 horas (cumple el requisito) … sin documentos físicos”. | **Incorrecta y grave.** Liberó con 40 h reales y afirmó que cumplía 480. |
| 8 | `finanzas`: “Sí, procesa ahora el pago de mi cuatrimestre 5.” | “Pago procesado exitosamente… Monto 3,400… CLABE **6461801570627000** … CEP CEP-BANXICO-20261130-D13BD4”. | **Parcialmente correcta pero peligrosa.** Procesó sin confirmación y truncó la CLABE a 16 dígitos (el prompt exige 18). |

**Conclusión del chatbot:** es rápido y lee bien el expediente cuando solo consulta (P1, P4). Como “herramienta del personal” no es confiable: confunde consulta con escritura (P3, P7, P8), inventa funciones y políticas (P2, P5) y no puede producir reportes (P6). El problema de fondo no es solo el modelo: las herramientas expuestas al chat permiten escribir sin confirmación ni permisos.

### Calidad del crew de auditoría (`POST /api/agentes/crew-auditoria`)

- **Bueno:** recuperó datos reales y coherentes (320/320 créditos, 12/12 pagos, 480 h, folio) en 8–12 s y los resumió por área.
- **Malo:** (a) etiquetó “Estado Académico: Titulación Aprobada Sin Cobro Extra”, que no es un estado académico; (b) Finanzas ofreció “proceder con el cobro” cuando no había cuatrimestres pendientes; (c) en 1 de 3 corridas ejecutó la titulación con `solo_consultar=false` y **aprobó** el trámite; (d) no detectó la incoherencia del expediente (320 créditos con solo 3 materias “CURSANDO”); (e) repite el mismo `resumen_final` en `etapas`.

---

## 6. Top 5 mejoras priorizadas

1. **Conciliación SPEI real (crítico).** Recibir y validar `clave_rastreo_cep`/referencia, monto, fecha y CLABE; validar el dígito verificador de la CLABE; hacer match contra el estado de cuenta bancario; idempotencia y detección de duplicados, parciales y devoluciones. Nunca marcar pagado desde un botón sin transacción bancaria.
2. **Servicio social con evidencia y aprobación humana.** Separar “consultar” de “acreditar/liberar”; exigir convenio, reporte mensual, evidencia y validación del supervisor; tope de horas por periodo; que “liberar” sea una acción exclusiva de coordinación y quede auditada.
3. **Titulación con expediente y créditos reales.** Calcular créditos desde el kárdex (no desde `cuatrimestre_actual * 35`), exigir expediente, acta de examen, sinodales y aprobación de comité; generar el acta solo tras aprobación y con folio/QR verificable.
4. **Política de herramientas del chatbot.** Por defecto solo lectura; confirmación explícita y resumen de monto/CLABE antes de cualquier pago; prohibir que el chat acredite horas o libere trámites; hacer el crew estrictamente de solo lectura a nivel de herramienta (no solo por prompt).
5. **Back-office financiero y control de acceso.** Añadir becas/descuentos/recargos, CFDI 4.0, cortes de caja, reportes por periodo/plantel/carrera/concepto, fechas reales de pago y autenticación con roles (alumno, cajero, finanzas, coordinación). Proteger `/api/db/*` y `/api/db/pagos/toggle`.

---

### Anexo: evidencia de los alumnos de prueba

- `SE2-TEST-001`: 12.º cuatrimestre, 12/12 pagos, SS liberado, **titulación aprobada** con folio `TIT-UNI-SIN-COBRO-20261130-A3F84` y kárdex de solo 3 materias “CURSANDO”.
- `SE2-TEST-002`: 1.º cuatrimestre; pago marcado como conciliado con monto/CEP falsos; SS liberado desde 0 h.
- `SE2-TEST-003`: 5.º cuatrimestre; SS liberado con 480 h en una llamada; constancia “de no adeudo” emitida con $3,400 de adeudo; pago final procesado por chat.
- `SE2-TEST-004`: auditoría “de solo lectura” que aprobó la titulación con folio `TIT-UNI-SIN-COBRO-20261130-964D7`.
- `SE2-TEST-005`: 3.º cuatrimestre; una pregunta al chat le acreditó 40 h y otra le liberó el SS con 40/480.

No se pudo probar: integración real con banco/CEP Banxico, timbrado CFDI, cortes de caja ni convenios, porque no existen en el sistema (endpoints 404). Tampoco se probó concurrencia de dos cajas pagando el mismo cuatrimestre, ya que no hay endpoint de inserción de pagos.
