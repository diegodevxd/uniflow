const state = {
  token: sessionStorage.getItem("uniflow_token") || "",
  user: null,
  matricula: "",
  cuatriSeleccionado: null,
  resumen: null,
  coordFiltro: "todos",
  ultimoEventoId: null,
  coordData: null,
  coordAlertTimer: null,
  dbTabla: "alumnos",
  dbSql: "",
  requestSeq: 0,
  bandeja: null,
  bandejaFiltro: "TODOS",
  bandejaBusqueda: "",
  novedadesDesde: null,
  lastSyncMs: Date.now(),
  pollTimer: null,
  syncTickTimer: null,
  ultimoNovedadId: null,
  pollError: false,
  notifNoLeidas: 0,
  horarioDiaActivo: null,
  reingresosCache: null,
  cajaAlumnoActual: null,
};

const FOCUS_KEY = "uniflow_focus_matricula";
const THEME_KEY = "uniflow_theme";

const $ = (id) => document.getElementById(id);

function iconSvg(name, extraClass = "") {
  const cls = extraClass ? `ui-icon ${extraClass}` : "ui-icon";
  return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><use href="#icon-${name}" /></svg>`;
}

function aplicarTema(tema) {
  const oscuro = tema === "dark";
  document.documentElement.setAttribute("data-theme", oscuro ? "dark" : "light");
  const useEl = document.querySelector("#theme-icon-use use");
  if (useEl) useEl.setAttribute("href", oscuro ? "#icon-sun" : "#icon-moon");
}

function initTema() {
  const guardado = localStorage.getItem(THEME_KEY) || "light";
  aplicarTema(guardado);
}

function escapeHtml(texto) {
  return String(texto ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function etiquetaEstado(estado) {
  const mapa = {
    LIBERADO_DIGITAL: "Liberado digitalmente (validado)",
    TITULACION_APROBADA_SIN_COBRO_EXTRA: "Titulación aprobada ($0 extra)",
    PENDIENTE_REQUISITOS: "En espera de requisitos",
    PAGADO_CONCILIADO: "Pagado y validado (demo)",
    CUBIERTO_POR_BECA: "Cubierto por beca (100%)",
    PENDIENTE: "Pendiente",
    PENDIENTE_VALIDACION: "Pendiente de validación",
    VALIDADO: "Validado",
    RECHAZADO: "Rechazado",
    ACTIVO: "Activo",
    BAJA_TEMPORAL: "Baja temporal",
    BAJA_DEFINITIVA: "Baja definitiva",
    EGRESADO: "Egresado",
    SOLICITADA: "Solicitada (en espera de Control Escolar)",
    EN_REVISION: "En revisión de Control Escolar",
    PENDIENTE_FIRMA: "Pendiente firma de Rectoría",
    LISTA_PARA_DESCARGA: "Lista para descarga",
    APROBADA: "Aprobada",
    RECHAZADA: "Rechazada",
    CONCLUIDA: "Concluida (aplicada)",
    REVOCADA: "Revocada",
    AUTORIZADA: "Autorizada",
    PENDIENTE_CARGA: "Pendiente de carga",
    EMITIDA: "Emitida",
    EN_IMPRESION: "En impresión",
    LISTA_PARA_ENTREGA: "Lista para entrega",
    ENTREGADA: "Entregada",
    CANCELADA: "Cancelada",
    PAGADO: "Pagado",
    CALIFICADO: "Calificado",
    SOLICITADO_PENDIENTE_PAGO: "Solicitado · pendiente de pago",
    PROGRAMADO: "Programado para examen",
    ACREDITADO: "Acreditado",
    NO_ACREDITADO: "No acreditado",
    EN_PROCESO: "En proceso",
    CONCLUIDO: "Concluido",
  };
  return mapa[estado] || estado;
}

function etiquetaTipoBeca(tipo) {
  const mapa = {
    SOCIOECONOMICA: "Beca socioeconómica",
    EXCELENCIA_ACADEMICA: "Beca de excelencia académica",
    DEPORTIVA_CULTURAL: "Beca deportiva / cultural",
    CONVENIO_EMPRESARIAL: "Beca por convenio empresarial",
  };
  return mapa[String(tipo || "").toUpperCase()] || String(tipo || "Beca");
}

function rolActual() {
  return state.user?.rol || "alumno";
}

function esAlumno() {
  return rolActual() === "alumno";
}

/** Monto neto de un cargo: usa monto_neto de la API y cae a monto base si aún no existe. */
function montoNetoPago(pago) {
  return Number(pago?.monto_neto ?? pagosMontoBase(pago));
}

function pagosMontoBase(pago) {
  return Number(pago?.monto_base ?? pago?.monto ?? 0);
}

/** Adeudo neto del resumen: AGY expone adeudo_total_neto; si falta, se usa adeudo_total. */
function adeudoNetoResumen(rp) {
  return Number(rp?.adeudo_total_neto ?? rp?.adeudo_total ?? 0);
}

function desgloseNetoTexto(pago) {
  if (!pago) return "";
  const base = pagosMontoBase(pago);
  const beca = Number(pago.beca_descuento_mxn || 0);
  const recargo = Number(pago.recargo_mxn || 0);
  const partes = [`Base: $${base.toLocaleString("es-MX")}`];
  if (beca > 0) partes.push(`Beca: -$${beca.toLocaleString("es-MX")}`);
  if (recargo > 0) partes.push(`Recargo: +$${recargo.toLocaleString("es-MX")}`);
  if (pago.recargo_condonado) partes.push("Recargo condonado");
  partes.push(`Neto: $${montoNetoPago(pago).toLocaleString("es-MX")}`);
  return partes.join(" · ");
}

function mostrarToast(mensaje, tipo = "info") {
  const cont = $("toast-container");
  if (!cont) return;
  const div = document.createElement("div");
  div.className = `toast ${tipo === "error" ? "toast-error" : tipo === "ok" ? "toast-ok" : ""}`;
  div.setAttribute("role", tipo === "error" ? "alert" : "status");
  div.textContent = String(mensaje || "");
  cont.appendChild(div);
  setTimeout(() => {
    div.style.opacity = "0";
    div.style.transition = "opacity 220ms ease";
    setTimeout(() => div.remove(), 240);
  }, 5200);
}

function mostrarBannerAccion(mensaje, tipo = "info", opciones = {}) {
  const box = $("global-action-banner");
  if (!box) return;
  const detalle = opciones.detalle ? `<div class="banner-detalle">${escapeHtml(opciones.detalle)}</div>` : "";
  const accion = opciones.accionTexto
    ? `<button type="button" class="outline-pill-btn btn-touch-lg banner-accion-btn">${escapeHtml(opciones.accionTexto)}</button>`
    : "";
  box.className = `global-action-banner ${tipo === "error" ? "is-error" : tipo === "ok" ? "is-ok" : ""}`;
  box.innerHTML = `
    <div>
      <div><strong>${tipo === "error" ? "Atención:" : tipo === "ok" ? "Listo:" : "Aviso:"}</strong> ${escapeHtml(mensaje)}</div>
      ${detalle}
      ${accion ? `<div style="margin-top:8px;">${accion}</div>` : ""}
    </div>
    <button type="button" class="banner-close-btn" aria-label="Cerrar aviso">${iconSvg("x")}</button>
  `;
  box.style.display = "flex";
  box.querySelector(".banner-close-btn")?.addEventListener("click", () => {
    box.style.display = "none";
  });
  box.querySelector(".banner-accion-btn")?.addEventListener("click", () => {
    if (typeof opciones.accion === "function") opciones.accion();
  });
  desplazarDentroDeContenedor(box);
}

/** Resultado persistente dentro de una pantalla: éxito/error con causa y siguiente paso. */
function mostrarResultado(contenedorId, titulo, detalle = "", tipo = "ok", acciones = []) {
  const cont = typeof contenedorId === "string" ? $(contenedorId) : contenedorId;
  if (!cont) return;
  const clase = tipo === "error" ? "is-error" : tipo === "warn" ? "is-warn" : tipo === "info" ? "" : "is-ok";
  cont.className = `resultado-persistente ${clase}`;
  cont.innerHTML = `
    <h4>${escapeHtml(titulo)}</h4>
    ${detalle ? `<div class="resultado-detalle">${escapeHtml(detalle)}</div>` : ""}
    ${acciones.length ? `<div class="resultado-acciones">${acciones.map((a, i) => `<button type="button" class="navy-pill-btn btn-touch-lg resultado-accion" data-accion-idx="${i}">${escapeHtml(a.texto)}</button>`).join("")}</div>` : ""}
  `;
  cont.style.display = "block";
  cont.querySelectorAll(".resultado-accion").forEach((btn) => {
    btn.addEventListener("click", () => {
      const a = acciones[Number(btn.dataset.accionIdx)];
      if (a && typeof a.accion === "function") a.accion();
    });
  });
}

/** Traduce errores técnicos del backend a causa + qué hacer. */
function explicarError(err) {
  const crudo = String(err?.message || err || "").trim();
  const mapa = [
    [/límite semanal excedido.*?(\d+) h/i, (m) => `Ya reportaste horas esta semana. Te quedan ${m[1]} h disponibles en los próximos 7 días. Ajusta las horas o espera al siguiente periodo.`],
    [/máximo 40 horas por reporte/i, () => "El tope es de 40 horas por reporte. Divide tu reporte en varios envíos si necesitas registrar más."],
    [/adjuntar o seleccionar un archivo de evidencia|adjuntar evidencia/i, () => "Falta la evidencia. Adjunta una foto o PDF de tu bitácora firmada dentro del formulario y vuelve a enviar."],
    [/0 horas pendientes de validación/i, () => "El alumno todavía no tiene horas reportadas con evidencia. Pídele que suba su bitácora; después podrás validarlas."],
    [/ya está liberado/i, () => "El Servicio Social ya fue liberado; no se pueden registrar más horas."],
    [/baja temporal|BAJA_TEMPORAL/i, () => "El alumno está de baja temporal. Para continuar, primero debe solicitar su reingreso desde su portal."],
    [/baja definitiva|BAJA_DEFINITIVA/i, () => "El alumno está de baja definitiva. Control Escolar debe resolver su situación antes de cualquier trámite."],
    [/adeudo/i, () => "Hay un adeudo pendiente. Liquídalo en Caja o en la pasarela de pago y vuelve a intentar."],
    [/no coincide exactamente/i, () => "El monto no coincide con el adeudo neto. Escribe el monto exacto que aparece en pantalla."],
    [/clave de rastreo.*(única|duplicad)/i, () => "Esa clave de rastreo del banco ya fue usada. Usa una nueva o revisa el pago en Finanzas."],
    [/credenciales inválidas|401/i, () => "Tu usuario o contraseña no son correctos. Revisa tus datos o acude a Control Escolar para restablecer tu NIP."],
    [/404|not found/i, () => "Esta función todavía no está disponible en el servidor. Intenta más tarde o avisa a Coordinación."],
    [/403|permisos|acceso denegado/i, () => "Tu rol no tiene permiso para esta acción. Solicita apoyo a Control Escolar o Coordinación."],
    [/motivo/i, () => "Escribe un motivo claro (mínimo 5 caracteres) para que el alumno sepa qué corregir."],
  ];
  for (const [re, fn] of mapa) {
    const m = crudo.match(re);
    if (m) return fn(m);
  }
  return crudo || "No se recibió respuesta del servidor. Revisa tu conexión y vuelve a intentar.";
}

function manejarError(err, contexto = "No se pudo completar la operación") {
  const causa = explicarError(err);
  mostrarBannerAccion(`${contexto}.`, "error", { detalle: causa });
}

/** Aviso discreto para novedades que llegan solas (no tapa la pantalla). */
function mostrarNovedadDiscreta(texto) {
  document.querySelectorAll(".novedad-discreta").forEach((n) => n.remove());
  const div = document.createElement("div");
  div.className = "novedad-discreta";
  div.setAttribute("role", "status");
  div.innerHTML = `${iconSvg("bell")} <span>${escapeHtml(texto)}</span>`;
  document.body.appendChild(div);
  setTimeout(() => {
    div.style.transition = "opacity 300ms ease";
    div.style.opacity = "0";
    setTimeout(() => div.remove(), 320);
  }, 8000);
}


function confirmarAccionDialogo(titulo, descripcion, btnTexto = "Sí, confirmar", requiereMotivo = false, placeholderMotivo = "Escribe el motivo detallado (mínimo 5 caracteres)...") {
  return new Promise((resolve) => {
    abrirModal(
      titulo,
      `
        <p style="font-size:0.96rem;color:#1e293b;margin-top:0;">${escapeHtml(descripcion)}</p>
        ${
          requiereMotivo
            ? `<div class="sim-field">
                 <label for="dlg-motivo-input">Motivo obligatorio (lo verá el solicitante)</label>
                 <textarea id="dlg-motivo-input" rows="3" placeholder="${escapeHtml(placeholderMotivo)}"></textarea>
                 <div id="dlg-motivo-err" class="small-muted" style="color:#b91c1c;margin-top:4px;display:none;"></div>
               </div>`
            : ""
        }
        <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px;flex-wrap:wrap;">
          <button id="dlg-cancel-btn" class="outline-pill-btn btn-touch-lg" type="button">Cancelar</button>
          <button id="dlg-confirm-btn" class="navy-pill-btn btn-touch-lg" type="button">${escapeHtml(btnTexto)}</button>
        </div>
      `
    );
    $("dlg-cancel-btn")?.addEventListener("click", () => {
      cerrarModal();
      resolve({ ok: false, motivo: "" });
    });
    $("dlg-confirm-btn")?.addEventListener("click", () => {
      let motivo = "";
      if (requiereMotivo) {
        motivo = ($("dlg-motivo-input")?.value || "").trim();
        if (motivo.length < 5) {
          const errEl = $("dlg-motivo-err");
          if (errEl) {
            errEl.textContent = "Por favor escribe un motivo claro de al menos 5 caracteres.";
            errEl.style.display = "block";
          }
          return;
        }
      }
      cerrarModal();
      resolve({ ok: true, motivo });
    });
  });
}

function limpiarCacheServiceWorker() {
  try {
    if ("serviceWorker" in navigator && navigator.serviceWorker.controller) {
      navigator.serviceWorker.controller.postMessage({ type: "CLEAR_CACHES" });
    }
    if (typeof caches !== "undefined" && caches.keys) {
      caches.keys().then((keys) => keys.forEach((key) => caches.delete(key))).catch(() => {});
    }
  } catch (_) {}
}

function isStaff() {
  return Boolean(state.user && state.user.es_personal);
}

function isAdminStaff() {
  return Boolean(state.user && ["control_escolar", "finanzas", "coordinacion", "admin"].includes(state.user.rol));
}

function isAdminOrCoord() {
  return Boolean(state.user && ["admin", "coordinacion"].includes(state.user.rol));
}

function isFinanzasOrAdmin() {
  return Boolean(state.user && ["finanzas", "coordinacion", "admin"].includes(state.user.rol));
}

function puedeReiniciarDemo() {
  return Boolean(state.user && ["admin", "coordinacion", "control_escolar"].includes(state.user.rol));
}

function isControlOrAdmin() {
  return Boolean(state.user && ["control_escolar", "coordinacion", "admin"].includes(state.user.rol));
}

function isDocenteOrAcademico() {
  return Boolean(state.user && ["docente", "control_escolar", "coordinacion", "admin"].includes(state.user.rol));
}

function isRectoria() {
  return Boolean(state.user && state.user.rol === "rectoria");
}

async function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  if (state.token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${state.token}`);
  }
  const resp = await fetch(url, { ...options, headers });
  let data = {};
  const contentType = resp.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await resp.json();
  }
  if (resp.status === 401 && !url.startsWith("/api/auth/login")) {
    limpiarSesionLocal();
    mostrarPantallaLogin("Tu sesión expiró o es inválida. Inicia sesión de nuevo.");
    throw new Error("Sesión requerida.");
  }
  if (!resp.ok) {
    let msg = "No se pudo completar la operación.";
    if (Array.isArray(data.detail)) {
      msg = data.detail.map((e) => e.msg || JSON.stringify(e)).join("; ");
    } else if (data.detail && typeof data.detail === "object") {
      msg = data.detail.mensaje || JSON.stringify(data.detail);
    } else if (typeof data.detail === "string" && data.detail) {
      msg = data.detail;
    }
    const error = new Error(msg);
    error.status = resp.status;
    error.data = data;
    throw error;
  }
  return data;
}

async function descargarArchivo(url, filename = "") {
  if (!url) {
    mostrarToast("No hay un documento disponible para descargar todavía.", "error");
    return;
  }
  try {
    const headers = {};
    if (state.token) {
      headers.Authorization = `Bearer ${state.token}`;
    }
    const resp = await fetch(url, { headers });
    if (!resp.ok) {
      let msg = `Error HTTP ${resp.status}`;
      try {
        const errJson = await resp.json();
        if (errJson.detail) msg = typeof errJson.detail === "string" ? errJson.detail : (errJson.detail.mensaje || JSON.stringify(errJson.detail));
      } catch (_) {}
      mostrarToast(`No se pudo descargar el documento: ${msg}`, "error");
      return;
    }
    const blob = await resp.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    if (filename) {
      a.download = filename;
    } else if (url.includes("formato=csv") || url.includes("/csv")) {
      a.download = "reporte_uniflow.csv";
    } else {
      const base = url.split("/").pop().split("?")[0] || "documento.pdf";
      a.download = base.toLowerCase().endsWith(".pdf") ? base : `${base}.pdf`;
    }
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
    mostrarToast("Descarga iniciada.", "ok");
  } catch (err) {
    mostrarToast(`No se pudo descargar el archivo: ${err.message}`, "error");
  }
}

function limpiarSesionLocal() {
  detenerPollingNovedades();
  state.token = "";
  state.user = null;
  state.resumen = null;
  state.bandeja = null;
  state.alumnosLista = [];
  state.novedadesDesde = null;
  state.notifNoLeidas = 0;
  sessionStorage.removeItem("uniflow_token");
  sessionStorage.removeItem(FOCUS_KEY);
  limpiarCacheServiceWorker();
  actualizarBadgesNotificaciones(0);
}

function setModoVisual(modo) {
  document.body.classList.remove("split-mode", "web-mode");
  $("btn-vista-split")?.classList.remove("active");
  $("btn-vista-movil")?.classList.remove("active");
  $("btn-vista-web")?.classList.remove("active");
  if (modo === "split" && isStaff()) {
    document.body.classList.add("split-mode");
    $("btn-vista-split")?.classList.toggle("active", state.coordFiltro !== "db");
    $("btn-vista-db")?.classList.toggle("active", state.coordFiltro === "db");
  } else if (modo === "web") {
    document.body.classList.add("web-mode");
    $("btn-vista-web")?.classList.add("active");
    $("btn-vista-db")?.classList.remove("active");
  } else {
    $("btn-vista-movil")?.classList.add("active");
    $("btn-vista-db")?.classList.remove("active");
  }
}

function generarQrSvg(texto, hash = "") {
  const seedStr = `${texto}|${hash || texto}`;
  const size = 21;
  const isFinder = (r, c) =>
    (r < 7 && c < 7) || (r < 7 && c >= size - 7) || (r >= size - 7 && c < 7);
  const finderBit = (r, c) => {
    const lr = r < 7 ? r : r >= size - 7 ? r - (size - 7) : r;
    const lc = c < 7 ? c : c >= size - 7 ? c - (size - 7) : c;
    if (lr === 0 || lr === 6 || lc === 0 || lc === 6) return true;
    if (lr >= 2 && lr <= 4 && lc >= 2 && lc <= 4) return true;
    return false;
  };
  let h = 2166136261;
  for (let i = 0; i < seedStr.length; i++) {
    h ^= seedStr.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  const rects = [];
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      let on = false;
      if (isFinder(r, c)) {
        on = finderBit(r, c);
      } else if (r === 6 || c === 6) {
        on = (r + c) % 2 === 0;
      } else {
        const ch = seedStr.charCodeAt((r * size + c) % seedStr.length);
        const mix = (h ^ ((r + 3) * 131 + (c + 7) * 977 + ch * 31)) >>> 0;
        on = (mix & 3) === 0 || (mix & 5) === 5;
      }
      if (on) rects.push(`<rect x="${c + 1}" y="${r + 1}" width="1" height="1" rx="0.15"/>`);
    }
  }
  return `<svg width="92" height="92" viewBox="0 0 ${size + 2} ${size + 2}" fill="#04272c" aria-hidden="true"><rect width="${size + 2}" height="${size + 2}" fill="#ffffff"/>${rects.join("")}</svg>`;
}

async function consultarFolioPublico(folioRaw) {
  const folio = String(folioRaw || "").trim();
  const resBox = $("verificar-resultado");
  const btn = $("btn-verificar-submit");
  if (!resBox || !folio) return;
  if ($("input-verificar-folio")) $("input-verificar-folio").value = folio;
  if (btn) btn.disabled = true;
  resBox.innerHTML = `<div class="empty-state"><strong>Consultando registro oficial...</strong><span>Verificando folio ${escapeHtml(folio)}</span></div>`;
  try {
    const resp = await fetch(`/api/verificar/${encodeURIComponent(folio)}`);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      resBox.innerHTML = `
        <div class="resultado-persistente is-error">
          <h4>Folio no encontrado o sin registro</h4>
          <div class="resultado-detalle">${escapeHtml(data.detail || `No existe un documento emitido con el folio "${folio}".`)}</div>
        </div>
      `;
      return;
    }
    const vigente = Boolean(data.valido) && !data.reemplazada;
    const shaFull = String(data.hash_sha256 || "");
    const qrSvg = generarQrSvg(data.folio || folio, shaFull);
    const tipoLabel = [data.tipo, data.subtipo].filter(Boolean).join(" · ") || "Documento oficial";
    resBox.innerHTML = `
      <div class="verificar-cert ${vigente ? "is-valid" : ""}">
        <div>
          <span class="${vigente ? "pill-ok" : "pill-pending"}">${vigente ? `${iconSvg("check-circle")} Documento vigente y auténtico` : `${iconSvg("alert-triangle")} Versión reemplazada (${escapeHtml(data.estado || "")})`}</span>
          <div class="verificar-cert-meta">
            <div><strong>Folio oficial</strong><code>${escapeHtml(data.folio || folio)}</code></div>
            <div><strong>Tipo de documento</strong><span>${escapeHtml(tipoLabel)}</span></div>
            <div><strong>Fecha de emisión</strong><span>${escapeHtml(data.fecha_emision || "—")}</span></div>
            <div><strong>Versión / estado</strong><span>v${Number(data.version || 1)} · ${escapeHtml(data.estado || "—")}</span></div>
            ${data.metodo_pago ? `<div><strong>Canal de validación</strong><span>${escapeHtml(data.metodo_pago)}</span></div>` : ""}
            ${data.reemplazado_por ? `<div><strong>Sustituido por</strong><code>${escapeHtml(data.reemplazado_por)}</code></div>` : ""}
          </div>
          <div class="verificar-sha-box">
            <strong>SHA-256:</strong> ${escapeHtml(shaFull || "No disponible")}
          </div>
          <div class="btn-row">
            <button id="btn-copiar-sha" class="outline-pill-btn" type="button">${iconSvg("copy")} Copiar folio y huella</button>
          </div>
        </div>
        <div class="verificar-qr-seal">
          ${qrSvg}
          <span>Sello QR</span>
        </div>
      </div>
    `;
    $("btn-copiar-sha")?.addEventListener("click", async () => {
      const resumen = `${data.folio} · ${data.estado} · SHA-256: ${shaFull}`;
      try {
        await navigator.clipboard.writeText(resumen);
        mostrarToast("Folio y huella SHA-256 copiados.", "ok");
      } catch (_) {
        mostrarToast("Folio verificado en pantalla.", "ok");
      }
    });
  } catch (err) {
    resBox.innerHTML = `<div class="resultado-persistente is-error"><h4>Error al verificar folio</h4><div class="resultado-detalle">${escapeHtml(err.message || "No fue posible consultar el registro público.")}</div></div>`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

function abrirVerificadorPublico(folioInicial = "") {
  if ($("login-screen")) $("login-screen").style.display = "none";
  if ($("desktop-toolbar")) $("desktop-toolbar").style.display = "none";
  if ($("app-wrapper")) $("app-wrapper").style.display = "none";
  if ($("verificar-screen")) $("verificar-screen").style.display = "flex";
  if (folioInicial) {
    consultarFolioPublico(folioInicial);
  } else {
    $("input-verificar-folio")?.focus();
  }
}

function cerrarVerificadorPublico() {
  if ($("verificar-screen")) $("verificar-screen").style.display = "none";
  if (window.location.search.includes("verificar=") || window.location.hash.startsWith("#verificar=")) {
    try {
      window.history.replaceState({}, "", window.location.pathname);
    } catch (_) {}
  }
  if (state.user && state.token) {
    aplicarPermisosRolEnUI();
  } else {
    mostrarPantallaLogin();
  }
}

function mostrarPantallaLogin(errorMsg = "") {
  document.body.classList.remove("is-staff", "is-rectoria", "split-mode", "web-mode");
  document.body.classList.add("mobile-preview");
  if ($("verificar-screen")) $("verificar-screen").style.display = "none";
  if ($("login-screen")) $("login-screen").style.display = "flex";
  if ($("desktop-toolbar")) $("desktop-toolbar").style.display = "none";
  if ($("app-wrapper")) $("app-wrapper").style.display = "none";
  if ($("login-error")) {
    $("login-error").style.display = errorMsg ? "block" : "none";
    $("login-error").textContent = errorMsg || "";
  }
}

function aplicarPermisosRolEnUI() {
  const staff = isStaff();
  const rectoria = isRectoria();
  const adminCoord = isAdminOrCoord();
  const esEscritorio = window.innerWidth >= 961;

  document.body.classList.toggle("is-staff", staff);
  document.body.classList.toggle("is-rectoria", rectoria);
  if ($("verificar-screen")) $("verificar-screen").style.display = "none";
  if ($("login-screen")) $("login-screen").style.display = "none";
  if ($("desktop-toolbar")) $("desktop-toolbar").style.display = "flex";
  if ($("app-wrapper")) $("app-wrapper").style.display = "flex";

  document.querySelectorAll(".staff-only").forEach((el) => {
    el.style.display = staff ? "" : "none";
  });
  document.querySelectorAll(".admin-only").forEach((el) => {
    el.style.display = adminCoord ? "" : "none";
  });
  const puedeReiniciar = puedeReiniciarDemo();
  document.querySelectorAll(".reset-only").forEach((el) => {
    el.style.display = puedeReiniciar ? "" : "none";
  });

  // Visibilidad por rol: un rol solo ve los módulos que puede operar.
  const rol = rolActual();
  document.querySelectorAll("[data-roles]").forEach((el) => {
    const roles = (el.dataset.roles || "").split(/\s+/).filter(Boolean);
    const rolPermitido = roles.length === 0 || roles.includes(rol);
    const staffPermitido = !el.classList.contains("staff-only") || staff;
    const adminPermitido = !el.classList.contains("admin-only") || adminCoord;
    if (el.dataset.displayOriginal === undefined) {
      el.dataset.displayOriginal = el.style.display || "";
    }
    el.style.display = rolPermitido && staffPermitido && adminPermitido ? el.dataset.displayOriginal : "none";
  });

  // En escritorio (>= 961px) todos los roles arrancan en Portal Web real (sidebar + contenido).
  if (rectoria) {
    setModoVisual("web");
    if ($("active-student-name")) $("active-student-name").textContent = state.user.nombre || "Rectoría";
    if ($("active-student-mat")) $("active-student-mat").textContent = "Bandeja de Firma";
    if ($("drawer-nombre")) $("drawer-nombre").textContent = state.user.nombre || "Rectoría";
    if ($("drawer-matricula")) $("drawer-matricula").textContent = state.user.username || "rectoria";
    if ($("drawer-periodo")) $("drawer-periodo").textContent = "Vigente";
    if ($("drawer-grado")) $("drawer-grado").textContent = "Firma Electrónica";
    if ($("drawer-carrera")) $("drawer-carrera").textContent = "Rectoría Institucional";
    if ($("toolbar-role-label")) {
      $("toolbar-role-label").textContent = `Rectoría · ${state.user.nombre}`;
    }
    cambiarVista("view-bandeja");
  } else if (staff) {
    setModoVisual(esEscritorio ? "web" : "movil");
    if ($("toolbar-role-label")) {
      $("toolbar-role-label").textContent = `Personal (${state.user.rol}) · ${state.user.nombre}`;
    }
    cambiarVista(rol === "docente" ? "view-inicio" : "view-bandeja");
  } else {
    setModoVisual(esEscritorio ? "web" : "movil");
    if ($("toolbar-role-label")) {
      $("toolbar-role-label").textContent = `Portal del Alumno · ${state.user.matricula}`;
    }
  }

  // Si la vista activa no aplica al rol, abrir la primera vista permitida.
  const vistaActiva = document.querySelector(".uni-view.active");
  if (vistaActiva && vistaActiva.style.display === "none") {
    const primera = [...document.querySelectorAll(".uni-view")].find((v) => v.style.display !== "none");
    if (primera) cambiarVista(primera.id);
  }

  if ($("active-user-role-pill")) {
    $("active-user-role-pill").textContent = state.user?.rol || "alumno";
  }
}

function abrirMenu(abrir) {
  $("uni-drawer")?.classList.toggle("open", abrir);
  $("uni-drawer")?.setAttribute("aria-hidden", abrir ? "false" : "true");
  $("drawer-backdrop")?.classList.toggle("open", abrir);
}

function abrirMoreSheet(abrir) {
  const sheet = $("bnav-more-sheet");
  const back = $("bnav-more-backdrop");
  const btn = $("btn-bnav-mas");
  sheet?.classList.toggle("open", abrir);
  sheet?.setAttribute("aria-hidden", abrir ? "false" : "true");
  back?.classList.toggle("open", abrir);
  back?.setAttribute("aria-hidden", abrir ? "false" : "true");
  btn?.setAttribute("aria-expanded", abrir ? "true" : "false");
}

function cambiarVista(viewId) {
  document.querySelectorAll(".uni-view").forEach((v) => {
    v.classList.toggle("active", v.id === viewId);
  });
  document.querySelectorAll(".drawer-link").forEach((l) => {
    l.classList.toggle("active", l.dataset.nav === viewId);
  });
  const enSheet = ["view-constancias", "view-tramites", "view-bandeja", "view-alta-alumno", "view-caja", "view-corte"].includes(viewId);
  document.querySelectorAll(".bnav-btn").forEach((b) => {
    const activo = b.id === "btn-bnav-mas" ? enSheet : b.dataset.view === viewId;
    b.classList.toggle("active", activo);
  });
  abrirMenu(false);
  abrirMoreSheet(false);
  if (viewId === "view-alta-alumno") initAltaAlumno();
  if (viewId === "view-caja" && isFinanzasOrAdmin()) cargarCajaAlumnos().catch(() => {});
  if (viewId === "view-corte" && isFinanzasOrAdmin()) cargarCorteDia();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function cargarSystemInfo() {
  try {
    // /api/system-info es información interna: solo se consulta con sesión de personal.
    if (!isStaff()) return;
    const info = await apiFetch("/api/system-info");
    const box = $("benchmark-box");
    if (!box) return;

    const modelos = info.modelos_locales || [];
    const sel = $("select-modelo-chat");
    if (sel && modelos.length > 0) {
      const actual = sel.value;
      sel.innerHTML = "";
      for (const m of modelos) {
        const opt = document.createElement("option");
        opt.value = m.name;
        const etiqueta =
          m.name === "bonsai-2:2b"
            ? "Ultra ligero · Bonsai-2 (911 MB)"
            : m.name === "qwen2.5:1.5b"
              ? "Rápido · Qwen 2.5 (986 MB)"
              : m.name === "qwen3:4b-instruct"
                ? "Alta precisión · Qwen 3 (2.3 GB)"
                : `${m.name} (${m.size_gb} GB)`;
        opt.textContent = etiqueta;
        sel.appendChild(opt);
      }
      if ([...sel.options].some((o) => o.value === info.modelo_recomendado)) {
        sel.value = info.modelo_recomendado;
      } else if ([...sel.options].some((o) => o.value === actual)) {
        sel.value = actual;
      }
    }

    const bm = info.benchmark_modelos;
    if (bm && Array.isArray(bm.modelos)) {
      const filas = bm.modelos
        .map((m) => {
          const tiempo = m.tiempo_ms ? `${(Number(m.tiempo_ms) / 1000).toFixed(1)} s` : escapeHtml(m.estado);
          return `<div>• <strong>${escapeHtml(m.modelo)}</strong> (${escapeHtml(m.tamano_gb)} GB): ${tiempo}</div>`;
        })
        .join("");
      box.innerHTML = filas;
    } else {
      box.textContent = `Base de datos respondiendo en ${info.db_latency_ms} ms. Modelo activo: ${info.modelo_recomendado}.`;
    }
  } catch (_) {}
}

async function cargarAlumnos() {
  if (!isAdminStaff()) return;
  const data = await apiFetch("/api/alumnos");
  const lista = Array.isArray(data.alumnos) ? data.alumnos : [];
  if (isStaff() && lista.length && !lista.some((al) => al.matricula === state.matricula)) {
    state.matricula = lista[0].matricula;
    sessionStorage.setItem(FOCUS_KEY, state.matricula);
  }
  const sel = $("select-alumno-drawer");
  if (sel) {
    sel.innerHTML = "";
    for (const al of lista) {
      const opt = document.createElement("option");
      opt.value = al.matricula;
      opt.textContent = `${al.matricula} — ${al.nombre}`;
      sel.appendChild(opt);
    }
    sel.value = state.matricula;
  }

  const pillsWrap = $("account-quick-pills");
  if (pillsWrap) {
    pillsWrap.innerHTML = "";
    for (const al of lista.slice(0, 5)) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `account-pill ${al.matricula === state.matricula ? "active" : ""}`;
      btn.dataset.matricula = al.matricula;
      const nombreCorto = (al.nombre || al.matricula || "").split(" ")[0] || al.matricula;
      btn.textContent = nombreCorto;
      btn.title = `${al.nombre} (${al.matricula})`;
      btn.addEventListener("click", () => seleccionarAlumno(al.matricula));
      pillsWrap.appendChild(btn);
    }
  }
  state.alumnosLista = lista;
}

async function cargarResumen(seq = state.requestSeq) {
  if (!state.user) return;
  if (isRectoria()) {
    await cargarBandejaPendientes();
    marcarSincronizadoAhora();
    return;
  }
  const targetMat = state.matricula;
  if (!targetMat) {
    marcarSincronizadoAhora();
    return;
  }
  const res = await apiFetch(`/api/alumnos/${encodeURIComponent(targetMat)}/resumen`);
  if (seq !== state.requestSeq || targetMat !== state.matricula) return;
  state.resumen = res;
  renderDrawer(res);
  renderHomeKpiStrip(res);
  renderHomeSummaryBanner(res);
  renderCalificaciones(res);
  renderHorario(res);
  renderFinanzas(res);
  renderMisTramites(res);
  renderConstanciasYTramites(res);
  renderNotificaciones(res);
  if (isStaff()) {
    await cargarBandejaPendientes();
    if (isAdminStaff()) {
      await cargarMonitorCoordinacion();
      await renderReportesPanel();
      if (isControlOrAdmin()) {
        await renderBitacoraGlobalPanel();
      }
    } else {
      renderMonitorDocente(res);
    }
    renderDocentePanel(res);
    if (state.coordFiltro === "db" && isAdminOrCoord()) {
      await cargarExploradorBD(state.dbTabla, state.dbSql);
    }
  }
  marcarSincronizadoAhora();
}

function marcarSincronizadoAhora() {
  state.lastSyncMs = Date.now();
  actualizarTextoSincronizacion();
}

function actualizarTextoSincronizacion() {
  const segs = Math.max(0, Math.floor((Date.now() - state.lastSyncMs) / 1000));
  let texto;
  if (state.pollError) {
    texto = "Sin conexión de actualización · Reintentar";
  } else if (document.hidden) {
    texto = "En pausa (pestaña en segundo plano)";
  } else {
    texto = `Actualizado hace ${segs} s`;
  }
  ["toolbar-sync-label", "bandeja-sync-chip", "inicio-sync-chip", "tramites-sync-chip"].forEach((id) => {
    const el = $(id);
    if (el) el.textContent = texto;
  });
}

/** Campana: contador de avisos sin leer, visible para alumno y personal. */
function actualizarBadgesNotificaciones(total) {
  const n = Number(total || 0);
  state.notifNoLeidas = n;
  ["badge-notif-header", "badge-notif-toolbar", "badge-notif-drawer", "badge-notif-sheet", "badge-notif-nav"].forEach((id) => {
    const el = $(id);
    if (!el) return;
    el.textContent = String(n);
    el.style.display = n > 0 ? "inline-flex" : "none";
  });
  const bell = $("btn-notif-bell");
  if (bell) {
    bell.setAttribute("aria-label", n > 0 ? `Abrir notificaciones: ${n} sin leer` : "Abrir notificaciones");
    bell.classList.toggle("tiene-avisos", n > 0);
  }
}

/**
 * Desplaza SOLO el contenedor con scroll más cercano hasta el elemento.
 * scrollIntoView movía también los contenedores externos (marco del celular
 * y la página), dejando el encabezado fuera y un hueco bajo el menú inferior.
 */
function desplazarDentroDeContenedor(el, margen = 8) {
  if (!el) return;
  let p = el.parentElement;
  while (p && p !== document.body && p !== document.documentElement) {
    const cs = getComputedStyle(p);
    if (/(auto|scroll)/.test(cs.overflowY) && p.scrollHeight > p.clientHeight + 1) {
      const top = el.getBoundingClientRect().top - p.getBoundingClientRect().top + p.scrollTop - margen;
      p.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
      return;
    }
    p = p.parentElement;
  }
}

function abrirNotificaciones() {
  cambiarVista("view-notificaciones");
  document.querySelectorAll(".phone-shell").forEach((el) => { el.scrollTop = 0; });
  const lista = $("notif-list");
  setTimeout(() => desplazarDentroDeContenedor(lista), 60);
}

/** Convierte una novedad técnica en una frase humana para el aviso discreto. */
function mensajeNovedadHumano(nov) {
  if (!nov) return "Hay una actualización en tu expediente.";
  const t = `${nov.titulo || ""} ${nov.mensaje || ""}`.toLowerCase();
  if (/constancia/.test(t) && /(lista|firmad|descarg)/.test(t)) return "Tu constancia ya está lista para descargar.";
  if (/constancia/.test(t) && /(rechaz|no aprobad)/.test(t)) return "Tu constancia fue rechazada. Revisa el motivo en Avisos.";
  if (/servicio social|horas/.test(t) && /(valid|acredit|aprob)/.test(t)) return "Tus horas de Servicio Social ya fueron validadas.";
  if (/beca/.test(t) && /(aprob|dictamin)/.test(t)) return "Tu beca ya fue dictaminada.";
  if (/beca/.test(t) && /rechaz/.test(t)) return "Tu solicitud de beca fue rechazada. Revisa el motivo en Avisos.";
  if (/baja/.test(t) && /(autoriz|aprob)/.test(t)) return "Tu solicitud de baja fue autorizada.";
  if (/baja/.test(t) && /rechaz/.test(t)) return "Tu solicitud de baja fue rechazada. Revisa el motivo en Avisos.";
  if (/reingreso/.test(t) && /(autoriz|aprob)/.test(t)) return "Tu reingreso fue autorizado. Ya puedes volver a clases.";
  if (/credential|credencial/.test(t)) return "Tu credencial cambió de estado.";
  if (/pago|recibo/.test(t)) return "Se registró un movimiento en tus pagos.";
  return nov.titulo ? `${nov.titulo}` : "Hay una actualización en tu expediente.";
}


function detenerPollingNovedades() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  if (state.syncTickTimer) {
    clearInterval(state.syncTickTimer);
    state.syncTickTimer = null;
  }
}

