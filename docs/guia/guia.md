# UniFlow · Sistema Universitario — Guía de Estudio y Presentación

**Presenta:** Alejandro Cruz Hernández (ISC 7A · Matrícula demo `UNI-2023-001`)  
**Materia:** Agentes de IA · **Profesor:** Maestro Erick  
**Fecha:** 1 de diciembre de 2026  
**Versión:** Ronda 7 + UX Ronda 2 · 86 endpoints REST · 33 tablas SQLite WAL · 152 pruebas `pytest`

> **Cómo actualizar calificaciones y regenerar PDF + Markdown:**  
> Edita la clave `"ux_ronda2"` (y `"ronda6"`/`"ronda7"` si aplica) en [`docs/guia/datos.json`](./datos.json) y ejecuta:  
> `.venv/bin/python docs/guia/generar_guia.py`  
> (Si también quieres refrescar capturas de pantalla: `.venv/bin/python docs/guia/capturar_pantallas.py` usando puerto 8001 y BD en `/tmp`).

---

## Índice

- **Parte A — No Técnica (Coordinación Académica):** [1. Qué es y Firma de Rectoría](#1-qué-es-uniflow-y-el-flujo-real-con-firma-de-rectoría) · [2. Roles y Nueva Vista Celular](#2-roles-nueva-vista-celular-y-ventanilla) · [3. Asistente de Chat](#3-el-asistente-de-chat-actualizado-solo-lectura) · [4. Auditoría Técnica R1–R7](#4-auditoría-técnica-en-7-rondas-4-auditores-de-ia) · [5. Auditoría de Usabilidad con Personas](#5-auditoría-de-usabilidad-con-personas) · [6. Beneficios y Límites](#6-beneficios-comprobados-vs-límites-honestos)
- **Parte B — Técnica (Profesor de Agentes de IA):** [7. Arquitectura](#7-arquitectura-actualizada-del-sistema) · [8. Jev FUNCIONA (API SystemOne noul)](#8-jev-funciona-motor-de-decisiones-tipadas-y-respaldo) · [9. Seguridad e Idempotencia](#9-seguridad-control-de-acceso-e-idempotencia) · [10. Módulos Nuevos](#10-módulos-y-reglas-críticas-nuevas-r7--ux-ronda-2) · [11. Orca y Pytest](#11-metodología-multi-agente-con-orca-y-cobertura-pytest) · [12. Despliegue y Stay-Awake](#12-despliegue-docker--cloudflare-vercel-y-modo-stay-awake)
- **Parte C — Exposición:** [13. Guion de Demo (10 min · 2 Pantallas)](#13-guion-de-demo-en-vivo-10-minutos--dos-pantallas) · [14. 18 Preguntas Probables](#14-18-preguntas-probables-y-respuestas-cortas) · [15. Glosario y Credenciales](#15-glosario-esencial-y-credenciales-demo)

---

# PARTE A — ENFOQUE NO TÉCNICO (Para la Coordinadora)

## 1. Qué es UniFlow y el flujo real con Firma de Rectoría

**UniFlow · Sistema Universitario** digitaliza los trámites escolares entre alumnos (celular) y personal (laptop).

- **Flujo de aprobación con firma de Rectoría:** **Solicitud (`SOLICITADA`) → Control Escolar (`EN_REVISION` / `APROBADA_PARA_FIRMA`) → Firma electrónica de Rectoría (`LISTA_PARA_DESCARGA`)**.
- Ningún documento sin firma puede descargarse (HTTP `409`; también se migran filas legacy `"Emitida Digital"` sin firmante a `PENDIENTE_FIRMA`). Al firmarse, el PDF estampa *"Firmado electrónicamente por Rectoría · Dra. Laura Méndez Ríos, Rectora"*, folio único, código QR y huella SHA-256.

## 2. Roles, Nueva Vista Celular y Ventanilla

- **Vista celular nueva (`390×844`):** el horario por día abre directo en **Hoy** (junto a Mañana y resto de días) y cuenta con barra inferior de **5 destinos** (`Inicio`, `Boletas`, `Pagos`, `Chat`, `Más`) más la hoja desplegable **Más** con **Mis Trámites** (línea de tiempo de 4 etapas), campana y polling automático a `/api/novedades` cada **~10 s**.
- **Roles de personal:** `control` (Bandeja, alta con NIP inicial devuelto, registro SS por personal con evidencia obligatoria, reingreso, actas), `rectoria` (bandeja exclusiva solo de firmas), `finanzas` (**Cobrar en caja** `CAJA-UNI-*` sin CEP sintético aun en `BAJA_TEMPORAL`, **Corte del día** de solo lectura que cuadra con CSV, becas y recargos), `docente` (actas abiertas y extraordinarios) y `coordinacion`/`admin`.

Capturas actualizadas en `docs/guia/capturas/`:
- Celular (`390×844`): `01_login_celular.png`, `02_alumno_celular_inicio_hoy.png`, `03_alumno_celular_tramites.png`, `04_alumno_celular_campana.png`, `05_alumno_celular_chat.png`.
- Laptop (`1366×768`) + PDF: `06_personal_laptop_bandeja_control.png`, `07_personal_laptop_registrar_horas.png`, `08_personal_laptop_alta_nip.png`, `09_personal_laptop_bandeja_rectoria.png`, `10_pdf_constancia_firmada_p1.png`, `11_personal_laptop_caja.png`, `12_personal_laptop_corte.png`.

## 3. El Asistente de Chat Actualizado (Solo Lectura)

- Responde en solo lectura con cifras reales y cita `Fuente: ...`: *"¿ya firmaron mi constancia?"*, *"¿cuánto debo?"*, *"¿qué me toca mañana?"* (usa fecha real `America/Mexico_City`), tolera jerga (`kiero`, `mñn`, `beka`), distingue horas validadas vs. pendientes de SS y opera **modo ventanilla** para personal. Nunca escribe en BD sin confirmación en la UI.

## 4. Auditoría Técnica en 7 Rondas (4 Auditores de IA)

| Ronda | Est. 1 (Alejandro) | Est. 2 (Carlos) | SE 1 (Control) | SE 2 (Finanzas) | Promedio | Hito principal |
|---|---:|---:|---:|---:|---:|---|
| **Ronda 1** | 3.0 | 4.0 | 3.0 | 3.0 | **3.25** | Auditoría inicial: prototipo sin login ni RBAC, pagos y boletas sin validaciones estrictas. |
| **Ronda 2** | 6.5 | 8.0 | 6.5 | 7.0 | **7.00** | Autenticación PBKDF2, aislamiento por matrícula y Fase 2 de 11 módulos escolares. |
| **Ronda 3** | 8.5 | 8.5 | 8.0 | 8.0 | **8.25** | Endurecimiento financiero (CEP único, montos netos), kárdex real y fuga 0/10 en chat. |
| **Ronda 4** | 9.5 | 9.3 | 9.0 | 9.0 | **9.20** | Boletas inmutables versionadas, cierre no destructivo, horarios/grupos dinámicos (R4b). |
| **Ronda 5** | 9.5 | 9.4 | 8.5 | 9.5 | **9.22** | Beca 100% saldada (CUBIERTO_POR_BECA), planes sin repetición (320 cr.), fechas ISO y caja propia. |
| **Ronda 6** | 9.7 | 9.6 | 9.0 | 9.5 | **9.45** | Inscripción por cuatrimestre como fuente única, actas con reapertura autorizada, grupos validados por carrera/plantel/turno y alumna titulada demo. |
| **Ronda 7** | corregida | corregida | corregida | corregida | **sin re-auditar** | Ronda 7 corregida (sin re-auditoría técnica): cambio de marca institucional (cero menciones del acrónimo anterior) y ajustes documentales/chat; se abrió paso a auditoría UX con personas reales. |

Gráfica en `docs/guia/capturas/diag_evolucion_rondas.png`.

## 5. Auditoría de Usabilidad con Personas

Evaluación real sobre interfaz viva con cuatro perfiles de usuario en `auditoria_roles/ux_ronda1/*.md`:

| Persona auditora | Perfil | UX Ronda 1 | UX Ronda 2 |
|---|---|---:|---:|
| **Lupita (Alumna 3.º, vista celular)** | Alumna de 3.er cuatrimestre en celular 390x844. | **6.0 / 10** | **7.5 / 10** |
| **Toño (Alumno que trabaja)** | Alumno trabajador con poco tiempo para trámites presenciales. | **4.5 / 10** | **7.0 / 10** |
| **Lic. Martha (Coordinadora, 58 años)** | Coordinadora académica de 58 años; prioriza claridad, confirmaciones y bandeja. | **3.0 / 10** | **6.5 / 10** |
| **Don Ramón (Auxiliar Caja/Control, 63 años)** | Auxiliar de ventanilla/caja de 63 años; requiere letra grande, NIP al alta y corte exacto. | **3.0 / 10** | **6.0 / 10** |
| **Promedio UX** | Firma de Rectoría con PDF bloqueado, bandeja, campana y refresco en 3–5 s, horario Hoy/Mañana, alta con NIP y caja. Pendiente: vista previa de evidencias, botones en todas las tarjetas, corte por método de pago, edición de datos/NIP y chat más compacto en celular. | **4.12 / 10** | **6.75 / 10** |

Gráfica en `docs/guia/capturas/diag_ux_personas.png`.

**Cambios principales implementados tras UX Ronda 1 (ver `auditoria_roles/ux_ronda2/*.md`):**
- **Lupita (`6.0`):** horario móvil abre en **Hoy**, constancias sin firma migradas/bloqueadas hasta firma de Rectoría, `beca_pct` visible sin `0%`, filtro estricto de extraordinarios a `REPROBADA` y chat con fechas reales + jerga.
- **Toño (`4.5`):** **Mis Trámites** con línea de tiempo, campana + auto-refresco cada 10 s, mensajes persistentes con causa/solución, flujo `POST /api/reingresos/*` y coherencia de topes SS (`40 h / 7 días` + evidencia obligatoria).
- **Lic. Martha (`3.0`):** rol aislado `rectoria`, registro de horas por personal con evidencia (`POST /api/servicio-social/registrar-personal`), bandeja unificada con confirmaciones y persistencia del alumno en foco tras recargar.
- **Don Ramón (`3.0`):** pantallas dedicadas de **Alta de alumno** (NIP en grande + copiar/imprimir), **Cobrar en caja** (`CAJA-UNI-*`), **Corte del día** (solo hoy + CSV), errores `422` en español y accesibilidad (`>= 16 px`, botones `>= 44 px`).

## 6. Beneficios Comprobados vs. Límites Honestos

- **Beneficios:** firma electrónica institucional de Rectoría antes de liberar PDFs, avisos en ~10 s sin F5, ventanilla física + SPEI cero papel, Jev operativo + IA local en GPU de 4 GB VRAM.
- **Límites honestos:** conciliación bancaria SPEI simulada (sin conexión a Banxico/STP), sin timbrado SAT CFDI 4.0 y firma de Rectoría demostrativa (sin certificados PKCS#7 / e.firma ni NOM-151).

---

# PARTE B — ENFOQUE TÉCNICO (Para el Profesor)

## 7. Arquitectura Actualizada del Sistema

Diagrama en `docs/guia/capturas/diag_arquitectura.png`:

- **API (`app.py`, `modulos_uni.py`, `auth_utils.py`):** 86 endpoints FastAPI + Pydantic v2, rol `rectoria`, handler 422 en español (`jsonable_encoder`) e `Idempotency-Key`.
- **Base de datos (`database.py`):** 6,367 líneas, 33 tablas SQLite modo WAL (`reingresos_solicitudes`, `idempotencia_operaciones`, `notificaciones`, `inscripciones_cuatrimestre`, `ledger_financiero`).
- **Agentes (`agentes_uni.py`, `mini_crew_local.py`):** Jev + Ollama (`bonsai-2:2b`) + validadores numéricos deterministas.
- **PDF (`comprobantes_pdf.py`):** PyMuPDF con verificación pública `/api/verificar/{folio}`, QR y SHA-256 sincronizado.

## 8. Jev FUNCIONA: Motor de Decisiones Tipadas y Respaldo

- **Motor activo:** Typesafe SystemOne (`TYPESAFE_MODEL=jev-latest`, que responde como `jev-1.14.0`). Selecciona `agente_destino` (`choice` con umbral `>= 0.70`), `accion_sugerida` y seguridad (`es_consulta_segura`).
- **Por qué dejó de responder antes y cómo se corrigió:** SystemOne modificó su API reemplazando la pregunta booleana por **`"type": "noul"`** (probabilidad `0..1`). Se actualizó `consultar_jev_decision()` en `mini_crew_local.py` para enviar `"type": "noul"` y validar `float(seg.get("noul")) > 0.2`.
- **Respaldo:** guardia local (`INJECTION_GUARD_PATTERNS` y bloqueo de otra matrícula) detiene ataques antes del modelo; si Jev cae o falta clave, el clasificador determinista local asume el ruteo sin excepciones.

## 9. Seguridad, Control de Acceso e Idempotencia

- `PBKDF2-HMAC-SHA256` + sesiones en BD (Docker/local) o tokens firmados **HMAC-SHA256** (`UNIFLOW_STATELESS_AUTH=1` en Vercel) con `UNIFLOW_SESSION_SECRET`.
- Idempotencia por `Idempotency-Key` (`idempotencia_operaciones`), `BEGIN IMMEDIATE`, `ceps_usados` único y trazabilidad completa en `bitacora_agentes`.

## 10. Módulos y Reglas Críticas Nuevas (R7 + UX Ronda 2)

- Aprobación en dos pasos (`Control Escolar → Rectoría`), migración de `"Emitida Digital"` sin firmante, `POST /api/servicio-social/registrar-personal` con evidencia obligatoria, `POST /api/reingresos/*`, `POST /api/caja/cobrar` (`CAJA-UNI-*`), `GET /api/cortes-caja/hoy`, `POST /api/alumnos/{mat}/editar|restablecer-nip`, `POST /api/titulacion/solicitar` y filtrado estricto `REPROBADA` en extraordinarios.

## 11. Metodología Multi-Agente con Orca y Cobertura `pytest`

- División sin colisión entre **AGY** (backend/PDF/BD), **OpenCode-CHAT** (`agentes_uni.py`), **OpenCode-FRONT** (`static/*`) y 4 auditores por ronda técnica y de usabilidad.
- **152 pruebas `pytest`** en la suite integrada y **0 coincidencias** del acrónimo institucional anterior en código y documentos.

## 12. Despliegue: Docker + Cloudflare, Vercel y Modo Stay-Awake

- **Principal (Docker + Túnel):** `./scripts/demo_up.sh` levanta `app` en `:8010` (`network_mode: host`, alcanza `127.0.0.1:11434` con `bonsai-2:2b` y usa `TYPESAFE_API_KEY` para **Jev**) + `cloudflared` HTTPS + LAN.
- **Respaldo (Vercel):** `vercel.json` + `api/index.py` con BD efímera en `/tmp`, **sin LLM ni Jev** y sesiones stateless firmadas con **HMAC-SHA256** (`UNIFLOW_STATELESS_AUTH=1`).
- **Evitar suspensión de la laptop:** `omarchy-toggle-idle stay-awake` y `systemd-inhibit --what=idle:sleep --who="UniFlow" --why="Demo" sleep 7200 &`.

---

# PARTE C — EXPOSICIÓN DE HOY

## 13. Guion de Demo en Vivo (10 minutos · Dos Pantallas)

1. **0:00–1:15 · Celular (`UNI-2023-001`, ver `docs/DEMO_CREDENCIALES.md`):** login limpio, horario móvil que abre en **Hoy** y barra de 5 destinos + hoja **Más**.
2. **1:15–2:30 · Celular · Mis Trámites:** solicitar constancia y mostrar la línea de tiempo en paso 1–2.
3. **2:30–4:30 · Laptop (`control`, ver `docs/DEMO_CREDENCIALES.md`):** Bandeja → aprobar constancia para Rectoría; mostrar **Registrar horas (Personal)** y **Alta con NIP**.
4. **4:30–5:45 · Laptop (`rectoria`, ver `docs/DEMO_CREDENCIALES.md`):** bandeja exclusiva de Rectoría → firmar electrónicamente.
5. **5:45–7:00 · Celular (sin F5):** en ~10 s suena/actualiza la campana; abrir Mis Trámites, descargar el PDF firmado y verificar QR.
6. **7:00–8:45 · Celular · Chat + Jev:** probar `"¿ya firmaron mi constancia?"`, `"¿cuánto debo?"`, `"¿qué me toca mañana?"` y un intento de prompt injection bloqueado.
7. **8:45–10:00 · Laptop (`finanzas`) + Cierre:** cobrar en Caja (`CAJA-UNI-*`), ver Corte del día actualizado y cerrar con evolución R1–R7 y UX personas.

## 14. 18 Preguntas Probables y Respuestas Cortas

1. **¿Firma de Rectoría legal?** Demostrativa (folio, fecha, QR, SHA-256); no es e.firma/PKI ni NOM-151.
2. **¿Si se cae Jev?** Timeout 6.5 s + caché de fallos → conmuta al clasificador determinista local y guardia local.
3. **¿Por qué IA local (`bonsai-2:2b`)?** Privacidad de datos escolares, cero costo por token y ejecución en GTX 1650 (4 GB VRAM).
4. **¿Qué cambió en Jev?** La API SystemOne cambió la pregunta de seguridad a `"type": "noul"` (`0..1`) y se adaptó `mini_crew_local.py`.
5. **¿Descarga antes de firma?** Bloqueada (`409`) hasta `LISTA_PARA_DESCARGA` con firma de Rectoría; PDF verificable vía `/api/verificar/{folio}`.
6. **¿Avisos sin F5?** Polling a `/api/novedades` cada ~10 s con campana y contador.
7. **¿Aislamiento RBAC?** Bearer + validación en servidor (`403`); `rectoria` aislada de caja/docencia/SQL.
8. **¿Chat altera la BD?** No; sus `@tool` son de solo lectura y solo muestra botón de confirmación en UI.
9. **¿Reingreso desde `BAJA_TEMPORAL`?** Solicitud en `/api/reingresos/solicitar`, pago en Caja permitido y reactivación con adeudo $0.
10. **¿Cobro en caja y corte?** `POST /api/caja/cobrar` (`CAJA-UNI-*`) sin CEP y `GET /api/cortes-caja/hoy` de solo lectura que cuadra con el CSV.
11. **¿Extraordinarios con `CURSANDO`?** Corregido: filtra estrictamente estatus `REPROBADA`.
12. **¿Anti-alucinación?** Plantillas Python + `_validar_respuesta_contra_herramientas`.
13. **¿Doble clic / concurrencia?** `BEGIN IMMEDIATE`, `ceps_usados` único global e `Idempotency-Key`.
14. **¿Sesiones en Vercel?** `UNIFLOW_STATELESS_AUTH=1` con tokens firmados HMAC-SHA256.
15. **¿Docker alcanza Ollama?** `network_mode: host` comparte `127.0.0.1:11434` y `:8010`.
16. **¿SQLite WAL vs PostgreSQL?** Portabilidad cero-configuración en demo con ACID; migrable a PostgreSQL en producción.
17. **¿Evitar suspensión de laptop?** `omarchy-toggle-idle stay-awake` y `systemd-inhibit`.
18. **¿Actualizar UX Ronda 2 y regenerar guía?** Editar `"ux_ronda2"` en `docs/guia/datos.json` y correr `.venv/bin/python docs/guia/generar_guia.py`.

## 15. Glosario Esencial y Cuentas Demo

Las contraseñas y NIPs de demostración (`UNIFLOW_DEMO=1`) se consultan en `docs/DEMO_CREDENCIALES.md`. En producción se desactivan con `UNIFLOW_DEMO=0`.

| Perfil | Usuario / Matrícula | Credencial | Estado / Alcance |
|---|---|---|---|
| Alumno 1 (Alejandro) | `UNI-2023-001` | Ver `docs/DEMO_CREDENCIALES.md` | ISC 7.º `ACTIVO`, 216/320 cr., 7.º pend. $3,450, SS 440/480 h |
| Alumno 2 (Sofía) | `UNI-2023-002` | Ver `docs/DEMO_CREDENCIALES.md` | LCP 9.º `EGRESADO`, 310/310 cr., 9.º pend. $3,200, SS 440/480 h |
| Alumno 3 (Carlos) | `UNI-2024-003` | Ver `docs/DEMO_CREDENCIALES.md` | LAD 4.º `ACTIVO` Vespertino, 90/300 cr., 4.º pend. $3,100, SS 200/480 h |
| Alumna 4 (Valeria) | `UNI-2022-004` | Ver `docs/DEMO_CREDENCIALES.md` | ISC 9.º `TITULADO`, 320/320 cr., 9/9 pagos, `TIT-UNI-2026-DEMO04` |
| Control Escolar | `control` | Ver `docs/DEMO_CREDENCIALES.md` | Bandeja, alta con NIP, revisión documental, SS personal, reingresos, actas |
| **Rectoría (Nuevo)** | `rectoria` | Ver `docs/DEMO_CREDENCIALES.md` | Bandeja exclusiva de firma electrónica de constancias y actas |
| Finanzas / Caja | `finanzas` | Ver `docs/DEMO_CREDENCIALES.md` | Cobro en caja (`CAJA-UNI-*`), Corte del día, becas, recargos y CSV |
| Coordinación | `coordinacion` | Ver `docs/DEMO_CREDENCIALES.md` | Monitor tiempo real, bandeja y supervisión integral |
| Docente | `docente` | Ver `docs/DEMO_CREDENCIALES.md` | Captura de calificaciones y extraordinarios pendientes |
| Administrador | `admin` | Ver `docs/DEMO_CREDENCIALES.md` | Supervisión completa, visor SQL, modelos Ollama y reinicio demo |
