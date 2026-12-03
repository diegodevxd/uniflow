# UniFlow · Sistema Universitario — Guía de demo (Docker + túnel público / Vercel)

Esta guía cubre el **camino principal de demo**: la app completa corriendo en Docker
en esta laptop, con **Ollama local** (chatbot real) y un **quick tunnel de Cloudflare**
para abrirla desde cualquier celular. Al final está el respaldo en **Vercel**
(solo preparado, sin desplegar).

---

## 1. Requisitos (una sola vez)

| Requisito | Verificación |
|---|---|
| Docker + plugin Compose | `docker --version` y `docker compose version` |
| Ollama activo en el host, solo en `127.0.0.1:11434` | `curl -s http://127.0.0.1:11434/api/tags` |
| Modelo `bonsai-2:2b` descargado | `ollama list` debe mostrarlo |
| Internet (para el túnel y para el primer build) | — |

> **No hay que reconfigurar Ollama.** El contenedor usa `network_mode: host`, así que
> dentro de la app `http://localhost:11434` es exactamente el Ollama del host.
> También sirve cualquier otro modelo: `OLLAMA_MODEL=... docker compose up`.

El puerto **8000 queda reservado** para el proceso que ya usa el coordinador; la demo
publica en **8010**.

---

## 2. Levantar la demo con UN comando

```bash
./scripts/demo_up.sh
```

El script:

1. construye la imagen y levanta `app` + `tunnel` (`docker compose up -d --build`);
2. espera hasta 180 s a que `http://127.0.0.1:8010/` responda `200`;
3. extrae la URL `https://*.trycloudflare.com` de los logs del túnel;
4. imprime la **URL pública**, la **URL LAN** (`http://<IP de wlo1>:8010`) y las
   **credenciales demo leídas de `README.md`**.

Salida típica (verificada el 1 de diciembre de 2026):

```
URL pública (celular / cualquier red):  https://nvidia-phoenix-tall-incidents.trycloudflare.com
URL LAN (misma red WiFi):               http://192.168.100.8:8010
URL local (esta laptop):                http://127.0.0.1:8010

Alumno demo:  (ver docs/DEMO_CREDENCIALES.md)
Admin demo:   (ver docs/DEMO_CREDENCIALES.md)
Ollama:       activo en 127.0.0.1:11434
```

> La URL `trycloudflare.com` **cambia cada vez que se reinicia el túnel**. Ejecuta
> `demo_up.sh` de nuevo y usa la URL impresa; no reutilices una URL vieja.

### Credenciales demo

Las credenciales de demostración (alumnos, NIP, personal y contraseñas) están en
[`docs/DEMO_CREDENCIALES.md`](docs/DEMO_CREDENCIALES.md). No deben existir en un
despliegue real; se desactivan con `UNIFLOW_DEMO=0`.

---

## 3. Abrirla en el celular

### Opción A — URL pública (recomendada; sirve con datos móviles o WiFi distinta)

1. Abre en el navegador del celular la **URL pública** que imprimió `demo_up.sh`.
2. Inicia sesión con las credenciales de [`docs/DEMO_CREDENCIALES.md`](docs/DEMO_CREDENCIALES.md).
3. **Agregar a pantalla de inicio** (queda como app, gracias al `manifest.json`):
   - **Android/Chrome:** menú ⋮ → *Agregar a pantalla principal* / *Instalar aplicación*.
   - **iPhone/Safari:** botón Compartir → *Agregar a pantalla de inicio*.
4. El `Service Worker` (`/sw.js`) solo se registra en **HTTPS**: con la URL pública
   funciona; con la URL LAN en `http://` el navegador lo omite (la app opera igual,
   solo sin caché offline).

### Opción B — URL LAN (misma red WiFi, sin internet)

1. Conecta el celular a la **misma WiFi** que la laptop.
2. Abre `http://<IP-de-la-laptop>:8010` (la imprime `demo_up.sh`, p. ej.
   `http://192.168.100.8:8010`).
3. Si no carga, revisa el firewall del host para el puerto **8010/tcp**.

> La URL pública pasa por Cloudflare: no expongas datos reales. Es una demo
> *cleanroom* con credenciales documentadas y pagos SPEI simulados.

---

## 4. Abrirla en la laptop (para la coordinadora)

- Navegador local: `http://localhost:8010`
- Equivalente LAN desde otra laptop: `http://192.168.100.8:8010`
- Documentación interactiva de la API: `http://localhost:8010/docs`

