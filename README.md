# UniFlow · Sistema Universitario — Portal multi-agente de Servicios Escolares con IA local

**Qué es:** UniFlow es un prototipo funcional de portal de Servicios Escolares para una
universidad, con backend FastAPI + SQLite, frontend PWA, control de acceso por roles
(RBAC), reglas de negocio verificables y un chat atendido por agentes de IA que corre
**100 % en local** (sin enviar datos a la nube). El LLM (Bonsai, vía Ollama) solo
*re-redacta en tono amable* texto ya calculado por herramientas deterministas de solo
lectura; un validador anti-alucinación descarta cualquier cifra que el modelo invente.
Incluye flujo documental con firma electrónica de Rectoría, QR y verificación pública
`GET /api/verificar/{folio}` con SHA-256, y una suite de pruebas automatizadas.

## Arquitectura

```mermaid
flowchart LR
    UI["Interfaz PWA (static/)"] --> API["FastAPI (app.py)"]
    API --> COORD["Coordinador (clasifica intención)"]
    COORD --> CE["Agente Control Escolar"]
    COORD --> FIN["Agente Finanzas"]
    COORD --> SS["Agente Servicio Social"]
    COORD --> TIT["Agente Titulación"]
    COORD --> GEN["Agente Coordinador"]
    CE & FIN & SS & TIT & GEN --> TOOLS["Herramientas de solo lectura (@tool)"]
    TOOLS --> DB[(SQLite WAL)]
    TOOLS --> VAL["Validador anti-alucinación"]
    VAL --> BONSAI["Bonsai local (Ollama) — solo re-redacta tono"]
    VAL --> RESP["Respuesta verificada"]
```

El grueso del valor es **determinista**: recuperación de datos, reglas de negocio
(créditos, titulación, SPEI/CLABE, servicio social, becas/recargos), control de acceso,
guardias de seguridad y plantillas de respuesta. El LLM **nunca produce cifras**.

## Cómo ejecutarlo

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # 1. entorno
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8000                # 2. servidor
```

Requiere [Ollama](https://ollama.com) corriendo con el modelo `bonsai-2:2b`
(`ollama pull bonsai-2:2b`). Abre `http://localhost:8000` y usa las credenciales de
[`docs/DEMO_CREDENCIALES.md`](docs/DEMO_CREDENCIALES.md).

## Pruebas

```bash
.venv/bin/pytest -q
```

## Límites honestos

- La conciliación bancaria **SPEI con Banxico** y el timbrado/registro de pagos en
  `POST /api/pagos/spei` son **simulados para demostración** (validan CLABE de 18 dígitos
  con el algoritmo oficial, monto exacto y unicidad de la clave de rastreo CEP, **sin**
  conexión a red bancaria real).
