# Ronda 3 — Correcciones de FRONT (interfaz web/móvil, PWA y README)

**Área:** `static/index.html`, `static/app.js`, `static/styles.css`, `static/sw.js`, `static/manifest.json`, `README.md`
**Dueño:** OpenCode-FRONT
**Fecha:** 30/11/2026
**Fuente de hallazgos:** `auditoria_roles/ronda2/estudiante_1_alejandro.md` (E1), `estudiante_2_carlos.md` (E2), `servicios_escolares_1_control.md` (SE1), `servicios_escolares_2_finanzas.md` (SE2), y residuales de ronda 1 citados en esos reportes.
**Pruebas:** `.venv/bin/pytest -q tests/test_r3_front.py` → **15 passed**. Suite completa al cierre: **44 passed, 5 failed**; los 5 fallos están en `tests/test_uniflow.py` (expectativas de API que AGY está cambiando en paralelo) y **no** se corrigieron por indicación de no tocar tests/archivos de otros dueños.

> **Regla de convivencia aplicada:** no se editó ningún archivo de AGY ni de CHAT. Los hallazgos que dependen de `app.py`, `auth_utils.py`, `modulos_uni.py`, `database.py`, `comprobantes_pdf.py` o `agentes_uni.py` se marcan como **⏭️ Requiere AGY/CHAT** y se resumen en la sección final.

---

## 1. Tabla de hallazgos de FRONT

