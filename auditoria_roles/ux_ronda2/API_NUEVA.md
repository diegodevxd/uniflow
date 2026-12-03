# API_NUEVA.md — Contrato de Endpoints Nuevos y Actualizados (UX Ronda 2 · AGY)

> Documento vivo publicado por **AGY (Backend)** para coordinación con **OpenCode-FRONT** y **OpenCode-CHAT**.
> Regla general: todos los errores `400` / `409` / `422` devuelven `detail` legible en español con **causa y solución** cuando aplica. Las operaciones `POST` de aprobación/rechazo/cobro soportan el header opcional `Idempotency-Key` e idempotencia ante doble clic con la misma decisión.

---

## 1. Servicio Social por Personal (Registro en nombre del alumno)

### `POST /api/servicio-social/registrar-personal`
- **Roles:** `control_escolar`, `coordinacion`, `admin` (otros roles → `403`).
- **Content-Type:** `multipart/form-data`
- **Campos Form / File:**
  - `matricula`: string (obligatorio)
  - `horas`: int (`1..480`, respeta tope semanal de `40 h` cada 7 días y meta de `480 h`)
  - `actividad`: string (mín. 5 caracteres)
  - `observaciones`: string (opcional)
  - `validar_directamente`: bool (`true` por defecto; deja el reporte en `VALIDADO` y suma a `horas_acumuladas`)
  - `archivo`: imagen `PNG` / `JPG` / `JPEG` / `WEBP` ≤ 5 MB (**obligatorio si no se manda `evidencia_id`**)
  - `evidencia_id`: int (opcional si se adjunta `archivo`)
- **Respuesta `200 OK`:**
```json
{
  "ok": true,
  "reporte_id": 14,
  "estado_reporte": "VALIDADO",
  "horas_registradas": 40,
  "horas_validadas_totales": 480,
  "horas_pendientes": 0,
  "horas_faltantes": 0,
  "evidencia_id": 25,
  "evidencia_url": "/capturas/UNI-2023-001_20261201_abc.png",
  "mensaje": "Se registraron y validaron 40 h para UNI-2023-001. Total acumulado: 480/480 h (faltan 0 h).",
  "servicio_social": { "matricula": "UNI-2023-001", "horas_acumuladas": 480, "horas_pendientes_validacion": 0 }
}
```
- **Errores explícitos (`400`):** falta evidencia, exceso de tope semanal (`40 h` en 7 días con horas disponibles restantes), o exceso de meta (`480 h`).

### Actualización a `POST /api/servicio-social/actualizar`
- Campo opcional añadido al JSON: `"reporte_id": int | null` para validar (`acreditar_horas`) o rechazar (`rechazar_horas`, exige `observaciones` >= 5 caracteres como motivo) un reporte específico.

---

## 2. Reingreso desde Baja Temporal (`BAJA_TEMPORAL`)

### `POST /api/reingresos/solicitar`
- **Roles:** `alumno` (solo propia matrícula), `control_escolar`, `coordinacion`, `admin`.
- **Body JSON:** `{ "matricula": "UNI-2023-001", "motivo": "Retomo estudios este periodo" }`
- **Reglas:** solo procede si `estado_academico == "BAJA_TEMPORAL"` (otro estado → `409` con causa + siguiente paso). No permite duplicados `PENDIENTE`.
- **Respuesta `200 OK`:**
```json
{
  "ok": true,
  "id": 3,
  "matricula": "UNI-2023-001",
  "estado": "PENDIENTE",
  "adeudo_total_neto": 0.0,
  "puede_reactivar_ahora": true,
  "mensaje": "Solicitud de reingreso enviada a Control Escolar."
}
```

### `POST /api/reingresos/{reingreso_id}/resolver`
- **Roles:** `control_escolar`, `coordinacion`, `admin`.
- **Body JSON:** `{ "decision": "AUTORIZADA" | "RECHAZADA", "motivo": "...", "observaciones": "..." }`
- **Reglas:**
  - `RECHAZADA`: exige `motivo` o `observaciones` de ≥ 5 caracteres.
  - `AUTORIZADA`: si existe adeudo neto > 0 → `409` indicando monto y cómo liquidar en Caja (`POST /api/caja/cobrar`). Si adeudo = 0 → reactiva `estado_academico = "ACTIVO"`, cierra acta inconclusa de la baja temporal si aplica y reinscribe al siguiente cuatrimestre (o reactiva en el último cuatrimestre si ya lo cursaba).
  - Idempotente ante doble clic con la misma decisión final (`200`, `"idempotente": true`).
- **Respuesta `200 OK`:**
```json
{
  "ok": true,
  "id": 3,
  "matricula": "UNI-2023-001",
  "estado": "AUTORIZADA",
  "estado_academico_actual": "ACTIVO",
  "nuevo_cuatrimestre": 8,
  "grupo_asignado": "ISC 8A",
  "mensaje": "Reingreso autorizado: alumno reactivado en 8° cuatrimestre (grupo ISC 8A)."
}
```

### `GET /api/reingresos/{matricula}`
- **Roles:** `alumno` (propia) o `ADMIN_STAFF_ROLES`.
- **Respuesta `200 OK`:** `{ "matricula": "...", "estado_academico": "...", "reingresos": [...] }`.

---

## 3. Extraordinarios: solo materias `REPROBADAS` elegibles

