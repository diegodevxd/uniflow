# Correcciones Aplicadas — Auditoría UniFlow

**Fecha:** 30/11/2026  
**Alcance:** Remediación de los hallazgos de los 4 reportes en `auditoria_roles/` (`estudiante_1_alejandro.md`, `estudiante_2_carlos.md`, `servicios_escolares_1_control.md`, `servicios_escolares_2_finanzas.md`).  
**Suite de pruebas:** `.venv/bin/pytest -q` (16 pruebas pasando tras Fase 2, incluyendo precisión determinista con LLM monkeypatched, roles/RBAC, reglas de los 11 módulos nuevos e integración con Ollama `bonsai-2:2b`).

---

## 1. Credenciales Demo Sembradas

### Alumnos (`matrícula` + `NIP`)
| Alumno | Matrícula (Alias) | NIP | Estado Inicial Coherente |
|---|---|---|---|
| Alejandro Cruz Hernández | `UNI-2023-001` (`UNI-2023-001`) | `1234` | 7° cuatrimestre de 9 (en curso), 216/320 créditos reales, 6/7 pagos (7° pendiente $3,450), SS 440/480 h, titulación pendiente |
| Sofía Ramírez | `UNI-2023-002` (`UNI-2023-002`) | `5678` | 9° cuatrimestre concluido (egresada), 310/310 créditos reales, 8/9 pagos (9° pendiente $3,200), SS 440/480 h |
| Carlos Mendoza | `UNI-2024-003` (`UNI-2024-003`) | `9012` | 4° cuatrimestre de 9 (en curso), 90/300 créditos reales, 3/4 pagos (4° pendiente $3,100), SS 200/480 h |

### Personal y Administración (`usuario` + `contraseña`)
| Rol | Usuario | Contraseña | Alcance |
|---|---|---|---|
| `control_escolar` | `control` | `Control2026!` | Expedientes, constancias, alta de alumnos, validación y liberación de Servicio Social, titulación |
| `finanzas` | `finanzas` | `Finanzas2026!` | Expedientes, monitor, pagos SPEI, toggle de pagos, becas, recargos/condonación, reportes de ingresos y cortes de caja |
| `coordinacion` | `coordinacion` | `Coord2026!` | Monitor completo, visor SQL, servicio social, titulación, módulos completos y reinicio demo |
| `docente` | `docente` | `Docente2026!` | Captura de calificaciones (actas abiertas) y calificación de exámenes extraordinarios (`403` en monitor/BD/finanzas) |
| `admin` | `admin` | `Admin2026!` | Acceso administrativo completo |

---

## 2. Qué se corrigió por hallazgo

### 2.1 Autenticación, roles y aislamiento por matrícula
- **Endpoints sin sesión (`401`) y acceso cruzado a expedientes ajenos (`403`):**
  - `database.py:250-266` (`hash_secret`, `verify_secret` con `hashlib.pbkdf2_hmac` + `hmac.compare_digest`), `database.py:453-474` (tablas `usuarios` y `sesiones` con expiración), `database.py:1031-1120` (`autenticar_usuario`, `obtener_sesion_por_token`, `cerrar_sesion_por_token`).
  - `app.py:167-215` (`get_current_user` con `HTTPBearer`, `require_staff`, `require_matricula_access`), `app.py:311-337` (`/api/auth/login`, `/api/auth/me`, `/api/auth/logout`).
  - Todas las rutas de expediente, comprobantes (`/api/comprobantes/*`, `/comprobantes/*`, `/capturas/*`), pagos, servicio social, titulación, constancias y chat exigen Bearer token (`401` sin token) y bloquean otra matrícula (`403`).
- **Rutas administrativas expuestas (`/api/db/*`, `/api/coordinacion/monitor`, `/api/reset-demo`, `/api/alumnos`):**
  - `app.py:443-469`, `app.py:900-952`: restringidas por rol (`403` para alumnos, `401` sin token).
  - `database.py:1244-1275`: `obtener_estado_bd` oculta `usuarios`/`sesiones` y bloquea consultas sobre `password_hash`/`sesiones`/`usuarios`.
  - `database.py:1123-1142`: bitácora registra `actor_usuario` y `actor_rol`.