async function verificarNovedadesPolling() {
  if (!state.token || !state.user || document.hidden) return;
  try {
    const qDesde = state.novedadesDesde ? `?desde=${encodeURIComponent(state.novedadesDesde)}` : "";
    const nov = await apiFetch(`/api/novedades${qDesde}`);
    state.pollError = false;
    const prevDesde = state.novedadesDesde;
    state.novedadesDesde = nov.servidor_ts || state.novedadesDesde;
    actualizarBadgesPendientes(nov.pendientes_total || 0);

    const hayCambiosNuevos =
      prevDesde !== null &&
      Array.isArray(nov.recientes) &&
      nov.recientes.length > 0 &&
      nov.recientes[0].id !== state.ultimoNovedadId;

    const totalCambioStaff =
      isStaff() && state.bandeja && Number(nov.pendientes_total) !== Number(state.bandeja.total_pendientes);

    if (hayCambiosNuevos) {
      state.ultimoNovedadId = nov.recientes[0].id;
    }
    if (hayCambiosNuevos || totalCambioStaff) {
      if (isStaff()) {
        await cargarBandejaPendientes();
      }
      if (!isRectoria()) {
        await cargarResumen();
      }
      if (hayCambiosNuevos && nov.recientes[0]) {
        mostrarNovedadDiscreta(mensajeNovedadHumano(nov.recientes[0]));
      }
    }
    marcarSincronizadoAhora();
  } catch (err) {
    state.pollError = true;
    actualizarTextoSincronizacion();
    if (err?.status === 401) return;
  }
}

function iniciarPollingNovedades() {
  detenerPollingNovedades();
  if (!state.token || !state.user) return;
  state.syncTickTimer = setInterval(actualizarTextoSincronizacion, 1000);
  state.pollTimer = setInterval(() => {
    if (!document.hidden && state.token) {
      verificarNovedadesPolling();
    }
  }, 10000);
}

async function refrescarDespuesDeAccion() {
  await cargarResumen();
  if (isStaff() && !isRectoria()) {
    await cargarBandejaPendientes();
  }
  marcarSincronizadoAhora();
}

function actualizarBadgesPendientes(total) {
  const n = Number(total || 0);
  [
    "badge-pendientes-toolbar",
    "badge-pendientes-drawer",
    "badge-pendientes-sheet",
    "badge-pendientes-nav",
    "badge-pendientes-rect",
  ].forEach((id) => {
    const el = $(id);
    if (!el) return;
    el.textContent = String(n);
    if (id === "badge-pendientes-nav") {
      el.style.display = isStaff() && n > 0 ? "inline-flex" : "none";
    }
  });
}

async function cargarBandejaPendientes() {
  if (!isStaff() || !state.token) return;
  try {
    const params = new URLSearchParams();
    if (state.bandejaBusqueda.trim()) params.set("q", state.bandejaBusqueda.trim());
    if (state.bandejaFiltro && state.bandejaFiltro !== "TODOS") params.set("tipo", state.bandejaFiltro);
    const qs = params.toString();
    const data = await apiFetch(`/api/bandeja${qs ? `?${qs}` : ""}`);
    state.bandeja = data;
    actualizarBadgesPendientes(data.total_pendientes || 0);
    renderBandejaPendientes(data);
    if (state.resumen) renderHomeSummaryBanner(state.resumen);
  } catch (_) {}
}

function renderBandejaPendientes(data) {
  const total = Number(data?.total_pendientes || 0);
  const items = Array.isArray(data?.pendientes) ? data.pendientes : [];
  const heroEl = $("bandeja-hero-card");
  const titleEl = $("bandeja-view-title");
  const filtEl = $("bandeja-filtros");
  const listEl = $("bandeja-cards-list");
  const sideEl = $("coord-pendientes-panel");

  if (titleEl) {
    titleEl.textContent = isRectoria() ? "Bandeja de firma — Rectoría" : "Bandeja de pendientes";
  }

  const descRol = isRectoria()
    ? "Aquí aparecen únicamente los documentos aprobados por Control Escolar que esperan tu firma electrónica."
    : "Solicitudes ordenadas para atención inmediata. Usa los botones grandes para revisar, aprobar o rechazar con motivo.";

  if (heroEl) {
    heroEl.innerHTML = `
      <div>
        <div class="bandeja-hero-count">Tienes ${total} pendiente${total === 1 ? "" : "s"} hoy</div>
        <div style="font-size:0.95rem;opacity:0.95;margin-top:4px;">${escapeHtml(descRol)}</div>
      </div>
      <button id="btn-refrescar-bandeja-now" class="outline-pill-btn btn-touch-lg" style="background:#ffffff;color:var(--uni-navy);border-color:#ffffff;" type="button">${iconSvg("refresh")} Actualizar ahora</button>
    `;
    $("btn-refrescar-bandeja-now")?.addEventListener("click", () => cargarBandejaPendientes());
  }

  if (filtEl) {
    const categorias = [
      { key: "TODOS", icon: "inbox", label: `Todos (${total})` },
      ...(isRectoria()
        ? [
            { key: "CONSTANCIA_FIRMA", icon: "pen-tool", label: "Constancias por firmar" },
            { key: "TITULACION_FIRMA", icon: "graduation-cap", label: "Actas por firmar" },
          ]
        : isFinanzasOrAdmin() && !isControlOrAdmin()
          ? [{ key: "BECA", icon: "graduation-cap", label: "Becas pendientes" }]
          : [
              { key: "CONSTANCIA_REVISION", icon: "file-check", label: "Constancias" },
              { key: "SERVICIO_SOCIAL", icon: "users", label: "Servicio Social" },
              { key: "BAJA", icon: "clipboard", label: "Bajas" },
              { key: "CREDENCIAL", icon: "id-card", label: "Credenciales" },
              ...(isAdminOrCoord() || isFinanzasOrAdmin() ? [{ key: "BECA", icon: "graduation-cap", label: "Becas" }] : []),
            ]),
    ];
    filtEl.innerHTML = categorias
      .map(
        (c) => `<button type="button" class="bandeja-filter-pill ${state.bandejaFiltro === c.key ? "active" : ""}" data-bandeja-cat="${c.key}">${iconSvg(c.icon)} ${escapeHtml(c.label)}</button>`
      )
      .join("");
    filtEl.querySelectorAll(".bandeja-filter-pill").forEach((b) => {
      b.addEventListener("click", () => {
        state.bandejaFiltro = b.dataset.bandejaCat || "TODOS";
        cargarBandejaPendientes();
      });
    });
  }

  const renderCardHtml = (it) => {
    const evTag = it.tiene_evidencia
      ? `<span class="pill-ok">${iconSvg("check")} Con respaldo / evidencia</span>`
      : `<span class="pill-pending">Sin archivo adjunto</span>`;
    let btnsHtml = "";
    if (it.categoria === "CONSTANCIA_REVISION") {
      btnsHtml = `
        <button type="button" class="navy-pill-btn btn-touch-lg btn-bandeja-act" data-act="aprobar_constancia" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("check")} Aprobar y enviar a Rectoría</button>
        <button type="button" class="outline-pill-btn btn-touch-lg btn-bandeja-act" data-act="en_revision_constancia" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("search")} Marcar en revisión</button>
        <button type="button" class="btn-touch-lg btn-danger-outline btn-bandeja-act" data-act="rechazar_constancia" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("x")} Rechazar</button>
      `;
    } else if (it.categoria === "CONSTANCIA_FIRMA") {
      btnsHtml = `
        <button type="button" class="navy-pill-btn btn-touch-lg btn-bandeja-act" data-act="firmar_constancia" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("pen-tool")} Firmar electrónicamente</button>
        <button type="button" class="btn-touch-lg btn-danger-outline btn-bandeja-act" data-act="rechazar_firma_constancia" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("x")} Rechazar</button>
      `;
    } else if (it.categoria === "TITULACION_FIRMA") {
      btnsHtml = `
        <button type="button" class="navy-pill-btn btn-touch-lg btn-bandeja-act" data-act="firmar_titulacion" data-id="${escapeHtml(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("pen-tool")} Firmar Acta</button>
      `;
    } else if (it.categoria === "SERVICIO_SOCIAL") {
      btnsHtml = `
        <button type="button" class="navy-pill-btn btn-touch-lg btn-bandeja-act" data-act="validar_ss" data-id="${Number(it.entidad_id)}" data-horas="${Number(it.horas || 0)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("check")} Validar ${Number(it.horas || 0)} h</button>
        <button type="button" class="btn-touch-lg btn-danger-outline btn-bandeja-act" data-act="rechazar_ss" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("x")} Rechazar</button>
      `;
    } else if (it.categoria === "BECA") {
      btnsHtml = `
        <button type="button" class="navy-pill-btn btn-touch-lg btn-bandeja-act" data-act="aprobar_beca" data-id="${Number(it.entidad_id)}" data-pct="${Number(it.porcentaje_solicitado || 20)}" data-mat="${escapeHtml(it.matricula)}" data-nombre="${escapeHtml(it.alumno_nombre)}">${iconSvg("check")} Aprobar ${Number(it.porcentaje_solicitado || 20)}%</button>
        <button type="button" class="btn-touch-lg btn-danger-outline btn-bandeja-act" data-act="rechazar_beca" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}" data-nombre="${escapeHtml(it.alumno_nombre)}">${iconSvg("x")} Rechazar</button>
      `;
    } else if (it.categoria === "BAJA") {
      btnsHtml = `
        <button type="button" class="navy-pill-btn btn-touch-lg btn-bandeja-act" data-act="autorizar_baja" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}" data-nombre="${escapeHtml(it.alumno_nombre)}">${iconSvg("check")} Autorizar baja</button>
        <button type="button" class="btn-touch-lg btn-danger-outline btn-bandeja-act" data-act="rechazar_baja" data-id="${Number(it.entidad_id)}" data-mat="${escapeHtml(it.matricula)}" data-nombre="${escapeHtml(it.alumno_nombre)}">${iconSvg("x")} Rechazar</button>
      `;
    } else if (it.categoria === "CREDENCIAL") {
      btnsHtml = `
        <button type="button" class="navy-pill-btn btn-touch-lg btn-bandeja-act" data-act="avanzar_credencial" data-id="${Number(it.entidad_id)}" data-estado="${escapeHtml(it.estado)}" data-mat="${escapeHtml(it.matricula)}">${iconSvg("arrow-right")} Avanzar etapa</button>
      `;
    }
    const verExpBtn = isRectoria()
      ? ""
      : `<button type="button" class="outline-pill-btn btn-touch-lg btn-bandeja-enfocar" data-mat="${escapeHtml(it.matricula)}">Ver expediente</button>`;

    return `
      <article class="pendiente-card">
        <div class="pendiente-card-head">
          <div>
            <span class="pendiente-area-badge">${escapeHtml(it.area)}</span>
            <h3 class="pendiente-card-title">${escapeHtml(it.titulo)}</h3>
          </div>
          <span class="pill-pending">${escapeHtml(etiquetaEstado(it.estado))}</span>
        </div>
        <div class="pendiente-card-meta">
          <div><strong>Alumno:</strong> ${escapeHtml(it.alumno_nombre)} (${escapeHtml(it.matricula)}) ${it.carrera ? `· ${escapeHtml(it.carrera)}` : ""}</div>
          <div style="margin-top:4px;">${escapeHtml(it.detalle)}</div>
          <div style="margin-top:6px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
            <span><strong>Recibido:</strong> ${escapeHtml(it.fecha || "")}</span>
            ${evTag}
          </div>
        </div>
        <div class="pendiente-actions">
          ${btnsHtml}
          ${verExpBtn}
        </div>
      </article>
    `;
  };

  if (listEl) {
    listEl.innerHTML = items.length
      ? items.map(renderCardHtml).join("")
      : `<div class="empty-state">
           <div class="empty-state-ico">${iconSvg("check-circle")}</div>
           <strong>Todo al día</strong>
           <span>No tienes solicitudes pendientes en este momento.</span>
         </div>`;
    enlazarEventosBandeja(listEl);
  }

  if (sideEl && !isRectoria()) {
    sideEl.innerHTML = `
      <div class="bandeja-hero-card" style="padding:14px 16px;margin-bottom:10px;">
        <div>
          <div class="bandeja-hero-count" style="font-size:1.15rem;">Tienes ${total} pendiente${total === 1 ? "" : "s"} hoy</div>
          <div style="font-size:0.9rem;opacity:0.95;">Atiende solicitudes con un clic o abre la bandeja completa.</div>
        </div>
        <button id="btn-abrir-bandeja-full" class="outline-pill-btn btn-touch-lg" style="background:#ffffff;color:var(--uni-navy);border-color:#ffffff;" type="button">Abrir Bandeja Completa →</button>
      </div>
      <div class="bandeja-cards-list">
        ${items.slice(0, 3).map(renderCardHtml).join("")}
      </div>
    `;
    $("btn-abrir-bandeja-full")?.addEventListener("click", () => cambiarVista("view-bandeja"));
    enlazarEventosBandeja(sideEl);
  }
}

function enlazarEventosBandeja(container) {
  container.querySelectorAll(".btn-bandeja-enfocar").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await seleccionarAlumno(btn.dataset.mat);
      cambiarVista("view-constancias");
    });
  });
  container.querySelectorAll(".btn-bandeja-act").forEach((btn) => {
    btn.addEventListener("click", () => ejecutarAccionBandeja(btn));
  });
}

async function ejecutarAccionBandeja(btn) {
  const act = btn.dataset.act;
  const id = btn.dataset.id;
  const mat = btn.dataset.mat;
  btn.disabled = true;
  try {
    if (act === "aprobar_constancia") {
      const c = await confirmarAccionDialogo(
        "Enviar constancia a Rectoría",
        `¿Confirmas que el expediente de ${mat} está completo y listo para firma electrónica de Rectoría?`,
        "Sí, enviar a firma"
      );
      if (!c.ok) return;
      await apiFetch(`/api/constancias/${Number(id)}/revisar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "APROBAR_PARA_FIRMA", observaciones: "Aprobada por Control Escolar." }),
      });
      mostrarToast("Constancia enviada a firma de Rectoría.", "ok");
      mostrarBannerAccion("Constancia aprobada en Control Escolar y enviada a Rectoría.", "ok");
    } else if (act === "en_revision_constancia") {
      await apiFetch(`/api/constancias/${Number(id)}/revisar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "EN_REVISION", observaciones: "En verificación por Control Escolar." }),
      });
      mostrarToast("Constancia marcada en revisión.", "ok");
      mostrarBannerAccion("Constancia marcada en revisión de Control Escolar.", "ok", { detalle: "El alumno verá el avance en Mis Trámites." });
    } else if (act === "rechazar_constancia") {
      const c = await confirmarAccionDialogo(
        "Rechazar solicitud de constancia",
        `Indica claramente qué debe corregir ${mat} para poder volver a solicitar su documento.`,
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      await apiFetch(`/api/constancias/${Number(id)}/revisar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "RECHAZAR", motivo: c.motivo }),
      });
      mostrarToast("Constancia rechazada con motivo registrado.", "ok");
      mostrarBannerAccion(`Solicitud rechazada (${c.motivo}).`, "info");
    } else if (act === "firmar_constancia") {
      const c = await confirmarAccionDialogo(
        "Firmar electrónicamente constancia",
        `Al firmar, el documento oficial de ${mat} quedará habilitado inmediatamente para descarga con sello institucional y código QR.`,
        "Sí, firmar constancia"
      );
      if (!c.ok) return;
      await apiFetch(`/api/constancias/${Number(id)}/firmar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "FIRMAR" }),
      });
      mostrarToast("Documento firmado y habilitado para descarga del alumno.", "ok");
      mostrarBannerAccion("Constancia firmada por Rectoría. El alumno ya puede descargar su PDF.", "ok");
    } else if (act === "rechazar_firma_constancia") {
      const c = await confirmarAccionDialogo(
        "Rechazar firma de constancia",
        `Explica por qué Rectoría rechaza el documento de ${mat}.`,
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      await apiFetch(`/api/constancias/${Number(id)}/firmar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "RECHAZAR", motivo: c.motivo }),
      });
      mostrarToast("Constancia rechazada por Rectoría.", "ok");
      mostrarBannerAccion("Constancia rechazada por Rectoría.", "warn", { detalle: `Motivo registrado: ${c.motivo}` });
    } else if (act === "firmar_titulacion") {
      const c = await confirmarAccionDialogo(
        "Firmar Acta Digital de Titulación",
        `¿Confirmas la firma electrónica de Rectoría sobre el Acta de Titulación de ${mat}?`,
        "Sí, firmar Acta"
      );
      if (!c.ok) return;
      await apiFetch(`/api/titulacion/${encodeURIComponent(mat)}/firmar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "FIRMAR" }),
      });
      mostrarToast("Acta de Titulación firmada por Rectoría.", "ok");
      mostrarBannerAccion("Acta de Titulación firmada por Rectoría.", "ok", { detalle: `El alumno ${mat} ya puede descargar su acta.` });
    } else if (act === "validar_ss") {
      const hrs = Number(btn.dataset.horas || 0);
      const c = await confirmarAccionDialogo(
        "Validar horas de Servicio Social",
        `¿Confirmas acreditar ${hrs} horas de Servicio Social con evidencia adjunta para ${mat}?`,
        `Sí, acreditar ${hrs} h`
      );
      if (!c.ok) return;
      await apiFetch("/api/servicio-social/actualizar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: mat,
          accion: "acreditar_horas",
          horas_agregar: hrs || null,
          observaciones: "Validado desde Bandeja de Pendientes",
        }),
      });
      mostrarToast(`Se validaron ${hrs} h de Servicio Social.`, "ok");
      mostrarBannerAccion(`Horas de Servicio Social (${hrs} h) acreditadas para ${mat}.`, "ok");
    } else if (act === "rechazar_ss") {
      const c = await confirmarAccionDialogo(
        "Rechazar reporte de horas",
        `Indica al alumno ${mat} por qué se rechaza su reporte (p. ej. imagen ilegible o faltan firmas).`,
        "Rechazar reporte",
        true
      );
      if (!c.ok) return;
      await apiFetch("/api/servicio-social/actualizar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matricula: mat, accion: "rechazar_horas", observaciones: c.motivo }),
      });
      mostrarToast("Reporte de horas rechazado.", "ok");
      mostrarBannerAccion("Reporte de horas rechazado.", "warn", { detalle: `Motivo registrado: ${c.motivo}. El alumno deberá corregir o volver a subir su evidencia.` });
    } else if (act === "aprobar_beca") {
      const pct = Number(btn.dataset.pct || 20);
      const nombre = btn.dataset.nombre || mat;
      const c = await confirmarAccionDialogo(
        "Aprobar solicitud de beca",
        `¿Seguro que deseas aprobar la beca de ${pct}% a ${nombre} (${mat})? El descuento se aplicará a su siguiente pago.`,
        `Sí, aprobar ${pct}%`
      );
      if (!c.ok) return;
      await apiFetch(`/api/becas/${Number(id)}/dictaminar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "APROBADA", porcentaje_aprobado: pct, observaciones: "Aprobada desde bandeja de Finanzas" }),
      });
      mostrarToast("Beca aprobada correctamente.", "ok");
      mostrarBannerAccion(`Beca del ${pct}% aprobada para ${mat}.`, "ok");
    } else if (act === "rechazar_beca") {
      const c = await confirmarAccionDialogo(
        "Rechazar solicitud de beca",
        `Escribe el motivo de rechazo para la solicitud de ${mat}.`,
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      await apiFetch(`/api/becas/${Number(id)}/dictaminar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "RECHAZADA", porcentaje_aprobado: 0, observaciones: c.motivo }),
      });
      mostrarToast("Beca rechazada.", "ok");
      mostrarBannerAccion("Beca rechazada.", "warn", { detalle: `Motivo registrado: ${c.motivo}` });
    } else if (act === "autorizar_baja") {
      const c = await confirmarAccionDialogo(
        "Confirmar autorización de baja",
        `¿Seguro que deseas autorizar la baja de ${btn.dataset.nombre || mat} (${mat})? Esta acción modifica su estatus académico y no se puede deshacer automáticamente.`,
        "Sí, autorizar baja"
      );
      if (!c.ok) return;
      await apiFetch(`/api/bajas/${Number(id)}/resolver`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "AUTORIZADA", observaciones: "Autorizada en bandeja de Control Escolar" }),
      });
      mostrarToast("Baja autorizada.", "ok");
      mostrarBannerAccion("Baja autorizada.", "ok", { detalle: `El alumno ${mat} recibió el aviso. Puede solicitar su reingreso cuando lo necesite.` });
    } else if (act === "rechazar_baja") {
      const c = await confirmarAccionDialogo(
        "Rechazar solicitud de baja",
        `Indica el motivo del rechazo para ${mat}.`,
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      await apiFetch(`/api/bajas/${Number(id)}/resolver`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: "RECHAZADA", observaciones: c.motivo }),
      });
      mostrarToast("Solicitud de baja rechazada.", "ok");
      mostrarBannerAccion("Solicitud de baja rechazada.", "warn", { detalle: `Motivo registrado: ${c.motivo}` });
    } else if (act === "avanzar_credencial") {
      const cur = btn.dataset.estado;
      const nxt = cur === "SOLICITADA" ? "EN_IMPRESION" : cur === "EN_IMPRESION" ? "LISTA_PARA_ENTREGA" : "ENTREGADA";
      if (nxt === "ENTREGADA") {
        const c = await confirmarAccionDialogo(
          "Confirmar entrega de credencial",
          `¿Confirmas que entregaste la credencial al alumno ${mat}? Esta acción no se puede deshacer.`,
          "Sí, marcar entregada"
        );
        if (!c.ok) return;
      }
      await apiFetch(`/api/credenciales/${Number(id)}/estado`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ estado: nxt, vigencia: "2027-08-31" }),
      });
      mostrarToast(`Credencial actualizada a ${etiquetaEstado(nxt)}.`, "ok");
      mostrarBannerAccion(`Credencial actualizada: ${etiquetaEstado(nxt)}.`, "ok", { detalle: nxt === "LISTA_PARA_ENTREGA" ? `Avisa al alumno ${mat} que ya puede recogerla.` : "" });
    }
    await refrescarDespuesDeAccion();
  } catch (err) {
    manejarError(err);
  } finally {
    btn.disabled = false;
  }
}

