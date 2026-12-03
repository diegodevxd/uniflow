# UX Ronda 2 — Chatbot y crew (OpenCode-CHAT)

**Alcance:** `agentes_uni.py`, `mini_crew_local.py` (sin cambios necesarios), `tests/test_r*_chat.py` y `tests/test_ux2_chat.py`.
**Fecha:** 1 de diciembre de 2026.
**Regla respetada:** el chat/crew sigue siendo **solo lectura**; ninguna acción escribe en la base. Las solicitudes se ofrecen como `accion_pendiente` con `requiere_confirmacion: true` para que la UI pida confirmación.

---

## 1. Cambios entregados

| Hallazgo (persona + ID) | Cambio | Archivo:línea | Test |
|---|---|---|---|
| **Toño #2 y #10** — la constancia se emitía al instante, sin revisión ni firma, y el chat no decía quién firma ni cuándo | El chat ahora explica el flujo real **solicitud → revisión de Control Escolar → firma de Rectoría → LISTA_PARA_DESCARGA** (nunca “emisión instantánea”). Si hay solicitudes, muestra el estado real y el siguiente paso. | `agentes_uni.py:2862` (plantilla de constancias), `agentes_uni.py:3915` (acción `solicitar_constancia`) | `test_kiero_constancia_explica_flujo_y_pide_confirmacion` (`tests/test_ux2_chat.py:130`), `test_estatus_constancia_pendiente_de_firma` (`:83`) |
| **Toño #7 y #8** — no había forma de saber en qué va la baja/reingreso ni qué sigue | Nueva consulta de estatus de **todos los trámites** (constancia, beca, baja, reingreso, credencial e inscripción) con estado real y siguiente paso. Si la tabla/endpoint de reingresos aún no existe, se degrada sin error y responde con el estado académico y el procedimiento. | `agentes_uni.py:2887` (plantilla), `agentes_uni.py:1219` (lectura tolerante de reingresos), `agentes_uni.py:2610-2642` (siguientes pasos) | `test_mis_tramites_resumen_de_todos_los_estados` (`:99`), `test_estatus_reingreso_desde_baja_temporal` (`:184`) |
| **Toño #2 / Martha #2** — estatus de constancia (“¿ya firmaron mi constancia?”) | Detecta preguntas de avance (`¿ya firmaron?`, `¿ya está firmada?`, `¿en qué va?`, `mis trámites`) y responde con el estado real de BD, el responsable actual y el siguiente paso, sin inventar “ya está lista”. | `agentes_uni.py:3564` (detección), `agentes_uni.py:3705` (ruteo a `consultar_mis_tramites_lectura`) | `test_estatus_constancia_pendiente_de_firma` (`:83`) |
| **Toño #3 / Lupita #8** — Servicio Social no distinguía aprobadas, pendientes y faltantes; no explicaba el tope ni la evidencia | Plantilla nueva: **validadas vs. reportadas pendientes de validación vs. faltantes**, aclara que las pendientes no cuentan hasta aprobarse, y explica **tope de 40 h por semana (7 días)** y **evidencia obligatoria**. | `agentes_uni.py:2661` | `test_ya_mande_mis_horas_explica_validadas_pendientes_y_reglas` (`:156`) |
| **Lupita #4** — “k m toca mañana” devolvía el lunes | Se resuelven `hoy`, `mañana`, `pasado mañana` y los nombres de día contra la fecha del servidor en **America/Mexico_City**. Si el día pedido no tiene clases, lo dice y sugiere el **siguiente día con clases**. | `agentes_uni.py:268` (`_dia_objetivo_horario`), `agentes_uni.py:319` (`_formatear_horario_por_dia`), `agentes_uni.py:2816` (formateador de horario) | `test_horario_manana_usa_fecha_real_del_servidor` (`:258`), `test_horario_dia_sin_clases_sugiere_el_siguiente` (`:272`) |
| **Martha #1 (P0) / Ramón #5** — no existía “qué tengo pendiente hoy” por rol | Consulta determinista de la **bandeja unificada por rol** (`rectoria`, `control_escolar`, `finanzas`, `coordinacion`, `admin`): total, conteo por categoría y primeros pendientes con la acción sugerida. Rectoría sólo recibe firma de constancias/actas. | `agentes_uni.py:3595` (detección global), `agentes_uni.py:2989` (plantilla), `agentes_uni.py:2234-2251` (herramientas por rol) | `test_rectoria_bandeja_de_firma` (`:202`), `test_control_escolar_bandeja_de_pendientes_hoy` (`:223`) |
| **Martha #10** — Rectoría no tenía acceso real a su cola | La bandeja reconoce el rol `rectoria` y `_staff_tools_para_rol` le entrega la bandeja como herramienta de solo lectura. | `agentes_uni.py:2250`, `database.py:5223` (`obtener_bandeja_pendientes`) | `test_rectoria_bandeja_de_firma` (`:202`) |
| **Ramón #4** — “¿quién debe en ISC?” respondía del Servicio Social del alumno en foco | Se corrigió el singular/plural (`quien debe` / `quienes deben`) y se amplió “cuánto se cobró hoy”. Las preguntas globales de cartera/ingresos van al **modo ventanilla global**, no al expediente enfocado. | `agentes_uni.py:3638` (cartera global), `agentes_uni.py:3595` (bandeja), `agentes_uni.py:3612` (ingresos) | `test_cartera_global_por_carrera_no_usa_alumno_en_foco` (`:241`) |
| **Toño #10 / Lupita #7 y #11** — el chat no toleraba jerga/faltas (“kiero”, “cuanto”, “q onda”, “mñn”, “mande”) | Normalizador de jerga/typos por palabra antes de detectar intención: `kiero→quiero`, `q→que`, `k→que`, `m→me`, `mnn/mñn→manana`, `vaja→baja`, `beka→beca`, `konstancia→constancia`, `oras→horas`, etc. | `agentes_uni.py:211-256` (`_JERGA_REEMPLAZOS`, `_normalizar_jerga`) | `test_cuanto_debo_sin_acentos_responde_adeudo_real` (`:145`), `test_q_onda_con_mi_beca_detecta_jerga` (`:171`), `test_kiero_constancia_explica_flujo_y_pide_confirmacion` (`:130`) |
| **Toño #6 / Lupita #3** — estatus de beca confuso | La consulta de estatus responde la **beca real** (tipo, porcentaje y estado) y el siguiente paso: dictamen de Finanzas/Coordinación, aplicación a colegiatura o motivo de rechazo. | `agentes_uni.py:2887`, `agentes_uni.py:2610` | `test_estatus_beca_en_tramite_con_siguiente_paso` (`:116`), `test_q_onda_con_mi_beca_detecta_jerga` (`:171`) |

