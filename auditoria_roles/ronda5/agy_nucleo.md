# Auditoría Ronda 5 — AGY (Núcleo + UI)

**Fecha:** 2026-12-01  
**Área:** Núcleo backend, reglas financieras/académicas, PDFs/SHA-256, validación de fechas e interfaz PWA (`database.py`, `modulos_uni.py`, `app.py`, `comprobantes_pdf.py`, `static/app.js`, `tests/test_r3_front.py`, `tests/test_r4_core.py`, `tests/test_r5_core.py`)  
**Puerto de verificación propio:** `8001` con `UNIFLOW_DB_PATH` y `UNIFLOW_COMPROBANTES_DIR` aislados en `/tmp` (puerto `8000` y `uniflow.db` intactos).  
**Fuente auditada:** los 4 reportes de `auditoria_roles/ronda4_auditoria/` (`estudiante_1_alejandro.md`, `estudiante_2_carlos.md`, `servicios_escolares_1_control.md`, `servicios_escolares_2_finanzas.md`), incluyendo hallazgos nuevos, observaciones de "qué falta para 10" y elementos ya cubiertos por R4b.

---

## 1. Matriz Completa de Hallazgos (Ronda 4 → Ronda 5)

| Hallazgo (reporte + ID) | Resumen | Estado | Archivo:línea | Test |
|---|---|---|---|---|
| **E1 R4-1** (`estudiante_1_alejandro.md`, Top 5 #1) | UI becas comparaba `"PENDIENTE"` vs estado real `"SOLICITADA"`; Finanzas no veía botones Aprobar/Rechazar y alumno no veía aviso de trámite ni `"CONCLUIDA"`. | ✅ Corregido | `static/app.js:46-48,1018-1055` | `tests/test_r3_front.py::test_no_hay_herramientas_de_personal_en_flujo_alumno`, `tests/test_r5_core.py::test_r5_beca_100_cubre_cargo_no_adeudo_reinscripcion_y_ui_estados` |
| **E1 R4-2** (`estudiante_1_alejandro.md`, Top 5 #2) | Consulta de becas en chat (`agentes_uni.py`) solo filtraba `APROBADA`/`PENDIENTE` e ignoraba `SOLICITADA`/`CONCLUIDA`. | ⏭️ Requiere CHAT | `agentes_uni.py` (fuera de alcance AGY) | Ver `tests/test_r5_chat.py` (CHAT) |
| **E1 R4-3** (`estudiante_1_alejandro.md`, Top 5 #4) | Cerrar acta vacía de cuatrimestre futuro (`> cuatrimestre_actual`) + reinscripción dejaba el 9.º acta en `CERRADA` bloqueando captura docente. | ✅ Corregido | `modulos_uni.py:899-919,1349-1356` | `tests/test_r5_core.py::test_r5_captura_cierre_validan_plan_y_sin_materias_fantasma` |
| **E1 R4-4** (`estudiante_1_alejandro.md`, Top 5 #3) | Folio de liberación SS (`SS-UNI-...`) devolvía `404` en `/api/verificar/{folio}` hasta descargar primero el PDF. | ✅ Corregido | `app.py:567-572`, `comprobantes_pdf.py:556-610` | `tests/test_r5_core.py::test_r5_hash_verificar_ss_inmediato_y_folio_caja_sin_cep_admin` |
| **E1 §4 Obs** (`estudiante_1_alejandro.md`, Top 5 #5) | Créditos totales del plan (`320`) no cuadraban al avanzar 8.º y 9.º (`264+40+40=344 > 320`). | ✅ Corregido | `database.py:2462,2768-2869` | `tests/test_r5_core.py::test_r5_reingreso_cierra_acta_y_planes_creditos_cuadran_exactos` |
| **E1 §6.1 #2** (`estudiante_1_alejandro.md`, B18) | Módulos de horarios, grupos y aulas dinámicos en sustitución de estáticos. | ✅ Resuelto en R4b | `database.py:116-140,2870-3195`, `modulos_uni.py:2110-2445` | `tests/test_r4b_core.py` (`4 passed`) |
| **E2 N1** (`estudiante_2_carlos.md`, Top 5 #1) | Beca 100% dejaba cargo `$0.00` en `PENDIENTE` impagable (`monto>0`), bloqueando reinscripción y Constancia de No Adeudo (`409`). | ✅ Corregido (`CUBIERTO_POR_BECA`) | `database.py:31,821,1035-1097,1145,2047`, `modulos_uni.py:349-396,466-486`, `comprobantes_pdf.py:396-545`, `static/app.js:34` | `tests/test_r5_core.py::test_r5_beca_100_cubre_cargo_no_adeudo_reinscripcion_y_ui_estados`, prueba en vivo `:8001` |
| **E2 N2** (`estudiante_2_carlos.md`, Top 5 #2) | Reinscripción repetía los mismos 4 nombres de materias en 5.º–8.º cuatrimestre. | ✅ Corregido | `database.py:2602-2869` (`_PLANES_ESTUDIO`) | `tests/test_r5_core.py::test_r5_reingreso_cierra_acta_y_planes_creditos_cuadran_exactos` |
| **E2 N3** (`estudiante_2_carlos.md`, Top 5 #3) | Plantilla de chat sobre baja temporal decía "tras cerrar el acta" en reingreso. | ⏭️ Requiere CHAT | `agentes_uni.py` (fuera de alcance AGY) | Ver `tests/test_r5_chat.py` (CHAT) |
| **E2 N4** (`estudiante_2_carlos.md`, Top 5 #4) | Crew de auditoría mezclaba segunda y tercera persona. | ⏭️ Requiere CHAT | `agentes_uni.py` (fuera de alcance AGY) | Ver `tests/test_r5_chat.py` (CHAT) |
| **E2 §2.4 Obs #1** (`estudiante_2_carlos.md`, Top 5 #5) | Documentos iniciales sembrados en estado `APROBADO` tenían `captura_id = NULL`. | ✅ Corregido | `database.py:1597-1617` | `tests/test_r3_core.py`, `tests/test_uniflow.py` |
| **E2 §2.4 Obs #2** (`estudiante_2_carlos.md`, Top 5 #5) | Boletas 5.ª–8.ª mostraban horario estático "LAD 4A". | ✅ Resuelto en R4b | `comprobantes_pdf.py:341`, `modulos_uni.py:845` | `tests/test_r4b_core.py::test_r4b_alta_y_reinscripcion_asignan_grupo_y_horario_real` |
| **SE1 R4-1** (`servicios_escolares_1_control.md`, Top 5 #1) | Captura/cierre docente y `POST /api/docente/asignaciones` (comodín `cuatrimestre=0`) permitían crear materia fantasma en 9.º/12.º a alumno de 2.º. | ✅ Corregido | `database.py:2872-2920`, `modulos_uni.py:1152-1356` | `tests/test_r5_core.py::test_r5_captura_cierre_validan_plan_y_sin_materias_fantasma`, `tests/test_r4_core.py` |
| **SE1 R4-2** (`servicios_escolares_1_control.md`, Top 5 #2) | Re-condonar un recargo devolvía `200` y sobrescribía `recargo_condonado_mxn` de `$340` a `$0.00`. | ✅ Corregido (`409` idempotente) | `modulos_uni.py:629-667` | `tests/test_r5_core.py::test_r5_condonacion_idempotente_sin_cero_y_fechas_calendario_validas` |
| **SE1 R4-3** (`servicios_escolares_1_control.md`, Top 5 #3) | Reingreso desde `BAJA_TEMPORAL` pasaba materias a `BAJA` pero dejaba `actas_cuatrimestres` en `ABIERTA`. | ✅ Corregido | `modulos_uni.py:879-898` | `tests/test_r5_core.py::test_r5_reingreso_cierra_acta_y_planes_creditos_cuadran_exactos` |
| **SE1 R4-4** (`servicios_escolares_1_control.md`, Top 5 #4) | Chat omitía columnas CSV, `ip_origen`/`sesion_id` y negativa completa a `docente` (trazabilidad `fuentes` en UI ya cubierta en R4b). | ⏭️ Requiere CHAT (UI `fuentes` ✅ en R4b) | `agentes_uni.py` / `static/app.js:2045` | `tests/test_r4b_core.py` (UI `fuentes`); chat en `tests/test_r5_chat.py` |
| **SE1 §6.2 #5** (`servicios_escolares_1_control.md`, Top 5 #5) | Credencial aceptaba salto `SOLICITADA → ENTREGADA` sin estados intermedios; sin bandeja global/paginación extra. | ➖ Compatibilidad conservada | `modulos_uni.py:1654-1665` | `tests/test_uniflow.py:1144-1151` valida transición `EN_IMPRESION → ENTREGADA` |
| **SE2 NB1** (`servicios_escolares_2_finanzas.md`, Top 5 #3) | Hash público de `/api/verificar/{folio}` para SS (y si se regenera cualquier PDF en disco) difería del PDF servido. | ✅ Corregido | `database.py:895-916`, `comprobantes_pdf.py:45-56,360,556-610,693,873,929` | `tests/test_r5_core.py::test_r5_hash_verificar_ss_inmediato_y_folio_caja_sin_cep_admin`, prueba en vivo `:8001` |
| **SE2 NB2** (`servicios_escolares_2_finanzas.md`, Top 5 #2) | Condonar recargo `$0.00` devolvía `200` y bloqueaba para siempre `POST /api/pagos/recargos/configurar`. | ✅ Corregido (`409` sin bloquear futuros) | `modulos_uni.py:661-667` | `tests/test_r5_core.py::test_r5_condonacion_idempotente_sin_cero_y_fechas_calendario_validas` |
| **SE2 NB3** (`servicios_escolares_2_finanzas.md`, Top 5 #2) | `fecha_vencimiento` (y demás fechas ISO: `fecha_corte`, `vigencia_inicio/fin`, `periodo`) aceptaba `'2026-13-45'`. | ✅ Corregido (`422`) | `modulos_uni.py:96-114,193-199,2021-2031,2314-2324`, `database.py:3312-3318` | `tests/test_r5_core.py::test_r5_condonacion_idempotente_sin_cero_y_fechas_calendario_validas` |
| **SE2 NB4 / NB5 / NB7 / NB9** (`servicios_escolares_2_finanzas.md`, Top 5 #4) | Truncamiento silencioso en chat (`als[:15]`, `docs[:10]`), omisión en pregunta multi-tema ingresos+cartera y 2.ª persona residual. | ⏭️ Requiere CHAT | `agentes_uni.py` (fuera de alcance AGY) | Ver `tests/test_r5_chat.py` (CHAT) |
| **SE2 NB6** (`servicios_escolares_2_finanzas.md`) | Permitía solicitar beca sobre un periodo ya pagado (`periodo_cuatrimestre=1`) o sin cargos pendientes, dejando solicitud activa atascada. | ✅ Corregido (`409`) | `modulos_uni.py:235-254` | `tests/test_r5_core.py::test_r5_beca_100_cubre_cargo_no_adeudo_reinscripcion_y_ui_estados` |
| **SE2 NB8** (`servicios_escolares_2_finanzas.md`, Top 5 #1) | `POST /api/db/pagos/toggle` inventaba `CEP-ADMIN-...` para pagos en caja/efectivo. | ✅ Corregido (`CAJA-UNI-...` + `VENTANILLA`) | `database.py:705-707,2335-2425`, `modulos_uni.py:2037-2158`, `comprobantes_pdf.py:432-545`, `static/app.js:918-928` | `tests/test_r5_core.py::test_r5_hash_verificar_ss_inmediato_y_folio_caja_sin_cep_admin`, prueba en vivo `:8001` |
| **SE2 §6.1 #4** (`servicios_escolares_2_finanzas.md`, Top 5 #5) | Verificación E2E de transición `EGRESADO → TITULADO` con plan real de 320 créditos y acta verificable. | ✅ Verificado | `tests/test_r4_core.py:85-125` | `tests/test_r4_core.py::test_r4_titulacion_egresado_nuevo_y_sin_adeudo_cero` |
| **Fuera de alcance** (todos los reportes) | Conciliación real Banxico/STP, CFDI 4.0, firma PKCS#7/PKI, registro SEP-DGP y clave externa Jev (`HTTP 401`). | ➖ Fuera de alcance | — | — |

---

## 2. Resumen Cuantitativo y Pruebas Ejecutadas

- **Total de filas auditadas en esta matriz:** **25**
  - **15** `✅ Corregido` en Ronda 5 (AGY)
  - **2** `✅ Resuelto en R4b` (horarios/grupos/aulas dinámicos y `fuentes` en UI)
  - **1** `✅ Verificado` (`TITULADO` con plan real de créditos)
  - **5** `⏭️ Requiere CHAT` (exclusivos de `agentes_uni.py`)
  - **2** `➖ Compatibilidad / Fuera de alcance`
- **Validaciones ejecutadas tras la edición final:**
  - `node --check static/app.js`: `0` errores de sintaxis.
  - `.venv/bin/pytest -q tests/test_r5_core.py`: **5 passed** (`1.87s`).
  - `.venv/bin/pytest -q tests/test_r3_front.py`: **15 passed** (`0.49s`).
  - `.venv/bin/pytest -q` (suite completa del proyecto): **83 passed, 1 warning** (`14.66s`).
  - **Prueba en vivo puerto `8001`** (`UNIFLOW_DB_PATH=/tmp/uf_agy_r5.db`, `UNIFLOW_COMPROBANTES_DIR=/tmp/uf_agy_r5_comp`): `beca100=200 CUBIERTO_POR_BECA`, `CONSTANCIA DE NO ADEUDO=200`, `reinscripcion=200`, `fecha_vencimiento '2026-13-45'=422`, `condonar $0=409`, `captura fantasma c9=403`, `toggle caja=CAJA-UNI-20261201-04FA1E` sin `CEP-ADMIN` y `hash_sha256` coincidente byte a byte (`hash_ok=True`). Puerto `8000` y `uniflow.db` permanecieron intactos.