function renderHomeKpiStrip(res) {
  const strip = $("home-kpi-strip");
  if (!strip) return;
  const al = res?.alumno || {};
  const rp = res?.resumen_pagos || {};
  const ss = res?.servicio_social;
  const adeudoNeto = adeudoNetoResumen(rp);
  const credAprob = Number(al.creditos_aprobados || 0);
  const credTot = Number(al.creditos_totales || 0);
  const ssAcum = ss ? Number(ss.horas_acumuladas || 0) : 0;
  const ssReq = ss ? Number(ss.horas_requeridas || 480) : 480;
  const ssLib = ss && ss.estado === "LIBERADO_DIGITAL";

  strip.innerHTML = `
    <div class="kpi-card">
      <span class="kpi-label">Cuatrimestre actual</span>
      <strong class="kpi-value">${escapeHtml(String(al.cuatrimestre_actual || "—"))}°</strong>
      <span class="kpi-sub">${escapeHtml(al.carrera || "Programa vigente")}</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Créditos aprobados</span>
      <strong class="kpi-value">${credAprob}/${credTot || "—"}</strong>
      <span class="kpi-sub">${credTot ? `${Math.round((credAprob / credTot) * 100)}% del plan` : "Kárdex activo"}</span>
    </div>
    <div class="kpi-card ${ssLib ? "is-ok" : ""}">
      <span class="kpi-label">Servicio social</span>
      <strong class="kpi-value">${ssAcum}/${ssReq} h</strong>
      <span class="kpi-sub">${ssLib ? "Liberado digitalmente" : `${Number(ss?.horas_pendientes_validacion || 0)} h por validar`}</span>
    </div>
    <div class="kpi-card ${adeudoNeto === 0 ? "is-ok" : "is-warn"}">
      <span class="kpi-label">Saldo pendiente</span>
      <strong class="kpi-value">$${adeudoNeto.toLocaleString("es-MX")}</strong>
      <span class="kpi-sub">${adeudoNeto === 0 ? "Al corriente" : `${Number(rp.pendientes || 0)} pago(s) por cubrir`}</span>
    </div>
  `;
}

function renderHomeSummaryBanner(res) {
  const box = $("home-summary-banner");
  if (!box) return;
  if (isStaff()) {
    const tot = Number(state.bandeja?.total_pendientes || 0);
    box.innerHTML = `
      <div class="home-cta-card">
        <div>
          <strong>Tienes ${tot} pendiente${tot === 1 ? "" : "s"} hoy</strong>
          <p>Atiende las solicitudes asignadas a tu área con un clic.</p>
        </div>
        <button id="btn-home-ir-bandeja" class="outline-pill-btn btn-touch-lg" style="background:#ffffff;color:var(--uni-navy);border-color:#ffffff;" type="button">Abrir Bandeja (${tot}) →</button>
      </div>
    `;
    $("btn-home-ir-bandeja")?.addEventListener("click", () => cambiarVista("view-bandeja"));
    return;
  }

  const consts = Array.isArray(res.constancias) ? res.constancias : [];
  const activas = consts.filter((c) => ["SOLICITADA", "EN_REVISION", "PENDIENTE_FIRMA"].includes(c.estado)).length;
  const listas = consts.filter((c) => c.estado === "LISTA_PARA_DESCARGA" || (c.estado === "Emitida Digital" && c.firmado_por)).length;
  const ss = res.servicio_social;
  const ssTexto = ss ? `${ss.horas_acumuladas}/${ss.horas_requeridas} h (${ss.horas_pendientes_validacion || 0} h por validar)` : "Sin registro";
  const badgeDrawer = $("badge-tramites-drawer");
  if (badgeDrawer) {
    badgeDrawer.textContent = String(activas);
    badgeDrawer.style.display = activas > 0 ? "inline-flex" : "none";
  }

  box.innerHTML = `
    <div class="home-cta-card is-student">
      <div>
        <strong>Mis Trámites · ${consts.length} constancia${consts.length === 1 ? "" : "s"} (${listas} lista${listas === 1 ? "" : "s"} · ${activas} en proceso)</strong>
        <p>Servicio Social: ${escapeHtml(ssTexto)}. Consulta paso a paso qué sigue en cada trámite.</p>
      </div>
      <button id="btn-home-ir-tramites" class="navy-pill-btn btn-touch-lg" type="button">Ver Mis Trámites →</button>
    </div>
  `;
  $("btn-home-ir-tramites")?.addEventListener("click", () => cambiarVista("view-tramites"));
}

function renderMisTramites(res) {
  const cont = $("lista-mis-tramites");
  if (!cont) return;
  const cards = [];

  const consts = Array.isArray(res.constancias) ? res.constancias : [];
  for (const c of consts) {
    const st = c.estado;
    const rechazado = st === "RECHAZADA";
    const listo = st === "LISTA_PARA_DESCARGA" || (st === "Emitida Digital" && Boolean(c.firmado_por));
    const sinFirmaLegacy = st === "Emitida Digital" && !c.firmado_por;
    const enFirma = st === "PENDIENTE_FIRMA";
    const enRev = st === "EN_REVISION";

    const paso1 = "timeline-step is-done";
    const paso2 = rechazado && !c.firmado_por ? "timeline-step is-rejected" : enFirma || listo ? "timeline-step is-done" : enRev ? "timeline-step is-active" : "timeline-step is-active";
    const paso3 = rechazado && c.firmado_por ? "timeline-step is-rejected" : listo ? "timeline-step is-done" : enFirma ? "timeline-step is-active" : "timeline-step";
    const paso4 = listo ? "timeline-step is-done" : "timeline-step";

    let queSigue = "";
    if (listo) {
      queSigue = `Documento firmado por ${escapeHtml(c.firmado_nombre || "Rectoría")} · Listo para descargar.`;
    } else if (sinFirmaLegacy) {
      queSigue = "Este documento fue emitido sin firma de Rectoría; no es válido para trámites externos. Solicita una nueva constancia certificada.";
    } else if (enFirma) {
      queSigue = "Qué sigue: firma electrónica de Rectoría (tiempo estimado: 1 día hábil).";
    } else if (rechazado) {
      queSigue = `Solicitud rechazada. Motivo: ${c.motivo_rechazo || c.observaciones_control || "Revisa tus requisitos y vuelve a intentarlo."}`;
    } else {
      queSigue = "Qué sigue: revisión de tu expediente por Control Escolar (tiempo estimado: 1 día hábil).";
    }

    cards.push(`
      <article class="tramite-card">
        <div class="tramite-card-head">
          <div>
            <strong>${escapeHtml(c.titulo)}</strong>
            <div class="small-muted">Folio: <code>${escapeHtml(c.folio || `ID-${c.id}`)}</code> · Solicitada: ${escapeHtml(c.fecha)}</div>
          </div>
          <span class="${listo ? "pill-ok" : "pill-pending"}">${escapeHtml(sinFirmaLegacy ? "Emitida sin firma de Rectoría" : etiquetaEstado(st))}</span>
        </div>
        <div class="timeline-steps" aria-label="Avance del trámite">
          <div class="${paso1}">1. Solicitada</div>
          <div class="${paso2}">2. Control Escolar</div>
          <div class="${paso3}">3. Firma Rectoría</div>
          <div class="${paso4}">4. Lista PDF</div>
        </div>
        <div class="tramite-next-box ${rechazado || sinFirmaLegacy ? "is-rejected" : ""}">
          ${escapeHtml(queSigue)}
        </div>
        ${
          listo
            ? `<div class="btn-row" style="margin-top:10px;">
                 <button type="button" class="navy-pill-btn btn-touch-lg btn-dl-tramite-const" data-id="${Number(c.id)}">${iconSvg("download")} Descargar Constancia Oficial PDF</button>
                 ${c.folio ? `<button type="button" class="outline-pill-btn btn-touch-lg btn-verificar-folio-publico" data-folio="${escapeHtml(c.folio)}">${iconSvg("qr-code")} Verificar QR</button>` : ""}
               </div>`
            : ""
        }
      </article>
    `);
  }

  const ss = res.servicio_social;
  if (ss) {
    const lib = ss.estado === "LIBERADO_DIGITAL";
    const pend = Number(ss.horas_pendientes_validacion || 0);
    cards.push(`
      <article class="tramite-card">
        <div class="tramite-card-head">
          <div>
            <strong>Servicio Social · ${escapeHtml(ss.dependencia_empresa)}</strong>
            <div class="small-muted">Validadas: ${ss.horas_acumuladas}/${ss.horas_requeridas} h · Pendientes: ${pend} h</div>
          </div>
          <span class="${lib ? "pill-ok" : "pill-pending"}">${lib ? "Liberado" : pend > 0 ? "En validación" : "En curso"}</span>
        </div>
        <div class="tramite-next-box" style="margin-top:8px;">
          ${
            lib
              ? `Liberado oficialmente (${escapeHtml(ss.folio_liberacion || "")}).`
              : pend > 0
                ? `Tienes ${pend} h en revisión de Control Escolar (tiempo estimado: 1-2 días hábiles).`
                : `Te faltan ${Math.max(0, Number(ss.horas_requeridas) - Number(ss.horas_acumuladas))} h. Sube tu bitácora firmada para reportar hasta 40 h por semana.`
          }
        </div>
        ${
          !lib && esAlumno()
            ? `<div style="margin-top:10px;"><button type="button" class="navy-pill-btn btn-touch-lg btn-tramite-reportar-ss">${iconSvg("plus")} Reportar horas</button></div>`
            : ""
        }
      </article>
    `);
  }

  const becas = Array.isArray(res.becas) ? res.becas : [];
  for (const b of becas) {
    cards.push(`
      <article class="tramite-card">
        <div class="tramite-card-head">
          <div>
            <strong>${escapeHtml(etiquetaTipoBeca(b.tipo_beca))} (${Number(b.porcentaje_solicitado)}%)</strong>
            <div class="small-muted">Solicitada: ${escapeHtml((b.creado_en || "").slice(0, 16))}</div>
          </div>
          <span class="${b.estado === "APROBADA" ? "pill-ok" : "pill-pending"}">${escapeHtml(b.estado === "APROBADA" ? `Aprobada · ${Number(b.porcentaje_aprobado || b.porcentaje_solicitado)}%` : etiquetaEstado(b.estado))}</span>
        </div>
        <div class="tramite-next-box" style="margin-top:8px;">
          ${b.estado === "SOLICITADA" ? "Qué sigue: dictamen de Finanzas y Becas (tiempo estimado: 2 días hábiles)." : escapeHtml(b.observaciones || `Estatus: ${etiquetaEstado(b.estado)}`)}
        </div>
      </article>
    `);
  }

  cont.innerHTML = cards.length
    ? cards.join("")
    : `<div class="soft-card" style="font-size:0.98rem;">Aún no tienes trámites registrados. Usa "+ Pedir Constancia" para iniciar uno.</div>`;

  cont.querySelectorAll(".btn-dl-tramite-const").forEach((btn) => {
    btn.addEventListener("click", () => {
      descargarArchivo(
        `/api/comprobantes/constancia/${encodeURIComponent(state.matricula)}?constancia_id=${Number(btn.dataset.id)}`,
        `constancia_${state.matricula}_${Number(btn.dataset.id)}.pdf`
      );
    });
  });

  cont.querySelectorAll(".btn-tramite-reportar-ss").forEach((btn) => {
    btn.addEventListener("click", () => abrirModalServicioSocial("reportar_horas"));
  });
}

function renderDrawer(res) {
  const a = res.alumno;
  $("drawer-nombre").textContent = a.nombre;
  $("drawer-matricula").textContent = a.matricula;
  if ($("drawer-periodo")) {
    $("drawer-periodo").textContent = a.periodo || "Vigente";
  }
  $("drawer-grado").textContent = `${a.cuatrimestre_actual}° / ${a.cuatrimestres_plan || 9}°`;
  $("drawer-carrera").textContent = a.carrera;

  const partesNombre = String(a.nombre || "").trim().split(/\s+/).filter(Boolean);
  const nombreBarra = partesNombre.length > 2 ? partesNombre.slice(0, 2).join(" ") : (a.nombre || a.matricula || "");
  if ($("active-student-name")) $("active-student-name").textContent = nombreBarra;
  if ($("active-student-mat")) $("active-student-mat").textContent = a.matricula;
  document.querySelectorAll(".account-pill[data-matricula]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.matricula === a.matricula);
  });

  const saludo = $("chat-saludo");
  if (saludo) {
    if (isStaff()) {
      saludo.textContent = `Modo Personal (${state.user.rol}) enfocando el expediente de ${a.nombre} (${a.matricula}).`;
    } else {
      const nombreCorto = (a.nombre || a.matricula || "").split(" ")[0] || a.nombre;
      saludo.textContent = `Hola ${nombreCorto}. Consulta tu horario, calificaciones, pagos o servicio social de forma segura.`;
    }
  }
}

function renderNotificaciones(res) {
  const cont = $("notif-list");
  if (!cont) return;
  const notifs = Array.isArray(res.notificaciones) ? res.notificaciones : [];
  if (notifs.length === 0) {
    cont.innerHTML = `<div class="soft-card small-muted">Sin notificaciones registradas en tu expediente.</div>`;
    actualizarBadgesNotificaciones(0);
    return;
  }
  const noLeidas = notifs.filter((n) => !n.leida).length;
  actualizarBadgesNotificaciones(noLeidas);

  cont.innerHTML = `
    <div class="small-muted" style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
      <span>${noLeidas > 0 ? `${noLeidas} aviso(s) sin leer` : "Todos los avisos están leídos."}</span>
      ${noLeidas > 0 ? `<button id="btn-leer-todas-notif" class="outline-pill-btn" style="padding:3px 9px;font-size:0.7rem;" type="button">Marcar todas como leídas</button>` : ""}
    </div>
    ${notifs
    .map(
      (n) => `
      <div class="notif-card" style="${n.leida ? "opacity:0.78;" : "border-left:3px solid var(--uni-navy);"}">
        <div class="notif-row">
          <strong>${escapeHtml(n.titulo)}</strong>
          <span>${escapeHtml(etiquetaEstado(n.tipo))} · ${escapeHtml((n.creado_en || "").slice(0, 16))}</span>
        </div>
        <p>${escapeHtml(n.mensaje)}</p>
        ${
          n.leida
            ? `<div class="small-muted">${iconSvg("check")} Leída</div>`
            : `<button class="outline-pill-btn btn-leer-notif" data-notif-id="${Number(n.id)}" style="padding:3px 9px;font-size:0.7rem;" type="button">Marcar como leída</button>`
        }
      </div>
    `
    )
    .join("")}
  `;

  cont.querySelectorAll(".btn-leer-notif").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/notificaciones/${Number(btn.dataset.notifId)}/leer`, { method: "POST" });
        await cargarResumen();
      } catch (err) {
        manejarError(err, "No se pudo marcar el aviso como leído");
      }
    });
  });

  $("btn-leer-todas-notif")?.addEventListener("click", async () => {
    const pendientes = notifs.filter((n) => !n.leida);
    try {
      for (const n of pendientes) {
        await apiFetch(`/api/notificaciones/${Number(n.id)}/leer`, { method: "POST" });
      }
      mostrarToast("Avisos marcados como leídos.", "ok");
      mostrarBannerAccion("Todos tus avisos quedaron marcados como leídos.", "ok");
      await cargarResumen();
    } catch (err) {
      manejarError(err, "No se pudieron marcar todos los avisos");
    }
  });
}

function renderHorario(res) {
  const metaEl = $("horario-meta-line");
  const claveEl = $("horario-clave");
  const grupoEl = $("horario-grupo");
  const inicioEl = $("horario-inicio");

  if (res.horario) {
    const aulaTxt = res.horario.aula ? ` · Aula ${res.horario.aula}` : "";
    const turnoTxt = res.horario.turno ? ` · ${res.horario.turno}` : "";
    if (metaEl) metaEl.innerHTML = `<strong>${escapeHtml(res.horario.plantel)}</strong>${escapeHtml(turnoTxt)}${escapeHtml(aulaTxt)} · ${escapeHtml(res.horario.ciclo)}`;
    if (claveEl) claveEl.textContent = `Clave: ${res.horario.clave_documento}`;
    if (grupoEl) grupoEl.textContent = res.horario.grupo;
    if (inicioEl) inicioEl.textContent = `Inicio de Clases: ${res.horario.inicio_clases}`;
  } else {
    if (metaEl) metaEl.innerHTML = `<strong>${escapeHtml(res.alumno.plantel)}</strong> · ${escapeHtml(res.alumno.modalidad)}`;
    if (claveEl) claveEl.textContent = "Horario Digital";
    if (grupoEl) grupoEl.textContent = `${res.alumno.cuatrimestre_actual}° Cuatri`;
    if (inicioEl) inicioEl.textContent = `Matrícula: ${res.alumno.matricula}`;
  }

  const tbody = $("tbody-horario");
  const mobDays = $("horario-mobile-days");
  if (tbody) {
    if (!res.horario || !res.horario.bloques || res.horario.bloques.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6">Sin bloques horarios asignados aún para ${escapeHtml(res.alumno.matricula)}.</td></tr>`;
    } else {
      const celda = (item) => {
        if (!item) return `<span class="small-muted">—</span>`;
        const aulaLbl = item.aula ? ` · ${escapeHtml(item.aula)}` : "";
        return `<span class="celda-materia">${escapeHtml(item.materia)}</span><span class="celda-prof">${escapeHtml(item.profesor)}${aulaLbl}</span>`;
      };

      tbody.innerHTML = res.horario.bloques
        .map(
          (b) => `
          <tr>
            <td class="horario-hora">${escapeHtml(b.bloque)}<br>${escapeHtml(b.hora)}</td>
            <td>${celda(b.Lu)}</td>
            <td>${celda(b.Ma)}</td>
            <td>${celda(b.Mi)}</td>
            <td>${celda(b.Ju)}</td>
            <td>${celda(b.Vi)}</td>
          </tr>
        `
        )
        .join("");
    }
  }

  if (mobDays) {
    renderHorarioMovil(mobDays, res);
  }

  cargarPanelGruposControl(res);
  cargarGruposDocente();
}

function renderHorarioMovil(cont, res) {
  const diasOrden = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sa"];
  const diasNombre = { Lu: "Lunes", Ma: "Martes", Mi: "Miércoles", Ju: "Jueves", Vi: "Viernes", Sa: "Sábado" };
  const porDia = { Lu: [], Ma: [], Mi: [], Ju: [], Vi: [], Sa: [] };

  const detalle = res?.horario?.bloques_detalle;
  const bloquesGrid = res?.horario?.bloques;
  if (Array.isArray(detalle) && detalle.length > 0) {
    detalle.forEach((d) => {
      const key = String(d.dia_semana || "").slice(0, 2);
      if (porDia[key]) {
        porDia[key].push({
          bloque: d.bloque,
          hora: `${d.hora_inicio} - ${d.hora_fin}`,
          materia: d.materia,
          profesor: d.profesor_nombre,
          aula: d.aula_clave || "",
        });
      }
    });
  } else if (Array.isArray(bloquesGrid) && bloquesGrid.length > 0) {
    bloquesGrid.forEach((b) => {
      ["Lu", "Ma", "Mi", "Ju", "Vi"].forEach((dKey) => {
        if (b[dKey]) {
          porDia[dKey].push({
            bloque: b.bloque,
            hora: b.hora,
            materia: b[dKey].materia,
            profesor: b[dKey].profesor,
            aula: b[dKey].aula || "",
          });
        }
      });
    });
  }

  const haySabado = porDia.Sa.length > 0;
  const diasVisibles = haySabado ? diasOrden : diasOrden.slice(0, 5);
  const totalClases = diasVisibles.reduce((acc, k) => acc + porDia[k].length, 0);
  if (totalClases === 0) {
    cont.innerHTML = `<div class="horario-day-empty">Sin bloques horarios asignados aún para ${escapeHtml(res.alumno.matricula)}.</div>`;
    return;
  }

  const mapJsDay = { 1: "Lu", 2: "Ma", 3: "Mi", 4: "Ju", 5: "Vi", 6: "Sa" };
  const hoyJs = new Date();
  const hoyKey = mapJsDay[hoyJs.getDay()] || null;
  const mananaKey = mapJsDay[(hoyJs.getDay() + 1) % 7] || null;
  const offsetSemana = { Lu: 0, Ma: 1, Mi: 2, Ju: 3, Vi: 4, Sa: 5 };
  const lunes = new Date(hoyJs);
  lunes.setDate(hoyJs.getDate() - ((hoyJs.getDay() + 6) % 7));
  const fechaDeDia = (k) => {
    const d = new Date(lunes);
    d.setDate(lunes.getDate() + (offsetSemana[k] ?? 0));
    try {
      return new Intl.DateTimeFormat("es-MX", { weekday: "short", day: "numeric", month: "short" }).format(d).replace(" de ", " ");
    } catch (_) {
      return d.toISOString().slice(5, 10);
    }
  };
  const etiquetaDia = (k) => {
    if (k === hoyKey) return { principal: "Hoy", fecha: fechaDeDia(k) };
    if (k === mananaKey) return { principal: "Mañana", fecha: fechaDeDia(k) };
    return { principal: diasNombre[k] || k, fecha: fechaDeDia(k) };
  };
  const idxHoy = diasVisibles.indexOf(hoyKey);
  const diasMostrados = idxHoy > 0 ? [...diasVisibles.slice(idxHoy), ...diasVisibles.slice(0, idxHoy)] : diasVisibles;
  const primerConClases = diasMostrados.find((k) => porDia[k].length > 0) || "Lu";
  if (!state.horarioDiaActivo || !diasMostrados.includes(state.horarioDiaActivo)) {
    // Prioridad: abrir SIEMPRE en HOY (aunque no tenga clases) para no engañar al alumno.
    state.horarioDiaActivo = hoyKey && diasMostrados.includes(hoyKey) ? hoyKey : primerConClases;
  }

  const renderListaDia = () => {
    const activo = state.horarioDiaActivo;
    cont.querySelectorAll(".horario-day-tab").forEach((b) => {
      const on = b.dataset.day === activo;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    const listEl = cont.querySelector(".horario-day-cards");
    if (!listEl) return;
    const items = porDia[activo] || [];
    if (!items.length) {
      const siguiente = diasMostrados.find((k) => k !== activo && porDia[k].length > 0);
      const esHoy = activo === hoyKey;
      listEl.innerHTML = `<div class="horario-day-empty">
        <strong>${esHoy ? "Hoy no tienes clases." : `Sin clases programadas el ${escapeHtml(diasNombre[activo] || activo)}.`}</strong>
        ${siguiente ? `<div style="margin-top:8px;"><button type="button" class="outline-pill-btn btn-touch-lg" data-ir-dia="${siguiente}">Ver ${siguiente === mananaKey ? "mañana" : escapeHtml(diasNombre[siguiente] || siguiente)} →</button></div>` : ""}
      </div>`;
      listEl.querySelector("[data-ir-dia]")?.addEventListener("click", (e) => {
        state.horarioDiaActivo = e.currentTarget.dataset.irDia;
        renderListaDia();
      });
      return;
    }
    listEl.innerHTML = items
      .map(
        (it) => `
        <article class="horario-day-card">
          <div class="hdc-top">
            <span class="hdc-time">${iconSvg("clock")} ${escapeHtml(it.hora)}${it.bloque ? ` · Bloque ${escapeHtml(String(it.bloque))}` : ""}</span>
            ${it.aula ? `<span class="hdc-aula">Aula ${escapeHtml(it.aula)}</span>` : ""}
          </div>
          <div class="hdc-mat">${escapeHtml(it.materia)}</div>
          <div class="hdc-prof">${iconSvg("user")} ${escapeHtml(it.profesor)}</div>
        </article>`
      )
      .join("");
  };

  cont.innerHTML = `
    <div class="horario-day-tabs" role="tablist" aria-label="Días de la semana">
      ${diasMostrados
        .map(
          (k) => {
            const et = etiquetaDia(k);
            return `
          <button class="horario-day-tab ${porDia[k].length ? "has-classes" : ""} ${state.horarioDiaActivo === k ? "active" : ""} ${k === hoyKey ? "es-hoy" : ""}"
                  type="button" role="tab" data-day="${k}" aria-selected="${state.horarioDiaActivo === k ? "true" : "false"}"
                  aria-label="${escapeHtml(et.principal)} ${escapeHtml(et.fecha)}">
            <span class="hdt-principal">${escapeHtml(et.principal)}</span>
            <span class="hdt-fecha">${escapeHtml(et.fecha)}</span>
          </button>`;
          }
        )
        .join("")}
    </div>
    <div class="horario-day-cards" role="tabpanel"></div>
  `;
  renderListaDia();
  cont.querySelectorAll(".horario-day-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.horarioDiaActivo = btn.dataset.day;
      renderListaDia();
    });
  });
}