---

## 2. Herramientas de solo lectura agregadas al catálogo del chat

- `consultar_mis_tramites_lectura(matricula)`: constancias, becas, bajas, reingresos (si existen), credenciales, extraordinarios e inscripción actual.
- `consultar_bandeja_pendientes(rol, q="")`: bandeja unificada por rol, sin escrituras.

Ambas están en `TOOLS_SIN_REESCRITURA` para que el LLM no altere estados ni cifras, y `consultar_bandeja_pendientes` está en `GLOBAL_STAFF_TOOLS` para que la bitácora se registre como consulta global de ventanilla, no como expediente del alumno en foco.

---

## 3. Compatibilidad con `API_NUEVA.md`

- La bandeja se consume vía `obtener_bandeja_pendientes` (misma fuente que `GET /api/bandeja`) y tolera categorías nuevas sin romper: las categorías desconocidas se muestran con su conteo.
- **Reingresos:** al momento de esta entrega, `database.py` todavía no contiene la tabla `reingresos` ni los endpoints `POST /api/reingresos/...` del contrato. El chat **no falla**: intenta leer la tabla y, si no existe, responde con el `estado_academico` actual y el procedimiento (solicitar en Control Escolar; para reactivar se requiere adeudo $0.00). Cuando AGY publique la tabla/endpoint, `consultar_mis_tramites_lectura` la tomará automáticamente sin cambios de chat.
- No se agregaron llamadas HTTP desde el chat; todo se resuelve contra las funciones de solo lectura de `database.py`.

---

## 4. Pruebas

### Chat (todas en verde)

```bash
.venv/bin/python -m pytest \
  tests/test_ux2_chat.py tests/test_r3_chat.py tests/test_r4_chat.py \
  tests/test_r5_chat.py tests/test_r6_chat.py tests/test_r7_chat.py \
  tests/test_uniflow.py -q
# 75 passed
```

- `tests/test_ux2_chat.py`: **13 pruebas nuevas** (estatus de constancia/beca/reingreso, mis trámites, flujo de solicitud, typos, SS, bandeja Rectoría/Control, cartera global y días del horario).
- `tests/test_r*_chat.py`: **46 pruebas** de rondas 3–7 siguen pasando sin cambios. La plantilla nueva de Servicio Social conserva la frase histórica "pendientes de validación por el personal: N" para no romper aserciones existentes.

### Suite completa (AGY y FRONT ya integrados)

```bash
.venv/bin/python -m pytest -q
# 152 passed, 1 warning
```

No quedan fallos de chat, core ni front. La única salida adicional es el `StarletteDeprecationWarning` por `httpx`/`TestClient`, ajeno a esta entrega.

---

## 5. Verificaciones de marca y seguridad

- `búsqueda del nombre institucional anterior` → **0 resultados**.
- Textos visibles usan “Sistema Universitario”/“UniFlow”, no el acrónimo institucional.
- El chat no ejecuta `INSERT`/`UPDATE`/`DELETE`: las acciones se devuelven como `accion_pendiente` con confirmación y destino UI.
- No se editaron archivos de otros dueños (`app.py`, `database.py`, `static/*`).