| Hallazgo (reporte + ID/fila) | Resumen | Estado | Archivo:línea | Test que lo cubre |
|---|---|---|---|---|
| **E1-N1**, **E2-N10 (punto 10)**, **SE1 nota de credenciales** | La pantalla de login publicaba y rellenaba todas las credenciales demo, incluida `admin`. | ✅ Corregido: se eliminaron botones/`data-pass` y contraseñas; solo queda un aviso que remite al README. | `static/index.html:33-38`; `static/app.js` (se retiró el listener `.demo-cred-btn`); `README.md:9-31` | `test_login_no_publica_credenciales_de_personal_ni_alumnos`, `test_readme_marca_credenciales_demo_como_solo_demo` |
| **README (E1 Top 1 / E2 #10)** | Credenciales demo sin advertencia clara de solo-demo. | ✅ Corregido: sección “⚠️ Credenciales demo (SOLO ENTORNO DE DEMOSTRACIÓN)” con matriz de visibilidad por rol. | `README.md:9-31` | `test_readme_marca_credenciales_demo_como_solo_demo` |
| **E1-N3**, **SE1-N10**, **SE2-N10** | El rol `docente` veía finanzas, recibos, expediente documental y acciones de Servicio Social en la UI. | ✅ Corregido en la UI: `docente` ya no ve `view-finanzas` ni `view-constancias`, no ve bandeja de bitácora ni tabs financieros, y “Validar/Liberar horas” quedó reservado a Control/Coordinación/Admin. La API aún debe endurecerse (ver Requiere AGY). | `static/index.html:103-107,199,217,409-427`; `static/app.js:266-275,1129,1146`; `README.md:31` | `test_ui_aplica_visibilidad_por_rol`, `test_alumno_no_recibe_controles_de_personal` |
| **E1-N2**, **E2-N5** | Los importes mostrados no distinguían base/beca/recargo y la titulación/constancia usaban monto bruto desde el backend. | ✅ Corregido en la UI: resumen, tarjetas de pago y modal SPEI muestran **monto neto**, base, beca y recargo; usan `monto_neto` y `adeudo_total_neto`. Si la API no envía el campo neto se muestra “Requiere AGY”. | `static/app.js:74-98,712-774,1027-1044` | `test_montos_netos_y_fallback_requiere_agy` |
| **E1-N6** | El selector de checklist ofrecía valores que no existen en BD (`IDENTIFICACION_OFICIAL`, `CERTIFICADO_PREPA`). | ✅ Corregido: ahora usa `IDENTIFICACION` y `CERTIFICADO_BACHILLERATO`. | `static/index.html:238-240` | `test_checklist_documental_usa_valores_reales_de_bd` |
| **E1-N8** | La UI decía “Evidencia subida (opcional)” sin aclarar que el reporte puede quedar solo con texto. | ✅ Corregido: etiqueta “Evidencia (opcional, recomendada; sin archivo el reporte queda solo con texto)”. | `static/app.js:1659` | `test_notificaciones_y_accesibilidad_basica` |
| **R1 #22 (citado en E1)** | Horario a `0.67rem` dentro de un contenedor con scroll horizontal. | ✅ Corregido: tipografía base a `0.82rem` (móvil `0.76rem`), `table-layout: fixed` y `min-width: 100%`; sin `min-width: 340px`. | `static/styles.css:511-516,1697-1717` | `test_horario_legible_sin_scroll_horizontal_forzado` |
| **R1 #23 + comprobaciones SW de E1/E2/SE1/SE2** | Service worker sin versionado explícito y sin limpieza al cerrar sesión. | ✅ Corregido: caché `v3`, shell únicamente, exclusión de `/api/`, `/comprobantes/`, `/capturas/`, peticiones con `Authorization`, red-primero en navegación y mensaje `CLEAR_CACHES` en logout. | `static/sw.js:9-95`; `static/app.js:120-130`; `static/index.html:482-487` | `test_service_worker_versionado_y_sin_datos_personales`, `test_logout_limpia_cache_y_sesion` |
| **E1 §6 punto 7 (offline sin aviso)** | No se avisaba al alumno de que sin red solo funciona el shell y los datos requieren conexión. | ✅ Corregido: avisos `online`/`offline` con toast; al volver la red se recarga el resumen. | `static/app.js` (`window.addEventListener("offline"/"online")`) | `test_notificaciones_y_accesibilidad_basica` |
| **E1-N5**, **E2-N9**, **SE2-N6** (parte UI) | La UI permitía enviar solicitudes duplicadas de beca, baja y credencial. | ✅ Corregido en la UI: si hay beca/baja/credencial activa se oculta el formulario y se explica el motivo; los submits se deshabilitan mientras procesan. La unicidad real sigue en backend. | `static/app.js` (`renderBecas`, `renderBajasReinscripcion`, `renderCredencial`) | `test_no_hay_herramientas_de_personal_en_flujo_alumno` (guardas de rol) + revisión estática |
| **E1-N4** (parte UI) | Reinscripción autoservicio sin confirmación ni aviso de que es una operación de Control Escolar. | ✅ Corregido en la UI: el botón solo lo ve Control/Coordinación/Admin, pide confirmación y muestra toast con el cuatrimestre generado. | `static/app.js:1540-1541,1571-1584` | `test_alumno_no_recibe_controles_de_personal` |
| **SE1-N5**, **SE2-N11** (parte UI) | Se podía aprobar un documento sin archivo. | ✅ Corregido en la UI: si `captura_id` es nulo se muestra “Sube el archivo antes de aprobar” y no se ofrecen Aprobar/Rechazar. El backend debe rechazarlo también. | `static/app.js:1244-1259` | `test_no_hay_herramientas_de_personal_en_flujo_alumno` (cobertura de guardas de render) |
| **SE1-N2**, **SE2-N1/N19** (parte UI) | El alumno podía autopagar extraordinarios y autotitularse desde la UI. | ✅ Corregido en la UI: “Pagar $450” solo aparece a Finanzas/Coordinación/Admin; el alumno ve “Pago en ventanilla de Finanzas”. La aprobación de titulación solo la ve Control/Coordinación/Admin y el modal bloquea a otros roles. | `static/app.js:1414-1418,1720-1724,1200-1217` | `test_alumno_no_recibe_controles_de_personal` |
| **E1 §4 “recibo PDF sin desglose”**, **E2-N8** | El recibo solo mostraba el total. | ✅ Corregido en pantalla: el modal de pago y el recibo muestran Base/Beca/Recargo/Neto. El PDF oficial sigue en `comprobantes_pdf.py` (Requiere AGY). | `static/app.js:1024-1048` | `test_montos_netos_y_fallback_requiere_agy` |
| **E1-N9** (parte UI) | `/api/system-info` se consultaba incluso para alumnos. | ✅ Corregido en la UI: solo se consulta con sesión de personal; si la API lo restringe, el alumno ya no dispara la llamada. | `static/app.js:322-325` | Revisión estática / suite |
| **E1/E2/SE1 hallazgos de mensajes de error** | Errores mostrados con `alert()` bloqueante, sin contexto ni detalle de API. | ✅ Corregido: helper `manejarError()` + toasts no bloqueantes; se parsea `detail.mensaje`/`detail[]`. | `static/app.js:100-118` | `test_descargas_pdf_con_nombre_y_errores_no_bloqueantes` |
| **E1/E2/SE1 hallazgos de descarga de PDFs** | Descargas sin nombre descriptivo y errores poco claros. | ✅ Corregido: nombres `boleta_*`, `recibo_pago_*`, `constancia_*`, `acta_titulacion_*`, `servicio_social_*`; error en toast. | `static/app.js:185-238,803,1057,1101-1102,1172,1216,2597` | `test_descargas_pdf_con_nombre_y_errores_no_bloqueantes` |
| **Estados de trámite (E1/E2/SE1)** | Estados como extraordinarios, credencial y revisión se mostraban como códigos crudos. | ✅ Corregido: se agregaron etiquetas legibles (`SOLICITADO_PENDIENTE_PAGO`, `PROGRAMADO`, `ACREDITADO`, `NO_ACREDITADO`, `LISTA_PARA_ENTREGA`, etc.). | `static/app.js:27-62` | `test_estados_de_tramite_traducidos` |
| **Notificaciones (E1 #20 y pruebas de E2/SE1)** | No había acción masiva ni región viva para lectores de pantalla. | ✅ Corregido: contador de no leídas, “Marcar todas como leídas” y `aria-live="polite"`. | `static/index.html:348`; `static/app.js:457-515` | `test_notificaciones_y_accesibilidad_basica` |
| **Accesibilidad general (E1 §6 punto 7)** | Sin auditoría formal con lector de pantalla. | ➖ Decisión de alcance: no hay lector de pantalla ni navegador real en el entorno cleanroom; se mejoraron foco/aria/tipografía, pero una auditoría WCAG formal queda fuera del alcance demo. | `static/index.html:149-154,348`; `static/styles.css:511-516` | `test_horario_legible_sin_scroll_horizontal_forzado`, `test_notificaciones_y_accesibilidad_basica` |
| **E1 #19 / R1 “Tarjeta”** | No existe pago con tarjeta real; el flujo es SPEI simulado. | ➖ Decisión de producto / fuera de alcance: pasarela bancaria real, CFDI y conciliación Banxico real no forman parte del cleanroom. | `static/app.js:979-1068` (aviso demo) | — |
| **E1 #10 (constancia sin `constancia_id`)** | El endpoint devuelve la última constancia si se omite el id. | ✅ Mitigado en UI: todas las descargas de constancia envían `constancia_id` explícito. El fallback del backend queda como decisión de producto de AGY. | `static/app.js:1101-1102,1817-1818` | Revisión estática / suite |
| **E1-N16 (alumno autogenera constancias)** | El alumno puede emitir constancias/kárdex sin revisión. | ⏭️ Requiere AGY: la UI actual permite solicitar (flujo de autoservicio); la regla de aprobación/costo debe aplicarse en `app.py`. | — | — |
| **E1-N2 / E2-N5 (constancia y titulación con monto base)** | El backend calcula el 409 de No Adeudo y los faltantes de titulación con `monto` bruto. | ⏭️ Requiere AGY: `app.py`, `agentes_uni.py`. La UI ya muestra neto, pero el mensaje/PDF del backend puede seguir usando base. | — | — |
| **E1-N4 (reinscripción no crea materias)** | Avanza de cuatrimestre sin inscribir materias; boletas 8/9 siguen 404. | ⏭️ Requiere AGY: `modulos_uni.py:477-545`. La UI ya no permite autoservicio al alumno, pero el modelo académico sigue incompleto. | — | — |
| **E1-N5 / E2-N9 / SE2-N6 (unicidad real)** | El backend acepta becas, bajas y credenciales múltiples; el re-dictamen sobrescribe descuentos. | ⏭️ Requiere AGY: `modulos_uni.py`. La UI mitiga duplicados visualmente pero no sustituye la regla de unicidad. | — | — |
| **SE1-N5 / SE2-N11 (aprobar sin archivo en API)** | La API aprueba documentos con `captura_id:null`. | ⏭️ Requiere AGY: `modulos_uni.py:875-912`. La UI ya no ofrece el botón, pero la API debe devolver `400/409`. | — | — |
| **SE1-N2 / SE2-N1 / SE2-N19 (autopago y autotitulación en API)** | Endpoints permiten que el alumno pague extraordinarios y ejecute titulación. | ⏭️ Requiere AGY: `auth_utils.py`, `app.py`, `modulos_uni.py`. La UI oculta las acciones, pero un cliente directo sigue pudiendo llamarlas. | — | — |
| **SE1-N10 / SE2-N10 (docente en API)** | `docente` sigue leyendo resumen financiero, recibos y documentos por API. | ⏭️ Requiere AGY: `app.py:405-416`, `STAFF_ROLES`. La UI ya no muestra esas secciones al docente. | — | — |
| **E1-N9 (system-info público en API)** | `/api/system-info` no exige sesión y filtra datos internos. | ⏭️ Requiere AGY: `app.py:308-320`. La UI ya solo lo consulta como personal. | — | — |
| **E1-N10 (rate-limit de login)** | NIP de 4 dígitos sin bloqueo tras intentos fallidos. | ⏭️ Requiere AGY: `app.py`, `database.py`. | — | — |
| **E1-N11 / E2-N3 / SE2-N3 (condonación y beca revocada)** | Se pierde el monto condonado y una beca rechazada conserva descuento. | ⏭️ Requiere AGY: `modulos_uni.py`. | — | — |
| **E1-N7 / E2-N4 / SE2-N12 / SE1 P3/P6/P9/P10 (chat)** | Fugas de prompt, nombres corruptos y enrutamiento de intenciones. | ⏭️ Requiere CHAT: `agentes_uni.py`. La UI solo muestra la respuesta recibida. | — | — |
| **E1-N12 (guía de becas del chat)** | Respuesta de becas sin ruta UI. | ⏭️ Requiere CHAT: `agentes_uni.py`. | — | — |
| **SE1-N1 / SE2-N5 (acta cerrada admite materia nueva)** | El cierre de acta es por fila, no por acta. | ⏭️ Requiere AGY: `modulos_uni.py:592-624,654-694`. | — | — |
| **SE1-N6 (recalificación de extraordinario)** | Se recalifica varias veces y no se revierte el kardex. | ⏭️ Requiere AGY: `modulos_uni.py:801-848`. | — | — |
| **SE1-N7 (HTML en campos → 500)** | `ValueError` no se captura en 5 endpoints. | ⏭️ Requiere AGY: `modulos_uni.py`. | — | — |
| **SE1-N8 (reinscripción concurrente)** | 4 de 5 solicitudes concurrentes devuelven `500`. | ⏭️ Requiere AGY: `modulos_uni.py:513-541`. | — | — |
| **SE1-N3 / SE1-N4 / SE2-N2 / SE2-N9 / SE2-N14 / E2-N1 (integridad financiera)** | Beca rechazada conserva descuento; condonar después del pago; CEP cruzado; pagos concurrentes; tolerancia de $0.01. | ⏭️ Requiere AGY: `modulos_uni.py`, `agentes_uni.py`. | — | — |
| **SE1-N12 / E1 §4 (verificación pública con PII)** | `/api/verificar/{folio}` devuelve nombre/matrícula/carrera y los folios de boleta son adivinables. | ⏭️ Requiere AGY: `app.py:299-305`, `comprobantes_pdf.py:247`, `database.py:792-813`. | — | — |
| **SE1-N13 / SE2-N4 (folios mutables)** | Reimprimir boleta/SS/acta/recibo cambia hash/emisor/fecha. | ⏭️ Requiere AGY: `database.py:767-778`, `comprobantes_pdf.py:365-373,411-422,504-514`. | — | — |
| **SE1-N14 (auditoría incompleta)** | Faltan entradas de extraordinarios, credencial, recargos y calificación. | ⏭️ Requiere AGY: `modulos_uni.py`. | — | — |
| **SE1-N11 (bitácora con PII de terceros)** | Consultas globales de personal se escriben en el expediente del alumno enfocado. | ⏭️ Requiere AGY: `agentes_uni.py:2176-2183`, `app.py:407-416`. La UI de docente ya no muestra la bandeja. | — | — |
| **SE1-N15 / SE2-N15 (CSV injection)** | Celdas `= + - @` sin escapar. | ⏭️ Requiere AGY: `modulos_uni.py:1012-1021,1071-1076`. | — | — |
| **SE2-N16 (fechas inválidas/futuras)** | Credencial con `"no-es-fecha"` y corte futuro aceptados. | ⏭️ Requiere AGY: `modulos_uni.py:981,1162`. | — | — |
| **SE2-N18 (extraordinario sin comprobante/notificación)** | Pago de extraordinario sin PDF ni aviso. | ⏭️ Requiere AGY: `modulos_uni.py:756-798`. | — | — |
| **SE2-N20 (deadlock de baja temporal)** | Con baja y adeudo no hay camino de pago/reinscripción. | ⏭️ Requiere AGY: `modulos_uni.py:489-505`, `agentes_uni.py:833-845`. | — | — |
| **SE1-B7 (emoji en PDF)** | Emoji aceptado y perdido como `?` en PDF. | ⏭️ Requiere AGY: validación/limpieza y `comprobantes_pdf.py`. | — | — |
| **SE1-B10 (sin firma electrónica)** | PDFs sin firma PKCS#7. | ➖ Fuera de alcance: no hay certificados ni librería de firma en el entorno; se mantiene folio + hash + QR. | — | — |
| **SE1-B18 (alumno nuevo sin horario/grupo)** | `horario:null` y sin entidades grupo/aula. | ⏭️ Requiere AGY: modelo de datos. La UI muestra el fallback “Horario asignado en modalidad…”. | — | — |
| **CFDI 4.0 (E2 §6, SE2 §6)** | No existe facturación fiscal. | ➖ Fuera de alcance declarado. | — | — |

---

## 2. Resumen por estado

- **✅ Corregido en FRONT:** 20 filas agrupadas (credenciales demo, README, visibilidad por rol, montos netos, checklist, evidencia opcional, horario, service worker, aviso offline, duplicados en UI, reinscripción solo staff, aprobación documental sin archivo, autopago/autotitulación ocultos, desglose en pantalla, `system-info` solo staff, toasts de error, nombres de PDF, estados legibles, notificaciones/accesibilidad básica).
- **⏭️ Requiere otro dueño:** 27 filas agrupadas, todas de API/modelo/chat (AGY o CHAT), listadas arriba y en la sección 3.
- **➖ Decisión de producto / fuera de alcance:** 4 filas (auditoría formal con lector de pantalla, pago con tarjeta real, firma PKCS#7, CFDI 4.0).

## 3. Requiere otro dueño (resumen accionable)

**Requiere AGY (núcleo/API):**
`app.py`/`auth_utils.py`: autopago de extraordinarios, autotitulación, docente con datos financieros, `/api/system-info` público, rate-limit de login, verificación pública con PII.
`modulos_uni.py`: acta cerrada con materia nueva, recalificación de extraordinarios, duplicados beca/baja/credencial, beca rechazada conserva descuento, condonación post-pago, aprobación de documento sin archivo, reinscripción sin materias y concurrencia, CEP cruzado, tolerancia de centavos, CSV injection, fechas inválidas, auditoría faltante, deadlock de baja.
`comprobantes_pdf.py`/`database.py`: folios inmutables, desglose base/beca/recargo en PDF, emoji, hashes.

**Requiere CHAT:**
`agentes_uni.py`: fuga de instrucciones/prompt, nombres de materias corruptos, enrutamiento de preguntas compuestas (beca+deuda), guía de becas y precios de extraordinarios.

**Fallo de suite no atribuible a FRONT (5 al cierre):**
- `tests/test_uniflow.py::test_servicio_social_permisos_y_reglas` — reportar 40 h como alumno devuelve `400` (esperado `200`).
- `tests/test_uniflow.py::test_titulacion_rechazada_7o_y_acta_pdf_409_si_no_aprobada` — titulación de Alejandro devuelve `200` (esperado `409`).
- `tests/test_uniflow.py::test_modulos_bajas_y_reinscripcion` — reinscripción de Control devuelve `409` (esperado `200`).
- `tests/test_uniflow.py::test_modulos_docente_calificaciones_actas_y_extraordinarios` — pago de extraordinario por alumno devuelve `403` (esperado `200` en el test viejo; el `403` coincide con el endurecimiento de RBAC de AGY).
- `tests/test_uniflow.py::test_modulos_expediente_credencial_reportes_notificaciones_y_sw` — revisión documental por Control devuelve `409` (esperado `200`).

Son archivos/tests de AGY; no se modificaron.

## 4. Notas de verificación

- Pruebas propias: `.venv/bin/pytest -q tests/test_r3_front.py` → **15 passed**.
- Servidor manual en puerto **8003** con `UNIFLOW_DB_PATH=/tmp/uf_front.db UNIFLOW_COMPROBANTES_DIR=/tmp/uf_front_comp`: `GET /` → `200`, `GET /sw.js` → `200`; el HTML servido no contiene `Admin2026!` ni `data-pass`. Servidor detenido y temporales eliminados.
- `node --check static/app.js` y `node --check static/sw.js` → sin errores de sintaxis.
- No se tocó `uniflow.db`, ni el servidor del puerto 8000, ni `.env`, ni tests/archivos de otros dueños.