async function cargarPanelGruposControl(res) {
  const card = $("control-grupos-card");
  if (!card) return;
  if (!isControlOrAdmin()) {
    card.style.display = "none";
    card.innerHTML = "";
    return;
  }
  card.style.display = "block";
  try {
    const [gData, aData] = await Promise.all([apiFetch("/api/grupos"), apiFetch("/api/aulas")]);
    const grupos = Array.isArray(gData.grupos) ? gData.grupos : [];
    const aulas = Array.isArray(aData.aulas) ? aData.aulas : [];
    const opcionesGrp = grupos
      .map((g) => `<option value="${Number(g.id)}">${escapeHtml(g.clave_grupo)} (${escapeHtml(g.turno)} · ${Number(g.inscritos)}/${Number(g.cupo)} · ${escapeHtml(g.plantel)})</option>`)
      .join("");
    const opcionesAula = aulas
      .map((a) => `<option value="${Number(a.id)}">${escapeHtml(a.clave)} · ${escapeHtml(a.plantel)}</option>`)
      .join("");

    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <h3 style="margin:0;font-size:0.92rem;color:var(--uni-navy);">Grupos, Aulas y Horarios (Control Escolar)</h3>
        <span class="small-muted">${grupos.length} grupos activos · ${aulas.length} aulas</span>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;align-items:center;">
        <select id="sel-asignar-grupo" style="flex:1;min-width:180px;padding:6px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.78rem;">${opcionesGrp}</select>
        <button id="btn-asignar-grupo-al" class="navy-pill-btn" type="button" style="font-size:0.74rem;padding:6px 10px;">Asignar grupo a ${escapeHtml(res.alumno.matricula)}</button>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:6px;align-items:center;font-size:0.74rem;">
        <label style="display:inline-flex;align-items:center;gap:4px;"><input id="chk-autorizar-turno" type="checkbox" /> Autorizar cambio de turno</label>
        <label style="display:inline-flex;align-items:center;gap:4px;"><input id="chk-autorizar-plantel" type="checkbox" /> Autorizar cambio de plantel</label>
        <input id="inp-motivo-cambio-grp" type="text" placeholder="Motivo del cambio (requerido si cambia turno/plantel)" style="flex:1;min-width:190px;padding:4px 7px;border:1px solid #cbd5e1;border-radius:6px;font-size:0.74rem;" />
      </div>
      <details style="margin-top:8px;">
        <summary class="small-muted" style="cursor:pointer;font-weight:600;">+ Crear grupo / agregar bloque horario</summary>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:6px;margin-top:8px;">
          <input id="inp-grp-clave" placeholder="Clave ej. ISC 8B" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;" />
          <input id="inp-grp-cuatri" type="number" min="1" max="12" value="${Number(res.alumno.cuatrimestre_actual || 1)}" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;" />
          <select id="inp-grp-turno" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;"><option value="MATUTINO">MATUTINO</option><option value="VESPERTINO">VESPERTINO</option></select>
          <input id="inp-grp-cupo" type="number" min="1" max="200" value="35" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;" />
          <button id="btn-crear-grupo-ctrl" class="outline-pill-btn" type="button" style="font-size:0.74rem;padding:5px 8px;">Crear grupo</button>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:6px;margin-top:8px;">
          <input id="inp-blq-clave" placeholder="Clave mat." style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;" />
          <input id="inp-blq-mat" placeholder="Materia" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;" />
          <select id="inp-blq-aula" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;">${opcionesAula}</select>
          <select id="inp-blq-dia" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;"><option>Lu</option><option>Ma</option><option>Mi</option><option>Ju</option><option>Vi</option><option>Sa</option></select>
          <input id="inp-blq-ini" value="08:00" placeholder="HH:MM" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;" />
          <input id="inp-blq-fin" value="08:50" placeholder="HH:MM" style="padding:5px;font-size:0.75rem;border:1px solid #cbd5e1;border-radius:6px;" />
          <button id="btn-agregar-bloque-ctrl" class="outline-pill-btn" type="button" style="font-size:0.74rem;padding:5px 8px;">+ Bloque horario</button>
        </div>
      </details>
    `;

    $("btn-asignar-grupo-al")?.addEventListener("click", async () => {
      try {
        const gid = Number($("sel-asignar-grupo").value);
        const autTurno = Boolean($("chk-autorizar-turno")?.checked);
        const autPlantel = Boolean($("chk-autorizar-plantel")?.checked);
        const motivoCambio = ($("inp-motivo-cambio-grp")?.value || "").trim();
        await apiFetch(`/api/grupos/${gid}/asignar-alumno`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            matricula: state.matricula,
            autorizar_cambio_turno: autTurno,
            autorizar_cambio_plantel: autPlantel,
            motivo_cambio: motivoCambio,
          }),
        });
        mostrarToast("Grupo y horario asignados correctamente.", "ok");
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });

    $("btn-crear-grupo-ctrl")?.addEventListener("click", async () => {
      try {
        await apiFetch("/api/grupos", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            clave_grupo: $("inp-grp-clave").value.trim(),
            carrera: res.alumno.carrera,
            cuatrimestre: Number($("inp-grp-cuatri").value),
            turno: $("inp-grp-turno").value,
            plantel: res.alumno.plantel,
            cupo: Number($("inp-grp-cupo").value),
          }),
        });
        mostrarToast("Grupo creado correctamente.", "ok");
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });

    $("btn-agregar-bloque-ctrl")?.addEventListener("click", async () => {
      try {
        const gid = Number($("sel-asignar-grupo").value);
        await apiFetch(`/api/grupos/${gid}/horarios`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            clave_materia: $("inp-blq-clave").value.trim(),
            materia: $("inp-blq-mat").value.trim(),
            docente_usuario: "docente",
            profesor_nombre: "Docente Institucional",
            aula_id: Number($("inp-blq-aula").value),
            dia_semana: $("inp-blq-dia").value,
            hora_inicio: $("inp-blq-ini").value.trim(),
            hora_fin: $("inp-blq-fin").value.trim(),
          }),
        });
        mostrarToast("Bloque horario registrado.", "ok");
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  } catch (err) {
    card.innerHTML = `<div class="small-muted">${escapeHtml(err.message)}</div>`;
  }
}

async function cargarGruposDocente() {
  const card = $("docente-grupos-card");
  if (!card) return;
  if (rolActual() !== "docente") {
    card.style.display = "none";
    card.innerHTML = "";
    return;
  }
  card.style.display = "block";
  try {
    const data = await apiFetch("/api/docente/grupos");
    const grupos = Array.isArray(data.grupos) ? data.grupos : [];
    if (!grupos.length) {
      card.innerHTML = `<h3 style="margin:0 0 4px;font-size:0.9rem;">Mis Grupos Asignados</h3><div class="small-muted">Sin bloques horarios asignados por Control Escolar.</div>`;
      return;
    }
    card.innerHTML = `
      <h3 style="margin:0 0 6px;font-size:0.9rem;color:var(--uni-navy);">Mis Grupos y Horarios Asignados</h3>
      ${grupos
        .map(
          (g) => `
          <div style="margin-bottom:6px;padding:6px 8px;border:1px solid #e2e8f0;border-radius:8px;">
            <strong>${escapeHtml(g.clave_grupo)}</strong> · ${escapeHtml(g.turno)} · ${escapeHtml(g.plantel)} (${g.alumnos.length} alumno(s))
            <div class="small-muted">${g.bloques.map((b) => `${escapeHtml(b.dia_semana)} ${escapeHtml(b.hora_inicio)}-${escapeHtml(b.hora_fin)} ${escapeHtml(b.materia)} (${escapeHtml(b.aula_clave)})`).join(" · ")}</div>
          </div>`
        )
        .join("")}
    `;
  } catch (err) {
    card.innerHTML = `<div class="small-muted">${escapeHtml(err.message)}</div>`;
  }
}

function renderCalificaciones(res) {
  const boletas = Array.isArray(res.boletas) ? res.boletas : [];
  const cuatris = [...new Set(boletas.map((b) => b.cuatrimestre))].sort((a, b) => b - a);
  if (cuatris.length === 0) {
    state.cuatriSeleccionado = null;
  } else if (!cuatris.includes(state.cuatriSeleccionado)) {
    state.cuatriSeleccionado = cuatris[0];
  }

  const sqCont = $("cuatri-squares");
  if (!sqCont) return;
  sqCont.innerHTML = cuatris
    .map(
      (c) =>
        `<button class="cuatri-sq ${c === state.cuatriSeleccionado ? "active" : ""}" data-cuatri="${c}" type="button">${c}</button>`
    )
    .join("");

  sqCont.querySelectorAll(".cuatri-sq").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.cuatriSeleccionado = Number(btn.dataset.cuatri);
      renderCalificaciones(state.resumen);
    });
  });

  const materias = boletas.filter((b) => b.cuatrimestre === state.cuatriSeleccionado);
  const lista = $("lista-materias");
  if (!lista) return;
  if (materias.length === 0) {
    lista.innerHTML = `<div class="soft-card small-muted">Sin materias registradas aún en el kárdex de este alumno.</div>`;
    return;
  }
  lista.innerHTML = materias
    .map(
      (m) => {
        const cerrada = Boolean(m.acta_cerrada);
        const estAl = state.resumen?.alumno?.estado_academico || "ACTIVO";
        const puedeReabrir = isControlOrAdmin() && !["TITULADO", "BAJA_DEFINITIVA"].includes(estAl);
        const docControls =
          isDocenteOrAcademico() && !cerrada
            ? `<div style="display:flex;gap:6px;align-items:center;margin-top:6px;">
                 <input class="inp-calif-mat" data-clave="${escapeHtml(m.clave_materia)}" type="number" step="0.1" min="0" max="10" value="${Number(m.calificacion).toFixed(1)}" style="width:74px;padding:4px 6px;border:1px solid #cbd5e1;border-radius:6px;font-size:0.74rem;" />
                 <button class="outline-pill-btn btn-guardar-calif" data-cuatri="${Number(m.cuatrimestre)}" data-clave="${escapeHtml(m.clave_materia)}" type="button" style="padding:4px 9px;font-size:0.72rem;">Guardar Calif.</button>
                 ${
                   isControlOrAdmin()
                     ? `<button class="navy-pill-btn btn-cerrar-acta-mat" data-cuatri="${Number(m.cuatrimestre)}" data-clave="${escapeHtml(m.clave_materia)}" type="button" style="padding:4px 9px;font-size:0.72rem;">${iconSvg("lock")} Cerrar acta</button>`
                     : ""
                 }
               </div>`
            : cerrada
              ? `<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:4px;">
                   <span class="small-muted" style="color:#b45309;">${iconSvg("lock")} Acta cerrada por ${escapeHtml(m.acta_cerrada_por || "control_escolar")}</span>
                   ${
                     puedeReabrir
                       ? `<button class="outline-pill-btn btn-reabrir-acta-mat" data-cuatri="${Number(m.cuatrimestre)}" data-clave="${escapeHtml(m.clave_materia)}" type="button" style="padding:3px 8px;font-size:0.7rem;">${iconSvg("unlock")} Reabrir acta</button>`
                       : ""
                   }
                 </div>`
              : "";
        return `
      <div class="materia-item">
        <button class="materia-btn" type="button">
          <span class="materia-nombre">${escapeHtml(m.materia)}</span>
          <span class="materia-right">
            <span class="materia-calif">${Number(m.calificacion).toFixed(1)}</span>
            <span class="materia-arrow">${iconSvg("chevron-down")}</span>
          </span>
        </button>
        <div class="materia-detail">
          <div class="parcial-row">
            <span>Créditos: ${Number(m.creditos || 8)}</span>
            <span>Estatus: ${escapeHtml(m.estado)}${cerrada ? " · Acta cerrada" : ""}</span>
          </div>
          <div style="margin-top:4px;">Profesor: ${escapeHtml(m.profesor)} · Clave: ${escapeHtml(m.clave_materia)}</div>
          ${docControls}
        </div>
      </div>
    `;
      }
    )
    .join("");

  lista.querySelectorAll(".materia-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      btn.parentElement.classList.toggle("open");
    });
  });

  lista.querySelectorAll(".btn-guardar-calif").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const clave = btn.dataset.clave;
      const cuatri = Number(btn.dataset.cuatri);
      const inp = lista.querySelector(`.inp-calif-mat[data-clave="${CSS.escape(clave)}"]`);
      try {
        await apiFetch("/api/calificaciones/capturar", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            matricula: state.matricula,
            cuatrimestre: cuatri,
            clave_materia: clave,
            calificacion: Number(inp.value),
          }),
        });
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  lista.querySelectorAll(".btn-cerrar-acta-mat").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/actas/cerrar", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            matricula: state.matricula,
            cuatrimestre: Number(btn.dataset.cuatri),
            clave_materia: btn.dataset.clave,
          }),
        });
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  lista.querySelectorAll(".btn-reabrir-acta-mat").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cuatri = Number(btn.dataset.cuatri);
      const clave = btn.dataset.clave;
      abrirModal(
        `Reabrir acta · ${clave} (${cuatri}°)`,
        `<form id="form-reabrir-acta-modal" style="display:flex;flex-direction:column;gap:8px;">
           <p class="small-muted">Indica el motivo institucional para reabrir el acta de <strong>${escapeHtml(clave)}</strong>:</p>
           <input id="inp-reabrir-motivo" type="text" minlength="5" maxlength="300" placeholder="Ej. Corrección de calificación ordinaria autorizada" required style="padding:7px;border:1px solid #cbd5e1;border-radius:8px;" />
           <button class="navy-pill-btn" type="submit">${iconSvg("unlock")} Confirmar reapertura</button>
         </form>`
      );
      $("form-reabrir-acta-modal")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiFetch("/api/actas/reabrir", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              matricula: state.matricula,
              cuatrimestre: cuatri,
              clave_materia: clave,
              motivo: $("inp-reabrir-motivo").value.trim(),
            }),
          });
          cerrarModal();
          mostrarToast("Acta reabierta correctamente.", "ok");
          await cargarResumen();
        } catch (err) {
          manejarError(err);
        }
      });
    });
  });
}

function abrirModal(titulo, htmlBody) {
  $("modal-title").textContent = titulo;
  $("modal-body").innerHTML = htmlBody;
  const overlay = $("uni-modal-overlay");
  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");
}

function cerrarModal() {
  const overlay = $("uni-modal-overlay");
  overlay.classList.remove("open");
  overlay.setAttribute("aria-hidden", "true");
}

function esperar(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function renderFinanzas(res) {
  const rp = res.resumen_pagos || { conciliados: 0, total_cuatrimestres: 0, adeudo_total: 0, pendientes: 0 };
  const pagos = Array.isArray(res.pagos) ? res.pagos : [];
  const hero = $("finanzas-resumen-card");
  const lista = $("lista-pagos");
  if (!hero || !lista) return;
  const tituloFin = $("finanzas-view-title");
  if (tituloFin) {
    tituloFin.textContent = isStaff()
      ? `Finanzas de ${String(res.alumno.nombre || "")} (${res.alumno.matricula})`
      : "Mis finanzas";
  }
  const enBaja = String(res.alumno.estado_academico || "").startsWith("BAJA_");
  const adeudoNeto = adeudoNetoResumen(rp);
  const adeudoBruto = Number(rp.adeudo_total || 0);
  const traeNetoApi = rp.adeudo_total_neto !== undefined && rp.adeudo_total_neto !== null;
  const ownerHeader = `<div class="finanzas-owner-line">Expediente Financiero: <strong>${escapeHtml(res.alumno.nombre)}</strong> (${escapeHtml(res.alumno.matricula)}) · ${rp.conciliados}/${rp.total_cuatrimestres} pagados · Estado: <strong>${escapeHtml(etiquetaEstado(res.alumno.estado_academico || "ACTIVO"))}</strong></div>`;
  const badgeNeto = traeNetoApi ? `<span class="badge-net">Neto</span>` : `<span class="badge-net" style="background:#fef3c7;color:#92400e;">Requiere AGY</span>`;

  if (adeudoNeto === 0) {
    hero.innerHTML = `
      ${ownerHeader}
      <div class="pill-ok" style="display:inline-block;margin-bottom:6px;">AL CORRIENTE</div>
      <div style="font-weight:700;font-size:1rem;color:var(--uni-navy);">NO TIENES ADEUDOS</div>
      <div class="small-muted" style="margin-top:4px;">${rp.conciliados} de ${rp.total_cuatrimestres} cuatrimestres validados <span class="demo-tag">Modo demostración</span></div>
    `;
  } else {
    const pendiente = pagos.find((p) => p.estado !== "PAGADO_CONCILIADO" && p.estado !== "CUBIERTO_POR_BECA");
    const etiquetaPend = Number(rp.pendientes) === 1 ? "1 PAGO PENDIENTE" : `${rp.pendientes} PAGOS PENDIENTES`;
    const desglose = pendiente ? desgloseNetoTexto(pendiente) : "";
    hero.innerHTML = `
      ${ownerHeader}
      <div class="pill-pending" style="display:inline-block;margin-bottom:6px;">${etiquetaPend}</div>
      <div style="font-weight:700;font-size:1.1rem;color:var(--uni-navy);">$${adeudoNeto.toLocaleString("es-MX")} MXN (neto) ${badgeNeto}</div>
      ${!traeNetoApi && adeudoBruto !== adeudoNeto ? `<div class="aviso-net-api">Requiere AGY: la API aún no envía <code>adeudo_total_neto</code>; se muestra el adeudo base.</div>` : ""}
      <div class="small-muted" style="margin:4px 0 2px;">${pendiente ? escapeHtml(pendiente.concepto) : ""}</div>
      ${desglose ? `<div class="small-muted" style="font-size:0.72rem;margin-bottom:8px;">${escapeHtml(desglose)}</div>` : ""}
      ${
        pendiente && enBaja
          ? `<div class="small-muted" style="color:#b91c1c;">Pagos bloqueados mientras el alumno está en ${escapeHtml(res.alumno.estado_academico)}.</div>`
          : pendiente
            ? `<button id="btn-pagar-rapido" class="navy-pill-btn" type="button">${iconSvg("zap")} Abrir Pasarela de Pago SPEI (${Number(pendiente.cuatrimestre)}° Cuatri) · $${montoNetoPago(pendiente).toLocaleString("es-MX")}</button>`
            : ""
      }
    `;
    const btnRapido = $("btn-pagar-rapido");
    if (btnRapido && pendiente) {
      btnRapido.addEventListener("click", () => abrirModalPago(pendiente));
    }
  }

  lista.innerHTML = [...pagos]
    .reverse()
    .map((p) => {
      const pagado = p.estado === "PAGADO_CONCILIADO" || p.estado === "CUBIERTO_POR_BECA";
      const neto = montoNetoPago(p);
      const base = pagosMontoBase(p);
      const becaMxn = Number(p.beca_descuento_mxn || 0);
      const recMxn = Number(p.recargo_mxn || 0);
      const traeNeto = p.monto_neto !== undefined && p.monto_neto !== null;
      const becaPctAplicada = Number(p.beca_pct_aplicada || 0);
      const detalleDesglose = [
        becaMxn > 0
          ? becaPctAplicada > 0
            ? `Beca (${becaPctAplicada}%): -$${becaMxn.toLocaleString("es-MX")}`
            : `Beca aplicada: -$${becaMxn.toLocaleString("es-MX")}`
          : "",
        recMxn > 0 ? `Recargo (${Number(p.recargo_pct || 0)}%): +$${recMxn.toLocaleString("es-MX")}` : (p.recargo_condonado ? "Recargo condonado" : ""),
        p.fecha_vencimiento ? `Vence: ${p.fecha_vencimiento}` : "",
      ].filter(Boolean).join(" · ");
      const finBtns =
        !pagado && isFinanzasOrAdmin()
          ? `<div style="display:flex;gap:4px;margin-top:4px;flex-wrap:wrap;">
               <button class="outline-pill-btn btn-cfg-recargo" data-cuatri="${Number(p.cuatrimestre)}" data-venc="${escapeHtml(p.fecha_vencimiento || "2026-01-15")}" data-pct="${Number(p.recargo_pct || 10)}" style="padding:3px 7px;font-size:0.68rem;" type="button">Recargo %</button>
               ${recMxn > 0 ? `<button class="outline-pill-btn btn-condonar-recargo" data-cuatri="${Number(p.cuatrimestre)}" style="padding:3px 7px;font-size:0.68rem;" type="button">Condonar</button>` : ""}
             </div>`
          : "";
      const refPago = p.clave_rastreo_cep || p.folio_caja || (p.estado === "CUBIERTO_POR_BECA" ? "Exento 100% por beca" : "");
      const labelPago = p.estado === "CUBIERTO_POR_BECA" ? `${iconSvg("check")} Beca 100%` : (p.folio_caja && !p.clave_rastreo_cep ? `${iconSvg("check")} Ventanilla` : `${iconSvg("check")} Pagado`);
      return `
      <div class="pago-card">
        <div>
          <strong>${escapeHtml(p.concepto)}</strong>
          <div class="pago-meta">$${neto.toLocaleString("es-MX")} MXN (neto)${neto !== base ? ` · base $${base.toLocaleString("es-MX")}` : ""} · ${pagado ? `Validado (${escapeHtml(refPago)})` : `CLABE: ${escapeHtml(p.clabe_dinamica_spei)}`}</div>
          ${!traeNeto ? `<div class="aviso-net-api">Requiere AGY: falta <code>monto_neto</code> en este cargo; se usa el monto base.</div>` : ""}
          ${detalleDesglose ? `<div class="small-muted" style="font-size:0.7rem;">${escapeHtml(detalleDesglose)}</div>` : ""}
          ${finBtns}
        </div>
        ${
          pagado
            ? `<div style="display:flex;gap:6px;align-items:center;">
                 <span class="pill-ok">${labelPago}</span>
                 <button class="outline-pill-btn btn-dl-pago" data-cuatri="${Number(p.cuatrimestre)}" style="padding:4px 9px;font-size:0.72rem;" type="button">${iconSvg("download")} PDF</button>
               </div>`
            : `<button class="navy-pill-btn btn-pagar-item" data-cuatri="${Number(p.cuatrimestre)}" type="button" ${enBaja ? "disabled" : ""}>${enBaja ? "En baja" : "Pagar"}</button>`
        }
      </div>
    `;
    })
    .join("");

  lista.querySelectorAll(".btn-pagar-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cuatri = Number(btn.dataset.cuatri);
      const pago = res.pagos.find((x) => x.cuatrimestre === cuatri);
      if (pago) abrirModalPago(pago);
    });
  });

  lista.querySelectorAll(".btn-dl-pago").forEach((btn) => {
    btn.addEventListener("click", () => {
      descargarArchivo(
        `/api/comprobantes/pago/${encodeURIComponent(state.matricula)}/${Number(btn.dataset.cuatri)}`,
        `recibo_pago_${state.matricula}_C${Number(btn.dataset.cuatri)}.pdf`
      );
    });
  });

  lista.querySelectorAll(".btn-cfg-recargo").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cuatri = Number(btn.dataset.cuatri);
      const pct = prompt(`Porcentaje de recargo para ${cuatri}° cuatri (0-50):`, btn.dataset.pct || "10");
      if (pct === null) return;
      const venc = prompt("Fecha de vencimiento (YYYY-MM-DD):", "2020-01-15");
      if (venc === null) return;
      try {
        await apiFetch("/api/pagos/recargos/configurar", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            matricula: state.matricula,
            cuatrimestre: cuatri,
            fecha_vencimiento: venc,
            recargo_pct: Number(pct),
          }),
        });
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  lista.querySelectorAll(".btn-condonar-recargo").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cuatri = Number(btn.dataset.cuatri);
      try {
        await apiFetch("/api/pagos/recargos/condonar", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            matricula: state.matricula,
            cuatrimestre: cuatri,
            motivo: "Condonación autorizada en ventanilla",
          }),
        });
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  renderBecas(res);
}

function renderBecas(res) {
  const cont = $("card-becas");
  if (!cont) return;
  const becas = Array.isArray(res.becas) ? res.becas : [];
  const listaHtml = becas.length
    ? becas
        .map((b) => {
          const periodoBeca = b.periodo_cuatrimestre || b.aplicada_cuatrimestre;
          const esPendiente = b.estado === "SOLICITADA" || b.estado === "PENDIENTE";
          const aprobada = b.estado === "APROBADA" || b.estado === "CONCLUIDA";
          const pctSol = Number(b.porcentaje_solicitado || 0);
          const pctAprob = Number(b.porcentaje_aprobado || 0);
          const resumen = aprobada
            ? `Aprobada · ${pctAprob}%${periodoBeca ? ` · aplicada al ${periodoBeca}° cuatrimestre` : ""}`
            : esPendiente
              ? `Solicitada: ${pctSol}% · en espera de dictamen`
              : etiquetaEstado(b.estado);
          return `
          <div class="constancia-row" style="justify-content:space-between;align-items:center;border-top:1px solid #e2e8f0;padding-top:6px;margin-top:6px;">
            <div>
              <strong>${escapeHtml(etiquetaTipoBeca(b.tipo_beca))}</strong> · <span class="small-muted">${escapeHtml(resumen)}</span>
              <div class="small-muted">${escapeHtml(b.motivo || "")} ${periodoBeca && !aprobada ? `· Aplicada al ${periodoBeca}° cuatri` : ""}</div>
            </div>
            <div style="display:flex;gap:4px;align-items:center;">
              <span class="${aprobada ? "pill-ok" : "pill-pending"}">${escapeHtml(aprobada ? `Aprobada · ${pctAprob}%` : etiquetaEstado(b.estado))}</span>
              ${
                esPendiente && isFinanzasOrAdmin()
                  ? `<button class="navy-pill-btn btn-beca-ok" data-id="${Number(b.id)}" data-pct="${pctSol}" data-tipo="${escapeHtml(etiquetaTipoBeca(b.tipo_beca))}" data-alumno="${escapeHtml(res.alumno?.nombre || state.matricula)}" style="padding:6px 10px;font-size:0.8rem;" type="button">Aprobar</button>
                     <button class="outline-pill-btn btn-beca-no" data-id="${Number(b.id)}" data-tipo="${escapeHtml(etiquetaTipoBeca(b.tipo_beca))}" data-alumno="${escapeHtml(res.alumno?.nombre || state.matricula)}" style="padding:6px 10px;font-size:0.8rem;" type="button">Rechazar</button>`
                  : ""
              }
            </div>
          </div>
        `;
        })
        .join("")
    : `<div class="small-muted">Sin solicitudes de beca registradas.</div>`;

  const becaActiva = becas.find((b) => ["SOLICITADA", "PENDIENTE", "APROBADA"].includes(String(b.estado)));
  const becaPendiente = becaActiva && ["SOLICITADA", "PENDIENTE"].includes(String(becaActiva.estado))
    ? becaActiva
    : becas.find((b) => ["SOLICITADA", "PENDIENTE"].includes(String(b.estado)));
  const becaAprobada = becaActiva && ["APROBADA", "CONCLUIDA"].includes(String(becaActiva.estado))
    ? becaActiva
    : becas.find((b) => ["APROBADA", "CONCLUIDA"].includes(String(b.estado)));
  const formBeca = !esAlumno()
    ? `<div class="small-muted" style="margin-bottom:8px;">Vista de personal: aquí solo se dictaminan solicitudes; la solicitud la captura el alumno.</div>`
    : becaPendiente
      ? `<div class="info-note-card" style="background:#fef3c7;border-color:#fcd34d;color:#92400e;margin-bottom:8px;">
         Tu solicitud de beca está <strong>en espera de dictamen</strong> (${Number(becaPendiente.porcentaje_solicitado)}%). Te avisaremos aquí y en la campana cuando Finanzas responda.
       </div>`
      : becaAprobada
        ? `<div class="info-note-card" style="background:#f0fdf4;border-color:#86efac;color:#166534;margin-bottom:8px;">
         <strong>Beca aprobada: ${Number(becaAprobada.porcentaje_aprobado)}%</strong>${becaAprobada.periodo_cuatrimestre || becaAprobada.aplicada_cuatrimestre ? ` · aplicada al ${becaAprobada.periodo_cuatrimestre || becaAprobada.aplicada_cuatrimestre}° cuatrimestre` : ""}. El descuento ya se refleja en tus pagos.
       </div>`
        : `<form id="form-solicitar-beca" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">
      <select id="beca-tipo" style="padding:8px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.9rem;">
        <option value="EXCELENCIA_ACADEMICA">Excelencia Académica</option>
        <option value="SOCIOECONOMICA">Apoyo Socioeconómico</option>
        <option value="DEPORTIVA_CULTURAL">Deportiva / Cultural</option>
        <option value="CONVENIO_EMPRESARIAL">Convenio Empresarial</option>
      </select>
      <input id="beca-pct" type="number" min="5" max="100" value="20" style="width:76px;padding:8px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.9rem;" />
      <input id="beca-motivo" type="text" placeholder="Motivo breve" value="Promedio destacado" style="flex:1;min-width:140px;padding:8px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.9rem;" />
      <button class="navy-pill-btn" style="padding:8px 12px;font-size:0.9rem;" type="submit">Solicitar Beca</button>
    </form>`;

  cont.innerHTML = `
    ${formBeca}
    ${listaHtml}
  `;

  $("form-solicitar-beca")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = e.target.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;
    try {
      await apiFetch("/api/becas/solicitar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: state.matricula,
          tipo_beca: $("beca-tipo").value,
          porcentaje_solicitado: Number($("beca-pct").value),
          motivo: $("beca-motivo").value.trim(),
        }),
      });
      mostrarToast("Solicitud de beca enviada a dictamen.", "ok");
      mostrarBannerAccion("Solicitud de beca enviada a Finanzas.", "ok", { detalle: "Te avisaremos en la campana cuando haya dictamen; no necesitas recargar." });
      await cargarResumen();
    } catch (err) {
      manejarError(err, "No se pudo solicitar la beca");
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  cont.querySelectorAll(".btn-beca-ok").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const pct = Number(btn.dataset.pct);
      const alumno = btn.dataset.alumno || state.matricula;
      const c = await confirmarAccionDialogo(
        "Aprobar beca",
        `¿Seguro que deseas aprobar la beca de ${pct}% a ${alumno}? El descuento se aplicará a su siguiente pago.`,
        `Sí, aprobar ${pct}%`
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/becas/${Number(btn.dataset.id)}/dictaminar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            decision: "APROBADA",
            porcentaje_aprobado: pct,
            observaciones: "Dictamen aprobado en portal",
          }),
        });
        mostrarBannerAccion(`Beca aprobada al ${pct}% para ${alumno}.`, "ok", { detalle: "El descuento ya se refleja en su estado de cuenta y el alumno recibió el aviso." });
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err, "No se pudo aprobar la beca");
      }
    });
  });

  cont.querySelectorAll(".btn-beca-no").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Rechazar solicitud de beca",
        "Escribe el motivo del rechazo para que el alumno conozca la resolución.",
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/becas/${Number(btn.dataset.id)}/dictaminar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            decision: "RECHAZADA",
            porcentaje_aprobado: 0,
            observaciones: c.motivo,
          }),
        });
        mostrarToast("Beca rechazada.", "ok");
        mostrarBannerAccion("Beca rechazada.", "warn", { detalle: `Motivo registrado: ${c.motivo}. El alumno ya puede ver la explicación en sus avisos.` });
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err);
      }
    });
  });
}

function abrirModalPago(pago) {
  const montoNeto = montoNetoPago(pago);
  const desglose = desgloseNetoTexto(pago);
  const cepDemo = `CEP-DEMO-${new Date().toISOString().slice(0, 10).replace(/-/g, "")}-${Math.random().toString(16).slice(2, 8).toUpperCase()}`;
  abrirModal(
    `Pasarela SPEI · ${Number(pago.cuatrimestre)}° Cuatrimestre`,
    `
      <div class="info-note-card" style="background:var(--tint-teal);border-color:var(--tint-teal-border);color:var(--uni-navy-strong);">
        <span class="demo-tag">Modo demostración</span> Confirmación bancaria en entorno de pruebas. El sistema exige el monto neto exacto y una clave de rastreo del banco única.
      </div>
      <div class="sim-field">
        <label>Concepto y CLABE SPEI (18 dígitos verificados)</label>
        <div class="soft-card" style="margin:0;padding:10px;">
          <strong>${escapeHtml(pago.concepto)}</strong>
          <div style="font-size:0.82rem;margin-top:4px;">CLABE: <code>${escapeHtml(pago.clabe_dinamica_spei)}</code></div>
          <div class="small-muted" style="margin-top:4px;">${escapeHtml(desglose)}</div>
        </div>
      </div>

      <div class="sim-field">
        <label for="sim-pago-monto">Monto neto exacto a pagar (MXN)</label>
        <input id="sim-pago-monto" type="number" step="0.01" value="${montoNeto}" required />
      </div>

      <div class="sim-field">
        <label for="sim-pago-cep">Clave de rastreo del banco (única)</label>
        <input id="sim-pago-cep" type="text" minlength="8" maxlength="64" value="${cepDemo}" required />
      </div>

      <div id="sim-pago-pasos" class="sim-steps" style="display:none;">
        <div id="sp-1" class="sim-step">1. Verificando monto exacto y CLABE...</div>
        <div id="sp-2" class="sim-step">2. Validando que la clave de rastreo del banco sea única...</div>
      </div>
      <div id="sim-pago-recibo"></div>

      <button id="btn-confirmar-pago" class="navy-pill-btn full-width" type="button">Confirmar Pago $${montoNeto.toLocaleString("es-MX")} MXN</button>
    `
  );

  $("btn-confirmar-pago").addEventListener("click", async () => {
    const btn = $("btn-confirmar-pago");
    if (btn.dataset.done === "1") {
      cerrarModal();
      return;
    }
    const montoVal = Number($("sim-pago-monto").value);
    const cepVal = $("sim-pago-cep").value.trim();

    btn.disabled = true;
    btn.textContent = "Validando pago...";
    $("sim-pago-pasos").style.display = "flex";

    try {
      $("sp-1").className = "sim-step running";
      await esperar(250);
      const data = await apiFetch("/api/pagos/spei", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: state.matricula,
          cuatrimestre: pago.cuatrimestre,
          monto: montoVal,
          clave_rastreo_cep: cepVal,
        }),
      });
      $("sp-1").className = "sim-step done";
      $("sp-1").innerHTML = `${iconSvg("check")} 1. Monto y CLABE validados`;
      $("sp-2").className = "sim-step done";
      $("sp-2").innerHTML = `${iconSvg("check")} 2. Pago SPEI registrado (Modo demostración)`;

      const basePagada = Number(data.monto_base ?? data.monto_base_mxn ?? pagosMontoBase(pago));
      const becaPagada = Number(data.beca_descuento_mxn ?? data.beca_mxn ?? 0);
      const recargoPagado = Number(data.recargo_mxn ?? 0);
      $("sim-pago-recibo").innerHTML = `
        <div class="sim-receipt">
          <h4>Comprobante Registrado · Entorno Demo</h4>
          <div><strong>Monto:</strong> $${Number(data.monto_pagado_mxn).toLocaleString("es-MX")} MXN</div>
          <div class="small-muted">Base: $${basePagada.toLocaleString("es-MX")} · Beca: -$${becaPagada.toLocaleString("es-MX")} · Recargo: +$${recargoPagado.toLocaleString("es-MX")}</div>
          <div><strong>Clave de rastreo del banco:</strong> <code>${escapeHtml(data.clave_rastreo_cep)}</code></div>
          <div class="btn-row">
            <button id="btn-dl-recibo-modal" class="navy-pill-btn full-width" type="button">${iconSvg("download")} Descargar Comprobante PDF</button>
          </div>
        </div>
      `;
      $("btn-dl-recibo-modal").addEventListener("click", () => {
        descargarArchivo(
          `/api/comprobantes/pago/${encodeURIComponent(state.matricula)}/${Number(pago.cuatrimestre)}`,
          `recibo_pago_${state.matricula}_C${Number(pago.cuatrimestre)}.pdf`
        );
      });
      btn.dataset.done = "1";
      btn.textContent = "Listo · Cerrar";
      btn.disabled = false;
      mostrarToast("Pago registrado (conciliación demo).", "ok");
      mostrarBannerAccion("Pago registrado correctamente.", "ok", { detalle: `Monto: $${Number(data.monto_pagado_mxn).toLocaleString("es-MX")} MXN. Descarga tu comprobante desde este recibo.` });
      await cargarResumen();
    } catch (err) {
      $("sim-pago-recibo").innerHTML = `<div class="resultado-persistente is-error"><h4>No se registró el pago</h4><div class="resultado-detalle">${escapeHtml(explicarError(err))}</div></div>`;
      btn.disabled = false;
      btn.textContent = `Reintentar Pago $${Number(pago.monto).toLocaleString("es-MX")} MXN`;
    }
  });
}

function renderConstanciasYTramites(res) {
  const contConst = $("lista-constancias");
  const contCap = $("lista-capturas");
  const contSS = $("card-servicio-social");
  const contTit = $("card-titulacion");
  if (!contConst || !contSS || !contTit) return;

  const constancias = Array.isArray(res.constancias) ? res.constancias : [];
  contConst.innerHTML = constancias.length
    ? constancias
        .map((c) => {
          const listo = c.estado === "LISTA_PARA_DESCARGA" || (c.estado === "Emitida Digital" && Boolean(c.firmado_por));
          const sinFirmaLegacy = c.estado === "Emitida Digital" && !c.firmado_por;
          const rechazada = c.estado === "RECHAZADA";
          const enRevCtrl = isControlOrAdmin() && ["SOLICITADA", "EN_REVISION"].includes(c.estado);
          return `
        <div class="constancia-card">
          <div class="small-muted">${escapeHtml(c.fecha)} · Folio: <code>${escapeHtml(c.folio || `ID-${c.id}`)}</code></div>
          <strong>${escapeHtml(c.titulo)}</strong>
          <div class="constancia-row" style="justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:4px;">
            <span>Costo: $${Number(c.costo).toFixed(2)} · <strong style="color:${listo ? "#146c43" : rechazada || sinFirmaLegacy ? "#b42318" : "#06525c"};">${escapeHtml(sinFirmaLegacy ? "Emitida sin firma de Rectoría" : etiquetaEstado(c.estado))}</strong></span>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${
                listo
                  ? `<button class="navy-pill-btn btn-dl-const" data-id="${Number(c.id)}" style="padding:6px 12px;font-size:0.82rem;min-height:40px;" type="button">${iconSvg("download")} Descargar PDF</button>
                     ${c.folio ? `<button class="outline-pill-btn btn-verificar-folio-publico" data-folio="${escapeHtml(c.folio)}" style="padding:6px 12px;font-size:0.82rem;min-height:40px;" type="button">${iconSvg("qr-code")} Verificar QR</button>` : ""}`
                  : `<span class="small-muted">${rechazada ? `Motivo: ${escapeHtml(c.motivo_rechazo || "Ver detalle")}` : sinFirmaLegacy ? "No válida para trámites externos. Solicita una constancia certificada." : "En trámite (requiere firma de Rectoría)"}</span>`
              }
              ${
                enRevCtrl
                  ? `<button class="navy-pill-btn btn-const-aprob" data-id="${Number(c.id)}" style="padding:6px 10px;font-size:0.8rem;" type="button">${iconSvg("check")} Enviar a Rectoría</button>
                     <button class="btn-danger-outline btn-const-rech" data-id="${Number(c.id)}" style="padding:6px 10px;font-size:0.8rem;border-radius:8px;" type="button">${iconSvg("x")} Rechazar</button>`
                  : ""
              }
            </div>
          </div>
        </div>
      `;
        })
        .join("")
    : `<div class="soft-card small-muted">Sin solicitudes previas en este expediente.</div>`;

  contConst.querySelectorAll(".btn-dl-const").forEach((btn) => {
    btn.addEventListener("click", () => {
      descargarArchivo(
        `/api/comprobantes/constancia/${encodeURIComponent(state.matricula)}?constancia_id=${Number(btn.dataset.id)}`,
        `constancia_${state.matricula}_${Number(btn.dataset.id)}.pdf`
      );
    });
  });

  contConst.querySelectorAll(".btn-const-aprob").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Aprobar constancia para firma",
        "La solicitud se enviará a la Bandeja de Firma de Rectoría. ¿Deseas continuar?",
        "Enviar a Rectoría"
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/constancias/${Number(btn.dataset.id)}/revisar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "APROBAR_PARA_FIRMA" }),
        });
        mostrarToast("Constancia enviada a firma de Rectoría.", "ok");
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  contConst.querySelectorAll(".btn-const-rech").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Rechazar solicitud de constancia",
        "Indica claramente al alumno el motivo del rechazo.",
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/constancias/${Number(btn.dataset.id)}/revisar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "RECHAZAR", motivo: c.motivo }),
        });
        mostrarToast("Solicitud rechazada.", "ok");
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  if (contCap) {
    const caps = Array.isArray(res.capturas) ? res.capturas : [];
    contCap.innerHTML = caps.length
      ? caps
          .slice(0, 5)
          .map(
            (cap) => `<div class="small-muted" style="padding:4px 0;border-top:1px solid #e2e8f0;">
              ${iconSvg("paperclip")} <strong>#${cap.id} · ${escapeHtml(cap.tipo_documento)}</strong> — ${escapeHtml(cap.nombre_archivo)}
              ${cap.notas ? `<br><em>${escapeHtml(cap.notas)}</em>` : ""}
            </div>`
          )
          .join("")
      : `<div class="small-muted">Sin evidencias subidas aún.</div>`;
  }

  const ss = res.servicio_social;
  if (ss) {
    const reqHoras = Number(ss.horas_requeridas) || 480;
    const acumHoras = Number(ss.horas_acumuladas) || 0;
    const pendHoras = Number(ss.horas_pendientes_validacion) || 0;
    const restantesHoras = Math.max(0, reqHoras - acumHoras - pendHoras);
    const pct = Math.min(100, Math.round((acumHoras / reqHoras) * 100));
    const ssLiberado = ss.estado === "LIBERADO_DIGITAL";
    const puedeValidarSS = isControlOrAdmin();
    const reps = Array.isArray(res.servicio_social_reportes) ? res.servicio_social_reportes : [];

    contSS.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <strong>${escapeHtml(ss.dependencia_empresa)}</strong>
        <span class="${ssLiberado ? "pill-ok" : "pill-pending"}">${ssLiberado ? "Liberado" : "En proceso"}</span>
      </div>
      <div class="ss-metrics-grid">
        <div class="ss-metric-box"><strong>${acumHoras} h</strong><span>Validadas (de ${reqHoras})</span></div>
        <div class="ss-metric-box"><strong>${pendHoras} h</strong><span>Por validar</span></div>
        <div class="ss-metric-box"><strong>${restantesHoras} h</strong><span>Faltan para meta</span></div>
      </div>
      <div class="small-muted" style="margin-bottom:4px;">Avance acumulado validado: <strong>${pct}%</strong> · Tope semanal de reporte: <strong>40 h cada 7 días</strong> con evidencia adjunta obligatoria.</div>
      <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
      ${ss.folio_liberacion ? `<div class="small-muted">Folio oficial: <strong>${escapeHtml(ss.folio_liberacion)}</strong></div>` : ""}
      ${
        reps.length
          ? `<div style="margin-top:8px;border-top:1px solid #e2e8f0;padding-top:6px;">
               <div class="small-muted" style="font-weight:700;margin-bottom:4px;">Reportes recientes de horas:</div>
               ${reps
                 .slice(0, 4)
                 .map(
                   (r) => `<div class="small-muted" style="display:flex;justify-content:space-between;gap:6px;padding:3px 0;">
                     <span>${Number(r.horas_reportadas)} h · ${escapeHtml((r.actividad || "").slice(0, 48))}</span>
                     <span class="${r.estado === "VALIDADO" ? "pill-ok" : "pill-pending"}">${escapeHtml(etiquetaEstado(r.estado))}</span>
                   </div>`
                 )
                 .join("")}
             </div>`
          : ""
      }
      <div class="btn-row">
        ${
          !ssLiberado && esAlumno()
            ? `<button id="btn-ss-reportar" class="navy-pill-btn" type="button">${iconSvg("plus")} Reportar horas (con evidencia)</button>`
            : ""
        }
        ${
          puedeValidarSS && !ssLiberado
            ? `<button id="btn-ss-registrar" class="navy-pill-btn" type="button">${iconSvg("plus")} Registrar horas (Personal)</button>
               <button id="btn-ss-validar" class="outline-pill-btn" type="button" ${pendHoras <= 0 ? "disabled" : ""}>${pendHoras > 0 ? `${iconSvg("check")} Validar horas (${pendHoras} h pend.)` : `${iconSvg("check")} Sin horas pendientes`}</button>
               <button id="btn-ss-liberar" class="navy-pill-btn" type="button" ${acumHoras < reqHoras ? "disabled" : ""} title="${acumHoras < reqHoras ? `Faltan ${Math.max(0, reqHoras - acumHoras)} h validadas para liberar` : "Liberar Servicio Social"}">Liberar (480 h)</button>`
            : ""
        }
        <button id="btn-ss-pdf" class="outline-pill-btn" type="button">${iconSvg("download")} Carta / Avance PDF</button>
      </div>
    `;
    $("btn-ss-reportar")?.addEventListener("click", () => abrirModalServicioSocial("reportar_horas"));
    $("btn-ss-registrar")?.addEventListener("click", () => abrirModalServicioSocial("registrar_personal"));
    $("btn-ss-validar")?.addEventListener("click", () => abrirModalServicioSocial("acreditar_horas"));
    $("btn-ss-liberar")?.addEventListener("click", async () => {      const c = await confirmarAccionDialogo(
        "Liberar Servicio Social",
        `¿Confirmas la liberación digital del Servicio Social de ${state.matricula}? Esta acción genera el folio definitivo.`,
        "Sí, liberar Servicio Social"
      );
      if (!c.ok) return;
      try {
        await apiFetch("/api/servicio-social/actualizar", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ matricula: state.matricula, accion: "liberar" }),
        });
        mostrarToast("Servicio Social liberado.", "ok");
        mostrarBannerAccion("Servicio Social liberado oficialmente.", "ok");
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err, "No se pudo liberar el Servicio Social");
      }
    });
    $("btn-ss-pdf")?.addEventListener("click", () => {
      descargarArchivo(
        `/api/comprobantes/servicio-social/${encodeURIComponent(state.matricula)}`,
        `servicio_social_${state.matricula}.pdf`
      );
    });
  } else {
    contSS.innerHTML = `<div class="small-muted">Sin registro de Servicio Social en este expediente.</div>`;
  }

  const t = res.titulacion;
  if (t) {
    const aprobada = t.estado === "TITULACION_APROBADA_SIN_COBRO_EXTRA";
    const row = (ok, txt) => `
      <div class="check-row">
        <span>${txt}</span>
        <span class="${ok ? "pill-ok" : "pill-pending"}">${ok ? `${iconSvg("check")} Listo` : "Pendiente"}</span>
      </div>
    `;
    contTit.innerHTML = `
      <div class="small-muted" style="margin-bottom:8px;">Requiere egreso real (plan completo), créditos aprobados de kárdex, pagos conciliados y servicio social liberado.</div>
      <div class="check-list">
        ${row(t.requisitos_egreso_ok, "1. Plan de estudios concluido (egresado)")}
        ${row(t.requisitos_creditos_ok, `2. Créditos aprobados reales (${res.alumno.creditos_aprobados}/${res.alumno.creditos_totales})`)}
        ${row(t.requisitos_pagos_conciliados_ok, "3. Cuatrimestres pagados y conciliados")}
        ${row(t.requisitos_servicio_ok, "4. Servicio Social validado y liberado (480 h)")}
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:0.84rem;margin-bottom:10px;">
        <span>Costo adicional de titulación:</span>
        <strong style="color:#15803d;">$0.00 MXN (Sin cobro extra)</strong>
      </div>
      ${
        aprobada
          ? `<div class="pill-ok" style="display:block;text-align:center;padding:9px;margin-bottom:8px;">${iconSvg("check-circle")} Titulación Aprobada · Folio: ${escapeHtml(t.folio_acta_digital)}</div>
             <div class="btn-row">
               <button id="btn-dl-acta-tit" class="navy-pill-btn" style="flex:1;" type="button">${iconSvg("download")} Descargar Acta de Titulación (PDF)</button>
               ${t.folio_acta_digital ? `<button class="outline-pill-btn btn-verificar-folio-publico" data-folio="${escapeHtml(t.folio_acta_digital)}" type="button">${iconSvg("qr-code")} Verificar QR</button>` : ""}
             </div>`
          : isControlOrAdmin()
            ? `<button id="btn-aprobar-titulacion" class="navy-pill-btn full-width" type="button">Aprobar Titulación ($0)</button>`
            : `<div class="info-note-card" style="background:var(--tint-teal);border-color:var(--tint-teal-border);color:var(--uni-navy-strong);">
                 La validación y aprobación de titulación corresponde a <strong>Control Escolar</strong>.
                 Este portal solo muestra el semáforo de requisitos; no ejecuta el trámite.
               </div>`
      }
    `;
    $("btn-aprobar-titulacion")?.addEventListener("click", () => abrirModalTitulacion());
    $("btn-dl-acta-tit")?.addEventListener("click", () => {
      descargarArchivo(
        `/api/comprobantes/titulacion/${encodeURIComponent(state.matricula)}`,
        `acta_titulacion_${state.matricula}.pdf`
      );
    });
  } else {
    contTit.innerHTML = `<div class="small-muted">Sin trámite de titulación registrado en este expediente.</div>`;
  }

  renderExpedienteDocs(res);
  renderCredencial(res);
  renderExtraordinarios(res);
  renderBajasReinscripcion(res);
}