Flujo sugerido para la presentación:

1. Login con el alumno demo (ver [`docs/DEMO_CREDENCIALES.md`](docs/DEMO_CREDENCIALES.md)) → panel con boleta, pagos, servicio social.
2. Preguntar al chat: *“¿Cuántas horas de servicio social llevo y cuántas me faltan?”*
   (respuesta determinista verificada con 440/480 h).
3. Login con el admin (ver [`docs/DEMO_CREDENCIALES.md`](docs/DEMO_CREDENCIALES.md)) → monitor de coordinación, visor SQL, gestión integral.

---

## 5. Detener la demo

```bash
./scripts/demo_down.sh          # detiene app y túnel; conserva la BD
./scripts/demo_down.sh --wipe   # además borra el volumen uniflow_data
```

La base vive en el volumen Docker `uniflow_data` (`/data/uniflow.db`) y los
comprobantes PDF en `/data/comprobantes`, por lo que **sobreviven reinicios**.
Para reiniciar la demo desde cero (datos semilla limpios) usa `--wipe` y vuelve a
levantar.

---

## 6. Qué se construyó (Docker)

| Archivo | Contenido |
|---|---|
| `requirements.txt` | Versiones fijadas: `fastapi==0.163.2`, `uvicorn==0.54.0`, `pydantic==2.14.3`, `python-multipart==0.0.34`, `pymupdf==1.26.7` |
| `Dockerfile` | `python:3.12-slim`, usuario **no root** (`uniflow`), `uvicorn app:app --host 0.0.0.0 --port 8000`, healthcheck, `/data` para BD y comprobantes |
| `.dockerignore` | Excluye `.venv`, cachés, `.env`, `*.db*`, PDFs, capturas, comprobantes, referencias y respaldos |
| `docker-compose.yml` | `app` en `network_mode: host` (puerto **8010**, alcanza Ollama sin tocar su config) + `tunnel` con `cloudflare/cloudflared:latest` (quick tunnel, sin cuenta) |
| `scripts/demo_up.sh` | Levanta, espera, extrae URL pública y muestra URLs + credenciales |
| `scripts/demo_down.sh` | Apaga todo; `--wipe` borra el volumen |

Decisiones relevantes:

- **`network_mode: host`** es obligatorio para Ollama: escucha solo en
  `127.0.0.1:11434`, así que `host.docker.internal` **no** funcionaría sin
  reconfigurar Ollama. El túnel también va en host para resolver `localhost:8010`.
- `.env` **no** entra a la imagen (contiene `TYPESAFE_API_KEY`). Por eso el enrutador
  de Jev cae al clasificador local (más rápido y sin dependencia externa). Si se
  quisiera Jev en la demo, basta exportar `TYPESAFE_API_KEY` en el entorno de
  `docker compose`.
- La imagen pesa ~279 MB (`uniflow:demo`). Se fijó **PyMuPDF 1.26.7**
  (línea clásica, sin `pymupdf-layout`/`onnxruntime`/`numpy`): el suite completo de
  pruebas pasa con esa versión (`96 passed, 1 skipped`) y el PDF de boleta se genera
  correctamente. Dependencias descomprimidas: **84 MB** (cabe en Vercel).

---

## 7. Verificación realizada (evidencia)

Con la URL pública `https://nvidia-phoenix-tall-incidents.trycloudflare.com` (rebuild con la
última versión de los archivos en ese momento; las URLs de quick tunnel cambian en cada arranque):

| Prueba | Resultado |
|---|---|
| `GET /` (público) | **200** |
| `GET /static/app.js` (público) | **200** |
| `POST /api/auth/login` `{"usuario":"UNI-2023-001","password":"1234"}` | **200**, token opaco de 43 caracteres |
| `GET /api/alumnos/UNI-2023-001/resumen` con `Authorization: Bearer` | **200**, alumno `CRUZ HERNANDEZ ALEJANDRO` |
| `POST /api/agentes/chat` “¿Cuántas horas de servicio social llevo…?” | **200**, 0.99 s, agente *Servicio Social Digital*, respuesta 440/480 h |
| `POST /api/agentes/chat` “Dame un resumen general de cómo va mi expediente” (ruta LLM real) | **200**, 2.6 s, agente *Coordinador*, sin “Modo Respaldo Local” → **Ollama del host conectado** |
| `GET /api/comprobantes/boleta/UNI-2023-001` por LAN | **200**, `application/pdf`, 13 689 bytes, PDF 1.7 de 1 página |
| `GET /` desde LAN `http://192.168.100.8:8010` | **200** |
| Ollama desde dentro del contenedor (`/api/tags`) | **200** |
| `docker compose ps` | app `Up (healthy)` + tunnel `Up` |