### Actualización a `GET /api/alumnos/{matricula}/resumen` y `GET /api/extraordinarios/{matricula}`
- Se agrega el campo **`materias_elegibles_extraordinario`**: lista filtrada exclusivamente con materias cuyo estado real en kárdex es `"REPROBADA"` y no tienen extraordinario activo/acreditado. **Nunca incluye materias `CURSANDO` ni `APROBADA`.**
- También `GET /api/alumnos/{matricula}/resumen` incluye `"reingresos": [...]`, `"capturas"` con `"url": "/capturas/..."`, `"expediente_documentos"` con `"archivo_url"`, `"servicio_social_reportes"` con `"evidencia_url"`, y cada elemento de `"pagos"` y `"adeudo_neto.conceptos"` ahora expone **`"beca_pct"` y `"porcentaje_beca"`** (p. ej. `50`, nunca `0` cuando hay beca aprobada).
- **Migración de constancias heredadas (`"Emitida Digital"`):** `init_db()` migra constancias sin `firmado_por` a `PENDIENTE_FIRMA` y bloquea cualquier descarga PDF (`409`) hasta que Rectoría firme (`LISTA_PARA_DESCARGA`).
- **Errores `422` en español:** las respuestas `422` incluyen `"mensaje"` en español legible además de `"detail"` traducido (`msg_es`).

---

## 4. Bandeja Unificada Completa y Novedades

### Actualización a `GET /api/bandeja?q=<busqueda>&tipo=<categoria>`
- **Roles:** todos los de `STAFF_ROLES` (`control_escolar`, `finanzas`, `coordinacion`, `rectoria`, `docente`, `admin`).
- **Categorías devueltas por rol:**
  - `control_escolar`: `CONSTANCIA_REVISION`, `SERVICIO_SOCIAL`, `REINGRESO`, `BAJA`, `CREDENCIAL`, `DOCUMENTO_EXPEDIENTE`, `TITULACION`
  - `finanzas`: `BECA`, `EXTRAORDINARIO_PAGO`
  - `rectoria`: **exclusivamente** `CONSTANCIA_FIRMA`, `TITULACION_FIRMA`
  - `coordinacion`: `CONSTANCIA_REVISION`, `SERVICIO_SOCIAL`, `REINGRESO`, `BAJA`, `DOCUMENTO_EXPEDIENTE`, `TITULACION`
  - `docente`: `EXTRAORDINARIO_CALIFICAR`
  - `admin`: todas las anteriores
- Cada ítem incluye `id`, `entidad_id`, `categoria`, `area`, `matricula`, `alumno_nombre`, `carrera`, `titulo`, `detalle`, `estado`, `fecha`, `tiene_evidencia`, `evidencia_id`, `evidencia_url`, `accion_principal`, `accion_label`.

### Actualización a `GET /api/novedades?desde=<timestamp>`
- **Roles:** cualquier usuario autenticado.
- Devuelve `servidor_ts`, `pendientes_total`, `por_categoria` (mapa categoría → conteo) y `recientes`.

---

## 5. Caja / Ventanilla, Corte de Caja de Hoy, Titulación, Edición de Alumno y NIP

### `POST /api/caja/cobrar`
- **Roles:** `finanzas`, `coordinacion`, `admin`.
- **Body JSON:** `{ "matricula": "UNI-2023-001", "cuatrimestre": 7, "metodo_pago": "EFECTIVO" | "TARJETA" | "TRANSFERENCIA", "monto": 3450.0, "observaciones": "..." }`
- Permite cobrar incluso cuando el alumno está en `BAJA_TEMPORAL` (solo bloquea `BAJA_DEFINITIVA`), sin requerir clave bancaria CEP en efectivo/tarjeta; emite folio `CAJA-UNI-...` y recibo PDF (`/api/comprobantes/pago/{matricula}/{cuatrimestre}`).

### `GET /api/cortes-caja/hoy`
- **Roles:** `finanzas`, `coordinacion`, `admin`.
- Solo lectura (no crea corte nuevo ni mezcla histórico). Devuelve operaciones del día actual, `total_ingresos_mxn`, `total_operaciones` y `desglose_metodos`.

### `POST /api/titulacion/solicitar`
- **Roles:** `alumno` (propia) o `control_escolar`, `coordinacion`, `admin`.
- **Body JSON:** `{ "matricula": "UNI-2023-002" }`
- Verifica requisitos reales; si faltan → `409` con lista `faltantes`. Si cumple → deja `tramites_titulacion.estado = "SOLICITADA"` para aparecer en la bandeja de Control Escolar.

### `POST /api/db/alumnos/crear`, `POST /api/alumnos/{matricula}/editar` y `POST /api/alumnos/{matricula}/restablecer-nip`
- **Roles:** `control_escolar`, `coordinacion`, `admin`.
- Alta (`POST /api/db/alumnos/crear`): acepta `generar_nip: true` (o `nip: "AUTO"`) para generar aleatoriamente un NIP de 4 dígitos (si se omite conserva `"1234"` por compatibilidad) y **siempre** devuelve `"nip_inicial"` + `"mensaje"` para entregar al alumno.
- Editar body JSON: `{ "nombre": "...", "carrera": "...", "plantel": "...", "turno": "MATUTINO"|"VESPERTINO", "motivo": "..." }`.
- Restablecer NIP body JSON: `{ "nuevo_nip": "1234" }` (opcional; si se omite genera NIP numérico de 4 dígitos y devuelve `nip_temporal`).
