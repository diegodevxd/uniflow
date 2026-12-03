# UX Ronda 2 — AGY (Backend y Flujos)

Contrato de endpoints nuevos y actualizados publicado en:
- `auditoria_roles/ux_ronda2/API_NUEVA.md`

---

## Tabla de cambios implementados

| Hallazgo (persona + ID) | Cambio | Archivo:línea | Test |
| --- | --- | --- | --- |
| Toño / Martha (SS-01, SS-02): personal registra horas de Servicio Social (caso Alejandro 440 → 480 h) y validación por reporte | Nuevo endpoint `POST /api/servicio-social/registrar-personal` (`multipart/form-data` con evidencia obligatoria archivo/`evidencia_id`, topes `40 h / 7 días` y `480 h`, mensajes causa+solución), soporte `reporte_id` en `/api/servicio-social/actualizar` y reutilización de helper de carga de imagen | `database.py:4431`, `database.py:5709`, `app.py:679` | `tests/test_ux2_core.py::test_registrar_horas_personal_caso_diego_440_a_480_y_topes`, `tests/test_ux_flujos.py::test_bandejas_semilla_busqueda_novedades_y_servicio_social_claro` |
| Toño / Martha (REING-01, BAJA-01): reingreso tras `BAJA_TEMPORAL`, bloqueo de baja duplicada y cobro en caja aun en baja temporal | Tabla `reingresos_solicitudes` (`uq_reingreso_pendiente_alumno`), endpoints `POST /api/reingresos/solicitar`, `GET /api/reingresos/{matricula}`, `POST /api/reingresos/{id}/resolver` (bloquea con `409` si hay adeudo; reactiva `ACTIVO` y reinscribe al liquidar), bloqueo de segunda `BAJA_TEMPORAL` (`409`) y permiso de cobro en `BAJA_TEMPORAL` vía `POST /api/caja/cobrar` (sin romper `409` de SPEI alumno) | `database.py:392`, `database.py:5867`, `database.py:5938`, `database.py:2527`, `modulos_uni.py:775`, `modulos_uni.py:1142`, `modulos_uni.py:1159`, `modulos_uni.py:1175` | `tests/test_ux2_core.py::test_reingreso_desde_baja_temporal_caja_y_bandeja` |
| Toño / Lupita (EXT-01): extraordinarios con materias `CURSANDO` mezcladas | Exposición de `materias_elegibles_extraordinario` (en `/api/alumnos/{matricula}/resumen`) y `materias_elegibles` (en `GET /api/extraordinarios/{matricula}`) filtradas estrictamente a estatus `REPROBADA` sin extraordinario activo | `database.py:2527`, `modulos_uni.py:1779`, `modulos_uni.py:1839` | `tests/test_ux2_core.py::test_extraordinarios_solo_reprobadas_y_beca_porcentaje_real` |
| Lupita (BECA-01): beca aprobada mostraba `0%` en pagos/adeudo | Exposición explícita de `beca_pct` y `porcentaje_beca` en cada pago y elemento de `adeudo_neto.conceptos` | `database.py:1311`, `database.py:1358` | `tests/test_ux2_core.py::test_extraordinarios_solo_reprobadas_y_beca_porcentaje_real` |
| Lupita (CONST-LEGACY-01): constancias legacy `"Emitida Digital"` descargables sin firma de Rectoría | Migración automática idempotente en `_aplicar_migraciones_esquema(conn)` (`'Emitida Digital'` sin `firmado_por` → `'PENDIENTE_FIRMA'`) y bloqueo estricto de PDF hasta `LISTA_PARA_DESCARGA` con firma de Rectoría | `database.py:392`, `comprobantes_pdf.py:762` | `tests/test_ux2_core.py::test_migracion_legacy_emitida_digital_y_bandeja_completa_corte_hoy_y_nip` |
| Martha / Don Ramón (BANDEJA-01, NOV-01, IDEM-01): trámites invisibles en `/api/bandeja`, error SQL en `/api/novedades` de alumno y doble clic | Unificación en `/api/bandeja` y `/api/novedades` de `REINGRESO`, `DOCUMENTO_EXPEDIENTE`, `TITULACION`, `EXTRAORDINARIO_PAGO`, `EXTRAORDINARIO_CALIFICAR` (manteniendo aislamiento estricto de `rectoria`), previews `evidencia_url`, corrección SQL `notificaciones.creado_en AS fecha`, endpoint `POST /api/titulacion/solicitar`, tabla `idempotencia_operaciones` (`Idempotency-Key`) e idempotencia natural en constancias/reingreso/expediente | `database.py:5223`, `database.py:5585`, `database.py:5670`, `database.py:5692`, `database.py:4948`, `database.py:5054`, `database.py:6319`, `app.py:725`, `app.py:850`, `app.py:878`, `modulos_uni.py:2032` | `tests/test_ux2_core.py::test_bandeja_unificada_documentos_titulacion_y_extraordinarios`, `tests/test_ux_flujos.py::test_rectoria_aislamiento_estricto_y_bandeja` |
| Don Ramón (CAJA-01, CORTE-01): cobro de ventanilla sin CEP, folio `CAJA-UNI-*` y corte del día inflado por histórico | Nuevo `POST /api/caja/cobrar` (`EFECTIVO`/`TARJETA`/`TRANSFERENCIA`, folio `CAJA-UNI-...`, recibo PDF inmediato e idempotencia) y nuevo `GET /api/cortes-caja/hoy` de solo lectura (sin histórico) | `database.py:6131`, `modulos_uni.py:2558`, `modulos_uni.py:2586` | `tests/test_ux2_core.py::test_migracion_legacy_emitida_digital_y_bandeja_completa_corte_hoy_y_nip` |
| Don Ramón (ALUM-01, ERR-422): alta con NIP devuelto, edición/restablecer NIP con bitácora y errores `422` entendibles | `crear_alumno_db` + `POST /api/db/alumnos/crear` soporta `generar_nip: true` / `nip: "AUTO"` (conservando `"1234"` por defecto para compatibilidad) y siempre retorna `nip_inicial` + `mensaje`; nuevos `POST /api/alumnos/{matricula}/editar` y `POST /api/alumnos/{matricula}/restablecer-nip`; handler `422` en español con `jsonable_encoder` | `database.py:3099`, `database.py:6235`, `database.py:6280`, `app.py:258`, `app.py:1358`, `app.py:1379` | `tests/test_ux2_core.py::test_migracion_legacy_emitida_digital_y_bandeja_completa_corte_hoy_y_nip`, `tests/test_ux2_core.py::test_bandeja_unificada_documentos_titulacion_y_extraordinarios` |
| Cambio de marca (sin nombre institucional) | Verificación de limpieza total de del nombre institucional anterior en todo el repositorio | Todo el repositorio | `búsqueda del nombre institucional anterior` → `0` coincidencias |