También `docker compose build` terminó sin errores y `scripts/demo_down.sh` apaga
ambos servicios correctamente.

### Problemas comunes

- **La app no responde**: `docker compose logs --tail=80 app`.
- **No aparece URL pública**: `docker compose logs --tail=80 tunnel` (busca errores de
  DNS/QUIC; requiere salida a internet).
- **El chat responde “Modo Respaldo Local”**: Ollama no está activo o falta el modelo;
  verifica `curl http://127.0.0.1:11434/api/tags` y `ollama list`.
- **Puerto 8010 ocupado**: cambia el puerto en `docker-compose.yml` (command del
  servicio `app`, healthcheck y `--url` del túnel) y en `scripts/demo_up.sh`.

---

## 8. Vercel (respaldo — preparado, NO desplegado)

Archivos: `vercel.json`, `api/index.py` (entrypoint ASGI `app`), `.vercelignore` y
`requirements.txt`.

`api/index.py` hace, antes de importar `app`:

```python
UNIFLOW_DB_PATH=/tmp/uniflow.db
UNIFLOW_COMPROBANTES_DIR=/tmp/comprobantes
UNIFLOW_LLM_DISABLED=1        # reservado; ver "Cambios requeridos"
UNIFLOW_STATELESS_AUTH=1      # sesiones firmadas sin tabla (multi-instancia)
```

y ejecuta `init_db(); seed_db()` para **sembrar la BD en el arranque en frío**. El
lifespan de `app.py` también siembra; la llamada es idempotente.

### Sesiones sin estado (`UNIFLOW_STATELESS_AUTH=1`)

Vercel atiende peticiones en **varias instancias**, cada una con su propio `/tmp`:
un token guardado en la tabla `sesiones` de una instancia no existe en las demás
(síntoma: 401 intermitentes y "Tu sesión expiró"). Con
`UNIFLOW_STATELESS_AUTH=1` (ya activado por defecto en `api/index.py`):

- El token es `payload_base64url.firma_base64url`, firmado con **HMAC-SHA256**
  (stdlib) usando `UNIFLOW_SESSION_SECRET`.
- El payload contiene `{username, rol, matricula, sesion_id, exp}` y **no** se
  guarda fila en `sesiones`.
- La validación comprueba firma + expiración y relee el usuario de `usuarios`
  (el seed es determinista en cada instancia); no consulta `sesiones`.
- **Logout:** no hay revocación en este modo (no existe estado compartido). El
  endpoint responde 200 y el cliente debe borrar el token; para invalidar todos
  los tokens hay que rotar `UNIFLOW_SESSION_SECRET`.
- **Configura `UNIFLOW_SESSION_SECRET`** en Vercel → Settings → Environment
  Variables. Si falta, se usa un secreto fijo de DEMO y se registra un warning.
- Sin la variable, el comportamiento es **idéntico** al original (tabla
  `sesiones`), como en Docker/túnel.

Evidencia: con la tabla `sesiones` vacía, un token emitido con una SQLite es
válido contra otra SQLite distinta; token alterado o expirado → 401. Cubierto en
`tests/test_stateless_auth.py`.

### Limitaciones de Vercel

1. **Filesystem efímero**: solo `/tmp` es escribible. La BD y los PDFs se pierden en
   cada cold start/redeploy: la demo vuelve a datos semilla. Los archivos subidos
   (capturas) no persisten.
2. **Sin Ollama**: no hay LLM. El chat **determinista** (consulta de hechos: horas de
   servicio social, adeudos, créditos, horario, titulación) **sí funciona**, porque
   `agentes_uni.py` responde con plantillas verificadas y usa el LLM solo para
   redactar el tono (si falla, cae a la plantilla). Las preguntas **abiertas/mixtas**
   que llegan a la ruta general de agentes devuelven el texto
   `[Modo Respaldo Local] No se pudo obtener respuesta válida de Ollama…`.
   Probado localmente con `OLLAMA_BASE_URL=http://127.0.0.1:9` y `TestClient`:
   `GET /` 200, login 200, resumen 200, chat de servicio social 200 con 440/480 h.