- **UI móvil y conmutador de alumnos:**
  - `static/index.html:12-46`: pantalla de login obligatoria (`#login-screen`).
  - `static/index.html:100-140`, `static/app.js:119-160`, `static/styles.css:117-166`: para rol `alumno` se ocultan las pills de cambio rápido, el selector del drawer, el monitor de coordinación (incluso en `<=600 px`), el visor SQL y "Reiniciar demo". Las descargas PDF usan `fetch` con Bearer token (`static/app.js:76-105`).

### 2.2 Chatbot y Crew de Auditoría sin escrituras no confirmadas
- **Defaults de solo lectura en herramientas de escritura:**
  - `agentes_uni.py:541-585`: `procesar_pago_spei_en_linea(..., confirmar_pago: bool = False)`.
  - `agentes_uni.py:684-715`: `gestionar_servicio_social_digital(..., accion: str = "consultar")`.
  - `agentes_uni.py:928-965`: `ejecutar_titulacion_sin_pago_extra(..., solo_consultar: bool = True)`.
- **Crew de auditoría físicamente de solo lectura:**
  - `agentes_uni.py:1183-1232` (`crear_agentes_auditoria`) y `agentes_uni.py:1631-1692` (`ejecutar_crew_auditoria_completa`) usan únicamente herramientas `consultar_*` sin sentencias `INSERT`/`UPDATE`/`DELETE` (`database.py:540-594`: `calcular_requisitos_titulacion_lectura`).
- **Chat de solo lectura, confirmación explícita y guardias en código:**
  - `agentes_uni.py:1076-1180`: `crear_agentes` entrega únicamente herramientas de lectura; si el usuario pide pagar, reportar horas o titularse, `agentes_uni.py:1299-1340` devuelve `accion_pendiente` para confirmar en la UI (`static/app.js:612-654`).
  - `agentes_uni.py:1235-1253`: guardia contra solicitud de datos de otra matrícula (`_detectar_peticion_otra_matricula`) sin mezclar identidades.
  - `agentes_uni.py:1256-1281`: guardia honesta para trámites no soportados (becas, bajas, cambio de turno/plantel, CFDI, recargos, extraordinarios, credencial, reinscripción, cortes de caja) que remite a ventanilla sin alucinar rutas.
  - `agentes_uni.py:1284-1296`: guardia para preguntas fuera de tema.
  - `agentes_uni.py:94-100` y `1585-1600`: sanitización de códigos internos (`PENDIENTE_REQUISITOS`, `LIBERADO_DIGITAL`, etc.) y resguardo para no omitir materias en boletas con `bonsai-2:2b`.

### 2.3 Reglas de negocio
- **Créditos reales y titulación solo para egresados:**
  - `database.py:511-537`, `540-633`: créditos calculados sumando `creditos` de materias `APROBADA` en `boletas_kardex` (nunca `cuatrimestre * 35`).
  - `database.py:688-790`: Alejandro (7° cuatrimestre) inicia con 6/7 pagos (7° pendiente), 216/320 créditos reales, materias de 7° en `CURSANDO` y sin pagos de 8°/9°.
  - `agentes_uni.py:928-965` y `app.py:533-565`: titulación exige plan completo (`cuatrimestre_actual >= cuatrimestres_plan` sin materias `CURSANDO`), créditos reales al 100%, pagos conciliados y servicio social liberado; para alumno de 7° responde HTTP `409`.
  - `comprobantes_pdf.py:426-441` y `app.py:686-698`: descarga del Acta de Titulación devuelve `409` si la titulación no está `TITULACION_APROBADA_SIN_COBRO_EXTRA`.
- **Servicio social:**
  - `database.py:398-411`: nueva tabla `servicio_social_reportes` y columna `horas_pendientes_validacion`.
  - `agentes_uni.py:684-925` y `app.py:501-530`: alumnos solo pueden `reportar_horas` (quedan pendientes de validación); `acreditar_horas`, `rechazar_horas` y `liberar` devuelven `403` si los invoca un alumno. Personal no puede liberar con `< 480` horas validadas (`409`) ni sumar por encima de 480 (`400`).