---

## Notas de coordinación (fuera del ownership AGY)

- **Requiere OpenCode-FRONT (`static/*`):**
  1. Integrar los nuevos flujos en UI según `auditoria_roles/ux_ronda2/API_NUEVA.md`:
     - Mostrar `nip_inicial` retornado al crear alumno y opción `generar_nip: true`, además de botones de **Editar alumno** (`POST /api/alumnos/{matricula}/editar`) y **Restablecer NIP** (`POST /api/alumnos/{matricula}/restablecer-nip`).
     - Usar `POST /api/caja/cobrar` y `GET /api/cortes-caja/hoy` en la vista de Caja/Ventanilla (Don Ramón).
     - En Servicio Social de personal, permitir registrar horas con evidencia vía `POST /api/servicio-social/registrar-personal` (`multipart/form-data`).
     - En alumno `BAJA_TEMPORAL`, mostrar botón de solicitud de reingreso (`POST /api/reingresos/solicitar`) y en Titulación botón `POST /api/titulacion/solicitar`.
     - Leer `materias_elegibles_extraordinario` / `materias_elegibles`, `beca_pct` / `porcentaje_beca` y nuevas categorías de `/api/bandeja` (`REINGRESO`, `DOCUMENTO_EXPEDIENTE`, `TITULACION`, `EXTRAORDINARIO_PAGO`, `EXTRAORDINARIO_CALIFICAR`) junto con `evidencia_url`.
     - Enviar header `Idempotency-Key` en acciones de clic único sensibles.
  2. Nota observada en suite existente: `tests/test_r5_core.py::test_r5_beca_100_cubre_cargo_no_adeudo_reinscripcion_y_ui_estados` falla actualmente en `tests/test_r5_core.py:140` esperando la cadena literal `["SOLICITADA", "PENDIENTE", "APROBADA"]` dentro de `static/app.js` (propiedad de OpenCode-FRONT).

- **Requiere OpenCode-CHAT (`agentes_uni.py` / `tests/test_*_chat.py`):**
  1. Nota observada al correr `tests/test_uniflow.py`: `test_chat_precision_determinista_y_fallback_alucinacion` (`tests/test_uniflow.py:730`) espera la frase `"pendientes de validación por el personal: 0"` en la respuesta determinista de `agentes_uni.py` (propiedad de OpenCode-CHAT).
  2. Si el asistente responde dudas sobre reingreso, caja/ventanilla, NIP inicial o extraordinarios, puede apoyarse en los nuevos datos expuestos en `obtener_resumen_alumno` (`reingresos`, `materias_elegibles_extraordinario`, `beca_pct`).