3. **Tamaño**: el límite de función es ~**250 MB descomprimidos**. Con
   `pymupdf==1.26.7` las dependencias instaladas suman **84 MB** (pymupdf 60 MB,
   sin `onnxruntime` ni `numpy`), por lo que **sí cabe** en Vercel. Se validó la
   compatibilidad ejecutando el suite completo dentro de `python:3.12-slim` con esa
   versión: **96 passed, 1 skipped**. **No se desplegó.**
4. **Serverless**: sin procesos largos; `/api/modelos/pull` (que ejecuta `ollama pull`)
   no aplica. Cold start agrega latencia a la primera petición.
5. La demo pública de Vercel no reemplaza al Docker: úsala solo si falla el túnel.

---

## 9. Cambios requeridos en archivos de otros agentes

Estos cambios **no se aplicaron** (los archivos estaban siendo editados). Son
opcionales para Docker —la demo ya funciona— y recomendados solo para el modo
`UNIFLOW_LLM_DISABLED=1` (Vercel o demo sin Ollama).

### 9.1 `agentes_uni.py` — `despachar_consulta_agente()`

- **Importar `os`** (hoy no está importado; el archivo solo importa `json`, `re`,
  `time`, `unicodedata`, `uuid`, `datetime`, `typing`). Añadir `import os` en el
  bloque de imports.
- **Bloque “Usar el LLM únicamente para tono amable”** (aprox. línea 3549), donde dice:

  ```python
  if tool_obj.name not in TOOLS_SIN_REESCRITURA:
  ```

  cambiarlo por:

  ```python
  _llm_off = os.getenv("UNIFLOW_LLM_DISABLED", "").strip().lower() in {"1", "true", "yes", "on"}
  if not _llm_off and tool_obj.name not in TOOLS_SIN_REESCRITURA:
  ```

  Efecto: evita el timeout/round-trip a Ollama y responde directo con la plantilla
  determinista.
- **Ruta general de agentes** (aprox. línea 3638, `respuesta_raw = agente.execute_task(tarea)`):
  si `_llm_off`, saltar esa llamada y responder con el respaldo determinista. La forma
  mínima es implementar 9.2 y dejar que `execute_task` devuelva el resultado de la
  primera herramienta; idealmente, en `agentes_uni.py`:

  ```python
  if _llm_off:
      # responder con _formatear_respuesta_determinista(...) de la herramienta principal
      ...
  ```

### 9.2 `mini_crew_local.py` — `Agent.execute_task()` (aprox. línea 429)

Al inicio del método, antes del bucle `for iteracion in range(self.max_tool_iterations)`
(línea 453), añadir un corto-circuito:

```python
if os.getenv("UNIFLOW_LLM_DISABLED", "").strip().lower() in {"1", "true", "yes", "on"}:
    if self.tools:
        mat = self.locked_matricula
        if not mat:
            m = re.findall(r"matricula=['\"]?([A-Za-z0-9_-]+)['\"]?", task_description)
            mat = m[-1] if m else None
        if mat:
            res = self.tools[0].run(matricula=mat)
            self.last_tool_traces.append({
                "agente": self.role, "tool": self.tools[0].name,
                "args": {"matricula": mat}, "resultado_resumen": res,
            })
            return res
    return "[Modo sin LLM] No hay herramienta determinista para esta consulta."
```

Efecto: la ruta general de agentes responde con datos reales de solo lectura sin
depender de Ollama.

### 9.3 `app.py` — mensaje fijo de `/api/modelos/pull` (línea 455)

Hoy: `detail="Ollama local no está activo en http://localhost:11434."`. Conviene usar
`llm.base_url` para que el mensaje sea correcto cuando se configure otro host:

```python
raise HTTPException(status_code=503, detail=f"Ollama local no está activo en {llm.base_url}.")
```

### 9.4 `app.py` — `/api/system-info` (opcional)

Añadir `"llm_deshabilitado": os.getenv("UNIFLOW_LLM_DISABLED", "").strip() == "1"`
para que la UI pueda ocultar el selector de modelos en Vercel.

---

## 10. Seguridad y alcance

- Credenciales y conciliación SPEI son **solo demo** (ver aviso en `README.md`).
- La imagen **no** incluye `.env` ni claves (`TYPESAFE_API_KEY` queda fuera).
- El quick tunnel es público mientras esté levantado: apágalo al terminar con
  `./scripts/demo_down.sh`.
- En Vercel, `/tmp` es efímero y compartido por instancias: no usar para datos reales.