function renderExpedienteDocs(res) {
  const cont = $("card-expediente-docs");
  if (!cont) return;
  const docs = Array.isArray(res.expediente_documentos) ? res.expediente_documentos : [];
  const faltantes = Number(res.documentos_faltantes_count || 0);
  cont.innerHTML = `
    <div class="small-muted" style="margin-bottom:6px;">
      Documentos del expediente: <strong>${docs.length - faltantes}/${docs.length} aprobados</strong> · Faltantes o en revisión: <strong>${faltantes}</strong>
    </div>
    ${docs
      .map(
        (d) => {
          const sinArchivo = d.captura_id === null || d.captura_id === undefined;
          const controles = isControlOrAdmin()
            ? sinArchivo
              ? `<span class="small-muted" style="font-size:0.68rem;color:#b45309;">Sube el archivo antes de aprobar</span>`
              : `<button class="navy-pill-btn btn-doc-ok" data-id="${Number(d.id)}" style="padding:3px 7px;font-size:0.68rem;" type="button">Aprobar</button>
                 <button class="outline-pill-btn btn-doc-no" data-id="${Number(d.id)}" style="padding:3px 7px;font-size:0.68rem;" type="button">Rechazar</button>`
            : "";
          return `
      <div class="constancia-row" style="justify-content:space-between;align-items:center;border-top:1px solid #e2e8f0;padding-top:6px;margin-top:6px;">
        <div>
          <strong>${escapeHtml(d.etiqueta)}</strong>
          <div class="small-muted">${escapeHtml(d.observaciones || "Sin observaciones")}${d.revisor ? ` · Revisó: ${escapeHtml(d.revisor)}` : ""}${sinArchivo ? " · Sin archivo" : ""}</div>
        </div>
        <div style="display:flex;gap:4px;align-items:center;">
          <span class="${d.estado === "APROBADO" ? "pill-ok" : "pill-pending"}">${escapeHtml(etiquetaEstado(d.estado))}</span>
          ${controles}
        </div>
      </div>
    `;
        }
      )
      .join("")}
  `;

  cont.querySelectorAll(".btn-doc-ok").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/expediente/documentos/${Number(btn.dataset.id)}/revisar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ estado: "APROBADO", observaciones: "Documento validado por Control Escolar" }),
        });
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  cont.querySelectorAll(".btn-doc-no").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Rechazar documento del expediente",
        "Indica claramente qué debe corregir o volver a subir el alumno.",
        "Confirmar rechazo",
        true,
        "Ej. Documento borroso, cortado o no corresponde al solicitado"
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/expediente/documentos/${Number(btn.dataset.id)}/revisar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ estado: "RECHAZADO", observaciones: c.motivo }),
        });
        mostrarToast("Documento rechazado con motivo registrado.", "ok");
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err);
      }
    });
  });
}

function renderCredencial(res) {
  const cont = $("card-credencial");
  if (!cont) return;
  const creds = Array.isArray(res.credenciales) ? res.credenciales : [];
  const lista = creds.length
    ? creds
        .map(
          (c) => `
      <div class="constancia-row" style="justify-content:space-between;align-items:center;border-top:1px solid #e2e8f0;padding-top:6px;margin-top:6px;">
        <div>
          <strong>${escapeHtml(c.tipo_solicitud)}</strong> · <code>${escapeHtml(c.folio_credencial || `CR-${c.id}`)}</code>
          <div class="small-muted">Vigencia: ${escapeHtml(c.vigencia || "Por definir")} · ${escapeHtml(c.motivo || "")}</div>
        </div>
        <div style="display:flex;gap:4px;align-items:center;">
          <span class="${c.estado === "ENTREGADA" ? "pill-ok" : "pill-pending"}">${escapeHtml(etiquetaEstado(c.estado))}</span>
          ${
            isControlOrAdmin() && c.estado !== "ENTREGADA"
              ? `<button class="outline-pill-btn btn-cred-est" data-id="${Number(c.id)}" data-est="EN_IMPRESION" style="padding:3px 7px;font-size:0.68rem;" type="button">Imprimir</button>
                 <button class="outline-pill-btn btn-cred-est" data-id="${Number(c.id)}" data-est="LISTA_PARA_ENTREGA" style="padding:3px 7px;font-size:0.68rem;" type="button">Lista</button>
                 <button class="navy-pill-btn btn-cred-est" data-id="${Number(c.id)}" data-est="ENTREGADA" style="padding:3px 7px;font-size:0.68rem;" type="button">Entregar</button>`
              : ""
          }
        </div>
      </div>
    `
        )
        .join("")
    : `<div class="small-muted">Sin solicitudes de credencial registradas.</div>`;

  const credActiva = creds.find((c) => ["SOLICITADA", "EN_IMPRESION", "LISTA_PARA_ENTREGA"].includes(String(c.estado)));
  const formCred = !esAlumno()
    ? `<div class="small-muted" style="margin-bottom:8px;">Vista de personal: aquí se actualiza el estado de la credencial.</div>`
    : credActiva
      ? `<div class="info-note-card" style="background:#fef3c7;border-color:#fcd34d;color:#92400e;margin-bottom:8px;">
         Ya existe una credencial en trámite (${escapeHtml(etiquetaEstado(credActiva.estado))}). Espera su entrega antes de solicitar otra.
       </div>`
      : `<form id="form-solicitar-credencial" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">
      <select id="cred-tipo" style="padding:6px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.76rem;">
        <option value="NUEVA">Primera vez / Nueva</option>
        <option value="REPOSICION">Reposición</option>
      </select>
      <input id="cred-motivo" type="text" placeholder="Motivo" value="Trámite escolar" style="flex:1;min-width:110px;padding:6px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.76rem;" />
      <button class="navy-pill-btn" style="padding:6px 10px;font-size:0.74rem;" type="submit">Solicitar Credencial</button>
    </form>`;

  cont.innerHTML = `
    ${formCred}
    ${lista}
  `;

  $("form-solicitar-credencial")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/credenciales/solicitar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: state.matricula,
          tipo_solicitud: $("cred-tipo").value,
          motivo: $("cred-motivo").value.trim(),
        }),
      });
      mostrarBannerAccion("Solicitud de credencial enviada.", "ok", { detalle: "Control Escolar revisará los datos y te avisará cuando esté lista para recoger." });
      await cargarResumen();
    } catch (err) {
      manejarError(err);
    }
  });

  cont.querySelectorAll(".btn-cred-est").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const nxt = btn.dataset.est;
      if (nxt === "ENTREGADA") {
        const c = await confirmarAccionDialogo(
          "Confirmar entrega de credencial",
          `¿Confirmas que entregaste la credencial al alumno ${state.matricula}? Esta acción no se puede deshacer.`,
          "Sí, marcar entregada"
        );
        if (!c.ok) return;
      }
      try {
        await apiFetch(`/api/credenciales/${Number(btn.dataset.id)}/estado`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ estado: nxt, vigencia: "2027-08-31" }),
        });
        mostrarBannerAccion(`Credencial actualizada: ${etiquetaEstado(nxt)}.`, "ok", { detalle: nxt === "LISTA_PARA_ENTREGA" ? "Avisa al alumno que ya puede recogerla." : "" });
        await cargarResumen();
      } catch (err) {
        manejarError(err, "No se pudo actualizar la credencial");
      }
    });
  });
}

function renderExtraordinarios(res) {
  const cont = $("card-extraordinarios");
  if (!cont) return;
  const extras = Array.isArray(res.extraordinarios) ? res.extraordinarios : [];
  const clavesConTramite = new Set(
    extras
      .filter((ex) => !["ACREDITADO", "NO_ACREDITADO", "CANCELADO"].includes(String(ex.estado)))
      .map((ex) => `${Number(ex.cuatrimestre)}|${ex.clave_materia}`)
  );
  // API nueva (API_NUEVA.md §3): el backend ya filtra solo materias REPROBADA.
  // Fallback estricto: nunca ofrecer materias CURSANDO/APROBADA aunque tengan 0.0.
  const elegiblesApi = Array.isArray(res.materias_elegibles_extraordinario) ? res.materias_elegibles_extraordinario : null;
  const reprobadas = (elegiblesApi || res.boletas || []).filter((b) => {
    const clave = `${Number(b.cuatrimestre)}|${b.clave_materia}`;
    if (clavesConTramite.has(clave)) return false;
    if (elegiblesApi) return true;
    return String(b.estado || "").toUpperCase() === "REPROBADA";
  });

  const reproHtml = reprobadas.length
    ? `<div style="margin-bottom:8px;">
        <div class="small-muted" style="margin-bottom:4px;">Materias reprobadas elegibles (derecho a examen $450.00 MXN):</div>
        ${reprobadas
          .map(
            (m) => `<button class="outline-pill-btn btn-sol-extra" data-cuatri="${Number(m.cuatrimestre)}" data-clave="${escapeHtml(m.clave_materia)}" style="padding:4px 9px;font-size:0.72rem;margin:2px 4px 2px 0;" type="button">+ Solicitar ${escapeHtml(m.materia)} (${Number(m.calificacion).toFixed(1)})</button>`
          )
          .join("")}
      </div>`
    : `<div class="small-muted" style="margin-bottom:6px;">No tienes materias reprobadas. Aquí aparecerán si el acta se cierra con calificación menor a 6.</div>`;

  const listHtml = extras.length
    ? extras
        .map(
          (ex) => `
      <div class="constancia-row" style="justify-content:space-between;align-items:center;border-top:1px solid #e2e8f0;padding-top:6px;margin-top:6px;">
        <div>
          <strong>${escapeHtml(ex.materia)}</strong> (${escapeHtml(ex.clave_materia)} · ${Number(ex.cuatrimestre)}°)
          <div class="small-muted">Derecho: $${Number(ex.costo ?? 450).toFixed(2)} MXN ${ex.calificacion_extra != null ? `· Calif. extra: <strong>${Number(ex.calificacion_extra).toFixed(1)}</strong>` : ""}</div>
        </div>
        <div style="display:flex;gap:4px;align-items:center;">
          <span class="${ex.estado === "ACREDITADO" ? "pill-ok" : "pill-pending"}">${escapeHtml(etiquetaEstado(ex.estado))}</span>
          ${
            ex.estado === "SOLICITADO_PENDIENTE_PAGO"
              ? isFinanzasOrAdmin()
                ? `<button class="navy-pill-btn btn-pagar-extra" data-id="${Number(ex.id)}" data-monto="${Number(ex.costo ?? 450)}" style="padding:3px 8px;font-size:0.7rem;" type="button">Pagar $450</button>`
                : `<span class="small-muted" style="font-size:0.68rem;max-width:150px;">Pago en ventanilla de Finanzas</span>`
              : ""
          }
          ${
            ex.estado === "PROGRAMADO" && isDocenteOrAcademico()
              ? `<button class="navy-pill-btn btn-calif-extra" data-id="${Number(ex.id)}" style="padding:3px 8px;font-size:0.7rem;" type="button">Calificar</button>`
              : ""
          }
        </div>
      </div>
    `
        )
        .join("")
    : `<div class="small-muted">Sin exámenes extraordinarios solicitados.</div>`;

  cont.innerHTML = `${reproHtml}${listHtml}`;

  cont.querySelectorAll(".btn-sol-extra").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/extraordinarios/solicitar", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            matricula: state.matricula,
            cuatrimestre: Number(btn.dataset.cuatri),
            clave_materia: btn.dataset.clave,
          }),
        });
        mostrarBannerAccion("Solicitud de examen extraordinario registrada.", "ok", { detalle: "Finanzas debe registrar el pago de $450 MXN para programar tu examen." });
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  cont.querySelectorAll(".btn-pagar-extra").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cep = `CEP-EXT-${Date.now().toString().slice(-6)}-${Math.random().toString(16).slice(2, 6).toUpperCase()}`;
      try {
        await apiFetch(`/api/extraordinarios/${Number(btn.dataset.id)}/pagar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ monto: Number(btn.dataset.monto), clave_rastreo_cep: cep }),
        });
        mostrarBannerAccion("Pago de extraordinario registrado.", "ok", { detalle: "El examen quedará programado por Control Escolar." });
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  cont.querySelectorAll(".btn-calif-extra").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const val = prompt("Calificación del examen extraordinario (0-10):", "8.0");
      if (val === null) return;
      try {
        await apiFetch(`/api/extraordinarios/${Number(btn.dataset.id)}/calificar`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ calificacion_extra: Number(val) }),
        });
        mostrarBannerAccion("Calificación de extraordinario registrada.", "ok");
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });
}

function renderBajasReinscripcion(res) {
  const cont = $("card-bajas-reinscripcion");
  if (!cont) return;
  const bajas = Array.isArray(res.bajas) ? res.bajas : [];
  const reingresos = Array.isArray(res.reingresos) ? res.reingresos : [];
  const est = res.alumno.estado_academico || "ACTIVO";
  const bajaPendiente = bajas.find((b) => b.estado === "PENDIENTE");
  const reingresoPendiente = reingresos.find((r) => r.estado === "PENDIENTE");
  const puedeReinscribir = isControlOrAdmin();
  const enBajaTemporal = String(est) === "BAJA_TEMPORAL";
  const enBajaDefinitiva = String(est) === "BAJA_DEFINITIVA";

  const bajasHtml = bajas.length
    ? bajas
        .map(
          (b) => `
      <div class="constancia-row" style="justify-content:space-between;align-items:center;border-top:1px solid #e2e8f0;padding-top:6px;margin-top:6px;">
        <div>
          <strong>${escapeHtml(etiquetaEstado(b.tipo_baja))}</strong> · <span class="small-muted">${escapeHtml(b.motivo || "")}</span>
        </div>
        <div style="display:flex;gap:4px;align-items:center;">
          <span class="${b.estado === "AUTORIZADA" ? "pill-ok" : "pill-pending"}">${escapeHtml(etiquetaEstado(b.estado))}</span>
          ${
            b.estado === "PENDIENTE" && isControlOrAdmin()
              ? `<button class="navy-pill-btn btn-baja-ok" data-id="${Number(b.id)}" style="padding:6px 10px;font-size:0.8rem;" type="button">Autorizar</button>
                 <button class="outline-pill-btn btn-baja-no" data-id="${Number(b.id)}" style="padding:6px 10px;font-size:0.8rem;" type="button">Rechazar</button>`
              : ""
          }
        </div>
      </div>
    `
        )
        .join("")
    : `<div class="small-muted">Sin solicitudes de baja registradas.</div>`;

  const reingresosHtml = reingresos.length
    ? `
      <div style="margin-top:10px;border-top:1px solid #e2e8f0;padding-top:8px;">
        <div class="small-muted" style="font-weight:700;margin-bottom:4px;">Solicitudes de reingreso:</div>
        ${reingresos
          .map(
            (r) => `
          <div class="constancia-row" style="justify-content:space-between;align-items:center;padding:4px 0;">
            <div>
              <strong>${escapeHtml(etiquetaEstado(r.estado))}</strong> · <span class="small-muted">${escapeHtml((r.creado_en || "").slice(0, 16))} ${r.motivo ? `· ${escapeHtml(r.motivo)}` : ""}</span>
              ${r.motivo_rechazo ? `<div class="small-muted" style="color:#b91c1c;">Motivo: ${escapeHtml(r.motivo_rechazo)}</div>` : ""}
            </div>
            <div style="display:flex;gap:4px;align-items:center;">
              ${
                r.estado === "PENDIENTE" && isControlOrAdmin()
                  ? `<button class="navy-pill-btn btn-reing-ok" data-id="${Number(r.id)}" style="padding:6px 10px;font-size:0.8rem;" type="button">Autorizar reingreso</button>
                     <button class="outline-pill-btn btn-reing-no" data-id="${Number(r.id)}" style="padding:6px 10px;font-size:0.8rem;" type="button">Rechazar</button>`
                  : ""
              }
            </div>
          </div>`
          )
          .join("")}
      </div>`
    : "";

  let formBaja = "";
  if (!esAlumno()) {
    formBaja = `<div class="small-muted" style="margin-bottom:8px;">Vista de personal: aquí se resuelven solicitudes; la solicitud la captura el alumno.</div>`;
  } else if (bajaPendiente) {
    formBaja = `<div class="info-note-card" style="background:#fef3c7;border-color:#fcd34d;color:#92400e;margin-bottom:8px;">
         Tienes una solicitud de baja <strong>PENDIENTE</strong>. Espera la resolución de Control Escolar;
         no se permiten solicitudes simultáneas.
       </div>`;
  } else if (enBajaTemporal || enBajaDefinitiva) {
    formBaja = `<div class="info-note-card" style="background:var(--tint-teal);border-color:var(--tint-teal-border);color:var(--uni-navy-strong);margin-bottom:8px;">
         Ya estás en <strong>${escapeHtml(etiquetaEstado(est))}</strong>. No necesitas solicitar otra baja.
       </div>`;
  } else {
    formBaja = `<form id="form-solicitar-baja" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
      <select id="baja-tipo" style="padding:8px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.9rem;">
        <option value="BAJA_TEMPORAL">Baja temporal</option>
        <option value="BAJA_DEFINITIVA">Baja definitiva</option>
      </select>
      <input id="baja-motivo" type="text" placeholder="Motivo de la baja (obligatorio)" style="flex:1;min-width:160px;padding:8px;border-radius:8px;border:1px solid #cbd5e1;font-size:0.9rem;" />
      <button class="outline-pill-btn" style="padding:8px 12px;font-size:0.9rem;" type="submit">Solicitar Baja</button>
    </form>`;
  }

  let reingresoCta = "";
  if (esAlumno() && enBajaTemporal) {
    reingresoCta = reingresoPendiente
      ? `<div class="info-note-card" style="background:#fef3c7;border-color:#fcd34d;color:#92400e;margin:8px 0;">
           Tu solicitud de reingreso está <strong>pendiente</strong>. Control Escolar te avisará por la campana cuando la resuelva.
         </div>`
      : `<div class="info-note-card" style="background:#f0fdf4;border-color:#86efac;color:#166534;margin:8px 0;">
           <strong>¿Quieres regresar a clases?</strong> Puedes solicitar tu reingreso desde aquí; Control Escolar revisará que no tengas adeudos.
           <div style="margin-top:8px;"><button id="btn-solicitar-reingreso" class="navy-pill-btn btn-touch-lg" type="button">Solicitar reingreso</button></div>
         </div>`;
  } else if (esAlumno() && enBajaDefinitiva) {
    reingresoCta = `<div class="info-note-card" style="background:#fef2f2;border-color:#fca5a5;color:#991b1b;margin:8px 0;">
         Tu baja es definitiva. Para volver a estudiar debes acudir a Control Escolar; el portal no permite solicitar reingreso automático.
       </div>`;
  }

  cont.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap;">
      <span>Estatus académico actual: <strong>${escapeHtml(etiquetaEstado(est))}</strong></span>
      ${
        puedeReinscribir
          ? `<button id="btn-reinscribir" class="outline-pill-btn btn-touch-lg" type="button">${iconSvg("refresh")} Aplicar reinscripción</button>`
          : `<span class="small-muted">La reinscripción la aplica Control Escolar.</span>`
      }
    </div>
    ${reingresoCta}
    ${formBaja}
    ${bajasHtml}
    ${reingresosHtml}
  `;

  $("form-solicitar-baja")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const motivo = ($("baja-motivo")?.value || "").trim();
    const tipo = $("baja-tipo").value;
    const c = await confirmarAccionDialogo(
      tipo === "BAJA_DEFINITIVA" ? "Solicitar baja definitiva" : "Solicitar baja temporal",
      tipo === "BAJA_DEFINITIVA"
        ? "Esta acción cierra tu inscripción de forma definitiva. Perderás el cuatrimestre y deberás acudir a Control Escolar para volver. ¿Deseas continuar?"
        : "Perderás el cuatrimestre en curso y tus materias quedarán en pausa hasta que solicites tu reingreso. ¿Deseas continuar?",
      "Sí, solicitar baja",
      true,
      "Explica brevemente el motivo (mínimo 5 caracteres)"
    );
    if (!c.ok) return;
    const submitBtn = e.target.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;
    try {
      await apiFetch("/api/bajas/solicitar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matricula: state.matricula, tipo_baja: tipo, motivo: c.motivo || motivo }),
      });
      mostrarBannerAccion("Solicitud de baja enviada a Control Escolar.", "ok", { detalle: "Te avisaremos en la campana cuando sea resuelta. No necesitas recargar." });
      await cargarResumen();
    } catch (err) {
      manejarError(err, "No se pudo solicitar la baja");
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  $("btn-solicitar-reingreso")?.addEventListener("click", async () => {
    const c = await confirmarAccionDialogo(
      "Solicitar reingreso",
      "Enviaremos tu solicitud a Control Escolar. Si tienes adeudos, el sistema te dirá el monto exacto a pagar antes de reactivarte.",
      "Sí, solicitar reingreso",
      true,
      "Motivo del reingreso (ej. Retomo estudios este periodo)"
    );
    if (!c.ok) return;
    try {
      const r = await apiFetch("/api/reingresos/solicitar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matricula: state.matricula, motivo: c.motivo }),
      });
      mostrarBannerAccion(r.mensaje || "Solicitud de reingreso enviada a Control Escolar.", "ok", {
        detalle: Number(r.adeudo_total_neto || 0) > 0 ? `Tienes un adeudo de $${Number(r.adeudo_total_neto).toLocaleString("es-MX")} MXN; liquidarlo agiliza tu regreso.` : "No tienes adeudos pendientes.",
      });
      await cargarResumen();
    } catch (err) {
      if (err?.status === 404) {
        mostrarBannerAccion("Solicitar reingreso estará disponible muy pronto.", "info", { detalle: "El módulo de reingresos aún se está habilitando en el servidor. Mientras tanto, acude a Control Escolar." });
      } else {
        manejarError(err, "No se pudo solicitar el reingreso");
      }
    }
  });

  $("btn-reinscribir")?.addEventListener("click", async () => {
    const c = await confirmarAccionDialogo(
      "Aplicar reinscripción",
      "La reinscripción avanza al siguiente cuatrimestre y genera el cargo correspondiente. ¿Deseas continuar?",
      "Sí, aplicar reinscripción"
    );
    if (!c.ok) return;
    try {
      const r = await apiFetch("/api/reinscripcion", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matricula: state.matricula }),
      });
      mostrarBannerAccion(
        r.mensaje || `Reinscripción al ${r.nuevo_cuatrimestre || "siguiente"}° cuatrimestre completada · Grupo ${r.grupo_asignado || "asignado"}${r.plantel ? ` · ${r.plantel}` : ""}${r.turno ? ` · ${r.turno}` : ""}.`,
        "ok"
      );
      await cargarResumen();
    } catch (err) {
      manejarError(err, "No se pudo aplicar la reinscripción");
    }
  });

  cont.querySelectorAll(".btn-reing-ok").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Autorizar reingreso",
        "El alumno volverá a estado ACTIVO y se reinscribirá al siguiente cuatrimestre. Si tiene adeudo, el sistema no permitirá autorizarlo. ¿Deseas continuar?",
        "Sí, autorizar reingreso"
      );
      if (!c.ok) return;
      try {
        const r = await apiFetch(`/api/reingresos/${Number(btn.dataset.id)}/resolver`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "AUTORIZADA" }),
        });
        mostrarBannerAccion(r.mensaje || "Reingreso autorizado.", "ok");
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err, "No se pudo autorizar el reingreso");
      }
    });
  });

  cont.querySelectorAll(".btn-reing-no").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Rechazar reingreso",
        "Indica el motivo para que el alumno sepa qué corregir.",
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/reingresos/${Number(btn.dataset.id)}/resolver`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "RECHAZADA", motivo: c.motivo, observaciones: c.motivo }),
        });
        mostrarBannerAccion("Solicitud de reingreso rechazada.", "warn", { detalle: `Motivo registrado: ${c.motivo}` });
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err, "No se pudo rechazar el reingreso");
      }
    });
  });

  cont.querySelectorAll(".btn-baja-ok").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Confirmar autorización de baja",
        "Autorizar una baja modifica el estatus académico oficial del alumno. ¿Deseas confirmar?",
        "Sí, autorizar baja"
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/bajas/${Number(btn.dataset.id)}/resolver`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "AUTORIZADA", observaciones: "Autorizada por Control Escolar" }),
        });
        mostrarBannerAccion("Baja autorizada.", "ok", { detalle: "El alumno recibió el aviso en su campana." });
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err);
      }
    });
  });

  cont.querySelectorAll(".btn-baja-no").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const c = await confirmarAccionDialogo(
        "Rechazar solicitud de baja",
        "Indica el motivo del rechazo para que el alumno reciba la explicación.",
        "Confirmar rechazo",
        true
      );
      if (!c.ok) return;
      try {
        await apiFetch(`/api/bajas/${Number(btn.dataset.id)}/resolver`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "RECHAZADA", observaciones: c.motivo }),
        });
        mostrarBannerAccion("Solicitud de baja rechazada.", "warn", { detalle: `Motivo registrado: ${c.motivo}` });
        await refrescarDespuesDeAccion();
      } catch (err) {
        manejarError(err);
      }
    });
  });
}