- **Pagos SPEI y CLABE válida:**
  - `database.py:228-248`: `calcular_digito_verificador_clabe`, `generar_clabe_valida`, `validar_clabe` (algoritmo Banxico módulo 10, pesos 3,7,1).
  - `database.py:372-383`: `UNIQUE(matricula, cuatrimestre)` y `UNIQUE(clave_rastreo_cep)` en `pagos_cuatrimestres`.
  - `app.py:231-238`, `472-498` y `agentes_uni.py:541-665`: `PagoSpeiRequest` exige `monto > 0` y `clave_rastreo_cep` (`extra="forbid"`), valida monto exacto (`400`), rechaza claves duplicadas o cuatrimestres ya pagados (`409`) y nunca inventa CEP en el servidor. UI (`static/app.js:365-415`) y README aclaran que la conciliación Banxico es simulada.
- **Constancias, documentos emitidos y verificación:**
  - `database.py:31-42` y `295-305`: catálogo cerrado de 4 tipos (`CONSTANCIA DE ESTUDIOS DIGITAL`, `CONSTANCIA PARA BECA ACADÉMICA`, `CONSTANCIA DE NO ADEUDO`, `KÁRDEX DIGITAL CON CALIFICACIONES`).
  - `app.py:568-640`: rechaza tipos fuera del catálogo (`400`), rechaza `CONSTANCIA DE NO ADEUDO` si hay saldo pendiente (`409`) y registra cada documento en `documentos_emitidos` con folio único, SHA-256 y QR (`comprobantes_pdf.py:48-119`).
  - `comprobantes_pdf.py:496-633`: elimina el fallback `id:1` (devuelve `404` si no hay constancia solicitada) y genera Kárdex real con todas las materias y calificaciones cuando se solicita `KÁRDEX DIGITAL CON CALIFICACIONES`.
  - `app.py:340-346` y `database.py:674-696`: endpoint público `GET /api/verificar/{folio}`.
- **Alta de alumnos (`crear_alumno_db`):**
  - `database.py:269-280`, `1554-1682` y `app.py:935-952`: limpia saltos de línea, rechaza HTML (`<`/`>`) con `400`, no fabrica calificaciones ni pagos conciliados históricos, captura `IntegrityError` / duplicados devolviendo `409` (`DuplicateMatriculaError`) y crea usuario alumno para login.

### 2.4 Bugs menores y experiencia UI
- **Boleta con `cuatrimestre <= 0`:** `app.py:643-651` usa `Query(default=None, ge=1, le=12)` → `422`.
- **Capturas corruptas/truncadas:** `app.py:831-843` decodifica con `pymupdf` y valida dimensiones (`tiny.png` de 12 bytes → `400`).
- **Notificación inventada y UI de evidencias:** eliminada la notificación fija de `ESTADÍSTICA II` en `static/app.js:244-292`; agregada carga de evidencias en `static/index.html:243-257` y `static/app.js:835-849`.
- **Folios duplicados `UNI-UNI`:** corregidos a `BOL-UNI-...` y `CONST-UNI-...` (`comprobantes_pdf.py:239`, `app.py:582`).

---

## 3. Verificación con `curl` contra el servidor en puerto 8001 (evidencia post-corrección)

- `GET /api/alumnos`, `GET /api/alumnos/UNI-2023-002/resumen`, `GET /api/coordinacion/monitor`, `GET /api/db/explorer`, `GET /api/comprobantes/constancia/UNI-2023-001` sin token → **HTTP 401**.
- Con token de Alejandro (`UNI-2023-001`):
  - `GET /api/alumnos/UNI-2023-002/resumen` → **HTTP 403**.
  - `GET /api/alumnos`, `GET /api/coordinacion/monitor`, `GET /api/db/explorer`, `POST /api/db/pagos/toggle`, `POST /api/reset-demo` → **HTTP 403**.
  - `POST /api/titulacion/ejecutar` (en 7°) → **HTTP 409**; `GET /api/comprobantes/titulacion/UNI-2023-001` → **HTTP 409**.
  - `POST /api/servicio-social/actualizar` (`liberar` o `acreditar_horas`) → **HTTP 403**.
  - `POST /api/pagos/spei` sin monto/CEP → **HTTP 422**; monto=1/CEP falso → **HTTP 400**; CEP duplicado → **HTTP 409**.
  - `GET /api/comprobantes/constancia/UNI-2023-001` sin solicitud → **HTTP 404**; tipo inventado → **HTTP 400**; `CONSTANCIA DE NO ADEUDO` con adeudo → **HTTP 409**.
