/**
 * Service Worker de UniFlow · Sistema Universitario.
 * - Cachea ÚNICAMENTE el shell estático (login, CSS, JS y manifest).
 * - Nunca cachea /api/, /comprobantes/, /capturas/, peticiones autenticadas
 *   ni respuestas con datos personales.
 * - El nombre del caché está versionado para invalidar versiones anteriores.
 * - En logout la página envía CLEAR_CACHES para borrar todo rastro local.
 */
const CACHE_VERSION = "v13";
const SHELL_CACHE = `uniflow-shell-${CACHE_VERSION}`;
const SHELL_ASSETS = [
  "/",
  "/static/styles.css?v=11",
  "/static/app.js?v=11",
  "/static/manifest.json",
];

const PREFIJOS_PRIVADOS = ["/api/", "/comprobantes/", "/capturas/"];

function esRutaPrivada(url) {
  return PREFIJOS_PRIVADOS.some((prefijo) => url.pathname.startsWith(prefijo));
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => Promise.all(SHELL_ASSETS.map((asset) => cache.add(asset).catch(() => null))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== SHELL_CACHE).map((key) => caches.delete(key)))
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type === "CLEAR_CACHES" || data.type === "LOGOUT") {
    event.waitUntil(
      caches
        .keys()
        .then((keys) => Promise.all(keys.map((key) => caches.delete(key))))
        .then(() => {
          if (event.source && event.source.postMessage) {
            event.source.postMessage({ type: "CACHES_CLEARED" });
          }
        })
    );
  }
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  let url;
  try {
    url = new URL(request.url);
  } catch (_) {
    return;
  }

  // Solo mismo origen y shell estático. Nada de terceros ni datos privados.
  if (url.origin !== self.location.origin) return;
  if (esRutaPrivada(url)) return;
  if (request.headers.get("authorization")) return;
  if (request.cache === "no-store" || request.cache === "reload") return;
  if (url.pathname === "/sw.js") return;

  const esShell =
    url.pathname === "/" ||
    url.pathname === "/static/manifest.json" ||
    url.pathname.startsWith("/static/");

  if (!esShell) {
    // Cualquier otra ruta (incluidas futuras rutas con PII) va siempre a red.
    return;
  }

  // Navegación: red primero para no servir un login viejo; caché solo como respaldo offline.
  if (request.mode === "navigate" || url.pathname === "/") {
    event.respondWith(
      fetch(request)
        .then((resp) => {
          if (resp && resp.ok) {
            const copia = resp.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put(request, copia)).catch(() => {});
          }
          return resp;
        })
        .catch(() => caches.match(request).then((cached) => cached || caches.match("/")))
    );
    return;
  }

  event.respondWith(
    caches
      .match(request)
      .then((cached) => cached || fetch(request).then((resp) => {
        if (resp && resp.ok) {
          const copia = resp.clone();
          caches.open(SHELL_CACHE).then((cache) => cache.put(request, copia)).catch(() => {});
        }
        return resp;
      }))
  );
});