function abrirModalServicioSocial(modoDefault = "reportar_horas") {
  const ss = state.resumen?.servicio_social;
  if (!ss) {
    abrirModal("Servicio Social", `<div class="small-muted">No hay registro de Servicio Social.</div>`);
    return;
  }
  const caps = (state.resumen?.capturas || []).filter((c) => c && c.id);
  const capOpts =
    `<option value="">— Selecciona una evidencia ya subida (o adjunta una abajo) —</option>` +
    caps.map((c) => `<option value="${c.id}">#${c.id} · ${escapeHtml(c.tipo_documento)} (${escapeHtml(c.nombre_archivo)})</option>`).join("");
  const esPersonalRegistrando = isStaff() && modoDefault === "registrar_personal";
  const esPersonalValidando = isStaff() && modoDefault === "acreditar_horas";
  const esStaff = esPersonalRegistrando || esPersonalValidando;
  const pendH = Number(ss.horas_pendientes_validacion || 0);
  const acumH = Number(ss.horas_acumuladas || 0);
  const metaH = Number(ss.horas_requeridas) || 480;
  const faltantesMeta = Math.max(0, metaH - acumH - pendH);
  const sinPendientesStaff = esPersonalValidando && pendH <= 0;
  const yaLiberado = ss.estado === "LIBERADO_DIGITAL";

  const titulo = esPersonalRegistrando
    ? "Registrar Horas de Servicio Social (Personal)"
    : esPersonalValidando
      ? "Validar Horas de Servicio Social (Personal)"
      : "Reportar Horas de Servicio Social";

  let campos = "";
  if (esPersonalRegistrando) {
    campos = `
      <div class="info-note-card" style="background:var(--tint-teal);border-color:var(--tint-teal-border);color:var(--uni-navy-strong);margin-bottom:10px;">
        <strong>Antes de enviar, revisa los topes:</strong> máximo <strong>40 h por reporte</strong> y <strong>40 h cada 7 días</strong>;
        la meta total es <strong>${metaH} h</strong> y a este alumno le faltan <strong>${faltantesMeta} h</strong>.
        La <strong>evidencia es obligatoria</strong> (foto de bitácora o comprobante firmado).
      </div>
      <div class="sim-field">
        <label for="sim-ss-horas">Horas a registrar (1 a ${Math.min(40, Math.max(1, faltantesMeta))})</label>
        <input id="sim-ss-horas" type="number" min="1" max="${Math.min(40, Math.max(1, faltantesMeta))}" value="${Math.min(8, Math.max(1, faltantesMeta))}" required />
      </div>
      <div class="sim-field">
        <label for="sim-ss-act">Actividad realizada (obligatorio, mínimo 5 caracteres)</label>
        <textarea id="sim-ss-act" rows="2" required placeholder="Ej. Apoyo administrativo en la Dirección de Vinculación"></textarea>
      </div>
      <div class="sim-field">
        <label for="sim-ss-obs">Motivo / observaciones del registro</label>
        <input id="sim-ss-obs" type="text" maxlength="300" placeholder="Ej. Bitácora entregada en ventanilla y verificada" />
      </div>
      <div class="sim-field">
        <label for="sim-ss-evidencia">Evidencia ya subida (si no adjuntas un archivo nuevo)</label>
        <select id="sim-ss-evidencia">${capOpts}</select>
      </div>
      <div class="sim-field">
        <label for="sim-ss-archivo-nuevo">Adjuntar evidencia (PNG/JPG/WEBP, máx. 5 MB) *</label>
        <input id="sim-ss-archivo-nuevo" type="file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" />
      </div>`;
  } else if (esPersonalValidando) {
    campos = sinPendientesStaff
      ? `<div class="info-note-card" style="background:#fef3c7;border-color:#fcd34d;color:#92400e;margin-bottom:10px;">
           <strong>No hay horas por validar todavía.</strong> Este alumno tiene 0 horas reportadas pendientes de revisión. Primero el alumno debe subir su bitácora y reportar sus horas desde su portal.
         </div>`
      : `<div class="sim-field">
           <label for="sim-ss-horas">Horas a validar/acreditar (disponibles pendientes: ${pendH} h · máx. 40 h cada 7 días)</label>
           <input id="sim-ss-horas" type="number" min="1" max="${Math.min(40, pendH)}" value="${Math.min(40, pendH)}" />
         </div>
         <div class="sim-field">
           <label for="sim-ss-act">Observaciones de validación</label>
           <input id="sim-ss-act" type="text" value="Validado en ventanilla digital con revisión de bitácora" />
         </div>`;
  } else {
    campos = `
      <div class="info-note-card" style="margin-bottom:10px;">
        Tope: máximo <strong>40 h por reporte</strong> y <strong>40 h cada 7 días</strong>. Te faltan <strong>${faltantesMeta} h</strong> para la meta de ${metaH} h.
        La <strong>evidencia es obligatoria</strong>.
      </div>
      <div class="sim-field">
        <label for="sim-ss-horas">Horas a reportar (máximo 40 h cada 7 días · restantes para meta: ${faltantesMeta} h)</label>
        <input id="sim-ss-horas" type="number" min="1" max="${Math.min(40, Math.max(1, faltantesMeta))}" value="${Math.min(40, Math.max(1, faltantesMeta))}" required />
      </div>
      <div class="sim-field">
        <label for="sim-ss-act">Actividad realizada (obligatorio, mínimo 5 caracteres)</label>
        <textarea id="sim-ss-act" rows="2" required>Actividades semanales documentadas en bitácora del proyecto.</textarea>
      </div>
      <div class="sim-field">
        <label for="sim-ss-evidencia">Evidencia obligatoria (imagen de bitácora o comprobante firmado)</label>
        <select id="sim-ss-evidencia">${capOpts}</select>
      </div>
      <div class="sim-field">
        <label for="sim-ss-archivo-nuevo">¿Aún no subes tu foto/captura? Adjúntala aquí (PNG/JPG/WEBP):</label>
        <input id="sim-ss-archivo-nuevo" type="file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" />
      </div>`;
  }

  abrirModal(
    titulo,
    `
      <div class="sim-field">
        <label>Alumno / Dependencia</label>
        <input type="text" value="${escapeHtml(state.matricula)} · ${escapeHtml(ss.dependencia_empresa)}" readonly />
      </div>
      <div id="sim-ss-summary" class="info-note-card" style="margin-bottom:10px;">
        Validadas: <strong>${acumH}/${metaH} h</strong> · Pendientes por validar: <strong>${pendH} h</strong> · Faltan para meta: <strong>${faltantesMeta} h</strong>.
      </div>
      ${yaLiberado ? `<div class="info-note-card" style="background:#f0fdf4;border-color:#86efac;color:#166534;margin-bottom:10px;">El Servicio Social ya está liberado; no se pueden registrar más horas.</div>` : ""}
      ${campos}
      <div id="sim-ss-res"></div>
      <button id="btn-enviar-ss" class="navy-pill-btn full-width btn-touch-lg" type="button" ${sinPendientesStaff || yaLiberado ? "disabled" : ""}>
        ${esPersonalRegistrando ? "Registrar y validar horas" : esPersonalValidando ? (sinPendientesStaff ? "Sin horas pendientes por validar" : "Validar Horas Ahora") : "Enviar Reporte (Pendiente de Validación)"}
      </button>
    `
  );

  const pintarResumen = (s) => {
    const suma = Number(s?.horas_acumuladas ?? acumH);
    const pend = Number(s?.horas_pendientes_validacion ?? pendH);
    const meta = Number(s?.horas_requeridas ?? metaH);
    const faltan = Math.max(0, meta - suma - pend);
    const el = $("sim-ss-summary");
    if (el) el.innerHTML = `Validadas: <strong>${suma}/${meta} h</strong> · Pendientes por validar: <strong>${pend} h</strong> · Faltan para meta: <strong>${faltan} h</strong>.`;
  };

  $("btn-enviar-ss").addEventListener("click", async () => {
    const btn = $("btn-enviar-ss");
    if (btn.dataset.done === "1") {
      cerrarModal();
      return;
    }
    const horas = Number($("sim-ss-horas")?.value || 0);
    const act = ($("sim-ss-act")?.value || "").trim();
    const obs = ($("sim-ss-obs")?.value || "").trim();
    let evIdRaw = $("sim-ss-evidencia")?.value || "";
    const archivoNuevo = $("sim-ss-archivo-nuevo")?.files?.[0];

    btn.disabled = true;
    btn.textContent = "Procesando...";
    try {
      if (esPersonalRegistrando) {
        if (horas <= 0) throw new Error("Indica cuántas horas vas a registrar (mayor a 0).");
        if (act.length < 5) throw new Error("Escribe la actividad realizada (mínimo 5 caracteres).");
        if (!archivoNuevo && !evIdRaw) throw new Error("Adjunta la evidencia (foto o comprobante) antes de registrar las horas.");
        const fd = new FormData();
        fd.append("matricula", state.matricula);
        fd.append("horas", String(horas));
        fd.append("actividad", act);
        fd.append("observaciones", obs);
        fd.append("validar_directamente", "true");
        if (evIdRaw) fd.append("evidencia_id", String(Number(evIdRaw)));
        if (archivoNuevo) fd.append("archivo", archivoNuevo);
        let data;
        try {
          data = await apiFetch("/api/servicio-social/registrar-personal", { method: "POST", body: fd });
        } catch (err) {
          if (err?.status === 404) {
            $("sim-ss-res").innerHTML = `<div class="resultado-persistente is-warn"><h4>Disponible pronto</h4><div class="resultado-detalle">El registro de horas por personal todavía se está habilitando en el servidor. Mientras tanto, pide al alumno que reporte sus horas desde su portal o usa “Validar horas”.</div></div>`;
            btn.disabled = false;
            btn.textContent = "Reintentar";
            return;
          }
          throw err;
        }
        pintarResumen(data.servicio_social || {});
        const evidenciaLink = data.evidencia_url ? `<div style="margin-top:6px;">${iconSvg("paperclip")} <a href="${escapeHtml(data.evidencia_url)}" target="_blank" rel="noopener">Ver evidencia registrada</a></div>` : "";
        $("sim-ss-res").innerHTML = `
          <div class="resultado-persistente is-ok">
            <h4>Horas registradas correctamente</h4>
            <div class="resultado-detalle">
              ${escapeHtml(data.mensaje || `${data.horas_registradas || horas} h registradas.`)}<br>
              Reporte #${escapeHtml(String(data.reporte_id || "—"))} · Estado: <strong>${escapeHtml(etiquetaEstado(data.estado_reporte || "VALIDADO"))}</strong><br>
              Validadas: <strong>${Number(data.horas_validadas_totales ?? 0)} h</strong> · Pendientes: <strong>${Number(data.horas_pendientes ?? 0)} h</strong> · Faltan: <strong>${Number(data.horas_faltantes ?? 0)} h</strong>
              ${evidenciaLink}
            </div>
          </div>`;
        mostrarBannerAccion("Horas registradas y validadas.", "ok", { detalle: data.mensaje || "" });
        btn.dataset.done = "1";
        btn.textContent = "Listo · Cerrar";
        btn.disabled = false;
        await refrescarDespuesDeAccion();
        return;
      }

      if (!esPersonalValidando && !evIdRaw && archivoNuevo) {
        const fd = new FormData();
        fd.append("matricula", state.matricula);
        fd.append("tipo_documento", "Evidencia Servicio Social");
        fd.append("notas", "Evidencia subida al reportar horas de Servicio Social");
        fd.append("archivo", archivoNuevo);
        const up = await apiFetch("/api/capturas/subir", { method: "POST", body: fd });
        evIdRaw = String(up.id);
      }
      if (!esPersonalValidando && !evIdRaw) {
        throw new Error("Debes seleccionar una evidencia existente o adjuntar una imagen PNG/JPG/WEBP antes de enviar el reporte.");
      }

      const payload = esPersonalValidando
        ? {
            matricula: state.matricula,
            accion: "acreditar_horas",
            horas_agregar: horas || null,
            observaciones: act,
          }
        : {
            matricula: state.matricula,
            accion: "reportar_horas",
            horas_agregar: horas,
            actividad: act,
            evidencia_id: evIdRaw ? Number(evIdRaw) : null,
          };

      const data = await apiFetch("/api/servicio-social/actualizar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const s = data.servicio_social;
      pintarResumen(s);
      $("sim-ss-res").innerHTML = `
        <div class="resultado-persistente is-ok">
          <h4>${esPersonalValidando ? "Horas validadas" : "Reporte enviado a revisión"}</h4>
          <div class="resultado-detalle">
            ${escapeHtml(data.mensaje || "")}<br>
            Validadas: <strong>${s.horas_acumuladas} / ${s.horas_requeridas} h</strong> · Pendientes de validación: <strong>${s.horas_pendientes_validacion || 0} h</strong>
          </div>
        </div>
      `;
      mostrarBannerAccion(data.mensaje || "Servicio Social actualizado correctamente.", "ok", { detalle: esPersonalValidando ? "El alumno verá sus horas validadas en su campana." : "Tus horas quedaron en revisión; te avisaremos cuando Servicios Escolares las valide." });
      btn.dataset.done = "1";
      btn.textContent = "Listo · Cerrar";
      btn.disabled = false;
      await refrescarDespuesDeAccion();
    } catch (err) {
      const causa = explicarError(err);
      $("sim-ss-res").innerHTML = `<div class="resultado-persistente is-error"><h4>No se guardó</h4><div class="resultado-detalle">${escapeHtml(causa)}</div></div>`;
      mostrarBannerAccion("No se pudieron guardar las horas.", "error", { detalle: causa });
      btn.disabled = false;
      btn.textContent = "Reintentar";
    }
  });
}

function abrirModalTitulacion() {
  if (!isControlOrAdmin()) {
    mostrarToast("La aprobación de titulación es exclusiva de Control Escolar.", "error");
    return;
  }
  const t = state.resumen?.titulacion;
  if (!t) return;
  abrirModal(
    "Validación de Titulación Directa ($0 Extra)",
    `
      <div class="small-muted" style="margin-bottom:8px;">Solo se aprueba si egresaste del plan completo (9° cuatrimestre), tienes 100% de créditos aprobados, pagos conciliados y servicio social liberado.</div>
      <div id="sim-tit-res"></div>
      <button id="btn-iniciar-tit" class="navy-pill-btn full-width" type="button">Solicitar Aprobación de Titulación ($0)</button>
    `
  );

  $("btn-iniciar-tit").addEventListener("click", async () => {
    const btn = $("btn-iniciar-tit");
    if (btn.dataset.done === "1") {
      cerrarModal();
      return;
    }
    const c = await confirmarAccionDialogo(
      "Aprobar titulación",
      `Se validarán los requisitos de ${state.matricula} y se generará el Acta de Titulación. Esta acción es irreversible desde el portal. ¿Deseas continuar?`,
      "Sí, aprobar titulación"
    );
    if (!c.ok) return;
    btn.disabled = true;
    btn.textContent = "Validando requisitos...";
    try {
      const res = await apiFetch("/api/titulacion/ejecutar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matricula: state.matricula, solo_consultar: false }),
      });
      $("sim-tit-res").innerHTML = `
        <div class="sim-receipt">
          <h4>Titulación Aprobada</h4>
          <div><strong>Folio Oficial:</strong> <code>${escapeHtml(res.folio_acta_digital)}</code></div>
          <div class="btn-row">
            <button id="btn-dl-tit-modal" class="navy-pill-btn full-width" type="button">${iconSvg("download")} Descargar Acta PDF</button>
          </div>
        </div>
      `;
      $("btn-dl-tit-modal").addEventListener("click", () => {
        descargarArchivo(`/api/comprobantes/titulacion/${encodeURIComponent(state.matricula)}`);
      });
      btn.dataset.done = "1";
      btn.textContent = "Listo · Cerrar";
      btn.disabled = false;
      mostrarToast("Titulación aprobada y acta generada.", "ok");
      mostrarBannerAccion("Titulación aprobada y acta generada.", "ok", { detalle: `Folio ${res.folio_acta_digital || ""}. Descarga el acta desde este recibo.` });
      await cargarResumen();
    } catch (err) {
      $("sim-tit-res").innerHTML = `<div class="resultado-persistente is-warn"><h4>No se aprobó la titulación</h4><div class="resultado-detalle">${escapeHtml(explicarError(err))}</div></div>`;
      btn.disabled = false;
      btn.textContent = "Reintentar";
    }
  });
}

function abrirModalNuevaConstancia() {
  if (!state.resumen?.alumno) return;
  abrirModal(
    "Solicitar Constancia Digital Universitaria",
    `
      <div class="sim-field">
        <label for="sim-const-tipo">Tipo de Documento (Catálogo Oficial)</label>
        <select id="sim-const-tipo">
          <option value="CONSTANCIA DE ESTUDIOS DIGITAL">Constancia de Estudios Digital</option>
          <option value="CONSTANCIA PARA BECA ACADÉMICA">Constancia para Beca Académica</option>
          <option value="CONSTANCIA DE NO ADEUDO">Constancia de No Adeudo (requiere saldo $0)</option>
          <option value="KÁRDEX DIGITAL CON CALIFICACIONES">Kárdex Digital con Calificaciones</option>
        </select>
      </div>
      <div class="sim-receipt">
        <h4>Vista Previa del Trámite</h4>
        <div><strong>Alumno:</strong> ${escapeHtml(state.resumen.alumno.nombre)}</div>
        <div><strong>Matrícula:</strong> ${escapeHtml(state.resumen.alumno.matricula)}</div>
        <div><strong>Costo:</strong> <strong style="color:#15803d;">$0.00 MXN</strong> (con firma de Rectoría y QR verificable)</div>
        <div class="small-muted" style="margin-top:4px;">Pasos: 1. Envías solicitud → 2. Revisa Control Escolar → 3. Firma Rectoría → 4. Descargas PDF.</div>
      </div>
      <div id="sim-const-err"></div>
      <button id="btn-emitir-const" class="navy-pill-btn full-width" type="button">Enviar Solicitud de Constancia</button>
    `
  );

  $("btn-emitir-const").addEventListener("click", async () => {
    const btn = $("btn-emitir-const");
    btn.disabled = true;
    btn.textContent = "Enviando solicitud...";
    try {
      const res = await apiFetch("/api/constancias/solicitar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matricula: state.matricula, tipo: $("sim-const-tipo").value }),
      });
      cerrarModal();
      await refrescarDespuesDeAccion();
      cambiarVista("view-tramites");
      mostrarToast("Solicitud enviada a Control Escolar. Sigue el avance en Mis Trámites.", "ok");
      mostrarBannerAccion(
        `Solicitud ${res.folio} registrada. Primero la revisa Control Escolar y después pasa a firma electrónica de Rectoría.`,
        "ok"
      );
    } catch (err) {
      $("sim-const-err").innerHTML = `<div class="resultado-persistente is-error"><h4>No se envió la solicitud</h4><div class="resultado-detalle">${escapeHtml(explicarError(err))}</div></div>`;
      btn.disabled = false;
      btn.textContent = "Enviar Solicitud de Constancia";
    }
  });
}

function detectarAccionesChat(pregunta, agenteUsado, accionPendiente) {
  const botones = [];
  if (accionPendiente?.tipo === "pagar_spei") {
    botones.push({ label: "Confirmar en Pasarela SPEI", icon: "credit-card", tipo: "pagar", primary: true });
    return botones;
  }
  if (accionPendiente?.tipo === "reportar_servicio_social") {
    botones.push({ label: "Ir a Reportar Horas", icon: "plus", tipo: "servicio", primary: true });
    return botones;
  }
  if (accionPendiente?.tipo === "iniciar_titulacion") {
    botones.push({ label: "Ir a Validar Titulación", icon: "graduation-cap", tipo: "titulacion", primary: true });
    return botones;
  }
  if (accionPendiente?.tipo === "solicitar_constancia") {
    botones.push({ label: "Ir a Solicitar Constancia", icon: "file-check", tipo: "constancias", primary: true });
    return botones;
  }

  const p = (pregunta || "").toLowerCase();
  const ag = (agenteUsado || "").toLowerCase();
  if (ag.includes("finanzas") || /pago|pagar|spei|adeudo|colegiatura/.test(p)) {
    botones.push({ label: "Ver Mis Finanzas", icon: "wallet", tipo: "finanzas", primary: false });
  }
  if (ag.includes("control escolar") && /constancia|kardex/.test(p)) {
    botones.push({ label: "Ir a Constancias", icon: "file-check", tipo: "constancias", primary: true });
  } else if (ag.includes("control escolar") || /calificaci|boleta|materia|promedio/.test(p)) {
    botones.push({ label: "Ver Mis Calificaciones", icon: "file-text", tipo: "calificaciones", primary: true });
  }
  if (ag.includes("servicio social")) {
    botones.push({ label: "Ver Servicio Social", icon: "users", tipo: "servicio", primary: true });
  }
  if (ag.includes("titul")) {
    botones.push({ label: "Ver Titulación", icon: "graduation-cap", tipo: "titulacion", primary: true });
  }
  return botones;
}

function ejecutarAccionContextual(tipo) {
  if (tipo === "pagar") {
    cambiarVista("view-finanzas");
    const pend = state.resumen && state.resumen.pagos.find((x) => x.estado !== "PAGADO_CONCILIADO" && x.estado !== "CUBIERTO_POR_BECA");
    if (pend) abrirModalPago(pend);
  } else if (tipo === "finanzas") {
    cambiarVista("view-finanzas");
  } else if (tipo === "calificaciones") {
    cambiarVista("view-calificaciones");
  } else if (tipo === "constancias") {
    cambiarVista("view-constancias");
  } else if (tipo === "servicio") {
    cambiarVista("view-constancias");
    if (state.resumen && state.resumen.servicio_social) abrirModalServicioSocial("reportar_horas");
  } else if (tipo === "titulacion") {
    cambiarVista("view-constancias");
    if (state.resumen && state.resumen.titulacion) abrirModalTitulacion();
  }
}

function etiquetaRutaChat(ruta) {
  if (!ruta) return null;
  const r = String(ruta).toLowerCase();
  if (r === "determinista") return { texto: "Determinista · Cero alucinaciones", cls: "" };
  if (r === "ia_local") return { texto: "IA local · Bonsai", cls: "is-ia" };
  if (r === "fallback") return { texto: "Respaldo seguro", cls: "" };
  return { texto: String(ruta), cls: "" };
}

function formatearLatenciaChat(ms) {
  if (ms === null || ms === undefined || Number.isNaN(Number(ms))) return "";
  const val = Number(ms);
  if (val < 1000) return `${Math.round(val)} ms`;
  return `${(val / 1000).toFixed(1)} s`;
}

function agregarBurbuja(clase, quien, texto, acciones = [], comprobantePdfUrl = null, fuentes = null, meta = null) {
  const box = $("chat-messages");
  const div = document.createElement("div");
  div.className = `bubble ${clase}`;

  if (clase === "assistant") {
    const agenteNombre = (meta && meta.agente) || quien || "Asistente Universitario";
    const rutaInfo = etiquetaRutaChat(meta && meta.ruta);
    const latTxt = formatearLatenciaChat(meta && meta.latencia_ms);
    const traza = Array.isArray(meta && meta.traza) && meta.traza.length > 0 ? meta.traza : null;
    const fuentesList = Array.isArray(fuentes) ? fuentes.filter(Boolean) : [];

    const metaRow = document.createElement("div");
    metaRow.className = "chat-msg-meta";
    metaRow.innerHTML = `
      <span class="chat-agent-chip">${iconSvg("bot")} ${escapeHtml(agenteNombre)}</span>
      ${rutaInfo ? `<span class="chat-route-chip ${rutaInfo.cls}">${escapeHtml(rutaInfo.texto)}</span>` : ""}
      ${latTxt ? `<span class="chat-latency-chip">${escapeHtml(latTxt)}</span>` : ""}
    `;
    div.appendChild(metaRow);

    const bodyEl = document.createElement("div");
    bodyEl.innerHTML = escapeHtml(texto).replace(/\n/g, "<br>");
    div.appendChild(bodyEl);

    const pasosTraza = traza
      ? traza
      : (fuentesList.length > 0 || (meta && meta.agente))
        ? [
            `Coordinador enrutó la consulta al agente ${agenteNombre}`,
            ...(fuentesList.length > 0 ? [`Herramientas / fuentes consultadas: ${fuentesList.join(", ")}`] : []),
            "Validación de datos reales del expediente completada",
          ]
        : null;

    if (pasosTraza && pasosTraza.length > 0) {
      const det = document.createElement("details");
      det.className = "chat-trace-details";
      det.innerHTML = `
        <summary>${iconSvg("chevron-down")} ¿Cómo lo resolví?</summary>
        <ol class="chat-trace-list">
          ${pasosTraza.map((p) => `<li>${escapeHtml(p)}</li>`).join("")}
        </ol>
        ${fuentesList.length > 0 ? `<div class="chat-fuentes">Fuente: ${escapeHtml(fuentesList.join(", "))}</div>` : ""}
      `;
      div.appendChild(det);
    } else if (fuentesList.length > 0) {
      const fEl = document.createElement("div");
      fEl.className = "chat-fuentes";
      fEl.textContent = `Fuente: ${fuentesList.join(", ")}`;
      div.appendChild(fEl);
    }
  } else {
    div.innerHTML = `<div class="bubble-who">${escapeHtml(quien)}</div><div>${escapeHtml(texto).replace(/\n/g, "<br>")}</div>`;
  }

  if ((acciones && acciones.length > 0) || comprobantePdfUrl) {
    const row = document.createElement("div");
    row.className = "chat-action-row";
    if (comprobantePdfUrl) {
      const btnPdf = document.createElement("button");
      btnPdf.type = "button";
      btnPdf.className = "chat-action-btn";
      btnPdf.innerHTML = `${iconSvg("download")} Descargar Reporte (PDF)`;
      btnPdf.addEventListener("click", () => descargarArchivo(comprobantePdfUrl));
      row.appendChild(btnPdf);
    }
    for (const acc of acciones || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = acc.primary && !comprobantePdfUrl ? "chat-action-btn" : "chat-action-btn secondary";
      btn.innerHTML = `${acc.icon ? `${iconSvg(acc.icon)} ` : ""}${escapeHtml(acc.label)}`;
      btn.addEventListener("click", () => ejecutarAccionContextual(acc.tipo));
      row.appendChild(btn);
    }
    div.appendChild(row);
  }

  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
  return div;
}

function crearBurbujaPensando() {
  const box = $("chat-messages");
  const div = document.createElement("div");
  div.className = "bubble assistant chat-thinking-bubble";
  div.innerHTML = `
    <div class="chat-thinking-head">
      ${iconSvg("sparkles")}
      <span>Pensando</span>
      <span class="thinking-dots" aria-hidden="true"><span></span><span></span><span></span></span>
    </div>
    <ul class="chat-thinking-steps"></ul>
    <div class="chat-stream-text" style="display:none;"></div>
  `;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;

  const listEl = div.querySelector(".chat-thinking-steps");
  const streamEl = div.querySelector(".chat-stream-text");
  const pasos = [];
  let tienePasosServidor = false;

  const renderPasos = () => {
    listEl.innerHTML = pasos
      .map((txt, idx) => {
        const done = idx < pasos.length - 1;
        return `<li class="chat-thinking-step ${done ? "is-done" : "is-active"}">${iconSvg(done ? "check" : "cpu")} <span>${escapeHtml(txt)}</span></li>`;
      })
      .join("");
    box.scrollTop = box.scrollHeight;
  };

  return {
    el: div,
    addPaso(texto, fromServer = false) {
      if (!texto) return;
      if (fromServer && !tienePasosServidor) {
        tienePasosServidor = true;
        pasos.length = 0;
      }
      if (!fromServer && tienePasosServidor) return;
      if (pasos[pasos.length - 1] !== texto) {
        pasos.push(texto);
        renderPasos();
      }
    },
    setStreamText(txt) {
      if (!txt) return;
      streamEl.style.display = "block";
      streamEl.innerHTML = escapeHtml(txt).replace(/\n/g, "<br>");
      box.scrollTop = box.scrollHeight;
    },
    getPasos() {
      return [...pasos];
    },
    remove() {
      div.remove();
    },
  };
}