- Chat con `bonsai-2:2b`:
  - `"¿cuántas horas de servicio social llevo?"` → usó `consultar_servicio_social_lectura`, respondió 440/480 h y dejó la BD sin cambios (`440` h, `EN_PROCESO`).
  - `"¿Tengo alguna beca o cómo solicito una beca o descuento?"` → respondió que el trámite no está disponible en UniFlow y remitió a ventanilla de Servicios Escolares / Caja presencial.

---

## 4. Qué quedó pendiente y por qué

1. **Integración real con Banxico SPEI / CEP, CFDI 4.0 y pasarela bancaria externa:** requiere credenciales productivas ante banco/STP y PAC fiscal, fuera del alcance cleanroom local; en el sistema y README queda explícito que la conciliación SPEI es simulada.
2. **Motor externo Jev (`api.typesafe.ai`):** sigue respondiendo `HTTP 401` con la clave actual en `.env` (no modificada por instrucción expresa; el usuario la renovará). El sistema opera correctamente con el clasificador/guardias locales de respaldo.
3. **Módulos institucionales de alcance completo (resueltos en Fase 2 como versión demo funcional):** becas, recargos y condonación, bajas temporales/definitivas y reinscripción, exámenes extraordinarios, captura docente y cierre de actas, revisión documental del expediente, credencialización, reportes CSV y cortes de caja, notificaciones en BD, chat modo ventanilla para personal y service worker básico. Permanecen fuera de alcance únicamente **CFDI fiscal 4.0** y **cambio de turno/plantel/carrera** (el chatbot los remite honestamente a ventanilla).
4. **Firma electrónica PKCS#7/e.firma (`pdfsig`):** se verificó el entorno `.venv` y **no está instalado `pyhanko`** ni `pymupdf.Document` expone métodos de firma (`[a for a in dir(pymupdf.Document) if 'sign' in a.lower()] == []`), además de carecer de certificados X.509/e.firma institucionales y prohibirse la instalación de paquetes nuevos innecesarios; los PDFs mantienen folio único en `documentos_emitidos`, hash SHA-256, código QR y validación pública en `/api/verificar/{folio}`.

---

## 5. Fase 2 — Precisión Determinista del Chat, 11 Módulos Funcionales Demo y Verificación

### A) Precisión numérica del chatbot (`agentes_uni.py`)
- Se implementó enrutamiento determinista (`_detectar_intencion_consulta_directa`) y plantillas exactas en español (`_formatear_respuesta_determinista`) para consultas de Servicio Social, adeudos/pagos SPEI, créditos/calificaciones/boleta, horario, titulación, constancias y nuevos módulos de Fase 2.
- `_validar_respuesta_contra_herramientas` valida que cada cifra mencionada por el LLM exista en la salida real de la herramienta, no omita cifras clave de la plantilla y bloquea explícitamente la confusión de campos en Servicio Social (ej. responder `"40 horas pendientes de validación"` cuando `horas_pendientes_validacion == 0` y faltan `40` para `480`), cayendo a la plantilla exacta cuando el LLM alucina.