- La **firma electrónica de Rectoría** es demostrativa (sin e.firma / PKCS#7 / NOM-151).
- No hay CFDI 4.0, multi-tenant, HTTPS propio, respaldo ni soporte SLA: es un **prototipo
  técnico**, no un producto escolar comercial listo.

## Seguridad, Reglas de Negocio y Chatbot

1. **Autenticación y Aislamiento (`Authorization: Bearer <token>`):**
   - Contraseñas y NIPs almacenados con hash PBKDF2-HMAC-SHA256 y sal aleatoria (`hashlib.pbkdf2_hmac`).
   - Sesiones con expiración en SQLite (`sesiones`).
   - Un alumno solo puede consultar/gestionar su propia matrícula (otra → `403`); rutas administrativas (`/api/db/*`, `/api/coordinacion/monitor`, `/api/reset-demo`) son exclusivas de personal (`403` para alumnos, `401` sin token).
2. **Chatbot y Crew de Auditoría en Solo Lectura:**
   - El chatbot y el crew de auditoría utilizan exclusivamente herramientas físicamente de solo lectura.
   - Para consultas de hechos (horas de Servicio Social, adeudos, créditos/calificaciones, horario, titulación y trámites escolares), construye la respuesta determinista con cifras reales y valida cualquier salida del LLM para evitar alucinaciones.
   - Incluye modo **ventanilla** de solo lectura para personal autorizado y responde dudas sobre los módulos habilitados; únicamente trámites fuera de alcance (CFDI 4.0 y cambio de turno/plantel/carrera) remiten a ventanilla presencial.
   - Si el usuario solicita pagar, reportar horas o iniciar titulación desde el chat, el sistema devuelve una acción pendiente para confirmación explícita en la UI.
3. **Reglas de Negocio y Módulos Escolares:**
   - **Créditos y Titulación:** Créditos calculados desde materias `APROBADA` del kárdex. Titulación solo procede si el alumno egresó (plan completo sin materias `CURSANDO`), créditos reales al 100%, pagos conciliados y servicio social liberado. El Acta PDF solo se descarga si está aprobada (`409` en otro caso).
   - **Servicio Social:** El alumno solo puede *reportar* horas (quedan pendientes de validación); acreditar y liberar es exclusivo del personal y requiere ≥ 480 h validadas.
   - **Pagos SPEI, Becas y Recargos:** CLABEs generadas con dígito verificador Banxico válido (pesos 3, 7, 1). `POST /api/pagos/spei` exige monto neto exacto (descontando beca aprobada y sumando recargos no condonados) y clave de rastreo única (`409` si ya fue pagado o duplicado). La UI muestra el **monto neto** de cada cargo y del adeudo total; usa `monto_neto`, `beca_descuento_mxn`, `recargo_mxn` y `adeudo_total_neto` cuando la API los expone, y marca “Requiere AGY” si el campo neto aún no está disponible.
   - **Bajas y Reinscripción:** Alumnos en `BAJA_TEMPORAL` o `BAJA_DEFINITIVA` no pueden pagar ni solicitar constancias de estudios (`409`); la reinscripción exige no tener adeudos ni baja definitiva.
   - **Calificaciones, Actas y Extraordinarios:** Rol `docente` puede capturar calificaciones mientras el acta no esté cerrada por `control_escolar` (`409` tras cierre); extraordinarios ($450 MXN) solo proceden sobre materias `REPROBADA`.
   - **Expediente Documental, Credencial, Reportes y Notificaciones:** Checklist de 5 documentos revisable por Control Escolar, trámite y entrega de credencial escolar, reportes JSON/CSV de adeudos/ingresos y cortes de caja, notificaciones persistentes en BD y Service Worker (`/sw.js`) para el shell estático. El service worker tiene caché **versionado** (`uniflow-shell-v4`), nunca cachea `/api/`, `/comprobantes/` ni `/capturas/`, ignora peticiones con `Authorization` y borra sus cachés al cerrar sesión (`CLEAR_CACHES`).
   - **Documentos Emitidos, Aprobación y Verificación:** Catálogo cerrado de constancias que siguen el flujo `SOLICITADA` (alumno) → `EN_REVISION`/`PENDIENTE_FIRMA` (Control Escolar via `POST /api/constancias/{id}/revisar`) → `LISTA_PARA_DESCARGA` (firma electrónica de Rectoría via `POST /api/constancias/{id}/firmar`), devolviendo `409 Conflict` si se intenta descargar el PDF antes de la firma final. Cada PDF emitido registra `folio`, SHA-256, firma de Rectoría, código QR y verificación pública en `GET /api/verificar/{folio}`. Además, `GET /api/bandeja` y `GET /api/novedades?desde=` alimentan la bandeja de pendientes por rol y el auto-refresco en vivo.

---

## Credenciales demo

Las credenciales de demostración (alumnos, NIP, personal y contraseñas) están documentadas
en [`docs/DEMO_CREDENCIALES.md`](docs/DEMO_CREDENCIALES.md). **No** deben existir en un
despliegue real; se desactivan con `UNIFLOW_DEMO=0`.

## Autor

diegodevxd — [github.com/diegodevxd](https://github.com/diegodevxd)