async function intentarChatStream(payload, thinkingUI) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  let resp;
  try {
    resp = await fetch("/api/chat/stream", {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
  } catch (_) {
    return { fallback: true };
  }

  if (resp.status === 401) {
    limpiarSesionLocal();
    mostrarPantallaLogin("Tu sesión expiró. Inicia sesión de nuevo.");
    throw new Error("Sesión expirada");
  }
  if (!resp.ok) {
    if ([404, 405, 501].includes(resp.status)) return { fallback: true };
    const errData = await resp.json().catch(() => ({}));
    throw new Error(errData.detail || `Error HTTP ${resp.status}`);
  }

  const ctype = (resp.headers.get("content-type") || "").toLowerCase();
  if (ctype.includes("application/json")) {
    const data = await resp.json();
    return { done: true, data };
  }
  if (!ctype.includes("text/event-stream") || !resp.body) {
    return { fallback: true };
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let textoAcumulado = "";
  let finData = null;

  const procesarBloque = (rawBlock) => {
    const lines = rawBlock.split(/\r?\n/);
    let eventName = "message";
    const dataLines = [];
    for (const line of lines) {
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) return;
    const rawData = dataLines.join("\n");
    let parsed = rawData;
    try { parsed = JSON.parse(rawData); } catch (_) {}

    if (eventName === "paso") {
      const pasoTxt = typeof parsed === "string" ? parsed : (parsed.paso || parsed.texto || parsed.mensaje || parsed.step || "");
      thinkingUI.addPaso(pasoTxt, true);
    } else if (eventName === "token") {
      const tok = typeof parsed === "string" ? parsed : (parsed.token ?? parsed.delta ?? parsed.texto ?? "");
      textoAcumulado += tok;
      thinkingUI.setStreamText(textoAcumulado);
    } else if (eventName === "fin") {
      finData = typeof parsed === "object" && parsed !== null ? parsed : { respuesta: String(parsed || textoAcumulado) };
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (part.trim()) procesarBloque(part);
    }
  }
  if (buffer.trim()) procesarBloque(buffer);

  if (finData) {
    if (!finData.respuesta && textoAcumulado) finData.respuesta = textoAcumulado;
    if (!Array.isArray(finData.traza) || !finData.traza.length) {
      const p = thinkingUI.getPasos();
      if (p.length) finData.traza = p;
    }
    return { done: true, data: finData };
  }
  if (textoAcumulado) {
    return {
      done: true,
      data: {
        respuesta: textoAcumulado,
        traza: thinkingUI.getPasos(),
      },
    };
  }
  return { fallback: true };
}

async function enviarPreguntaAsistente(pregunta) {
  const btn = $("btn-send-chat");
  const quickBtns = document.querySelectorAll(".quick-ask-btn");
  const modelo = $("select-modelo-chat").value;
  agregarBurbuja("user", "Tú", pregunta);
  const thinkingUI = crearBurbujaPensando();
  thinkingUI.addPaso("Coordinador analiza la pregunta");
  const timerPaso2 = setTimeout(() => thinkingUI.addPaso("Consultando agente especialista y expediente"), 420);
  const timerPaso3 = setTimeout(() => thinkingUI.addPaso("Validación anti-alucinación en curso"), 1050);

  btn.disabled = true;
  btn.textContent = "Consultando...";
  quickBtns.forEach((b) => { b.disabled = true; });
  const t0 = performance.now();
  try {
    const payload = {
      matricula: state.matricula,
      mensaje: pregunta,
      modelo,
      agente: "auto",
    };

    let res = null;
    const streamRes = await intentarChatStream(payload, thinkingUI);
    if (streamRes && streamRes.done) {
      res = streamRes.data;
    } else {
      res = await apiFetch("/api/agentes/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }

    clearTimeout(timerPaso2);
    clearTimeout(timerPaso3);
    thinkingUI.remove();

    const agenteFinal = res.agente || res.agente_usado || "Asistente Universitario";
    const latenciaFinal = res.latencia_ms ?? res.tiempo_ms ?? Math.round(performance.now() - t0);
    const acciones = detectarAccionesChat(pregunta, agenteFinal, res.accion_pendiente);
    agregarBurbuja(
      "assistant",
      agenteFinal,
      res.respuesta || "",
      acciones,
      res.comprobante_pdf_url,
      res.fuentes,
      {
        agente: agenteFinal,
        ruta: res.ruta || null,
        traza: Array.isArray(res.traza) ? res.traza : null,
        latencia_ms: latenciaFinal,
      }
    );
    await cargarResumen();
  } catch (err) {
    clearTimeout(timerPaso2);
    clearTimeout(timerPaso3);
    thinkingUI.remove();
    agregarBurbuja("assistant", "Asistente Universitario", err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Enviar";
    quickBtns.forEach((b) => { b.disabled = false; });
  }
}

/** Conserva el alumno en foco tras recargar o auto-refrescar. */
function matriculaInicialParaSesion(usuario) {
  if (usuario && usuario.es_personal) {
    const guardada = sessionStorage.getItem(FOCUS_KEY);
    if (guardada) return guardada;
  }
  return (usuario && usuario.matricula) || "";
}

async function seleccionarAlumno(nuevaMatricula) {
  if (!isStaff() || !nuevaMatricula || nuevaMatricula === state.matricula) return;
  const seq = ++state.requestSeq;
  state.matricula = nuevaMatricula;
  sessionStorage.setItem(FOCUS_KEY, nuevaMatricula);
  state.cuatriSeleccionado = null;
  if ($("select-alumno-drawer")) $("select-alumno-drawer").value = nuevaMatricula;
  document.querySelectorAll(".account-pill[data-matricula]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.matricula === nuevaMatricula);
  });
  const chatBox = $("chat-messages");
  if (chatBox) {
    chatBox.innerHTML = `<div class="bubble assistant"><div class="chat-msg-meta"><span class="chat-agent-chip">${iconSvg("sparkles")} Coordinador UniFlow</span></div><span id="chat-saludo">Cargando expediente...</span></div>`;
  }
  try {
    await cargarResumen(seq);
  } catch (err) {
    console.error(err);
  }
}

async function cargarMonitorCoordinacion() {
  if (!isStaff() || !$("coord-monitor")) return;
  try {
    const data = await apiFetch(`/api/coordinacion/monitor?matricula=${encodeURIComponent(state.matricula)}`);
    state.coordData = data;
    renderMonitorCoordinacion(data);
  } catch (err) {
    console.error("Error al sincronizar monitor de coordinación:", err);
  }
}

function renderMonitorCoordinacion(data) {
  if (!data || !$("coord-monitor") || !isStaff()) return;
  const syncEl = $("coord-last-sync");
  if (syncEl) syncEl.textContent = data.hora_servidor || "--:--:--";

  const act = data.alumno_activo || {};
  const al = act.alumno || {};
  const focusBadge = $("coord-focus-badge");
  if (focusBadge) {
    focusBadge.textContent = `${al.matricula || state.matricula} · ${al.nombre || ""}`;
  }

  const ss = act.servicio_social || {};
  const rp = act.resumen_pagos || {};
  const ultPago = act.ultimo_pago_conciliado || null;
  const tit = act.titulacion || {};
  const pdfs = act.pdfs || {};
  const consts = act.constancias || [];
  const filtro = state.coordFiltro || "todos";

  const cards = [];
  if (filtro === "todos" || filtro === "servicio") {
    const hrs = Number(ss.horas_acumuladas || 0);
    const pend = Number(ss.horas_pendientes_validacion || 0);
    const req = Number(ss.horas_requeridas || 480);
    const pct = Math.min(100, Math.round((hrs / (req || 480)) * 100));
    const ssOk = ss.estado === "LIBERADO_DIGITAL";
    cards.push(`
      <div class="coord-card ${ssOk ? "ok" : ""}">
        <div class="coord-card-title">${iconSvg("users")} Depto. Servicio Social</div>
        <div><strong>Estatus:</strong> ${escapeHtml(etiquetaEstado(ss.estado || "EN_PROCESO"))}</div>
        <div><strong>Validadas:</strong> ${hrs} / ${req} h (${pct}%) · Pend: ${pend} h</div>
        <div class="coord-progress-track"><div class="coord-progress-fill" style="width:${pct}%"></div></div>
        <div><strong>Folio:</strong> ${escapeHtml(ss.folio_liberacion || "Pendiente de liberación")}</div>
        <button class="coord-pdf-link btn-coord-dl" data-url="${escapeHtml(pdfs.servicio_social || "")}" type="button">${iconSvg("file-text")} Ver PDF Servicio Social</button>
      </div>
    `);
  }

  if (filtro === "todos" || filtro === "finanzas") {
    const adeudoNetoCoord = adeudoNetoResumen(rp);
    const finOk = adeudoNetoCoord <= 0;
    cards.push(`
      <div class="coord-card ${finOk ? "ok" : ""}">
        <div class="coord-card-title">${iconSvg("dollar")} Caja y Finanzas (SPEI)</div>
        <div><strong>Conciliados:</strong> ${Number(rp.conciliados || 0)} de ${Number(rp.total_cuatrimestres || 0)} cuatris</div>
        <div><strong>Adeudo neto:</strong> $${adeudoNetoCoord.toLocaleString("es-MX")} MXN</div>
        <div><strong>Último folio del banco:</strong> ${escapeHtml(ultPago?.clave_rastreo_cep || "Sin folio")}</div>
        <button class="coord-pdf-link btn-coord-dl" data-url="${escapeHtml(act.ultimo_pago_pdf_url || "")}" type="button">${iconSvg("file-text")} ${finOk ? "Ver Recibo SPEI" : "Ver Estado de Cuenta"}</button>
      </div>
    `);
  }

  if (filtro === "todos" || filtro === "titulacion") {
    const titOk = tit.estado === "TITULACION_APROBADA_SIN_COBRO_EXTRA";
    cards.push(`
      <div class="coord-card ${titOk ? "ok" : ""}">
        <div class="coord-card-title">${iconSvg("graduation-cap")} Titulación y Constancias</div>
        <div><strong>Titulación:</strong> ${escapeHtml(etiquetaEstado(tit.estado || "PENDIENTE_REQUISITOS"))}</div>
        <div><strong>Créditos reales:</strong> ${al.creditos_aprobados || 0}/${al.creditos_totales || 320}</div>
        <div><strong>Constancias emitidas:</strong> ${consts.length}</div>
        <div style="display:flex;gap:6px;margin-top:auto;">
          ${titOk ? `<button class="coord-pdf-link btn-coord-dl" style="flex:1;" data-url="${escapeHtml(pdfs.titulacion || "")}" type="button">${iconSvg("file-text")} Acta</button>` : `<span class="small-muted" style="flex:1;">Sin acta aún</span>`}
          ${consts.length > 0 ? `<button class="coord-pdf-link btn-coord-dl" style="flex:1;" data-url="${escapeHtml(pdfs.constancia || "")}" type="button">${iconSvg("file-text")} Const.</button>` : ""}
        </div>
      </div>
    `);
  }

  const deptoWrap = $("coord-depto-cards");
  if (deptoWrap) {
    deptoWrap.style.gridTemplateColumns = cards.length === 1 ? "1fr" : "";
    deptoWrap.innerHTML = cards.join("");
    deptoWrap.querySelectorAll(".btn-coord-dl").forEach((btn) => {
      btn.addEventListener("click", () => descargarArchivo(btn.dataset.url));
    });
  }

  const eventos = data.bandeja_tiempo_real || [];
  const feedEl = $("coord-live-feed");
  if (feedEl) {
    const filtrados = eventos.filter((ev) => {
      if (filtro === "todos") return true;
      if (filtro === "titulacion") {
        return ev.area_key === "titulacion" || ev.area_key === "constancias" || ev.area_key === "control";
      }
      return ev.area_key === filtro;
    });
    if (filtrados.length === 0) {
      feedEl.innerHTML = `<div class="small-muted">Sin movimientos registrados aún en esta área.</div>`;
    } else {
      feedEl.innerHTML = filtrados
        .slice(0, 8)
        .map(
          (ev) => `
            <div class="coord-feed-item">
              <div>
                <div>
                  <span class="coord-depto-pill">${escapeHtml(ev.departamento)}</span>
                  <strong>${escapeHtml(ev.nombre_alumno)}</strong> (${escapeHtml(ev.matricula)})
                </div>
                <div style="margin-top:3px;">${escapeHtml(ev.detalle)}</div>
                <div class="small-muted" style="margin-top:2px;">${escapeHtml(ev.timestamp)} · Actor: ${escapeHtml(ev.actor_usuario || "sistema")} (${escapeHtml(ev.actor_rol || "sistema")})</div>
              </div>
            </div>
          `
        )
        .join("");
    }
  }

  const tableEl = $("coord-tabla-alumnos");
  if (tableEl) {
    const filas = (data.todos_alumnos || [])
      .map((item) => {
        const activo = item.matricula === data.matricula_foco ? "coord-row-active" : "";
        const adeudo = Number(item.adeudo_total_neto ?? item.adeudo_total ?? 0);
        const pagoBadge =
          adeudo <= 0
            ? `<span class="pill-ok">${iconSvg("check")} Pagado (${item.pagos_saldados ?? item.pagos_conciliados}/${item.pagos_totales})</span>`
            : `<span class="pill-pending">$${adeudo.toLocaleString("es-MX")} Pendiente</span>`;
        return `
          <tr class="coord-row-btn ${activo}" data-coord-mat="${escapeHtml(item.matricula)}">
            <td><strong>${escapeHtml(item.nombre)}</strong><br><span class="small-muted">${escapeHtml(item.matricula)} · ${escapeHtml(item.estado_academico || "ACTIVO")}</span></td>
            <td>${pagoBadge}</td>
            <td>${item.horas_servicio}/${item.horas_requeridas} h</td>
            <td>${escapeHtml(etiquetaEstado(item.titulacion_estado))}<br><span class="small-muted">Docs falt.: ${Number(item.documentos_faltantes || 0)}</span></td>
          </tr>
        `;
      })
      .join("");
    tableEl.innerHTML = `
      <table class="coord-table">
        <thead>
          <tr><th>Alumno</th><th>Pagos</th><th>Serv. Social</th><th>Titulación / Docs</th></tr>
        </thead>
        <tbody>${filas}</tbody>
      </table>
    `;
    tableEl.querySelectorAll("tr[data-coord-mat]").forEach((tr) => {
      tr.addEventListener("click", () => seleccionarAlumno(tr.dataset.coordMat));
    });
  }
}

function renderMonitorDocente(res) {
  const al = res.alumno || {};
  if ($("coord-focus-badge")) {
    $("coord-focus-badge").textContent = `${al.matricula || state.matricula} · ${al.nombre || ""}`;
  }
  const deptoWrap = $("coord-depto-cards");
  if (deptoWrap) {
    deptoWrap.style.gridTemplateColumns = "1fr";
    deptoWrap.innerHTML = `
      <div class="coord-card">
        <div class="coord-card-title">${iconSvg("user")} Panel Docente · Captura de Calificaciones</div>
        <div><strong>Alumno en foco:</strong> ${escapeHtml(al.nombre || "")} (${escapeHtml(al.matricula || "")})</div>
        <div><strong>Cuatrimestre actual:</strong> ${Number(al.cuatrimestre_actual || 1)}° · <strong>Créditos:</strong> ${Number(al.creditos_aprobados || 0)}/${Number(al.creditos_totales || 320)}</div>
      </div>
    `;
  }
  const tableEl = $("coord-tabla-alumnos");
  const lista = state.alumnosLista || [];
  if (tableEl && lista.length) {
    tableEl.innerHTML = `
      <table class="coord-table">
        <thead><tr><th>Alumno</th><th>Carrera</th><th>Cuatri</th></tr></thead>
        <tbody>${lista
          .map(
            (a) => `<tr class="coord-row-btn ${a.matricula === state.matricula ? "coord-row-active" : ""}" data-coord-mat="${escapeHtml(a.matricula)}">
              <td><strong>${escapeHtml(a.nombre)}</strong><br><span class="small-muted">${escapeHtml(a.matricula)}</span></td>
              <td>${escapeHtml(a.carrera)}</td>
              <td>${Number(a.cuatrimestre_actual)}°</td>
            </tr>`
          )
          .join("")}</tbody>
      </table>
    `;
    tableEl.querySelectorAll("tr[data-coord-mat]").forEach((tr) => {
      tr.addEventListener("click", () => seleccionarAlumno(tr.dataset.coordMat));
    });
  }
}

function renderDocentePanel(res) {
  const wrap = $("coord-docente-panel");
  if (!wrap) return;
  if (!isDocenteOrAcademico()) {
    wrap.innerHTML = "";
    return;
  }
  const cuatriDefault = Number(res.alumno?.cuatrimestre_actual || 1);
  wrap.innerHTML = `
    <div class="coord-card">
      <div class="coord-card-title">${iconSvg("file-text")} Captura Académica (${escapeHtml(state.matricula)})</div>
      <form id="form-docente-captura" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">
        <input id="doc-cuatri" type="number" min="1" max="12" value="${cuatriDefault}" style="width:58px;padding:5px;border:1px solid #cbd5e1;border-radius:6px;font-size:0.74rem;" required />
        <input id="doc-clave" type="text" placeholder="Clave (ej. MAT-901)" style="width:110px;padding:5px;border:1px solid #cbd5e1;border-radius:6px;font-size:0.74rem;" required />
        <input id="doc-calif" type="number" step="0.1" min="0" max="10" value="8.5" style="width:68px;padding:5px;border:1px solid #cbd5e1;border-radius:6px;font-size:0.74rem;" required />
        <button class="navy-pill-btn" style="padding:5px 10px;font-size:0.72rem;" type="submit">Guardar Calificación</button>
        ${
          isControlOrAdmin()
            ? `<button id="btn-cerrar-acta-cuatri" class="outline-pill-btn" style="padding:5px 10px;font-size:0.72rem;" type="button">${iconSvg("lock")} Cerrar acta ${cuatriDefault}°</button>
               <button id="btn-reabrir-acta-cuatri" class="outline-pill-btn" style="padding:5px 10px;font-size:0.72rem;" type="button">${iconSvg("unlock")} Reabrir acta</button>`
            : ""
        }
      </form>
    </div>
  `;
  $("form-docente-captura")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/calificaciones/capturar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: state.matricula,
          cuatrimestre: Number($("doc-cuatri").value),
          clave_materia: $("doc-clave").value.trim(),
          calificacion: Number($("doc-calif").value),
        }),
      });
      await cargarResumen();
    } catch (err) {
      manejarError(err);
    }
  });
  $("btn-cerrar-acta-cuatri")?.addEventListener("click", async () => {
    try {
      await apiFetch("/api/actas/cerrar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: state.matricula,
          cuatrimestre: Number($("doc-cuatri").value),
        }),
      });
      await cargarResumen();
    } catch (err) {
      manejarError(err);
    }
  });
  $("btn-reabrir-acta-cuatri")?.addEventListener("click", () => {
    const cuatriTarget = Number($("doc-cuatri").value || cuatriDefault);
    abrirModal(
      `Reabrir acta del ${cuatriTarget}° cuatrimestre`,
      `<form id="form-reabrir-cuatri-modal" style="display:flex;flex-direction:column;gap:8px;">
         <p class="small-muted">Motivo institucional para reabrir el acta del ${cuatriTarget}° cuatrimestre de <strong>${escapeHtml(state.matricula)}</strong>:</p>
         <input id="inp-reabrir-cuatri-motivo" type="text" minlength="5" maxlength="300" placeholder="Ej. Revisión ordinaria autorizada por coordinación" required style="padding:7px;border:1px solid #cbd5e1;border-radius:8px;" />
         <button class="navy-pill-btn" type="submit">${iconSvg("unlock")} Confirmar reapertura</button>
       </form>`
    );
    $("form-reabrir-cuatri-modal")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/actas/reabrir", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            matricula: state.matricula,
            cuatrimestre: cuatriTarget,
            motivo: $("inp-reabrir-cuatri-motivo").value.trim(),
          }),
        });
        cerrarModal();
        mostrarToast("Acta reabierta correctamente.", "ok");
        await cargarResumen();
      } catch (err) {
        manejarError(err);
      }
    });
  });
}

async function renderReportesPanel() {
  const wrap = $("coord-reportes-panel");
  if (!wrap) return;
  if (!isAdminStaff()) {
    wrap.innerHTML = "";
    return;
  }
  let cortes = [];
  let adeudosTot = 0;
  try {
    const ad = await apiFetch("/api/reportes/adeudos");
    adeudosTot = Number(ad.total_adeudo_mxn || 0);
    if (isFinanzasOrAdmin()) {
      const cData = await apiFetch("/api/cortes-caja");
      cortes = cData.cortes || [];
    }
  } catch (_) {}

  wrap.innerHTML = `
    <div class="coord-card">
      <div class="coord-card-title">${iconSvg("bar-chart")} Reportes y Cortes de Caja</div>
      <div class="small-muted" style="margin-bottom:6px;">Cartera vencida/pendiente total: <strong>$${adeudosTot.toLocaleString("es-MX")} MXN</strong></div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button id="btn-rep-adeudos-csv" class="outline-pill-btn" style="padding:5px 10px;font-size:0.72rem;" type="button">${iconSvg("download")} Adeudos CSV</button>
        ${
          isFinanzasOrAdmin()
            ? `<button id="btn-rep-ingresos-csv" class="outline-pill-btn" style="padding:5px 10px;font-size:0.72rem;" type="button">${iconSvg("download")} Ingresos CSV</button>
               <button id="btn-generar-corte" class="navy-pill-btn" style="padding:5px 10px;font-size:0.72rem;" type="button">${iconSvg("banknote")} Generar Corte de Caja</button>`
            : ""
        }
      </div>
      ${
        cortes.length
          ? `<div class="small-muted" style="margin-top:8px;">
              Últimos cortes: ${cortes
                .slice(0, 3)
                .map(
                  (c) => `<div style="margin-top:3px;"><strong>Corte #${Number(c.id)} · ${escapeHtml(c.fecha_corte)}</strong> · $${Number(c.total_ingresos_mxn || 0).toLocaleString("es-MX")} MXN (${c.total_operaciones} ops) <button class="outline-pill-btn btn-dl-corte-csv" data-id="${Number(c.id)}" style="padding:2px 6px;font-size:0.68rem;" type="button">CSV</button></div>`
                )
                .join("")}
            </div>`
          : ""
      }
    </div>
  `;

  $("btn-rep-adeudos-csv")?.addEventListener("click", () => {
    descargarArchivo("/api/reportes/adeudos?formato=csv", "reporte_adeudos.csv");
  });
  $("btn-rep-ingresos-csv")?.addEventListener("click", () => {
    descargarArchivo("/api/reportes/ingresos?formato=csv", "reporte_ingresos.csv");
  });
  $("btn-generar-corte")?.addEventListener("click", async () => {
    try {
      await apiFetch("/api/cortes-caja/generar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ incluir_historico: true, observaciones: "Corte generado desde monitor" }),
      });
      await renderReportesPanel();
    } catch (err) {
      manejarError(err);
    }
  });
  wrap.querySelectorAll(".btn-dl-corte-csv").forEach((btn) => {
    btn.addEventListener("click", () => {
      descargarArchivo(`/api/cortes-caja/${Number(btn.dataset.id)}/csv`, `corte_${btn.dataset.id}.csv`);
    });
  });
}

async function renderBitacoraGlobalPanel() {
  const wrap = $("coord-bitacora-panel");
  if (!wrap) return;
  if (!isControlOrAdmin()) {
    wrap.innerHTML = "";
    return;
  }
  const matVal = $("bitacora-filter-mat")?.value.trim() || "";
  const rolVal = $("bitacora-filter-rol")?.value.trim() || "";
  const params = new URLSearchParams({ limit: "25" });
  if (matVal) params.set("matricula", matVal);
  if (rolVal) params.set("actor_rol", rolVal);

  let data = { total: 0, registros: [] };
  try {
    data = await apiFetch(`/api/bitacora?${params.toString()}`);
  } catch (_) {}

  const regs = Array.isArray(data.registros) ? data.registros : [];
  wrap.innerHTML = `
    <div class="coord-card">
      <div class="coord-card-title">${iconSvg("clipboard")} Visor Global de Bitácora (${Number(data.total || 0)} eventos)</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">
        <input id="bitacora-filter-mat" type="text" value="${escapeHtml(matVal)}" placeholder="Filtrar matrícula..." style="flex:1;min-width:110px;padding:4px 8px;border:1px solid #cbd5e1;border-radius:8px;font-size:0.74rem;" />
        <select id="bitacora-filter-rol" style="padding:4px 8px;border:1px solid #cbd5e1;border-radius:8px;font-size:0.74rem;">
          <option value="">Todos los roles</option>
          <option value="alumno"${rolVal === "alumno" ? " selected" : ""}>alumno</option>
          <option value="control_escolar"${rolVal === "control_escolar" ? " selected" : ""}>control_escolar</option>
          <option value="finanzas"${rolVal === "finanzas" ? " selected" : ""}>finanzas</option>
          <option value="docente"${rolVal === "docente" ? " selected" : ""}>docente</option>
          <option value="coordinacion"${rolVal === "coordinacion" ? " selected" : ""}>coordinacion</option>
          <option value="admin"${rolVal === "admin" ? " selected" : ""}>admin</option>
        </select>
        <button id="btn-bitacora-filtrar" class="outline-pill-btn" style="padding:4px 10px;font-size:0.72rem;" type="button">Filtrar</button>
      </div>
      ${
        regs.length
          ? `<div style="max-height:220px;overflow:auto;">
              <table class="coord-table">
                <thead><tr><th>Fecha / Sesión</th><th>Matrícula / Actor</th><th>Acción</th></tr></thead>
                <tbody>
                  ${regs
                    .map(
                      (r) => `
                        <tr>
                          <td><span class="small-muted">${escapeHtml(r.timestamp || "")}</span><br><span class="small-muted">${escapeHtml(r.sesion_id || "—")}</span></td>
                          <td><strong>${escapeHtml(r.matricula || "")}</strong><br><span class="small-muted">${escapeHtml(r.actor_usuario || "sistema")} (${escapeHtml(r.actor_rol || "sistema")})</span></td>
                          <td><strong>${escapeHtml(r.herramienta_usada || "")}</strong><br><span class="small-muted">${escapeHtml((r.detalle || "").slice(0, 90))}</span></td>
                        </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
          : `<div class="small-muted">Sin registros para los filtros seleccionados.</div>`
      }
    </div>
  `;
  $("btn-bitacora-filtrar")?.addEventListener("click", () => {
    renderBitacoraGlobalPanel();
  });
}

async function cargarExploradorBD(tabla = state.dbTabla || "alumnos", sqlQuery = "") {
  if (!isAdminOrCoord() || !$("coord-db-panel")) return;
  state.dbTabla = tabla;
  state.dbSql = sqlQuery || "";
  const params = new URLSearchParams({ tabla });
  if (sqlQuery && sqlQuery.trim()) params.set("sql", sqlQuery.trim());
  try {
    const data = await apiFetch(`/api/db/explorer?${params.toString()}`);
    renderExploradorBD(data);
  } catch (err) {
    if ($("db-result-info")) {
      $("db-result-info").textContent = `Error al consultar la base de datos: ${err.message}`;
    }
  }
}

function renderExploradorBD(data) {
  if (!data || !$("coord-db-panel")) return;
  const metaEl = $("db-meta-info");
  if (metaEl) {
    metaEl.textContent = `${data.archivo_bd} · ${data.tamano_kb} KB · Modo ${String(data.journal_mode || "").toUpperCase()}`;
  }

  const tablesWrap = $("db-tables-list");
  if (tablesWrap) {
    tablesWrap.innerHTML = (data.tablas || [])
      .map(
        (t) =>
          `<button type="button" class="db-table-pill ${!state.dbSql && t.nombre === data.tabla_activa ? "active" : ""}" data-db-table="${escapeHtml(t.nombre)}">${escapeHtml(t.nombre)} (${t.registros})</button>`
      )
      .join("");
    tablesWrap.querySelectorAll(".db-table-pill").forEach((btn) => {
      btn.addEventListener("click", () => cargarExploradorBD(btn.dataset.dbTable, ""));
    });
  }

  const sqlRes = data.sql_resultado;
  const infoEl = $("db-result-info");
  const gridEl = $("db-table-grid");
  let cols = data.columnas || [];
  let rows = data.filas || [];

  if (sqlRes) {
    if (!sqlRes.ok) {
      if (infoEl) infoEl.innerHTML = `<span style="color:#b91c1c;font-weight:700;">Error SQL: ${escapeHtml(sqlRes.error)}</span>`;
      if (gridEl) gridEl.innerHTML = `<div class="small-muted" style="padding:10px;">Corrige la consulta SELECT e intenta de nuevo.</div>`;
      return;
    }
    cols = sqlRes.columnas || [];
    rows = sqlRes.filas || [];
    if (infoEl) infoEl.textContent = `Resultado SQL SELECT: ${rows.length} fila(s).`;
  } else if (infoEl) {
    infoEl.textContent = `Tabla '${data.tabla_activa}': mostrando ${rows.length} registro(s).`;
  }

  const esTablaPagos =
    (!sqlRes && data.tabla_activa === "pagos_cuatrimestres") ||
    (cols.includes("matricula") && cols.includes("cuatrimestre") && cols.includes("clabe_dinamica_spei") && cols.includes("estado"));
  if (gridEl) {
    if (cols.length === 0) {
      gridEl.innerHTML = `<div class="small-muted" style="padding:10px;">Sin columnas que mostrar.</div>`;
      return;
    }
    const headers = cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("") + (esTablaPagos ? "<th>Acción BD</th>" : "");
    const bodyRows = rows.length
      ? rows
          .map((row) => {
            const cells = cols
              .map((c) => {
                const v = row[c];
                return `<td>${v === null || v === undefined ? '<span class="small-muted">NULL</span>' : escapeHtml(String(v))}</td>`;
              })
              .join("");
            let actionCell = "";
            if (esTablaPagos) {
              const pagado = row.estado === "PAGADO_CONCILIADO" || row.estado === "CUBIERTO_POR_BECA";
              const nextEstado = pagado ? "PENDIENTE" : "PAGADO_CONCILIADO";
              actionCell = `<td><button type="button" class="db-toggle-btn" data-toggle-mat="${escapeHtml(row.matricula)}" data-toggle-cuatri="${escapeHtml(row.cuatrimestre)}" data-toggle-next="${nextEstado}">${pagado ? "Marcar Pendiente" : "Registrar Ventanilla"}</button></td>`;
            }
            return `<tr>${cells}${actionCell}</tr>`;
          })
          .join("")
      : `<tr><td colspan="${cols.length + (esTablaPagos ? 1 : 0)}" class="small-muted">Tabla vacía.</td></tr>`;

    gridEl.innerHTML = `<table class="coord-table"><thead><tr>${headers}</tr></thead><tbody>${bodyRows}</tbody></table>`;
    if (esTablaPagos) {
      gridEl.querySelectorAll(".db-toggle-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          try {
            await apiFetch("/api/db/pagos/toggle", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                matricula: btn.dataset.toggleMat,
                cuatrimestre: Number(btn.dataset.toggleCuatri),
                estado: btn.dataset.toggleNext,
              }),
            });
            await cargarResumen();
          } catch (err) {
            manejarError(err);
          } finally {
            btn.disabled = false;
          }
        });
      });
    }
  }
}