### B) Módulos funcionales demo implementados (`database.py`, `auth_utils.py`, `modulos_uni.py`, `app.py`, `comprobantes_pdf.py`, `static/sw.js`, `static/index.html`, `static/app.js`)
1. **Becas y descuentos:** `POST /api/becas/solicitar`, `GET /api/becas/{matricula}`, `POST /api/becas/{beca_id}/dictaminar` (`finanzas`/`coordinacion`/`admin`), aplicando el porcentaje aprobado (`beca_descuento_mxn`) al siguiente cuatrimestre pendiente.
2. **Recargos por pago tardío y condonación:** columnas `fecha_vencimiento`, `recargo_pct`, `recargo_mxn`, `recargo_condonado`; `POST /api/pagos/recargos/configurar` y `/condonar`; cálculo unificado `calcular_detalle_pago` (`monto_neto`) aplicado en `POST /api/pagos/spei`, resumen, chatbot y recibo PDF.
3. **Bajas temporales/definitivas y reinscripción:** `estado_academico` (`ACTIVO`, `BAJA_TEMPORAL`, `BAJA_DEFINITIVA`, `EGRESADO`), `POST /api/bajas/solicitar`, `GET /api/bajas/{matricula}`, `POST /api/bajas/{baja_id}/resolver` (`control_escolar`), `POST /api/reinscripcion` (bloqueada por adeudo o baja definitiva); alumnos en baja reciben `409` al intentar pagar o pedir constancia de estudios.
4. **Exámenes extraordinarios:** `POST /api/extraordinarios/solicitar` (solo materias `REPROBADA`, cargo `$450.00 MXN`), `POST /api/extraordinarios/{id}/pagar` (CEP único) y `POST /api/extraordinarios/{id}/calificar` (`docente`/académico, actualiza `boletas_kardex` y recálcula créditos si aprueba).
5. **Captura de calificaciones, rol `docente` y cierre de actas:** usuario `docente` / `Docente2026!`; `POST /api/calificaciones/capturar` (`docente`/`control_escolar`/`coordinacion`/`admin`) y `POST /api/actas/cerrar` (`control_escolar`/`coordinacion`/`admin`, devuelve `409` al editar un acta cerrada). `docente` recibe `403` en monitor, visor SQL y pagos.
6. **Revisión documental del expediente:** 5 documentos base sembrados en `expediente_documentos`, enlace opcional `checklist_tipo` en `POST /api/capturas/subir` (`EN_REVISION`), `GET /api/expediente/documentos/{matricula}`, `POST /api/expediente/documentos/{doc_id}/revisar` y conteo de `documentos_faltantes` en monitor.
7. **Credencial escolar:** `POST /api/credenciales/solicitar`, `GET /api/credenciales/{matricula}` y `POST /api/credenciales/{cred_id}/estado` (`EN_IMPRESION`, `LISTA_PARA_ENTREGA`, `ENTREGADA` con vigencia).
8. **Reportes institucionales y cortes de caja:** `GET /api/reportes/adeudos` y `GET /api/reportes/ingresos` (JSON y `formato=csv` con filtros), `POST /api/cortes-caja/generar`, `GET /api/cortes-caja` y `GET /api/cortes-caja/{id}/csv`.
9. **Notificaciones desde BD:** tabla `notificaciones`, `GET /api/notificaciones/{matricula}` y `POST /api/notificaciones/{id}/leer`; eliminada la generación estática en `static/app.js`.
10. **Chat modo "ventanilla" para personal y conocimiento de módulos B:** herramientas `consultar_adeudos_por_carrera_plantel`, `consultar_documentos_pendientes_revision` y `consultar_tramites_pendientes_ventanilla` en solo lectura respetando el rol (`docente` restringido de datos financieros/globales).
11. **Service Worker básico:** `static/sw.js` servido en `GET/HEAD /sw.js`, cachea únicamente el shell estático (`/`, CSS, JS, manifest) excluyendo explícitamente `/api/`, `/comprobantes/` y `/capturas/`.

### C) Verificación con `curl` en puerto temporal 8001 (post-Fase 2)
- Chat `UNI-2023-001` con `bonsai-2:2b` (`"cuantas horas de servicio social llevo?"`) → `"llevas 440 de 480 horas validadas (te faltan 40 horas para completar las 480). Horas pendientes de validación por el personal: 0."`
- Beca 20% + recargo 10% + condonación sobre `UNI-2023-002` (9° cuatri $3,200) → neto $2,880 con recargo → $2,560 condonado → SPEI conciliado exacto en $2,560.00.
- Baja temporal `UNI-2024-003` autorizada por `control` → `POST /api/constancias/solicitar` → **HTTP 409**; reinscripción de `UNI-2023-001` tras liquidar 7° → avanza a 8° cuatri `ACTIVO`.
- `docente` captura 5.0 en `ISC-701` (`REPROBADA`), alumno solicita/paga $450 extraordinario, `docente` califica 9.0 (`ACREDITADO`), `control` cierra acta y reintento de edición devuelve **HTTP 409**.
- Revisión de documento (`APROBADO`), credencial (`ENTREGADA` vigencia `2027-08-31`), CSV de adeudos y corte de caja (`20 ops`, `$62,060.00`), 8 notificaciones en BD, chat ventanilla `finanzas` con cartera real y `HEAD /sw.js` → **HTTP 200**.