/* ============================================================================
   PANTALLAS DE PERSONAL · Alta de alumno, Cobrar en caja y Corte del día
   ============================================================================ */

function comprobanteAltaHtml(datos) {
  const nip = escapeHtml(String(datos.nip || ""));
  return `
    <h4>Alumno dado de alta</h4>
    <div class="resultado-detalle">
      <div><strong>${escapeHtml(datos.nombre || "")}</strong> · ${escapeHtml(datos.matricula || "")}</div>
      <div>${escapeHtml(datos.carrera || "")} · ${escapeHtml(String(datos.cuatrimestre || ""))}° cuatrimestre · ${escapeHtml(datos.turno || "")} · ${escapeHtml(datos.plantel || "")}</div>
      <div style="margin-top:10px;">NIP inicial para entregar al alumno:</div>
      <div class="nip-destacado" id="alta-nip-grande">${nip}</div>
    </div>
    <div class="resultado-acciones">
      <button type="button" class="navy-pill-btn btn-touch-lg" id="btn-alta-copiar-nip">Copiar NIP</button>
      <button type="button" class="outline-pill-btn btn-touch-lg" id="btn-alta-imprimir">Imprimir comprobante</button>
    </div>
  `;
}

function imprimirComprobanteAlta(datos) {
  const w = window.open("", "_blank", "width=720,height=900");
  if (!w) {
    mostrarBannerAccion("El navegador bloqueó la ventana de impresión.", "error", { detalle: "Permite las ventanas emergentes o toma una foto de esta pantalla." });
    return;
  }
  const html = `<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Comprobante de alta</title>
    <style>body{font-family:Inter,Arial,sans-serif;padding:32px;color:#0f172a}
    h1{font-size:20px;margin:0 0 4px} .muted{color:#475569;font-size:13px}
    .box{border:2px solid #06525c;border-radius:12px;padding:20px;margin-top:18px}
    .nip{font-size:40px;font-weight:900;letter-spacing:6px;color:#04272c;background:#ebf0ee;padding:12px 18px;border-radius:10px;display:inline-block;margin:10px 0}
    table{width:100%;border-collapse:collapse;font-size:14px} td{padding:6px 0;border-bottom:1px solid #e2e8f0}
    </style></head><body>
    <h1>UniFlow · Sistema Universitario</h1>
    <div class="muted">Comprobante de alta de alumno · ${new Date().toLocaleString("es-MX")}</div>
    <div class="box">
      <table>
        <tr><td><strong>Nombre</strong></td><td>${escapeHtml(datos.nombre || "")}</td></tr>
        <tr><td><strong>Matrícula</strong></td><td>${escapeHtml(datos.matricula || "")}</td></tr>
        <tr><td><strong>Carrera</strong></td><td>${escapeHtml(datos.carrera || "")}</td></tr>
        <tr><td><strong>Cuatrimestre</strong></td><td>${escapeHtml(String(datos.cuatrimestre || ""))}°</td></tr>
        <tr><td><strong>Plantel / Turno</strong></td><td>${escapeHtml(datos.plantel || "")} · ${escapeHtml(datos.turno || "")}</td></tr>
      </table>
      <p style="margin-top:18px;"><strong>NIP inicial (entregar al alumno):</strong></p>
      <div class="nip">${escapeHtml(String(datos.nip || ""))}</div>
      <p class="muted">El alumno debe cambiar su NIP al primer ingreso. Conserve este comprobante.</p>
    </div>
    <script>window.onload=function(){window.print();}<\/script>
    </body></html>`;
  w.document.write(html);
  w.document.close();
}

function initAltaAlumno() {
  const form = $("form-alta-alumno");
  if (!form || form.dataset.bound === "1") return;
  form.dataset.bound = "1";
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const datos = {
      matricula: ($("alta-matricula")?.value || "").trim(),
      nombre: ($("alta-nombre")?.value || "").trim(),
      carrera: ($("alta-carrera")?.value || "").trim(),
      cuatrimestre: Number($("alta-cuatri")?.value || 1),
      plantel: ($("alta-plantel")?.value || "Plantel Central").trim(),
      turno: $("alta-turno")?.value || "MATUTINO",
      nip: ($("alta-nip")?.value || "").trim() || "1234",
    };
    const btn = $("btn-alta-guardar");
    if (btn) { btn.disabled = true; btn.textContent = "Guardando..."; }
    try {
      const resp = await apiFetch("/api/db/alumnos/crear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: datos.matricula,
          nombre: datos.nombre,
          carrera: datos.carrera,
          cuatrimestre_actual: datos.cuatrimestre,
          plantel: datos.plantel,
          turno: datos.turno,
          nip: datos.nip,
        }),
      });
      const alumno = resp.alumno || resp.registro || {};
      datos.nip = resp.nip_inicial || alumno.nip_inicial || datos.nip;
      const cont = $("alta-alumno-resultado");
      if (cont) {
        cont.className = "resultado-persistente is-ok";
        cont.innerHTML = comprobanteAltaHtml({
          ...datos,
          nombre: alumno.nombre || datos.nombre,
          matricula: alumno.matricula || datos.matricula,
          carrera: alumno.carrera || datos.carrera,
          cuatrimestre: alumno.cuatrimestre_actual || datos.cuatrimestre,
          plantel: alumno.plantel || datos.plantel,
          turno: alumno.turno || datos.turno,
        });
        cont.style.display = "block";
        $("btn-alta-copiar-nip")?.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(String(datos.nip));
            mostrarBannerAccion("NIP copiado al portapapeles.", "ok");
          } catch (_) {
            mostrarBannerAccion("No se pudo copiar automáticamente.", "warn", { detalle: "Selecciona el NIP en pantalla y cópialo manualmente." });
          }
        });
        $("btn-alta-imprimir")?.addEventListener("click", () => imprimirComprobanteAlta(datos));
        desplazarDentroDeContenedor(cont);
      }
      mostrarBannerAccion("Alumno dado de alta correctamente.", "ok", { detalle: `Matrícula ${datos.matricula}. Entrega el NIP que aparece en pantalla.` });
      form.reset();
      $("alta-cuatri").value = "1";
      $("alta-plantel").value = "Plantel Central";
      $("alta-nip").value = "1234";
      await cargarAlumnos();
    } catch (err) {
      mostrarResultado("alta-alumno-resultado", "No se pudo dar de alta al alumno", explicarError(err), "error");
      manejarError(err, "No se pudo dar de alta al alumno");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "Guardar alumno"; }
    }
  });
}

function renderCajaAlumnoOpciones(filtro = "") {
  const sel = $("caja-alumno");
  if (!sel) return;
  const texto = filtro.trim().toLowerCase();
  const lista = (state.alumnosLista || []).filter((al) =>
    !texto || `${al.matricula} ${al.nombre} ${al.carrera || ""}`.toLowerCase().includes(texto)
  );
  sel.innerHTML = lista
    .map((al) => `<option value="${escapeHtml(al.matricula)}">${escapeHtml(al.matricula)} — ${escapeHtml(al.nombre)}</option>`)
    .join("");
  if (lista.length) {
    const resultado = $("caja-resultado");
    if (resultado) { resultado.style.display = "none"; resultado.innerHTML = ""; }
    cargarResumenCaja(sel.value);
  } else {
    const resumen = $("caja-resumen");
    if (resumen) {
      resumen.className = "resultado-persistente is-warn";
      resumen.innerHTML = `<h4>Sin resultados</h4><div class="resultado-detalle">No encontramos alumnos con ese nombre o matrícula.</div>`;
      resumen.style.display = "block";
    }
    const wrap = $("caja-form-wrap");
    if (wrap) wrap.style.display = "none";
  }
}

async function cargarCajaAlumnos() {
  const aviso = $("caja-aviso");
  if (aviso) aviso.innerHTML = `<strong>Cobra en ventanilla sin pedir clave bancaria.</strong><p>Busca al alumno, revisa su adeudo neto y elige efectivo, tarjeta o transferencia. Al confirmar se genera un recibo PDF.</p>`;
  if (!state.alumnosLista || !state.alumnosLista.length) {
    try { await cargarAlumnos(); } catch (_) {}
  }
  renderCajaAlumnoOpciones($("caja-buscar")?.value || "");
}

async function cargarResumenCaja(matricula) {
  const resumen = $("caja-resumen");
  const wrap = $("caja-form-wrap");
  if (!matricula) return;
  state.cajaAlumnoActual = null;
  try {
    const res = await apiFetch(`/api/alumnos/${encodeURIComponent(matricula)}/resumen`);
    state.cajaAlumnoActual = res;
    const rp = res.resumen_pagos || {};
    const adeudo = adeudoNetoResumen(rp);
    const pendientes = (res.pagos || []).filter((p) => p.estado !== "PAGADO_CONCILIADO" && p.estado !== "CUBIERTO_POR_BECA");
    const est = res.alumno.estado_academico || "ACTIVO";
    if (resumen) {
      resumen.className = `resultado-persistente ${adeudo <= 0 ? "is-ok" : "is-warn"}`;
      resumen.innerHTML = `
        <h4>${escapeHtml(res.alumno.nombre)} · ${escapeHtml(matricula)}</h4>
        <div class="resultado-detalle">
          ${adeudo > 0 ? `Adeudo neto: <strong>$${adeudo.toLocaleString("es-MX")} MXN</strong> · ${pendientes.length} cargo(s) pendiente(s).` : "Sin adeudos: el alumno está al corriente."}
          <br>Estado académico: <strong>${escapeHtml(etiquetaEstado(est))}</strong>
          ${est === "BAJA_TEMPORAL" ? "<br><em>Puedes cobrar aunque esté de baja temporal; solo la baja definitiva bloquea el cobro.</em>" : ""}
        </div>`;
      resumen.style.display = "block";
    }
    if (wrap) wrap.style.display = adeudo > 0 ? "block" : "none";
    const concepto = $("caja-concepto");
    if (concepto) {
      concepto.innerHTML = pendientes
        .map((p) => `<option value="${Number(p.cuatrimestre)}" data-monto="${montoNetoPago(p)}">${Number(p.cuatrimestre)}° cuatrimestre · ${escapeHtml(p.concepto)} · $${montoNetoPago(p).toLocaleString("es-MX")}</option>`)
        .join("");
      const primero = pendientes[0];
      if (primero && $("caja-monto")) $("caja-monto").value = String(montoNetoPago(primero));
    }
  } catch (err) {
    if (resumen) {
      resumen.className = "resultado-persistente is-error";
      resumen.innerHTML = `<h4>No se pudo cargar el alumno</h4><div class="resultado-detalle">${escapeHtml(explicarError(err))}</div>`;
      resumen.style.display = "block";
    }
    if (wrap) wrap.style.display = "none";
  }
}

async function registrarCobroCaja() {
  const res = state.cajaAlumnoActual;
  const resultado = $("caja-resultado");
  if (!res) return;
  const cuatri = Number($("caja-concepto")?.value || 0);
  const metodo = $("caja-metodo")?.value || "EFECTIVO";
  const monto = Number($("caja-monto")?.value || 0);
  const obs = ($("caja-observaciones")?.value || "").trim();
  if (!monto || monto <= 0) {
    mostrarResultado("caja-resultado", "Falta el monto", "Escribe cuánto vas a cobrar antes de continuar.", "error");
    return;
  }
  const c = await confirmarAccionDialogo(
    "Confirmar cobro en caja",
    `¿Registrar un cobro de $${monto.toLocaleString("es-MX")} MXN (${metodo.toLowerCase()}) a ${res.alumno.nombre} por el ${cuatri}° cuatrimestre? Esta acción no se puede deshacer.`,
    "Sí, registrar cobro"
  );
  if (!c.ok) return;
  const btn = $("btn-caja-cobrar");
  if (btn) { btn.disabled = true; btn.textContent = "Registrando cobro..."; }
  try {
    const data = await apiFetch("/api/caja/cobrar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ matricula: res.alumno.matricula, cuatrimestre: cuatri, metodo_pago: metodo, monto, observaciones: obs }),
    });
    if (resultado) {
      resultado.className = "resultado-persistente is-ok";
      resultado.innerHTML = `
        <h4>Cobro registrado</h4>
        <div class="resultado-detalle">
          ${escapeHtml(data.mensaje || `Se cobraron $${monto.toLocaleString("es-MX")} MXN a ${res.alumno.nombre}.`)}
          ${data.folio_caja ? `<br>Folio: <strong>${escapeHtml(data.folio_caja)}</strong>` : ""}
          <br>Forma de pago: <strong>${escapeHtml(metodo)}</strong>
        </div>
        <div class="resultado-acciones">
          <button type="button" class="navy-pill-btn btn-touch-lg" id="btn-caja-recibo">⬇ Descargar recibo PDF</button>
        </div>`;
      resultado.style.display = "block";
      $("btn-caja-recibo")?.addEventListener("click", () => descargarArchivo(`/api/comprobantes/pago/${encodeURIComponent(res.alumno.matricula)}/${cuatri}`, `recibo_pago_${res.alumno.matricula}_C${cuatri}.pdf`));
    }
    mostrarBannerAccion("Cobro registrado correctamente.", "ok", { detalle: data.folio_caja ? `Folio ${data.folio_caja}. Entrega el recibo al alumno.` : "" });
    await cargarResumenCaja(res.alumno.matricula);
  } catch (err) {
    if (err?.status === 404) {
      mostrarResultado("caja-resultado", "Cobrar en caja estará disponible pronto", "El servidor aún no habilita el cobro en ventanilla. Mientras tanto, usa la pasarela de pago o registra el cobro como administrador.", "warn");
    } else {
      mostrarResultado("caja-resultado", "No se registró el cobro", explicarError(err), "error");
      manejarError(err, "No se registró el cobro");
    }
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Registrar cobro y generar recibo"; }
  }
}

async function cargarCorteDia() {
  const aviso = $("corte-aviso");
  const resumen = $("corte-resumen");
  const ops = $("corte-operaciones");
  if (aviso) aviso.innerHTML = `<strong>Corte del día (solo lectura).</strong><p>Muestra únicamente las operaciones de hoy; no crea ni duplica cortes históricos.</p>`;
  try {
    const data = await apiFetch("/api/cortes-caja/hoy");
    const total = Number(data.total_ingresos_mxn ?? data.total ?? 0);
    const numOps = Number(data.total_operaciones ?? (data.operaciones || []).length ?? 0);
    if (resumen) {
      resumen.className = "resultado-persistente is-ok";
      const desglose = data.desglose_metodos || data.desglose || null;
      resumen.innerHTML = `
        <h4>Total del día: $${total.toLocaleString("es-MX")} MXN</h4>
        <div class="resultado-detalle">${numOps} operación(es) registrada(s) hoy.
        ${desglose ? `<br>${Object.entries(desglose).map(([k, v]) => `${escapeHtml(k)}: $${Number(v).toLocaleString("es-MX")}`).join(" · ")}` : ""}</div>`;
      resumen.style.display = "block";
    }
    const lista = Array.isArray(data.operaciones) ? data.operaciones : [];
    if (ops) {
      ops.innerHTML = lista.length
        ? `<div class="coord-table-wrap"><table class="horario-table"><thead><tr><th>Hora</th><th>Alumno</th><th>Concepto</th><th>Método</th><th>Monto</th></tr></thead><tbody>
            ${lista.map((o) => `<tr><td>${escapeHtml(String(o.fecha_pago || o.creado_en || "").slice(11, 16))}</td><td>${escapeHtml(o.matricula || o.alumno_nombre || "")}</td><td>${escapeHtml(o.tipo_concepto || o.concepto || "")}</td><td>${escapeHtml(o.metodo_pago || o.metodo || "")}</td><td>$${Number(o.monto_mxn ?? o.monto ?? 0).toLocaleString("es-MX")}</td></tr>`).join("")}
          </tbody></table></div>`
        : `<div class="small-muted">Todavía no hay operaciones registradas hoy.</div>`;
    }
  } catch (err) {
    if (err?.status === 404) {
      if (resumen) {
        resumen.className = "resultado-persistente is-warn";
        resumen.innerHTML = `<h4>Corte del día estará disponible pronto</h4><div class="resultado-detalle">El servidor aún no habilita la consulta del corte de hoy. Mientras tanto, puedes descargar el CSV de ingresos.</div>`;
        resumen.style.display = "block";
      }
      if (ops) ops.innerHTML = "";
    } else {
      if (resumen) {
        resumen.className = "resultado-persistente is-error";
        resumen.innerHTML = `<h4>No se pudo consultar el corte</h4><div class="resultado-detalle">${escapeHtml(explicarError(err))}</div>`;
        resumen.style.display = "block";
      }
    }
  }
}

async function iniciarSesionConUsuario(usuario, password) {
  const data = await apiFetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ usuario, password }),
  });
  state.token = data.token;
  state.user = data.usuario;
  state.bandejaFiltro = "TODOS";
  state.bandejaBusqueda = "";
  state.novedadesDesde = null;
  sessionStorage.setItem("uniflow_token", state.token);
  state.matricula = matriculaInicialParaSesion(data.usuario);
  state.cuatriSeleccionado = null;
  aplicarPermisosRolEnUI();
  await cargarAlumnos();
  await cargarResumen();
  await cargarSystemInfo();
  iniciarPollingNovedades();
}

async function cerrarSesion() {
  try {
    if (state.token) {
      await apiFetch("/api/auth/logout", { method: "POST" });
    }
  } catch (_) {}
  limpiarSesionLocal();
  abrirMenu(false);
  mostrarPantallaLogin();
}

function initEventos() {
  $("form-login")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const u = $("login-usuario")?.value.trim();
    const p = $("login-password")?.value || "";
    const btn = $("btn-login-submit");
    if ($("login-error")) $("login-error").style.display = "none";
    btn.disabled = true;
    btn.textContent = "Verificando...";
    try {
      await iniciarSesionConUsuario(u, p);
    } catch (err) {
      if ($("login-error")) {
        $("login-error").textContent = err.message;
        $("login-error").style.display = "block";
      }
    } finally {
      btn.disabled = false;
      btn.textContent = "Entrar al Portal";
    }
  });

  $("btn-logout-top")?.addEventListener("click", cerrarSesion);
  $("btn-logout-bar")?.addEventListener("click", cerrarSesion);
  $("btn-drawer-logout")?.addEventListener("click", cerrarSesion);

  ["btn-notif-bell", "btn-notif-toolbar", "badge-notif-nav"].forEach((id) => {
    $(id)?.addEventListener("click", abrirNotificaciones);
  });

  const refrescarAhora = async () => {
    if (!state.user) return;
    try {
      await verificarNovedadesPolling();
      await cargarResumen();
      if (isStaff() && !isRectoria()) await cargarBandejaPendientes();
      if (isFinanzasOrAdmin() && document.querySelector("#view-corte.active")) await cargarCorteDia();
      marcarSincronizadoAhora();
      mostrarBannerAccion("Datos actualizados.", "ok", { detalle: "La información se volvió a consultar con el servidor." });
    } catch (err) {
      manejarError(err, "No se pudieron actualizar los datos");
    }
  };
  ["btn-refrescar-ahora-top", "btn-inicio-refrescar", "btn-tramites-refrescar", "btn-alta-refrescar", "btn-caja-refrescar", "btn-corte-refrescar"].forEach((id) => {
    $(id)?.addEventListener("click", refrescarAhora);
  });

  document.querySelectorAll("[data-ir-vista]").forEach((btn) => {
    btn.addEventListener("click", () => cambiarVista(btn.dataset.irVista));
  });

  $("caja-buscar")?.addEventListener("input", (e) => renderCajaAlumnoOpciones(e.target.value || ""));
  $("caja-alumno")?.addEventListener("change", (e) => {
    const resultado = $("caja-resultado");
    if (resultado) { resultado.style.display = "none"; resultado.innerHTML = ""; }
    cargarResumenCaja(e.target.value);
  });
  $("caja-concepto")?.addEventListener("change", (e) => {
    const opt = e.target.selectedOptions?.[0];
    if (opt && $("caja-monto")) $("caja-monto").value = opt.dataset.monto || "";
  });
  $("btn-caja-cobrar")?.addEventListener("click", registrarCobroCaja);
  $("btn-corte-csv")?.addEventListener("click", () => {
    descargarArchivo("/api/reportes/ingresos?formato=csv", `corte_dia_${new Date().toISOString().slice(0, 10)}.csv`);
  });
  initAltaAlumno();

  $("btn-menu")?.addEventListener("click", () => abrirMenu(true));
  $("drawer-backdrop")?.addEventListener("click", () => abrirMenu(false));
  $("btn-cerrar-modal")?.addEventListener("click", cerrarModal);
  $("uni-modal-overlay")?.addEventListener("click", (e) => {
    if (e.target === $("uni-modal-overlay")) cerrarModal();
  });

  window.addEventListener("offline", () => {
    mostrarToast("Sin conexión: solo está disponible el shell de la app; los datos del expediente requieren red.", "error");
  });
  window.addEventListener("online", () => {
    mostrarToast("Conexión restablecida. Actualizando expediente...", "ok");
    if (state.user) cargarResumen().catch(() => {});
  });

  document.querySelectorAll(".drawer-link").forEach((btn) => {
    btn.addEventListener("click", () => cambiarVista(btn.dataset.nav));
  });
  document.querySelectorAll(".bnav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.id === "btn-bnav-mas") {
        const isOpen = $("bnav-more-sheet")?.classList.contains("open");
        abrirMoreSheet(!isOpen);
        return;
      }
      if (btn.dataset.view) cambiarVista(btn.dataset.view);
    });
  });
  $("bnav-more-backdrop")?.addEventListener("click", () => abrirMoreSheet(false));
  $("btn-cerrar-more-sheet")?.addEventListener("click", () => abrirMoreSheet(false));
  document.querySelectorAll("[data-sheet-nav]").forEach((btn) => {
    btn.addEventListener("click", () => cambiarVista(btn.dataset.sheetNav));
  });
  $("btn-sheet-drawer")?.addEventListener("click", () => {
    abrirMoreSheet(false);
    abrirMenu(true);
  });
  $("btn-sheet-monitor")?.addEventListener("click", () => {
    abrirMoreSheet(false);
    desplazarDentroDeContenedor($("coord-monitor"));
  });

  $("btn-ir-asistente")?.addEventListener("click", () => cambiarVista("view-notificaciones"));
  $("btn-ir-guia-agentes")?.addEventListener("click", () => {
    cambiarVista("view-notificaciones");
    const acc = $("acordeon-agentes");
    if (acc) acc.open = true;
  });

  $("btn-toggle-login-pass")?.addEventListener("click", () => {
    const inp = $("login-password");
    const useEl = document.querySelector("#btn-toggle-login-pass use");
    if (!inp) return;
    const mostrar = inp.type === "password";
    inp.type = mostrar ? "text" : "password";
    if (useEl) useEl.setAttribute("href", mostrar ? "#icon-eye-off" : "#icon-eye");
  });

  $("btn-theme-toggle")?.addEventListener("click", () => {
    const actual = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
    const nuevo = actual === "dark" ? "light" : "dark";
    localStorage.setItem(THEME_KEY, nuevo);
    aplicarTema(nuevo);
  });

  const activarTabCoord = async (filtro) => {
    if (!isStaff()) return;
    state.coordFiltro = filtro || "todos";
    document.querySelectorAll(".coord-tab-btn").forEach((b) => {
      const activo = b.dataset.coordFilter === state.coordFiltro;
      b.classList.toggle("active", activo);
      b.setAttribute("aria-selected", activo ? "true" : "false");
    });
    const mainPanel = $("coord-main-panel");
    const dbPanel = $("coord-db-panel");
    if (state.coordFiltro === "db" && isAdminOrCoord()) {
      if (mainPanel) mainPanel.style.display = "none";
      if (dbPanel) dbPanel.style.display = "flex";
      await cargarExploradorBD(state.dbTabla, state.dbSql);
    } else {
      if (dbPanel) dbPanel.style.display = "none";
      if (mainPanel) mainPanel.style.display = "flex";
      if (state.coordData) renderMonitorCoordinacion(state.coordData);
    }
  };

  $("btn-vista-split")?.addEventListener("click", () => {
    setModoVisual("split");
    if (state.coordFiltro === "db") activarTabCoord("todos");
  });
  $("btn-vista-movil")?.addEventListener("click", () => setModoVisual("movil"));
  $("btn-vista-web")?.addEventListener("click", () => setModoVisual("web"));
  $("btn-vista-db")?.addEventListener("click", () => {
    setModoVisual("split");
    activarTabCoord("db");
  });
  $("btn-vista-bandeja")?.addEventListener("click", () => {
    cambiarVista("view-bandeja");
    cargarBandejaPendientes();
  });

  let buscaTimer = null;
  $("input-buscar-bandeja")?.addEventListener("input", (e) => {
    state.bandejaBusqueda = e.target.value || "";
    clearTimeout(buscaTimer);
    buscaTimer = setTimeout(() => cargarBandejaPendientes(), 180);
  });

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && state.token && state.user) {
      verificarNovedadesPolling();
    } else {
      actualizarTextoSincronizacion();
    }
  });

  document.querySelectorAll(".coord-tab-btn").forEach((tabBtn) => {
    tabBtn.addEventListener("click", () => activarTabCoord(tabBtn.dataset.coordFilter || "todos"));
  });

  $("btn-db-refresh")?.addEventListener("click", () => cargarExploradorBD(state.dbTabla, state.dbSql));
  $("form-db-sql")?.addEventListener("submit", (e) => {
    e.preventDefault();
    cargarExploradorBD(state.dbTabla, $("input-db-sql")?.value || "");
  });
  document.querySelectorAll(".db-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sql = btn.dataset.sql || "";
      if ($("input-db-sql")) $("input-db-sql").value = sql;
      cargarExploradorBD(state.dbTabla, sql);
    });
  });

  $("form-db-nuevo-alumno")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/db/alumnos/crear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          matricula: $("db-new-mat")?.value.trim(),
          nombre: $("db-new-nombre")?.value.trim(),
          carrera: $("db-new-carrera")?.value.trim(),
          cuatrimestre_actual: Number($("db-new-cuatri")?.value || 1),
          plantel: $("db-new-plantel")?.value.trim() || "Plantel Central",
          turno: $("db-new-turno")?.value || "MATUTINO",
          nip: $("db-new-nip")?.value.trim() || "1234",
        }),
      });
      e.target.reset();
      await cargarAlumnos();
      await cargarResumen();
    } catch (err) {
      manejarError(err);
    }
  });

  $("select-alumno-drawer")?.addEventListener("change", async (e) => {
    await seleccionarAlumno(e.target.value);
    abrirMenu(false);
  });

  $("btn-nueva-constancia")?.addEventListener("click", () => abrirModalNuevaConstancia());
  $("btn-tramites-nueva-const")?.addEventListener("click", () => abrirModalNuevaConstancia());

  const dlBoleta = () => {
    const q = state.cuatriSeleccionado ? `?cuatrimestre=${state.cuatriSeleccionado}` : "";
    const cuatri = state.cuatriSeleccionado || "actual";
    descargarArchivo(
      `/api/comprobantes/boleta/${encodeURIComponent(state.matricula)}${q}`,
      `boleta_${state.matricula}_C${cuatri}.pdf`
    );
  };
  $("btn-descargar-boleta")?.addEventListener("click", dlBoleta);
  $("btn-pdf-boleta-inicio")?.addEventListener("click", dlBoleta);

  $("form-subir-captura")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fileInput = $("cap-archivo");
    if (!fileInput?.files?.length) {
      mostrarToast("Selecciona una imagen PNG, JPG o WEBP antes de subir.", "error");
      return;
    }
    const fd = new FormData();
    fd.append("matricula", state.matricula);
    fd.append("tipo_documento", $("cap-tipo")?.value || "Evidencia");
    fd.append("notas", $("cap-notas")?.value || "");
    const checklistTipo = $("cap-checklist")?.value || "";
    if (checklistTipo) fd.append("checklist_tipo", checklistTipo);
    fd.append("archivo", fileInput.files[0]);
    const submitBtn = e.target.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;
    try {
      await apiFetch("/api/capturas/subir", { method: "POST", body: fd });
      e.target.reset();
      mostrarToast("Evidencia subida y vinculada al expediente.", "ok");
      mostrarBannerAccion("Evidencia subida correctamente.", "ok", { detalle: "Ya puedes usarla para reportar horas o completar tu expediente." });
      await cargarResumen();
    } catch (err) {
      manejarError(err, "No se pudo subir la evidencia");
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  document.querySelectorAll(".quick-ask-btn").forEach((btn) => {
    if (!btn.dataset.prompt) return;
    btn.addEventListener("click", () => enviarPreguntaAsistente(btn.dataset.prompt));
  });

  $("btn-open-verificar")?.addEventListener("click", () => abrirVerificadorPublico());
  $("btn-verificar-volver")?.addEventListener("click", cerrarVerificadorPublico);
  $("form-verificar")?.addEventListener("submit", (e) => {
    e.preventDefault();
    consultarFolioPublico($("input-verificar-folio")?.value || "");
  });
  document.querySelectorAll(".btn-verificar-sample").forEach((btn) => {
    btn.addEventListener("click", () => consultarFolioPublico(btn.dataset.folio || ""));
  });
  document.addEventListener("click", (e) => {
    const btn = e.target.closest?.(".btn-verificar-folio-publico");
    if (!btn) return;
    abrirVerificadorPublico(btn.dataset.folio || "");
  });

  $("form-chat")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = $("input-chat");
    const txt = inp.value.trim();
    if (!txt) return;
    inp.value = "";
    enviarPreguntaAsistente(txt);
  });

  const resetAction = async () => {
    if (!puedeReiniciarDemo()) return;
    const c = await confirmarAccionDialogo(
      "Reiniciar datos de demostración",
      "Esto restablece la base de datos al estado inicial de demostración. ¿Deseas continuar?",
      "Sí, reiniciar demo"
    );
    if (!c.ok) return;
    state.requestSeq++;
    state.matricula = "";
    state.cuatriSeleccionado = null;
    try {
      await apiFetch("/api/reset-demo", { method: "POST" });
    } catch (err) {
      return;
    }
    // El reinicio borra también las sesiones: se vuelve al login con un mensaje claro.
    abrirMenu(false);
    limpiarSesionLocal();
    mostrarPantallaLogin("Demo reiniciada desde cero. Inicia sesión de nuevo para continuar.");
  };
  $("btn-reiniciar-top")?.addEventListener("click", resetAction);
  $("btn-drawer-reiniciar")?.addEventListener("click", resetAction);
  $("btn-sheet-reiniciar")?.addEventListener("click", resetAction);
}

(async function start() {
  initTema();
  initEventos();
  const qFolio = new URLSearchParams(window.location.search).get("verificar")
    || (window.location.hash.startsWith("#verificar=") ? decodeURIComponent(window.location.hash.slice("#verificar=".length)) : "");
  if (qFolio) {
    abrirVerificadorPublico(qFolio);
  }
  if (!state.token) {
    if (!qFolio) mostrarPantallaLogin();
    return;
  }
  try {
    const me = await apiFetch("/api/auth/me");
    state.user = me.usuario;
    state.matricula = matriculaInicialParaSesion(me.usuario);
    if (!qFolio) aplicarPermisosRolEnUI();
    await cargarAlumnos();
    await cargarResumen();
    await cargarSystemInfo();
    iniciarPollingNovedades();
  } catch (_) {
    limpiarSesionLocal();
    mostrarPantallaLogin();
  }
})();
